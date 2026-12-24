from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
_ENV_FILES = (".env", str(BACKEND_DIR / ".env"))

# Default model per provider, used when LLM_MODEL is not set.
DEFAULT_LLM_MODELS = {
    "ollama": "llama3.2",
    "groq": "llama-3.3-70b-versatile",
}


class Settings(BaseSettings):
    """
    Single source of configuration. Every service reads from `settings`;
    nothing else should call os.getenv for app config.
    """

    APP_NAME: str = "CodeLens AI"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True

    # LLM
    LLM_PROVIDER: str = "ollama"  # "ollama" or "groq"
    LLM_MODEL: str | None = None  # None -> DEFAULT_LLM_MODELS[LLM_PROVIDER]
    GROQ_API_KEY: str | None = None
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    # Ollama's own default context window is small (2k-4k) and overflow is
    # silently truncated from the START of the prompt, so set it explicitly.
    OLLAMA_NUM_CTX: int = 8192

    # Vector store
    QDRANT_URL: str = "http://localhost:6333"  # ":memory:" for an in-process store
    QDRANT_API_KEY: str | None = None
    QDRANT_COLLECTION: str = "codelens"
    QDRANT_UPSERT_BATCH_SIZE: int = 256

    # Models
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    RERANKER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    MODEL_CACHE_DIR: str | None = None  # fastembed cache; None -> fastembed default

    # Chunking: embedding model and reranker only read ~512 tokens, so keep
    # chunks below that (~4 chars/token for prose, denser for code).
    CHUNK_MAX_CHARS: int = 1500
    CHUNK_OVERLAP_LINES: int = 3
    MAX_FILE_BYTES: int = 1_000_000  # skip larger files (minified/generated)

    # Prompt budget (approximate tokens). CONTEXT + HISTORY + system prompt
    # + question + the answer must fit in OLLAMA_NUM_CTX.
    CONTEXT_MAX_TOKENS: int = 4500
    HISTORY_MAX_TOKENS: int = 1500

    # Conversation memory: how many previous turns (user+assistant
    # messages) are considered for follow-up questions.
    MAX_HISTORY_TURNS: int = 6

    # Background indexing
    INDEX_WORKERS: int = 1  # concurrent indexing jobs
    EMBED_BATCH_SIZE: int = 64  # docs per embedding call (progress granularity)
    MAX_JOBS_KEPT: int = 100  # finished jobs remembered for GET /jobs/{id}

    # Where repositories are cloned. Absolute, so the CWD doesn't matter.
    WORKSPACE_DIR: Path = BACKEND_DIR / "workspace"

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        extra="ignore",
    )

    @property
    def llm_model(self) -> str:
        return self.LLM_MODEL or DEFAULT_LLM_MODELS.get(
            self.LLM_PROVIDER, DEFAULT_LLM_MODELS["ollama"]
        )


settings = Settings()
