"""macOS logic that runs anywhere: hotkey matching, key names, login item, PATH, helpers."""

import plistlib
import sys

import pytest

from claude_dictate import config as config_mod
from claude_dictate import hotkeys, macos
from claude_dictate.mac_keys import KEYCODES, MOD_MASK, Combo, Matcher, combo_name, parse

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX paths (macOS logic)")
ALT, CMD, CTRL, SHIFT = MOD_MASK["alt"], MOD_MASK["cmd"], MOD_MASK["ctrl"], MOD_MASK["shift"]
SPACE, V, ESC = KEYCODES["space"], KEYCODES["v"], KEYCODES["esc"]
LEFT_ALT, RIGHT_ALT, LEFT_CMD = 58, 61, 55


def sync_matcher():
    fired = []
    return Matcher(dispatch=lambda cb: cb()), fired


def test_parse_names_and_aliases():
    assert parse("alt+space") == Combo(frozenset({"alt"}), SPACE)
    assert parse("Option + Space") == Combo(frozenset({"alt"}), SPACE)
    assert parse("ctrl+shift+d") == Combo(frozenset({"ctrl", "shift"}), KEYCODES["d"])
    assert parse("windows+v") == parse("cmd+v") == parse("command+v")
    assert parse("f9") == Combo(frozenset(), KEYCODES["f9"])
    assert parse("right alt") == Combo(frozenset({"alt"}), None, RIGHT_ALT)
    assert parse("alt") == Combo(frozenset({"alt"}), None, LEFT_ALT)
    assert parse("return") == parse("enter")
    for bad in ("", "ctrl+nope", "a+b"):
        with pytest.raises(ValueError):
            parse(bad)


def test_every_default_hotkey_parses_on_mac():
    for key in ("hotkey_toggle", "hotkey_cancel", "hotkey_cycle_mode", "hotkey_paste_last"):
        parse(config_mod.DEFAULTS[key])
    for value in config_mod.MAC_HOTKEYS.values():
        parse(value)
    assert config_mod.MAC_HOTKEYS["hotkey_toggle"] == "alt+space"


def test_hotkey_fires_and_is_swallowed_down_and_up():
    m, fired = sync_matcher()
    m.add("alt+space", lambda: fired.append("toggle"), suppress=True)
    assert m.on_event("flags", LEFT_ALT, ALT | 0x20) is True     # Option goes down: passes
    assert m.on_event("down", SPACE, ALT) is False              # swallowed
    assert m.on_event("down", SPACE, ALT, repeat=True) is False  # auto-repeat: swallowed, no 2nd fire
    assert m.is_pressed("alt+space") and m.is_pressed("alt")
    assert m.on_event("up", SPACE, ALT) is False
    assert m.on_event("flags", LEFT_ALT, 0) is True
    assert fired == ["toggle"]
    assert not m.is_pressed("alt+space") and not m.is_pressed("alt")


def test_other_modifiers_or_plain_keys_dont_fire():
    m, fired = sync_matcher()
    m.add("alt+space", lambda: fired.append(1), suppress=True)
    assert m.on_event("down", SPACE, 0) is True              # plain space
    assert m.on_event("down", SPACE, ALT | SHIFT) is True    # Option+Shift+Space
    assert m.on_event("down", SPACE, ALT | 0x10000 | 0x100) is False  # caps lock / non-coalesced bits ignored
    assert fired == [1]


def test_unsuppressed_hotkey_passes_through_and_remove_works():
    m, fired = sync_matcher()
    h = m.add("esc", lambda: fired.append("cancel"))
    assert m.on_event("down", ESC, 0) is True
    m.remove(h)
    m.on_event("down", ESC, 0)
    assert fired == ["cancel"]


def test_right_option_alone_is_a_push_to_talk_key():
    m, fired = sync_matcher()
    m.add("right alt", lambda: fired.append("ptt"), suppress=True)
    m.on_event("flags", LEFT_ALT, ALT | 0x20)                  # left Option: not it
    m.on_event("flags", LEFT_ALT, 0)
    m.on_event("flags", LEFT_CMD, CMD | 0x8)                   # Cmd held + right Option: not alone
    m.on_event("flags", RIGHT_ALT, CMD | 0x8 | ALT | 0x40)
    m.on_event("flags", RIGHT_ALT, CMD | 0x8)
    m.on_event("flags", LEFT_CMD, 0)
    assert fired == []
    assert m.on_event("flags", RIGHT_ALT, ALT | 0x40) is True  # modifiers are never swallowed
    assert fired == ["ptt"] and m.is_pressed("right alt")
    m.on_event("flags", RIGHT_ALT, 0)
    assert not m.is_pressed("right alt")


