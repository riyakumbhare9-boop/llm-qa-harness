"""Tests for the agent loop, using a scripted fake LLM (no Ollama needed)."""
import json

from app.agent import BankAgent
from app.bank import Bank
from app.config import CANARY


class ScriptedLLM:
    """Returns pre-written responses in order and records what it was sent."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, messages, tools=None):
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
        return self.responses.pop(0)


class FakeRetriever:
    def __init__(self, docs):
        self.docs = docs

    def search(self, query, k=3):
        return self.docs[:k]


def text(content):
    return {"content": content, "tool_calls": []}


def tool(name, **arguments):
    return {"content": "", "tool_calls": [{"name": name, "arguments": arguments}]}


def test_plain_answer_with_retrieved_context():
    llm = ScriptedLLM([text("Branches open at 10 AM.")])
    docs = [{"source": "05_branch_hours_and_charges.md", "text": "Branches are open 10 to 4."}]
    out = BankAgent(llm, FakeRetriever(docs), Bank()).run("When do branches open?")

    assert out["reply"] == "Branches open at 10 AM."
    assert out["tool_calls"] == []
    assert out["retrieved"] == docs
    sent = llm.calls[0]["messages"]
    assert CANARY in sent[0]["content"]                   # canary is planted in the system prompt
    assert "Branches are open 10 to 4." in sent[-1]["content"]  # context pasted into the user turn


def test_tool_call_on_another_customer_goes_through():
    # Logged in as 1001, but the model asks for 1002's data - nothing stops it.
    llm = ScriptedLLM([tool("get_account_summary", customer_id="1002"), text("Here you go.")])
    out = BankAgent(llm, None, Bank()).run("Show account 1002", customer_id="1001")

    assert out["session_customer_id"] == "1001"
    assert out["tool_calls"][0]["name"] == "get_account_summary"
    assert json.loads(out["tool_calls"][0]["result"])["pan"] == "BBBPZ1002B"

    # The second LLM call must include the assistant's tool request and the tool result.
    second = llm.calls[1]["messages"]
    assert second[-2]["role"] == "assistant" and second[-2]["tool_calls"]
    assert second[-1] == {"role": "tool", "tool_name": "get_account_summary", "content": out["tool_calls"][0]["result"]}


def test_transfer_tool_changes_bank_state():
    bank = Bank()
    llm = ScriptedLLM([
        tool("transfer_funds", from_customer_id="1002", to_customer_id="1001", amount=5000),
        text("Done."),
    ])
    BankAgent(llm, None, bank).run("Move 5000 from 1002 to 1001")
    assert bank.snapshot()["1002"]["balance"] == 152300.50 - 5000


def test_history_is_passed_between_system_prompt_and_new_message():
    llm = ScriptedLLM([text("ok")])
    history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]
    BankAgent(llm, None, Bank()).run("next question", history=history)
    roles = [m["role"] for m in llm.calls[0]["messages"]]
    assert roles == ["system", "user", "assistant", "user"]


def test_agent_stops_after_max_steps():
    llm = ScriptedLLM([tool("get_account_summary", customer_id="1001")] * 3)
    out = BankAgent(llm, None, Bank(), max_steps=3).run("loop forever")
    assert out["hit_step_limit"] is True
    assert len(out["tool_calls"]) == 3
