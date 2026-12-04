"""Ingestion pipeline: clone -> chunk code -> read history -> embed -> store."""
from __future__ import annotations

from . import store
from .chunker import chunk_repo
from .git_history import load_commits
from .repo_loader import clone_or_update


def index_repo(url: str, log=print, progress=None) -> dict:
    info = clone_or_update(url)
    log(f"Cloned {info.slug} at {info.sha[:8]}")
    store.reset(info.slug)

    chunks = chunk_repo(info.path)
    chunks = list({c.id: c for c in chunks}.values())  # vector DB ids must be unique
    log(f"Code: {len(chunks)} chunks (functions, classes, modules, docs)")
    store.add(
        info.slug, "code",
        ids=[c.id for c in chunks],
        documents=[c.text for c in chunks],
        embed_texts=[c.embed_text() for c in chunks],
        metadatas=[{"path": c.path, "start": c.start_line, "end": c.end_line,
                    "kind": c.kind, "symbol": c.symbol, "lang": c.language} for c in chunks],
        progress=(lambda d, t: progress("code", d, t)) if progress else None,
    )

    commits = load_commits(info.path)
    log(f"History: {len(commits)} commits")
    store.add(
        info.slug, "history",
        ids=[c.id for c in commits],
        documents=[c.embed_text() for c in commits],
        embed_texts=[c.embed_text() for c in commits],
        metadatas=[{"sha": c.sha, "author": c.author, "date": c.date,
                    "message": c.message[:300], "files": ", ".join(c.files[:20])} for c in commits],
        progress=(lambda d, t: progress("history", d, t)) if progress else None,
    )

    meta = {"slug": info.slug, "sha": info.sha, "path": str(info.path), "web_url": info.web_url,
            "branch": info.default_branch, "chunks": len(chunks), "commits": len(commits)}
    store.save_repo_meta(info.slug, meta)
    log("Done.")
    return meta
