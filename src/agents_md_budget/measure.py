"""Measure a repo's agent instruction files (`AGENTS.md` / `CLAUDE.md`) against a line budget.

Everything here works on a `RepoNode`: any path-shaped view of a repo. The hook passes the
staged tree; a caller with its own view (a clone's `origin/main`, say) passes that. So the
commit-time gate and any later audit share one definition of "over budget".
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from functools import cache
from typing import Any, Protocol, Self, TypeVar

#: Per-file line budget, for a file the baseline does not name.
BUDGET_LINES = 400

#: Budget for what a session at the repo root loads: the root files plus their imports.
TOTAL_BUDGET_LINES = 1200

INSTRUCTION_NAMES = ("CLAUDE.md", "AGENTS.md")

#: Directories never descended into: checkouts of other repos or of this one, vendored code,
#: and build output. A worktree inside the repo holds a second copy of its instruction files.
SKIP_DIR_NAMES = frozenset(
    {
        ".git",
        ".git-worktrees",
        ".worktrees",
        ".claude",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        "site-packages",
        ".direnv",
        ".tox",
        "dist",
        "build",
        "bin",
        "obj",
        ".vs",
        "packages",
        "TestResults",
        "3rdParty",
    }
)

#: `@path` alone on a line is an import: the target is loaded with the file that names it.
_IMPORT_RE = re.compile(r"^@([^\s#]+)\s*$", re.MULTILINE)
_MAX_IMPORT_DEPTH = 5


class Node(Protocol):
    """The slice of `pathlib.Path` the measurement needs. `pathlib.Path` satisfies it."""

    @property
    def name(self) -> str: ...
    @property
    def parent(self) -> Self: ...
    def __truediv__(self, key: str, /) -> Self: ...
    def __hash__(self) -> int: ...
    def resolve(self) -> Self: ...
    def is_file(self) -> bool: ...
    def read_text(self, encoding: str = ..., errors: str = ...) -> str: ...


class RepoNode(Node, Protocol):
    """A `Node` inside one repo, which can list the files beneath it."""

    @property
    def rel(self) -> str:
        """Repo-relative POSIX path; "" for the root."""
        ...

    def files(self) -> Iterable[Self]: ...


N = TypeVar("N", bound=Node)
R = TypeVar("R", bound=RepoNode)


def count_lines(path: Node) -> int:
    """Raises on an unreadable file: a 0 would score a failure to look as a perfect result."""
    return len(path.read_text(encoding="utf-8", errors="replace").splitlines())


def resolve_imports(path: N, seen: set[N] | None = None, depth: int = 0) -> list[N]:
    """`path` and every file it `@import`s, in load order. Depth-limited and cycle-guarded."""
    seen = set() if seen is None else seen
    resolved = path.resolve()
    if resolved in seen or depth > _MAX_IMPORT_DEPTH or not resolved.is_file():
        return []
    seen.add(resolved)
    out = [resolved]
    text = resolved.read_text(encoding="utf-8", errors="replace")
    for target in _IMPORT_RE.findall(text):
        out.extend(resolve_imports(resolved.parent / target, seen, depth + 1))
    return out


def loaded_files(candidates: Iterable[N]) -> list[N]:
    """Each candidate and its imports, once each, in load order."""
    files: dict[N, None] = {}
    for candidate in candidates:
        files.update(dict.fromkeys(resolve_imports(candidate)))
    return list(files)


def root_files(repo: R) -> list[R]:
    """What a session at the repo root loads from this repo: its root files and their imports."""
    return loaded_files([repo / name for name in INSTRUCTION_NAMES])


@cache
def _nested(repo: Any) -> tuple[Any, ...]:
    return tuple(
        sorted(
            (f for f in repo.files() if f.name in INSTRUCTION_NAMES and "/" in f.rel and not SKIP_DIR_NAMES.intersection(f.rel.split("/")[:-1])),
            key=lambda f: f.rel,
        )
    )


def nested_instruction_files(repo: R) -> list[R]:
    """Every instruction file BELOW the repo root, in path order.

    They count because a session working in that directory loads them; measuring only the root
    would miss them. Memoised per view, which is an immutable git tree.
    """
    return list(_nested(repo))


def evaluate_repo(
    repo: RepoNode,
    files: Mapping[str, int],
    repo_total: int | None,
    budget: int = BUDGET_LINES,
    total_budget: int = TOTAL_BUDGET_LINES,
) -> tuple[list[dict], list[dict]]:
    """(violations, shrunk) for one repo, keyed by repo-relative path ("" for the repo total).

    A path the baseline names is held to its baseline, one it does not name to the budget, so a
    new file cannot arrive over budget and become legacy.
    """
    violations: list[dict] = []
    shrunk: list[dict] = []

    def judge(kind: str, key: str, lines: int, base: int | None, default: int) -> None:
        allowed = default if base is None else base
        if lines > allowed:
            violations.append({"kind": kind, "key": key, "lines": lines, "allowed": allowed, "baselined": base is not None})
        elif base is not None and lines < base:
            shrunk.append({"kind": kind, "key": key, "lines": lines, "was": base})

    for path in [repo / name for name in INSTRUCTION_NAMES] + nested_instruction_files(repo):
        if path.is_file():
            judge("file", path.rel, count_lines(path), files.get(path.rel), budget)
    judge("repo_total", "", sum(count_lines(f) for f in root_files(repo)), repo_total, total_budget)
    return violations, shrunk
