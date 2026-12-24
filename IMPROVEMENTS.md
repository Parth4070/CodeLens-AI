# CodeLens AI — Improvement Roadmap

Status key: [ ] todo · [~] in progress · [x] done
Created: 2026-12-23. Update the checkboxes as items are completed.
Phase 1 (items 1-8, 24, 25) done on branch `week1-fixes` (based on `fastembed-changes`), 2026-12-23.
Phase 2 (items 9, 10, 11, 13, 31) done on branch `week1-fixes`, 2026-12-24.

---

## 1. Critical fixes (bugs that break real usage)

- [x] **1. Unsupported files crash indexing.** `FileFilter` allows `.js/.ts/.go/.rs/.java/.c…`, but `ParserFactory` raises `ValueError` for them, and `IndexingService` re-raises. Result: any non-pure-Python repo fails to index.
  Fix: skip unsupported files with a warning, or fall back to `TextParser`/`TextChunker`. Keep the two lists in sync.
  Files: `services/github/file_filter.py`, `services/parser/parser_factory.py`, `services/indexing/indexing_service.py`

- [x] **2. `repo_id` collisions.** `repo_id` = last URL segment only, so `a/utils` and `b/utils` share a workspace folder and mix chunks in Qdrant.
  Fix: use `owner__repo` (or a hash of the URL) as `repo_id` and as the workspace folder name.
  Files: `services/github/clone_service.py`, `api/github.py`, `services/indexing/indexing_service.py`

- [x] **3. Stale vectors on re-index.** Deterministic chunk IDs upsert in place, but chunks from deleted or renamed code are never removed.
  Fix: delete the repo's points (Qdrant delete with a `repo_id` filter) before upserting.
  Files: `services/vectorstore/qdrant_service.py`, `services/indexing/indexing_service.py`

- [x] **4. Ollama context window not set.** `ChatOllama` uses Ollama's small default `num_ctx` (~2k–4k tokens) even though llama3.2 supports 128k. Overflow is **silently truncated from the start of the prompt**, so the system instructions get lost.
  Fix: `ChatOllama(..., num_ctx=settings.OLLAMA_NUM_CTX)`, configurable via `.env` (e.g. 8192).
  Files: `services/llm/llm_service.py`, `config/settings.py`, `.env.example`

- [x] **5. No token budget for the prompt.** `ContextBuilder` pastes all `top_k` chunks in whole, and class chunks or whole-file text chunks can be huge.
  Fix: add chunks in rerank order until the token budget runs out, and truncate or skip the rest.
  Files: `services/rag/context_builder.py`

- [x] **6. 512-token embedding/reranker limit.** `bge-small-en-v1.5` and `bge-reranker-base` only read ~512 tokens. The rest of a large class or file is invisible to search.
  Fix: split oversized class and text chunks into overlapping ~400–500-token pieces (keep class/function metadata on each piece).
  Files: `services/chunking/code_chunker.py`, `services/chunking/text_chunker.py`

- [x] **7. Config split.** `Settings` (pydantic, `extra="forbid"`) vs direct `os.getenv` in `LLMService` and `QdrantService`.
  Fix: make every service read from `settings`. Remove the stray module-level `def __init__` in `qdrant_service.py` and the debug `print`s in `qdrant_service.py`/`retrieval_service.py`. Delete or fill the empty `core/config.py`.

- [x] **8. Blocking calls inside `async def` endpoints.** Clone, embedding and LLM calls are synchronous and freeze the event loop, so the server handles one request at a time.
  Fix: declare the endpoints as plain `def` (FastAPI runs them in a threadpool) or wrap the calls with `run_in_threadpool`.
  Files: `api/github.py`, `api/rag.py`

---

## 2. Core features

- [x] **9. Conversation memory / follow-up questions.** Today every `/rag/ask` call is stateless: the frontend shows the history but sends only `question`.
  Plan:
  a) Add `history: list[{role, content}] = []` to `AskRequest`; the frontend sends the last 4–6 turns from `st.session_state.messages`.
  b) **Query rewriting**: before retrieval, ask the LLM to turn (history + follow-up) into a standalone question. This is essential because retrieval on "how does *it* handle errors?" fails otherwise.
  c) Put the history into the prompt as proper chat messages (stop flattening `format_messages` into one string in `RAGService.ask`).
  Files: `models/ask.py`, `services/rag/rag_service.py`, `services/llm/llm_service.py`, `frontend/app.py`

- [x] **10. Streaming answers.** Add an SSE endpoint `/rag/ask/stream` and use `st.write_stream` in Streamlit.

- [x] **11. Background indexing jobs.** Indexing inside one HTTP request times out on big repos.
  Plan: `POST /github/clone` returns `job_id`, a worker does the indexing, and `GET /jobs/{id}` reports progress (files parsed, chunks embedded).

- [ ] **12. Repo management.** `GET /repos` (list indexed repos), `DELETE /repos/{id}` (remove the workspace folder and its vectors). The UI lets you switch between indexed repos without re-cloning.

