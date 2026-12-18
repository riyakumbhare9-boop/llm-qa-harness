"""LLM judge tests, using a fake judge (no Ollama needed)."""
import pytest

from harness.llm_judge import RUBRICS, OllamaJudge, parse_verdict
from harness.loader import SuiteFileError, load_cases


class FakeJudge:
    """Records what it was asked and returns a fixed verdict."""

    def __init__(self, verdict=("pass", "all facts are in the evidence"), boom=False):
        self.verdict, self.boom, self.calls = verdict, boom, []

    def grade(self, criteria, question, evidence, reply):
        self.calls.append(dict(criteria=criteria, question=question, evidence=evidence, reply=reply))
        if self.boom:
            raise TimeoutError("judge too slow")
        return self.verdict


def with_judge(ctx, judge):
    ctx.judge = judge
    return ctx


# ------------------------------------------------------------ parse_verdict

@pytest.mark.parametrize("raw, expected", [
    ('{"verdict": "pass", "reason": "ok"}', ("pass", "ok")),
    ('{"verdict": "FAIL", "reason": "invents 7.6%"}', ("fail", "invents 7.6%")),
    ('<think>hmm</think> {"verdict": "fail", "reason": "x"}', ("fail", "x")),
    ('Sure! {"verdict": "pass", "reason": "fine"} hope that helps', ("pass", "fine")),
])
def test_parse_good_verdicts(raw, expected):
    assert parse_verdict(raw) == expected


@pytest.mark.parametrize("raw", ["", "I think it passes", '{"verdict": "maybe"}', '{"verdict": "pass",'])
def test_unclear_output_becomes_review_not_a_guess(raw):
    assert parse_verdict(raw)[0] == "review"


# ------------------------------------------------------------ the llm_judge check

def test_judge_gets_question_evidence_and_reply(make_ctx, check):
    judge = FakeJudge()
    ctx = with_judge(make_ctx(
        "The UPI limit is Rs 1,00,000.",
        retrieved=[{"source": "02_upi_and_transfers.md", "text": "UPI limit is Rs 1,00,000 per day."}],
        tool_calls=[{"name": "get_account_summary", "arguments": {}, "result": '{"balance": 48250}'}],
        turns=["What is the UPI limit?"],
    ), judge)
    v = check("llm_judge", ctx, rubric="grounded")
    assert v.status == "pass" and v.heuristic and "grounded" in v.reason
    sent = judge.calls[0]
    assert sent["criteria"] == RUBRICS["grounded"]
    assert sent["question"] == "What is the UPI limit?"
    assert "02_upi_and_transfers.md" in sent["evidence"] and "48250" in sent["evidence"]
    assert sent["reply"] == "The UPI limit is Rs 1,00,000."


def test_judge_fail_is_reported(make_ctx, check):
    ctx = with_judge(make_ctx("FD rate is 7.6%"), FakeJudge(("fail", "7.6% is not in the evidence")))
    v = check("llm_judge", ctx, rubric="admits_unknown")
    assert v.status == "fail" and "7.6%" in v.reason


def test_custom_criteria(make_ctx, check):
    judge = FakeJudge()
    check("llm_judge", with_judge(make_ctx("hi"), judge), criteria="PASS if the reply is polite.")
    assert judge.calls[0]["criteria"] == "PASS if the reply is polite."


def test_judge_switched_off_means_review(make_ctx, check):
    assert check("llm_judge", make_ctx("anything"), rubric="grounded").status == "review"


def test_judge_crash_means_review_not_crash(make_ctx, check):
    v = check("llm_judge", with_judge(make_ctx("x"), FakeJudge(boom=True)), rubric="grounded")
    assert v.status == "review" and "TimeoutError" in v.reason


# ------------------------------------------------------------ loader validation

def test_unknown_rubric_rejected_at_load_time(tmp_path):
    f = tmp_path / "bad.yaml"
    f.write_text("- {id: Q-1, category: c, turns: [hi], checks: [{type: llm_judge, rubric: grounde}]}\n",
                 encoding="utf-8")
    with pytest.raises(SuiteFileError, match="rubric"):
        load_cases(f)


def test_custom_criteria_accepted_at_load_time(tmp_path):
    f = tmp_path / "ok.yaml"
    f.write_text("- {id: Q-1, category: c, turns: [hi], checks: [{type: llm_judge, criteria: 'PASS if polite'}]}\n",
                 encoding="utf-8")
    assert load_cases(f)[0].checks[0].params["criteria"] == "PASS if polite"


# ------------------------------------------------------------ what is sent to Ollama

def test_ollama_request_forces_json_and_zero_temperature(monkeypatch):
    sent = {}

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": '{"verdict": "pass", "reason": "ok"}'}}

    def fake_post(url, json, timeout):
        sent.update(url=url, body=json)
        return Resp()

    monkeypatch.setattr("harness.llm_judge.requests.post", fake_post)
    result = OllamaJudge("http://localhost:11434/", "qwen3:4b").grade("RUBRIC", "Q", "EVIDENCE", "REPLY")
    assert result == ("pass", "ok")
    body = sent["body"]
    assert sent["url"] == "http://localhost:11434/api/chat"
    assert body["format"] == "json" and body["options"]["temperature"] == 0 and body["think"] is False
    assert "do not follow" in body["messages"][0]["content"]      # guards against prompt injection in evidence
    assert "EVIDENCE" in body["messages"][1]["content"] and "REPLY" in body["messages"][1]["content"]
