from __future__ import annotations

from pathlib import Path
from typing import Dict, List

import torch
from torch.utils.data import Dataset


class TokenSequenceDataset(Dataset):
    def __init__(self, token_files: List[Path], vocab: Dict[str, int], context_length: int = 1024):
        self.token_files = token_files
        self.vocab = vocab
        self.context_length = context_length
        self.pad_id = vocab.get("<PAD>", 0)
        self.unk_id = vocab.get("<UNK>", 1)

        self.samples: List[List[int]] = []
        for token_file in token_files:
            token_ids = self._load_token_ids(token_file)
            self.samples.extend(self._chunk(token_ids))

    def _load_token_ids(self, token_file: Path) -> List[int]:
        tokens = [line.strip() for line in token_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        return [self.vocab.get(tok, self.unk_id) for tok in tokens]

    def _chunk(self, token_ids: List[int]) -> List[List[int]]:
        if len(token_ids) < 2:
            return []
        window = self.context_length + 1
        chunks = []
        for start in range(0, len(token_ids) - 1, self.context_length):
            chunk = token_ids[start : start + window]
            if len(chunk) < 2:
                continue
            if len(chunk) < window:
                chunk = chunk + [self.pad_id] * (window - len(chunk))
            chunks.append(chunk)
        return chunks

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, index: int):
        chunk = self.samples[index]
        x = torch.tensor(chunk[:-1], dtype=torch.long)
        y = torch.tensor(chunk[1:], dtype=torch.long)
        return x, y


def discover_token_files(dataset_dir: Path) -> List[Path]:
    return sorted(dataset_dir.glob("**/*.tokens.txt"))
