from fastapi import APIRouter

from app.utils.logger import logger

router = APIRouter()

@router.get("/health", tags = ["Health"])
async def health():
    # DEBUG, not INFO: Docker healthchecks hit this every 30s.
    logger.debug("Health check endpoint called")

    return {
        "status": "healthy"
    }
