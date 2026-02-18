from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List


def validate_metadata_schema(metadata: Dict) -> List[str]:
    errors: List[str] = []
    if metadata.get("schema_version") != "1.0":
        errors.append("schema_version must be 1.0")
    if not isinstance(metadata.get("piece_id"), str) or not metadata["piece_id"].strip():
        errors.append("piece_id must be a non-empty string")

    global_section = metadata.get("global")
    required_global = ["COMPOSER", "GENRE", "FORM", "ERA", "KEY", "TIME_SIGNATURE", "INSTRUMENTATION"]
    if not isinstance(global_section, dict):
        errors.append("global must be an object")
    else:
        for key in required_global:
            if key not in global_section:
                errors.append(f"global.{key} is required")
        if "INSTRUMENTATION" in global_section and not isinstance(global_section["INSTRUMENTATION"], list):
            errors.append("global.INSTRUMENTATION must be an array of strings")

    seen = set()

    def walk(spans: List[Dict], parent: Dict | None = None):
        for span in spans:
            sid = span.get("id")
            if not sid:
                errors.append("span.id is required")
            elif sid in seen:
                errors.append(f"duplicate span id: {sid}")
            else:
                seen.add(sid)

            for endpoint in ("start", "end"):
                if endpoint not in span:
                    errors.append(f"span {sid} missing {endpoint}")

            if "start" in span and "end" in span:
                s = (span["start"].get("measure", 0), span["start"].get("beat", 0))
                e = (span["end"].get("measure", 0), span["end"].get("beat", 0))
                if s > e:
                    errors.append(f"span {sid} has start > end")
                if parent:
                    ps = (parent["start"].get("measure", 0), parent["start"].get("beat", 0))
                    pe = (parent["end"].get("measure", 0), parent["end"].get("beat", 0))
                    if not (ps <= s <= e <= pe):
                        errors.append(f"child span {sid} is not contained in parent {parent.get('id')}")

            children = span.get("children", [])
            if not isinstance(children, list):
                errors.append(f"span {sid} children must be list")
                continue
            walk(children, span)

    spans = metadata.get("spans", [])
    if not isinstance(spans, list):
        errors.append("spans must be a list")
    else:
        walk(spans)

    return errors


def major_to_minor_tokens(tokens: List[str]) -> List[str]:
    out = []
    for token in tokens:
        if token.startswith("<KEY:") and token.endswith("_MAJOR>"):
            out.append(token.replace("_MAJOR>", "_MINOR>"))
        else:
            out.append(token)
    return out


def inversion_tokens(tokens: List[str], pivot: int = 60) -> List[str]:
    out = []
    for token in tokens:
        if token.startswith("<PITCH:") and token.endswith(">"):
            try:
                pitch = int(token[len("<PITCH:") : -1])
                inv = max(0, min(127, 2 * pivot - pitch))
                out.append(f"<PITCH:{inv}>")
            except ValueError:
                out.append(token)
        else:
            out.append(token)
    return out


def fugueify_stub(tokens: List[str]) -> List[str]:
    return ["<TRANSFORM:FUGUEIFY>"] + tokens


def apply_transform(tokens: List[str], transform: str) -> List[str]:
    normalized = transform.strip().upper()
    if normalized == "MAJOR_TO_MINOR":
        return major_to_minor_tokens(tokens)
    if normalized == "INVERSION":
        return inversion_tokens(tokens)
    if normalized == "FUGUEIFY":
        return fugueify_stub(tokens)
    return [f"<TRANSFORM:{normalized}>"] + tokens


def cmd_validate(args: argparse.Namespace) -> None:
    metadata = json.loads(Path(args.tags_json).read_text(encoding="utf-8"))
    errors = validate_metadata_schema(metadata)
    if errors:
        print("INVALID")
        for err in errors:
            print(f"- {err}")
        raise SystemExit(1)
    print("VALID")


def cmd_transform(args: argparse.Namespace) -> None:
    input_path = Path(args.input)
    output_path = Path(args.output)
    tokens = [line.strip() for line in input_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    transformed = apply_transform(tokens, args.transform)
    output_path.write_text("\n".join(transformed) + "\n", encoding="utf-8")
    print(f"Wrote transformed tokens to {output_path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Preprocessing and deterministic transform tools")
    sub = parser.add_subparsers(dest="command", required=True)

    p_validate = sub.add_parser("validate", help="Validate tags JSON")
    p_validate.add_argument("--tags-json", required=True)
    p_validate.set_defaults(func=cmd_validate)

    p_transform = sub.add_parser("transform", help="Apply deterministic transform to token sequence")
    p_transform.add_argument("--input", required=True)
    p_transform.add_argument("--transform", required=True)
    p_transform.add_argument("--output", required=True)
    p_transform.set_defaults(func=cmd_transform)

    return parser


if __name__ == "__main__":
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)
