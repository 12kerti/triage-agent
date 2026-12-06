"""RAG module: load runbooks into a lightweight vector store and expose semantic search.

Uses Gemini's text-embedding model for embeddings and numpy for cosine similarity.
This avoids heavy native dependencies (ChromaDB, sentence-transformers) that don't
compile on Python 3.14, while keeping the same RAG architecture.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import numpy as np
from dotenv import load_dotenv
from google import genai

load_dotenv()

_RUNBOOKS_DIR = Path(__file__).resolve().parent.parent / "data" / "runbooks"
_INDEX_PATH = Path(__file__).resolve().parent.parent / "vector_store.json"

# Singleton store
_store: _VectorStore | None = None


class _VectorStore:
    """Minimal in-memory vector store backed by numpy cosine similarity."""

    def __init__(self):
        self.documents: list[str] = []
        self.metadatas: list[dict[str, Any]] = []
        self.embeddings: np.ndarray | None = None  # shape (n, dim)

    def add(self, documents: list[str], metadatas: list[dict], embeddings: list[list[float]]):
        self.documents.extend(documents)
        self.metadatas.extend(metadatas)
        new_emb = np.array(embeddings, dtype=np.float32)
        if self.embeddings is None:
            self.embeddings = new_emb
        else:
            self.embeddings = np.vstack([self.embeddings, new_emb])

    def query(self, query_embedding: list[float], n_results: int = 3) -> list[dict]:
        if self.embeddings is None or len(self.documents) == 0:
            return []
        q = np.array(query_embedding, dtype=np.float32)
        # Cosine similarity
        norms = np.linalg.norm(self.embeddings, axis=1) * np.linalg.norm(q)
        norms = np.where(norms == 0, 1e-10, norms)
        similarities = self.embeddings @ q / norms
        top_k = min(n_results, len(self.documents))
        indices = np.argsort(similarities)[::-1][:top_k]
        return [
            {
                "text": self.documents[i],
                "score": float(similarities[i]),
                **self.metadatas[i],
            }
            for i in indices
        ]

    def to_dict(self) -> dict:
        return {
            "documents": self.documents,
            "metadatas": self.metadatas,
            "embeddings": self.embeddings.tolist() if self.embeddings is not None else [],
        }

    @classmethod
    def from_dict(cls, data: dict) -> _VectorStore:
        store = cls()
        store.documents = data.get("documents", [])
        store.metadatas = data.get("metadatas", [])
        emb = data.get("embeddings", [])
        store.embeddings = np.array(emb, dtype=np.float32) if emb else None
        return store


def _get_embedding(texts: list[str]) -> list[list[float]]:
    """Get embeddings via Gemini's text-embedding model."""
    api_key = os.getenv("LLM_API_KEY", "")
    if not api_key:
        raise RuntimeError(
            "LLM_API_KEY not set. Get a free key from https://aistudio.google.com/apikey"
        )
    client = genai.Client(api_key=api_key)
    result = client.models.embed_content(
        model="gemini-embedding-001",
        contents=texts,
    )
    return [list(e.values) for e in result.embeddings]


def _split_runbook(text: str, source_file: str) -> list[dict]:
    """Split a runbook markdown into individual rule chunks."""
    chunks: list[dict] = []
    sections = re.split(r"(?=^## )", text, flags=re.MULTILINE)
    for section in sections:
        section = section.strip()
        if not section or section.startswith("# ") and not section.startswith("## "):
            continue
        header_match = re.match(r"## (.+)", section)
        rule_id_match = re.search(r"(SEC-\d+|API-\d+)", section)
        chunks.append(
            {
                "text": section,
                "metadata": {
                    "source": source_file,
                    "rule_id": rule_id_match.group(1) if rule_id_match else "UNKNOWN",
                    "heading": header_match.group(1).strip() if header_match else "",
                },
            }
        )
    return chunks


def _get_store() -> _VectorStore:
    """Return the vector store, loading from disk or building from runbooks."""
    global _store
    if _store is not None:
        return _store

    # Try loading from disk
    if _INDEX_PATH.exists():
        try:
            data = json.loads(_INDEX_PATH.read_text(encoding="utf-8"))
            _store = _VectorStore.from_dict(data)
            if _store.documents:
                return _store
        except Exception:
            pass

    # Build from runbooks
    _store = _VectorStore()
    all_chunks: list[dict] = []
    for md_file in sorted(_RUNBOOKS_DIR.glob("*.md")):
        content = md_file.read_text(encoding="utf-8")
        all_chunks.extend(_split_runbook(content, md_file.name))

    if all_chunks:
        texts = [c["text"] for c in all_chunks]
        metadatas = [c["metadata"] for c in all_chunks]
        embeddings = _get_embedding(texts)
        _store.add(texts, metadatas, embeddings)
        # Persist to disk
        _INDEX_PATH.write_text(
            json.dumps(_store.to_dict()), encoding="utf-8"
        )

    return _store


def search_runbooks(query: str, n_results: int = 3) -> list[dict]:
    """Semantic search over indexed runbook rules.

    Returns a list of dicts with keys: text, rule_id, source, heading.
    """
    store = _get_store()
    query_emb = _get_embedding([query])[0]
    results = store.query(query_emb, n_results=n_results)
    return [
        {
            "text": r["text"],
            "rule_id": r.get("rule_id", ""),
            "source": r.get("source", ""),
            "heading": r.get("heading", ""),
        }
        for r in results
    ]


def reset_collection() -> None:
    """Delete the index and re-build from runbooks."""
    global _store
    _store = None
    if _INDEX_PATH.exists():
        _INDEX_PATH.unlink()
    _get_store()
