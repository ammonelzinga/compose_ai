from __future__ import annotations

import argparse
import json
import re
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


DURATION_TO_DIVISIONS = {
    "WHOLE": 16,
    "HALF": 8,
    "QUARTER": 4,
    "EIGHTH": 2,
    "16TH": 1,
    "32ND": 1,
}

DURATION_TO_TYPE = {
    "WHOLE": "whole",
    "HALF": "half",
    "QUARTER": "quarter",
    "EIGHTH": "eighth",
    "16TH": "16th",
    "32ND": "32nd",
}

STEP_TO_SEMITONE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SEMITONE_TO_STEP_ALTER = {
    0: ("C", 0),
    1: ("C", 1),
    2: ("D", 0),
    3: ("D", 1),
    4: ("E", 0),
    5: ("F", 0),
    6: ("F", 1),
    7: ("G", 0),
    8: ("G", 1),
    9: ("A", 0),
    10: ("A", 1),
    11: ("B", 0),
}

SPAN_CATEGORIES = {"TECHNIQUE", "SECTION", "HARMONY", "MOTIF", "RHYTHM"}
GLOBAL_KEYS = {"COMPOSER", "GENRE", "FORM", "ERA", "KEY", "TIME", "TIME_SIGNATURE", "INSTRUMENTATION"}


@dataclass
class NoteEvent:
    measure: int
    beat: float
    voice: int
    pitch: Optional[int]
    duration_name: str
    duration_divisions: int
    tie_start: bool = False
    tie_stop: bool = False
    slur_start_numbers: List[int] = field(default_factory=list)
    slur_stop_numbers: List[int] = field(default_factory=list)
    articulations: List[str] = field(default_factory=list)


@dataclass
class OpenSpan:
    span_id: str
    category: str
    name: str
    start: Dict[str, object]
    children: List[Dict[str, object]] = field(default_factory=list)


