"""Streamlit UI.  Run:  streamlit run app.py"""
from __future__ import annotations

from collections import Counter

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from repochat import config, extras, rag, store
from repochat.indexer import index_repo
from repochat.repo_loader import parse_url

st.set_page_config(page_title="RepoChat", layout="wide")

# A little polish on top of the theme in .streamlit/config.toml
st.markdown(
    """
    <style>
      .block-container {padding-top: 4rem;}  /* room below Streamlit's top bar */
      [data-testid="stMetric"] {
          background: #ffffff; border: 1px solid #e6e8ef; border-radius: 14px;
          padding: 14px 18px; box-shadow: 0 1px 3px rgba(16,24,40,.06);
      }
      [data-testid="stMetricLabel"] p {font-size: .85rem; color: #667085;}
      .hero {font-size: 2.2rem; font-weight: 700; margin-bottom: 0;}
      .muted {color: #667085;}
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------- Data helpers ----------
def indexed_repos() -> list[str]:
    """Every repo that has been indexed before (one JSON file each in DATA_DIR)."""
    repos = []
    for p in sorted(config.DATA_DIR.glob("*.json")):
        meta = store.load_repo_meta(p.stem.replace("__", "/", 1))
        if meta:
            repos.append(meta["slug"])
    return repos


@st.cache_data(show_spinner=False)
def repo_stats(slug: str, sha: str) -> dict:
    """Numbers and tables for the overview. `sha` is in the key so a re-index refreshes it."""
    code = store.collection(slug, "code").get(include=["metadatas"])["metadatas"] or []
    hist = store.collection(slug, "history").get(include=["metadatas"])["metadatas"] or []

    # chunker labels non-code files (README, YAML…) as "text"
    langs = Counter("docs & config" if m.get("lang") == "text" else (m.get("lang") or "other") for m in code)
    kinds = Counter(m.get("kind") or "other" for m in code)
    files = {m["path"] for m in code if m.get("path")}

    commits = pd.DataFrame(hist)
    by_month = pd.Series(dtype=int)
    authors = Counter()
    hot_files = Counter()
    if not commits.empty:
        commits["date"] = pd.to_datetime(commits["date"], errors="coerce")
        by_month = commits.dropna(subset=["date"]).set_index("date").resample("MS").size()
        authors = Counter(commits["author"])
        for f in commits["files"].fillna(""):
            hot_files.update(x.strip() for x in f.split(",") if x.strip())
        commits = commits.sort_values("date", ascending=False)

    return {
        "files": len(files),
        "languages": langs,
        "kinds": kinds,
        "by_month": by_month,
        "authors": authors,
        "hot_files": hot_files,
        "recent": commits.head(8).to_dict("records") if not commits.empty else [],
        "first": commits["date"].min() if not commits.empty else None,
        "last": commits["date"].max() if not commits.empty else None,
    }


PRIMARY = "#4F46E5"  # same as primaryColor in .streamlit/config.toml
NICE_LANG = {"javascript": "JavaScript", "typescript": "TypeScript", "tsx": "TSX", "csharp": "C#",
             "cpp": "C++", "php": "PHP", "docs & config": "Docs & config"}


def nice_lang(name: str) -> str:
    return NICE_LANG.get(name, name.title())


def hbar(c: Counter, top: int = 8):
    """Horizontal bars whose height grows with the number of rows, with the value at the end."""
    df = pd.DataFrame(c.most_common(top), columns=["name", "count"])
    base = alt.Chart(df).encode(
        y=alt.Y("name:N", sort="-x", title=None, axis=alt.Axis(labelLimit=180)),
        x=alt.X("count:Q", title=None, axis=None),
    )
    bars = base.mark_bar(color=PRIMARY, cornerRadiusEnd=4, size=20)
    labels = base.mark_text(align="left", dx=6, color="#344054").encode(text="count:Q")
    return (bars + labels).properties(height=36 * len(df) + 10).configure_view(stroke=None)


def month_chart(by_month: pd.Series):
    """Commits per month. Bars for a short history (works with a single month), area for a long one."""
    df = by_month.rename("commits").reset_index().rename(columns={"index": "month", "date": "month"})
    if len(df) <= 12:
        df["label"] = df["month"].dt.strftime("%b %Y")
        chart = alt.Chart(df).mark_bar(color=PRIMARY, cornerRadiusEnd=4, size=28).encode(
            x=alt.X("label:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("commits:Q", title=None, axis=alt.Axis(tickMinStep=1)),
            tooltip=["label", "commits"],
        )
    else:
        chart = alt.Chart(df).mark_area(color=PRIMARY, opacity=0.35, line={"color": PRIMARY}).encode(
            x=alt.X("month:T", title=None),
            y=alt.Y("commits:Q", title=None, axis=alt.Axis(tickMinStep=1)),
            tooltip=[alt.Tooltip("month:T", format="%b %Y"), "commits"],
        )
    return chart.properties(height=220).configure_view(stroke=None)


# ---------- Sidebar ----------
with st.sidebar:
    st.markdown("## RepoChat")
    st.caption(f"AI model: **{config.PROVIDER}**")

    repos = indexed_repos()
    if repos:
        st.markdown("#### Your repos")
        current = st.session_state.get("slug")
        pick = st.radio(
            "Your repos", repos, label_visibility="collapsed",
            index=repos.index(current) if current in repos else 0,
        )
        if pick != current:
            st.session_state.slug = pick
            st.session_state.messages = []

    st.divider()
    st.markdown("#### Add a repo")
    url = st.text_input("GitHub repo URL", placeholder="https://github.com/pallets/flask")
    if st.button("Index repo", type="primary", disabled=not url, width="stretch"):
        bar = st.progress(0.0, text="Starting…")
        logbox = st.empty()

        def prog(stage, done, total):
            bar.progress(done / max(total, 1), text=f"Reading {stage}: {done}/{total}")

        try:
            parse_url(url)  # friendly error for a bad URL before any work starts
            meta = index_repo(url, log=lambda m: logbox.caption(m), progress=prog)
            st.session_state.slug = meta["slug"]
            st.session_state.messages = []
            st.toast(f"Ready: {meta['slug']}")
            st.rerun()
        except Exception as e:  # noqa: BLE001
            st.error(str(e))
    st.caption("Tip: start with a small repo. It takes a minute or two.")


# ---------- Welcome screen (no repo yet) ----------
slug = st.session_state.get("slug")
if not slug:
    st.markdown('<p class="hero">Understand any codebase in minutes</p>', unsafe_allow_html=True)
    st.markdown(
        '<p class="muted">Ask questions about a GitHub repo in plain English. '
        "Every answer links to the exact lines of code it came from.</p>",
        unsafe_allow_html=True,
    )
    st.write("")
    for col, (title, text) in zip(st.columns(3), [
        ("1. Paste a link", "Add any public GitHub repo in the sidebar."),
        ("2. We read it", "Code is split by function and every commit is indexed."),
        ("3. Ask anything", "“Where is login handled?” “Why did this change?”"),
    ]):
        with col.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(text)
    st.stop()

meta = store.load_repo_meta(slug) or {}
stats = repo_stats(slug, meta.get("sha", ""))

# ---------- Header ----------
left, right = st.columns([3, 1])
with left:
    st.markdown(f'<p class="hero">{slug}</p>', unsafe_allow_html=True)
    st.caption(f"Branch `{meta.get('branch', '?')}` · commit `{meta.get('sha', '')[:8]}`")
with right:
    st.write("")
    st.link_button("Open on GitHub ↗", meta.get("web_url", "https://github.com"), width="stretch")

overview_tab, chat_tab, arch_tab, onboard_tab, issues_tab = st.tabs(
    ["Overview", "Ask", "Architecture", "Onboarding", "Good first issues"]
)

# ---------- Overview ----------
with overview_tab:
    langs = stats["languages"]
    # prefer a real programming language over docs/config files
    code_langs = [l for l, _ in langs.most_common() if l not in ("docs & config", "other")]
    top_lang = code_langs[0] if code_langs else ("Docs only" if langs else "—")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Files", f"{stats['files']:,}")
    m2.metric("Code pieces", f"{meta.get('chunks', 0):,}", help="Functions, classes and modules")
    m3.metric("Commits", f"{meta.get('commits', 0):,}", help=f"Last {config.MAX_COMMITS} at most")
    m4.metric("Main language", nice_lang(top_lang))

    st.write("")
    c1, c2 = st.columns(2)
    with c1.container(border=True):
        st.markdown("**Languages**")
        st.caption("How the code is split by language")
        if langs:
            st.altair_chart(hbar(Counter({nice_lang(k): v for k, v in langs.items()})), width="stretch")
    with c2.container(border=True):
        st.markdown("**Activity over time**")
        if stats["first"] is not None:
            first, last = f"{stats['first']:%b %Y}", f"{stats['last']:%b %Y}"
            st.caption(f"Commits per month · {first}" + (f" → {last}" if last != first else ""))
            st.altair_chart(month_chart(stats["by_month"]), width="stretch")
        else:
            st.caption("No commit history found.")

    c3, c4 = st.columns(2)
    with c3.container(border=True):
        st.markdown("**Top contributors**")
        st.caption("Who wrote the most commits")
        if stats["authors"]:
            st.altair_chart(hbar(stats["authors"], 6), width="stretch")
    with c4.container(border=True):
        st.markdown("**Most-changed files**")
        st.caption("Good places to start reading")
        hot = stats["hot_files"].most_common(6)
        if hot:
            st.dataframe(
                pd.DataFrame(hot, columns=["File", "Times changed"]),
                hide_index=True, width="stretch",
                column_config={"Times changed": st.column_config.ProgressColumn(
                    format="%d", min_value=0, max_value=hot[0][1])},
            )

    with st.container(border=True):
        st.markdown("**Recent changes**")
        for c in stats["recent"]:
            when = f"{c['date']:%d %b %Y}" if pd.notna(c["date"]) else ""
            msg = (c.get("message") or "").splitlines()[0][:100]
            st.markdown(
                f"[`{c['sha'][:7]}`]({rag.commit_link(meta, c['sha'])}) **{msg}**  \n"
                f"<span class='muted'>{c['author']} · {when}</span>",
                unsafe_allow_html=True,
            )

# ---------- Ask ----------
with chat_tab:
    st.session_state.setdefault("messages", [])

    if not st.session_state.messages:
        st.markdown("#### What would you like to know?")
        st.caption("Pick a question or type your own below.")
    examples = ["Where is authentication handled?", "How does a request flow through this app?",
                "Why was the most recent big change made?", "What are the main modules?"]
    clicked = st.pills("Try asking", examples, label_visibility="collapsed", key=f"pill_{len(st.session_state.messages)}")

    for m in st.session_state.messages:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m.get("sources"):
                cited = [s for s in m["sources"] if s["cited"]]
                with st.expander(f"{len(cited)} sources used · {len(m['sources'])} searched"):
                    for s in m["sources"]:
                        kind = "Code" if s["type"] == "code" else "Commit"
                        tag = "**used**" if s["cited"] else "<span class='muted'>not used</span>"
                        st.markdown(f"**S{s['n']}** [{s['label']}]({s['url']}) · {kind} · {tag}",
                                    unsafe_allow_html=True)

    q = st.chat_input("Ask about the code or its history…") or clicked
    if q:
        st.session_state.messages.append({"role": "user", "content": q})
        with st.spinner("Searching code and history…"):
            res = rag.answer(slug, q)
        st.session_state.messages.append({"role": "assistant", "content": res["answer"], "sources": res["sources"]})
        st.rerun()

    if st.session_state.messages and st.button("Clear chat"):
        st.session_state.messages = []
        st.rerun()


# ---------- Architecture ----------
def render_mermaid(code: str, height: int = 650):
    components.html(f"""
      <div class="mermaid">{code}</div>
      <script type="module">
        import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs';
        mermaid.initialize({{ startOnLoad: true, theme: 'neutral' }});
      </script>""", height=height, scrolling=True)


def ai_section(title: str, text: str, button: str, key: str, make):
    """Shared layout for the three 'generate something' tabs."""
    st.markdown(f"#### {title}")
    st.caption(text)
    if st.button(button, type="primary", key=f"btn_{key}"):
        with st.spinner("Working on it…"):
            st.session_state[key] = make()
    return st.session_state.get(key)


with arch_tab:
    code = ai_section("Architecture map", "A diagram of the main parts of the repo and how they connect.",
                      "Draw the diagram", f"arch_{slug}", lambda: extras.architecture_mermaid(slug))
    if code:
        with st.container(border=True):
            render_mermaid(code)
        with st.expander("Diagram code (paste into a README)"):
            st.code(code, language="mermaid")

with onboard_tab:
    g = ai_section("Onboarding guide", "A short guide for someone new to this repo: setup, layout, where to start.",
                   "Write the guide", f"guide_{slug}", lambda: extras.onboarding_guide(slug))
    if g:
        with st.container(border=True):
            st.markdown(g)
        st.download_button("Download as ONBOARDING.md", g, file_name="ONBOARDING.md")

with issues_tab:
    data = ai_section("Good first issues", "Easy ways to start contributing: labelled issues and TODO comments.",
                      "Find issues", f"gfi_{slug}", lambda: extras.good_first_issues(slug))
    if data:
        i1, i2 = st.columns(2)
        i1.metric("Beginner issues", len(data["issues"]))
        i2.metric("TODO / FIXME notes", len(data["todos"]))
        with st.container(border=True):
            st.markdown("**Open issues labelled for newcomers**")
            if data["issues"]:
                for i in data["issues"]:
                    st.markdown(f"- [{i['title']}]({i['url']}) `{i['label']}`")
            else:
                st.caption("None labelled right now.")
        with st.container(border=True):
            st.markdown("**TODO / FIXME comments you could pick up**")
            for t in data["todos"]:
                st.markdown(f"- {t['text']} · [{t['where']}]({t['url']})")
