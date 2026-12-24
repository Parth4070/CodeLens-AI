# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

CodeLens AI is a RAG system for codebases: it clones a GitHub repo, chunks the files (Python by AST, everything else as line-split text), embeds them into Qdrant, and answers questions with file and line citations. The backend is FastAPI (`backend/`) and the UI is a single Streamlit file (`frontend/app.py`).

## Roadmap

`IMPROVEMENTS.md` at the repo root is the agreed, prioritized improvement list: bugs, features, deployability, and phase order. Read it before starting improvement work, and tick off items there as they're completed.

## Commands

Run everything from inside a virtualenv at the repo root (`venv/`, which `.vscode/settings.json` points at).

```bash
pip install -r backend/requirements.txt   # what the Docker image uses (root requirements.txt is an older Windows freeze)

docker compose up --build                 # full stack: qdrant + backend :8000 + frontend :8501 (+ --profile ollama)
docker compose up -d qdrant               # just Qdrant on :6333, for local dev

cd backend && uvicorn app.main:app --reload --port 8000   # API, Swagger at /docs
cd frontend && streamlit run app.py                       # UI on :8501; backend URL from CODELENS_API_URL
python backend/scripts/download_models.py                 # pre-fetch the embedding + reranker models
```

Settings load `.env` from the CWD **and** `backend/.env`. `WORKSPACE_DIR` is absolute (default `backend/workspace`), so the backend can be started from any directory. Real environment variables override `.env`.

### Tests and lint

```bash
cd backend
pip install -r requirements-dev.txt
pytest                                   # ~100 tests, offline, a few seconds
pytest tests/test_rag_service.py -k follow_up
ruff check . ../frontend                 # config in backend/pyproject.toml (E,F,W,I,B)
RUN_MODEL_TESTS=1 pytest tests/test_real_models.py   # real fastembed + ONNX reranker
```

`tests/conftest.py` sets env vars **before** importing `app` (`QDRANT_URL=:memory:`, `LLM_PROVIDER=ollama`, chunk and budget sizes), so your `backend/.env` doesn't leak into tests. It provides `FakeEmbedding` (hashed bag-of-words), `FakeReranker` (keyword overlap), `StubLLM` (recognises condense-question calls by their system prompt and returns `.rewrite`; answer calls return `.answer`; records `.calls`), a per-test in-memory `qdrant`, `sample_repo`, and `indexed_repo` (indexed as `acme__demo` with GitHub metadata). API tests use `app.dependency_overrides` on the `get_*` functions in `app/api/dependencies.py`.

`backend/tests/legacy/` holds the old print-style scripts. It's gitignored and excluded from collection.

CI: `.github/workflows/ci.yml` runs ruff, pytest, the real-model test and `docker compose build`.

## Architecture

The request flow runs across `api/` → `services/`. Services are process-wide singletons built lazily by the `@lru_cache` `get_*` functions in `app/api/dependencies.py` and injected with `Depends(...)`. Use those, not module globals. `QdrantService` instances share one `QdrantClient` per process (required for `:memory:` mode). The fastembed embedding model and the ONNX reranker are loaded lazily, once per process, as class-level `_shared_model`s. Endpoints are plain `def` on purpose: everything below them blocks, and FastAPI runs sync endpoints in a threadpool. Don't turn them back into `async def`.

All configuration lives in `app/config/settings.py` (`settings`). Don't add `os.getenv` calls for app config.

**Indexing** (`POST /github/clone` → 202 + `job_id`; poll `GET /jobs/{id}`):
0. The endpoint only validates the URL and submits `run_indexing_job` (in `api/github.py`) to `JobManager` (`services/jobs/job_manager.py`). That's an in-memory `ThreadPoolExecutor` (`INDEX_WORKERS`). It reuses an active job for the same `repo_id` instead of starting a second one. Job state is lost on restart. Progress reaches the job through `IndexingService.index_repository(..., progress=callback(stage, current, total))`.
1. `parse_repo_url` (`services/github/repo_url.py`) validates the URL (http(s) `owner/repo` only) and returns a `RepoRef`. Its **`repo_id = "<owner>__<repo>"`** is used as both the Qdrant payload key and the workspace folder name.
2. `CloneService.clone_repository` shallow-clones into `WORKSPACE_DIR/<repo_id>`, reads the HEAD commit SHA, strips `.git`, and returns `ClonedRepo(path, commit_sha)`. `repo_path()` guards against path traversal.
3. `RepositoryService` scans the files. `FileFilter` applies ignored dirs (relative to the repo root), lockfiles, minified files and `MAX_FILE_BYTES`, and asks **`ParserFactory.is_supported`**, the single source of truth for file types.
4. `ParserFactory`: `.py` goes to `PythonParser` (AST). Every other supported extension (JS/TS/Go/… and docs/config) goes to `TextParser`. If the Python parse fails (Py2 code, bad encoding), `IndexingService` falls back to text. Any per-file error is logged and the file is skipped, so it never fails the whole repo. Skipped files are returned in the response.
5. `CodeChunker` emits imports / class-summary / method / function docs. `TextChunker` emits line-split docs. Both split anything over `CHUNK_MAX_CHARS` with `chunking/splitter.split_by_lines` (line-bounded, overlapping, keeps `start_line`/`end_line`), because the embedder and reranker only read ~512 tokens. `file_path` metadata is **repo-relative with `/`**.
6. `IndexingService` adds `repo_metadata` (`repo_host`, `repo_owner`, `repo_name`, `commit_sha`) to every chunk. Citation URLs are built from these. It embeds in `EMBED_BATCH_SIZE` batches, **then** calls `QdrantService.delete_repo(repo_id)`, then upserts in batches. Embedding comes first so a failure keeps the old index, and the delete keeps stale chunks from lingering.

