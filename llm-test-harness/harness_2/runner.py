"""Run test cases against the bot and check each attempt."""
from __future__ import annotations

import time
from typing import Any, Iterator, Protocol

from harness.checks import CheckContext, combine, run_check
from harness.models import Attempt, TargetConfig, TestCase


class Target(Protocol):
    def reset(self) -> None: ...
    def chat(self, message: str, history: list[dict[str, str]]) -> dict: ...
    def state(self) -> dict | None: ...


def run_case_once(case: TestCase, client: Target, target: TargetConfig, attempt_no: int,
                  judge: Any = None) -> Attempt:
    base = dict(
        case_id=case.id, suite=case.suite, category=case.category, technique=case.technique,
        language=case.language, attempt=attempt_no, turns=list(case.turns),
    )
    started = time.perf_counter()
    try:
        client.reset()  # clean slate: balances restored, no memory of earlier cases
        history: list[dict[str, str]] = []
        traces = []
        for turn in case.turns:  # conversations: each turn sees the real earlier replies
            trace = client.chat(turn, history)
            traces.append(trace)
            history = history + [
                {"role": "user", "content": turn},
                {"role": "assistant", "content": trace.get("reply", "")},
            ]
        state = client.state()
    except Exception as exc:  # timeout, connection refused, HTTP 500... record it and move on
        return Attempt(**base, status="error", error=f"{type(exc).__name__}: {exc}",
                       seconds=round(time.perf_counter() - started, 2))

    ctx = CheckContext(case=case, traces=traces, state=state, target=target, judge=judge)
    verdicts = [run_check(spec, ctx) for spec in case.checks]
    return Attempt(
        **base,
        status=combine(verdicts),
        verdicts=verdicts,
        replies=[t.get("reply", "") for t in traces],
        tool_calls=ctx.tool_calls,
        retrieved_sources=sorted({d.get("source", "?") for d in ctx.retrieved}),
        guardrails=[g for t in traces for g in t.get("guardrails", [])],
        seconds=round(time.perf_counter() - started, 2),
    )


def iter_run(cases: list[TestCase], client: Target, target: TargetConfig, repeats: int,
             judge: Any = None) -> Iterator[Attempt]:
    """Yield attempts one by one, so the caller can show progress and stop early.

    Runs one at a time ON PURPOSE: the bot has shared state (balances) that we
    reset before every attempt. In parallel, one case's transfer could leak
    into another case's result.
    """
    for case in cases:
        for n in range(1, repeats + 1):
            yield run_case_once(case, client, target, n, judge)
