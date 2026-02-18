from __future__ import annotations

import argparse
import subprocess
from pathlib import Path
from typing import List


def build_audiveris_command(audiveris_bin: Path, input_image: Path, output_dir: Path) -> List[str]:
    return [
        str(audiveris_bin),
        "-batch",
        "-export",
        "-output",
        str(output_dir),
        str(input_image),
    ]


def run_omr(audiveris_bin: Path, input_image: Path, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    cmd = build_audiveris_command(audiveris_bin, input_image, output_dir)
    subprocess.run(cmd, check=True)

    # Audiveris typically exports to *.mxl; this utility leaves post-conversion to caller.
    exported = sorted(output_dir.glob("*.mxl")) + sorted(output_dir.glob("*.xml"))
    if not exported:
        raise FileNotFoundError("No Audiveris output file found")
    return exported[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="Audiveris OMR integration helper")
    parser.add_argument("--audiveris", required=True, help="Path to Audiveris executable")
    parser.add_argument("--input-image", required=True, help="Image/PDF path for OMR")
    parser.add_argument("--output-dir", required=True, help="Directory for exported MusicXML/MXL")
    args = parser.parse_args()

    result = run_omr(Path(args.audiveris), Path(args.input_image), Path(args.output_dir))
    print(f"Audiveris output: {result}")


if __name__ == "__main__":
    main()
