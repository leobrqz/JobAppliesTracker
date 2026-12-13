"""Intelligent knowledge memory.

Local, deterministic helpers (retrieval, duplicates, conflicts, suggestions)
plus an opt-in OpenAI embeddings client whose vectors are cached in SQLite.
"""
from app.ai.memory import embeddings, quality, retrieval, suggest

__all__ = ["embeddings", "quality", "retrieval", "suggest"]
