from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List

from preprocess import apply_transform, validate_metadata_schema
from reconstructor import TokenMusicXMLReconstructor
from tokenizer import MusicTokenizer, TagRegistry


def _read_tokens(path: Path) -> List[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_tokens(path: Path, tokens: List[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(tokens) + "\n", encoding="utf-8")


def run_pipeline(args: argparse.Namespace) -> int:
    try:
        input_tokens = Path(args.input)
        transformed_tokens = Path(args.transformed_tokens)
        output_musicxml = Path(args.output_musicxml)
        output_tags = Path(args.output_tags_json)
        registry_path = Path(args.registry)

        raw_tokens = _read_tokens(input_tokens)
        transformed = apply_transform(raw_tokens, args.transform)
        _write_tokens(transformed_tokens, transformed)

        reconstructor = TokenMusicXMLReconstructor()
        xml_path, tags_path = reconstructor.reconstruct(
            token_file=transformed_tokens,
            output_musicxml=output_musicxml,
            output_tags_json=output_tags,
            piece_id=args.piece_id or None,
        )

        metadata = json.loads(tags_path.read_text(encoding="utf-8"))
        schema_errors = validate_metadata_schema(metadata)
        if schema_errors:
            raise ValueError("Reconstructed tags JSON failed validation: " + " | ".join(schema_errors))

        tokenizer = MusicTokenizer(TagRegistry(registry_path))
        roundtrip_tokens = tokenizer.encode_piece(xml_path, tags_path)
        if len(roundtrip_tokens) == 0:
            raise ValueError("Round-trip integrity check produced zero tokens")

        result = {
            "ok": True,
            "transform": args.transform,
            "input_tokens": str(input_tokens),
            "transformed_tokens": str(transformed_tokens),
            "output_musicxml": str(xml_path),
            "output_tags_json": str(tags_path),
            "roundtrip_token_count": len(roundtrip_tokens),
            "integrity": "voice/measure/span parseable",
        }
        print(json.dumps(result))
        return 0
    except Exception as exc:
        result = {
            "ok": False,
            "error": str(exc),
        }
        print(json.dumps(result), file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run transform -> reconstruct -> integrity checks")
    parser.add_argument("--input", required=True, help="Input token file")
    parser.add_argument("--transform", required=True, help="Transform name")
    parser.add_argument("--transformed-tokens", required=True, help="Output transformed token file")
    parser.add_argument("--output-musicxml", required=True, help="Output MusicXML file")
    parser.add_argument("--output-tags-json", required=True, help="Output tags JSON file")
    parser.add_argument("--registry", required=True, help="Path to tag_registry.json")
    parser.add_argument("--piece-id", default="", help="Optional piece id")
    return parser


if __name__ == "__main__":
    parsed = build_parser().parse_args()
    raise SystemExit(run_pipeline(parsed))
