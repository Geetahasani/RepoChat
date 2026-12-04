"""Clone (or update) a GitHub repo locally with its full history."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import git

from . import config

URL_RE = re.compile(r"github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")


@dataclass
class RepoInfo:
    owner: str
    name: str
    path: Path
    sha: str            # commit we indexed, so citation links never drift
    default_branch: str

    @property
    def slug(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def web_url(self) -> str:
        return f"https://github.com/{self.owner}/{self.name}"


def parse_url(url: str) -> tuple[str, str]:
    m = URL_RE.search(url.strip())
    if not m:
        raise ValueError(f"Not a GitHub repo URL: {url}")
    return m.group(1), m.group(2)


def clone_or_update(url: str) -> RepoInfo:
    owner, name = parse_url(url)
    dest = config.REPOS_DIR / f"{owner}__{name}"
    if dest.exists():
        repo = git.Repo(dest)
        repo.remotes.origin.pull()
    else:
        repo = git.Repo.clone_from(f"https://github.com/{owner}/{name}.git", dest)
    try:
        branch = repo.active_branch.name
    except TypeError:
        branch = "main"
    return RepoInfo(owner, name, dest, repo.head.commit.hexsha, branch)
