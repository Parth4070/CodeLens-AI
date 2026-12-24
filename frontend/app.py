import html
import json
import os
import time

import requests
import streamlit as st

# ============================================================
# Configuration
# ============================================================

API_URL = os.getenv(
    "CODELENS_API_URL",
    "http://127.0.0.1:8000"
)


# ============================================================
# Page configuration
# ============================================================

st.set_page_config(
    page_title="CodeLens AI",
    page_icon="⌘",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ============================================================
# Custom CSS
# ============================================================

st.markdown(
    """
    <style>

    /* ---------- Global ---------- */

    .stApp {
        background: #0b0f14;
    }

    .main .block-container {
        max-width: 1200px;
        padding-top: 2rem;
        padding-bottom: 3rem;
    }

    /* ---------- Header ---------- */

    .hero {
        padding: 1rem 0 1.5rem 0;
    }

    .hero-title {
        font-size: 2.5rem;
        font-weight: 800;
        letter-spacing: -1px;
        margin-bottom: 0.25rem;
    }

    .hero-title span {
        color: #8b7cff;
    }

    .hero-subtitle {
        color: #8b949e;
        font-size: 1.05rem;
    }

    /* ---------- Cards ---------- */

    .card {
        background: #111720;
        border: 1px solid #222b36;
        border-radius: 12px;
        padding: 1.2rem;
        margin-bottom: 1rem;
    }

    .source-card {
        background: #111720;
        border: 1px solid #252f3b;
        border-radius: 10px;
        padding: 0.9rem 1rem;
        margin-top: 0.6rem;
    }

    .source-file {
        font-weight: 700;
        color: #e6edf3;
        font-size: 0.95rem;
    }

    .source-file a {
        color: #e6edf3;
        text-decoration: none;
    }

    .source-file a:hover {
        color: #8b7cff;
        text-decoration: underline;
    }

    .source-symbol {
        color: #9aa5b1;
        font-size: 0.85rem;
        margin-top: 0.25rem;
    }

    .source-lines {
        color: #6f7b88;
        font-size: 0.78rem;
        margin-top: 0.3rem;
    }

    /* ---------- Sidebar ---------- */

    section[data-testid="stSidebar"] {
        background: #0e131a;
        border-right: 1px solid #202832;
    }

    /* ---------- Buttons ---------- */

    .stButton > button {
        border-radius: 8px;
        font-weight: 600;
    }

    /* ---------- Chat ---------- */

    .answer-label {
        color: #8b7cff;
        font-size: 0.8rem;
        font-weight: 700;
        letter-spacing: 1px;
        margin-bottom: 0.5rem;
    }

    .sources-label {
        color: #8b7cff;
        font-size: 0.8rem;
        font-weight: 700;
        letter-spacing: 1px;
        margin-top: 1.5rem;
        margin-bottom: 0.5rem;
    }

    /* ---------- Status ---------- */

    .status {
        padding: 0.45rem 0.7rem;
        border-radius: 7px;
        font-size: 0.8rem;
        background: #122016;
        border: 1px solid #24492d;
        color: #7ee787;
        display: inline-block;
    }

    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# Session state
# ============================================================

if "repo_id" not in st.session_state:
    st.session_state.repo_id = ""

if "repo_name" not in st.session_state:
    st.session_state.repo_name = ""

if "messages" not in st.session_state:
    st.session_state.messages = []


# How many previous messages are sent with each question (the backend
# trims further to its own token budget).
HISTORY_MESSAGES = 6

# Seconds between job status polls while indexing.
POLL_INTERVAL = 1.0

# Give up waiting for an indexing job after this long.
INDEX_TIMEOUT = 60 * 60


# ============================================================
# Helpers
# ============================================================

def error_detail(response: requests.Response) -> str:
    try:
        res_json = response.json()
        detail = (
            res_json.get("detail", response.text)
            if isinstance(res_json, dict)
            else str(res_json)
        )
    except Exception:
        detail = response.text

    detail = str(detail or "").strip()
    return detail or f"Server returned HTTP {response.status_code}"


def render_sources(sources: list[dict]):
    if not sources:
        return

    st.markdown(
        '<div class="sources-label">SOURCES</div>',
        unsafe_allow_html=True,
    )

    for source in sources:
        file_path = html.escape(source.get("file_path") or "Unknown file")
        url = source.get("url")

        if url:
            file_html = (
                f'<a href="{html.escape(url, quote=True)}" target="_blank" '
                f'rel="noopener noreferrer">📄 {file_path} ↗</a>'
            )
        else:
            file_html = f"📄 {file_path}"

        symbols = [
            s for s in (source.get("class_name"), source.get("function_name")) if s
        ]
        symbol_text = html.escape(
            " → ".join(symbols) if symbols else source.get("chunk_type", "")
        )

        start_line = source.get("start_line")
        end_line = source.get("end_line")
        line_text = f"Lines {start_line}–{end_line}" if start_line and end_line else ""

        st.markdown(
            f'<div class="source-card">'
            f'<div class="source-file">{file_html}</div>'
            f'<div class="source-symbol">{symbol_text}</div>'
            f'<div class="source-lines">{line_text}</div>'
            f"</div>",
            unsafe_allow_html=True,
        )


def render_interpretation(question: str, standalone: str | None):
    if standalone and standalone.strip() != question.strip():
        st.caption(f"🔎 Searched for: *{standalone}*")


def index_repository(url: str):
    """Start an indexing job and follow its progress until it finishes."""
    try:
        response = requests.post(
            f"{API_URL}/github/clone",
            json={"repo_url": url},
            timeout=30,
        )
    except requests.exceptions.ConnectionError:
        st.error("Cannot connect to CodeLens API. Make sure FastAPI is running.")
        return

    if response.status_code not in (200, 202):
        st.error(f"Indexing failed: {error_detail(response)}")
        return

    job = response.json()
    job_id = job["job_id"]

    if job.get("already_running"):
        st.info(f"{job['repository']} is already being indexed. Following that job.")

    status_text = st.empty()
    progress_bar = st.progress(0.0)
    started = time.time()

    while True:
        try:
            response = requests.get(f"{API_URL}/jobs/{job_id}", timeout=10)
        except requests.exceptions.ConnectionError:
            status_text.empty()
            progress_bar.empty()
            st.error("Lost connection to the CodeLens API while indexing.")
            return

        if response.status_code != 200:
            status_text.empty()
            progress_bar.empty()
            st.error(f"Could not read indexing status: {error_detail(response)}")
            return

        job = response.json()
        status_text.caption(f"⏳ {job.get('message') or job.get('stage')}")
        if job.get("progress") is not None:
            progress_bar.progress(min(float(job["progress"]), 1.0))

        if job["status"] == "completed":
            status_text.empty()
            progress_bar.empty()

            result = job.get("result") or {}
            st.session_state.repo_id = result.get("repo_id", job["repo_id"])
            st.session_state.repo_name = result.get("repository", job["repository"])
            st.session_state.messages = []

            st.success(
                f"Indexed {st.session_state.repo_name} "
                f"({result.get('document_count', 0)} chunks from "
                f"{result.get('files_indexed', 0)} files)"
            )
            if result.get("skipped_count"):
                st.caption(f"Skipped {result['skipped_count']} file(s) that could not be parsed.")
            return

        if job["status"] == "failed":
            status_text.empty()
            progress_bar.empty()
            st.error(f"Indexing failed: {job.get('error') or 'unknown error'}")
            return

        if time.time() - started > INDEX_TIMEOUT:
            st.warning("Indexing is taking very long; check the backend logs.")
            return

        time.sleep(POLL_INTERVAL)


def stream_answer(question: str, history: list[dict], meta: dict):
    """
    Yield answer text from /rag/ask/stream. Sources and the rewritten
    question arrive in the first ("meta") event and are stored in `meta`.
    """
    with requests.post(
        f"{API_URL}/rag/ask/stream",
        json={
            "repo_id": st.session_state.repo_id,
            "question": question,
            "top_k": 5,
            "history": history,
        },
        stream=True,
        timeout=(10, 300),
    ) as response:

        if response.status_code != 200:
            raise RuntimeError(f"Request failed: {error_detail(response)}")

        for line in response.iter_lines(decode_unicode=True):
            if not line:
                continue

            event = json.loads(line)
            kind = event.get("type")

            if kind == "meta":
                meta["sources"] = event.get("sources", [])
                meta["standalone_question"] = event.get("standalone_question")
            elif kind == "token":
                yield event.get("content", "")
            elif kind == "error":
                raise RuntimeError(event.get("detail", "Streaming failed"))
            elif kind == "done":
                return


# ============================================================
# Sidebar
# ============================================================

with st.sidebar:

    st.markdown("## ⌘ CodeLens AI")

    st.caption("Repository Intelligence")

    st.divider()

    st.markdown("### Repository")

    repo_url = st.text_input(
        "GitHub Repository URL",
        placeholder="https://github.com/user/repository",
    )

    if st.button(
        "Clone & Index Repository",
        use_container_width=True,
        type="primary",
    ):

        if not repo_url.strip():
            st.warning("Enter a GitHub repository URL first.")
        else:
            index_repository(repo_url.strip())

    st.divider()

    if st.session_state.repo_id:

        st.markdown("### Active Repository")

        st.markdown(
            f"""
            <div class="status">
                ● {html.escape(st.session_state.repo_name)}
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.caption(
            f"Repository ID: `{st.session_state.repo_id}`"
        )

        if st.session_state.messages and st.button(
            "Clear conversation",
            use_container_width=True,
        ):
            st.session_state.messages = []
            st.rerun()

    else:

        st.info(
            "Clone a GitHub repository to start asking questions."
        )

    st.divider()

    st.caption("CodeLens AI")
    st.caption("AI-powered repository understanding")


# ============================================================
# Main header
# ============================================================

st.markdown(
    """
    <div class="hero">
        <div class="hero-title">
            <span>CodeLens</span> AI
        </div>
        <div class="hero-subtitle">
            Understand your codebase with natural language.
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# Empty state
# ============================================================

if not st.session_state.repo_id:

    st.markdown(
        """
        <div class="card">

        ### 👋 Welcome to CodeLens

        Connect a GitHub repository from the sidebar and ask
        questions about its codebase. Follow-up questions
        remember the conversation.

        <br>

        **Try questions like:**

        - Where are users created?
        - How does authentication work?
        - Where is the database initialized?
        - What does `create_user()` do? *…and where is it called?*
        - How does the API handle requests?

        </div>
        """,
        unsafe_allow_html=True,
    )


# ============================================================
# Chat history
# ============================================================

for message in st.session_state.messages:

    with st.chat_message(message["role"]):

        st.markdown(message["content"])

        if message["role"] == "assistant":
            render_interpretation(
                message.get("question", ""),
                message.get("standalone_question"),
            )
            render_sources(message.get("sources", []))


# ============================================================
# Chat input
# ============================================================

question = st.chat_input(
    "Ask anything about your repository..."
)


if question:

    if not st.session_state.repo_id:

        st.warning(
            "Please clone and index a repository first."
        )

        st.stop()

    # Conversation so far (before this question), sent for follow-ups.
    history = [
        {"role": m["role"], "content": m["content"]}
        for m in st.session_state.messages[-HISTORY_MESSAGES:]
    ]

    st.session_state.messages.append(
        {
            "role": "user",
            "content": question,
        }
    )

    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):

        meta: dict = {}

        try:
            with st.spinner("Analyzing your codebase..."):
                stream = stream_answer(question, history, meta)
                # Pull the first fragment inside the spinner: retrieval and
                # the question rewrite happen before any text arrives.
                first = next(stream, "")

            def full_stream():
                if first:
                    yield first
                yield from stream

            answer = st.write_stream(full_stream())

            if isinstance(answer, list):
                answer = "".join(str(part) for part in answer)

            render_interpretation(question, meta.get("standalone_question"))
            render_sources(meta.get("sources", []))

            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": answer or "No answer returned.",
                    "sources": meta.get("sources", []),
                    "question": question,
                    "standalone_question": meta.get("standalone_question"),
                }
            )

        except requests.exceptions.ConnectionError:
            st.error(
                "Cannot connect to CodeLens API. "
                "Make sure FastAPI is running."
            )

        except requests.exceptions.Timeout:
            st.error(
                "The request timed out. "
                "The repository or LLM may be taking too long."
            )

        except Exception as e:
            st.error(str(e))
