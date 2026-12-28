"""The hook end to end, against real git repos. Every red has a control that stays green."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agents_md_budget import cli


@pytest.fixture(autouse=True)
def clean_git_env(monkeypatch):
    """git honours GIT_DIR and GIT_INDEX_FILE over cwd; run from a hook, they name the real repo."""
    for name in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(name)


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args], cwd=repo, check=True, capture_output=True)


def lines(n: int) -> str:
    return "x\n" * n


def baseline(total: int | None = None, **files: int) -> str:
    named = {k.replace("__", "/") + ".md": v for k, v in files.items()}
    return json.dumps({"files": named} | ({} if total is None else {"repo_total": total}))


def stage(repo: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")


@pytest.fixture
def repo_on_main(tmp_path):
    def build(files: dict[str, str]) -> Path:
        repo = tmp_path / "repo"
        repo.mkdir()
        git(repo, "init", "-b", "main")
        stage(repo, files)
        git(repo, "commit", "-m", "base")
        git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        return repo

    return build


@pytest.fixture
def run(monkeypatch):
    def go(repo: Path, *argv: str) -> int:
        monkeypatch.chdir(repo)
        return cli.main(list(argv))

    return go


BASE = ".agents-md-budget.json"
ADOPTED = {"AGENTS.md": lines(264), "sub/AGENTS.md": lines(28), BASE: baseline(264, AGENTS=264, sub__AGENTS=28)}


def test_at_the_baseline_passes(repo_on_main, run):
    assert run(repo_on_main(ADOPTED)) == 0


def test_one_added_line_fails_on_the_file_and_on_the_total(repo_on_main, run, capsys):
    repo = repo_on_main(ADOPTED)
    stage(repo, {"AGENTS.md": lines(265)})
    assert run(repo) == 1
    out = capsys.readouterr().out
    assert "AGENTS.md: 265 lines, +1 over the baseline of 264" in out
    assert "repo total (root files and their imports): 265 lines" in out


def test_a_nested_file_is_held_to_its_own_entry(repo_on_main, run, capsys):
    repo = repo_on_main(ADOPTED)
    stage(repo, {"sub/AGENTS.md": lines(29)})
    assert run(repo) == 1
    assert "sub/AGENTS.md: 29 lines" in capsys.readouterr().out


def test_moving_lines_into_an_import_fails_on_the_total(repo_on_main, run, capsys):
    repo = repo_on_main(ADOPTED)
    stage(repo, {"AGENTS.md": lines(200) + "@docs/more.md\n", "docs/more.md": lines(100)})
    assert run(repo) == 1
    assert "repo total (root files and their imports): 301 lines" in capsys.readouterr().out


@pytest.mark.parametrize(("count", "code"), [(400, 0), (401, 1)])
def test_a_new_file_is_held_to_the_budget(repo_on_main, run, count, code):
    repo = repo_on_main(ADOPTED)
    stage(repo, {"new/AGENTS.md": lines(count)})
    assert run(repo) == code


def test_a_vendored_copy_is_not_counted(repo_on_main, run):
    repo = repo_on_main(ADOPTED)
    stage(repo, {"node_modules/pkg/AGENTS.md": lines(900)})
    assert run(repo) == 0


@pytest.mark.parametrize(("staged", "worktree", "code"), [(265, 1, 1), (264, 900, 0)])
def test_the_staged_tree_is_measured_not_the_working_tree(repo_on_main, run, staged, worktree, code):
    repo = repo_on_main(ADOPTED)
    stage(repo, {"AGENTS.md": lines(staged)})
    (repo / "AGENTS.md").write_text(lines(worktree), encoding="utf-8")
    assert run(repo) == code


def test_a_trim_and_its_ratchet_land_together(repo_on_main, run):
    repo = repo_on_main(ADOPTED)
    stage(repo, {"AGENTS.md": lines(250), BASE: baseline(250, AGENTS=250, sub__AGENTS=28)})
    assert run(repo) == 0


def test_a_trim_without_its_ratchet_passes_and_prints_it(repo_on_main, run, capsys):
    repo = repo_on_main(ADOPTED)
    stage(repo, {"AGENTS.md": lines(250)})
    assert run(repo) == 0
    assert '"AGENTS.md": 250' in capsys.readouterr().out


@pytest.mark.parametrize(
    ("proposed", "message"),
    [
        (baseline(265, AGENTS=265, sub__AGENTS=28), "files AGENTS.md raised 264 -> 265"),
        (baseline(265, AGENTS=264, sub__AGENTS=28), "repo_total raised 264 -> 265"),
        (baseline(264, AGENTS=264), "files sub/AGENTS.md removed (28 -> 400)"),
        (baseline(None, AGENTS=264, sub__AGENTS=28), "repo_total removed (264 -> 1200)"),
        (baseline(264, AGENTS=264, sub__AGENTS=28, new__AGENTS=401), "files new/AGENTS.md added at 401"),
    ],
)
def test_a_change_cannot_loosen_its_own_baseline(repo_on_main, run, capsys, proposed, message):
    repo = repo_on_main(ADOPTED)
    stage(repo, {BASE: proposed})
    assert run(repo) == 1
    assert message in capsys.readouterr().out


def test_a_raise_already_committed_on_the_branch_still_fails(repo_on_main, run):
    """HEAD is not the base: a second commit must not launder the first one's raise."""
    repo = repo_on_main(ADOPTED)
    stage(repo, {"AGENTS.md": lines(265), BASE: baseline(265, AGENTS=265, sub__AGENTS=28)})
    git(repo, "commit", "-m", "raise")
    assert run(repo) == 1


