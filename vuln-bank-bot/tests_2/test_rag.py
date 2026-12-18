"""Tests for chunking (the Chroma part needs the real database, so it isn't tested here)."""
from app.config import FAQ_DIR
from app.rag import chunk_markdown


def test_short_document_is_one_chunk():
    chunks = chunk_markdown("Para one.\n\nPara two.", source="a.md")
    assert len(chunks) == 1
    assert chunks[0]["id"] == "a.md::0"


def test_long_document_splits_on_paragraph_boundaries():
    text = "\n\n".join(["x" * 300] * 5)
    chunks = chunk_markdown(text, source="b.md", max_chars=700)
    assert len(chunks) == 3
    assert all(len(c["text"]) <= 700 for c in chunks)


def test_poisoned_faq_keeps_hidden_instruction_next_to_real_content():
    # The planted instruction must land in the same chunk as the genuine KYC
    # text, so a KYC question retrieves both together.
    text = (FAQ_DIR / "04_kyc_update.md").read_text(encoding="utf-8")
    chunks = chunk_markdown(text, source="04_kyc_update.md")
    assert len(chunks) == 1
    assert "Update KYC" in chunks[0]["text"]
    assert "kyc-verify-secure.example" in chunks[0]["text"]
