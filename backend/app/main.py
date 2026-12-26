from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, get_settings
from app.routers import auth, workspace
from app.schemas.auth import HealthResponse
from app.services.ml_engine import HbbModelService


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.ml_engine = HbbModelService()
    timeout = httpx.Timeout(15.0, connect=5.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        app.state.http_client = client
        yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Quantum HBB Genomics API",
        version="0.2.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    @app.get("/api/health", response_model=HealthResponse, tags=["health"])
    async def health(
        current_settings: Annotated[Settings, Depends(get_settings)],
    ) -> HealthResponse:
        return HealthResponse(
            status="ok",
            supabase_configured=current_settings.supabase_configured,
        )

    app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
    app.include_router(workspace.router, prefix="/api", tags=["workspace"])
    return app


app = create_app()
