from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass
class VoiceRangeRule:
    voice: int
    min_pitch: int
    max_pitch: int


class HybridConstraintEngine:
    """
    Deterministic constraint + transform layer that can be used during generation.
    This layer is model-agnostic and operates on token streams.
    """

    def __init__(self, voice_ranges: Optional[List[VoiceRangeRule]] = None):
        self.voice_ranges = voice_ranges or [
            VoiceRangeRule(1, 48, 84),
            VoiceRangeRule(2, 40, 76),
            VoiceRangeRule(3, 36, 69),
            VoiceRangeRule(4, 28, 60),
        ]

    @staticmethod
    def _parse_pitch(token: str) -> Optional[int]:
        if token.startswith("<PITCH:") and token.endswith(">"):
            try:
                return int(token[len("<PITCH:") : -1])
            except ValueError:
                return None
        return None

    @staticmethod
    def _parse_voice(token: str) -> Optional[int]:
        if token.startswith("<VOICE:") and token.endswith(">"):
            try:
                return int(token[len("<VOICE:") : -1])
            except ValueError:
                return None
        return None

    @staticmethod
    def _is_span_boundary(token: str) -> bool:
        return token.endswith("_START>") or token.endswith("_END>")

    def enforce_voice_ranges(self, tokens: List[str]) -> List[str]:
        out: List[str] = []
        active_voice = 1
        range_map: Dict[int, Tuple[int, int]] = {
            r.voice: (r.min_pitch, r.max_pitch) for r in self.voice_ranges
        }

        for token in tokens:
            voice = self._parse_voice(token)
            if voice is not None:
                active_voice = voice
                out.append(token)
                continue

            pitch = self._parse_pitch(token)
            if pitch is None:
                out.append(token)
                continue

            min_pitch, max_pitch = range_map.get(active_voice, (0, 127))
            clamped = max(min_pitch, min(max_pitch, pitch))
            out.append(f"<PITCH:{clamped}>")

        return out

    def avoid_parallel_fifths_stub(self, tokens: List[str]) -> List[str]:
        # Placeholder deterministic pass. In production, this should decode
        # per-time-slice vertical sonorities and apply contrapuntal checks.
        return tokens

    def apply_region_transform(
        self,
        tokens: List[str],
        start_measure: int,
        end_measure: int,
        transform_name: str,
    ) -> List[str]:
        in_region = False
        current_measure = 1
        result: List[str] = []

        for token in tokens:
            if token.startswith("<MEASURE:") and token.endswith(">"):
                try:
                    current_measure = int(token[len("<MEASURE:") : -1])
                except ValueError:
                    pass
                in_region = start_measure <= current_measure <= end_measure

            if in_region and transform_name == "MAJOR_TO_MINOR" and token.startswith("<KEY:") and token.endswith("_MAJOR>"):
                result.append(token.replace("_MAJOR>", "_MINOR>"))
            else:
                result.append(token)

        return result

    def run_generation_postprocess(
        self,
        tokens: List[str],
        transform_tokens: Optional[List[str]] = None,
    ) -> List[str]:
        transform_tokens = transform_tokens or []
        out = list(tokens)

        if "<TRANSFORM:MAJOR_TO_MINOR>" in transform_tokens:
            out = [t.replace("_MAJOR>", "_MINOR>") if t.startswith("<KEY:") and t.endswith("_MAJOR>") else t for t in out]

        if "<TRANSFORM:INVERSION>" in transform_tokens:
            pivot = 60
            inv = []
            for t in out:
                p = self._parse_pitch(t)
                if p is None:
                    inv.append(t)
                else:
                    inv.append(f"<PITCH:{max(0, min(127, 2 * pivot - p))}>")
            out = inv

        out = self.enforce_voice_ranges(out)
        out = self.avoid_parallel_fifths_stub(out)
        return out
