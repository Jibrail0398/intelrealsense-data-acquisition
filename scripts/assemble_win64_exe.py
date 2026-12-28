#!/usr/bin/env python3
"""Offline assembler & verifier for `dist/RealSenseCollector.exe`.

Compiles the native Win64 C launcher stub (with custom icon + Win32 VERSIONINFO),
stages the isolated CPython 3.12 Windows runtime + win_amd64 wheels + backend +
built Vue SPA (`frontend/dist`), packs the ZIP64 payload, appends the binary
footer, and audits PE64 headers & DLL import tables across all bundled binaries.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import struct
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / ".build-cache" / "win64"
WHEELS_DIR = CACHE_DIR / "wheels"
MINIZ_DIR = CACHE_DIR / "miniz"
ZIG_BIN = CACHE_DIR / "zig" / "zig-linux-x86_64-0.14.0" / "zig"
STUB_SRC_DIR = ROOT / "packaging" / "win_stub"
DIST_DIR = ROOT / "dist"
OUTPUT_EXE = DIST_DIR / "RealSenseCollector.exe"

PYTHON_VERSION = "3.12.10"
RSC_MAGIC = b"RSCEXE01"

# Standard Windows OS system DLLs present on every modern 64-bit Windows installation.
WINDOWS_SYSTEM_DLLS = {
    "advapi32.dll",
    "avicap32.dll",
    "bcrypt.dll",
    "bcryptprimitives.dll",
    "cabinet.dll",
    "cfgmgr32.dll",
    "comctl32.dll",
    "comdlg32.dll",
    "crypt32.dll",
    "d3d11.dll",
    "d3dcompiler_47.dll",
    "dbghelp.dll",
    "dnsapi.dll",
    "dwmapi.dll",
    "dxgi.dll",
    "gdi32.dll",
    "gdiplus.dll",
    "hid.dll",
    "imm32.dll",
    "iphlpapi.dll",
    "kernel32.dll",
    "mf.dll",
    "mfplat.dll",
    "mfreadwrite.dll",
    "mfuuid.dll",
    "msi.dll",
    "msvcrt.dll",
    "mswsock.dll",
    "ncrypt.dll",
    "ntdll.dll",
    "ole32.dll",
    "oleaut32.dll",
    "pathcch.dll",
    "powrprof.dll",
    "propsys.dll",
    "psapi.dll",
    "rpcrt4.dll",
    "secur32.dll",
    "setupapi.dll",
    "shell32.dll",
    "shlwapi.dll",
    "user32.dll",
    "userenv.dll",
    "uxtheme.dll",
    "version.dll",
    "winhttp.dll",
    "winmm.dll",
    "winusb.dll",
    "wldap32.dll",
    "ws2_32.dll",
    "wsock32.dll",
}


def generate_app_ico(ico_path: Path) -> None:
    """Render a crisp multi-size Windows .ico matching `frontend/public/favicon.svg`."""
    import zlib

    def make_png_rgba(size: int) -> bytes:
        # Render at 2x supersampling in pure Python RGBA for zero host library dependency
        ss = 2
        n = size * ss
        rows = []
        for y in range(n):
            fy = (y + 0.5) / n * 32.0
            row = bytearray([0])  # PNG filter type 0
            for x in range(n):
                fx = (x + 0.5) / n * 32.0
                # Rounded square background (#171719, rx=6)
                dx = max(6.0 - fx, 0.0, fx - 26.0)
                dy = max(6.0 - fy, 0.0, fy - 26.0)
                if dx * dx + dy * dy > 36.0:
                    row.extend((0, 0, 0, 0))
                    continue

                r, g, b, a = 0x17, 0x17, 0x19, 255

                # Camera body stadium outline: x in [2.5, 29.5], y in [10.5, 21.5], rx=5.5
                cdx = max(8.0 - fx, 0.0, fx - 24.0)
                cdy = abs(fy - 16.0)
                dist_stadium = (cdx * cdx + cdy * cdy) ** 0.5
                if abs(dist_stadium - 5.5) <= 0.9:
                    r, g, b = 0x4A, 0x8A, 0xD6

                # Stereo IR circles at (8, 16) and (24, 16), r=2.3
                if (fx - 8.0) ** 2 + (fy - 16.0) ** 2 <= 2.3 ** 2:
                    r, g, b = 0xFF, 0xFF, 0xFF
                elif (fx - 24.0) ** 2 + (fy - 16.0) ** 2 <= 2.3 ** 2:
                    r, g, b = 0xFF, 0xFF, 0xFF
                # Projector rect at x=[12.8, 15.8], y=[14.5, 17.5]
                elif 12.8 <= fx <= 15.8 and 14.5 <= fy <= 17.5:
                    r, g, b = 0xA3, 0xA5, 0xAB
                # RGB sensor circle at (19.3, 16), r=1.6
                elif (fx - 19.3) ** 2 + (fy - 16.0) ** 2 <= 1.6 ** 2:
                    r, g, b = 0x4A, 0x8A, 0xD6

                row.extend((r, g, b, a))
            rows.append(row)

        # Downsample 2x2 box filter
        out_rows = bytearray()
        for sy in range(size):
            out_rows.append(0)
            r0 = rows[sy * 2]
            r1 = rows[sy * 2 + 1]
            for sx in range(size):
                i0 = 1 + (sx * 2) * 4
                i1 = i0 + 4
                for c in range(4):
                    val = (r0[i0 + c] + r0[i1 + c] + r1[i0 + c] + r1[i1 + c]) // 4
                    out_rows.append(val)

        def chunk(tag: bytes, payload: bytes) -> bytes:
            crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
            return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

        ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
        idat = zlib.compress(bytes(out_rows), 9)
        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")

    sizes = [16, 32, 48, 256]
    pngs = [make_png_rgba(s) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(sizes))
    entries = bytearray()
    offset = 6 + 16 * len(sizes)
    for s, data in zip(sizes, pngs, strict=True):
        dim = 0 if s == 256 else s
        entries.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    ico_path.parent.mkdir(parents=True, exist_ok=True)
    ico_path.write_bytes(header + bytes(entries) + b"".join(pngs))


def find_zig() -> str:
    if shutil.which("zig"):
        return shutil.which("zig")  # type: ignore[return-value]
    if ZIG_BIN.is_file():
        return str(ZIG_BIN)
    raise RuntimeError("Zig compiler not found. Run scripts/download_win64_deps.py first.")


def compile_win64_stub(build_dir: Path) -> Path:
    ico_path = STUB_SRC_DIR / "app.ico"
    generate_app_ico(ico_path)

    zig = find_zig()
    zig_cache = CACHE_DIR / "zig-cache"
    zig_cache.mkdir(parents=True, exist_ok=True)
    zig_env = os.environ.copy()
    zig_env["ZIG_GLOBAL_CACHE_DIR"] = str(zig_cache / "global")
    zig_env["ZIG_LOCAL_CACHE_DIR"] = str(zig_cache / "local")

    res_path = build_dir / "app.res"
    stub_exe = build_dir / "stub.exe"

    print("[compile] Compiling Windows resource metadata & icon (app.rc -> app.res)...")
    subprocess.run(
        [zig, "rc", "/fo", str(res_path), str(STUB_SRC_DIR / "app.rc")],
        cwd=str(STUB_SRC_DIR),
        env=zig_env,
        check=True,
    )

    print("[compile] Cross-compiling native Win64 launcher stub (x86_64-windows-gnu)...")
    cmd = [
        zig,
        "cc",
        "-target",
        "x86_64-windows-gnu",
        "-O2",
        "-s",
        "-municode",
        "-DMINIZ_NO_ARCHIVE_WRITING_APIS",
        "-DMINIZ_NO_ZLIB_APIS",
        f"-I{MINIZ_DIR}",
        str(STUB_SRC_DIR / "launcher.c"),
        str(MINIZ_DIR / "miniz.c"),
        str(res_path),
        "-lole32",
        "-lshell32",
        "-luuid",
        "-luser32",
        "-o",
        str(stub_exe),
    ]
    subprocess.run(cmd, env=zig_env, check=True)
    print(f"[compile] Built native Win64 stub: {stub_exe.stat().st_size:,} bytes")
    return stub_exe


def stage_windows_bundle(stage_dir: Path) -> None:
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    py_dir = stage_dir / "python"
    site_packages = py_dir / "Lib" / "site-packages"
    app_backend = stage_dir / "app" / "backend"
    app_frontend = stage_dir / "app" / "frontend_dist"

    py_dir.mkdir(parents=True, exist_ok=True)
    site_packages.mkdir(parents=True, exist_ok=True)

    embed_zip = CACHE_DIR / f"python-{PYTHON_VERSION}-embed-amd64.zip"
    if not embed_zip.is_file():
        raise RuntimeError(f"Missing {embed_zip}; run scripts/download_win64_deps.py first.")

    print(f"[stage] Extracting Python {PYTHON_VERSION} Windows x64 embeddable runtime...")
    with zipfile.ZipFile(embed_zip) as zf:
        zf.extractall(py_dir)

    wheels = sorted(WHEELS_DIR.glob("*.whl"))
    if not wheels:
        raise RuntimeError(f"No wheels found in {WHEELS_DIR}; run scripts/download_win64_deps.py first.")

    print(f"[stage] Installing {len(wheels)} win_amd64 wheels into Lib/site-packages...")
    for whl in wheels:
        with zipfile.ZipFile(whl) as zf:
            for member in zf.infolist():
                if member.filename.endswith("/"):
                    continue
                parts = Path(member.filename).parts
                # Handle `.data/{platlib,purelib,data,scripts}/` wheel sections per PEP 427
                if len(parts) >= 3 and parts[0].endswith(".data") and parts[1] in ("platlib", "purelib"):
                    rel = Path(*parts[2:])
                elif len(parts) >= 3 and parts[0].endswith(".data") and parts[1] == "data":
                    dest = py_dir / Path(*parts[2:])
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(member))
                    continue
                elif len(parts) >= 3 and parts[0].endswith(".data") and parts[1] == "scripts":
                    scripts_dir = py_dir / "Scripts"
                    scripts_dir.mkdir(parents=True, exist_ok=True)
                    dest = scripts_dir / Path(*parts[2:])
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(member))
                    continue
                else:
                    rel = Path(member.filename)
                dest = site_packages / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(member))

    # Promote any msvc-runtime DLLs (msvcp140*.dll, vcruntime140*.dll, concrt140.dll, vcomp140.dll)
    # directly into python/ alongside python.exe so C++ extensions always find them on clean Windows PCs.
    promoted = 0
    for dll in site_packages.rglob("*.dll"):
        low = dll.name.lower()
        if low.startswith(("msvcp140", "vcruntime140", "concrt140", "vcomp140")):
            target = py_dir / dll.name
            if not target.exists():
                shutil.copy2(dll, target)
                promoted += 1
    print(f"[stage] Promoted {promoted} Visual C++ runtime DLL(s) into python/")

    # Configure isolated python312._pth
    pth_files = list(py_dir.glob("python*._pth"))
    if not pth_files:
        raise RuntimeError("python*._pth not found in embeddable distribution")
    for pth in pth_files:
        std_zip = pth.with_suffix(".zip").name
        pth.write_text(
            f"{std_zip}\n.\nLib\nLib/site-packages\n../app/backend\nimport site\n",
            encoding="utf-8",
        )

    # Copy backend source cleanly
    print("[stage] Copying backend application code...")
    src_backend = ROOT / "backend"
    app_backend.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_backend / "desktop_main.py", app_backend / "desktop_main.py")
    if (src_backend / ".env.example").is_file():
        shutil.copy2(src_backend / ".env.example", app_backend / ".env.example")
    shutil.copytree(
        src_backend / "app",
        app_backend / "app",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )

    # Copy compiled Vue frontend SPA
    frontend_dist = ROOT / "frontend" / "dist"
    if not (frontend_dist / "index.html").is_file():
        raise RuntimeError("frontend/dist/index.html missing. Build frontend first (`npm run build`).")
    print("[stage] Copying production Vue frontend bundle (frontend/dist)...")
    shutil.copytree(frontend_dist, app_frontend)


def create_payload_zip(stage_dir: Path, zip_path: Path) -> None:
    print("[pack] Compressing runtime & app payload into ZIP64 archive...")
    files = sorted(p for p in stage_dir.rglob("*") if p.is_file())
    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zf:
        for file_path in files:
            arcname = file_path.relative_to(stage_dir).as_posix()
            zf.write(file_path, arcname=arcname)
    print(f"[pack] Packed {len(files)} files -> {zip_path.stat().st_size / (1024 * 1024):.2f} MB")


def parse_pe_imports(pe_path: Path) -> tuple[int, int, list[str]]:
    """Minimal pure-Python PE32+ parser returning (machine, subsystem, imported_dll_names)."""
    data = pe_path.read_bytes()
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise ValueError(f"{pe_path}: Missing MZ header")
    pe_ofs = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe_ofs : pe_ofs + 4] != b"PE\x00\x00":
        raise ValueError(f"{pe_path}: Missing PE signature")

    machine, num_sections, _, _, _, opt_hdr_size, _ = struct.unpack_from("<HHIIIHH", data, pe_ofs + 4)
    opt_ofs = pe_ofs + 24
    opt_magic = struct.unpack_from("<H", data, opt_ofs)[0]
    if opt_magic == 0x20B:  # PE32+ (64-bit)
        subsystem = struct.unpack_from("<H", data, opt_ofs + 68)[0]
        num_rva = struct.unpack_from("<I", data, opt_ofs + 108)[0]
        dd_ofs = opt_ofs + 112
    elif opt_magic == 0x10B:  # PE32 (32-bit)
        subsystem = struct.unpack_from("<H", data, opt_ofs + 68)[0]
        num_rva = struct.unpack_from("<I", data, opt_ofs + 92)[0]
        dd_ofs = opt_ofs + 96
    else:
        raise ValueError(f"{pe_path}: Unknown PE optional header magic 0x{opt_magic:x}")

    sec_table_ofs = opt_ofs + opt_hdr_size
    sections = []
    for i in range(num_sections):
        s_ofs = sec_table_ofs + i * 40
        vsize, rva, raw_size, raw_ptr = struct.unpack_from("<IIII", data, s_ofs + 8)
        span = max(vsize, raw_size)
        sections.append((rva, span, raw_ptr, raw_size))

    def rva_to_offset(rva: int) -> int | None:
        for s_rva, s_span, raw_ptr, raw_size in sections:
            if s_rva <= rva < s_rva + s_span:
                delta = rva - s_rva
                if delta < raw_size:
                    return raw_ptr + delta
                return None
        return None

    imports: list[str] = []
    if num_rva >= 2:
        imp_rva, imp_size = struct.unpack_from("<II", data, dd_ofs + 8)
        if imp_rva and imp_size:
            pos = rva_to_offset(imp_rva)
            while pos is not None and pos + 20 <= len(data):
                ilt, ts, fwd, name_rva, iat = struct.unpack_from("<IIIII", data, pos)
                if ilt == 0 and ts == 0 and fwd == 0 and name_rva == 0 and iat == 0:
                    break
                name_ofs = rva_to_offset(name_rva)
                if name_ofs is not None:
                    end = data.find(b"\x00", name_ofs)
                    if end != -1:
                        imports.append(data[name_ofs:end].decode("ascii", errors="replace"))
                pos += 20
    return machine, subsystem, imports


def verify_bundle_and_exe(stage_dir: Path, exe_path: Path) -> None:
    print("[verify] Auditing PE64 headers, embedded ZIP CRC32, and all DLL dependencies...")
    machine, subsystem, stub_imports = parse_pe_imports(exe_path)
    if machine != 0x8664:
        raise RuntimeError(f"Expected AMD64 (0x8664) PE executable, got 0x{machine:x}")
    if subsystem != 3:  # IMAGE_SUBSYSTEM_WINDOWS_CUI
        raise RuntimeError(f"Expected Windows Console subsystem (3), got {subsystem}")

    for dll in stub_imports:
        low = dll.lower()
        if low not in WINDOWS_SYSTEM_DLLS and not low.startswith("api-ms-win-"):
            raise RuntimeError(f"Stub imports non-system DLL not available prior to extraction: {dll}")

    # Verify footer & embedded ZIP archive directly from the .exe
    exe_size = exe_path.stat().st_size
    with open(exe_path, "rb") as fh:
        fh.seek(exe_size - 32)
        magic, payload_offset, payload_size, build_hash = struct.unpack("<8sQQQ", fh.read(32))
        if magic != RSC_MAGIC:
            raise RuntimeError(f"Footer magic mismatch: {magic!r}")
        if payload_offset + payload_size + 32 != exe_size:
            raise RuntimeError("Footer byte offsets do not match executable size")

        # Verify ZIP integrity from exact slice inside .exe
        fh.seek(payload_offset)
        import io

        slice_bytes = io.BytesIO(fh.read(payload_size))
        with zipfile.ZipFile(slice_bytes) as zf:
            bad = zf.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupted ZIP entry in .exe: {bad}")
            names = set(zf.namelist())
            required_entries = {
                "python/python.exe",
                "python/python312.dll",
                "python/sqlite3.dll",
                "python/_sqlite3.pyd",
                "app/backend/desktop_main.py",
                "app/backend/app/main.py",
                "app/frontend_dist/index.html",
            }
            missing_entries = required_entries - names
            if missing_entries:
                raise RuntimeError(f"Missing critical files in embedded payload: {missing_entries}")

    # Audit every single .exe, .dll, and .pyd inside stage/python/ for missing DLL imports
    bundled_dlls = {p.name.lower() for p in (stage_dir / "python").rglob("*.dll")}
    pe_binaries = [
        p
        for p in (stage_dir / "python").rglob("*")
        if p.is_file() and p.suffix.lower() in (".exe", ".dll", ".pyd")
    ]
    unresolved: list[tuple[str, str]] = []
    for bin_path in pe_binaries:
        # Ignore unused setuptools GUI/ARM launchers inside distlib/setuptools if any exist
        rel_str = bin_path.relative_to(stage_dir).as_posix()
        if "/distlib/" in rel_str or "setuptools/" in rel_str:
            continue
        b_machine, _, b_imports = parse_pe_imports(bin_path)
        if b_machine != 0x8664:
            raise RuntimeError(f"Non-x64 binary bundled: {rel_str} (machine=0x{b_machine:x})")
        for dep in b_imports:
            low = dep.lower()
            if (
                low in bundled_dlls
                or low in WINDOWS_SYSTEM_DLLS
                or low.startswith("api-ms-win-")
                or low.startswith("ext-ms-win-")
            ):
                continue
            unresolved.append((rel_str, dep))

    if unresolved:
        formatted = ", ".join(f"{src} -> {dll}" for src, dll in unresolved[:15])
        raise RuntimeError(f"Unresolved Windows DLL dependencies detected: {formatted}")

    print(
        f"[verify] OK! Audited {len(pe_binaries)} Win64 binaries (.exe/.dll/.pyd), "
        f"stub imports={stub_imports}, build_hash={build_hash:016x}, "
        f"final size={exe_size / (1024 * 1024):.2f} MB"
    )


def assemble_exe() -> Path:
    work_dir = CACHE_DIR / "work"
    stage_dir = work_dir / "stage"
    work_dir.mkdir(parents=True, exist_ok=True)

    stub_exe = compile_win64_stub(work_dir)
    stage_windows_bundle(stage_dir)

    payload_zip = work_dir / "payload.zip"
    create_payload_zip(stage_dir, payload_zip)

    stub_bytes = stub_exe.read_bytes()
    payload_offset = len(stub_bytes)
    payload_size = payload_zip.stat().st_size

    hasher = hashlib.sha256()
    with open(payload_zip, "rb") as pf:
        while chunk := pf.read(1024 * 1024):
            hasher.update(chunk)
    build_hash = struct.unpack("<Q", hasher.digest()[:8])[0]

    footer = struct.pack("<8sQQQ", RSC_MAGIC, payload_offset, payload_size, build_hash)

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    tmp_exe = OUTPUT_EXE.with_suffix(".exe.part")
    with open(tmp_exe, "wb") as out:
        out.write(stub_bytes)
        with open(payload_zip, "rb") as pf:
            shutil.copyfileobj(pf, out)
        out.write(footer)
    tmp_exe.replace(OUTPUT_EXE)

    verify_bundle_and_exe(stage_dir, OUTPUT_EXE)
    print(f"\n[SUCCESS] Single Windows executable created: {OUTPUT_EXE}")
    return OUTPUT_EXE


def main() -> int:
    assemble_exe()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
