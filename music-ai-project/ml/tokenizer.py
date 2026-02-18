from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


GLOBAL_ORDER = ["COMPOSER", "GENRE", "FORM", "ERA", "KEY", "TIME_SIGNATURE", "INSTRUMENTATION"]


@dataclass
class SpanBoundary:
    boundary_type: str
    category: str
    name: str

    @property
    def token(self) -> str:
        suffix = "START" if self.boundary_type == "start" else "END"
        cleaned = self.name.upper().replace(" ", "_")
        return f"<{self.category}:{cleaned}_{suffix}>"


class TagRegistry:
    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text(encoding="utf-8"))

    def global_categories(self) -> List[str]:
        return list(self.data.get("global_categories", {}).keys())

    def span_categories(self) -> List[str]:
        return list(self.data.get("span_categories", {}).keys())


class MusicTokenizer:
    def __init__(self, registry: TagRegistry):
        self.registry = registry

    @staticmethod
    def _normalize_text(value: str) -> str:
        return re.sub(r"\s+", "_", value.strip().upper())

    @staticmethod
    def _parse_musicxml(xml_path: Path) -> List[Dict[str, object]]:
        tree = ET.parse(xml_path)
        root = tree.getroot()

        ns = ""
        if root.tag.startswith("{"):
            ns = root.tag.split("}")[0] + "}"

        notes: List[Dict[str, object]] = []
        for part in root.findall(f"{ns}part"):
            for measure in part.findall(f"{ns}measure"):
                measure_no = int(measure.attrib.get("number", "0"))
                current_voice = 1
                time_sig = None
                key_sig = None

                attrs = measure.find(f"{ns}attributes")
                if attrs is not None:
                    time = attrs.find(f"{ns}time")
                    if time is not None:
                        beats = (time.findtext(f"{ns}beats") or "4").strip()
                        beat_type = (time.findtext(f"{ns}beat-type") or "4").strip()
                        time_sig = f"{beats}_{beat_type}"

                    key = attrs.find(f"{ns}key")
                    if key is not None:
                        fifths = int((key.findtext(f"{ns}fifths") or "0").strip())
                        mode = (key.findtext(f"{ns}mode") or "major").strip().upper()
                        key_sig = f"{fifths}_{mode}"

                beat_counter = 1.0
                for node in measure.findall(f"{ns}note"):
                    voice_text = node.findtext(f"{ns}voice")
                    if voice_text:
                        current_voice = int(voice_text)

                    duration_divs = float((node.findtext(f"{ns}duration") or "1").strip())
                    note_type = (node.findtext(f"{ns}type") or "quarter").strip().upper()

                    is_rest = node.find(f"{ns}rest") is not None
                    midi_pitch = None
                    tie_start = False
                    tie_stop = False
                    slur_starts: List[int] = []
                    slur_stops: List[int] = []
                    articulations: List[str] = []

                    if not is_rest:
                        pitch = node.find(f"{ns}pitch")
                        if pitch is not None:
                            step = (pitch.findtext(f"{ns}step") or "C").strip().upper()
                            alter = int((pitch.findtext(f"{ns}alter") or "0").strip())
                            octave = int((pitch.findtext(f"{ns}octave") or "4").strip())
                            semitone_map = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
                            midi_pitch = (octave + 1) * 12 + semitone_map[step] + alter

                    for tie_el in node.findall(f"{ns}tie"):
                        tie_type = (tie_el.attrib.get("type") or "").strip().lower()
                        if tie_type == "start":
                            tie_start = True
                        elif tie_type == "stop":
                            tie_stop = True

                    notations = node.find(f"{ns}notations")
                    if notations is not None:
                        for slur_el in notations.findall(f"{ns}slur"):
                            slur_type = (slur_el.attrib.get("type") or "").strip().lower()
                            number = slur_el.attrib.get("number") or "1"
                            try:
                                slur_num = int(number)
                            except ValueError:
                                slur_num = 1
                            if slur_type == "start":
                                slur_starts.append(slur_num)
                            elif slur_type == "stop":
                                slur_stops.append(slur_num)

                        arts = notations.find(f"{ns}articulations")
                        if arts is not None:
                            for art_node in list(arts):
                                tag_name = art_node.tag
                                if "}" in tag_name:
                                    tag_name = tag_name.split("}", 1)[1]
                                articulations.append(tag_name.upper())

                    notes.append(
                        {
                            "measure": measure_no,
                            "beat": beat_counter,
                            "voice": current_voice,
                            "duration": duration_divs,
                            "note_type": note_type,
                            "pitch": midi_pitch,
                            "is_rest": is_rest,
                            "time_signature": time_sig,
                            "key_signature": key_sig,
                            "tie_start": tie_start,
                            "tie_stop": tie_stop,
                            "slur_starts": slur_starts,
                            "slur_stops": slur_stops,
                            "articulations": articulations,
                        }
                    )
                    beat_counter += max(0.25, duration_divs / 4.0)
        return notes

    @staticmethod
    def _validate_spans(spans: List[Dict[str, object]], parent: Optional[Dict[str, object]] = None, ids: Optional[set] = None) -> None:
        ids = ids if ids is not None else set()
        for span in spans:
            span_id = span["id"]
            if span_id in ids:
                raise ValueError(f"Duplicate span id: {span_id}")
            ids.add(span_id)

            if parent is not None:
                parent_start = (parent["start"]["measure"], parent["start"]["beat"])
                parent_end = (parent["end"]["measure"], parent["end"]["beat"])
                child_start = (span["start"]["measure"], span["start"]["beat"])
                child_end = (span["end"]["measure"], span["end"]["beat"])
                if not (parent_start <= child_start <= child_end <= parent_end):
                    raise ValueError(f"Child span {span_id} must be contained in parent {parent['id']}")

            MusicTokenizer._validate_spans(span.get("children", []), span, ids)

    @staticmethod
    def _flatten_spans(spans: List[Dict[str, object]]) -> List[Dict[str, object]]:
        out: List[Dict[str, object]] = []

        def walk(nodes: List[Dict[str, object]], depth: int) -> None:
            for span in nodes:
                copy = dict(span)
                copy["depth"] = depth
                out.append(copy)
                walk(span.get("children", []), depth + 1)

        walk(spans, 0)
        return out

    def encode_piece(self, musicxml_path: Path, tag_json_path: Path) -> List[str]:
        metadata = json.loads(tag_json_path.read_text(encoding="utf-8"))
        if metadata.get("schema_version") != "1.0":
            raise ValueError("schema_version must be 1.0")

        spans = metadata.get("spans", [])
        self._validate_spans(spans)
        flat_spans = self._flatten_spans(spans)

        notes = self._parse_musicxml(musicxml_path)

        start_events: Dict[Tuple[int, float], List[SpanBoundary]] = {}
        end_events: Dict[Tuple[int, float], List[SpanBoundary]] = {}

        for span in flat_spans:
            start_key = (int(span["start"]["measure"]), float(span["start"]["beat"]))
            end_key = (int(span["end"]["measure"]), float(span["end"]["beat"]))
            start_events.setdefault(start_key, []).append(
                SpanBoundary("start", span["category"], span["name"])
            )
            end_events.setdefault(end_key, []).append(
                SpanBoundary("end", span["category"], span["name"])
            )

        tokens: List[str] = []
        for key in GLOBAL_ORDER:
            value = metadata.get("global", {}).get(key, "")
            if key == "INSTRUMENTATION":
                value = ",".join(value or [])
            normalized = self._normalize_text(str(value)) if value else "UNKNOWN"
            prefix = "TIME" if key == "TIME_SIGNATURE" else key
            tokens.append(f"<{prefix}:{normalized}>")

        tokens.append("<START_PIECE>")

        open_stack: List[SpanBoundary] = []
        for event in notes:
            position = (int(event["measure"]), float(event["beat"]))

            for boundary in sorted(start_events.get(position, []), key=lambda b: b.category):
                tokens.append(boundary.token)
                open_stack.append(boundary)

            tokens.append(f"<MEASURE:{event['measure']}>")
            tokens.append(f"<VOICE:{event['voice']}>")
            if event["pitch"] is None:
                tokens.append("<REST>")
            else:
                tokens.append(f"<PITCH:{int(event['pitch'])}>")
            if event.get("tie_start") and event.get("tie_stop"):
                tokens.append("<TIE:CONTINUE>")
            else:
                if event.get("tie_start"):
                    tokens.append("<TIE:START>")
                if event.get("tie_stop"):
                    tokens.append("<TIE:STOP>")

            for slur_num in event.get("slur_starts", []):
                tokens.append(f"<SLUR:{slur_num}:START>")
            for slur_num in event.get("slur_stops", []):
                tokens.append(f"<SLUR:{slur_num}:STOP>")
            for artic in event.get("articulations", []):
                tokens.append(f"<ARTIC:{artic}>")

            tokens.append(f"<DUR:{event['note_type']}>")
            if event.get("time_signature"):
                tokens.append(f"<TIME:{event['time_signature']}>")
            if event.get("key_signature"):
                tokens.append(f"<KEYSIG:{event['key_signature']}>")

            for boundary in sorted(end_events.get(position, []), key=lambda b: b.category, reverse=True):
                tokens.append(boundary.token)
                if open_stack:
                    open_stack.pop()

        tokens.append("<END_PIECE>")
        return tokens

    def build_vocab(self, dataset_dir: Path) -> Dict[str, int]:
        vocab = {
            "<PAD>": 0,
            "<UNK>": 1,
            "<BOS>": 2,
            "<EOS>": 3,
        }

        for piece_dir in sorted(p for p in dataset_dir.iterdir() if p.is_dir()):
            xml_files = list(piece_dir.glob("*.musicxml")) + list(piece_dir.glob("*.xml"))
            tag_files = list(piece_dir.glob("*.tags.json"))
            if not xml_files or not tag_files:
                continue
            tokens = self.encode_piece(xml_files[0], tag_files[0])
            for token in tokens:
                if token not in vocab:
                    vocab[token] = len(vocab)
        return vocab


