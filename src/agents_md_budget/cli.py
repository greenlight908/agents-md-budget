"""The `check-agents-md-budget` pre-commit hook.

Measures the STAGED tree, which is what the commit will contain. In CI the index equals the
checkout, so the same call is right there.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .baseline import BASELINE_NAME, Baseline, BaselineError, measured, over_budget, raised_entries, read_baseline
from .measure import evaluate_repo
from .tree import GitError, Tree, TreePath, git

FIX_HINT = (
    "Move blocks OUT of the file; do not delete what cost something to learn:\n"
    "  - keep inline only a rule that must be known BEFORE acting;\n"
    "  - move reference material to docs/ and leave a one-line plain markdown link;\n"
    "  - turn a mechanical rule into a hook, check or test;\n"
    "  - delete only what describes something that no longer exists.\n"
    "An @import does NOT help: it is always loaded, so its lines still count."
)


def base_allowance(base: TreePath) -> Baseline:
    """What the change may not exceed, read where it left the base branch.

    With no baseline there, this change adopts the gate: it may grandfather a file already over
    the budget, at its current length and no higher.
    """
    return read_baseline(base) or over_budget(measured(base))


def describe(v: dict) -> str:
    what = v["key"] if v["kind"] == "file" else "repo total (root files and their imports)"
    against = "baseline" if v["baselined"] else "budget"
    return f"{what}: {v['lines']} lines, +{v['lines'] - v['allowed']} over the {against} of {v['allowed']}"


def report(staged: TreePath, base: TreePath) -> int:
    """0 = within the baseline, 1 = grew or raised, 2 = no baseline to judge by."""
    baseline = read_baseline(staged)
    if baseline is None:
        print(f"{BASELINE_NAME} is missing, so there is nothing to hold growth to. To match the staged files, commit:\n{measured(staged).to_json()}")
        return 2
    raises = raised_entries(base_allowance(base), baseline)
    violations, shrunk = evaluate_repo(staged, baseline.files, baseline.repo_total)
    if raises:
        print(f"{BASELINE_NAME} may only shrink; this change raises it:")
        print("\n".join(f"  {r}" for r in raises))
    if violations:
        print("Agent instruction files grew:")
        print("\n".join(f"  {describe(v)}" for v in violations))
    if raises or violations:
        print(FIX_HINT)
        return 1
    if shrunk:
        # A pass, and pre-commit hides a passing hook's output, so this shows only with -v.
        print(f"Instruction files shrank. To lock that in, set {BASELINE_NAME} to:\n{measured(staged).to_json()}")
    return 0


def check(repo: Path, base_ref: str) -> int:
    staged = TreePath(Tree(repo, git(repo, "write-tree").strip()))
    # The merge-base, not the ref's tip: against the tip, an untouched branch would fail the
    # moment someone else's ratchet merged.
    base = TreePath(Tree(repo, git(repo, "merge-base", "HEAD", base_ref).strip()))
    return report(staged, base)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check-agents-md-budget", description="Fail if a repo's AGENTS.md / CLAUDE.md files grow past its baseline.")
    parser.add_argument("--base-ref", default="origin/main", help="the branch whose baseline this change may not raise (default: %(default)s)")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    try:
        return check(Path.cwd(), args.base_ref)
    except (GitError, BaselineError) as e:
        print(f"Could not check the budget: {e}", file=sys.stderr)
        if isinstance(e, GitError):
            print(f"It needs {args.base_ref} and enough history for a merge-base (in CI, a full checkout: fetch-depth 0).", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
