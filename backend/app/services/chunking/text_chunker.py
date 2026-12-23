# pyrefly: ignore [missing-import]
from langchain_core.documents import Document

from app.config.settings import settings
from app.services.chunking.splitter import split_by_lines
from app.utils.id_generator import generate_chunk_id


class TextChunker:
    """
    Converts text parser output into LangChain Documents, split into
    line-bounded pieces small enough for the embedding model.
    """

    def __init__(
        self,
        max_chars: int | None = None,
        overlap_lines: int | None = None,
    ):
        self.max_chars = max_chars or settings.CHUNK_MAX_CHARS
        self.overlap_lines = (
            settings.CHUNK_OVERLAP_LINES if overlap_lines is None else overlap_lines
        )

    def create_documents(
        self,
        parsed_document: dict,
        repo_id: str,
    ) -> list[Document]:

        file_path = parsed_document["file_path"]
        pieces = split_by_lines(
            parsed_document["content"],
            start_line=1,
            max_chars=self.max_chars,
            overlap_lines=self.overlap_lines,
        )

        documents = []
        for part, piece in enumerate(pieces):
            if not piece.text.strip():
                continue

            documents.append(Document(
                page_content=piece.text,
                metadata={
                    "repo_id": repo_id,
                    "file_path": file_path,
                    "language": parsed_document["language"],
                    "chunk_type": "document",
                    "start_line": piece.start_line,
                    "end_line": piece.end_line,
                    "part": part,
                    "chunk_id": generate_chunk_id(
                        repo_id=repo_id,
                        file_path=file_path,
                        chunk_type="document",
                        part=part,
                    ),
                },
            ))

        return documents
