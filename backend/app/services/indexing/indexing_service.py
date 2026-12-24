from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

# pyrefly: ignore [missing-import]
from langchain_core.documents import Document

from app.config.settings import settings
from app.services.chunking.code_chunker import CodeChunker
from app.services.chunking.text_chunker import TextChunker
from app.services.embeddings.base_embedding import BaseEmbeddingService
from app.services.embeddings.huggingface_embedding import HuggingFaceEmbeddingsService
from app.services.github.repository_service import RepositoryService
from app.services.parser.parser_factory import ParserFactory
from app.services.parser.text_parser import TextParser
from app.services.vectorstore.qdrant_service import QdrantService
from app.utils.logger import logger

# progress(stage, current, total)
ProgressCallback = Callable[[str, int, int], None]


def _no_progress(stage: str, current: int, total: int) -> None:
    pass


@dataclass
class IndexingResult:
    repo_id: str
    documents: list[Document]
    files_indexed: int = 0
    skipped_files: list[dict] = field(default_factory=list)


class IndexingService:
    """
    Orchestrates repository indexing: scan -> parse -> chunk -> embed -> store.
    """

    def __init__(
        self,
        embedding_service: BaseEmbeddingService | None = None,
        qdrant_service: QdrantService | None = None,
    ):
        self.repository_service = RepositoryService()
        self.code_chunker = CodeChunker()
        self.text_chunker = TextChunker()

        self.embedding_service = embedding_service or HuggingFaceEmbeddingsService()
        self.qdrant_service = qdrant_service or QdrantService()

    def index_repository(
        self,
        repo_path: Path,
        repo_id: str,
        repo_metadata: dict | None = None,
        progress: ProgressCallback | None = None,
    ) -> IndexingResult:
        """
        repo_metadata (e.g. repo_host, repo_owner, repo_name, commit_sha) is
        stored on every chunk; it's what citation links are built from.
        """
        progress = progress or _no_progress
        logger.info(f"Indexing repository '{repo_id}' from {repo_path}")

        source_files = self.repository_service.get_source_files(repo_path)
        result = IndexingResult(repo_id=repo_id, documents=[])
        total_files = len(source_files)
        progress("parsing", 0, total_files)

        for index, file_path in enumerate(source_files, start=1):
            # Cite paths relative to the repo root, always with "/".
            relative_path = file_path.relative_to(repo_path).as_posix()
            try:
                file_documents = self._process_file(file_path, relative_path, repo_id)
            except Exception as e:
                # One bad file must never fail the whole repository.
                logger.warning(f"Skipping {relative_path}: {e}")
                result.skipped_files.append({"file": relative_path, "reason": str(e)})
            else:
                result.documents.extend(file_documents)
                result.files_indexed += 1

            progress("parsing", index, total_files)

        if repo_metadata:
            for document in result.documents:
                document.metadata.update(repo_metadata)

        logger.info(
            f"Chunked {result.files_indexed} files into {len(result.documents)} "
            f"documents ({len(result.skipped_files)} skipped)"
        )

        # Embed BEFORE deleting, so a failure here keeps the previous index.
        embeddings = self._embed(result.documents, progress)

        progress("storing", 0, len(result.documents))

        # Remove old vectors so deleted/renamed code doesn't linger.
        self.qdrant_service.delete_repo(repo_id)

        if result.documents:
            self.qdrant_service.create_collection(len(embeddings[0]))
            self.qdrant_service.add_docs(
                documents=result.documents,
                embeddings=embeddings,
            )

            logger.info(f"Stored {len(result.documents)} documents in Qdrant")

        progress("storing", len(result.documents), len(result.documents))
        return result

    def _embed(self, documents: list[Document], progress: ProgressCallback) -> list[list[float]]:
        total = len(documents)
        batch_size = max(settings.EMBED_BATCH_SIZE, 1)
        embeddings: list[list[float]] = []

        progress("embedding", 0, total)
        for start in range(0, total, batch_size):
            batch = documents[start:start + batch_size]
            embeddings.extend(self.embedding_service.embed_docs(batch))
            progress("embedding", min(start + batch_size, total), total)

        return embeddings

    def _process_file(self, file_path: Path, relative_path: str, repo_id: str) -> list[Document]:
        parser = ParserFactory.get_parser(file_path)

        try:
            parsed = parser.parse(file_path)
        except (SyntaxError, UnicodeDecodeError, ValueError) as e:
            if parser.__class__ is TextParser:
                raise
            # e.g. Python 2 code or a non-UTF-8 file: still index it as text.
            logger.debug(f"AST parse failed for {relative_path} ({e}); indexing as text")
            parser = TextParser()
            parsed = parser.parse(file_path)

        parsed["file_path"] = relative_path

        if parsed["language"] == "python" and "classes" in parsed:
            return self.code_chunker.create_documents(parsed, repo_id)

        return self.text_chunker.create_documents(parsed, repo_id)
