@echo off
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -c "import comtypes, PIL, sounddevice, vosk" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
)
".venv\Scripts\python.exe" main.py || goto failed
exit /b 0
:failed
echo Please check Python 3.12 x64 and the errors above.
pause
exit /b 1