**Querying** (`POST /rag/ask`, or `POST /rag/ask/stream` for NDJSON):
1. `RAGService.prepare` trims `history` with `select_history` (`MAX_HISTORY_TURNS`, `HISTORY_MAX_TOKENS`; keeps the newest turns). If any history is left, `condense_question` asks the LLM to rewrite the follow-up into a standalone question. It falls back to the original question on error or an overlong reply. Retrieval and reranking use the **standalone** question.
2. `RetrievalService` embeds the query, fetches `max(2*top_k, 10)` candidates filtered by `repo_id`, builds each chunk's `url` with `repo_url.build_source_url` (GitHub/GitLab/Bitbucket permalinks at the commit; `?plain=1` for markdown), and `RerankerService` keeps `top_k`.
3. `ContextBuilder.build` adds chunks best-first within `CONTEXT_MAX_TOKENS` (estimated at ~3.5 chars/token) and returns `(context, used_chunks)`. Only `used_chunks` become `sources`.
4. `build_messages` produces system, then the history turns as Human/AI messages, then a human message with the context and the question (plus "Interpreted as: …" when it was rewritten).
5. `ask` calls `LLMService.generate`. `stream` yields `meta` (sources, standalone question), then `token` events from `LLMService.stream`, then `done`. Retrieval happens in `prepare`, **before** the `StreamingResponse` starts, so retrieval errors are still real HTTP errors. A mid-stream LLM failure becomes a final `{"type": "error"}` line.
6. If retrieval returns nothing, the LLM isn't called for the answer.

### Invariants and gotchas

- **One Qdrant collection (`QDRANT_COLLECTION`, default `codelens`) for all repos.** It uses a **named vector `"content"`** (`VECTOR_NAME`, cosine), and repos are separated only by the `repo_id` payload filter. Queries must pass `using=VECTOR_NAME`. `create_collection` raises if the existing collection's vector size doesn't match the embedding model.
- Point IDs are deterministic: `generate_chunk_id(repo_id, file_path, chunk_type, class_name, function_name, start_line, part)`. `start_line` keeps same-named symbols apart (property getter/setter), and `part` keeps the pieces of one split symbol apart.
- Collections indexed before the `week1-fixes` changes use old-style `repo_id`s (bare repo name) and absolute/`workspace/...` file paths. Re-index those repos. The old points are orphaned but harmless.
- Ollama: `OLLAMA_NUM_CTX` (default 8192) must stay above `CONTEXT_MAX_TOKENS` + `HISTORY_MAX_TOKENS` + the prompt and answer, or Ollama silently truncates the start of the prompt.
- A follow-up costs **two** LLM calls (rewrite + answer). Questions without history cost one.
- Chunks indexed before week 2 have no `repo_host`/`commit_sha` payload, so their sources have `url: null`. Re-index to get links.
- Frontend (`frontend/app.py`): indexing polls `/jobs/{id}`, and chat uses `/rag/ask/stream` with `st.write_stream`, sending the last 6 messages as `history`. Source cards are raw HTML, so keep escaping values with `html.escape`.
- The reranker tries quantized ONNX weights first and falls back to `sentence_transformers.CrossEncoder`, which is **not** in `backend/requirements.txt`. If ONNX loading fails, reranking is skipped (logged) and the vector-search order is used.
- Docker: the backend image bakes the models into `/models` (`HF_HOME`, `MODEL_CACHE_DIR`) and runs as the non-root user `codelens`. Compose overrides `QDRANT_URL`/`OLLAMA_BASE_URL` from `backend/.env` with in-network values.
