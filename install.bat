@echo off
setlocal
cd /d "%~dp0"
title Claude Dictate - install

echo === Claude Dictate installer ===
echo.
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% -c "import sys, tkinter; assert sys.version_info >= (3, 10)" >nul 2>nul
if errorlevel 1 (
  echo [!] Python 3.10+ with Tkinter is required. Install it from python.org
  echo     ^(keep "tcl/tk and IDLE" ticked^) and run this again.
  goto :error
)

if not exist .venv (
  echo Creating virtual environment...
  %PY% -m venv .venv || goto :error
)
set VPY=.venv\Scripts\python.exe
"%VPY%" -m claude_dictate --quit >nul 2>nul
"%VPY%" -m pip install --upgrade pip >nul
echo Installing dependencies...
"%VPY%" -m pip install -r requirements.txt || goto :error

where nvidia-smi >nul 2>nul
if not errorlevel 1 (
  echo.
  echo NVIDIA GPU found: installing CUDA 12 libraries for faster transcription ^(about 1 GB^)...
  "%VPY%" -m pip install "nvidia-cublas-cu12" "nvidia-cudnn-cu12==9.*" || echo GPU libraries failed to install; the app will use the CPU.
)

echo.
echo Creating Start menu and desktop shortcuts...
"%VPY%" -m claude_dictate --install-shortcuts || echo Could not create shortcuts.

where claude >nul 2>nul
if errorlevel 1 (
  echo.
  echo [!] Claude Code CLI not found. Formatting with Claude needs it:
  echo       powershell -c "irm https://claude.ai/install.ps1 | iex"
  echo     then run "claude" once and log in with your Claude Pro/Max account.
  echo     Dictation still works without it ^(raw transcripts^).
)

echo.
echo Done. Starting Claude Dictate...
echo Find it later as "Claude Dictate" in the Start menu, or the microphone icon in the tray.
start "" ".venv\Scripts\pythonw.exe" -m claude_dictate --settings
timeout /t 3 >nul
goto :eof

:error
echo.
echo Installation failed.
pause
exit /b 1
