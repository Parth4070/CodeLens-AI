# ⌘ CodeLens AI

<p align="center">
  <strong>Intelligent, AST-Aware Codebase Retrieval-Augmented Generation (RAG) System</strong>
</p>

<p align="center">
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI"></a>
  <a href="https://streamlit.io/"><img src="https://img.shields.io/badge/Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white" alt="Streamlit"></a>
  <a href="https://www.langchain.com/"><img src="https://img.shields.io/badge/LangChain-1C3C3C?style=for-the-badge&logo=langchain&logoColor=white" alt="LangChain"></a>
  <a href="https://qdrant.tech/"><img src="https://img.shields.io/badge/Qdrant-DC2626?style=for-the-badge&logo=qdrant&logoColor=white" alt="Qdrant"></a>
  <a href="https://ollama.ai/"><img src="https://img.shields.io/badge/Ollama-000000?style=for-the-badge&logo=ollama&logoColor=white" alt="Ollama"></a>
  <a href="https://groq.com/"><img src="https://img.shields.io/badge/Groq-F55036?style=for-the-badge&logo=fastapi&logoColor=white" alt="Groq"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg?style=for-the-badge" alt="License"></a>
</p>

---

**CodeLens AI** is an advanced code intelligence assistant that turns entire Git repositories into conversational, verifiable knowledge bases. Unlike traditional RAG systems that blindly slice source files into arbitrary character chunks, CodeLens uses **syntax-aware Abstract Syntax Tree (AST) parsing** to preserve semantic boundaries—such as classes, methods, standalone functions, docstrings, and imports.

Powered by dense vector embeddings, vector similarity search with **Qdrant**, precision cross-encoder re-ranking with **BGE-Reranker**, and flexible LLM backends (**Ollama** or **Groq**), CodeLens answers technical questions with pinpoint citations showing exact file paths, symbol signatures, and line numbers.

---

## 🌟 Key Features

- **🐙 Automated Repository Ingestion**: Clone any public GitHub repository directly from the web UI or API with automatic workspace lifecycle management.
- **🌳 AST-Aware Semantic Chunking**: Deconstructs Python source code using AST into meaningful logical units:
  - Top-level class declarations & docstrings
  - Class methods with parent signatures
  - Standalone functions
  - Module import blocks
  - Fallback chunking for documentation and configuration files (`.md`, `.json`, `.yaml`, `.toml`, `Dockerfile`, etc.).
- **⚡ Dense Vector Embeddings**: Generates high-fidelity code embeddings using `BAAI/bge-small-en-v1.5` through HuggingFace & LangChain.
- **🎯 Qdrant Vector Database**: Scalable vector storage with cosine distance indexing and metadata filtering by `repo_id`, ensuring strict tenant isolation across multiple repositories.
- **🔄 Two-Stage Retrieval with Cross-Encoder Re-Ranking**: Over-fetches candidate chunks from Qdrant and re-ranks them using `BAAI/bge-reranker-base` to eliminate false positives and feed only the most relevant code blocks to the LLM context window.
- **🤖 Dual LLM Provider Support**:
  - **Local & Private**: Run 100% offline using **Ollama** (`llama3.2`, `codellama`, etc.).
  - **Cloud Ultra-Fast**: Leverage blazing-fast cloud inference with **Groq** (`llama-3.3-70b-versatile`, `openai/gpt-oss-20b`, etc.).
- **📍 Verifiable Line-Level Citations**: Every answer provides source cards with file path, symbol hierarchy (`Class → Method`) and line range, each linking to the exact lines on GitHub at the indexed commit.
- **💬 Conversational Follow-ups**: Ask "and where is it called?". Follow-up questions are rewritten into standalone queries using the chat history, and answers stream in token by token.
- **⏱️ Background Indexing**: Indexing runs as a background job with live progress (cloning → parsing → embedding → storing), so the API stays responsive.
- **🖥️ Modern Streamlit Dark-Mode Dashboard**: Sleek, developer-first UI with repository status, indexing metrics, and interactive streaming chat.
- **🚀 Production-Ready FastAPI Backend**: Modular service-oriented architecture with typed Pydantic models, health checks, and OpenAPI documentation (`/docs`).

---

## 🏗️ Architecture

