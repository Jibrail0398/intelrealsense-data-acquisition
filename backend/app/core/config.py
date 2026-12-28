"""Application settings loaded from environment variables and `.env`."""

import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


def _default_env_file() -> Path:
    custom = os.environ.get("RS_COLLECTOR_ENV_FILE")
    if custom:
        return Path(custom)
    return BASE_DIR / ".env"


def _default_data_dir() -> Path:
    custom = os.environ.get("RS_COLLECTOR_DATA_DIR")
    if custom:
        return Path(custom)
    return BASE_DIR / "data"


def resolve_frontend_dist() -> Path | None:
    """Locate the built Vue SPA directory (`dist/index.html`) across dev, portable, and frozen builds."""
    candidates: list[Path] = []
    env_dir = os.environ.get("FRONTEND_DIST_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "frontend_dist")
        candidates.append(Path(meipass) / "frontend" / "dist")
    candidates.append(BASE_DIR / "frontend_dist")
    candidates.append(BASE_DIR.parent / "frontend" / "dist")
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate.resolve()
    return None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_default_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "RealSense Dataset Collector"
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    database_url: str = f"sqlite:///{(_default_data_dir() / 'app.db').as_posix()}"

    # auto / realsense -> a physical RealSense camera through pyrealsense2
    # mock             -> synthetic frames, for developing without hardware
    camera_backend: Literal["auto", "realsense", "mock"] = "auto"
    camera_auto_connect: bool = True
    camera_poll_seconds: float = 2.0

    preview_fps: int = 15
    preview_jpeg_quality: int = 80

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]


@lru_cache
def get_settings() -> Settings:
    return Settings()
