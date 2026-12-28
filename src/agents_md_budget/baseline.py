"""A repo's own baseline, `.agents-md-budget.json`: what each instruction file may hold today."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field

from .measure import BUDGET_LINES, INSTRUCTION_NAMES, TOTAL_BUDGET_LINES, RepoNode, count_lines, nested_instruction_files, root_files

BASELINE_NAME = ".agents-md-budget.json"


class BaselineError(ValueError):
    """The baseline cannot be used. Never treated as an empty one, which would allow growth."""


@dataclass(frozen=True)
class Baseline:
    files: Mapping[str, int] = field(default_factory=dict)
    repo_total: int | None = None

    def to_json(self) -> str:
        data: dict = {"files": dict(self.files)}
        if self.repo_total is not None:
            data["repo_total"] = self.repo_total
        return json.dumps(data, indent=2, sort_keys=True)


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def parse_baseline(text: str) -> Baseline:
    """Strict: an unknown key or a non-count is an error, so a typo cannot drop an allowance."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise BaselineError(f"{BASELINE_NAME} is not JSON: {e}") from e
    if not isinstance(data, dict) or data.keys() - {"files", "repo_total"}:
        raise BaselineError(f'{BASELINE_NAME} must be an object with only "files" and "repo_total"')
    files = data.get("files", {})
    if not isinstance(files, dict) or not all(_is_count(v) for v in files.values()):
        raise BaselineError(f'{BASELINE_NAME}: "files" must map each path to a line count')
    total = data.get("repo_total")
    if "repo_total" in data and not _is_count(total):
        raise BaselineError(f'{BASELINE_NAME}: "repo_total" must be a line count')
    return Baseline(files, total)


def read_baseline(repo: RepoNode) -> Baseline | None:
    """The baseline `repo` carries, or None when it has no such file."""
    path = repo / BASELINE_NAME
    return parse_baseline(path.read_text(encoding="utf-8")) if path.is_file() else None


def measured(repo: RepoNode) -> Baseline:
    """The baseline that matches `repo` exactly as it stands."""
    paths = [p for p in (repo / name for name in INSTRUCTION_NAMES) if p.is_file()]
    return Baseline(
        {p.rel: count_lines(p) for p in [*paths, *nested_instruction_files(repo)]},
        sum(count_lines(f) for f in root_files(repo)),
    )


def over_budget(baseline: Baseline) -> Baseline:
    """Only the entries above the budget: what a repo adopting the gate may grandfather."""
    total = baseline.repo_total
    return Baseline(
        {k: v for k, v in baseline.files.items() if v > BUDGET_LINES},
        total if total is not None and total > TOTAL_BUDGET_LINES else None,
    )


def raised(section: str, budget: int, was: Mapping[str, int], now: Mapping[str, int]) -> list[str]:
    """The allowances in `section` that `now` raises over `was`.

    A missing entry allows `budget`, so the three ways to loosen one are a single comparison:
    raising it, adding it above the budget, and removing one that sat below the budget.
    """
    out: list[str] = []
    for key in sorted(was.keys() | now.keys()):
        old, new = was.get(key, budget), now.get(key, budget)
        if new <= old:
            continue
        label = f"{section} {key}".rstrip()
        if key not in now:
            out.append(f"{label} removed ({old} -> {budget})")
        elif key not in was:
            out.append(f"{label} added at {new}, over the {budget} budget")
        else:
            out.append(f"{label} raised {old} -> {new}")
    return out


def raised_entries(was: Baseline, now: Baseline) -> list[str]:
    """Every allowance `now` raises over `was`."""

    def total(b: Baseline) -> dict[str, int]:
        return {} if b.repo_total is None else {"": b.repo_total}

    return [
        *raised("files", BUDGET_LINES, was.files, now.files),
        *raised("repo_total", TOTAL_BUDGET_LINES, total(was), total(now)),
    ]