class TokenMusicXMLReconstructor:
    def __init__(self) -> None:
        self.divisions = 4

    @staticmethod
    def _decode_value(value: str) -> str:
        return value.replace("_", " ").strip()

    @staticmethod
    def _decode_key_value(value: str) -> str:
        return value.replace(" ", "_").strip().upper()

    @staticmethod
    def _token_payload(token: str) -> Optional[Tuple[str, str]]:
        if not (token.startswith("<") and token.endswith(">") and ":" in token):
            return None
        content = token[1:-1]
        head, payload = content.split(":", 1)
        return head.strip().upper(), payload.strip()

    def parse_tokens(self, tokens: List[str]) -> Tuple[Dict[str, object], List[NoteEvent], List[Dict[str, object]]]:
        globals_data: Dict[str, object] = {
            "COMPOSER": "UNKNOWN",
            "GENRE": "UNKNOWN",
            "FORM": "UNKNOWN",
            "ERA": "UNKNOWN",
            "KEY": "UNKNOWN",
            "TIME_SIGNATURE": "4_4",
            "INSTRUMENTATION": ["Piano"],
        }

        events: List[NoteEvent] = []
        active_spans: List[OpenSpan] = []
        root_spans: List[Dict[str, object]] = []

        in_piece = False
        pending_measure = 1
        pending_voice = 1
        pending_pitch: Optional[int] = None
        pending_rest = False
        pending_duration = "QUARTER"
        pending_tie_start = False
        pending_tie_stop = False
        pending_slur_start: List[int] = []
        pending_slur_stop: List[int] = []
        pending_artics: List[str] = []

        beat_cursors: Dict[Tuple[int, int], float] = {}
        last_note_start: Dict[Tuple[int, int], float] = {}

        for token in tokens:
            token = token.strip()
            if not token:
                continue

            if token == "<START_PIECE>":
                in_piece = True
                continue
            if token == "<END_PIECE>":
                in_piece = False
                continue
            if token.startswith("<TRANSFORM:"):
                continue

            payload = self._token_payload(token)
            if payload is not None:
                key, value = payload

                if key in GLOBAL_KEYS and not in_piece:
                    if key in {"TIME", "TIME_SIGNATURE"}:
                        globals_data["TIME_SIGNATURE"] = value.upper()
                    elif key == "INSTRUMENTATION":
                        inst = [self._decode_value(x) for x in value.split(",") if x.strip()]
                        globals_data["INSTRUMENTATION"] = inst or ["Piano"]
                    elif key == "KEY":
                        globals_data["KEY"] = self._decode_key_value(value)
                    else:
                        globals_data[key] = self._decode_value(value)
                    continue

                if key == "MEASURE":
                    try:
                        pending_measure = max(1, int(value))
                    except ValueError:
                        pending_measure = 1
                    continue

                if key == "VOICE":
                    try:
                        pending_voice = max(1, int(value))
                    except ValueError:
                        pending_voice = 1
                    continue

                if key == "PITCH":
                    try:
                        pending_pitch = int(value)
                        pending_rest = False
                    except ValueError:
                        pending_pitch = None
                    continue

                if key == "DUR":
                    pending_duration = value.upper()
                    duration_divs = DURATION_TO_DIVISIONS.get(pending_duration, 4)
                    cursor_key = (pending_measure, pending_voice)
                    beat = beat_cursors.get(cursor_key, 1.0)

                    event = NoteEvent(
                        measure=pending_measure,
                        beat=beat,
                        voice=pending_voice,
                        pitch=None if pending_rest else pending_pitch,
                        duration_name=pending_duration,
                        duration_divisions=duration_divs,
                        tie_start=pending_tie_start,
                        tie_stop=pending_tie_stop,
                        slur_start_numbers=list(pending_slur_start),
                        slur_stop_numbers=list(pending_slur_stop),
                        articulations=list(pending_artics),
                    )
                    events.append(event)
                    last_note_start[cursor_key] = beat

                    beat_cursors[cursor_key] = beat + max(0.25, duration_divs / self.divisions)
                    pending_pitch = None
                    pending_rest = False
                    pending_tie_start = False
                    pending_tie_stop = False
                    pending_slur_start.clear()
                    pending_slur_stop.clear()
                    pending_artics.clear()
                    continue

                if key in SPAN_CATEGORIES:
                    upper = value.upper()
                    if upper.endswith("_START"):
                        span_name = value[: -len("_START")]
                        span = OpenSpan(
                            span_id=str(uuid.uuid4()),
                            category=key,
                            name=self._decode_value(span_name),
                            start={"measure": pending_measure, "beat": beat_cursors.get((pending_measure, pending_voice), 1.0), "voice": pending_voice},
                        )
                        active_spans.append(span)
                        continue

                    if upper.endswith("_END"):
                        span_name = value[: -len("_END")]
                        match_idx = -1
                        for i in range(len(active_spans) - 1, -1, -1):
                            if active_spans[i].category == key and active_spans[i].name.upper().replace(" ", "_") == span_name.upper().replace(" ", "_"):
                                match_idx = i
                                break
                        if match_idx >= 0:
                            closing = active_spans.pop(match_idx)
                            cursor_key = (pending_measure, pending_voice)
                            end_beat = last_note_start.get(cursor_key, beat_cursors.get(cursor_key, 1.0))
                            span_obj = {
                                "id": closing.span_id,
                                "category": closing.category,
                                "name": closing.name.upper().replace(" ", "_"),
                                "start": closing.start,
                                "end": {"measure": pending_measure, "beat": end_beat, "voice": pending_voice},
                                "children": closing.children,
                            }
                            if active_spans:
                                active_spans[-1].children.append(span_obj)
                            else:
                                root_spans.append(span_obj)
                        continue

                if key == "TIE":
                    mode = value.upper()
                    if mode == "START":
                        pending_tie_start = True
                    elif mode == "STOP":
                        pending_tie_stop = True
                    elif mode == "CONTINUE":
                        pending_tie_start = True
                        pending_tie_stop = True
                    continue

                if key == "SLUR":
                    parts = value.split(":")
                    if len(parts) == 2:
                        try:
                            number = int(parts[0])
                        except ValueError:
                            number = 1
                        typ = parts[1].upper()
                        if typ == "START":
                            pending_slur_start.append(number)
                        elif typ == "STOP":
                            pending_slur_stop.append(number)
                    continue

                if key == "ARTIC":
                    pending_artics.append(value.upper())
                    continue

            if token == "<REST>":
                pending_rest = True

        while active_spans:
            closing = active_spans.pop()
            fallback_measure = pending_measure
            cursor_key = (pending_measure, pending_voice)
            fallback_beat = last_note_start.get(cursor_key, beat_cursors.get(cursor_key, 1.0))
            span_obj = {
                "id": closing.span_id,
                "category": closing.category,
                "name": closing.name.upper().replace(" ", "_"),
                "start": closing.start,
                "end": {"measure": fallback_measure, "beat": fallback_beat, "voice": pending_voice},
                "children": closing.children,
            }
            if active_spans:
                active_spans[-1].children.append(span_obj)
            else:
                root_spans.append(span_obj)

        return globals_data, events, root_spans

    @staticmethod
    def _midi_to_pitch(midi: int) -> Tuple[str, int, int]:
        midi = max(0, min(127, midi))
        octave = (midi // 12) - 1
        pitch_class = midi % 12
        step, alter = SEMITONE_TO_STEP_ALTER[pitch_class]
        return step, alter, octave

    @staticmethod
    def _key_to_fifths_mode(key_token: str) -> Tuple[int, str]:
        key_token = key_token.upper().strip()
        m = re.match(r"^([A-G])([#B]?)[_ ](MAJOR|MINOR)$", key_token)
        if not m:
            return 0, "major"

        tonic, accidental, mode = m.groups()
        mode = mode.lower()

        major_map = {
            ("C", ""): 0, ("G", ""): 1, ("D", ""): 2, ("A", ""): 3, ("E", ""): 4, ("B", ""): 5,
            ("F", "#"): 6, ("C", "#"): 7, ("F", ""): -1, ("B", "b"): -2, ("E", "b"): -3, ("A", "b"): -4,
            ("D", "b"): -5, ("G", "b"): -6, ("C", "b"): -7,
        }

        minor_map = {
            ("A", ""): 0, ("E", ""): 1, ("B", ""): 2, ("F", "#"): 3, ("C", "#"): 4, ("G", "#"): 5,
            ("D", "#"): 6, ("A", "#"): 7, ("D", ""): -1, ("G", ""): -2, ("C", ""): -3, ("F", ""): -4,
            ("B", "b"): -5, ("E", "b"): -6, ("A", "b"): -7,
        }

        if mode == "major":
            return major_map.get((tonic, accidental), 0), mode
        return minor_map.get((tonic, accidental), 0), mode

    def build_musicxml(self, globals_data: Dict[str, object], events: List[NoteEvent]) -> ET.Element:
        score = ET.Element("score-partwise", version="3.1")

        work = ET.SubElement(score, "work")
        ET.SubElement(work, "work-title").text = str(globals_data.get("FORM", "Generated"))

        identification = ET.SubElement(score, "identification")
        ET.SubElement(identification, "creator", type="composer").text = str(globals_data.get("COMPOSER", "Unknown"))

        misc = ET.SubElement(identification, "miscellaneous")
        ET.SubElement(misc, "miscellaneous-field", name="genre").text = str(globals_data.get("GENRE", "Unknown"))
        ET.SubElement(misc, "miscellaneous-field", name="era").text = str(globals_data.get("ERA", "Unknown"))
        ET.SubElement(misc, "miscellaneous-field", name="key_token").text = str(globals_data.get("KEY", "C_MAJOR"))
        ET.SubElement(misc, "miscellaneous-field", name="time_signature").text = str(globals_data.get("TIME_SIGNATURE", "4_4"))

        part_list = ET.SubElement(score, "part-list")
        score_part = ET.SubElement(part_list, "score-part", id="P1")
        instruments = globals_data.get("INSTRUMENTATION", ["Piano"])
        if not isinstance(instruments, list):
            instruments = [str(instruments)]
        ET.SubElement(score_part, "part-name").text = ", ".join(instruments)

        part = ET.SubElement(score, "part", id="P1")

        measure_map: Dict[int, List[NoteEvent]] = {}
        for event in events:
            measure_map.setdefault(event.measure, []).append(event)

        if not measure_map:
            measure_map[1] = []

        ts = str(globals_data.get("TIME_SIGNATURE", "4_4"))
        beats, beat_type = ("4", "4")
        if "_" in ts:
            beats, beat_type = ts.split("_", 1)
        key_fifths, key_mode = self._key_to_fifths_mode(str(globals_data.get("KEY", "C_MAJOR")))

        for measure_no in sorted(measure_map.keys()):
            measure_el = ET.SubElement(part, "measure", number=str(measure_no))
            if measure_no == min(measure_map.keys()):
                attrs = ET.SubElement(measure_el, "attributes")
                ET.SubElement(attrs, "divisions").text = str(self.divisions)

                key_el = ET.SubElement(attrs, "key")
                ET.SubElement(key_el, "fifths").text = str(key_fifths)
                ET.SubElement(key_el, "mode").text = key_mode

                time_el = ET.SubElement(attrs, "time")
                ET.SubElement(time_el, "beats").text = beats
                ET.SubElement(time_el, "beat-type").text = beat_type

                clef = ET.SubElement(attrs, "clef")
                ET.SubElement(clef, "sign").text = "G"
                ET.SubElement(clef, "line").text = "2"

            for event in sorted(measure_map[measure_no], key=lambda n: (n.beat, n.voice)):
                note_el = ET.SubElement(measure_el, "note")

                if event.pitch is None:
                    ET.SubElement(note_el, "rest")
                else:
                    step, alter, octave = self._midi_to_pitch(event.pitch)
                    pitch_el = ET.SubElement(note_el, "pitch")
                    ET.SubElement(pitch_el, "step").text = step
                    if alter != 0:
                        ET.SubElement(pitch_el, "alter").text = str(alter)
                    ET.SubElement(pitch_el, "octave").text = str(octave)

                ET.SubElement(note_el, "duration").text = str(event.duration_divisions)
                ET.SubElement(note_el, "voice").text = str(event.voice)
                ET.SubElement(note_el, "type").text = DURATION_TO_TYPE.get(event.duration_name, "quarter")

                if event.tie_start:
                    ET.SubElement(note_el, "tie", type="start")
                if event.tie_stop:
                    ET.SubElement(note_el, "tie", type="stop")

                has_notations = bool(event.tie_start or event.tie_stop or event.slur_start_numbers or event.slur_stop_numbers or event.articulations)
                if has_notations:
                    notations = ET.SubElement(note_el, "notations")
                    if event.tie_start:
                        ET.SubElement(notations, "tied", type="start")
                    if event.tie_stop:
                        ET.SubElement(notations, "tied", type="stop")

                    for slur_num in event.slur_start_numbers:
                        ET.SubElement(notations, "slur", type="start", number=str(slur_num))
                    for slur_num in event.slur_stop_numbers:
                        ET.SubElement(notations, "slur", type="stop", number=str(slur_num))

                    if event.articulations:
                        arts = ET.SubElement(notations, "articulations")
                        for a in event.articulations:
                            name = a.lower()
                            if name == "STACCATO":
                                ET.SubElement(arts, "staccato")
                            elif name == "TENUTO":
                                ET.SubElement(arts, "tenuto")
                            elif name == "ACCENT":
                                ET.SubElement(arts, "accent")
                            else:
                                ET.SubElement(arts, "detached-legato")

        return score

    @staticmethod
    def _indent(elem: ET.Element, level: int = 0) -> None:
        i = "\n" + level * "  "
        if len(elem):
            if not elem.text or not elem.text.strip():
                elem.text = i + "  "
            for child in elem:
                TokenMusicXMLReconstructor._indent(child, level + 1)
            if not elem[-1].tail or not elem[-1].tail.strip():
                elem[-1].tail = i
        if level and (not elem.tail or not elem.tail.strip()):
            elem.tail = i

    def reconstruct(self, token_file: Path, output_musicxml: Path, output_tags_json: Optional[Path] = None, piece_id: Optional[str] = None) -> Tuple[Path, Path]:
        tokens = [line.strip() for line in token_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        globals_data, events, spans = self.parse_tokens(tokens)

        score = self.build_musicxml(globals_data, events)
        self._indent(score)
        output_musicxml.parent.mkdir(parents=True, exist_ok=True)
        ET.ElementTree(score).write(output_musicxml, encoding="utf-8", xml_declaration=True)

        tags_path = output_tags_json or output_musicxml.with_suffix(".tags.json")
        tags_payload = {
            "schema_version": "1.0",
            "piece_id": piece_id or output_musicxml.stem,
            "global": {
                "COMPOSER": str(globals_data.get("COMPOSER", "UNKNOWN")).upper().replace(" ", "_"),
                "GENRE": str(globals_data.get("GENRE", "UNKNOWN")).upper().replace(" ", "_"),
                "FORM": str(globals_data.get("FORM", "UNKNOWN")).upper().replace(" ", "_"),
                "ERA": str(globals_data.get("ERA", "UNKNOWN")).upper().replace(" ", "_"),
                "KEY": str(globals_data.get("KEY", "UNKNOWN")).upper().replace(" ", "_"),
                "TIME_SIGNATURE": str(globals_data.get("TIME_SIGNATURE", "4_4")).upper(),
                "INSTRUMENTATION": [str(i).upper().replace(" ", "_") for i in globals_data.get("INSTRUMENTATION", ["PIANO"])],
            },
            "spans": spans,
        }
        tags_path.write_text(json.dumps(tags_payload, indent=2), encoding="utf-8")

        return output_musicxml, tags_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Reconstruct MusicXML (+ tags JSON) from token sequence")
    parser.add_argument("--input", required=True, help="Input token text file")
    parser.add_argument("--output-musicxml", required=True, help="Output MusicXML path")
    parser.add_argument("--output-tags-json", default="", help="Optional output tags JSON path")
    parser.add_argument("--piece-id", default="", help="Optional piece id override")
    return parser


if __name__ == "__main__":
    args = build_parser().parse_args()
    recon = TokenMusicXMLReconstructor()
    musicxml_path, tags_path = recon.reconstruct(
        token_file=Path(args.input),
        output_musicxml=Path(args.output_musicxml),
        output_tags_json=Path(args.output_tags_json) if args.output_tags_json else None,
        piece_id=args.piece_id or None,
    )
    print(f"Wrote MusicXML: {musicxml_path}")
    print(f"Wrote tags JSON: {tags_path}")
