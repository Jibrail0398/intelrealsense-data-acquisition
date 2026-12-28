#!/usr/bin/env python3
"""Download and cache Windows x64 runtime, wheels, miniz, and portable Zig cross-compiler."""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / ".build-cache" / "win64"
WHEELS_DIR = CACHE_DIR / "wheels"
MINIZ_DIR = CACHE_DIR / "miniz"
ZIG_DIR = CACHE_DIR / "zig"

PYTHON_VERSION = "3.12.10"
PYTHON_EMBED_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip"
MINIZ_URL = "https://github.com/richgel999/miniz/releases/download/3.0.2/miniz-3.0.2.zip"
ZIG_VERSION = "0.14.0"
ZIG_LINUX_URL = f"https://ziglang.org/download/{ZIG_VERSION}/zig-linux-x86_64-{ZIG_VERSION}.tar.xz"

# Explicit Windows x64 runtime package list (avoids Unix-only markers like uvloop when resolved on Linux).
WIN64_REQUIREMENTS = [
    "fastapi>=0.115",
    "uvicorn>=0.30",
    "websockets>=12.0",
    "python-multipart>=0.0.9",
    "python-dotenv>=1.0",
    "colorama>=0.4.6",
    "sqlalchemy>=2.0",
    "pydantic>=2.7",
    "pydantic-settings>=2.3",
    "pyrealsense2>=2.55",
    "numpy>=1.26",
    "opencv-python-headless>=4.9",
    "msvc-runtime",
]


def _download(url: str, dest: Path) -> None:
    if dest.is_file() and dest.stat().st_size > 0:
        print(f"[cache] Using cached {dest.name}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"[download] {url} -> {dest.name}")
    req = urllib.request.Request(url, headers={"User-Agent": "RealSenseCollector-Builder/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as out:
        shutil.copyfileobj(resp, out)
    tmp.replace(dest)


def ensure_python_embed() -> Path:
    archive = CACHE_DIR / f"python-{PYTHON_VERSION}-embed-amd64.zip"
    _download(PYTHON_EMBED_URL, archive)
    return archive


def ensure_miniz() -> Path:
    if (MINIZ_DIR / "miniz.c").is_file() and (MINIZ_DIR / "miniz.h").is_file():
        print("[cache] Using cached miniz.c / miniz.h")
        return MINIZ_DIR
    archive = CACHE_DIR / "miniz-3.0.2.zip"
    _download(MINIZ_URL, archive)
    MINIZ_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        for member in zf.namelist():
            base = Path(member).name
            if base in ("miniz.c", "miniz.h"):
                (MINIZ_DIR / base).write_bytes(zf.read(member))
    if not (MINIZ_DIR / "miniz.c").is_file():
        raise RuntimeError("miniz.c not found in downloaded miniz archive")
    return MINIZ_DIR


def ensure_zig_if_needed() -> Path | None:
    if platform.system() == "Windows":
        return None
    if shutil.which("zig"):
        return Path(shutil.which("zig"))  # type: ignore[arg-type]
    zig_bin = ZIG_DIR / f"zig-linux-x86_64-{ZIG_VERSION}" / "zig"
    if zig_bin.is_file():
        print(f"[cache] Using cached Zig {ZIG_VERSION}")
        return zig_bin
    archive = CACHE_DIR / f"zig-linux-x86_64-{ZIG_VERSION}.tar.xz"
    _download(ZIG_LINUX_URL, archive)
    ZIG_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[extract] Extracting {archive.name}...")
    with tarfile.open(archive, mode="r:xz") as tf:
        tf.extractall(ZIG_DIR)
    if not zig_bin.is_file():
        raise RuntimeError("zig binary missing after extraction")
    return zig_bin


def ensure_win64_wheels() -> Path:
    WHEELS_DIR.mkdir(parents=True, exist_ok=True)
    pip_py = ROOT / "backend" / ".venv" / "bin" / "python"
    if not pip_py.is_file():
        pip_py = Path(sys.executable)

    cmd = [
        str(pip_py),
        "-m",
        "pip",
        "download",
        "--dest",
        str(WHEELS_DIR),
        "--only-binary=:all:",
        "--platform",
        "win_amd64",
        "--python-version",
        "3.12",
        "--implementation",
        "cp",
        "--abi",
        "cp312",
        *WIN64_REQUIREMENTS,
    ]
    print("[pip] Downloading win_amd64 cp312 wheels...")
    subprocess.run(cmd, check=True)
    return WHEELS_DIR


def main() -> int:
    ensure_python_embed()
    ensure_miniz()
    ensure_zig_if_needed()
    ensure_win64_wheels()
    print("[done] All Windows x64 build dependencies cached in .build-cache/win64/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
