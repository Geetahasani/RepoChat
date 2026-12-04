"""
Extras built on top of the index:
  - architecture diagram (Mermaid)
  - onboarding guide
  - good first issues (real GitHub issues, plus TODO/FIXME suggestions)
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import requests

from . import store
from .chunker import file_tree, iter_files
from .providers import get_provider


def _repo_overview(meta: dict, max_files: int = 250) -> str:
    root = Path(meta["path"])
    files = file_tree(root, max_files)
    dirs = Counter(f.split("/")[0] for f in files if "/" in f)
    readme = next((root / n for n in ("README.md", "readme.md", "README.rst", "README") if (root / n).exists()), None)
    readme_txt = readme.read_text(errors="replace")[:4000] if readme else "(no README)"
    # top-level symbols per file, pulled from the code index
    col = store.collection(meta["slug"], "code")
    got = col.get(include=["metadatas"], limit=2000)
    syms: dict[str, list[str]] = {}
    for m in got["metadatas"]:
        if m["kind"] in ("class", "function") and "." not in m["symbol"]:
            syms.setdefault(m["path"], []).append(m["symbol"])
    sym_lines = [f"{p}: {', '.join(s[:8])}" for p, s in list(syms.items())[:150]]
    return (f"REPO: {meta['slug']}\nTOP DIRS: {dict(dirs.most_common(20))}\n\nFILES:\n" + "\n".join(files)
            + "\n\nKEY SYMBOLS:\n" + "\n".join(sym_lines) + f"\n\nREADME:\n{readme_txt}")


def architecture_mermaid(slug: str) -> str:
    meta = store.load_repo_meta(slug)
    prompt = (_repo_overview(meta) + "\n\nDraw this project's high-level architecture as a Mermaid "
              "`flowchart TD`. 8-20 nodes: entry points, main modules/services, data stores, external APIs. "
              "Label edges with what flows (request, data, events). Node ids must be simple words; put "
              "names with spaces or symbols in quotes. Output ONLY the mermaid code, no fences.")
    out = get_provider().generate(prompt)
    return re.sub(r"^```(?:mermaid)?\s*|\s*```$", "", out.strip())


def onboarding_guide(slug: str) -> str:
    meta = store.load_repo_meta(slug)
    prompt = (_repo_overview(meta) + "\n\nWrite a markdown onboarding guide for a new contributor: "
              "1) what the project does, 2) how to run it locally, 3) folder-by-folder tour, "
              "4) how a typical request/data flow works, 5) where to start reading (5 files, in order), "
              "6) conventions you can infer. Use only what the files show; say when you're guessing.")
    return get_provider().generate(prompt)


def good_first_issues(slug: str, limit: int = 10) -> dict:
    meta = store.load_repo_meta(slug)
    owner, name = slug.split("/")
    issues = []
    for label in ("good first issue", "good-first-issue", "help wanted"):
        try:
            r = requests.get(f"https://api.github.com/repos/{owner}/{name}/issues",
                             params={"labels": label, "state": "open", "per_page": limit}, timeout=15)
            if r.ok:
                issues += [{"title": i["title"], "url": i["html_url"], "label": label}
                           for i in r.json() if "pull_request" not in i]
        except requests.RequestException:
            pass
        if len(issues) >= limit:
            break

    # Also mine TODO / FIXME comments as starter tasks
    todos = []
    root = Path(meta["path"])
    pat = re.compile(r"(TODO|FIXME|HACK|XXX)[:\s](.{5,120})")
    for p in iter_files(root):
        try:
            for n, line in enumerate(p.read_text(errors="ignore").splitlines(), 1):
                m = pat.search(line)
                if m:
                    rel = p.relative_to(root).as_posix()
                    todos.append({"text": m.group(2).strip(), "where": f"{rel}:{n}",
                                  "url": f"{meta['web_url']}/blob/{meta['sha']}/{rel}#L{n}"})
        except Exception:  # noqa: BLE001
            continue
        if len(todos) >= 25:
            break
    return {"issues": issues[:limit], "todos": todos}
