@echo off
cd /d "%~dp0" || exit /b 1
set "PYEXE=local\fall-runtime\Scripts\python.exe"
if not exist "%PYEXE%" set "PYEXE=.venv\Scripts\python.exe"
if not exist "%PYEXE%" set "PYEXE=python.exe"
if "%PINE_FALL_ENABLED%"=="0" (
  "%PYEXE%" -B -c "import qrcode" >nul 2>nul
) else (
  "%PYEXE%" -B -c "import numpy, onnxruntime, qrcode" >nul 2>nul
)
if errorlevel 1 (
 echo A required PineSight Python dependency is unavailable.
 echo See README.md: Computer-side fall model setup and requirements-fall.txt.
 pause
 exit /b 1
)
"%PYEXE%" -B -m uvicorn server:app --host 127.0.0.1 --port 8731
