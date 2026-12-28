# agents-md-budget

A pre-commit hook that stops a repo's agent instruction files (`AGENTS.md`, `CLAUDE.md`)
from growing. An agent loads them on every turn, so each line costs something every time,
and nothing else fails when they get longer.

## Usage

```yaml
repos:
  - repo: https://github.com/greenlight908/agents-md-budget
    rev: <commit sha> # v0.1.0
    hooks:
      - id: check-agents-md-budget
```

Run the same hook in CI, because pre-commit can be bypassed and is absent on a fresh clone.
It needs full history (`fetch-depth: 0`) to find the merge-base:

```bash
pre-commit run check-agents-md-budget --all-files
```

Commit a baseline, `.agents-md-budget.json`, at the repo root. Without one the hook exits 2
and prints the one that matches the staged files:

```json
{
  "files": {
    "AGENTS.md": 264,
    "docs/AGENTS.md": 28
  },
  "repo_total": 264
}
```

## What it checks

- **Each file**, at the root and nested, against its entry in `files`. A file with no entry
  is held to 400 lines.
- **`repo_total`**: the root files plus everything they `@import`. An import is always
  loaded, so moving lines into one saves nothing. With no entry, the limit is 1200.
- **The baseline itself**, against the merge-base with `origin/main` (`--base-ref` changes
  that). It may only shrink: raising an entry, adding one above the limit, or removing one
  below the limit all fail. A repo adopting the hook may record a file already over 400
  lines at its current length.

When a file shrinks the hook passes and, with `pre-commit run -v`, prints the lower baseline.
Commit it in the same change.

The staged tree is what gets measured, not the working tree.

## Exit codes

| Code | Meaning                                                              |
| ---- | -------------------------------------------------------------------- |
| `0`  | Within the baseline                                                  |
| `1`  | A file grew, or the change raises the baseline                       |
| `2`  | Could not check: no baseline, an unreadable one, or no merge-base    |

## As a library

`evaluate_repo` takes any path-shaped view of a repo (`RepoNode`), so an audit that reads
clones another way can apply the same rules to the same baseline file.

## Development

```bash
uv sync
uv run pytest
uv run ruff check .
uv run pyright
```

## License

MIT
