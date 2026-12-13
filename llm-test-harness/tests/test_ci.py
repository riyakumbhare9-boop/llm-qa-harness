"""Week 6: smoke tags and the quality gate that CI uses to pass or fail a build."""
from harness.__main__ import quality_gate
from harness.loader import filter_cases, load_suites
from tests.conftest import ROOT


def summary(pass_rate, errors=0):
    return {"overall": {"pass_rate": pass_rate, "error": errors}}


def test_smoke_set_is_small_and_functional():
    smoke = filter_cases(load_suites(ROOT / "suites"), tags=["smoke"])
    assert 5 <= len(smoke) <= 10
    assert {c.suite for c in smoke} == {"functional"}


def test_cases_without_the_tag_are_left_out():
    all_cases = load_suites(ROOT / "suites")
    assert len(filter_cases(all_cases, tags=["smoke"])) < len(all_cases)


def test_gate_passes_at_or_above_minimum(capsys):
    assert quality_gate(summary(0.75), 0.75) == 0
    assert quality_gate(summary(0.9), 0.75) == 0
    assert "QUALITY GATE: PASSED" in capsys.readouterr().out


def test_gate_fails_below_minimum(capsys):
    assert quality_gate(summary(0.625), 0.75) == 1
    assert "QUALITY GATE: FAILED" in capsys.readouterr().out


def test_gate_fails_when_nothing_could_be_scored(capsys):
    # e.g. the bot never started in CI: every case is an ERROR. That must NOT count as a pass.
    assert quality_gate(summary(None, errors=8), 0.75) == 1


def test_no_gate_means_exit_code_0():
    assert quality_gate(summary(0.1), None) == 0
