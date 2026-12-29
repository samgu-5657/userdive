"""Smooth shapes and icons for the home window and the ball, drawn with Pillow at four times the size and scaled down."""
from __future__ import annotations

from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

FINE = 4
INK, SOFT, LINE, PAPER, GROUND = "#1b2430", "#667085", "#dfe3ea", "#ffffff", "#f3f5f8"
ACCENT, ACCENT_SOFT, GREEN, BLUE, ORANGE, RED, GREY = "#1f7a5c", "#e4f2ec", "#1f8a5b", "#2f6fdb", "#c4690c", "#c0392b", "#5b6675"


@lru_cache(maxsize=256)
def rounded(w: int, h: int, radius: int, fill: str, line: str = "", ground: str = GROUND, width: int = 1) -> Image.Image:
    img = Image.new("RGB", (w * FINE, h * FINE), ground)
    ImageDraw.Draw(img).rounded_rectangle((0, 0, w * FINE - 1, h * FINE - 1), radius * FINE, fill=fill, outline=line or None, width=width * FINE)
    return img.resize((w, h), Image.LANCZOS)


def icon(draw: ImageDraw.ImageDraw, name: str, cx: float, cy: float, size: float, colour: str, ground: str = "") -> None:
    """Centred at cx, cy; size is about the height. ground: colour behind it, for cut-outs."""
    u, wide = size / 24, max(1, round(size / 24 * 2.2))
    box = lambda x0, y0, x1, y1: (cx + x0 * u, cy + y0 * u, cx + x1 * u, cy + y1 * u)  # noqa: E731
    line = lambda *pts: draw.line([(cx + x * u, cy + y * u) for x, y in pts], fill=colour, width=wide, joint="curve")  # noqa: E731
    if name in ("mic", "mic-off"):
        draw.rounded_rectangle(box(-4, -11, 4, 3), 4 * u, fill=colour)
        draw.arc(box(-7.5, -7, 7.5, 8), 0, 180, fill=colour, width=wide)
        line((0, 7.5), (0, 11))
        line((-4, 11), (4, 11))
        if name == "mic-off":
            if ground:
                draw.line([(cx - 11 * u, cy - 9 * u), (cx + 9 * u, cy + 11 * u)], fill=ground, width=wide * 2)
            line((-10, -10), (10, 10))
    elif name == "pause":
        draw.rounded_rectangle(box(-7, -9, -2, 9), 1.5 * u, fill=colour)
        draw.rounded_rectangle(box(2, -9, 7, 9), 1.5 * u, fill=colour)
    elif name == "play":
        draw.polygon([(cx - 6 * u, cy - 9 * u), (cx + 10 * u, cy), (cx - 6 * u, cy + 9 * u)], fill=colour)
    elif name == "home":
        draw.polygon([(cx - 11 * u, cy), (cx, cy - 10 * u), (cx + 11 * u, cy)], fill=colour)
        draw.rectangle(box(-7.5, -1, 7.5, 10), fill=colour)
        if ground:
            draw.rectangle(box(-2.3, 3, 2.3, 10), fill=ground)
    elif name == "keys":
        draw.rounded_rectangle(box(-12, -8, 12, 8), 2.5 * u, outline=colour, width=wide)
        for x in (-7.5, -2.5, 2.5, 7.5):
            draw.ellipse(box(x - 1.2, -4.2, x + 1.2, -1.8), fill=colour)
        line((-6, 3.5), (6, 3.5))
    elif name == "eye":
        draw.polygon([(cx + x * u, cy + y * u) for x, y in _lens()], outline=colour, width=wide)
        draw.ellipse(box(-3.6, -3.6, 3.6, 3.6), fill=colour)


def _lens():
    from math import cos, pi
    top = [(x, -7 * cos(x / 12 * pi / 2)) for x in range(-12, 13)]
    return top + [(x, -y) for x, y in reversed(top)]


@lru_cache(maxsize=64)
def picture(name: str, size: int, colour: str, ground: str) -> Image.Image:
    img = Image.new("RGB", (size * FINE, size * FINE), ground)
    icon(ImageDraw.Draw(img), name, size * FINE / 2, size * FINE / 2, size * FINE * 0.8, colour, ground)
    return img.resize((size, size), Image.LANCZOS)


# state of the session -> colour of the ball, icon
LOOKS = {"off": (GREY, "mic-off"), "listening": (GREEN, "mic"), "thinking": (BLUE, "mic"), "acting": (BLUE, "mic"),
         "paused": (ORANGE, "mic"), "halted": (RED, "mic"), "ask": (ORANGE, "mic"), "gone": (RED, "mic-off")}


@lru_cache(maxsize=128)
def ball(size: int, state: str, mic: bool, extras: bool, go_on: bool, left: bool, hover: str = "", ring: int = 0) -> Image.Image:
    """The ball with its two small buttons, on nothing (RGBA). Where they are is told by places().
    ring: 0 to 4, how loud it is at the microphone."""
    w, h = ball_window(size)
    img = Image.new("RGBA", (w * FINE, h * FINE), (0, 0, 0, 0))
    spots = places(size, left)
    colour, name = LOOKS[state]
    name = "mic" if mic else "mic-off"
    shown = [("mic", colour)] + ([("task", ORANGE if go_on else INK), ("home", INK)] if extras else [])
    shade = Image.new("RGBA", img.size, (0, 0, 0, 0))
    for what, _ in shown:
        x, y, r = (v * FINE for v in spots[what])
        ImageDraw.Draw(shade).ellipse((x - r, y - r + 2 * FINE, x + r, y + r + 2 * FINE), fill=(10, 18, 30, 105))
    img.alpha_composite(shade.filter(ImageFilter.GaussianBlur(3 * FINE)))
    if ring and mic:
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        x, y, r = (v * FINE for v in spots["mic"])
        r += (1 + ring * 1.6) * FINE
        ImageDraw.Draw(glow).ellipse((x - r, y - r, x + r, y + r), fill="#7be3b1")
        img.alpha_composite(glow)
    d = ImageDraw.Draw(img)
    for what, fill in shown:
        x, y, r = (v * FINE for v in spots[what])
        if what == hover:
            r += FINE
        d.ellipse((x - r, y - r, x + r, y + r), fill="#ffffff")
        r -= max(2, size // 26) * FINE
        d.ellipse((x - r, y - r, x + r, y + r), fill=fill)
        icon(d, {"mic": name, "task": "play" if go_on else "pause", "home": "home"}[what], x, y, r * (1.05 if what == "mic" else 1.0), "#ffffff", fill)
    return img.resize((w, h), Image.LANCZOS)


def ball_window(size: int) -> tuple[int, int]:
    return round(size * 1.72) + 16, size + 16


def places(size: int, left: bool) -> dict[str, tuple[float, float, float]]:
    """Centre and radius of ball and buttons. left: the small buttons are on the left, for a ball at the right edge."""
    w, h = ball_window(size)
    r, small = size / 2, size * 0.225
    x, sx = 8 + r, 8 + size + small * 1.35
    if left:
        x, sx = w - x, w - sx
    return {"mic": (x, h / 2, r), "task": (sx, h / 2 - small * 1.2, small), "home": (sx, h / 2 + small * 1.2, small)}


def hit(size: int, left: bool, x: float, y: float) -> str:
    """Which of the three is at that point of the window; "" for none."""
    for what, (cx, cy, r) in places(size, left).items():
        if (x - cx) ** 2 + (y - cy) ** 2 <= (r + 1) ** 2:
            return what
    return ""
