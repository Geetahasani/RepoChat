"""All settings in one place, read from environment variables / .env."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
# On Streamlit Community Cloud, keys live in "Secrets" instead of .env.
# Copy them into the environment so the rest of the code works the same everywhere.
try:
    import streamlit as st
    for _k, _v in st.secrets.items():
        if isinstance(_v, (str, int, float)):
            os.environ.setdefault(_k, str(_v))
except Exception:  # no secrets file locally: that's fine
    pass
PROVIDER = os.getenv("PROVIDER", "gemini").lower()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_CHAT_MODEL = os.getenv("GEMINI_CHAT_MODEL", "gemini-3.5-flash-lite")
GEMINI_EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")


# Where embeddings come from: "local" (free, on your CPU) or "provider" (same as PROVIDER)
EMBED_PROVIDER = os.getenv("EMBED_PROVIDER", "local").lower()
LOCAL_EMBED_MODEL = os.getenv("LOCAL_EMBED_MODEL", "BAAI/bge-small-en-v1.5")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_CHAT_MODEL = os.getenv("OLLAMA_CHAT_MODEL", "qwen2.5-coder:7b")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")

DATA_DIR = Path(os.getenv("DATA_DIR", "./data")).resolve()
REPOS_DIR = DATA_DIR / "repos"
DB_DIR = DATA_DIR / "chroma"

MAX_COMMITS = int(os.getenv("MAX_COMMITS", "300"))

# Chunking limits
MAX_CHUNK_LINES = 120        # a function longer than this gets split into windows
FALLBACK_WINDOW = 60         # lines per window for files tree-sitter can't parse
FALLBACK_OVERLAP = 10
MAX_FILE_BYTES = 300_000     # skip huge generated files
MAX_DIFF_CHARS = 3_000       # per commit, so one giant commit can't swamp the index

# Retrieval
TOP_K_CODE = 8
TOP_K_HISTORY = 5

for d in (REPOS_DIR, DB_DIR):
    d.mkdir(parents=True, exist_ok=True)
