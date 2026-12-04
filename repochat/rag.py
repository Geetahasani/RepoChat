"""
Retrieval + generation: the "R" and the "G" in RAG.

1. Embed the question.
2. Search BOTH indexes (code and history). Questions that sound like
   "why/when/who changed" pull more from history.
3. Number the results [S1], [S2]... and give them to the LLM.
4. The LLM must answer only from those sources and cite them.
5. We turn each [S#] into a real GitHub link (file:line or commit).
"""
from __future__ import annotations

import re

from . import config, store
from .providers import get_provider

HISTORY_WORDS = re.compile(r"\b(why|when|who|changed?|changes|history|commit|introduced|removed|refactor|added|bug ?fix|regress)", re.I)

SYSTEM = """You are a senior engineer helping someone understand a codebase.
Answer ONLY from the numbered sources. Cite every claim like [S1] or [S2][S5].
Sources marked CODE are code snippets with file:line. Sources marked COMMIT are git history.
For "why/when" questions, rely on COMMIT sources and quote the commit message.
If the sources don't contain the answer, say so plainly and suggest where to look.
Be concise. Use short code references like `function_name` and file paths."""


def code_link(meta: dict, path: str, start: int, end: int) -> str:
    return f"{meta['web_url']}/blob/{meta['sha']}/{path}#L{start}-L{end}"


def commit_link(meta: dict, sha: str) -> str:
    return f"{meta['web_url']}/commit/{sha}"


def retrieve(slug: str, question: str) -> list[dict]:
    qvec = get_provider().embed([question], kind="query")[0]
    wants_history = bool(HISTORY_WORDS.search(question))
    k_code = config.TOP_K_CODE if not wants_history else 4
    k_hist = config.TOP_K_HISTORY if not wants_history else 8

    code = store.query(slug, "code", qvec, k_code)
    hist = store.query(slug, "history", qvec, k_hist)

    # Small keyword boost: if the question names a symbol/file exactly, push it up.
    words = {w.lower() for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", question)}
    for h in code:
        sym = str(h["meta"].get("symbol", "")).lower()
        if any(w in sym or w in h["meta"]["path"].lower() for w in words):
            h["score"] += 0.05
    for h in code:
        h["type"] = "code"
    for h in hist:
        h["type"] = "commit"
    return sorted(code + hist, key=lambda h: h["score"], reverse=True)


def build_prompt(question: str, hits: list[dict]) -> str:
    blocks = []
    for i, h in enumerate(hits, 1):
        m = h["meta"]
        if h["type"] == "code":
            head = f"[S{i}] CODE {m['path']}:{m['start']}-{m['end']} ({m['symbol']})"
            blocks.append(f"{head}\n```{m.get('lang','')}\n{h['text'][:4000]}\n```")
        else:
            head = f"[S{i}] COMMIT {m['sha'][:8]} {m['date']} by {m['author']}"
            blocks.append(f"{head}\n{h['text'][:3500]}")
    return "SOURCES:\n\n" + "\n\n".join(blocks) + f"\n\nQUESTION: {question}\n\nANSWER (with [S#] citations):"


def answer(slug: str, question: str) -> dict:
    meta = store.load_repo_meta(slug)
    if not meta:
        raise RuntimeError(f"{slug} isn't indexed yet.")
    hits = retrieve(slug, question)
    text = get_provider().generate(build_prompt(question, hits), system=SYSTEM)

    sources = []
    for i, h in enumerate(hits, 1):
        m = h["meta"]
        if h["type"] == "code":
            label = f"{m['path']}:{m['start']}-{m['end']}"
            url = code_link(meta, m["path"], m["start"], m["end"])
        else:
            label = f"commit {m['sha'][:8]} — {m['message'].splitlines()[0][:70]}"
            url = commit_link(meta, m["sha"])
        sources.append({"n": i, "label": label, "url": url, "type": h["type"],
                        "score": round(h["score"], 3), "cited": f"[S{i}]" in text})

    # Make [S3] clickable in markdown
    linked = re.sub(r"\[S(\d+)\]",
                    lambda mm: f"[[S{mm.group(1)}]]({sources[int(mm.group(1)) - 1]['url']})"
                    if 0 < int(mm.group(1)) <= len(sources) else mm.group(0), text)
    return {"answer": linked, "raw": text, "sources": sources}
