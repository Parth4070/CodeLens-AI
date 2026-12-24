# pyrefly: ignore [missing-import]
from langchain_core.documents import Document
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from app.config.settings import settings
from app.utils.logger import logger

VECTOR_NAME = "content"


_shared_client: QdrantClient | None = None


def _build_client() -> QdrantClient:
    """
    One client per process, shared by every QdrantService. This is required
    for ":memory:" mode (each in-memory client is its own private database,
    so indexing and retrieval would otherwise not see each other's data)
    and avoids opening a connection pool per service for a real server.
    """
    global _shared_client
    if _shared_client is None:
        if settings.QDRANT_URL == ":memory:":
            _shared_client = QdrantClient(location=":memory:")
        else:
            _shared_client = QdrantClient(
                url=settings.QDRANT_URL,
                api_key=settings.QDRANT_API_KEY or None,
            )
    return _shared_client


class QdrantService:
    """
    All repos share one collection; they are separated by the `repo_id`
    payload (keyword-indexed). Vectors are stored under the named vector
    "content", so queries must pass `using="content"`.
    """

    def __init__(
        self,
        collection_name: str | None = None,
        client: QdrantClient | None = None,
    ):
        self.collection_name = collection_name or settings.QDRANT_COLLECTION
        self.client = client or _build_client()

    def create_collection(self, vector_size: int):
        if not self.client.collection_exists(self.collection_name):
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config={
                    VECTOR_NAME: VectorParams(
                        size=vector_size,
                        distance=Distance.COSINE,
                    )
                },
            )
        else:
            existing = self.client.get_collection(self.collection_name)
            vectors = existing.config.params.vectors
            current = vectors.get(VECTOR_NAME) if isinstance(vectors, dict) else None
            if current is not None and current.size != vector_size:
                raise ValueError(
                    f"Qdrant collection '{self.collection_name}' stores {current.size}-d "
                    f"vectors but the embedding model produces {vector_size}-d vectors. "
                    "Delete the collection (or set QDRANT_COLLECTION) and re-index."
                )

        self._ensure_payload_indices()

    def _ensure_payload_indices(self):
        try:
            self.client.create_payload_index(
                collection_name=self.collection_name,
                field_name="repo_id",
                field_schema=PayloadSchemaType.KEYWORD,
            )
        except Exception:
            # Already exists, or unsupported (in-memory mode).
            pass

    @staticmethod
    def repo_filter(repo_id: str) -> Filter:
        return Filter(
            must=[FieldCondition(key="repo_id", match=MatchValue(value=repo_id))]
        )

    def delete_repo(self, repo_id: str):
        """
        Remove every point of a repository, so re-indexing doesn't leave
        chunks of deleted/renamed code behind.
        """
        if not self.client.collection_exists(self.collection_name):
            return

        self.client.delete(
            collection_name=self.collection_name,
            points_selector=FilterSelector(filter=self.repo_filter(repo_id)),
            wait=True,
        )
        logger.info(f"Deleted existing vectors for repo '{repo_id}'")

    def add_docs(self, documents: list[Document], embeddings: list[list[float]]):
        if len(documents) != len(embeddings):
            raise ValueError("Number of documents must match number of embeddings.")

        points = [
            PointStruct(
                id=document.metadata["chunk_id"],
                vector={VECTOR_NAME: embedding},
                payload={
                    "content": document.page_content,
                    **document.metadata,
                },
            )
            for document, embedding in zip(documents, embeddings, strict=True)
        ]

        # Batch so a big repo doesn't exceed Qdrant's request size limit.
        batch_size = settings.QDRANT_UPSERT_BATCH_SIZE
        for start in range(0, len(points), batch_size):
            self.client.upsert(
                collection_name=self.collection_name,
                points=points[start:start + batch_size],
                wait=True,
            )
