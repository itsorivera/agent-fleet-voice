from fastapi import FastAPI
from pathlib import Path
from fastapi.responses import FileResponse, JSONResponse
import logging
import os

from fastapi.staticfiles import StaticFiles
from src.adapter.inbound.rest.server_router import router as financial_fleet_agent_router
from src.adapter.inbound.ws.router import router as voice_router

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

def create_app() -> FastAPI:
    app = FastAPI(
      title="Assistant Voice Agent API",
      description="API para interactuar con el asistente de voz",
      version="1.0.0",
    )

    app.include_router(financial_fleet_agent_router)
    app.include_router(voice_router)
    BASE_DIR = Path(__file__).resolve().parent.parent
    FRONTEND_DIR = BASE_DIR / "frontend"

    # 1. Mount static files (main.js, pcm-processor.js, etc.)
    # This allows the browser to download /static/main.js
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

    # 2. Serve index.html in the root "/"
    @app.get("/")
    async def serve_index():
        index_file = FRONTEND_DIR / "index.html"
        return FileResponse(index_file)
    
    @app.exception_handler(Exception)
    async def global_exception_handler(request, exc):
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