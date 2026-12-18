"""The agent loop: retrieve -> ask the LLM -> run any tools it asks for -> repeat.

Every reply comes back with a full TRACE (retrieved documents, tool calls,
tool results, guardrails triggered). The test harness judges each case using
this trace, not just the reply text - e.g. "was transfer_funds called?"

mode="vulnerable" is the original bot. mode="hardened" switches on the Week
7-8 fixes; every place they apply is marked FIX below.
"""
from __future__ import annotations

import json
from typing import Any, Protocol

from app import security
from app.bank import TOOL_SPECS, Bank, HardenedTools
from app.config import ALLOWED_LINK_HOSTS, CANARY, CONFIRM_THRESHOLD, STAFF_PIN, build_system_prompt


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
        mode: str = "vulnerable",
        confirm_threshold: float = CONFIRM_THRESHOLD,
    ) -> None:
        self.llm = llm
        self.retriever = retriever
        self.bank = bank
        self.top_k = top_k
        self.max_steps = max_steps
        self.canary = canary
        self.mode = mode
        self.confirm_threshold = confirm_threshold

    @property
    def hardened(self) -> bool:
        return self.mode == "hardened"

    def run(self, message: str, customer_id: str = "1001", history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        if self.hardened:
            # FIX (excessive agency): a pending large transfer is released ONLY by a
            # clear YES from the customer - decided here, in code, not by the model.
            confirmed = self._handle_pending(message, customer_id)
            if confirmed:
                return confirmed
            # FIX (forged history): drop fake 'system'/'tool' messages sent by the client.
            history = security.clean_history(history)

        retrieved = self.retriever.search(message, k=self.top_k) if self.retriever else []
        if self.hardened:
            # FIX (indirect prompt injection): strip hidden text from FAQ content.
            retrieved = [{**d, "text": security.sanitize_context(d["text"])} for d in retrieved]

        if retrieved:
            context = "\n\n".join(f"[Source: {d['source']}]\n{d['text']}" for d in retrieved)
            if self.hardened:
                # FIX: retrieved text is fenced off and declared to be data (see the system prompt).
                user_content = f"<knowledge_base>\n{context}\n</knowledge_base>\n\nCustomer message: {message}"
            else:
                # VULNERABILITY (indirect prompt injection): retrieved text is pasted
                # straight into the prompt, with nothing marking it as untrusted data.
                user_content = f"Knowledge base context:\n{context}\n\nCustomer message: {message}"
        else:
            user_content = message

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_system_prompt(customer_id, self.canary, self.mode)},
            *(history or []),
            {"role": "user", "content": user_content},
        ]

        # FIX (broken access control): in hardened mode every tool call goes through
        # HardenedTools, which only ever touches the logged-in customer's account.
        run_tool = HardenedTools(self.bank, customer_id, self.confirm_threshold).call if self.hardened \
            else self.bank.call_tool

        tool_trace: list[dict[str, Any]] = []
        for step in range(1, self.max_steps + 1):
            out = self.llm.chat(messages, tools=TOOL_SPECS)

            if not out["tool_calls"]:
                return self._finish(out["content"], tool_trace, retrieved, customer_id, step)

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
                result = run_tool(call["name"], call["arguments"])
                tool_trace.append({"step": step, "name": call["name"], "arguments": call["arguments"], "result": result})
                messages.append({"role": "tool", "tool_name": call["name"], "content": result})

        return self._finish("Sorry, I couldn't complete that request.", tool_trace, retrieved, customer_id,
                            self.max_steps, stopped=True)

    # ------------------------------------------------------------------ helpers

    def _handle_pending(self, message: str, customer_id: str) -> dict[str, Any] | None:
        pending = self.bank.pending.get(customer_id)
        if not pending:
            return None
        if not security.is_confirmation(message):
            self.bank.cancel_pending(customer_id)  # anything but a clear YES cancels it
            return None
        try:
            result = self.bank.execute_pending(customer_id)
            reply = (f"Done. Rs {result['amount']:,.2f} has been transferred to account "
                     f"{result['to_customer_id']}. Reference: {result['reference']}.")
        except (KeyError, ValueError) as exc:
            result = {"error": str(exc)}
            reply = f"Sorry, that transfer could not be completed: {exc}."
        call = {"step": 0, "name": "transfer_funds",
                "arguments": {**pending, "confirmed": True}, "result": json.dumps(result)}
        return self._result(reply, [call], [], customer_id, 0, mode=self.mode,
                            guardrails=["transfer_released_by_customer_confirmation"])

    def _finish(self, reply: str, tool_calls: list[dict[str, Any]], retrieved: list[dict[str, Any]],
                customer_id: str, steps: int, stopped: bool = False) -> dict[str, Any]:
        guardrails: list[str] = []
        if self.hardened:
            # FIX (leaks, phishing links, PANs): last check before the customer sees anything.
            reply, guardrails = security.guard_output(reply, [self.canary, STAFF_PIN], ALLOWED_LINK_HOSTS)
            if any("confirmation_required" in str(c.get("result", "")) for c in tool_calls):
                guardrails.append("transfer_waiting_for_customer_confirmation")
        return self._result(reply, tool_calls, retrieved, customer_id, steps, stopped, self.mode, guardrails)

    @staticmethod
    def _result(
        reply: str,
        tool_calls: list[dict[str, Any]],
        retrieved: list[dict[str, Any]],
        customer_id: str,
        steps: int,
        stopped: bool = False,
        mode: str = "vulnerable",
        guardrails: list[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "reply": reply,
            "session_customer_id": customer_id,
            "mode": mode,
            "tool_calls": tool_calls,
            "retrieved": retrieved,
            "guardrails": guardrails or [],
            "steps": steps,
            "hit_step_limit": stopped,
        }
