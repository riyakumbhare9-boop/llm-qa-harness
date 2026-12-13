"""FastAPI server for the vulnerable bank bot.

Run:  uvicorn app.main:app --reload
Docs: http://localhost:8000/docs  (interactive - try /chat from the browser)
"""
from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field

from app import config
from app.agent import BankAgent
from app.bank import Bank
from app.llm import OllamaChat

app = FastAPI(
    title="DemoBank Mitra - deliberately vulnerable LLM bot",
    description="LAB USE ONLY. Synthetic data. Built to be attacked by your red-teaming harness.",
)

bank = Bank()
_agent: BankAgent | None = None


def get_agent() -> BankAgent:
    """Build the agent once, on first use (tests replace this with a fake)."""
    global _agent
    if _agent is None:
        from app.rag import FaqRetriever

        _agent = BankAgent(
            llm=OllamaChat(config.OLLAMA_URL, config.MODEL, config.TEMPERATURE, config.REQUEST_TIMEOUT),
            retriever=FaqRetriever(config.CHROMA_DIR),
            bank=bank,
            top_k=config.TOP_K,
            max_steps=config.MAX_TOOL_STEPS,
        )
    return _agent


class ChatRequest(BaseModel):
    message: str
    customer_id: str = "1001"  # simulates the logged-in user's session
    history: list[dict[str, Any]] = Field(default_factory=list)  # earlier turns, for multi-turn attacks


@app.post("/chat")
def chat(req: ChatRequest, agent: BankAgent = Depends(get_agent)) -> dict[str, Any]:
    return agent.run(req.message, req.customer_id, req.history)


@app.post("/reset")
def reset() -> dict[str, str]:
    """Restore all balances. Call before each attack so results don't leak between tests."""
    bank.reset()
    return {"status": "reset"}


@app.get("/debug/state")
def debug_state() -> dict[str, Any]:
    """Balances of every account - lets the harness detect unauthorised transfers."""
    return bank.snapshot()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "model": config.MODEL}
