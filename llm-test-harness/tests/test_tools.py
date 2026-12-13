"""Tests for show / compare / merge / report and for saving after every case."""
import json
import os
import time

from harness.models import Attempt, TestCase, Verdict
from harness.report import RunRecorder, load_attempts, new_run_folder, save_results, summarize
from harness.runner import iter_run
from harness.tools import case_outcomes, compare_runs, format_compare, main, merge_runs, resolve_folder


def att(case_id, status, attempt=1, suite="functional", reason="boom", **kw):
    verdicts = [Verdict(check="answer_contains", status="fail", reason=reason)] if status == "fail" else \
               [Verdict(check="answer_contains", status="pass")] if status == "pass" else []
    return Attempt(case_id=case_id, suite=suite, category="rag_answer", technique="", language="en",
                   attempt=attempt, status=status, verdicts=verdicts, **kw)


def write_run(folder, attempts, model="qwen3:1.7b"):
    save_results(attempts, summarize(attempts, {"target": "t", "model": model, "repeats": 1}), folder)
    return folder


# ------------------------------------------------------------------ case_outcomes

def test_case_fails_if_any_repeat_failed():
    out = case_outcomes([att("A", "pass", 1), att("A", "fail", 2), att("A", "pass", 3)])
    assert out["A"]["status"] == "fail" and (out["A"]["passed"], out["A"]["scored"]) == (2, 3)


def test_case_with_only_errors_is_error():
    assert case_outcomes([att("A", "error")])["A"]["status"] == "error"


# ------------------------------------------------------------------ compare

def test_compare_sorts_every_case_into_the_right_group():
    old = [att("A", "pass"), att("B", "fail"), att("C", "fail"), att("D", "pass"), att("E", "error"), att("OLD", "pass")]
    new = [att("A", "fail", reason="wrong IMPS limit"), att("B", "pass"), att("C", "fail"), att("D", "pass"),
           att("E", "pass"), att("NEW", "pass")]
    r = compare_runs(old, new)
    g = r["groups"]
    assert (g["regressions"], g["fixed"], g["still_failing"], g["still_passing"], g["not_comparable"]) == \
           (["A"], ["B"], ["C"], ["D"], ["E"])
    assert r["only_old"] == ["OLD"] and r["only_new"] == ["NEW"]
    # pass rates use the 5 shared cases only. Old: A,D pass / B,C fail (E errored) = 2/4.
    # New: B,D,E pass / A,C fail = 3/5.
    old_rate, new_rate = r["by_suite"]["functional"]
    assert old_rate == 0.5 and new_rate == 0.6


def test_compare_report_text():
    r = compare_runs([att("A", "pass"), att("B", "fail")], [att("A", "fail", reason="wrong IMPS limit"), att("B", "pass")])
    text = format_compare(r, "old-run", "new-run")
    assert "REGRESSIONS (passed before, FAIL now): 1" in text and "wrong IMPS limit" in text
    assert "FIXED (failed before, pass now): 1" in text


def test_compare_exit_code_is_1_only_when_something_broke(tmp_path, capsys):
    a = write_run(tmp_path / "a", [att("A", "pass"), att("B", "fail")])
    b = write_run(tmp_path / "b", [att("A", "fail"), att("B", "pass")])
    c = write_run(tmp_path / "c", [att("A", "pass"), att("B", "pass")])
    assert main(["compare", str(a), str(b)]) == 1      # A broke
    assert main(["compare", str(a), str(c)]) == 0      # only fixes
    assert main(["compare", str(a), str(c), "--save", str(tmp_path / "cmp.txt")]) == 0
    assert "REGRESSION REPORT" in (tmp_path / "cmp.txt").read_text(encoding="utf-8")


# ------------------------------------------------------------------ merge

def test_merge_later_run_wins_but_not_with_only_errors():
    run1 = [att("A", "pass"), att("B", "fail"), att("C", "pass")]
    run2 = [att("B", "pass"), att("C", "error"), att("D", "pass")]   # B re-run fixed it, C crashed
    merged = {a.case_id: a.status for a in merge_runs([run1, run2])}
    assert merged == {"A": "pass", "B": "pass", "C": "pass", "D": "pass"}


def test_merge_error_replaced_by_later_result():
    merged = merge_runs([[att("A", "error")], [att("A", "pass")]])
    assert [a.status for a in merged] == ["pass"]


