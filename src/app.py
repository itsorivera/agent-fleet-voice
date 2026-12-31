from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from src.adapter.inbound.rest.server_router import router as financial_fleet_agent_router
from src.adapter.inbound.ws.router import router as voice_router
from src.config.dependency_container import get_dependencies_container

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await get_dependencies_container().close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Assistant Voice Agent API",
        description="API para interactuar con el asistente de voz",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.include_router(financial_fleet_agent_router)
    app.include_router(voice_router)

    base_dir = Path(__file__).resolve().parent.parent
    frontend_dir = base_dir / "frontend"

    app.mount("/static", StaticFiles(directory=frontend_dir), name="static")

    @app.get("/")
    async def serve_index():
        return FileResponse(frontend_dir / "index.html")

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.exception("Error inesperado en %s %s: %r", request.method, request.url.path, exc)
        return JSONResponse(
            status_code=500,
            content={"message": "An unexpected error occurred."},
        )

    @app.get("/health", tags=["Health"])
    async def health_check():
        return {"status": "healthy"}

    @app.get("/health/liveness", tags=["Health"])
    async def liveness_check():
        return {"status": "alive"}

    @app.get("/health/readiness", tags=["Health"])
    async def readiness_check():
        return {"status": "ready"}

    return app


app = create_app()
