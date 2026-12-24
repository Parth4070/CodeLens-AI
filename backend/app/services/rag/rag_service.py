from dataclasses import dataclass
from typing import Iterator

# pyrefly: ignore [missing-import]
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from app.config.settings import settings
from app.models.ask import ChatTurn
from app.models.rag import RAGResponse, Source
from app.models.retrieval import RetrievedChunk
from app.services.llm.llm_service import LLMService
from app.services.rag.context_builder import CHARS_PER_TOKEN, ContextBuilder, estimate_tokens
from app.services.retrieval.retrieval_service import RetrievalService
from app.utils.logger import logger

SYSTEM_PROMPT = """You are CodeLens, an AI assistant that helps developers understand software repositories.

Answer questions using ONLY the provided repository context. Earlier messages in the conversation are there to help you understand follow-up questions; the repository context is the source of truth.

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

CONDENSE_SYSTEM_PROMPT = """You rewrite follow-up questions about a code repository into standalone questions.

Use the conversation to resolve references such as "it", "that function", "the class above" or "where is it called". Keep code identifiers, file names and technical terms exactly as written. If the question is already standalone, return it unchanged.

Reply with the standalone question only: no preamble, no quotes, no answer."""

CONDENSE_HUMAN_PROMPT = """Conversation:
{history}

Follow-up question: {question}

Standalone question:"""

NO_CONTEXT_ANSWER = (
    "I couldn't find any indexed code for this repository. "
    "Make sure it has been cloned and indexed, then try again."
)

# Longest acceptable rewrite; anything longer means the LLM answered instead.
MAX_STANDALONE_CHARS = 1000


@dataclass
class PreparedQuery:
    question: str
    standalone_question: str
    chunks: list[RetrievedChunk]
    messages: list[BaseMessage] | None  # None: nothing retrieved, don't call the LLM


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

    # public API

    def ask(
        self,
        question: str,
        repo_id: str,
        top_k: int = 5,
        history: list[ChatTurn] | None = None,
    ) -> RAGResponse:
        prepared = self.prepare(question, repo_id, top_k, history)

        if prepared.messages is None:
            return RAGResponse(
                answer=NO_CONTEXT_ANSWER,
                sources=[],
                standalone_question=prepared.standalone_question,
            )

        answer = self.llm_service.generate(prepared.messages)

        return RAGResponse(
            answer=answer,
            sources=self.to_sources(prepared.chunks),
            standalone_question=prepared.standalone_question,
        )

    def stream(self, prepared: PreparedQuery) -> Iterator[dict]:
        """
        Events for a prepared query:
          {"type": "meta", "sources": [...], "standalone_question": "..."}
          {"type": "token", "content": "..."}   (repeated)
          {"type": "done"}
        Retrieval happens in `prepare`, before streaming starts, so request
        errors can still be returned as proper HTTP errors.
        """
        yield {
            "type": "meta",
            "sources": [s.model_dump() for s in self.to_sources(prepared.chunks)],
            "standalone_question": prepared.standalone_question,
        }

        if prepared.messages is None:
            yield {"type": "token", "content": NO_CONTEXT_ANSWER}
        else:
            for text in self.llm_service.stream(prepared.messages):
                yield {"type": "token", "content": text}

        yield {"type": "done"}

    def prepare(
        self,
        question: str,
        repo_id: str,
        top_k: int = 5,
        history: list[ChatTurn] | None = None,
    ) -> PreparedQuery:
        turns = self.select_history(history or [])
        standalone = self.condense_question(question, turns)

        chunks = self.retrieval_service.search(repo_id=repo_id, query=standalone, limit=top_k)
        if not chunks:
            return PreparedQuery(question, standalone, [], None)

        context, used_chunks = self.context_builder.build(chunks)
        messages = self.build_messages(question, standalone, context, turns)
        return PreparedQuery(question, standalone, used_chunks, messages)

    # building blocks

    @staticmethod
    def select_history(history: list[ChatTurn]) -> list[ChatTurn]:
        """
        Keep the most recent turns that fit MAX_HISTORY_TURNS and
        HISTORY_MAX_TOKENS. A turn that only partly fits is cut down (long
        assistant answers are the usual culprit).
        """
        recent = [t for t in history if t.content.strip()][-settings.MAX_HISTORY_TURNS:]
        budget = settings.HISTORY_MAX_TOKENS
        selected: list[ChatTurn] = []

        for turn in reversed(recent):
            tokens = estimate_tokens(turn.content)
            if tokens > budget:
                if budget < 100:
                    break
                cut = int(budget * CHARS_PER_TOKEN)
                turn = ChatTurn(role=turn.role, content=turn.content[:cut].rstrip() + " ...")
                tokens = budget
            selected.append(turn)
            budget -= tokens
            if budget <= 0:
                break

        return list(reversed(selected))

    def condense_question(self, question: str, turns: list[ChatTurn]) -> str:
        """
        Rewrite a follow-up into a standalone question so retrieval works:
        embedding "where is it called?" alone finds nothing useful.
        Falls back to the original question if the rewrite fails.
        """
        if not turns:
            return question

        transcript = "\n".join(
            f"{'User' if t.role == 'user' else 'Assistant'}: {t.content}" for t in turns
        )
        messages = [
            SystemMessage(content=CONDENSE_SYSTEM_PROMPT),
            HumanMessage(content=CONDENSE_HUMAN_PROMPT.format(history=transcript, question=question)),
        ]

        try:
            rewritten = self._clean_rewrite(self.llm_service.generate(messages))
        except Exception as e:
            logger.warning(f"Question rewrite failed ({e}); using the original question")
            return question

        if not rewritten or len(rewritten) > MAX_STANDALONE_CHARS:
            return question

        logger.debug(f"Follow-up {question!r} rewritten to {rewritten!r}")
        return rewritten

    @staticmethod
    def build_messages(
        question: str,
        standalone: str,
        context: str,
        turns: list[ChatTurn],
    ) -> list[BaseMessage]:
        messages: list[BaseMessage] = [SystemMessage(content=SYSTEM_PROMPT)]

        for turn in turns:
            cls = HumanMessage if turn.role == "user" else AIMessage
            messages.append(cls(content=turn.content))

        shown_question = question
        if standalone.strip() != question.strip():
            shown_question = f"{question}\n(Interpreted as: {standalone})"

        messages.append(HumanMessage(content=HUMAN_PROMPT.format(context=context, question=shown_question)))
        return messages

    @staticmethod
    def to_sources(chunks: list[RetrievedChunk]) -> list[Source]:
        return [
            Source(
                file_path=chunk.file_path,
                chunk_type=chunk.chunk_type,
                class_name=chunk.class_name,
                function_name=chunk.function_name,
                start_line=chunk.start_line,
                end_line=chunk.end_line,
                retrieval_score=chunk.retrieval_score,
                rerank_score=chunk.rerank_score,
                url=chunk.url,
            )
            for chunk in chunks
        ]

    @staticmethod
    def _clean_rewrite(text) -> str:
        if not isinstance(text, str):
            text = str(text or "")
        text = text.strip()
        for prefix in ("Standalone question:", "Question:"):
            if text.lower().startswith(prefix.lower()):
                text = text[len(prefix):].strip()
        return text.strip().strip('"').strip("'").strip()
