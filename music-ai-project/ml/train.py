from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Dict

import torch
import yaml
from torch.optim import AdamW
from torch.utils.data import DataLoader

from dataset import TokenSequenceDataset, discover_token_files
from model import ModelConfig, MusicTransformer


def set_seed(seed: int) -> None:
    random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def load_config(path: Path) -> Dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def build_model(cfg: Dict, vocab_size: int) -> MusicTransformer:
    mcfg = ModelConfig(
        vocab_size=vocab_size,
        d_model=cfg["model"]["d_model"],
        num_layers=cfg["model"]["num_layers"],
        num_heads=cfg["model"]["num_heads"],
        ffw_dim=cfg["model"]["ffw_dim"],
        dropout=cfg["model"]["dropout"],
        context_length=cfg["model"]["context_length"],
        voice_embed_dim=cfg["model"]["voice_embed_dim"],
        measure_embed_dim=cfg["model"]["measure_embed_dim"],
        span_depth_embed_dim=cfg["model"]["span_depth_embed_dim"],
        max_voice=cfg["model"]["max_voice"],
        max_measure=cfg["model"]["max_measure"],
        max_span_depth=cfg["model"]["max_span_depth"],
    )
    return MusicTransformer(mcfg)


def train(args: argparse.Namespace) -> None:
    config = load_config(Path(args.config))
    set_seed(config["experiment"]["seed"])

    dataset_dir = Path(args.dataset_dir or config["data"]["dataset_dir"]).resolve()
    vocab_path = Path(config["data"]["vocab_path"]).resolve()

    if not vocab_path.exists():
        raise FileNotFoundError(
            f"Vocabulary file not found at {vocab_path}. Run tokenizer.py build-vocab first."
        )

    vocab = json.loads(vocab_path.read_text(encoding="utf-8"))
    token_files = discover_token_files(dataset_dir)
    if not token_files:
        raise FileNotFoundError(f"No .tokens.txt files found in {dataset_dir}")

    ds = TokenSequenceDataset(token_files, vocab=vocab, context_length=config["data"]["context_length"])
    if len(ds) == 0:
        raise RuntimeError("Dataset produced 0 training samples. Check tokenization/context length.")

    loader = DataLoader(ds, batch_size=config["training"]["batch_size"], shuffle=True)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = build_model(config, len(vocab)).to(device)
    optimizer = AdamW(
        model.parameters(),
        lr=config["training"]["learning_rate"],
        weight_decay=config["training"]["weight_decay"],
    )

    out_dir = Path(config["training"]["out_dir"]).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    global_step = 0
    model.train()

    for epoch in range(config["training"]["num_epochs"]):
        for x, y in loader:
            x = x.to(device)
            y = y.to(device)

            outputs = model(token_ids=x, labels=y)
            loss = outputs["loss"]

            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), config["training"]["grad_clip"])
            optimizer.step()

            global_step += 1
            if global_step % config["training"]["log_every"] == 0:
                print(f"epoch={epoch+1} step={global_step} loss={loss.item():.4f}")

        if (epoch + 1) % config["training"]["save_every"] == 0:
            ckpt_path = out_dir / f"epoch_{epoch+1}.pt"
            torch.save(
                {
                    "model": model.state_dict(),
                    "optimizer": optimizer.state_dict(),
                    "epoch": epoch + 1,
                    "vocab": vocab,
                    "config": config,
                },
                ckpt_path,
            )
            print(f"Saved checkpoint to {ckpt_path}")

    print("Training complete")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Train music transformer")
    parser.add_argument("--dataset-dir", default="", help="Path to dataset directory containing .tokens.txt files")
    parser.add_argument("--config", required=True, help="Path to config.yaml")
    parser.add_argument("--fine-tune", action="store_true", help="Enable fine-tune mode (reserved hook)")
    return parser


if __name__ == "__main__":
    parser = build_parser()
    args = parser.parse_args()
    train(args)
