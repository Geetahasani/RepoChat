"""
Git history as a second index.

Each commit becomes one document: message + which files changed + a trimmed diff.
That lets the app answer "why / when did X change?", which plain code search can't.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import git

from . import config


@dataclass
class CommitDoc:
    sha: str
    author: str
    date: str          # ISO date
    message: str
    files: list[str]
    diff: str

    @property
    def id(self) -> str:
        return self.sha

    def embed_text(self) -> str:
        return (f"Commit {self.sha[:8]} by {self.author} on {self.date}\n"
                f"Message: {self.message}\nFiles: {', '.join(self.files[:30])}\n\n{self.diff}")


def load_commits(repo_path: Path, max_commits: int = config.MAX_COMMITS) -> list[CommitDoc]:
    repo = git.Repo(repo_path)
    docs = []
    for c in repo.iter_commits(max_count=max_commits, no_merges=True):
        # parent -> commit, so "+" lines are what this commit added
        diffs = c.parents[0].diff(c, create_patch=True) if c.parents else c.diff(git.NULL_TREE, create_patch=True)
        files, parts, budget = [], [], config.MAX_DIFF_CHARS
        for d in diffs:
            fname = d.b_path or d.a_path
            files.append(fname)
            if budget <= 0:
                continue
            try:
                patch = d.diff.decode(errors="replace") if isinstance(d.diff, bytes) else str(d.diff)
            except Exception:  # noqa: BLE001
                patch = ""
            piece = f"--- {fname}\n{patch[: max(budget, 0)]}"
            parts.append(piece)
            budget -= len(piece)
        docs.append(CommitDoc(
            sha=c.hexsha,
            author=c.author.name or "unknown",
            date=c.committed_datetime.date().isoformat(),
            message=c.message.strip(),
            files=files,
            diff="\n".join(parts),
        ))
    return docs
