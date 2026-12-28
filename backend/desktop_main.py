"""Unified single-process desktop launcher (Backend FastAPI + Frontend Vue SPA).

Used as the main entrypoint for the standalone Windows `.exe` (both the portable
Win64 native executable bundle and PyInstaller `--onefile`) as well as direct
`python backend/desktop_main.py` runs.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import platform
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path


def _app_base_dir() -> Path:
    """Directory where the `.exe` (or repo root in dev mode) resides."""
    exe_dir = os.environ.get("RS_COLLECTOR_EXE_DIR")
    if exe_dir:
        return Path(exe_dir).resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def _select_data_dir(explicit: str | None) -> Path:
    if explicit:
        path = Path(explicit).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path
    env_dir = os.environ.get("RS_COLLECTOR_DATA_DIR")
    if env_dir:
        path = Path(env_dir).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    # When launched as an .exe, prefer a portable `RealSenseCollector_Data` folder next to the .exe
    # if writable, falling back to `%LOCALAPPDATA%\RealSenseCollector\data`.
    is_packaged = bool(os.environ.get("RS_COLLECTOR_EXE_DIR") or getattr(sys, "frozen", False))
    if is_packaged:
        portable_dir = _app_base_dir() / "RealSenseCollector_Data"
        try:
            portable_dir.mkdir(parents=True, exist_ok=True)
            probe = portable_dir / ".write_test"
            probe.write_bytes(b"ok")
            probe.unlink(missing_ok=True)
            return portable_dir
        except OSError:
            local_app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
            fallback = local_app_data / "RealSenseCollector" / "data"
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback

    dev_dir = Path(__file__).resolve().parent / "data"
    dev_dir.mkdir(parents=True, exist_ok=True)
    return dev_dir


def _find_free_port(host: str, preferred: int, strict: bool) -> int:
    candidates = [preferred] if strict else list(range(preferred, preferred + 50))
    for port in candidates:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"Could not find an available TCP port starting at {preferred}")


def _open_browser_when_ready(url: str, health_url: str, stop_event: threading.Event) -> None:
    deadline = time.monotonic() + 30.0
    while not stop_event.is_set() and time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.0) as resp:
                if resp.status == 200:
                    break
        except Exception:
            time.sleep(0.15)
            continue
    if stop_event.is_set():
        return
    try:
        if platform.system() == "Windows" and hasattr(os, "startfile"):
            os.startfile(url)  # type: ignore[attr-defined]
        else:
            webbrowser.open(url)
    except Exception:
        webbrowser.open(url)


def _install_windows_console_handler(on_shutdown) -> object | None:
    """Ensure clicking [X] on the Windows console window stops Uvicorn & camera cleanly."""
    if platform.system() != "Windows":
        return None
    try:
        handler_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)

        def _handler(ctrl_type: int) -> int:
            # 0=CTRL_C, 1=CTRL_BREAK, 2=CTRL_CLOSE, 5=CTRL_LOGOFF, 6=CTRL_SHUTDOWN
            if ctrl_type in (0, 1, 2, 5, 6):
                on_shutdown()
                # Give lifespan teardown a moment before Windows terminates console close
                if ctrl_type in (2, 5, 6):
                    time.sleep(1.5)
                return 1
            return 0

        cb = handler_type(_handler)
        ctypes.windll.kernel32.SetConsoleCtrlHandler(cb, 1)
        return cb  # keep reference alive to avoid GC
    except Exception:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RealSense Dataset Collector (Backend + Frontend)")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"), help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")), help="Preferred TCP port")
    parser.add_argument("--strict-port", action="store_true", help="Fail instead of picking next port if busy")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically on startup")
    parser.add_argument("--mock", action="store_true", help="Run with synthetic mock camera frames")
    parser.add_argument("--data-dir", default=None, help="Directory for SQLite database (app.db)")
    args = parser.parse_args(argv)

    backend_dir = Path(__file__).resolve().parent
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    base_dir = _app_base_dir()
    external_env = base_dir / ".env"
    if external_env.is_file() and "RS_COLLECTOR_ENV_FILE" not in os.environ:
        os.environ["RS_COLLECTOR_ENV_FILE"] = str(external_env)

    data_dir = _select_data_dir(args.data_dir)
    os.environ["RS_COLLECTOR_DATA_DIR"] = str(data_dir)
    os.environ.setdefault("DATABASE_URL", f"sqlite:///{(data_dir / 'app.db').as_posix()}")

    if args.mock:
        os.environ["CAMERA_BACKEND"] = "mock"

    port = _find_free_port(args.host, args.port, args.strict_port)
    browser_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    app_url = f"http://{browser_host}:{port}"

    # Ensure extra dynamic port origin is allowed by CORS if non-default port was chosen.
    import uvicorn

    from app.core.config import get_settings, resolve_frontend_dist
    from app.main import create_app

    get_settings.cache_clear()
    settings = get_settings()
    if app_url not in settings.cors_origins:
        settings.cors_origins.append(app_url)

    frontend_dist = resolve_frontend_dist()
    fastapi_app = create_app()

    print("=" * 64, flush=True)
    print(f"  {settings.app_name}", flush=True)
    print("-" * 64, flush=True)
    print(f"  URL Aplikasi (Frontend + API) : {app_url}", flush=True)
    print(f"  Mode Kamera                   : {settings.camera_backend}", flush=True)
    print(f"  Folder Database               : {data_dir}", flush=True)
    print(f"  Frontend Bundle               : {frontend_dist or 'TIDAK DITEMUKAN'}", flush=True)
    print("-" * 64, flush=True)
    print("  Jangan tutup jendela ini selama aplikasi digunakan.", flush=True)
    print("  Tekan Ctrl+C atau tutup jendela ini untuk menghentikan server.", flush=True)
    print("=" * 64, flush=True)

    config = uvicorn.Config(
        fastapi_app,
        host=args.host,
        port=port,
        log_level=settings.log_level.lower(),
        access_log=False,
    )
    server = uvicorn.Server(config)

    stop_event = threading.Event()
    _handler_ref = _install_windows_console_handler(lambda: setattr(server, "should_exit", True))

    if not args.no_browser and os.environ.get("RS_NO_BROWSER") != "1":
        opener = threading.Thread(
            target=_open_browser_when_ready,
            args=(app_url, f"{app_url}{settings.api_prefix}/system/health", stop_event),
            name="browser-opener",
            daemon=True,
        )
        opener.start()

    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        _ = _handler_ref

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
