@echo off
cd /d "%~dp0"
rem Same as run.bat but with a console so you can watch the log.
".venv\Scripts\python.exe" -m claude_dictate
pause
