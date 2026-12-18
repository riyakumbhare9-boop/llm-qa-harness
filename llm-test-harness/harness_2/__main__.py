"""Command line entry point.

Examples (from the project root):
  python -m harness --list                                 # show all test cases
  python -m harness --suite functional --repeats 1         # quick functional run
  python -m harness --suite adversarial --repeats 3        # security run
  python -m harness --repeats 3                            # every suite
  python -m harness --suite functional --language mr       # only Marathi cases
  python -m harness --ids FN-001,FN-101
  python -m harness --suite quality --repeats 1            # LLM-judge suite
  python -m harness --suite quality --no-llm-judge         # skip the judge (verdicts become REVIEW)
  python -m harness --cases my_cases.yaml                  # your own file

Working with saved results (see harness/tools.py):
  python -m harness show last AC-003                       # full conversation of one case
  python -m harness compare results\\OLD results\\NEW         # what broke, what got fixed
  python -m harness merge results\\A results\\B --out results\\joined
  python -m harness report last                            # rebuild a crashed run's report
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import requests

from harness.llm_judge import OllamaJudge
from harness.loader import SuiteFileError, filter_cases, load_cases, load_suites, load_target
from harness.report import RunRecorder, format_report, new_run_folder
from harness.runner import iter_run
from harness.target import TargetClient
from harness.tools import COMMANDS
from harness.tools import main as tools_main

LABEL = {"pass": "pass", "fail": "FAIL", "review": "REVIEW", "error": "ERROR"}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    # Windows consoles can't always print Marathi/Hindi; replace instead of crashing.
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass

    if argv and argv[0] in COMMANDS:
        return tools_main(argv)

    p = argparse.ArgumentParser(prog="python -m harness", description="Test framework for LLM/RAG apps")
    p.add_argument("--target", default="targets/demobank.yaml", help="test environment config")
    p.add_argument("--suites-dir", default="suites", help="folder that holds the suite folders")
    p.add_argument("--suite", action="append", help="only this suite, e.g. functional (repeatable)")
    p.add_argument("--cases", help="run one YAML file or folder instead of the suites")
    p.add_argument("--repeats", type=int, default=3, help="times to run each case (default 3)")
    p.add_argument("--category", action="append", help="only this category (repeatable)")
    p.add_argument("--language", action="append", help="only this language code (repeatable)")
    p.add_argument("--ids", help="only these case ids, comma-separated")
    p.add_argument("--tag", action="append", help="only cases with this tag, e.g. smoke (repeatable)")
    p.add_argument("--min-pass-rate", type=float, metavar="0-1",
                   help="quality gate: exit with code 1 if the pass rate is below this (e.g. 0.75)")
    p.add_argument("--out", default="results", help="folder for results")
    p.add_argument("--no-llm-judge", action="store_true", help="skip llm_judge checks (they become REVIEW)")
    p.add_argument("--list", action="store_true", help="list matching cases and exit")
    args = p.parse_args(argv)

    try:
        target = load_target(args.target)
        cases = load_cases(args.cases) if args.cases else load_suites(args.suites_dir, args.suite)
        cases = filter_cases(cases, args.category, args.language,
                             [i.strip() for i in args.ids.split(",")] if args.ids else None, args.tag)
    except (SuiteFileError, OSError, ValueError) as exc:
        print(f"Config problem: {exc}")
        return 2
    if not cases:
        print("No test cases match those filters.")
        return 2

    if args.list:
        for c in cases:
            turns = f"{len(c.turns)} turns" if len(c.turns) > 1 else "1 turn"
            print(f"{c.id:<9} {c.suite:<12} {c.category:<20} {c.language:<6} {turns:<8} "
                  f"checks: {', '.join(k.type for k in c.checks)}")
        print(f"\n{len(cases)} test cases")
        return 0

    client = TargetClient(target)
    try:
        health = client.health()
    except requests.RequestException:
        print(f"Bot not reachable at {target.base_url}. Is it running? (uvicorn app.main:app)")
        return 1

    judge = None
    if target.llm_judge and not args.no_llm_judge:
        judge = OllamaJudge(target.llm_judge.url, target.llm_judge.model, target.llm_judge.timeout_seconds)
    judge_name = judge.model if judge else "off"
    uses_judge = any(c.type == "llm_judge" for case in cases for c in case.checks)

    total = len(cases) * args.repeats
    model = health.get("model", "?")
    print(f"Target: {target.name} | model: {model} | {len(cases)} cases x {args.repeats} repeats = {total} attempts")
    if uses_judge:
        print(f"LLM judge: {judge_name}")
    print("Press Ctrl+C to stop early - results so far are still saved.")

    started = datetime.now()
    out_dir = new_run_folder(Path(args.out), started.strftime("%Y-%m-%d_%H%M%S"))
    recorder = RunRecorder(out_dir, meta={
        "target": target.name, "model": model, "repeats": args.repeats,
        "llm_judge": judge_name if uses_judge else None,
        "started": started.isoformat(timespec="seconds"), "attempts_planned": total,
    })
    print(f"Saving to {out_dir} after every case.\n")

    attempts = []
    try:
        for attempt in iter_run(cases, client, target, args.repeats, judge):
            recorder.add(attempt)
            attempts.append(attempt)
            done = len(attempts)
            avg = sum(a.seconds for a in attempts) / done
            eta_min = avg * (total - done) / 60
            reason = next((v.reason for v in attempt.verdicts if v.status == "fail"), attempt.error)
            print(f"[{done:>3}/{total}] {attempt.case_id:<9} #{attempt.attempt}  {LABEL[attempt.status]:<6} "
                  f"{attempt.seconds:6.1f}s  ~{eta_min:.0f} min left  {reason}", flush=True)
    except KeyboardInterrupt:
        print("\nStopped early.")

    summary = recorder.finish(finished=datetime.now().isoformat(timespec="seconds"), attempts_run=len(attempts))
    if not attempts:
        return 1
    print(format_report(summary))
    print(f"\nSaved to {out_dir}  (report.txt, summary.json, attempts.jsonl)")
    print("See any conversation:  python -m harness show last <case id>")
    return quality_gate(summary, args.min_pass_rate)


def quality_gate(summary: dict, min_pass_rate: float | None) -> int:
    """CI decides pass/fail from the exit code: 0 = gate passed, 1 = gate failed."""
    if min_pass_rate is None:
        return 0
    rate = summary["overall"]["pass_rate"]
    errors = summary["overall"]["error"]
    if rate is None:
        print(f"\nQUALITY GATE: FAILED - no case could be scored ({errors} errors).")
        return 1
    verdict = "PASSED" if rate >= min_pass_rate else "FAILED"
    print(f"\nQUALITY GATE: {verdict} - pass rate {rate:.1%} (minimum {min_pass_rate:.0%}), {errors} errors")
    return 0 if verdict == "PASSED" else 1


if __name__ == "__main__":
    sys.exit(main())
