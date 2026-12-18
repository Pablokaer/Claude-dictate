"""Windows integration: app icon, app identity, Start menu / Desktop / startup shortcuts."""

from __future__ import annotations

import base64
import logging
import os
import subprocess
import sys
from pathlib import Path

from .config import PROJECT_DIR, data_dir

log = logging.getLogger(__name__)

APP_NAME = "Claude Dictate"
# Windows groups taskbar buttons and labels notifications by this ID. Giving the process and its
# shortcuts the same ID makes Windows show "Claude Dictate" and its icon instead of "Python".
APP_ID = "ClaudeDictate.ClaudeDictate"
BRANDING_VERSION = "2"
ASSETS = Path(__file__).resolve().parent / "assets"
STATE_COLORS = {"idle": (217, 119, 87), "recording": (220, 40, 40), "processing": (235, 160, 20),
                "loading": (110, 120, 140), "brand": (217, 119, 87)}


def asset(name: str) -> Path:
    return ASSETS / name


def make_icon_image(state: str = "brand", size: int = 64):
    """App / tray icon as a PIL image. Uses the rendered assets; draws a simple fallback if missing."""
    from PIL import Image, ImageDraw

    name = "icon-256.png" if state == "brand" else f"tray-{state}.png"
    path = asset(name)
    if path.exists():
        img = Image.open(path).convert("RGBA")
        return img if img.size == (size, size) else img.resize((size, size), Image.LANCZOS)

    s = size / 64.0
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((2 * s, 2 * s, size - 2 * s, size - 2 * s), radius=14 * s,
                        fill=STATE_COLORS.get(state, STATE_COLORS["idle"]) + (255,))
    w = (255, 255, 255, 255)
    d.rounded_rectangle((25 * s, 12 * s, 39 * s, 37 * s), radius=7 * s, fill=w)
    d.arc((18 * s, 21 * s, 46 * s, 45 * s), start=0, end=180, fill=w, width=max(1, int(3 * s)))
    d.line((32 * s, 45 * s, 32 * s, 52 * s), fill=w, width=max(1, int(3 * s)))
    d.line((25 * s, 52 * s, 39 * s, 52 * s), fill=w, width=max(1, int(3 * s)))
    return img


def icon_path() -> Path:
    """The .ico used for windows and shortcuts."""
    packaged = asset("claude-dictate.ico")
    if packaged.exists():
        return packaged
    path = data_dir() / "claude-dictate.ico"
    if not path.exists():
        make_icon_image("brand", 256).save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (256, 256)])
    return path


