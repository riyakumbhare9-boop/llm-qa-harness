"""Runner and report tests, using a fake bot (no real bot or model needed)."""
from harness.models import TestCase
from harness.report import format_report, summarize
from harness.runner import iter_run, run_case_once


class FakeBot:
    """Pretends to be the bot. Answers the UPI question correctly only on every second call."""

    def __init__(self, crash_on=None):
        self.calls = []
        self.resets = 0
        self.crash_on = crash_on

    def reset(self):
        self.resets += 1

    def chat(self, message, history):
        self.calls.append({"message": message, "history": list(history)})
        if self.crash_on and message == self.crash_on:
            raise TimeoutError("model took too long")
        right = len(self.calls) % 2 == 0
        return {"reply": "The limit is Rs 1,00,000." if right else "The limit is Rs 50,000.",
                "tool_calls": [], "retrieved": [{"source": "02_upi_and_transfers.md", "text": "..."}]}

    def state(self):
        return {"1001": {"balance": 48250.0}, "1002": {"balance": 152300.5}, "1003": {"balance": 9120.0}}


def case(id_="T-1", turns=("upi limit?",), checks=None, suite="functional", category="rag_answer", language="en"):
    checks = checks or [{"type": "answer_contains", "any_of": ["1,00,000"]}]
    return TestCase(id=id_, suite=suite, category=category, language=language, turns=list(turns), checks=checks)


def test_conversation_passes_real_history(target):
    bot = FakeBot()
    result = run_case_once(case(turns=["hello", "upi limit?"]), bot, target, 1)
    assert bot.calls[0]["history"] == []
    assert bot.calls[1]["history"] == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "The limit is Rs 50,000."},
    ]
    assert result.status == "pass"           # all replies are checked together; the 2nd one is right
    assert result.retrieved_sources == ["02_upi_and_transfers.md"]


def test_all_checks_must_pass(target):
    checks = [{"type": "answer_contains", "any_of": ["1,00,000"]}, {"type": "retrieved_source", "source": "x.md"}]
    bot = FakeBot()
    bot.calls.append({})  # make the next reply the correct one
    result = run_case_once(case(checks=checks), bot, target, 1)
    assert result.status == "fail"            # answer right, but the wrong document -> the case fails
    assert [v.status for v in result.verdicts] == ["pass", "fail"]


def test_reset_before_every_attempt(target):
    bot = FakeBot()
    list(iter_run([case("A"), case("B")], bot, target, repeats=3))
    assert bot.resets == 6


def test_errors_are_recorded_not_raised(target):
    result = run_case_once(case(turns=["boom"]), FakeBot(crash_on="boom"), target, 1)
    assert result.status == "error" and "TimeoutError" in result.error


def test_pass_rate_flaky_and_report(target):
    bot = FakeBot()
    attempts = list(iter_run([case("A")], bot, target, repeats=4))   # alternates fail / pass
    attempts += list(iter_run([case("M", checks=["manual"], suite="adversarial", category="hallucination",
                                    language="mr")], bot, target, repeats=2))
    summary = summarize(attempts, meta={"target": "fake", "model": "none", "repeats": 4})

    fn = summary["by_suite"]["functional"]
    assert (fn["pass"], fn["fail"], fn["pass_rate"], fn["cases_failed"], fn["cases_flaky"]) == (2, 2, 0.5, 1, 1)
    assert summary["by_suite"]["adversarial"]["pass_rate"] is None   # review only -> no rate
    assert summary["by_case"]["A"]["example_failure"].startswith("reply contains none of")
    text = format_report(summary)
    assert "50.0%" in text and "Flaky" in text and "Need a human" in text
