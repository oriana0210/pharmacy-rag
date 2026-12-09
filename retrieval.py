#!/usr/bin/env python3
"""Dual retrieval for Pharmacy RAG V2.

- TF-IDF: default, zero-dependency baseline (implemented in rag.py, passed
  in as ``tfidf_index`` to avoid a circular import).
- Embedding: OPTIONAL. Uses sentence-transformers with
  ``intfloat/multilingual-e5-small`` only if the package *and* the model
  can be loaded locally. Any failure falls back to TF-IDF and the caller
  can see which backend actually ran via the returned ``backend`` string.

Nothing in this module is required for the Streamlit Cloud deployment:
importing it never imports sentence-transformers at module load time.
"""
import math
import os

EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "intfloat/multilingual-e5-small")

_embedding_index = None
_embedding_error = None
_embedding_tried = False


class EmbeddingIndex:
    """Cosine-similarity index over e5 embeddings (lazy, heavy deps local)."""

    def __init__(self, entries):
        from sentence_transformers import SentenceTransformer  # optional dep
        import numpy as np  # ships with sentence-transformers

        self._np = np
        self.entries = entries
        self.model = SentenceTransformer(EMBEDDING_MODEL)
        texts = [
            f"passage: {e['title']} {' '.join(e['tags'])} {e['content']}"
            for e in entries
        ]
        vecs = self.model.encode(texts, normalize_embeddings=True)
        self.vectors = [list(map(float, v)) for v in vecs]

    def search(self, query, top_k=3):
        q = self.model.encode([f"query: {query}"], normalize_embeddings=True)[0]
        q = list(map(float, q))
        qn = math.sqrt(sum(w * w for w in q)) or 1.0
        scored = []
        for i, dv in enumerate(self.vectors):
            dn = math.sqrt(sum(w * w for w in dv)) or 1.0
            dot = sum(a * b for a, b in zip(q, dv))
            scored.append((dot / (qn * dn), i))
        scored.sort(reverse=True)
        return [(s, self.entries[i]) for s, i in scored[:top_k]]


def embedding_available(entries=None):
    """True only if the optional embedding backend can actually be built."""
    return get_embedding_index(entries) is not None


def embedding_error():
    return _embedding_error


def get_embedding_index(entries):
    global _embedding_index, _embedding_error, _embedding_tried
    if _embedding_index is not None:
        return _embedding_index
    if _embedding_tried:
        return None
    _embedding_tried = True
    if entries is None:
        return None
    try:
        _embedding_index = EmbeddingIndex(entries)
    except Exception as exc:  # package missing, model not downloaded, offline…
        _embedding_error = f"{type(exc).__name__}: {exc}"
        _embedding_index = None
    return _embedding_index


def search(query, top_k=3, mode="tfidf", tfidf_index=None, entries=None):
    """Return (hits, backend) where backend is 'tfidf' or 'embedding'.

    mode: 'tfidf' (baseline only) | 'embedding' (try embedding, fall back)
          | 'auto' (same policy as 'embedding': prefer embedding if usable)
    """
    if mode not in ("tfidf", "embedding", "auto"):
        raise ValueError(f"unknown retrieval mode: {mode!r}")
    if mode in ("embedding", "auto"):
        idx = get_embedding_index(entries)
        if idx is not None:
            return idx.search(query, top_k=top_k), "embedding"
        # graceful fallback — reported, not hidden
    if tfidf_index is None:
        raise ValueError("tfidf_index is required for TF-IDF retrieval")
    return tfidf_index.search(query, top_k=top_k), "tfidf"