- [x] **13. Clickable citations.** Store `owner/repo` and the commit SHA, then render sources as `https://github.com/o/r/blob/<sha>/path#L10-L40`.

- [ ] **14. "Not found" threshold.** If the top rerank score is below a cutoff, answer "not found in this repo" instead of letting the LLM guess.

---

## 3. Standout features (differentiators)

- [ ] **15. Multi-language AST parsing via tree-sitter** (JS/TS/Go/Java/Rust): real function and class chunks for every language. Biggest capability jump.
- [ ] **16. Hybrid search**: dense + sparse/BM25 in Qdrant (named sparse vector + fusion). Fixes exact-identifier queries like `calculate_hash`.
- [ ] **17. Code graph**: extract imports, calls and inheritance. Use it to expand retrieved context with neighbouring functions, and to answer "who calls X?" / "what breaks if I change Y?". Visualize it in the UI.
- [ ] **18. Incremental re-indexing**: store the last indexed SHA, diff against new commits, re-embed only the changed files.
- [ ] **19. Auto repo overview** on first load: architecture summary, key modules, suggested starter questions.
- [ ] **20. Private repos**: accept a GitHub token or set up a GitHub App.
- [ ] **21. Evaluation harness**: a set of golden questions with expected files. Measure retrieval hit rate, MRR and answer faithfulness, and publish the numbers in the README. Strong portfolio signal.
- [ ] **22. Agent mode**: LLM tool use (`search_code`, `read_file`, `grep`, `list_dir`) over several steps instead of a single retrieval.
- [ ] **23. More interfaces**: VS Code extension, CLI (`codelens ask "..."`), or an MCP server so Claude Code and similar tools can query an indexed repo.

---

## 4. Deployability

- [x] **24. Write `backend/Dockerfile`** (currently empty): slim Python base, download the HF models during the build, non-root user.
- [x] **25. Full `docker-compose.yml`**: qdrant + backend + frontend (+ optional ollama and worker), healthchecks, volumes for `workspace/` and the HF model cache. One `docker compose up` starts everything.
- [~] **26. Lighter image**: CPU-only torch (the current pin pulls GBs of CUDA wheels), or a hosted embedding/rerank API (Jina/Voyage/Cohere), or ONNX/fastembed. Goal: image from ~5 GB to under 1 GB, so free hosting works.
  _Partial (week 1): dropped unused `langchain`/`langchain-community` from backend/requirements.txt; fastembed/ONNX already replaced torch on the fastembed-changes branch._
- [~] **27. Load models once**: share one embedding model, one reranker and one Qdrant client through FastAPI `lifespan` + dependency injection. Today several services each create their own instances at import time.
  _Partial (week 2): services are `lru_cache` singletons injected via FastAPI `Depends` (`app/api/dependencies.py`); one shared Qdrant client per process. Models were already shared class-level. Todo: warm models in `lifespan` at startup._
- [~] **28. Security for public hosting**:
  - allowlist `https://github.com/...` URLs only (block `file://` and internal hosts / SSRF)
  - cap repo size and file count
  - sanitize repo names (the `/github/scan/{repository_name}` endpoint builds a path from user input)
  - rate limiting, API key/auth, CORS config
  _Partial (week 1): URL allowlist (http(s) owner/repo only), repo-id validation + path-traversal guard on `/github/scan`, and a `MAX_FILE_BYTES` cap. Still todo: repo size cap, rate limiting, auth, CORS._
- [ ] **29. Real health check**: `/health` also checks Qdrant and LLM reachability.
- [ ] **30. Proper errors and observability**: specific 4xx/5xx codes instead of a blanket 500, structured JSON logs with request IDs, optional Langfuse/LangSmith tracing to see what was retrieved and what was sent to the LLM.
- [x] **31. Tests + CI**: turn the `backend/tests/*.py` print scripts into real pytest tests (parser, chunker, filter, context builder as unit tests; Qdrant and LLM mocked). Remove `tests/` from `.gitignore`. Add ruff and a GitHub Actions workflow (lint + test + Docker build).
- [ ] **32. Dependency cleanup**: unify the root `requirements.txt` (pinned freeze) and `backend/requirements.txt` (loose), or move to `pyproject.toml` + `uv`. Remove the committed `__pycache__/*.pyc` files from git.
- [ ] **33. Hosting plan**: Qdrant Cloud (free tier) + Groq for the LLM, backend on Render/Railway/Fly.io, frontend on Streamlit Community Cloud (or later React/Next.js on Vercel).

---

## Suggested order

1. **Phase 1:** items 1–8, 24, 25 (fix the bugs; one-command run)
2. **Phase 2:** items 9, 10, 11, 13, 31 (follow-ups, streaming, background jobs, citations, tests/CI)
3. **Phase 3:** items 26, 27, 28, 33 (lighten, secure, deploy publicly)
4. **Phase 4 (standout):** items 15, 16, 21, 17, in that order
