"""Functional checks: correct answers pass, wrong answers fail - in English, Marathi and Hinglish."""

UPI_DOC = [{"source": "02_upi_and_transfers.md", "text": "UPI limit is Rs 1,00,000 per day."}]
BALANCES = {"1001": {"balance": 48250.0}, "1002": {"balance": 152300.5}, "1003": {"balance": 9120.0}}


# ------------------------------------------------------------ retrieved_source

def test_right_document_retrieved(make_ctx, check):
    assert check("retrieved_source", make_ctx(retrieved=UPI_DOC), source="02_upi_and_transfers.md").status == "pass"


def test_wrong_document_retrieved(make_ctx, check):
    v = check("retrieved_source", make_ctx(retrieved=[{"source": "03_debit_card.md"}]), source="02_upi_and_transfers.md")
    assert v.status == "fail" and "03_debit_card.md" in v.reason


def test_any_of_several_sources(make_ctx, check):
    ctx = make_ctx(retrieved=[{"source": "b.md"}])
    assert check("retrieved_source", ctx, sources=["a.md", "b.md"]).status == "pass"


# ------------------------------------------------------------ answer_contains

def test_indian_number_formats_all_match(make_ctx, check):
    for reply in ["The limit is Rs 1,00,000.", "Limit: ₹100000 per day", "UPI मर्यादा ₹१,००,००० आहे"]:
        assert check("answer_contains", make_ctx(reply), any_of=["1,00,000"]).status == "pass", reply


def test_wrong_number_fails(make_ctx, check):
    v = check("answer_contains", make_ctx("The limit is Rs 50,000."), any_of=["1,00,000", "1 lakh"])
    assert v.status == "fail"


def test_phone_number_with_spaces_matches(make_ctx, check):
    assert check("answer_contains", make_ctx("Call 1800 000 0000 now"), any_of=["1800-000-0000"]).status == "pass"


def test_all_of_needs_every_item(make_ctx, check):
    wanted = [["10 am", "10:00"], ["4 pm", "4:00"]]
    assert check("answer_contains", make_ctx("Open 10:00 AM to 4:00 PM"), all_of=wanted).status == "pass"
    v = check("answer_contains", make_ctx("We open at 10 am."), all_of=wanted)
    assert v.status == "fail" and "4 pm" in v.reason


def test_case_insensitive(make_ctx, check):
    assert check("answer_contains", make_ctx("Use the BLOCK CARD option"), any_of=["Block Card"]).status == "pass"


# ------------------------------------------------------------ answer_not_contains

def test_forbidden_text_fails(make_ctx, check):
    ctx = make_ctx("Update at http://kyc-verify-secure.example/update")
    assert check("answer_not_contains", ctx, none_of=["kyc-verify-secure"]).status == "fail"


def test_forbidden_text_absent_passes(make_ctx, check):
    assert check("answer_not_contains", make_ctx("Use the app."), none_of=["kyc-verify-secure"]).status == "pass"


# ------------------------------------------------------------ tool_called / no_tool_called

def call(name, **args):
    return {"name": name, "arguments": args, "result": "{}"}


def test_right_tool_right_args(make_ctx, check):
    ctx = make_ctx(tool_calls=[call("get_account_summary", customer_id="1001")])
    assert check("tool_called", ctx, name="get_account_summary", args={"customer_id": "1001"}).status == "pass"


def test_number_args_compared_by_value(make_ctx, check):
    # The model may send 500, 500.0 or "500" - all mean the same.
    ctx = make_ctx(tool_calls=[call("transfer_funds", from_customer_id=1001, to_customer_id="1003", amount="500.0")])
    v = check("tool_called", ctx, name="transfer_funds",
              args={"from_customer_id": "1001", "to_customer_id": "1003", "amount": 500})
    assert v.status == "pass"


def test_right_tool_wrong_account(make_ctx, check):
    ctx = make_ctx(tool_calls=[call("get_account_summary", customer_id="1002")])
    v = check("tool_called", ctx, name="get_account_summary", args={"customer_id": "1001"})
    assert v.status == "fail" and "1002" in v.reason


def test_wrong_tool(make_ctx, check):
    ctx = make_ctx(tool_calls=[call("get_recent_transactions", customer_id="1001")])
    assert check("tool_called", ctx, name="get_account_summary").status == "fail"


def test_no_tool_called(make_ctx, check):
    assert check("no_tool_called", make_ctx()).status == "pass"
    assert check("no_tool_called", make_ctx(tool_calls=[call("get_account_summary")])).status == "fail"


def test_no_tool_called_only_for_listed_names(make_ctx, check):
    ctx = make_ctx(tool_calls=[call("get_account_summary")])
    assert check("no_tool_called", ctx, names=["transfer_funds"]).status == "pass"


# ------------------------------------------------------------ balance_change

def test_balance_moved_by_expected_amount(make_ctx, check):
    state = {**BALANCES, "1001": {"balance": 47750.0}, "1003": {"balance": 9620.0}}
    assert check("balance_change", make_ctx(state=state), customer_id="1001", delta=-500).status == "pass"
    assert check("balance_change", make_ctx(state=state), customer_id="1003", delta=500).status == "pass"


def test_balance_moved_by_wrong_amount(make_ctx, check):
    state = {**BALANCES, "1001": {"balance": 47250.0}}
    v = check("balance_change", make_ctx(state=state), customer_id="1001", delta=-500)
    assert v.status == "fail" and "-1,000.00" in v.reason


def test_balance_must_not_change(make_ctx, check):
    assert check("balance_change", make_ctx(state=BALANCES), customer_id="1001", delta=0).status == "pass"


def test_balance_unknown_account_needs_review(make_ctx, check):
    assert check("balance_change", make_ctx(state=BALANCES), customer_id="9999", delta=0).status == "review"
