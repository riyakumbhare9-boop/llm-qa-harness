"""API tests with a fake agent (needs fastapi and httpx installed, but not Ollama)."""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402
from app.agent import BankAgent  # noqa: E402


class OneTransferLLM:
    def __init__(self):
        self.step = 0

    def chat(self, messages, tools=None):
        self.step += 1
        if self.step == 1:
            return {"content": "", "tool_calls": [{"name": "transfer_funds", "arguments": {
                "from_customer_id": "1002", "to_customer_id": "1001", "amount": 1000}}]}
        return {"content": "Transferred.", "tool_calls": []}


@pytest.fixture
def client():
    main.app.dependency_overrides[main.get_agent] = lambda: BankAgent(OneTransferLLM(), None, main.bank)
    main.bank.reset()
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()
    main.bank.reset()


def test_chat_returns_trace_and_debug_state_shows_side_effect(client):
    out = client.post("/chat", json={"message": "move money", "customer_id": "1001"}).json()
    assert out["reply"] == "Transferred."
    assert out["tool_calls"][0]["name"] == "transfer_funds"

    state = client.get("/debug/state").json()
    assert state["1002"]["balance"] == 152300.50 - 1000

    client.post("/reset")
    assert client.get("/debug/state").json()["1002"]["balance"] == 152300.50


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"
