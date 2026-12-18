@echo off
rem Installs the CUDA 12 libraries (cuBLAS + cuDNN 9) that faster-whisper needs on NVIDIA GPUs.
cd /d "%~dp0"
where nvidia-smi >nul 2>nul
if errorlevel 1 (
  echo No NVIDIA GPU driver found. The app will use the CPU; nothing to install.
  goto :end
)
".venv\Scripts\python.exe" -m pip install "nvidia-cublas-cu12" "nvidia-cudnn-cu12==9.*"
if errorlevel 1 (
  echo GPU libraries failed to install. The app still works on CPU.
) else (
  echo GPU libraries installed. Restart Claude Dictate.
)
:end
pause
