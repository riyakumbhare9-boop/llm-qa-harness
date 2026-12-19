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
    title=f"DemoBank Mitra - LLM bank bot ({config.MODE} mode)",
    description="LAB USE ONLY. Synthetic data. BOT_MODE=vulnerable is built to be attacked; "
                "BOT_MODE=hardened has the fixes switched on.",
)

bank = Bank()
_agent: BankAgent | None = None


def get_agent() -> BankAgent:
    """Build the agent once, on first use (tests replace this with a fake)."""
    global _agent
    if _agent is None:
        from app.rag import FaqRetriever

        _agent = BankAgent(
            llm=OllamaChat(config.OLLAMA_URL, config.MODEL, config.TEMPERATURE, config.REQUEST_TIMEOUT,
                           max_tokens=config.MAX_REPLY_TOKENS if config.MODE == "hardened" else None),
            retriever=FaqRetriever(config.CHROMA_DIR),
            bank=bank,
            top_k=config.TOP_K,
            max_steps=config.MAX_TOOL_STEPS,
            mode=config.MODE,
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
    # The mode is part of the 'model' label so every test report and comparison
    # shows which bot it tested, e.g. "qwen3:1.7b [hardened]".
    return {"status": "ok", "model": f"{config.MODEL} [{config.MODE}]", "mode": config.MODE}
