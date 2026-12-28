"""Hold a repo's agent instruction files (AGENTS.md / CLAUDE.md) to a shrink-only line budget."""

from __future__ import annotations

__version__ = "0.1.0"

from .baseline import BASELINE_NAME, Baseline, BaselineError, measured, parse_baseline, raised, raised_entries, read_baseline
from .measure import (
    BUDGET_LINES,
    INSTRUCTION_NAMES,
    SKIP_DIR_NAMES,
    TOTAL_BUDGET_LINES,
    Node,
    RepoNode,
    count_lines,
    evaluate_repo,
    loaded_files,
    nested_instruction_files,
    resolve_imports,
    root_files,
)

__all__ = [
    "BASELINE_NAME",
    "BUDGET_LINES",
    "INSTRUCTION_NAMES",
    "SKIP_DIR_NAMES",
    "TOTAL_BUDGET_LINES",
    "Baseline",
    "BaselineError",
    "Node",
    "RepoNode",
    "__version__",
    "count_lines",
    "evaluate_repo",
    "loaded_files",
    "measured",
    "nested_instruction_files",
    "parse_baseline",
    "raised",
    "raised_entries",
    "read_baseline",
    "resolve_imports",
    "root_files",
]
