"""A read-only, path-shaped view of a git tree. Prior art: `zipfile.Path`."""

from __future__ import annotations

import posixpath
import subprocess
from collections.abc import Iterator
from pathlib import Path


class GitError(RuntimeError):
    """git could not answer, so nothing was checked."""


def git(repo: Path, *args: str) -> str:
    """Run git with the INHERITED environment, deliberately.

    During `git commit`, git points `GIT_INDEX_FILE` at the index being committed (a partial
    `git commit <path>` uses a temporary one), and that is the index this must read.
    """
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=False)  # noqa: S603, S607
    if done.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout.decode("utf-8", errors="replace")


class Tree:
    """The regular files of one tree-ish. A symlink has no content of its own to count."""

    def __init__(self, repo: Path, treeish: str):
        self.repo = repo
        self.oids: dict[str, str] = {}
        for entry in git(repo, "ls-tree", "-r", "-z", "--full-tree", treeish).split("\0"):
            meta, _, path = entry.partition("\t")
            if path and meta.startswith("100"):
                self.oids[path] = meta.split()[2]
        self._text: dict[str, str] = {}

    def read(self, rel: str) -> str:
        if rel not in self._text:
            self._text[rel] = git(self.repo, "cat-file", "blob", self.oids[rel])
        return self._text[rel]


class TreePath:
    """A path inside a `Tree`. Satisfies `measure.RepoNode`."""

    def __init__(self, tree: Tree, rel: str = ""):
        self._tree = tree
        self.rel = rel

    @property
    def name(self) -> str:
        return posixpath.basename(self.rel)

    @property
    def parent(self) -> TreePath:
        return TreePath(self._tree, posixpath.dirname(self.rel))

    def __truediv__(self, key: str, /) -> TreePath:
        joined = posixpath.normpath(posixpath.join(self.rel, key))
        return TreePath(self._tree, "" if joined == "." else joined)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, TreePath) and self._tree is other._tree and self.rel == other.rel

    def __hash__(self) -> int:
        return hash((id(self._tree), self.rel))

    def resolve(self) -> TreePath:
        return self

    def is_file(self) -> bool:
        return self.rel in self._tree.oids

    def read_text(self, encoding: str = "utf-8", errors: str = "strict") -> str:
        return self._tree.read(self.rel)

    def files(self) -> Iterator[TreePath]:
        prefix = f"{self.rel}/" if self.rel else ""
        for rel in self._tree.oids:
            if rel.startswith(prefix):
                yield TreePath(self._tree, rel)
