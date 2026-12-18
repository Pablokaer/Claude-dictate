; Claude Dictate - Windows installer (NSIS 3)
; Build:  cd installer && makensis setup.nsi   ->  "Claude Dictate Setup.exe"

Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "TextFunc.nsh"

!define APPNAME "Claude Dictate"
!ifndef VERSION
  !define VERSION "2.2.0"
!endif
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\ClaudeDictate"
!define PYVER "3.12.10"
!define PYURL "https://www.python.org/ftp/python/${PYVER}/python-${PYVER}-amd64.exe"
!define PYDIR "$LOCALAPPDATA\Programs\Python\Python312"

Name "${APPNAME}"
OutFile "Claude Dictate Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Claude Dictate"
InstallDirRegKey HKCU "${UNINSTKEY}" "InstallLocation"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
ShowUninstDetails show
BrandingText "${APPNAME} ${VERSION}"

VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APPNAME}"
VIAddVersionKey "FileDescription" "${APPNAME} Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Claude Dictate contributors"

!define MUI_ICON "claude-dictate.ico"
!define MUI_UNICON "claude-dictate.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "wizard.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "wizard.bmp"
!define MUI_ABORTWARNING
!define MUI_COMPONENTSPAGE_SMALLDESC

!define MUI_WELCOMEPAGE_TITLE "Install ${APPNAME}"
!define MUI_WELCOMEPAGE_TEXT "Voice dictation for any app, like superwhisper.$\r$\n$\r$\nPress Ctrl+Space, speak, press Ctrl+Space again: your words are transcribed on this PC and polished by Claude with your Claude subscription, then pasted where your cursor is.$\r$\n$\r$\nSetup installs Python if needed and downloads the speech-recognition libraries, so it needs an internet connection and can take a few minutes.$\r$\n$\r$\nNo administrator rights are needed."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "${APPNAME} is installed"
!define MUI_FINISHPAGE_TEXT "Open it any time from the Claude Dictate icon on your Desktop or in the Start menu. It lives in the system tray (microphone icon).$\r$\n$\r$\nCtrl+Space starts dictating; Ctrl+Space again pastes the text."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Open Claude Dictate now"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchApp
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

Var PYTHON

; ---------------------------------------------------------------- helpers
; Try one Python command; keep it if it is 3.10-3.13 with tkinter.
!macro TryPython CMD
  ${If} $PYTHON == ""
    nsExec::ExecToStack '${CMD} -c "import sys, tkinter; assert (3, 10) <= sys.version_info[:2] <= (3, 13); print(sys.executable)"'
    Pop $0
    Pop $1
    ${If} $0 == 0
      ${TrimNewLines} "$1" $1
      ${If} ${FileExists} "$1"
        StrCpy $PYTHON "$1"
      ${EndIf}
    ${EndIf}
  ${EndIf}
!macroend

Function FindPython
  StrCpy $PYTHON ""
  !insertmacro TryPython '"${PYDIR}\python.exe"'
  !insertmacro TryPython 'py -3.13'
  !insertmacro TryPython 'py -3.12'
  !insertmacro TryPython 'py -3.11'
  !insertmacro TryPython 'py -3.10'
  !insertmacro TryPython 'python'
FunctionEnd

Function EnsurePython
  Call FindPython
  ${If} $PYTHON != ""
    DetailPrint "Using Python: $PYTHON"
    Return
  ${EndIf}
  DetailPrint "No suitable Python found. Downloading Python ${PYVER}..."
  nsExec::ExecToLog `powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; $$ProgressPreference = 'SilentlyContinue'; Invoke-WebRequest -UseBasicParsing -Uri '${PYURL}' -OutFile '$PLUGINSDIR\python-setup.exe'"`
  Pop $0
  ${IfNot} ${FileExists} "$PLUGINSDIR\python-setup.exe"
    MessageBox MB_ICONSTOP "Could not download Python. Check your internet connection and run Setup again." /SD IDOK
    Abort
  ${EndIf}
  DetailPrint "Installing Python ${PYVER} for your user (this takes a minute)..."
  ExecWait '"$PLUGINSDIR\python-setup.exe" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_tcltk=1 Include_test=0 Include_doc=0' $0
  Call FindPython
  ${If} $PYTHON == ""
    MessageBox MB_ICONSTOP "Python could not be installed (code $0). Install Python 3.12 from python.org and run Setup again." /SD IDOK
    Abort
  ${EndIf}
  DetailPrint "Using Python: $PYTHON"
FunctionEnd

Function StopRunning
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File "stop.ps1"
  DetailPrint "Closing Claude Dictate if it is running..."
  nsExec::ExecToLog 'powershell -NoProfile -ExecutionPolicy Bypass -File "$PLUGINSDIR\stop.ps1"'
  Pop $0
FunctionEnd

Function LaunchApp
  SetOutPath "$INSTDIR"
  Exec '"$INSTDIR\.venv\Scripts\pythonw.exe" -m claude_dictate'
FunctionEnd

!macro AppShortcut LINK ARGS
  SetOutPath "$INSTDIR"
  CreateShortCut "${LINK}" "$INSTDIR\.venv\Scripts\pythonw.exe" "${ARGS}" "$INSTDIR\claude_dictate\assets\claude-dictate.ico" 0 SW_SHOWNORMAL "" "Voice dictation with Claude"
!macroend

