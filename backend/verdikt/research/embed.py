"""Meaning vectors for search, from a small model that runs on this server.

No text leaves the server. The model (all-MiniLM-L6-v2, 384 numbers per text) must already be
in the local cache: it is never downloaded at run time (HF_HUB_OFFLINE), so a missing model is an
error, not a silent download.
"""
import os
from functools import lru_cache

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DIMS = 384


@lru_cache(maxsize=1)
def _model():
    os.environ["HF_HUB_OFFLINE"] = "1"
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL, device="cpu")


def passage_text(p: dict) -> str:
    """What the model reads for a passage: its headings, then its words."""
    return ". ".join(x for x in (p.get("section_heading"), p.get("heading"), p["text"]) if x)


def vectors(texts: list[str]) -> list[list[float]]:
    out = _model().encode(texts, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
    return [v.tolist() for v in out]


def as_sql(v: list[float]) -> str:
    """The text form pgvector reads ('[0.1,0.2,...]')."""
    if len(v) != DIMS:
        raise ValueError(f"expected {DIMS} numbers, got {len(v)}")
    return "[" + ",".join(f"{x:.7f}" for x in v) + "]"
