from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.dependencies import get_job_manager
from app.api.router import router
from app.config.settings import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    # Don't block shutdown on a running indexing job; queued ones are dropped.
    if get_job_manager.cache_info().currsize:
        get_job_manager().shutdown()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
    lifespan=lifespan,
)


@app.get("/")
async def root():
    return {
        "message": "Welcome to CodeLens AI"
    }

app.include_router(router)


if __name__ == "__main__":
    import os

    import uvicorn

    port = int(os.getenv("PORT", 8000))
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, reload=False)