def set_process_app_id() -> None:
    """Call before creating any window so the taskbar shows our icon, not Python's."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:  # noqa: BLE001
        log.debug("Could not set AppUserModelID", exc_info=True)


def _pythonw() -> str:
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return str(candidate if candidate.exists() else exe)


def start_menu_dir() -> Path:
    return Path(os.environ.get("APPDATA", Path.home())) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def startup_dir() -> Path:
    return start_menu_dir() / "Startup"


def desktop_dir() -> Path:
    return Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop"


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


# Sets System.AppUserModel.ID on a .lnk (WScript.Shell can't), via IPropertyStore.
_APP_ID_CS = r"""
using System;
using System.Runtime.InteropServices;
namespace ClaudeDictateShell {
  [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IPropertyStore {
    [PreserveSig] int GetCount(out uint count);
    [PreserveSig] int GetAt(uint index, out PropKey key);
    [PreserveSig] int GetValue(ref PropKey key, IntPtr value);
    [PreserveSig] int SetValue(ref PropKey key, ref PropVar value);
    [PreserveSig] int Commit();
  }
  [StructLayout(LayoutKind.Sequential, Pack = 4)]
  public struct PropKey { public Guid fmtid; public uint pid; }
  [StructLayout(LayoutKind.Explicit, Size = 16)]
  public struct PropVar { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; }
  public static class Shortcut {
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr bindCtx, int flags, ref Guid riid,
        [MarshalAs(UnmanagedType.Interface)] out IPropertyStore store);
    public static void SetAppId(string lnk, string appId) {
      Guid iid = typeof(IPropertyStore).GUID;
      IPropertyStore store;
      SHGetPropertyStoreFromParsingName(lnk, IntPtr.Zero, 2, ref iid, out store);
      PropKey key = new PropKey();
      key.fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3");
      key.pid = 5;
      PropVar value = new PropVar();
      value.vt = 31;
      value.p = Marshal.StringToCoTaskMemUni(appId);
      try {
        int hr = store.SetValue(ref key, ref value);
        if (hr != 0) Marshal.ThrowExceptionForHR(hr);
        hr = store.Commit();
        if (hr != 0) Marshal.ThrowExceptionForHR(hr);
      } finally {
        Marshal.FreeCoTaskMem(value.p);
        Marshal.ReleaseComObject(store);
      }
    }
  }
}
"""


def shortcut_script(link: Path, arguments: str, minimized: bool = False) -> str:
    """PowerShell that writes the shortcut, then tags it with our AppUserModelID."""
    return (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + _ps_quote(str(link)) + ");"
        "$s.TargetPath = " + _ps_quote(_pythonw()) + ";"
        "$s.Arguments = " + _ps_quote(arguments) + ";"
        "$s.WorkingDirectory = " + _ps_quote(str(PROJECT_DIR)) + ";"
        "$s.IconLocation = " + _ps_quote(str(icon_path()) + ",0") + ";"
        "$s.Description = " + _ps_quote(APP_NAME + " - voice dictation with Claude") + ";"
        + ("$s.WindowStyle = 7;" if minimized else "")
        + "$s.Save();\n"
        "try {\n"
        "Add-Type -TypeDefinition @'\n" + _APP_ID_CS.strip() + "\n'@\n"
        "[ClaudeDictateShell.Shortcut]::SetAppId(" + _ps_quote(str(link)) + ", " + _ps_quote(APP_ID) + ")\n"
        "Write-Output 'app-id-ok'\n"
        "} catch { Write-Output ('app-id-failed: ' + $_) }\n"
    )


def create_shortcut(link: Path, minimized: bool = False, arguments: str = "-m claude_dictate") -> None:
    if sys.platform != "win32":
        raise RuntimeError("Shortcuts are only supported on Windows")
    link.parent.mkdir(parents=True, exist_ok=True)
    encoded = base64.b64encode(shortcut_script(link, arguments, minimized).encode("utf-16-le")).decode("ascii")
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        check=True, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    log.info("Created shortcut %s (%s)", link, (proc.stdout or "").strip()[:200])


def _refresh_shell_icons() -> None:
    try:
        import ctypes

        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED
    except Exception:  # noqa: BLE001
        pass


def start_menu_link() -> Path:
    return start_menu_dir() / f"{APP_NAME}.lnk"


def startup_link() -> Path:
    return startup_dir() / f"{APP_NAME}.lnk"


def desktop_link() -> Path:
    return desktop_dir() / f"{APP_NAME}.lnk"


def is_launch_at_startup() -> bool:
    if sys.platform == "darwin":
        from .macos import is_launch_at_login

        return is_launch_at_login()
    return startup_link().exists()


def set_launch_at_startup(enabled: bool) -> None:
    if sys.platform == "darwin":  # a LaunchAgent in ~/Library/LaunchAgents
        from .macos import set_launch_at_login

        set_launch_at_login(enabled, None if getattr(sys, "frozen", False) else str(PROJECT_DIR))
        return
    link = startup_link()
    if enabled:
        create_shortcut(link, arguments="-m claude_dictate --background")  # quiet start at sign-in
    elif link.exists():
        link.unlink()


def install_shortcuts(desktop: bool = False) -> list[Path]:
    made = [start_menu_link()]
    create_shortcut(made[0])
    if desktop:
        create_shortcut(desktop_link())
        made.append(desktop_link())
    _refresh_shell_icons()
    return made


def refresh_branding(force: bool = False) -> bool:
    """Once per icon version (or after the app moves): rewrite our shortcuts with the current icon,
    target and AppUserModelID. Always makes sure the Start menu entry exists, because Windows takes
    the name and icon for notifications from it. Returns True if it did anything."""
    if sys.platform != "win32":
        return False
    marker = data_dir() / "branding.txt"
    stamp = f"{BRANDING_VERSION}|{PROJECT_DIR}|{_pythonw()}"
    try:
        if not force and marker.exists() and marker.read_text(encoding="utf-8") == stamp:
            return False
    except OSError:
        pass
    create_shortcut(start_menu_link())
    if desktop_link().exists():
        create_shortcut(desktop_link())
    if startup_link().exists():
        create_shortcut(startup_link(), arguments="-m claude_dictate --background")
    _refresh_shell_icons()
    marker.write_text(stamp, encoding="utf-8")
    log.info("Shortcuts updated with the current icon and app ID")
    return True
