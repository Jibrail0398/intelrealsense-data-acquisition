"""FastAPI entry point: `uvicorn app.main:app --reload` from the backend folder."""

import asyncio
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.config import get_settings, resolve_frontend_dist
from app.core.exceptions import NotFoundError, register_exception_handlers
from app.core.logging import setup_logging
from app.db.session import SessionLocal, init_db
from app.services.camera import CameraManager
from app.services.event_hub import EventHub
from app.services.settings_service import SettingsService

# Ensure consistent MIME types on Windows where registry overrides often map .js to text/plain.
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("font/woff2", ".woff2")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings.log_level)
    init_db()

    with SessionLocal() as db:
        camera_config = SettingsService(db).camera_config()

    hub = EventHub()
    hub.bind_loop(asyncio.get_running_loop())
    camera = CameraManager(settings, hub, camera_config)
    app.state.hub = hub
    app.state.camera = camera
    camera.start()
    try:
        yield
    finally:
        camera.stop()


def _mount_frontend_spa(app: FastAPI, dist_dir: Path, api_prefix: str) -> None:
    """Serve the built Vue SPA (static assets + history-mode fallback) from the same origin."""
    dist_resolved = dist_dir.resolve()
    index_file = dist_resolved / "index.html"
    assets_dir = dist_resolved / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    api_root = api_prefix.strip("/").split("/")[0] or "api"

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str) -> FileResponse:
        if full_path == api_root or full_path.startswith(f"{api_root}/"):
            raise NotFoundError(f"API endpoint '/{full_path}' not found")
        if full_path:
            candidate = (dist_resolved / full_path).resolve()
            if candidate.is_relative_to(dist_resolved) and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(index_file)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)

    frontend_dist = resolve_frontend_dist()
    if frontend_dist is not None:
        _mount_frontend_spa(app, frontend_dist, settings.api_prefix)

    return app


app = create_app()
