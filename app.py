"""Streamlit UI.  Run:  streamlit run app.py"""
import json

import streamlit as st
import streamlit.components.v1 as components

from repochat import config, extras, rag
from repochat.indexer import index_repo
from repochat.repo_loader import parse_url

st.set_page_config(page_title="RepoChat", page_icon="💬", layout="wide")
st.title("💬 RepoChat")
st.caption(f"Chat with any GitHub repo and its history · provider: **{config.PROVIDER}**")

# ---------- Sidebar: pick + index a repo ----------
with st.sidebar:
    url = st.text_input("GitHub repo URL", placeholder="https://github.com/pallets/flask")
    if st.button("Index repo", type="primary", disabled=not url):
        bar = st.progress(0.0, text="Starting…")
        logbox = st.empty()

        def prog(stage, done, total):
            bar.progress(done / max(total, 1), text=f"Embedding {stage}: {done}/{total}")

        try:
            meta = index_repo(url, log=lambda m: logbox.info(m), progress=prog)
            st.session_state.slug = meta["slug"]
            st.session_state.messages = []
            st.success(f"Indexed {meta['chunks']} code chunks and {meta['commits']} commits.")
        except Exception as e:  # noqa: BLE001
            st.error(str(e))
    elif url:
        try:
            owner, name = parse_url(url)
            if rag.store.load_repo_meta(f"{owner}/{name}"):
                st.session_state.slug = f"{owner}/{name}"
        except ValueError:
            pass

slug = st.session_state.get("slug")
if not slug:
    st.info("Paste a GitHub URL in the sidebar and click **Index repo**. Small repos take a minute or two.")
    st.stop()

st.subheader(slug)
chat_tab, arch_tab, onboard_tab, issues_tab = st.tabs(["Chat", "Architecture", "Onboarding", "Good first issues"])

# ---------- Chat ----------
with chat_tab:
    st.session_state.setdefault("messages", [])
    for m in st.session_state.messages:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m.get("sources"):
                with st.expander("Sources"):
                    for s in m["sources"]:
                        mark = "✅" if s["cited"] else "·"
                        st.markdown(f"{mark} **S{s['n']}** [{s['label']}]({s['url']}) — {s['type']}, score {s['score']}")

    examples = ["Where is authentication handled?", "How does a request flow through this app?",
                "Why was the most recent big change made?"]
    cols = st.columns(len(examples))
    clicked = next((q for c, q in zip(cols, examples) if c.button(q, use_container_width=True)), None)
    q = st.chat_input("Ask about the code or its history…") or clicked
    if q:
        st.session_state.messages.append({"role": "user", "content": q})
        with st.spinner("Searching code and history…"):
            res = rag.answer(slug, q)
        st.session_state.messages.append({"role": "assistant", "content": res["answer"], "sources": res["sources"]})
        st.rerun()

# ---------- Architecture ----------
def render_mermaid(code: str, height: int = 650):
    components.html(f"""
      <div class="mermaid">{code}</div>
      <script type="module">
        import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs';
        mermaid.initialize({{ startOnLoad: true, theme: 'neutral' }});
      </script>""", height=height, scrolling=True)

with arch_tab:
    if st.button("Generate architecture diagram"):
        with st.spinner("Reading the repo structure…"):
            st.session_state[f"arch_{slug}"] = extras.architecture_mermaid(slug)
    code = st.session_state.get(f"arch_{slug}")
    if code:
        render_mermaid(code)
        with st.expander("Mermaid source (paste into a README)"):
            st.code(code, language="mermaid")

# ---------- Onboarding ----------
with onboard_tab:
    if st.button("Write onboarding guide"):
        with st.spinner("Writing…"):
            st.session_state[f"guide_{slug}"] = extras.onboarding_guide(slug)
    if g := st.session_state.get(f"guide_{slug}"):
        st.markdown(g)
        st.download_button("Download guide.md", g, file_name="ONBOARDING.md")

# ---------- Good first issues ----------
with issues_tab:
    if st.button("Find good first issues"):
        with st.spinner("Checking GitHub issues and TODOs…"):
            st.session_state[f"gfi_{slug}"] = extras.good_first_issues(slug)
    if data := st.session_state.get(f"gfi_{slug}"):
        st.markdown("#### Open issues labelled for newcomers")
        if data["issues"]:
            for i in data["issues"]:
                st.markdown(f"- [{i['title']}]({i['url']}) `{i['label']}`")
        else:
            st.write("None labelled right now.")
        st.markdown("#### TODO / FIXME comments you could pick up")
        for t in data["todos"]:
            st.markdown(f"- {t['text']} — [{t['where']}]({t['url']})")
