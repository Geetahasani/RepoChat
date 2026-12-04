# 💬 RepoChat — chat with any GitHub repo (and its history)

Paste a repo URL and ask:
- "Where is authentication handled?"
- "How does a request flow through this app?"
- "Why was this function changed?"

Every answer cites its sources as `file:line` (or a commit) with a link straight to GitHub.

## What makes it different
| Feature | How |
|---|---|
| **Code-aware chunking** | tree-sitter parses each file; one chunk per function / class / method, so a function is never cut in half. 20+ languages. |
| **Git history index** | Every commit (message + files + trimmed diff) is embedded in a second index, so "why/when did this change?" works. |
| **Citations** | `[S1]` in the answer links to `github.com/<repo>/blob/<sha>/<file>#L10-L42`, pinned to the indexed commit. |
| **Extras** | Mermaid architecture diagram, onboarding guide, good first issues (GitHub labels + TODO/FIXME). |
| **Swappable AI** | Gemini today, Ollama (fully local) by changing one line in `.env`. |

## How it works (the RAG pipeline)
```
INGEST   repo URL → git clone → tree-sitter chunks ─┐
                              → commits + diffs ────┤→ embeddings → ChromaDB (code + history)
QUERY    question → embedding → search both indexes → top sources [S1..Sn]
                  → LLM answers ONLY from sources, citing [S#] → links to GitHub
```

## Project layout
```
repochat/
  config.py       settings from .env
  providers.py    Gemini / Ollama: embed() and generate()   ← the only file that talks to an AI
  repo_loader.py  clone a GitHub repo, remember the commit sha
  chunker.py      tree-sitter code-aware chunking
  git_history.py  commits → documents
  store.py        ChromaDB vector store (two collections per repo)
  indexer.py      the ingestion pipeline
  rag.py          retrieval + prompt + citations
  extras.py       architecture diagram, onboarding guide, good first issues
app.py            Streamlit web UI
cli.py            terminal version
```

## Run it
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # then paste your free key from https://aistudio.google.com/api-keys
streamlit run app.py
```
Or from the terminal:
```bash
python cli.py index https://github.com/pallets/itsdangerous
python cli.py ask pallets/itsdangerous "where is the signature verified?"
```

Tip: start with a small repo. The free tier has rate limits; the app retries automatically, and `MAX_COMMITS` in `.env` caps history size.

## Switch to Ollama (local, free, offline)
```bash
ollama pull nomic-embed-text
ollama pull qwen2.5-coder:7b
# in .env:
PROVIDER=ollama
```
Then re-index (each provider keeps its own vectors, since embeddings from different models aren't compatible).

## Ideas for v2
- Hybrid search (BM25 + vectors) and a reranker
- Answer streaming
- `git blame` to link a line to the commit that last touched it
- Eval set: 20 questions with known answers to measure retrieval quality
