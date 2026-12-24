@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "DEVICE=192.0.2.10"
set "CHECK="
if /i "%~1"=="--check" set "CHECK=--check"
echo PineSight Hub + CareMotion 0.8.0  -  %DEVICE%
echo Python installer - no PowerShell policy changes.
set "PYEXE=.venv\Scripts\python.exe"
if exist "%PYEXE%" (
  "%PYEXE%" -I -B -c "import sys; sys.exit(sys.version_info[:2] < (3,8))" >nul 2>nul
  if not errorlevel 1 goto ready
)
set "PYEXE=python.exe"
python.exe -I -B -c "import sys; sys.exit(sys.version_info[:2] < (3,8))" >nul 2>nul
if not errorlevel 1 goto ready
set "PYEXE=py.exe"
py.exe -I -B -c "import sys; sys.exit(sys.version_info[:2] < (3,8))" >nul 2>nul
if not errorlevel 1 goto ready
echo Python 3.8 or later is required. No CAM changes made.
if not defined CHECK pause
exit /b 1
:ready
if defined CHECK goto run
echo Exit PineSight, CareMotion, COOKer and Harness on CAM first.
echo Does not reset your Harness settings or start video.
choice /C YN /M "Install both applications on this CAM"
if not "%errorlevel%"=="1" exit /b 1
:run
"%PYEXE%" -I -B "tools\install_cam.py" --device %DEVICE% %CHECK%
set "result=%errorlevel%"
if defined CHECK exit /b %result%
if not "%result%"=="0" echo Update did NOT complete. Check messages above.
if "%result%"=="0" echo Update complete. Restart the PineSight web console if the device IP changed.
pause
exit /b %result%
