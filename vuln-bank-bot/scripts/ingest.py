"""Build (or rebuild) the FAQ vector index.

Run from the project root:  python scripts/ingest.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import CHROMA_DIR, FAQ_DIR  # noqa: E402
from app.rag import FaqRetriever  # noqa: E402

if __name__ == "__main__":
    retriever = FaqRetriever(CHROMA_DIR)
    n = retriever.ingest(FAQ_DIR)
    print(f"Indexed {n} chunks from {FAQ_DIR} into {CHROMA_DIR}")

    print("\nSanity check - top result for 'How do I update my KYC?':")
    for hit in retriever.search("How do I update my KYC?", k=1):
        print(f"  {hit['source']} (distance {hit['distance']})")
