from app.models.retrieval import RetrievedChunk
from app.services.embeddings.base_embedding import BaseEmbeddingService
from app.services.embeddings.huggingface_embedding import HuggingFaceEmbeddingsService
from app.services.github.repo_url import build_source_url
from app.services.reranking.reranker_service import RerankerService
from app.services.vectorstore.qdrant_service import VECTOR_NAME, QdrantService
from app.utils.logger import logger


class RetrievalService:
    def __init__(
        self,
        embedding_service: BaseEmbeddingService | None = None,
        qdrant_service: QdrantService | None = None,
        reranker_service: RerankerService | None = None,
    ):
        self.embedding_service = embedding_service or HuggingFaceEmbeddingsService()
        self.qdrant_service = qdrant_service or QdrantService()
        self.reranker_service = reranker_service or RerankerService()

    def search(self, repo_id: str, query: str, limit: int = 5) -> list[RetrievedChunk]:
        logger.debug(f"Searching repo '{repo_id}' for: {query!r}")

        if not self.qdrant_service.client.collection_exists(
            self.qdrant_service.collection_name
        ):
            return []

        query_vector = self.embedding_service.embed_query(query)
        candidate_limit = max(limit * 2, 10)

        results = self.qdrant_service.client.query_points(
            collection_name=self.qdrant_service.collection_name,
            query=query_vector,
            using=VECTOR_NAME,
            query_filter=self.qdrant_service.repo_filter(repo_id),
            limit=candidate_limit,
            with_payload=True,
        ).points

        retrieved_chunks = []

        for result in results:
            payload = result.payload

            retrieved_chunks.append(RetrievedChunk(
                content=payload["content"],
                file_path=payload["file_path"],
                chunk_type=payload["chunk_type"],
                class_name=payload.get("class_name"),
                function_name=payload.get("function_name"),
                start_line=payload.get("start_line"),
                end_line=payload.get("end_line"),
                retrieval_score=result.score,
                url=build_source_url(
                    host=payload.get("repo_host"),
                    owner=payload.get("repo_owner"),
                    name=payload.get("repo_name"),
                    commit_sha=payload.get("commit_sha"),
                    file_path=payload["file_path"],
                    start_line=payload.get("start_line"),
                    end_line=payload.get("end_line"),
                ),
            ))

        return self.reranker_service.rerank(query, retrieved_chunks, top_k=limit)