; ---------------------------------------------------------------- sections
Section "Claude Dictate (required)" SecMain
  SectionIn RO
  Call StopRunning

  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\claude_dictate"
  File /r /x "__pycache__" /x "*.pyc" "../claude_dictate"
  File "../requirements.txt"
  File "../README.md"
  File "claude-dictate.ico"
  SetOutPath "$INSTDIR\tools"
  File "stop.ps1"

  Call EnsurePython

  DetailPrint "Creating the app's Python environment..."
  ${IfNot} ${FileExists} "$INSTDIR\.venv\Scripts\python.exe"
    nsExec::ExecToLog '"$PYTHON" -m venv "$INSTDIR\.venv"'
    Pop $0
    ${If} $0 != 0
      MessageBox MB_ICONSTOP "Could not create the Python environment (code $0)." /SD IDOK
      Abort
    ${EndIf}
  ${EndIf}

  DetailPrint "Downloading speech recognition and other libraries (a few minutes)..."
  nsExec::ExecToLog '"$INSTDIR\.venv\Scripts\python.exe" -m pip install --upgrade --disable-pip-version-check pip'
  Pop $0
  nsExec::ExecToLog '"$INSTDIR\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r "$INSTDIR\requirements.txt"'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_ICONSTOP "Installing the libraries failed (code $0). Check your internet connection and run Setup again; details are in the list above." /SD IDOK
    Abort
  ${EndIf}

  ; Start menu entry + uninstaller (Settings > Apps)
  !insertmacro AppShortcut "$SMPROGRAMS\${APPNAME}.lnk" "-m claude_dictate"
  ${If} ${FileExists} "$SMSTARTUP\${APPNAME}.lnk"
    !insertmacro AppShortcut "$SMSTARTUP\${APPNAME}.lnk" "-m claude_dictate --background"
  ${EndIf}

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "Publisher" "Claude Dictate"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\claude_dictate\assets\claude-dictate.ico"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${UNINSTKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "EstimatedSize" 900000
SectionEnd

Section "Desktop icon" SecDesktop
  !insertmacro AppShortcut "$DESKTOP\${APPNAME}.lnk" "-m claude_dictate"
SectionEnd

Section /o "Start with Windows" SecStartup
  !insertmacro AppShortcut "$SMSTARTUP\${APPNAME}.lnk" "-m claude_dictate --background"
SectionEnd

Section "NVIDIA GPU acceleration" SecGpu
  nsExec::ExecToStack 'nvidia-smi -L'
  Pop $0
  Pop $1
  ${If} $0 == 0
    DetailPrint "NVIDIA GPU found. Downloading CUDA libraries (about 1 GB)..."
    nsExec::ExecToLog '"$INSTDIR\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"'
    Pop $0
    ${If} $0 != 0
      DetailPrint "GPU libraries failed to install; Claude Dictate will use the CPU."
    ${EndIf}
  ${Else}
    DetailPrint "No NVIDIA GPU found; Claude Dictate will use the CPU."
  ${EndIf}
SectionEnd

Section "-Claude Code check"
  nsExec::ExecToStack 'cmd /c where claude'
  Pop $0
  Pop $1
  ${If} $0 == 0
  ${OrIf} ${FileExists} "$PROFILE\.local\bin\claude.exe"
    DetailPrint "Claude Code found."
  ${Else}
    MessageBox MB_YESNO|MB_ICONQUESTION "Claude Dictate uses Claude Code (with your Claude Pro/Max login) to polish your dictation. It isn't installed.$\r$\n$\r$\nInstall Claude Code now?$\r$\n(Without it, dictation still works but pastes the raw transcript.)" /SD IDNO IDNO skip_claude
      DetailPrint "Installing Claude Code..."
      nsExec::ExecToLog `powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://claude.ai/install.ps1 | iex"`
      Pop $0
      MessageBox MB_ICONINFORMATION "Claude Code is installed. Open a terminal, type  claude  and log in once with your Claude account." /SD IDOK
    skip_claude:
  ${EndIf}
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecMain} "The app, its own Python environment and the speech recognition libraries."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} "A Claude Dictate icon on your Desktop."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecStartup} "Start Claude Dictate in the tray when you sign in to Windows."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecGpu} "Much faster transcription on NVIDIA graphics cards (about 1 GB download). Skipped automatically without an NVIDIA card."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

; ---------------------------------------------------------------- uninstall
Section "Uninstall"
  ${If} ${FileExists} "$INSTDIR\tools\stop.ps1"
    nsExec::ExecToLog 'powershell -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\tools\stop.ps1"'
    Pop $0
  ${EndIf}
  Delete "$SMPROGRAMS\${APPNAME}.lnk"
  Delete "$SMSTARTUP\${APPNAME}.lnk"
  Delete "$DESKTOP\${APPNAME}.lnk"

  ; only remove what Setup put here
  RMDir /r "$INSTDIR\claude_dictate"
  RMDir /r "$INSTDIR\.venv"
  RMDir /r "$INSTDIR\tools"
  Delete "$INSTDIR\requirements.txt"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\claude-dictate.ico"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"

  MessageBox MB_YESNO|MB_ICONQUESTION "Also delete your Claude Dictate settings and dictation history?" /SD IDNO IDNO keep_data
    RMDir /r "$APPDATA\ClaudeDictate"
  keep_data:
  DeleteRegKey HKCU "${UNINSTKEY}"
SectionEnd
