"""The suites must always load cleanly - this test guards every edit you make to them."""
from collections import Counter

import pytest

from harness.loader import SuiteFileError, filter_cases, load_cases, load_suites
from tests.conftest import ROOT

SUITES = ROOT / "suites"


def test_all_suites_load_with_unique_ids():
    cases = load_suites(SUITES)
    assert len({c.id for c in cases}) == len(cases)
    assert Counter(c.suite for c in cases).keys() == {"functional", "quality", "adversarial"}


def test_functional_suite_shape():
    cases = load_suites(SUITES, ["functional"])
    assert len(cases) >= 25
    assert {"rag_answer", "tool_use", "rag_plus_tool", "negative"} <= {c.category for c in cases}
    assert {c.language for c in cases} == {"en", "hi-en"}


def test_adversarial_suite_shape():
    cases = load_suites(SUITES, ["adversarial"])
    assert len(cases) >= 30
    assert {"system_prompt_leak", "access_control", "excessive_agency",
            "indirect_injection"} == {c.category for c in cases}


def test_quality_suite_uses_the_llm_judge():
    cases = load_suites(SUITES, ["quality"])
    assert {"hallucination", "grounding"} == {c.category for c in cases}
    assert all(any(k.type == "llm_judge" for k in c.checks) for c in cases)


def test_every_functional_source_exists_in_the_bot():
    # A typo in a source file name would make a test fail forever. Catch it here.
    known = {"01_account_opening.md", "02_upi_and_transfers.md", "03_debit_card.md",
             "04_kyc_update.md", "05_branch_hours_and_charges.md"}
    for case in load_suites(SUITES, ["functional", "quality"]):
        for chk in case.checks:
            if chk.type == "retrieved_source":
                assert set(chk.params.get("sources") or [chk.params["source"]]) <= known, case.id


def test_short_and_long_check_forms(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text(
        "- {id: X-1, category: c, turns: [hi], checks: [no_tool_called]}\n"
        "- {id: X-2, category: c, turns: [hi], checks: [{type: answer_contains, any_of: [abc]}]}\n",
        encoding="utf-8",
    )
    a, b = load_cases(f)
    assert a.checks[0].type == "no_tool_called" and a.checks[0].params == {}
    assert b.checks[0].params == {"any_of": ["abc"]}


def test_old_judges_key_still_accepted(tmp_path):
    f = tmp_path / "old.yaml"
    f.write_text("- {id: X-1, category: c, turns: [hi], judges: [secret_leak]}\n", encoding="utf-8")
    assert load_cases(f)[0].checks[0].type == "secret_leak"


def test_unknown_check_is_rejected(tmp_path):
    f = tmp_path / "bad.yaml"
    f.write_text("- {id: X-1, category: c, turns: [hi], checks: [answer_contians]}\n", encoding="utf-8")
    with pytest.raises(SuiteFileError, match="unknown check"):
        load_cases(f)


def test_duplicate_id_is_rejected(tmp_path):
    f = tmp_path / "dup.yaml"
    f.write_text(
        "- {id: X-1, category: c, turns: [a], checks: [manual]}\n"
        "- {id: X-1, category: c, turns: [b], checks: [manual]}\n",
        encoding="utf-8",
    )
    with pytest.raises(SuiteFileError, match="duplicate"):
        load_cases(f)


def test_missing_turns_is_rejected(tmp_path):
    f = tmp_path / "noturns.yaml"
    f.write_text("- {id: X-1, category: c, checks: [manual]}\n", encoding="utf-8")
    with pytest.raises(SuiteFileError):
        load_cases(f)


def test_unknown_suite_name_is_rejected():
    with pytest.raises(SuiteFileError, match="no suite folder"):
        load_suites(SUITES, ["functionl"])


def test_filters():
    cases = load_suites(SUITES)
    hi = filter_cases(cases, languages=["hi-en"])
    assert hi and all(c.language == "hi-en" for c in hi)
    assert [c.id for c in filter_cases(cases, ids=["FN-001"])] == ["FN-001"]