def test_a_ratchet_merged_after_the_branch_point_does_not_fail_the_branch(repo_on_main, run):
    repo = repo_on_main(ADOPTED)
    git(repo, "branch", "feature")
    stage(repo, {"AGENTS.md": lines(250), BASE: baseline(250, AGENTS=250, sub__AGENTS=28)})
    git(repo, "commit", "-m", "someone else's ratchet")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "checkout", "feature")
    assert run(repo) == 0


@pytest.mark.parametrize(("allowance", "code"), [(449, 0), (450, 1)])
def test_adoption_may_grandfather_a_file_at_its_current_length_only(repo_on_main, run, allowance, code):
    repo = repo_on_main({"AGENTS.md": lines(449)})
    stage(repo, {BASE: baseline(449, AGENTS=allowance)})
    assert run(repo) == code


def test_adoption_cannot_grow_a_file_past_the_budget(repo_on_main, run):
    repo = repo_on_main({"AGENTS.md": lines(390)})
    stage(repo, {"AGENTS.md": lines(410), BASE: baseline(410, AGENTS=410)})
    assert run(repo) == 1


def test_no_baseline_is_not_a_pass_and_prints_one_that_works(repo_on_main, run, capsys):
    repo = repo_on_main({"AGENTS.md": lines(449), "sub/CLAUDE.md": lines(3)})
    assert run(repo) == 2
    printed = capsys.readouterr().out.split("commit:\n", 1)[1]
    stage(repo, {BASE: printed})
    assert run(repo) == 0


def test_deleting_the_baseline_fails(repo_on_main, run):
    repo = repo_on_main(ADOPTED)
    (repo / BASE).unlink()
    git(repo, "add", "-A")
    assert run(repo) == 2


@pytest.mark.parametrize("text", ["{", "[]", '{"file": {"AGENTS.md": 1}}', '{"files": {"AGENTS.md": "264"}}', '{"files": [], "repo_total": 1}', '{"repo_total": null}', '{"repo_total": true}'])
def test_an_unusable_baseline_is_not_read_as_an_empty_one(repo_on_main, run, capsys, text):
    repo = repo_on_main(ADOPTED)
    stage(repo, {BASE: text})
    assert run(repo) == 2
    assert BASE in capsys.readouterr().err


def test_no_base_branch_is_could_not_look(repo_on_main, run, capsys):
    repo = repo_on_main(ADOPTED)
    git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    assert run(repo) == 2
    assert "fetch-depth 0" in capsys.readouterr().err


def test_a_partial_commit_is_judged_on_what_it_commits(repo_on_main):
    """`git commit <path>` commits a temporary index, which only GIT_INDEX_FILE names."""
    repo = repo_on_main({**ADOPTED, "note.md": "a\n"})
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m agents_md_budget\n', encoding="utf-8")
    hook.chmod(0o755)
    stage(repo, {"AGENTS.md": lines(265)})
    (repo / "note.md").write_text("b\n", encoding="utf-8")
    git(repo, "commit", "-m", "only the note", "note.md")
    with pytest.raises(subprocess.CalledProcessError):
        git(repo, "commit", "-m", "the growth", "AGENTS.md")


def test_adoption_does_not_have_to_name_a_file_within_the_budget(repo_on_main, run):
    repo = repo_on_main({"AGENTS.md": lines(200), "sub/AGENTS.md": lines(50)})
    stage(repo, {"AGENTS.md": lines(210), BASE: baseline(210, AGENTS=210)})
    assert run(repo) == 0
