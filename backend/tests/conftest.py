"""
Shared fixtures. Everything here is offline and fast: a deterministic
bag-of-words "embedding", a keyword-overlap "reranker", a stub LLM and an
in-memory Qdrant. Tests that need the real models are marked `models`.
"""
import hashlib
import math
import os
import re
import textwrap
import uuid
from pathlib import Path

# Deterministic settings for the whole test session. Real environment
# variables take precedence over backend/.env, so set them before `app`
# is imported anywhere.
os.environ.update({
    "QDRANT_URL": ":memory:",
    "LLM_PROVIDER": "ollama",
    "LLM_MODEL": "",
    "CHUNK_MAX_CHARS": "1500",
    "CHUNK_OVERLAP_LINES": "3",
    "MAX_FILE_BYTES": "1000000",
    "CONTEXT_MAX_TOKENS": "4500",
    "HISTORY_MAX_TOKENS": "1500",
    "MAX_HISTORY_TURNS": "6",
    "EMBED_BATCH_SIZE": "64",
    "QDRANT_UPSERT_BATCH_SIZE": "256",
})

import pytest  # noqa: E402
from qdrant_client import QdrantClient  # noqa: E402

from app.models.retrieval import RetrievedChunk  # noqa: E402
from app.services.embeddings.base_embedding import BaseEmbeddingService  # noqa: E402
from app.services.indexing.indexing_service import IndexingService  # noqa: E402
from app.services.rag.rag_service import RAGService  # noqa: E402
from app.services.retrieval.retrieval_service import RetrievalService  # noqa: E402
from app.services.vectorstore.qdrant_service import QdrantService  # noqa: E402

collect_ignore_glob = ["legacy/*"]

_WORD = re.compile(r"[a-z0-9]+")


def words(text: str) -> list[str]:
    # split snake_case and camelCase so "calculate_hash" matches "hash"
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text).replace("_", " ")
    return _WORD.findall(text.lower())


class FakeEmbedding(BaseEmbeddingService):
    """Hashed bag-of-words vectors: similar words -> similar vectors."""

    DIM = 256

    def __init__(self):
        self.calls = 0

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.DIM
        for word in words(text):
            vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.DIM] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_docs(self, docs):
        self.calls += 1
        return [self._vector(d.page_content) for d in docs]

    def embed_query(self, query):
        return self._vector(query)


class FakeReranker:
    """Scores by how many query words appear in the chunk."""

    def rerank(self, query: str, retrieved_chunks: list[RetrievedChunk], top_k: int = 5):
        q = set(words(query))
        for chunk in retrieved_chunks:
            chunk.rerank_score = float(len(q & set(words(chunk.content))))
        ranked = sorted(retrieved_chunks, key=lambda c: c.rerank_score, reverse=True)
        return ranked[:top_k]


class StubLLM:
    """
    Records every call. Condense-question calls (recognised by their system
    prompt) return `rewrite`; answer calls return `answer`.
    """

    def __init__(self, answer: str = "stub answer", rewrite: str | None = None):
        self.answer = answer
        self.rewrite = rewrite
        self.calls: list[list] = []

    def _is_condense(self, messages) -> bool:
        return "standalone question" in messages[0].content.lower()

    def generate(self, messages):
        self.calls.append(messages)
        if self._is_condense(messages):
            if self.rewrite is None:
                raise RuntimeError("no rewrite configured")
            return self.rewrite
        return self.answer

    def stream(self, messages):
        self.calls.append(messages)
        for word in self.answer.split(" "):
            yield word + " "

    @property
    def answer_calls(self):
        return [m for m in self.calls if not self._is_condense(m)]

    @property
    def condense_calls(self):
        return [m for m in self.calls if self._is_condense(m)]


# fixtures

@pytest.fixture
def qdrant() -> QdrantService:
    # Own client per test: in-memory clients are separate databases.
    return QdrantService(
        collection_name=f"test_{uuid.uuid4().hex[:8]}",
        client=QdrantClient(location=":memory:"),
    )


@pytest.fixture
def embedding() -> FakeEmbedding:
    return FakeEmbedding()


@pytest.fixture
def indexing_service(qdrant, embedding) -> IndexingService:
    return IndexingService(embedding_service=embedding, qdrant_service=qdrant)


@pytest.fixture
def retrieval_service(qdrant, embedding) -> RetrievalService:
    return RetrievalService(
        embedding_service=embedding,
        qdrant_service=qdrant,
        reranker_service=FakeReranker(),
    )


@pytest.fixture
def stub_llm() -> StubLLM:
    return StubLLM()


@pytest.fixture
def rag_service(retrieval_service, stub_llm) -> RAGService:
    return RAGService(retrieval_service=retrieval_service, llm_service=stub_llm)


LONG_BODY = "\n".join(
    f"    total += {i}  # accumulate value number {i} into the running total"
    for i in range(120)
)

BILLING_PY = textwrap.dedent('''\
    import numpy as np
    from os import path

    class Invoice:
        """An invoice with an amount."""

        @property
        def amount(self):
            return self._a

        @amount.setter
        def amount(self, v):
            self._a = v

    def calculate_hash(data):
        """Compute the sha256 hash for data."""
        import hashlib
        return hashlib.sha256(data).hexdigest()

    def create_user(name):
        """Create a user record and save it to the database."""
        return {"name": name}

    def big_function():
        total = 0
''') + LONG_BODY + "\n    return total\n"


def make_sample_repo(root: Path) -> Path:
    """A small repo exercising every file-handling path."""
    (root / "pkg").mkdir(parents=True)
    (root / "node_modules" / "x").mkdir(parents=True)
    (root / "pkg" / "billing.py").write_text(BILLING_PY)
    (root / "web.js").write_text("function login(user) {\n  return authenticate(user);\n}\n")
    (root / "legacy.py").write_text("print 'python 2 code'\n")
    (root / "README.md").write_text("# Demo\n\nThis project computes invoices and hashes.\n")
    (root / "package-lock.json").write_text("{}")
    (root / "node_modules" / "x" / "index.js").write_text("ignored()")
    (root / "image.png").write_bytes(b"\x89PNG")
    return root


@pytest.fixture
def sample_repo(tmp_path) -> Path:
    # "build" in the parent path must not get the whole repo filtered out
    return make_sample_repo(tmp_path / "build" / "acme__demo")


REPO_METADATA = {
    "repo_host": "github.com",
    "repo_owner": "acme",
    "repo_name": "demo",
    "commit_sha": "abc123",
}


@pytest.fixture
def indexed_repo(indexing_service, sample_repo):
    """sample_repo indexed as 'acme__demo'; returns the IndexingResult."""
    return indexing_service.index_repository(sample_repo, "acme__demo", repo_metadata=REPO_METADATA)
