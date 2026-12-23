from fastapi import APIRouter, HTTPException

from app.models.ask import AskRequest
from app.models.rag import RAGResponse
from app.services.rag.rag_service import RAGService
from app.utils.logger import logger

router = APIRouter(prefix="/rag", tags=["rag"])

_rag_service: RAGService | None = None


def get_rag_service() -> RAGService:
    global _rag_service
    if _rag_service is None:
        _rag_service = RAGService()
    return _rag_service


# Plain `def`: retrieval, reranking and the LLM call are blocking, so let
# FastAPI run this in its threadpool.
@router.post("/ask", response_model=RAGResponse)
def ask(request: AskRequest):
    try:
        service = get_rag_service()
        return service.ask(
            repo_id=request.repo_id,
            question=request.question,
            top_k=request.top_k,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception(f"Unexpected error in ask: {e}")
        raise HTTPException(status_code=500, detail=str(e))