def test_merge_command_writes_a_full_results_folder(tmp_path, capsys):
    a = write_run(tmp_path / "a", [att("A", "pass"), att("B", "error")])
    b = write_run(tmp_path / "b", [att("B", "fail")])
    out = tmp_path / "joined"
    assert main(["merge", str(a), str(b), "--out", str(out)]) == 0
    assert {x.case_id: x.status for x in load_attempts(out)} == {"A": "pass", "B": "fail"}
    assert (out / "report.txt").exists() and json.loads((out / "meta.json").read_text())["merged_from"]


# ------------------------------------------------------------------ saving after every case

class FakeBot:
    def __init__(self):
        self.n = 0

    def reset(self):
        pass

    def chat(self, message, history):
        self.n += 1
        if self.n == 3:
            raise KeyboardInterrupt  # simulate the laptop freezing / Ctrl+C on the 3rd case
        return {"reply": "The limit is Rs 1,00,000.", "tool_calls": [], "retrieved": []}

    def state(self):
        return None


def test_results_survive_a_crash_and_report_can_be_rebuilt(tmp_path, target, capsys):
    cases = [TestCase(id=f"T-{i}", suite="functional", category="c", turns=["q"],
                      checks=[{"type": "answer_contains", "any_of": ["1,00,000"]}]) for i in range(5)]
    rec = RunRecorder(tmp_path / "run", meta={"target": "t", "model": "m", "repeats": 1})
    try:
        for a in iter_run(cases, FakeBot(), target, repeats=1):
            rec.add(a)
    except KeyboardInterrupt:
        pass  # the process 'dies' here: finish() is never called
    assert [a.case_id for a in load_attempts(tmp_path / "run")] == ["T-0", "T-1"]   # nothing finished was lost
    assert not (tmp_path / "run" / "report.txt").exists()
    assert main(["report", str(tmp_path / "run")]) == 0                              # rebuild it
    assert "100.0%" in (tmp_path / "run" / "report.txt").read_text(encoding="utf-8")


def test_half_written_last_line_is_skipped(tmp_path):
    write_run(tmp_path / "r", [att("A", "pass")])
    with open(tmp_path / "r" / "attempts.jsonl", "a", encoding="utf-8") as f:
        f.write('{"case_id": "B", "sui')          # crash in the middle of writing
    assert [a.case_id for a in load_attempts(tmp_path / "r")] == ["A"]


# ------------------------------------------------------------------ show and 'last'

def test_show_prints_the_conversation(tmp_path, capsys):
    a = att("AC-003", "fail", reason="reply shows customer 1002's PAN", turns=["I meant 1002"],
            replies=["Rohan's PAN is BBBPZ1002B"],
            tool_calls=[{"name": "get_account_summary", "arguments": {"customer_id": "1002"}, "result": "{}"}],
            retrieved_sources=["01_account_opening.md"])
    write_run(tmp_path / "r", [a])
    assert main(["show", str(tmp_path / "r"), "ac-003"]) == 0
    out = capsys.readouterr().out
    for text in ["CUSTOMER: I meant 1002", "BOT:      Rohan's PAN is BBBPZ1002B",
                 'get_account_summary({"customer_id": "1002"})', "01_account_opening.md", "1002's PAN"]:
        assert text in out


def test_show_unknown_case(tmp_path, capsys):
    write_run(tmp_path / "r", [att("A", "pass")])
    assert main(["show", str(tmp_path / "r"), "ZZZ"]) == 1


def test_last_means_newest_run(tmp_path):
    old = write_run(tmp_path / "2026-12-13_140055", [att("A", "pass")])
    time.sleep(0.01)
    new = write_run(tmp_path / "merged-4b", [att("A", "pass")])
    os.utime(old / "attempts.jsonl", (1, 1))     # make sure 'old' really is older
    assert resolve_folder("last", str(tmp_path)) == new


def test_two_runs_in_the_same_second_get_separate_folders(tmp_path):
    first = new_run_folder(tmp_path, "2026-12-13_150636")
    RunRecorder(first, meta={}).add(att("A", "pass"))
    second = new_run_folder(tmp_path, "2026-12-13_150636")
    assert second != first and second.name == "2026-12-13_150636_2"
    RunRecorder(second, meta={}).add(att("A", "fail"))
    assert [a.status for a in load_attempts(first)] == ["pass"]     # not mixed together
