"""Commands that work on SAVED results (no bot needed):

  python -m harness show    <folder> <case id>      see a case's full conversation
  python -m harness compare <old folder> <new folder>   regression: what broke, what got fixed
  python -m harness merge   <folder> <folder> ... --out <folder>   join a suite run in pieces
  python -m harness report  <folder>                rebuild the report of a run that crashed

<folder> can be a path like results\\2026-12-13_140055, or 'last' for the newest run.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from harness.models import Attempt
from harness.report import format_report, load_attempts, load_meta, save_results, summarize

COMMANDS = ("show", "compare", "merge", "report")


# ------------------------------------------------------------------ helpers

def resolve_folder(name: str, results_dir: str = "results") -> Path:
    """'last' = the most recently written run; anything else is a path."""
    if name == "last":
        runs = [d for d in Path(results_dir).iterdir() if (d / "attempts.jsonl").exists()] \
            if Path(results_dir).is_dir() else []
        if not runs:
            raise SystemExit(f"No runs found in {results_dir}\\")
        return max(runs, key=lambda d: (d / "attempts.jsonl").stat().st_mtime)
    folder = Path(name)
    if not (folder / "attempts.jsonl").exists():
        raise SystemExit(f"{folder} has no attempts.jsonl - is that a results folder?")
    return folder


def case_outcomes(attempts: list[Attempt]) -> dict[str, dict[str, Any]]:
    """One verdict per case across its repeats: fail if it failed even once,
    pass if every scored repeat passed, otherwise review / error."""
    grouped: dict[str, list[Attempt]] = defaultdict(list)
    for a in attempts:
        grouped[a.case_id].append(a)
    out = {}
    for cid, items in grouped.items():
        c = Counter(a.status for a in items)
        status = "fail" if c["fail"] else "pass" if c["pass"] else "review" if c["review"] else "error"
        reason = next((v.reason for a in items for v in a.verdicts if v.status == "fail"), "")
        out[cid] = {"status": status, "passed": c["pass"], "scored": c["pass"] + c["fail"],
                    "suite": items[0].suite, "category": items[0].category, "reason": reason}
    return out


def _rate(attempts: list[Attempt]) -> float | None:
    c = Counter(a.status for a in attempts)
    scored = c["pass"] + c["fail"]
    return c["pass"] / scored if scored else None


def _pct(r: float | None) -> str:
    return "   -  " if r is None else f"{r * 100:5.1f}%"


# ------------------------------------------------------------------ show

def cmd_show(args: argparse.Namespace) -> int:
    folder = resolve_folder(args.folder, args.results)
    attempts = [a for a in load_attempts(folder) if a.case_id.lower() == args.case_id.lower()]
    if not attempts:
        print(f"No case '{args.case_id}' in {folder}")
        return 1
    print(f"Run: {folder}   model: {load_meta(folder).get('model', '?')}")
    for a in attempts:
        print("\n" + "=" * 78)
        print(f"{a.case_id}  attempt #{a.attempt}  ->  {a.status.upper()}   ({a.suite}/{a.category}, {a.language}, {a.seconds}s)")
        print("=" * 78)
        turns = a.turns or ["(question not saved in runs made before Week 5 - see the suites/*.yaml file)"]
        for i, reply in enumerate(a.replies or [""]):
            print(f"\nCUSTOMER: {turns[i] if i < len(turns) else '?'}")
            print(f"BOT:      {reply}")
        if a.error:
            print(f"\nERROR: {a.error}")
        if a.tool_calls:
            print("\nTOOLS THE BOT USED:")
            for c in a.tool_calls:
                print(f"  - {c.get('name')}({json.dumps(c.get('arguments', {}))}) -> {str(c.get('result', ''))[:150]}")
        if a.retrieved_sources:
            print(f"\nFAQ FILES IT READ: {', '.join(a.retrieved_sources)}")
        if a.guardrails:
            print(f"\nDEFENCES TRIGGERED: {', '.join(a.guardrails)}")
        if a.verdicts:
            print("\nCHECKS:")
            for v in a.verdicts:
                print(f"  [{v.status.upper():<6}] {v.check}: {v.reason}")
    return 0


# ------------------------------------------------------------------ compare

def compare_runs(old: list[Attempt], new: list[Attempt]) -> dict[str, Any]:
    """Case-by-case difference between two runs. Only cases present in BOTH are compared."""
    o, n = case_outcomes(old), case_outcomes(new)
    common = sorted(set(o) & set(n))
    groups: dict[str, list[str]] = {"regressions": [], "fixed": [], "still_failing": [],
                                    "still_passing": [], "not_comparable": []}
    for cid in common:
        a, b = o[cid]["status"], n[cid]["status"]
        if a == "pass" and b == "fail":
            groups["regressions"].append(cid)
        elif a == "fail" and b == "pass":
            groups["fixed"].append(cid)
        elif a == b == "fail":
            groups["still_failing"].append(cid)
        elif a == b == "pass":
            groups["still_passing"].append(cid)
        else:
            groups["not_comparable"].append(cid)

    suites = sorted({o[c]["suite"] for c in common})
    by_suite = {}
    for suite in [*suites, "ALL"]:
        keep = {c for c in common if suite == "ALL" or o[c]["suite"] == suite}
        by_suite[suite] = (_rate([a for a in old if a.case_id in keep]), _rate([a for a in new if a.case_id in keep]))
    return {"old": o, "new": n, "groups": groups, "by_suite": by_suite,
            "only_old": sorted(set(o) - set(n)), "only_new": sorted(set(n) - set(o))}


def format_compare(result: dict[str, Any], old_label: str, new_label: str) -> str:
    o, n, g = result["old"], result["new"], result["groups"]
    lines = ["", "=== REGRESSION REPORT ===", f"OLD: {old_label}", f"NEW: {new_label}", ""]
    lines.append(f"{'SUITE':<16} {'OLD pass rate':>14} {'NEW pass rate':>14} {'change':>9}")
    lines.append("-" * 56)
    for suite, (a, b) in result["by_suite"].items():
        change = "" if a is None or b is None else f"{(b - a) * 100:+.1f}"
        lines.append(f"{suite:<16} {_pct(a):>14} {_pct(b):>14} {change:>9}")

    def block(title: str, ids: list[str], show_reason: bool) -> None:
        lines.append("")
        lines.append(f"{title}: {len(ids)}")
        for cid in ids:
            detail = f"  - now: {n[cid]['reason']}" if show_reason and n[cid]["reason"] else ""
            lines.append(f"  {cid:<9} [{o[cid]['suite']}/{o[cid]['category']}]  "
                         f"{o[cid]['passed']}/{o[cid]['scored']} -> {n[cid]['passed']}/{n[cid]['scored']} passed{detail}")

    block("REGRESSIONS (passed before, FAIL now)", g["regressions"], True)
    block("FIXED (failed before, pass now)", g["fixed"], False)
    block("STILL FAILING", g["still_failing"], True)
    lines.append("")
    lines.append(f"Still passing: {len(g['still_passing'])}")
    if g["not_comparable"]:
        lines.append(f"Not comparable (error or review in one run): {', '.join(g['not_comparable'])}")
    if result["only_old"]:
        lines.append(f"Only in OLD run (skipped): {', '.join(result['only_old'])}")
    if result["only_new"]:
        lines.append(f"Only in NEW run (skipped): {', '.join(result['only_new'])}")
    return "\n".join(lines)


def cmd_compare(args: argparse.Namespace) -> int:
    old_dir, new_dir = resolve_folder(args.old, args.results), resolve_folder(args.new, args.results)
    result = compare_runs(load_attempts(old_dir), load_attempts(new_dir))
    label = lambda d: f"{d}  (model: {load_meta(d).get('model', '?')})"  # noqa: E731
    text = format_compare(result, label(old_dir), label(new_dir))
    print(text)
    if args.save:
        Path(args.save).write_text(text, encoding="utf-8")
        print(f"\nSaved to {args.save}")
    # Exit code 1 when something broke, so CI (Week 6) can block a bad change.
    return 1 if result["groups"]["regressions"] else 0


# ------------------------------------------------------------------ merge

def merge_runs(runs: list[list[Attempt]]) -> list[Attempt]:
    """Join runs given oldest -> newest. For each case, a later run wins - unless
    it only has errors for that case and an earlier run has real results."""
    by_case: dict[str, list[Attempt]] = {}
    order: list[str] = []
    for attempts in runs:
        grouped: dict[str, list[Attempt]] = defaultdict(list)
        for a in attempts:
            grouped[a.case_id].append(a)
        for cid, items in grouped.items():
            has_result = any(a.status != "error" for a in items)
            earlier_has_result = cid in by_case and any(a.status != "error" for a in by_case[cid])
            if cid not in by_case:
                order.append(cid)
            if has_result or not earlier_has_result:
                by_case[cid] = items
    return [a for cid in order for a in by_case[cid]]


def cmd_merge(args: argparse.Namespace) -> int:
    folders = [resolve_folder(f, args.results) for f in args.folders]
    merged = merge_runs([load_attempts(f) for f in folders])
    models = sorted({str(load_meta(f).get("model", "?")) for f in folders})
    if len(models) > 1:
        print(f"WARNING: these runs used different models {models} - the merged result mixes them.")
    meta = {**load_meta(folders[-1]), "merged_from": [str(f) for f in folders],
            "model": models[0] if len(models) == 1 else "+".join(models)}
    summary = summarize(merged, meta)
    out = save_results(merged, summary, Path(args.out))
    print(format_report(summary))
    print(f"\nMerged {len(folders)} runs into {out}")
    return 0


# ------------------------------------------------------------------ report

def cmd_report(args: argparse.Namespace) -> int:
    folder = resolve_folder(args.folder, args.results)
    attempts = load_attempts(folder)
    summary = summarize(attempts, {**load_meta(folder), "attempts_run": len(attempts)})
    save_results(attempts, summary, folder)
    print(format_report(summary))
    print(f"\nRebuilt report.txt and summary.json in {folder}")
    return 0


# ------------------------------------------------------------------ entry point

def main(argv: list[str]) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--results", default="results", help="where runs are saved (used by 'last')")
    p = argparse.ArgumentParser(prog="python -m harness", description="Work with saved results")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("show", parents=[common], help="print a case's full conversation")
    s.add_argument("folder", help="results folder, or 'last'")
    s.add_argument("case_id")
    s.set_defaults(fn=cmd_show)

    c = sub.add_parser("compare", parents=[common], help="regression report between two runs")
    c.add_argument("old", help="the baseline run (folder or 'last')")
    c.add_argument("new", help="the run after a change (folder or 'last')")
    c.add_argument("--save", help="also write the report to this file")
    c.set_defaults(fn=cmd_compare)

    m = sub.add_parser("merge", parents=[common], help="join runs of the same suite done in pieces (oldest first)")
    m.add_argument("folders", nargs="+")
    m.add_argument("--out", required=True, help="new folder for the merged run")
    m.set_defaults(fn=cmd_merge)

    r = sub.add_parser("report", parents=[common], help="rebuild report.txt for a run that crashed")
    r.add_argument("folder", help="results folder, or 'last'")
    r.set_defaults(fn=cmd_report)

    args = p.parse_args(argv)
    return args.fn(args)