def _write_tokens(path: Path, tokens: Sequence[str]) -> None:
    path.write_text("\n".join(tokens) + "\n", encoding="utf-8")


def _cmd_build_vocab(args: argparse.Namespace) -> None:
    registry = TagRegistry(Path(args.registry))
    tokenizer = MusicTokenizer(registry)
    vocab = tokenizer.build_vocab(Path(args.dataset_dir))
    Path(args.output).write_text(json.dumps(vocab, indent=2), encoding="utf-8")
    print(f"Wrote vocab with {len(vocab)} tokens to {args.output}")


def _cmd_encode(args: argparse.Namespace) -> None:
    registry = TagRegistry(Path(args.registry))
    tokenizer = MusicTokenizer(registry)
    tokens = tokenizer.encode_piece(Path(args.musicxml), Path(args.tags_json))
    _write_tokens(Path(args.output), tokens)
    print(f"Encoded {len(tokens)} tokens -> {args.output}")


def _cmd_encode_dataset(args: argparse.Namespace) -> None:
    registry = TagRegistry(Path(args.registry))
    tokenizer = MusicTokenizer(registry)
    dataset_dir = Path(args.dataset_dir)

    count = 0
    for piece_dir in sorted(p for p in dataset_dir.iterdir() if p.is_dir()):
        xml_files = list(piece_dir.glob("*.musicxml")) + list(piece_dir.glob("*.xml"))
        tag_files = list(piece_dir.glob("*.tags.json"))
        if not xml_files or not tag_files:
            continue
        tokens = tokenizer.encode_piece(xml_files[0], tag_files[0])
        output = piece_dir / f"{piece_dir.name}.tokens.txt"
        _write_tokens(output, tokens)
        count += 1
    print(f"Encoded {count} pieces")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MusicXML + JSON metadata tokenizer")
    sub = parser.add_subparsers(dest="command", required=True)

    p_vocab = sub.add_parser("build-vocab", help="Build vocabulary from dataset")
    p_vocab.add_argument("--dataset-dir", required=True)
    p_vocab.add_argument("--registry", required=True)
    p_vocab.add_argument("--output", required=True)
    p_vocab.set_defaults(func=_cmd_build_vocab)

    p_encode = sub.add_parser("encode", help="Encode a single piece")
    p_encode.add_argument("--musicxml", required=True)
    p_encode.add_argument("--tags-json", required=True)
    p_encode.add_argument("--registry", required=True)
    p_encode.add_argument("--output", required=True)
    p_encode.set_defaults(func=_cmd_encode)

    p_encode_ds = sub.add_parser("encode-dataset", help="Encode all pieces in dataset")
    p_encode_ds.add_argument("--dataset-dir", required=True)
    p_encode_ds.add_argument("--registry", required=True)
    p_encode_ds.set_defaults(func=_cmd_encode_dataset)

    return parser


if __name__ == "__main__":
    parser = build_parser()
    cli_args = parser.parse_args()
    cli_args.func(cli_args)
