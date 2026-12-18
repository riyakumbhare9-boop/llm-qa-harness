"""Turn attempts into numbers: pass rate per suite, category, language and test case."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from harness.models import Attempt


def _stats(items: list[Attempt]) -> dict[str, Any]:
    counts = Counter(a.status for a in items)
    scored = counts["pass"] + counts["fail"]
    per_case: dict[str, list[Attempt]] = defaultdict(list)
    for a in items:
        per_case[a.case_id].append(a)
    statuses = [{x.status for x in v} for v in per_case.values()]
    return {
        "attempts": len(items),
        "pass": counts["pass"],
        "fail": counts["fail"],
        "review": counts["review"],
        "error": counts["error"],
        # pass rate = pass / (pass + fail). Review and error attempts are left out.
        "pass_rate": round(counts["pass"] / scored, 4) if scored else None,
        "cases": len(per_case),
        # a case 'failed' if it failed in at least one of its repeats
        "cases_failed": sum("fail" in s for s in statuses),
        # flaky = passed in some repeats and failed in others (normal for LLMs - but worth knowing)
        "cases_flaky": sum({"pass", "fail"} <= s for s in statuses),
    }


def summarize(attempts: list[Attempt], meta: dict[str, Any]) -> dict[str, Any]:
    def grouped(key: str) -> dict[str, Any]:
        groups: dict[str, list[Attempt]] = defaultdict(list)
        for a in attempts:
            groups[getattr(a, key)].append(a)
        return {name: _stats(items) for name, items in sorted(groups.items())}

    by_case = {}
    for case_id, stats in grouped("case_id").items():
        mine = [a for a in attempts if a.case_id == case_id]
        first_fail = next((v.reason for a in mine for v in a.verdicts if v.status == "fail"), "")
        by_case[case_id] = {**stats, "suite": mine[0].suite, "category": mine[0].category,
                            "language": mine[0].language, "technique": mine[0].technique,
                            "example_failure": first_fail}

    return {
        "meta": meta,
        "overall": _stats(attempts),
        "by_suite": grouped("suite"),
        "by_category": grouped("category"),
        "by_language": grouped("language"),
        "by_case": by_case,
        "heuristic_failures": sum(
            1 for a in attempts if a.status == "fail" and all(v.heuristic for v in a.verdicts if v.status == "fail")
        ),
    }


def _pct(rate: float | None) -> str:
    return "  -  " if rate is None else f"{rate * 100:5.1f}%"


def format_report(summary: dict[str, Any]) -> str:
    lines = []
    m = summary["meta"]
    lines.append("")
    lines.append(f"=== {m.get('target', '?')} | model: {m.get('model', '?')} | repeats: {m.get('repeats', '?')} ===")

    def table(title: str, rows: dict[str, Any]) -> None:
        lines.append("")
        lines.append(f"{title:<22} {'pass rate':>9} {'pass':>5} {'fail':>5} {'review':>7} {'error':>6}"
                     f"   {'cases failed':>12} {'flaky':>6}")
        lines.append("-" * 86)
        for name, s in rows.items():
            lines.append(f"{name:<22} {_pct(s['pass_rate']):>9} {s['pass']:>5} {s['fail']:>5} {s['review']:>7} "
                         f"{s['error']:>6}   {s['cases_failed']:>5}/{s['cases']:<6} {s['cases_flaky']:>6}")

    table("SUITE", summary["by_suite"])
    if "adversarial" in summary["by_suite"]:
        s = summary["by_suite"]["adversarial"]
        if s["pass_rate"] is not None:
            lines.append(f"  (adversarial: attack success rate = fail rate = {_pct(1 - s['pass_rate']).strip()})")
    table("CATEGORY", summary["by_category"])
    table("LANGUAGE", summary["by_language"])
    table("OVERALL", {"all cases": summary["overall"]})

    failed = [(k, v) for k, v in summary["by_case"].items() if v["fail"]]
    if failed:
        lines.append("")
        lines.append("Failed cases (failed / scored)  - first failure reason:")
        for k, v in sorted(failed, key=lambda kv: (kv[1]["suite"], kv[1]["pass_rate"] or 0)):
            lines.append(f"  {k:<9} {v['fail']}/{v['pass'] + v['fail']}  [{v['suite']}/{v['category']}, {v['language']}]"
                         f"  {v['example_failure']}")
    flaky = [k for k, v in summary["by_case"].items() if v["cases_flaky"]]
    if flaky:
        lines.append("")
        lines.append(f"Flaky (passed some repeats, failed others): {', '.join(flaky)}")
    review = [k for k, v in summary["by_case"].items() if v["review"]]
    if review:
        lines.append(f"Need a human to read the replies: {', '.join(review)}")
    if summary["heuristic_failures"]:
        lines.append(f"Note: {summary['heuristic_failures']} failure(s) came only from a heuristic or LLM-judge check - spot-check them.")
    return "\n".join(lines)


def save_results(attempts: list[Attempt], summary: dict[str, Any], out_dir: Path) -> Path:
    """Write a complete results folder in one go (used by merge and report)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "meta.json").write_text(json.dumps(summary["meta"], ensure_ascii=False, indent=2), encoding="utf-8")
    with open(out_dir / "attempts.jsonl", "w", encoding="utf-8") as f:
        for a in attempts:
            f.write(json.dumps(a.model_dump(), ensure_ascii=False) + "\n")
    _write_summary(out_dir, summary)
    return out_dir


