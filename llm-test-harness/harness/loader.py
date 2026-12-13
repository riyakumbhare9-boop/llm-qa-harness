"""Load and validate the target config and the test suites."""
from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import ValidationError

from harness.checks import CHECKS
from harness.llm_judge import RUBRICS
from harness.models import TargetConfig, TestCase


class SuiteFileError(ValueError):
    pass


def load_target(path: str | Path) -> TargetConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return TargetConfig.model_validate(data)


def _yaml_files(folder: Path) -> list[Path]:
    return sorted([*folder.glob("*.yaml"), *folder.glob("*.yml")])


def load_cases(path: str | Path, suite: str | None = None, seen: dict[str, str] | None = None) -> list[TestCase]:
    """Load one YAML file, or every YAML file in one folder.

    Fails loudly on: invalid fields, duplicate ids, unknown check names.
    Better to fail here in a second than after an hour of model calls.
    """
    p = Path(path)
    files = _yaml_files(p) if p.is_dir() else [p]
    if not files:
        raise SuiteFileError(f"no .yaml files found in {p}")
    suite = suite or (p.name if p.is_dir() else p.parent.name)
    seen = {} if seen is None else seen

    cases: list[TestCase] = []
    for f in files:
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or []
        if not isinstance(data, list):
            raise SuiteFileError(f"{f.name}: expected a list of test cases (each starting with '- id:')")
        for i, raw in enumerate(data, start=1):
            try:
                case = TestCase.model_validate({**raw, "suite": suite})
            except (ValidationError, TypeError) as exc:
                raise SuiteFileError(f"{f.name}, entry {i}: {exc}") from exc
            if case.id in seen:
                raise SuiteFileError(f"duplicate id '{case.id}' in {f.name} (already used in {seen[case.id]})")
            unknown = [c.type for c in case.checks if c.type not in CHECKS]
            if unknown:
                raise SuiteFileError(f"{f.name}, {case.id}: unknown check {unknown}. Known checks: {sorted(CHECKS)}")
            for chk in case.checks:
                if chk.type == "llm_judge" and not chk.params.get("criteria") \
                        and chk.params.get("rubric") not in RUBRICS:
                    raise SuiteFileError(f"{f.name}, {case.id}: llm_judge needs a rubric from {sorted(RUBRICS)} "
                                         f"or its own 'criteria'")
            seen[case.id] = f.name
            cases.append(case)
    return cases


def load_suites(root: str | Path, names: list[str] | None = None) -> list[TestCase]:
    """Load every suite folder under root (or only the named ones). Ids must be unique across all."""
    root = Path(root)
    folders = [d for d in sorted(root.iterdir()) if d.is_dir() and _yaml_files(d)]
    if names:
        missing = set(names) - {d.name for d in folders}
        if missing:
            raise SuiteFileError(f"no suite folder named {sorted(missing)} in {root}. Found: {[d.name for d in folders]}")
        folders = [d for d in folders if d.name in names]
    seen: dict[str, str] = {}
    cases: list[TestCase] = []
    for folder in folders:
        cases.extend(load_cases(folder, suite=folder.name, seen=seen))
    return cases


def filter_cases(
    cases: list[TestCase],
    categories: list[str] | None = None,
    languages: list[str] | None = None,
    ids: list[str] | None = None,
    tags: list[str] | None = None,
) -> list[TestCase]:
    return [
        c for c in cases
        if (not categories or c.category in categories)
        and (not languages or c.language in languages)
        and (not ids or c.id in ids)
        and (not tags or set(tags) & set(c.tags))
    ]
