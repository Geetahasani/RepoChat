"""
Vector store (ChromaDB, runs locally, saves to disk).

Each repo gets two collections:
  <repo>__code     one row per code chunk
  <repo>__history  one row per commit
We pass our own embeddings, so Chroma is just storage + nearest-neighbour search.
"""
from __future__ import annotations

import json
import re

import chromadb

from . import config
from .providers import get_provider

_client = chromadb.PersistentClient(path=str(config.DB_DIR))


def _name(slug: str, kind: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9_-]", "_", slug.replace("/", "__"))[:50]
    return f"{base}__{kind}__{get_provider().name}"  # separate per provider: vectors aren't compatible


def collection(slug: str, kind: str):
    return _client.get_or_create_collection(_name(slug, kind), metadata={"hnsw:space": "cosine"})


def reset(slug: str):
    for kind in ("code", "history"):
        try:
            _client.delete_collection(_name(slug, kind))
        except Exception:  # noqa: BLE001
            pass


def add(slug: str, kind: str, ids, documents, embed_texts, metadatas, progress=None):
    col = collection(slug, kind)
    prov = get_provider()
    step = 100
    for i in range(0, len(ids), step):
        vecs = prov.embed(embed_texts[i : i + step], kind="document")
        col.upsert(ids=ids[i : i + step], embeddings=vecs,
                   documents=documents[i : i + step], metadatas=metadatas[i : i + step])
        if progress:
            progress(min(i + step, len(ids)), len(ids))


def query(slug: str, kind: str, query_vec, k: int):
    col = collection(slug, kind)
    if col.count() == 0:
        return []
    r = col.query(query_embeddings=[query_vec], n_results=min(k, col.count()))
    return [
        {"id": i, "text": d, "meta": m, "score": 1 - dist}
        for i, d, m, dist in zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0])
    ]


def save_repo_meta(slug: str, meta: dict):
    (config.DATA_DIR / f"{slug.replace('/', '__')}.json").write_text(json.dumps(meta))


def load_repo_meta(slug: str) -> dict | None:
    p = config.DATA_DIR / f"{slug.replace('/', '__')}.json"
    return json.loads(p.read_text()) if p.exists() else None
