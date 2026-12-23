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

### Tests

`tests/` is in `.gitignore`, so `backend/tests/*.py` exist only locally. They are **ad-hoc scripts that print results**, not pytest suites, and are out of date with the current service signatures (for example, `repo_id` is now required everywhere). The README's `pytest` commands don't collect anything yet (roadmap item 31).

For a quick pipeline check without a Qdrant server, set `QDRANT_URL=:memory:`. Services take their dependencies as constructor arguments (`IndexingService(qdrant_service=...)`, `RAGService(retrieval_service=..., llm_service=...)`), so you can share one in-memory `QdrantService` and stub the LLM with any object that has `generate(messages) -> str`.

There is no lint or format config.

## Architecture

The request flow runs across `api/` → `services/`. Routers create their service lazily on the first request (`get_*_service()` module globals). The fastembed embedding model and the ONNX reranker are loaded lazily, once per process, as class-level `_shared_model`s. Endpoints are plain `def` on purpose: everything below them blocks, and FastAPI runs sync endpoints in a threadpool. Don't turn them back into `async def`.

All configuration lives in `app/config/settings.py` (`settings`). Don't add `os.getenv` calls for app config.

**Indexing** (`POST /github/clone`):
1. `parse_repo_url` (`services/github/repo_url.py`) validates the URL (http(s) `owner/repo` only) and returns a `RepoRef`. Its **`repo_id = "<owner>__<repo>"`** is used as both the Qdrant payload key and the workspace folder name.
2. `CloneService` shallow-clones into `WORKSPACE_DIR/<repo_id>` and strips `.git`. `repo_path()` guards against path traversal.
3. `RepositoryService` scans the files. `FileFilter` applies ignored dirs (relative to the repo root), lockfiles, minified files and `MAX_FILE_BYTES`, and asks **`ParserFactory.is_supported`**, the single source of truth for file types.
4. `ParserFactory`: `.py` goes to `PythonParser` (AST). Every other supported extension (JS/TS/Go/… and docs/config) goes to `TextParser`. If the Python parse fails (Py2 code, bad encoding), `IndexingService` falls back to text. Any per-file error is logged and the file is skipped, so it never fails the whole repo. Skipped files are returned in the response.
5. `CodeChunker` emits imports / class-summary / method / function docs. `TextChunker` emits line-split docs. Both split anything over `CHUNK_MAX_CHARS` with `chunking/splitter.split_by_lines` (line-bounded, overlapping, keeps `start_line`/`end_line`), because the embedder and reranker only read ~512 tokens. `file_path` metadata is **repo-relative with `/`**.
6. `IndexingService` embeds everything, **then** calls `QdrantService.delete_repo(repo_id)`, then upserts in batches. Embedding comes first so a failure keeps the old index, and the delete keeps stale chunks from lingering.

**Querying** (`POST /rag/ask` → `RAGService.ask`):
1. `RetrievalService` embeds the query and fetches `max(2*top_k, 10)` candidates filtered by `repo_id`.
2. `RerankerService` re-scores them and keeps `top_k`.
3. `ContextBuilder.build` adds chunks best-first within `CONTEXT_MAX_TOKENS` (estimated at ~3.5 chars/token, truncating the last chunk if it fits partially) and returns `(context, used_chunks)`. Only `used_chunks` become `sources`.
4. The prompt is passed to `LLMService.generate` as real system/human messages.
5. If retrieval returns nothing, the LLM isn't called at all.

### Invariants and gotchas

- **One Qdrant collection (`QDRANT_COLLECTION`, default `codelens`) for all repos.** It uses a **named vector `"content"`** (`VECTOR_NAME`, cosine), and repos are separated only by the `repo_id` payload filter. Queries must pass `using=VECTOR_NAME`. `create_collection` raises if the existing collection's vector size doesn't match the embedding model.
- Point IDs are deterministic: `generate_chunk_id(repo_id, file_path, chunk_type, class_name, function_name, start_line, part)`. `start_line` keeps same-named symbols apart (property getter/setter), and `part` keeps the pieces of one split symbol apart.
- Collections indexed before the `week1-fixes` changes use old-style `repo_id`s (bare repo name) and absolute/`workspace/...` file paths. Re-index those repos. The old points are orphaned but harmless.
- Ollama: `OLLAMA_NUM_CTX` (default 8192) must stay above `CONTEXT_MAX_TOKENS` plus the prompt and answer, or Ollama silently truncates the start of the prompt.
- The reranker tries quantized ONNX weights first and falls back to `sentence_transformers.CrossEncoder`, which is **not** in `backend/requirements.txt`. If ONNX loading fails, reranking is skipped (logged) and the vector-search order is used.
- Docker: the backend image bakes the models into `/models` (`HF_HOME`, `MODEL_CACHE_DIR`) and runs as the non-root user `codelens`. Compose overrides `QDRANT_URL`/`OLLAMA_BASE_URL` from `backend/.env` with in-network values.