```mermaid
flowchart TD
    subgraph Ingestion["📥 1. Ingestion & Indexing Pipeline"]
        A[GitHub Repo URL] --> B[Git Clone Service]
        B --> C[Repository Scanner & File Filter]
        C --> D{Parser Factory}
        D -->|Python Files| E[Python AST Parser]
        D -->|Docs / Configs| F[Text Parser]
        E --> G[Code Chunker: Classes, Methods, Functions, Imports]
        F --> H[Text Chunker]
        G & H --> I[Document Aggregator]
        I --> J[HuggingFace Embeddings: BAAI/bge-small-en-v1.5]
        J --> K[(Qdrant Vector Database)]
    end

    subgraph RAG["🔍 2. Retrieval & Generation Pipeline"]
        L[User Query] --> M[Embedding Service: Embed Query]
        M --> N[Qdrant Vector Search: Filtered by repo_id]
        N --> O[Candidate Code Chunks]
        O --> P[Cross-Encoder Reranker: BAAI/bge-reranker-base]
        P --> Q[Context Builder: Formatted Source Citations]
        Q --> R[RAG Prompt Template]
        R --> S{LLM Service}
        S -->|Local| T[Ollama: llama3.2]
        S -->|Cloud| U[Groq API]
        T & U --> V[Structured Answer + Line-Level Source Citations]
        V --> W[Streamlit UI / API Consumer]
    end
```

---

## 📂 Project Structure

```
CodeLens-AI/
├── backend/
│   ├── app/
│   │   ├── api/                     # API routers & endpoints
│   │   │   ├── github.py            # /github/clone & scan endpoints
│   │   │   ├── health.py            # /health check
│   │   │   ├── rag.py               # /rag/ask endpoint
│   │   │   └── router.py            # Main API router aggregator
│   │   ├── config/                  # Configuration & settings
│   │   │   └── settings.py          # Pydantic BaseSettings (.env loader)
│   │   ├── core/                    # Core application constants
│   │   ├── models/                  # Pydantic request & response schemas
│   │   │   ├── ask.py               # AskRequest model
│   │   │   ├── rag.py               # RAGResponse & Source models
│   │   │   └── retrieval.py         # RetrievedChunk model
│   │   ├── prompts/                 # System and context prompts
│   │   ├── services/                # Business logic & integrations
│   │   │   ├── chunking/            # Code and text chunkers
│   │   │   ├── embeddings/          # HuggingFace embedding services
│   │   │   ├── github/              # Git clone & repo scanner services
│   │   │   ├── indexing/            # End-to-end indexing orchestrator
│   │   │   ├── llm/                 # LLM provider factory (Ollama & Groq)
│   │   │   ├── parser/              # AST & text parser implementations
│   │   │   ├── rag/                 # RAG orchestration & context builder
│   │   │   ├── reranking/           # BGE Cross-Encoder reranker
│   │   │   ├── retrieval/           # Qdrant query & retrieval service
│   │   │   └── vectorstore/         # Qdrant client & collection manager
│   │   ├── utils/                   # Logging & ID generator utilities
│   │   └── main.py                  # FastAPI application entrypoint
│   ├── tests/                       # Unit and integration test suites
│   ├── requirements.txt             # Backend dependencies
│   ├── Dockerfile                   # Backend container definition
│   └── workspace/                   # Local storage for cloned repositories
├── frontend/
│   ├── app.py                       # Streamlit interactive web application
│   └── requirements.txt             # Frontend dependencies
├── docker-compose.yml               # Multi-container orchestration (Qdrant)
├── requirements.txt                 # Project-wide dependencies
└── README.md                        # Documentation
```

---

## 🛠️ Tech Stack

