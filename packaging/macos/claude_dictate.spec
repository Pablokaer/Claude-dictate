# PyInstaller spec for "Claude Dictate.app". Built by packaging/macos/build.sh.
# -*- mode: python -*-
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))  # noqa: F821 (SPECPATH is set by PyInstaller)
sys.path.insert(0, ROOT)
from claude_dictate import __version__ as VERSION  # noqa: E402

MIN_MACOS = os.environ.get("MIN_MACOS", "13.0")

datas = [(os.path.join(ROOT, "claude_dictate", "assets"), "claude_dictate/assets")]
datas += collect_data_files("faster_whisper")          # Silero voice-detection model
binaries = collect_dynamic_libs("ctranslate2")
hiddenimports = collect_submodules("claude_dictate") + [
    "pystray._darwin",          # chosen at run time
    "PIL._tkinter_finder",
]

a = Analysis(  # noqa: F821
    [os.path.join(SPECPATH, "entry.py")],  # noqa: F821
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["keyboard", "pytest", "matplotlib", "IPython", "pandas", "scipy"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Claude Dictate",
    console=False,
    argv_emulation=False,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Claude Dictate")  # noqa: F821
app = BUNDLE(  # noqa: F821
    coll,
    name="Claude Dictate.app",
    icon=os.path.join(SPECPATH, "claude-dictate.icns"),  # noqa: F821
    bundle_identifier="io.github.pablokaer.claude-dictate",
    version=VERSION,
    info_plist={
        "CFBundleName": "Claude Dictate",
        "CFBundleDisplayName": "Claude Dictate",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "LSUIElement": True,  # menu-bar app: no Dock icon
        "LSMinimumSystemVersion": MIN_MACOS,
        "LSApplicationCategoryType": "public.app-category.productivity",
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": "Claude Dictate listens while you dictate. "
                                        "Speech is turned into text on this Mac.",
    },
)
