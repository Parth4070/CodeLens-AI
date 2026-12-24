"""
End-to-end check with the real embedding + reranker models (no LLM).
Downloads ~100 MB on first run, so it only runs with RUN_MODEL_TESTS=1.
"""
import os

import pytest

from app.services.embeddings.huggingface_embedding import HuggingFaceEmbeddingsService
from app.services.indexing.indexing_service import IndexingService
from app.services.reranking.reranker_service import RerankerService
from app.services.retrieval.retrieval_service import RetrievalService

pytestmark = [
    pytest.mark.models,
    pytest.mark.skipif(os.getenv("RUN_MODEL_TESTS") != "1", reason="set RUN_MODEL_TESTS=1 to run"),
]


def test_real_models_find_the_right_function(qdrant, sample_repo):
    embedding = HuggingFaceEmbeddingsService()
    IndexingService(embedding_service=embedding, qdrant_service=qdrant).index_repository(sample_repo, "acme__demo")

    retrieval = RetrievalService(
        embedding_service=embedding,
        qdrant_service=qdrant,
        reranker_service=RerankerService(),
    )
    hits = retrieval.search("acme__demo", "how is the sha hash computed?", limit=3)
    assert hits[0].function_name == "calculate_hash"

    hits = retrieval.search("acme__demo", "where are users created and saved?", limit=3)
    assert hits[0].function_name == "create_user"
