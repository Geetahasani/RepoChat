# RepoChat

Chat with any GitHub repo. Paste a link, ask a question like "Where is login handled?" or "Why did this change?", and get an answer that links to the exact lines of code.

## How it works

- Code is split by function (using tree-sitter), so answers point to whole functions.
- Commit history is indexed too, so you can ask *why* and *when* something changed.
- Every answer cites its sources with links to GitHub.
- A dashboard shows languages, commit activity, top contributors, an architecture diagram and good first issues.

Embeddings run free on your computer. Answers come from Gemini, or from Ollama if you want everything offline.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # add your free Gemini key: https://aistudio.google.com/api-keys
streamlit run app.py
```

Paste a repo URL in the sidebar and click **Index repo**. Start with a small repo.

Prefer the terminal?

```bash
python cli.py index https://github.com/pallets/itsdangerous
python cli.py ask pallets/itsdangerous "where is the signature verified?"
```

To run offline, install Ollama, run `ollama pull qwen2.5-coder:7b`, set `PROVIDER=ollama` in `.env`, and index your repo again.

## Next steps

- Hybrid search (keyword + vector)
- Streaming answers
- An eval set to measure answer quality
