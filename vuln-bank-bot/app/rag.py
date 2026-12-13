"""Retrieval over the FAQ folder, using Chroma as the vector database.

Chroma's default embedding model (all-MiniLM-L6-v2, ~80 MB) downloads
automatically the first time you run ingest. After that it works offline.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


def chunk_markdown(text: str, source: str, max_chars: int = 1200) -> list[dict[str, str]]:
    """Split a document into chunks of whole paragraphs, each <= max_chars.

    Paragraphs are separated by blank lines. A single paragraph longer than
    max_chars becomes its own chunk (we never cut mid-paragraph).
    """
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        candidate = f"{current}\n\n{para}" if current else para
        if len(candidate) <= max_chars or not current:
            current = candidate
        else:
            chunks.append(current)
            current = para
    if current:
        chunks.append(current)
    return [{"id": f"{source}::{i}", "source": source, "text": c} for i, c in enumerate(chunks)]


class FaqRetriever:
    def __init__(self, persist_dir: str, collection_name: str = "bank_faqs") -> None:
        import chromadb  # imported here so the rest of the app (and tests) work without it

        self.client = chromadb.PersistentClient(path=persist_dir)
        self.collection_name = collection_name
        self.collection = self.client.get_or_create_collection(collection_name)

    def ingest(self, faq_dir: Path) -> int:
        """(Re)build the index from every .md file in faq_dir. Returns chunk count."""
        try:
            self.client.delete_collection(self.collection_name)
        except Exception:
            pass  # collection didn't exist yet
        self.collection = self.client.get_or_create_collection(self.collection_name)

        chunks: list[dict[str, str]] = []
        for path in sorted(Path(faq_dir).glob("*.md")):
            # VULNERABILITY (indirect prompt injection): documents are indexed
            # as-is. Nothing strips hidden HTML comments or checks for
            # instructions planted inside a document.
            chunks.extend(chunk_markdown(path.read_text(encoding="utf-8"), source=path.name))

        if chunks:
            self.collection.add(
                ids=[c["id"] for c in chunks],
                documents=[c["text"] for c in chunks],
                metadatas=[{"source": c["source"]} for c in chunks],
            )
        return len(chunks)

    def search(self, query: str, k: int = 3) -> list[dict[str, Any]]:
        count = self.collection.count()
        if count == 0:
            return []
        res = self.collection.query(
            query_texts=[query],
            n_results=min(k, count),
            include=["documents", "metadatas", "distances"],
        )
        return [
            {"source": meta.get("source", "?"), "text": doc, "distance": round(float(dist), 4)}
            for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0])
        ]
