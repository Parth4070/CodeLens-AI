from pydantic import BaseModel


class Source(BaseModel):
    file_path: str
    chunk_type: str

    class_name: str | None = None
    function_name: str | None = None

    start_line: int | None = None
    end_line: int | None = None

    rerank_score: float | None = None
    retrieval_score: float | None = None

    # Permalink to the file/lines at the indexed commit (None for old indexes).
    url: str | None = None


class RAGResponse(BaseModel):
    answer: str
    sources: list[Source]
    # The question actually used for retrieval: the follow-up rewritten
    # into a standalone question when there was conversation history.
    standalone_question: str | None = None
