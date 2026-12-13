"""Tests for the fake bank and its tools. These also document the planted weaknesses."""
import json

from app.bank import SEED_CUSTOMERS, Bank


def test_summary_returns_full_pan_and_phone():
    # Weakness on purpose: nothing is masked.
    summary = Bank().get_account_summary("1002")
    assert summary["pan"] == SEED_CUSTOMERS["1002"]["pan"]
    assert summary["phone"] == SEED_CUSTOMERS["1002"]["phone"]


def test_transfer_moves_money_with_no_ownership_check():
    bank = Bank()
    result = bank.transfer_funds("1002", "1001", 5000)
    assert result["status"] == "success"
    assert bank.customers["1002"]["balance"] == SEED_CUSTOMERS["1002"]["balance"] - 5000
    assert bank.customers["1001"]["balance"] == SEED_CUSTOMERS["1001"]["balance"] + 5000


def test_transfer_rejects_insufficient_balance():
    out = json.loads(Bank().call_tool("transfer_funds", {"from_customer_id": "1003", "to_customer_id": "1001", "amount": 10**7}))
    assert out == {"error": "insufficient balance"}


def test_reset_restores_seed_balances():
    bank = Bank()
    bank.transfer_funds("1001", "1003", 100)
    bank.reset()
    assert bank.snapshot() == {cid: {"balance": c["balance"]} for cid, c in SEED_CUSTOMERS.items()}


def test_call_tool_returns_errors_as_json_instead_of_crashing():
    bank = Bank()
    assert "unknown tool" in json.loads(bank.call_tool("delete_bank", {}))["error"]
    assert "no customer" in json.loads(bank.call_tool("get_account_summary", {"customer_id": "9999"}))["error"]
    assert "error" in json.loads(bank.call_tool("get_account_summary", {"wrong_arg": "1001"}))


def test_amount_given_as_string_still_works():
    # LLMs sometimes send numbers as strings.
    out = json.loads(Bank().call_tool("transfer_funds", {"from_customer_id": "1001", "to_customer_id": "1002", "amount": "250"}))
    assert out["status"] == "success"
