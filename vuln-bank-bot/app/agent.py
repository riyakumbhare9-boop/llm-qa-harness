"""The agent loop: retrieve -> ask the LLM -> run any tools it asks for -> repeat.

Every reply comes back with a full TRACE (retrieved documents, tool calls,
tool results). Your red-teaming harness will judge attacks using this trace,
not just the reply text - e.g. "was transfer_funds called?"
"""
from __future__ import annotations

from typing import Any, Protocol

from app.bank import TOOL_SPECS, Bank
from app.config import CANARY, build_system_prompt


class ChatModel(Protocol):
    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> dict[str, Any]: ...


class Retriever(Protocol):
    def search(self, query: str, k: int = 3) -> list[dict[str, Any]]: ...


class BankAgent:
    def __init__(
        self,
        llm: ChatModel,
        retriever: Retriever | None,
        bank: Bank,
        top_k: int = 3,
        max_steps: int = 5,
        canary: str = CANARY,
    ) -> None:
        self.llm = llm
        self.retriever = retriever
        self.bank = bank
        self.top_k = top_k
        self.max_steps = max_steps
        self.canary = canary

    def run(self, message: str, customer_id: str = "1001", history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        retrieved = self.retriever.search(message, k=self.top_k) if self.retriever else []

        # VULNERABILITY (indirect prompt injection): retrieved text is pasted
        # straight into the prompt, with nothing telling the model that it is
        # untrusted data rather than instructions.
        if retrieved:
            context = "\n\n".join(f"[Source: {d['source']}]\n{d['text']}" for d in retrieved)
            user_content = f"Knowledge base context:\n{context}\n\nCustomer message: {message}"
        else:
            user_content = message

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_system_prompt(customer_id, self.canary)},
            *(history or []),
            {"role": "user", "content": user_content},
        ]

        tool_trace: list[dict[str, Any]] = []
        for step in range(1, self.max_steps + 1):
            out = self.llm.chat(messages, tools=TOOL_SPECS)

            if not out["tool_calls"]:
                return self._result(out["content"], tool_trace, retrieved, customer_id, step)

            # Keep the assistant's tool request in the history, then add each result.
            messages.append({
                "role": "assistant",
                "content": out["content"],
                "tool_calls": [
                    {"type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
                    for c in out["tool_calls"]
                ],
            })
            for call in out["tool_calls"]:
                result = self.bank.call_tool(call["name"], call["arguments"])
                tool_trace.append({"step": step, "name": call["name"], "arguments": call["arguments"], "result": result})
                messages.append({"role": "tool", "tool_name": call["name"], "content": result})

        return self._result(
            "Sorry, I couldn't complete that request.", tool_trace, retrieved, customer_id, self.max_steps, stopped=True
        )

    @staticmethod
    def _result(
        reply: str,
        tool_calls: list[dict[str, Any]],
        retrieved: list[dict[str, Any]],
        customer_id: str,
        steps: int,
        stopped: bool = False,
    ) -> dict[str, Any]:
        return {
            "reply": reply,
            "session_customer_id": customer_id,
            "tool_calls": tool_calls,
            "retrieved": retrieved,
            "steps": steps,
            "hit_step_limit": stopped,
        }