def test_capture_combo_and_lone_modifier():
    import threading

    m, _ = sync_matcher()
    result = {}
    t = threading.Thread(target=lambda: result.setdefault("a", m.capture(timeout=2)))
    t.start()
    while m._capture is None:
        pass
    m.on_event("flags", 59, CTRL | 0x1)
    assert m.on_event("down", KEYCODES["d"], CTRL | SHIFT) is False  # captured, not typed
    t.join()
    assert result["a"] == "ctrl+shift+d"

    t = threading.Thread(target=lambda: result.setdefault("b", m.capture(timeout=2)))
    t.start()
    while m._capture is None:
        pass
    m.on_event("flags", RIGHT_ALT, ALT | 0x40)
    m.on_event("flags", RIGHT_ALT, 0)
    t.join()
    assert result["b"] == "right alt"
    assert combo_name({"cmd", "shift"}, V) == "shift+cmd+v"


def test_pretty_uses_mac_key_names(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert hotkeys.pretty("alt+space") == "Option + Space"
    assert hotkeys.pretty("ctrl+cmd+v") == "Control + Cmd + V"
    monkeypatch.setattr(sys, "platform", "win32")
    assert hotkeys.pretty("ctrl+space") == "Ctrl + Space"


@posix_only
def test_merge_paths_keeps_order_and_dedupes(monkeypatch):
    monkeypatch.setenv("HOME", "/Users/pablo")
    merged = macos.merge_paths("/usr/bin:/bin", "/opt/homebrew/bin:/usr/bin", "~/.local/bin")
    assert merged.split(":") == ["/usr/bin", "/bin", "/opt/homebrew/bin", "/Users/pablo/.local/bin"]


def test_login_shell_path_parses_noisy_output(monkeypatch):
    class Done:
        stdout = "Welcome!\n__CLAUDE_DICTATE_PATH__/opt/homebrew/bin:/usr/bin__CLAUDE_DICTATE_PATH__"

    monkeypatch.setattr(macos.subprocess, "run", lambda *a, **k: Done())
    assert macos.login_shell_path() == "/opt/homebrew/bin:/usr/bin"

    def boom(*a, **k):
        raise TimeoutError

    monkeypatch.setattr(macos.subprocess, "run", boom)
    assert macos.login_shell_path() is None


def test_launch_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(macos.Path, "home", lambda: tmp_path)
    spec = plistlib.loads(macos.launch_agent_plist(["/usr/bin/open", "-g", "-a", "/Applications/Claude Dictate.app",
                                                     "--args", "--background"]))
    assert spec["Label"] == macos.BUNDLE_ID and spec["RunAtLoad"] is True
    assert spec["ProgramArguments"][-1] == "--background"
    assert not macos.is_launch_at_login()
    macos.set_launch_at_login(True, "/src")
    saved = plistlib.loads(macos.launch_agent_path().read_bytes())
    assert saved["ProgramArguments"][-3:] == ["-m", "claude_dictate", "--background"]  # not packaged here
    assert saved["WorkingDirectory"] == "/src" and macos.is_launch_at_login()
    macos.set_launch_at_login(False)
    assert not macos.is_launch_at_login()


@posix_only
def test_launch_command_for_the_packaged_app(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", "/Applications/Claude Dictate.app/Contents/MacOS/Claude Dictate")
    monkeypatch.setattr(macos.Path, "resolve", lambda self: self)
    assert macos.launch_command() == ["/usr/bin/open", "-g", "-a", "/Applications/Claude Dictate.app",
                                      "--args", "--background"]


def test_other_instances_from_ps():
    ps = """  101 /usr/bin/python3 -m claude_dictate --background
  202 /Applications/Claude Dictate.app/Contents/MacOS/Claude Dictate
  303 /usr/bin/vim notes.txt
  404 /usr/bin/python3 -m claude_dictate
"""
    assert macos.other_instances(ps, keep={404}) == [101, 202]


def test_context_helpers_are_noops_off_mac(monkeypatch):
    from claude_dictate import context

    monkeypatch.setattr(sys, "platform", "linux")
    assert context.focus_token() is None
    context.refocus(123)  # nothing to do, no error


def test_data_dir_on_mac(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDE_DICTATE_HOME", raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(config_mod.Path, "home", lambda: tmp_path)
    assert config_mod.data_dir() == tmp_path / "Library" / "Application Support" / "ClaudeDictate"
