@echo off
cd /d "%~dp0"
rem No console window: the app lives in the system tray. Running it again opens Settings.
start "" ".venv\Scripts\pythonw.exe" -m claude_dictate
