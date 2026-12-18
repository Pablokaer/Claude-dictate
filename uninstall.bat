@echo off
setlocal
cd /d "%~dp0"
title Claude Dictate - uninstall

echo Closing Claude Dictate if it is running...
if exist .venv\Scripts\python.exe ".venv\Scripts\python.exe" -m claude_dictate --quit
timeout /t 2 >nul

echo Removing shortcuts...
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Claude Dictate.lnk" >nul 2>nul
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Claude Dictate.lnk" >nul 2>nul
del "%USERPROFILE%\Desktop\Claude Dictate.lnk" >nul 2>nul

echo.
set /p WIPE=Also delete your settings and dictation history (%APPDATA%\ClaudeDictate)? [y/N]
if /i "%WIPE%"=="y" rmdir /s /q "%APPDATA%\ClaudeDictate"

echo.
echo Done. You can now delete this folder.
pause
