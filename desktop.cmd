@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "OPENBLAS_NUM_THREADS=2"
set "OMP_NUM_THREADS=2"
set "MKL_NUM_THREADS=2"
set "PY=python"
if exist "D:\Anaconda3\python.exe" set "PY=D:\Anaconda3\python.exe"
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
"%PY%" -c "from PySide6.QtWebEngineWidgets import QWebEngineView; import flask, scipy, numpy, onnxruntime" >nul 2>&1
if errorlevel 1 (
 echo Python or dependencies missing. Please run setup.cmd first.
 pause
 exit /b 1
)
echo Starting BearingLab. Close the desktop window to exit.
"%PY%" desktop.py
if errorlevel 1 pause
