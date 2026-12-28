#!/usr/bin/env python3
"""End-to-end single-command builder for `dist/RealSenseCollector.exe`.

Builds the Vue 3 production frontend (`frontend/dist`), downloads/caches the
Windows x64 Python 3.12 runtime + binary wheels + Zig cross-compiler, and
assembles & verifies the standalone single-file Windows executable.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _find_npm() -> str:
    if shutil.which("npm"):
        # Prefer Node 24 from ~/.nvm if present (required by package.json engines >=22.18 / >=24.12)
        nvm_dir = Path.home() / ".nvm" / "versions" / "node"
        if nvm_dir.is_dir():
            candidates = sorted(nvm_dir.glob("v24.*/bin/npm"), reverse=True)
            if candidates:
                return str(candidates[0])
        return shutil.which("npm")  # type: ignore[return-value]
    raise RuntimeError("npm is not installed or not on PATH")


def main() -> int:
    npm_bin = _find_npm()
    env = os.environ.copy()
    env["PATH"] = f"{Path(npm_bin).parent}{os.pathsep}{env.get('PATH', '')}"

    print("=== [1/3] Building Vue Frontend (frontend/dist) ===")
    subprocess.run([npm_bin, "run", "build"], cwd=str(ROOT / "frontend"), env=env, check=True)

    print("\n=== [2/3] Ensuring Windows x64 Runtime & Wheel Cache ===")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "download_win64_deps.py")], check=True)

    print("\n=== [3/3] Compiling & Packaging dist/RealSenseCollector.exe ===")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "assemble_win64_exe.py")], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
