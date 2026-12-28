@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0\.."

echo [1/3] Building Vue Frontend (frontend/dist)...
pushd frontend
call npm ci
call npm run build
if errorlevel 1 (
    echo [ERROR] Frontend build failed.
    exit /b 1
)
popd

echo [2/3] Setting up Python build environment...
python -m pip install --upgrade pip pyinstaller -r backend\requirements.txt
if errorlevel 1 (
    echo [ERROR] Installing Python dependencies failed.
    exit /b 1
)

echo [3/3] Packaging single-file RealSenseCollector.exe via PyInstaller...
python -m PyInstaller --clean --noconfirm RealSenseCollector.spec
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    exit /b 1
)

echo.
echo [SUCCESS] Single executable ready at: dist\RealSenseCollector.exe
