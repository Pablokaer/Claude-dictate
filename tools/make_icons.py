"""Render the Claude Dictate icons (build-time only; needs `pip install cairocffi pillow`).

Writes to claude_dictate/assets/:
  claude-dictate.ico            app icon (16-256 px, each size drawn separately)
  icon-256.png, icon-32.png     window / sidebar icons
  tray-<state>.png              32 px tray icons for idle / recording / processing / loading
  ../../installer/wizard.bmp    side image of the Setup wizard
  ../../packaging/macos/claude-dictate.icns   macOS app icon (16-1024 px, Big Sur grid)
and copies the .ico to installer/ for the Setup program.
"""

from __future__ import annotations

import io
import math
import shutil
from pathlib import Path

import cairocffi as cairo
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "claude_dictate" / "assets"

PALETTES = {
    "brand": ("#F09A76", "#C85E3A"),
    "idle": ("#F09A76", "#C85E3A"),
    "recording": ("#F2615E", "#B4232A"),
    "processing": ("#F7B544", "#C97A06"),
    "loading": ("#8C97AA", "#525C6E"),
}


def _rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _squircle(ctx, x, y, w, h, r):
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    ctx.close_path()


def render(size: int, palette: str = "brand") -> Image.Image:
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    ctx = cairo.Context(surface)
    ctx.scale(size, size)
    small = size <= 24
    tiny = size <= 16

    # background tile with a diagonal gradient and a soft top highlight
    inset = 0.02 if small else 0.04
    _squircle(ctx, inset, inset, 1 - 2 * inset, 1 - 2 * inset, 0.22)
    top, bottom = PALETTES[palette]
    grad = cairo.LinearGradient(0.1, 0.0, 0.9, 1.0)
    grad.add_color_stop_rgb(0, *_rgb(top))
    grad.add_color_stop_rgb(1, *_rgb(bottom))
    ctx.set_source(grad)
    ctx.fill_preserve()
    if not small:
        shine = cairo.LinearGradient(0, 0, 0, 0.55)
        shine.add_color_stop_rgba(0, 1, 1, 1, 0.16)
        shine.add_color_stop_rgba(1, 1, 1, 1, 0.0)
        ctx.set_source(shine)
        ctx.fill()
    else:
        ctx.new_path()

    ctx.set_source_rgb(1, 1, 1)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)

    # microphone capsule
    cw = 0.30 if tiny else (0.27 if small else 0.22)
    cx, ctop, cbot = 0.5, 0.17 if small else 0.19, 0.55 if small else 0.56
    _squircle(ctx, cx - cw / 2, ctop, cw, cbot - ctop, cw / 2)
    ctx.fill()
    if not small:  # grille lines in the capsule, cut out of the white
        ctx.set_source(grad)
        ctx.set_line_width(0.022)
        for yy in (0.30, 0.37, 0.44):
            ctx.move_to(cx - cw / 2 + 0.065, yy)
            ctx.line_to(cx + cw / 2 - 0.065, yy)
            ctx.stroke()
        ctx.set_source_rgb(1, 1, 1)

    # holder (U), stem and base
    lw = 0.085 if tiny else (0.075 if small else 0.055)
    ctx.set_line_width(lw)
    hr = 0.215 if small else 0.2
    hy = 0.46
    ctx.move_to(cx - hr, hy - 0.07)
    ctx.line_to(cx - hr, hy)
    ctx.arc_negative(cx, hy, hr, math.pi, 0)
    ctx.line_to(cx + hr, hy - 0.07)
    ctx.stroke()
    ctx.move_to(cx, hy + hr)
    ctx.line_to(cx, 0.79)
    ctx.stroke()
    ctx.move_to(cx - 0.12, 0.80)
    ctx.line_to(cx + 0.12, 0.80)
    ctx.stroke()

    # sound waves (only where there is room to see them)
    if size >= 40:
        ctx.set_line_width(0.042)
        for radius, alpha in ((0.33, 0.75), (0.41, 0.42)):
            ctx.set_source_rgba(1, 1, 1, alpha)
            for start, end in ((-0.55, 0.55), (math.pi - 0.55, math.pi + 0.55)):
                ctx.new_path()
                ctx.arc(cx, 0.37, radius, start, end)
                ctx.stroke()

    buf = io.BytesIO()
    surface.write_to_png(buf)
    buf.seek(0)
    return Image.open(buf).convert("RGBA")


def mac_frame(size: int) -> Image.Image:
    """macOS icon grid: the shape takes ~80% of the canvas, centred, with a soft shadow."""
    from PIL import ImageFilter

    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    inner = max(8, round(size * 824 / 1024))
    art = render(inner)
    off = (size - inner) // 2
    if size >= 64:
        shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        alpha = art.split()[-1].point(lambda a: a * 0.35)
        shadow.paste((0, 0, 0, 255), (off, off + round(size * 0.012)), alpha)
        canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(size * 0.012)))
    canvas.alpha_composite(art, (off, off))
    return canvas


def write_icns(path: Path) -> None:
    frames = {s: mac_frame(s) for s in (16, 32, 64, 128, 256, 512, 1024)}
    path.parent.mkdir(parents=True, exist_ok=True)
    frames[1024].save(path, format="ICNS", append_images=[frames[s] for s in (16, 32, 64, 128, 256, 512)])


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
    frames = [render(s) for s in sizes]
    ico = ASSETS / "claude-dictate.ico"
    frames[-1].save(ico, format="ICO", sizes=[(s, s) for s in sizes], append_images=frames[:-1])
    render(256).save(ASSETS / "icon-256.png")
    render(32).save(ASSETS / "icon-32.png")
    for state in ("idle", "recording", "processing", "loading"):
        render(32, state).save(ASSETS / f"tray-{state}.png")
    shutil.copy(ico, ROOT / "installer" / "claude-dictate.ico")

    # Setup wizard side image (164 x 314, 24-bit BMP)
    side = Image.new("RGB", (164, 314), (22, 22, 26))
    big = render(112)
    side.paste(big, (26, 92), big)
    side.save(ROOT / "installer" / "wizard.bmp")
    write_icns(ROOT / "packaging" / "macos" / "claude-dictate.icns")
    print("Icons written to", ASSETS)


if __name__ == "__main__":
    main()
