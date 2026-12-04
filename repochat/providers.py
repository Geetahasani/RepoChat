"""
The swappable AI layer.

Everything else in the app only calls `get_provider()` and uses two methods:
  - embed(texts, kind)  -> list of vectors   ("kind" is "document" or "query")
  - generate(prompt, system) -> str

To move from Gemini to Ollama you only change PROVIDER in .env.
"""
from __future__ import annotations

import math
import time

import requests

from . import config


def _normalize(vec: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / n for x in vec]


class GeminiProvider:
    name = "gemini"
    BATCH = 100  # max texts per embedding request

    def __init__(self):
        from google import genai
        from google.genai import types

        if not config.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is missing. Put it in your .env file.")
        self.types = types
        self.client = genai.Client(api_key=config.GEMINI_API_KEY)

    def _retry(self, fn):
        # Free tier has rate limits, so back off and retry on 429/503.
        delay = 5
        for attempt in range(6):
            try:
                return fn()
            except Exception as e:  # noqa: BLE001
                msg = str(e)
                if attempt < 5 and any(c in msg for c in ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE")):
                    time.sleep(delay)
                    delay = min(delay * 2, 60)
                    continue
                raise

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        task = "RETRIEVAL_DOCUMENT" if kind == "document" else "CODE_RETRIEVAL_QUERY"
        out: list[list[float]] = []
        for i in range(0, len(texts), self.BATCH):
            batch = texts[i : i + self.BATCH]
            res = self._retry(
                lambda: self.client.models.embed_content(
                    model=config.GEMINI_EMBED_MODEL,
                    contents=batch,
                    config=self.types.EmbedContentConfig(task_type=task, output_dimensionality=768),
                )
            )
            # gemini-embedding-001 needs manual normalisation below 3072 dims
            out.extend(_normalize(list(e.values)) for e in res.embeddings)
        return out

    def generate(self, prompt: str, system: str = "") -> str:
        res = self._retry(
            lambda: self.client.models.generate_content(
                model=config.GEMINI_CHAT_MODEL,
                contents=prompt,
                config=self.types.GenerateContentConfig(system_instruction=system or None, temperature=0.2),
            )
        )
        return res.text or ""


class OllamaProvider:
    """Local, free, offline. Run `ollama pull nomic-embed-text` and a chat model first."""

    name = "ollama"

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        prefix = "search_document: " if kind == "document" else "search_query: "
        out = []
        for i in range(0, len(texts), 32):
            r = requests.post(
                f"{config.OLLAMA_URL}/api/embed",
                json={"model": config.OLLAMA_EMBED_MODEL, "input": [prefix + t for t in texts[i : i + 32]]},
                timeout=300,
            )
            r.raise_for_status()
            out.extend(_normalize(v) for v in r.json()["embeddings"])
        return out

    def generate(self, prompt: str, system: str = "") -> str:
        msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        r = requests.post(
            f"{config.OLLAMA_URL}/api/chat",
            json={"model": config.OLLAMA_CHAT_MODEL, "messages": msgs, "stream": False, "options": {"temperature": 0.2}},
            timeout=600,
        )
        r.raise_for_status()
        return r.json()["message"]["content"]


class LocalEmbedder:
    """Free embeddings that run on your own CPU: no API key, no rate limits.
    The model (~70 MB for bge-small) downloads once, the first time you index."""

    name = "local"

    def __init__(self):
        from fastembed import TextEmbedding

        self.model = TextEmbedding(config.LOCAL_EMBED_MODEL)
        m = config.LOCAL_EMBED_MODEL.lower()
        # Each model family was trained with its own "hint" in front of the text
        if "nomic" in m:
            self.doc_prefix, self.query_prefix = "search_document: ", "search_query: "
        elif "bge" in m:
            self.doc_prefix, self.query_prefix = "", "Represent this sentence for searching relevant passages: "
        else:
            self.doc_prefix = self.query_prefix = ""

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        prefix = self.doc_prefix if kind == "document" else self.query_prefix
        # small batches + trimmed text keep memory low (Streamlit Cloud has ~1 GB)
        vecs = self.model.embed([prefix + t[:3000] for t in texts], batch_size=8)
        return [_normalize(v.tolist()) for v in vecs]


class Combined:
    """Embeddings from one place, answers from another (e.g. local embeddings + Gemini chat)."""

    def __init__(self, chat, embedder):
        self.chat, self.embedder = chat, embedder
        self.name = f"{chat.name}-{embedder.name}"  # store.py uses this to keep vectors separate

    def embed(self, texts, kind="document"):
        return self.embedder.embed(texts, kind)

    def generate(self, prompt, system=""):
        return self.chat.generate(prompt, system)


_provider = None


def get_provider():
    global _provider
    if _provider is None:
        chat = OllamaProvider() if config.PROVIDER == "ollama" else GeminiProvider()
        _provider = Combined(chat, LocalEmbedder()) if config.EMBED_PROVIDER == "local" else chat
    return _provider