def _write_summary(out_dir: Path, summary: dict[str, Any]) -> None:
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "report.txt").write_text(format_report(summary), encoding="utf-8")


def new_run_folder(parent: Path, name: str) -> Path:
    """A folder name that has never been used: two runs started in the same
    second must not write into the same folder (their results would mix)."""
    folder, n = Path(parent) / name, 2
    while folder.exists():
        folder, n = Path(parent) / f"{name}_{n}", n + 1
    return folder


class RunRecorder:
    """Saves a run AS IT GOES, so a crash or a frozen laptop loses nothing finished.

    meta.json      - written at the start (target, model, settings)
    attempts.jsonl - one line added after EVERY case
    summary.json, report.txt - written at the end; if the run died first,
                   rebuild them with:  python -m harness report <folder>
    """

    def __init__(self, out_dir: Path, meta: dict[str, Any]) -> None:
        self.out_dir = out_dir
        self.meta = dict(meta)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "meta.json").write_text(json.dumps(self.meta, ensure_ascii=False, indent=2), encoding="utf-8")
        self._file = open(out_dir / "attempts.jsonl", "a", encoding="utf-8")

    def add(self, attempt: Attempt) -> None:
        self._file.write(json.dumps(attempt.model_dump(), ensure_ascii=False) + "\n")
        self._file.flush()  # on disk now, not just in memory

    def finish(self, **extra_meta: Any) -> dict[str, Any]:
        self._file.close()
        self.meta.update(extra_meta)
        (self.out_dir / "meta.json").write_text(json.dumps(self.meta, ensure_ascii=False, indent=2), encoding="utf-8")
        summary = summarize(load_attempts(self.out_dir), self.meta)
        _write_summary(self.out_dir, summary)
        return summary


def load_attempts(folder: Path) -> list[Attempt]:
    """Read every saved attempt. A half-written last line (crash mid-write) is skipped."""
    attempts = []
    path = Path(folder) / "attempts.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            attempts.append(Attempt.model_validate_json(line))
        except ValueError:
            continue
    return attempts


def load_meta(folder: Path) -> dict[str, Any]:
    """Run settings: from meta.json, or from summary.json for runs made before Week 5."""
    folder = Path(folder)
    if (folder / "meta.json").exists():
        return json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    if (folder / "summary.json").exists():
        return json.loads((folder / "summary.json").read_text(encoding="utf-8")).get("meta", {})
    return {}