| Component | Technology | Purpose |
| :--- | :--- | :--- |
| **API Framework** | [FastAPI](https://fastapi.tiangolo.com/) | High-performance asynchronous REST API backend |
| **Web Interface** | [Streamlit](https://streamlit.io/) | Modern interactive dark-theme chat UI |
| **Orchestration** | [LangChain](https://www.langchain.com/) | Prompt management & document abstractions |
| **Code Parsing** | Python `ast` | Language syntax tree extraction for classes & functions |
| **Embeddings** | [`BAAI/bge-small-en-v1.5`](https://huggingface.co/BAAI/bge-small-en-v1.5) | Dense vector representations for source code & queries |
| **Vector DB** | [Qdrant](https://qdrant.tech/) | Production-grade vector similarity search with metadata filtering |
| **Re-Ranking** | [`BAAI/bge-reranker-base`](https://huggingface.co/BAAI/bge-reranker-base) | Cross-encoder precision scoring for retrieved context |
| **LLMs** | [Ollama](https://ollama.ai/) / [Groq](https://groq.com/) | Local privacy-focused or blazing-fast cloud generation |
| **Version Control** | [GitPython](https://gitpython.readthedocs.io/) | Automated shallow repository cloning & filesystem inspection |

---

## 🚀 Getting Started

### Prerequisites

1. **Python 3.10+** installed on your system.
2. **Git** installed and available in your `PATH`.
3. **Qdrant**: Running locally via Docker or a Qdrant Cloud instance.
4. **Ollama** (optional, for local inference): [Download Ollama](https://ollama.ai) and pull a model:
   ```bash
   ollama pull llama3.2
   ```
   *or* a **Groq API Key** (optional, for cloud inference): [Get a free Groq key](https://console.groq.com).

---

### Quick Start with Docker (recommended)

Runs Qdrant, the FastAPI backend and the Streamlit UI with one command. The embedding and reranker models are baked into the backend image.

```bash
git clone https://github.com/Parth4070/CodeLens-AI.git
cd CodeLens-AI
cp backend/.env.example backend/.env    # then set LLM_PROVIDER / GROQ_API_KEY
docker compose up --build
```

- UI: `http://localhost:8501` · API docs: `http://localhost:8000/docs` · Qdrant: `http://localhost:6333/dashboard`
- **Groq**: set `LLM_PROVIDER=groq` and `GROQ_API_KEY` in `backend/.env`.
- **Ollama on your machine**: works by default (the backend reaches it at `host.docker.internal:11434`).
- **Ollama in Docker**: put `OLLAMA_BASE_URL=http://ollama:11434` in a root `.env`, run `docker compose --profile ollama up --build`, then `docker compose exec ollama ollama pull llama3.2`.

The manual setup below is for local development without Docker.

---

### Step 1: Clone the Repository

```bash
git clone https://github.com/Parth4070/CodeLens-AI.git
cd CodeLens-AI
```

### Step 2: Set Up Virtual Environment

```bash
# Create virtual environment
python -m venv venv

# Activate on Windows (PowerShell)
.\venv\Scripts\Activate.ps1
# Activate on Windows (CMD)
.\venv\Scripts\activate.bat
# Activate on Linux/macOS
source venv/bin/activate
```

### Step 3: Install Dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

---

### Step 4: Run Qdrant Vector Database

Start a local Qdrant instance using Docker:

```bash
docker compose up -d qdrant
```

Verify that Qdrant is running at [http://localhost:6333/dashboard](http://localhost:6333/dashboard).

---

### Step 5: Configure Environment Variables

Copy the example file and edit it:

```bash
cp backend/.env.example backend/.env
```

The key settings are `LLM_PROVIDER` (`ollama` or `groq`), `LLM_MODEL`, `GROQ_API_KEY` and `QDRANT_URL`. See the [Configuration Reference](#️-configuration-reference) for everything else.

---

### Step 6: Start the Application

#### 1. Start the FastAPI Backend

From the project root:

```bash
cd backend
uvicorn app.main:app --reload --port 8000
```

The API will be available at:
- **API Base**: `http://localhost:8000`
- **Interactive Swagger Docs**: `http://localhost:8000/docs`
- **ReDoc Documentation**: `http://localhost:8000/redoc`

#### 2. Start the Streamlit Frontend

Open a new terminal session, activate the virtual environment, and launch:

```bash
cd frontend
streamlit run app.py
```

The UI will automatically open in your default browser at `http://localhost:8501`.

---

## 📖 Usage Walkthrough

1. **Enter Repository URL**: In the Streamlit sidebar, paste a public GitHub URL (e.g. `https://github.com/psf/requests` or your own repository).
2. **Click "Clone & Index Repository"**. A progress bar follows the background job:
   - CodeLens clones the repository to `backend/workspace/<owner>__<repo>` and records the commit SHA.
   - Filters out non-source directories (`.git`, `node_modules`, `venv`, build output), lockfiles, minified and oversized files.
   - Generates AST chunks for Python. Other source, docs and config files are split into line-bounded text chunks.
   - Computes dense vector embeddings and stores them in Qdrant under `repo_id` (`<owner>__<repo>`), replacing any previous index of that repo.
3. **Ask Natural Language Questions**, and follow up:
   - *"What does the `Signer` class do?"* → *"Which hash algorithm does it use by default?"* → *"Where is that default defined?"*
   - *"Where is the database connection pool initialized?"*
   - *"Explain the responsibilities of the `IndexingService` class."*
4. **Inspect Source Citations**: Each answer lists the files, symbols and line ranges it used. Click one to open those exact lines on GitHub. When a follow-up was rewritten, the UI shows what was actually searched for.

---

## 📡 API Reference

Interactive docs: `http://localhost:8000/docs`.

### Health Check
```http
GET /health
```
```json
{ "status": "healthy" }
```

---

### Clone & Index Repository (background job)
```http
POST /github/clone
Content-Type: application/json

{ "repo_url": "https://github.com/fastapi/fastapi" }
```
Returns **202** right away. Only `http(s)://<host>/<owner>/<repo>` URLs are accepted (400 otherwise). Submitting a repo that is already being indexed returns the existing job (`already_running: true`).
```json
{
  "job_id": "9f2c…",
  "repo_id": "fastapi__fastapi",
  "repository": "fastapi/fastapi",
  "status": "queued",
  "already_running": false
}
```

### Indexing Job Status
```http
GET /jobs/{job_id}        # one job
GET /jobs                 # recent jobs, newest first
```
```json
{
  "id": "9f2c…",
  "repo_id": "fastapi__fastapi",
  "status": "running",              // queued | running | completed | failed
  "stage": "embedding",             // cloning | parsing | embedding | storing
  "current": 128, "total": 342, "progress": 0.374,
  "message": "Embedding chunks (128/342)",
  "result": null,                   // filled in when completed
  "error": null                     // filled in when failed
}
```
A completed job's `result`:
```json
{
  "repository": "fastapi/fastapi",
  "repo_id": "fastapi__fastapi",
  "commit_sha": "672971d6…",
  "document_count": 342,
  "files_indexed": 120,
  "skipped_count": 0,
  "skipped_files": []
}
```
Jobs live in memory, so they're lost on restart. The indexed data in Qdrant is not.

### List Indexable Files
```http
GET /github/scan/{repo_id}
```

---

### Ask Repository Question (RAG)
```http
POST /rag/ask
Content-Type: application/json

{
  "repo_id": "fastapi__fastapi",
  "question": "Where is it declared?",
  "top_k": 5,
  "history": [
    { "role": "user", "content": "What is the main FastAPI application class?" },
    { "role": "assistant", "content": "It's the FastAPI class, a Starlette subclass…" }
  ]
}
```
`history` is optional (previous turns, oldest first, without the current question). With history, the question is rewritten into a standalone one before retrieval.
```json
{
  "answer": "The FastAPI class is declared in `fastapi/applications.py` …",
  "standalone_question": "Where is the FastAPI application class declared?",
  "sources": [
    {
      "file_path": "fastapi/applications.py",
      "chunk_type": "class",
      "class_name": "FastAPI",
      "function_name": null,
      "start_line": 45,
      "end_line": 180,
      "retrieval_score": 0.892,
      "rerank_score": 0.965,
      "url": "https://github.com/fastapi/fastapi/blob/<sha>/fastapi/applications.py#L45-L180"
    }
  ]
}
```

### Ask with Streaming
```http
POST /rag/ask/stream
```
Same body as `/rag/ask`. Responds with newline-delimited JSON (`application/x-ndjson`):
```
{"type": "meta", "sources": [...], "standalone_question": "..."}
{"type": "token", "content": "The FastAPI "}
{"type": "token", "content": "class is …"}
{"type": "done"}
```
If the LLM fails mid-answer, the last line is `{"type": "error", "detail": "..."}` instead of `done`.

---

## 🧪 Testing

The test suite runs offline in a few seconds. It uses fake embeddings, a fake reranker, a stub LLM and an in-memory Qdrant, so it needs no Docker, no models and no API keys.

```bash
cd backend
pip install -r requirements-dev.txt

pytest                                   # all tests
pytest tests/test_rag_service.py         # one file
pytest -k follow_up                      # tests matching a name
ruff check . ../frontend                 # lint

RUN_MODEL_TESTS=1 pytest tests/test_real_models.py   # real embedding + reranker models (~100 MB download)
```

GitHub Actions (`.github/workflows/ci.yml`) runs lint, the tests, the real-model test and a `docker compose build` on every push to `main` and every pull request.

---

## ⚙️ Configuration Reference

| Environment Variable | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `APP_NAME` | `string` | `CodeLens AI` | Application title |
| `APP_VERSION` | `string` | `1.0.0` | API version tag |
| `DEBUG` | `bool` | `True` | Enable debug mode |
| `LLM_PROVIDER` | `string` | `ollama` | LLM backend: `ollama` or `groq` |
| `LLM_MODEL` | `string` | provider default | Model name. Empty = `llama3.2` (ollama) / `llama-3.3-70b-versatile` (groq) |
| `GROQ_API_KEY` | `string` | `None` | API key required when `LLM_PROVIDER=groq` |
| `OLLAMA_BASE_URL` | `string` | `http://localhost:11434` | Ollama server URL |
| `OLLAMA_NUM_CTX` | `int` | `8192` | Ollama context window (Ollama's own default is small and silently truncates) |
| `QDRANT_URL` | `string` | `http://localhost:6333` | Qdrant URL, or `:memory:` for an in-process store |
| `QDRANT_API_KEY` | `string` | `None` | Optional API key for Qdrant Cloud |
| `QDRANT_COLLECTION` | `string` | `codelens` | Collection shared by all indexed repos |
| `EMBEDDING_MODEL` | `string` | `BAAI/bge-small-en-v1.5` | fastembed embedding model |
| `RERANKER_MODEL` | `string` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | ONNX cross-encoder reranker |
| `CHUNK_MAX_CHARS` | `int` | `1500` | Max chunk size (keeps chunks inside the models' 512-token window) |
| `CHUNK_OVERLAP_LINES` | `int` | `3` | Lines repeated between split chunks |
| `MAX_FILE_BYTES` | `int` | `1000000` | Files larger than this are skipped |
| `CONTEXT_MAX_TOKENS` | `int` | `4500` | Token budget for retrieved context in the prompt |
| `HISTORY_MAX_TOKENS` | `int` | `1500` | Token budget for conversation history in the prompt |
| `MAX_HISTORY_TURNS` | `int` | `6` | Previous messages considered for follow-up questions |
| `INDEX_WORKERS` | `int` | `1` | Indexing jobs that run in parallel |
| `EMBED_BATCH_SIZE` | `int` | `64` | Chunks per embedding batch (progress granularity) |
| `MAX_JOBS_KEPT` | `int` | `100` | Finished jobs remembered by `GET /jobs` |
| `WORKSPACE_DIR` | `path` | `backend/workspace` | Where repositories are cloned |
| `CODELENS_API_URL` | `string` | `http://127.0.0.1:8000` | Frontend configuration for FastAPI endpoint |

---

## 🗺️ Roadmap

- [x] Python AST semantic code chunker
- [x] HuggingFace BGE embeddings & Qdrant vector integration
- [x] Cross-Encoder BGE re-ranking pipeline
- [x] Dual Ollama & Groq LLM integration
- [x] Streamlit dark-mode interactive web client
- [ ] Tree-sitter multi-language support (TypeScript, JavaScript, Go, Rust, Java)
- [ ] Codebase dependency graph & call-graph analysis
- [ ] Incremental git diff re-indexing on branch updates
- [x] Docker Compose full-stack single-command setup

---

## 🤝 Contributing

Contributions are always welcome!

1. Fork the Project
2. Create your Feature Branch (`git checkout -b feature/AmazingFeature`)
3. Commit your Changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the Branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

---

## 📄 License

Distributed under the **MIT License**. See [`LICENSE`](./LICENSE) for more details.

---

<p align="center">
  Built with ❤️ for developers by <a href="https://github.com/Parth4070">Parth Ghag</a>
</p>
