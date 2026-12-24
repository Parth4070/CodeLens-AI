import json
from typing import Iterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.api.dependencies import get_rag_service
from app.models.ask import AskRequest
from app.models.rag import RAGResponse
from app.services.rag.rag_service import RAGService
from app.utils.logger import logger

router = APIRouter(prefix="/rag", tags=["rag"])


# Plain `def`: retrieval, reranking and the LLM call are blocking, so let
# FastAPI run them in its threadpool.
@router.post("/ask", response_model=RAGResponse)
def ask(request: AskRequest, service: RAGService = Depends(get_rag_service)):
    try:
        return service.ask(
            repo_id=request.repo_id,
            question=request.question,
            top_k=request.top_k,
            history=request.history,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.exception(f"Unexpected error in ask: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/ask/stream")
def ask_stream(request: AskRequest, service: RAGService = Depends(get_rag_service)):
    """
    Streams the answer as newline-delimited JSON (application/x-ndjson):

        {"type": "meta", "sources": [...], "standalone_question": "..."}
        {"type": "token", "content": "..."}        # repeated
        {"type": "done"}

    If the LLM fails mid-stream, a {"type": "error", "detail": "..."} line is
    sent instead of "done" (the HTTP status is already 200 by then).
    """
    # Retrieval runs before streaming starts, so its errors become real
    # HTTP errors.
    try:
        prepared = service.prepare(
            question=request.question,
            repo_id=request.repo_id,
            top_k=request.top_k,
            history=request.history,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.exception(f"Unexpected error preparing stream: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e

    def events() -> Iterator[str]:
        try:
            for event in service.stream(prepared):
                yield json.dumps(event) + "\n"
        except Exception as e:
            logger.exception(f"Error while streaming answer: {e}")
            yield json.dumps({"type": "error", "detail": str(e)}) + "\n"

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
