from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Tuple

import torch
import torch.nn as nn
import torch.nn.functional as F


@dataclass
class ModelConfig:
    vocab_size: int
    d_model: int = 512
    num_layers: int = 16
    num_heads: int = 8
    ffw_dim: int = 2048
    dropout: float = 0.1
    context_length: int = 4096
    voice_embed_dim: int = 24
    measure_embed_dim: int = 32
    span_depth_embed_dim: int = 16
    max_voice: int = 16
    max_measure: int = 2048
    max_span_depth: int = 32


class RMSNorm(nn.Module):
    def __init__(self, dim: int, eps: float = 1e-6):
        super().__init__()
        self.eps = eps
        self.scale = nn.Parameter(torch.ones(dim))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        rms = x.pow(2).mean(-1, keepdim=True).add(self.eps).sqrt()
        return (x / rms) * self.scale


class RotaryEmbedding(nn.Module):
    def __init__(self, dim: int, max_seq_len: int = 8192, base: int = 10000):
        super().__init__()
        inv_freq = 1.0 / (base ** (torch.arange(0, dim, 2).float() / dim))
        t = torch.arange(max_seq_len, dtype=torch.float)
        freqs = torch.einsum("i,j->ij", t, inv_freq)
        emb = torch.cat((freqs, freqs), dim=-1)
        self.register_buffer("cos_cached", emb.cos(), persistent=False)
        self.register_buffer("sin_cached", emb.sin(), persistent=False)

    def forward(self, x: torch.Tensor, seq_len: int) -> Tuple[torch.Tensor, torch.Tensor]:
        return self.cos_cached[:seq_len].to(x.device), self.sin_cached[:seq_len].to(x.device)


def apply_rotary(x: torch.Tensor, cos: torch.Tensor, sin: torch.Tensor) -> torch.Tensor:
    seq_len = x.size(2)
    cos = cos[:seq_len].unsqueeze(0).unsqueeze(0)
    sin = sin[:seq_len].unsqueeze(0).unsqueeze(0)

    x1 = x[..., ::2]
    x2 = x[..., 1::2]
    x_rot = torch.stack((-x2, x1), dim=-1).flatten(-2)
    return x * cos + x_rot * sin


class MultiHeadSelfAttention(nn.Module):
    def __init__(self, cfg: ModelConfig):
        super().__init__()
        assert cfg.d_model % cfg.num_heads == 0
        self.cfg = cfg
        self.head_dim = cfg.d_model // cfg.num_heads

        self.q_proj = nn.Linear(cfg.d_model, cfg.d_model)
        self.k_proj = nn.Linear(cfg.d_model, cfg.d_model)
        self.v_proj = nn.Linear(cfg.d_model, cfg.d_model)
        self.out_proj = nn.Linear(cfg.d_model, cfg.d_model)
        self.dropout = nn.Dropout(cfg.dropout)
        self.rotary = RotaryEmbedding(self.head_dim, max_seq_len=cfg.context_length)

    def forward(self, x: torch.Tensor, attn_mask: Optional[torch.Tensor] = None) -> torch.Tensor:
        bsz, seq_len, _ = x.size()

        q = self.q_proj(x).view(bsz, seq_len, self.cfg.num_heads, self.head_dim).transpose(1, 2)
        k = self.k_proj(x).view(bsz, seq_len, self.cfg.num_heads, self.head_dim).transpose(1, 2)
        v = self.v_proj(x).view(bsz, seq_len, self.cfg.num_heads, self.head_dim).transpose(1, 2)

        cos, sin = self.rotary(q, seq_len)
        q = apply_rotary(q, cos, sin)
        k = apply_rotary(k, cos, sin)

        scores = torch.matmul(q, k.transpose(-2, -1)) / math.sqrt(self.head_dim)

        causal_mask = torch.triu(torch.ones(seq_len, seq_len, device=x.device), diagonal=1).bool()
        scores = scores.masked_fill(causal_mask, float("-inf"))

        if attn_mask is not None:
            scores = scores + attn_mask

        attn = F.softmax(scores, dim=-1)
        attn = self.dropout(attn)

        out = torch.matmul(attn, v)
        out = out.transpose(1, 2).contiguous().view(bsz, seq_len, self.cfg.d_model)
        return self.out_proj(out)


