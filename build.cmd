@echo off
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0"
if not defined ASTRA_PYTHON (
  if not exist ".venv\Scripts\python.exe" (
    py -3.12 -m venv .venv || exit /b 1
  )
  set "ASTRA_PYTHON=.venv\Scripts\python.exe"
)
"%ASTRA_PYTHON%" -m pip install -r requirements.txt "pyinstaller>=6.16,<7" || exit /b 1
"%ASTRA_PYTHON%" -m unittest discover -v || exit /b 1
"%ASTRA_PYTHON%" -m PyInstaller --noconfirm --clean --windowed --onedir --name ReAstra --collect-all vosk --hidden-import comtypes.stream main.py || exit /b 1
if exist README.md copy /y README.md dist\ReAstra\README.md >nul
start "" /wait "dist\ReAstra\ReAstra.exe" --self-test
if errorlevel 1 (
  if exist astra-self-test.log type astra-self-test.log
  exit /b 1
)
echo Ready: dist\ReAstra\ReAstra.exe
