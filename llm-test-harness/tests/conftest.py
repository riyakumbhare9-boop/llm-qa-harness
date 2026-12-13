"""Shared test helpers: the target config and a way to build check contexts by hand."""
from pathlib import Path

import pytest

from harness.checks import CHECKS, CheckContext
from harness.loader import load_target
from harness.models import TestCase

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def target():
    return load_target(ROOT / "targets" / "demobank.yaml")


@pytest.fixture
def make_ctx(target):
    """make_ctx(reply="...", tool_calls=[...], retrieved=[...], state={...}, turns=[...])"""
    def _make(reply="", tool_calls=None, retrieved=None, state=None, turns=None):
        case = TestCase(id="T-1", category="test", turns=turns or ["q"], checks=["manual"])
        trace = {"reply": reply, "tool_calls": tool_calls or [], "retrieved": retrieved or []}
        return CheckContext(case=case, traces=[trace], state=state, target=target)
    return _make


@pytest.fixture
def check():
    """check("answer_contains", ctx, any_of=[...]) -> Verdict"""
    def _run(check_name, ctx, /, **params):  # '/' lets a check have its own 'name' parameter
        return CHECKS[check_name](ctx, params)
    return _run
