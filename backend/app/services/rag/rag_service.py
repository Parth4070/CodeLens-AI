# pyrefly: ignore [missing-import]
from langchain_core.prompts import ChatPromptTemplate

from app.models.rag import RAGResponse, Source
from app.services.llm.llm_service import LLMService
from app.services.rag.context_builder import ContextBuilder
from app.services.retrieval.retrieval_service import RetrievalService

SYSTEM_PROMPT = """You are CodeLens, an AI assistant that helps developers understand software repositories.

Answer questions using ONLY the provided repository context.

Rules:
1. Do not invent code or files.
2. If the context does not contain enough information, say so.
3. Mention the relevant file paths.
4. Mention class/function names when available.
5. Keep answers concise and technical."""

HUMAN_PROMPT = """Repository context:

{context}

Question:
{question}"""

NO_CONTEXT_ANSWER = (
    "I couldn't find any indexed code for this repository. "
    "Make sure it has been cloned and indexed, then try again."
)


class RAGService:
    def __init__(
        self,
        retrieval_service: RetrievalService | None = None,
        llm_service: LLMService | None = None,
        context_builder: ContextBuilder | None = None,
    ):
        self.retrieval_service = retrieval_service or RetrievalService()
        self.llm_service = llm_service or LLMService()
        self.context_builder = context_builder or ContextBuilder()

        self.prompt = ChatPromptTemplate.from_messages([
            ("system", SYSTEM_PROMPT),
            ("human", HUMAN_PROMPT),
        ])

    def ask(self, question: str, repo_id: str, top_k: int = 5) -> RAGResponse:
        chunks = self.retrieval_service.search(repo_id=repo_id, query=question, limit=top_k)

        if not chunks:
            return RAGResponse(answer=NO_CONTEXT_ANSWER, sources=[])

        context, used_chunks = self.context_builder.build(chunks)

        messages = self.prompt.format_messages(
            context=context,
            question=question,
        )

        answer = self.llm_service.generate(messages)

        sources = [
            Source(
                file_path=chunk.file_path,
                chunk_type=chunk.chunk_type,
                class_name=chunk.class_name,
                function_name=chunk.function_name,
                start_line=chunk.start_line,
                end_line=chunk.end_line,
                retrieval_score=chunk.retrieval_score,
                rerank_score=chunk.rerank_score,
            )
            for chunk in used_chunks
        ]

        return RAGResponse(answer=answer, sources=sources)