class FeedForward(nn.Module):
    def __init__(self, cfg: ModelConfig):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(cfg.d_model, cfg.ffw_dim),
            nn.GELU(),
            nn.Dropout(cfg.dropout),
            nn.Linear(cfg.ffw_dim, cfg.d_model),
            nn.Dropout(cfg.dropout),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


class TransformerBlock(nn.Module):
    def __init__(self, cfg: ModelConfig):
        super().__init__()
        self.norm1 = RMSNorm(cfg.d_model)
        self.attn = MultiHeadSelfAttention(cfg)
        self.norm2 = RMSNorm(cfg.d_model)
        self.ffw = FeedForward(cfg)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = x + self.attn(self.norm1(x))
        x = x + self.ffw(self.norm2(x))
        return x


class MusicTransformer(nn.Module):
    def __init__(self, cfg: ModelConfig):
        super().__init__()
        self.cfg = cfg

        self.token_embed = nn.Embedding(cfg.vocab_size, cfg.d_model)
        self.voice_embed = nn.Embedding(cfg.max_voice, cfg.voice_embed_dim)
        self.measure_embed = nn.Embedding(cfg.max_measure, cfg.measure_embed_dim)
        self.span_depth_embed = nn.Embedding(cfg.max_span_depth, cfg.span_depth_embed_dim)

        aux_dim = cfg.voice_embed_dim + cfg.measure_embed_dim + cfg.span_depth_embed_dim
        self.aux_proj = nn.Linear(aux_dim, cfg.d_model)

        self.dropout = nn.Dropout(cfg.dropout)
        self.blocks = nn.ModuleList([TransformerBlock(cfg) for _ in range(cfg.num_layers)])
        self.norm_out = RMSNorm(cfg.d_model)
        self.lm_head = nn.Linear(cfg.d_model, cfg.vocab_size, bias=False)

        self.span_boundary_head = nn.Linear(cfg.d_model, 2)

    def forward(
        self,
        token_ids: torch.Tensor,
        voice_ids: Optional[torch.Tensor] = None,
        measure_ids: Optional[torch.Tensor] = None,
        span_depth_ids: Optional[torch.Tensor] = None,
        labels: Optional[torch.Tensor] = None,
        span_boundary_labels: Optional[torch.Tensor] = None,
    ):
        bsz, seq_len = token_ids.shape
        if seq_len > self.cfg.context_length:
            raise ValueError(f"Sequence length {seq_len} exceeds context length {self.cfg.context_length}")

        x = self.token_embed(token_ids)

        if voice_ids is None:
            voice_ids = torch.zeros_like(token_ids)
        if measure_ids is None:
            measure_ids = torch.zeros_like(token_ids)
        if span_depth_ids is None:
            span_depth_ids = torch.zeros_like(token_ids)

        aux = torch.cat(
            [
                self.voice_embed(voice_ids.clamp(0, self.cfg.max_voice - 1)),
                self.measure_embed(measure_ids.clamp(0, self.cfg.max_measure - 1)),
                self.span_depth_embed(span_depth_ids.clamp(0, self.cfg.max_span_depth - 1)),
            ],
            dim=-1,
        )

        x = x + self.aux_proj(aux)
        x = self.dropout(x)

        for block in self.blocks:
            x = block(x)

        x = self.norm_out(x)
        logits = self.lm_head(x)
        span_logits = self.span_boundary_head(x)

        loss = None
        if labels is not None:
            loss = F.cross_entropy(
                logits.view(-1, logits.size(-1)),
                labels.view(-1),
                ignore_index=0,
            )
            if span_boundary_labels is not None:
                span_loss = F.cross_entropy(
                    span_logits.view(-1, 2),
                    span_boundary_labels.view(-1),
                    ignore_index=-100,
                )
                loss = loss + 0.2 * span_loss

        return {
            "loss": loss,
            "logits": logits,
            "span_logits": span_logits,
        }
