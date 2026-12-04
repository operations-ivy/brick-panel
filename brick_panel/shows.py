"""The office lamp's light shows: what the lamp should look like at a moment.

Pure (tested on the laptop): each show is a function of the time and a
context (ALERTS' condition, the weather's condition) that returns a Frame.
lamp.py sends the frames to the bulb over Bluetooth, a few a second (a Hue
bulb takes a write in 100-200 ms), and only the parts that changed.

The user's shows (2026-12-04): Neon breathe, Rainbow drift, Storm, blue radar
ping, and Red alert, which isn't a show you pick but an alarm you arm: while
it's armed and ALERTS is RED, the lamp pulses red over anything else.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

ALERT = "red_alert"
LABELS = {
    "breathe": "NEON BREATHE",
    "rainbow": "RAINBOW DRIFT",
    "storm": "STORM",
    "radar": "RADAR PING",
    ALERT: "RED ALERT",
}

MIN_BRI, MAX_BRI = 1, 254  # the bulb's brightness range
STORMY = ("RAIN", "STORM", "THUNDER", "SHOWER", "DRIZZLE", "SNOW", "SLEET", "HAIL")


@dataclass(frozen=True)
class Frame:
    bri: int  # 1-254
    xy: tuple[float, float]  # CIE xy colour


def rgb_xy(r: int, g: int, b: int) -> tuple[float, float]:
    """An sRGB colour (0-255) as CIE xy, which is what the bulb takes."""

    def linear(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    rl, gl, bl = linear(r), linear(g), linear(b)
    x = 0.4124 * rl + 0.3576 * gl + 0.1805 * bl
    y = 0.2126 * rl + 0.7152 * gl + 0.0722 * bl
    z = 0.0193 * rl + 0.1192 * gl + 0.9505 * bl
    total = x + y + z
    return (0.3127, 0.3290) if total == 0 else (round(x / total, 4), round(y / total, 4))


def hue_rgb(h: float) -> tuple[int, int, int]:
    """A fully saturated colour at hue h (0-1, round the wheel)."""
    h = (h % 1.0) * 6
    i, f = int(h), h - int(h)
    up, down = round(255 * f), round(255 * (1 - f))
    return [(255, up, 0), (down, 255, 0), (0, 255, up), (0, down, 255), (up, 0, 255), (255, 0, down)][i % 6]


def bri(level: float) -> int:
    """0-1 as the bulb's brightness."""
    return max(MIN_BRI, min(MAX_BRI, round(MIN_BRI + level * (MAX_BRI - MIN_BRI))))


def wave(t: float, period: float) -> float:
    """0 -> 1 -> 0 over each period, smoothly (0 at t = 0)."""
    return 0.5 - 0.5 * math.cos(2 * math.pi * t / period)


def noise(n: int, seed: int = 0) -> float:
    """A repeatable 0-1 number for an integer (lightning's dice)."""
    x = (n * 2654435761 + seed * 40503) & 0xFFFFFFFF
    x ^= x >> 15
    x = (x * 2246822519) & 0xFFFFFFFF
    x ^= x >> 13
    return x / 0xFFFFFFFF


# The Retro CRT colours (docs/theme.md in homelab-context): phosphor green, amber, magenta.
NEON = (rgb_xy(0, 255, 65), rgb_xy(255, 179, 0), rgb_xy(255, 0, 170))
BREATH_S = 4.0


def breathe(t: float, ctx: dict) -> Frame:
    """A slow breath, the next neon colour each time it goes dark."""
    n = int(t // BREATH_S)
    return Frame(bri(0.08 + 0.92 * wave(t, BREATH_S)), NEON[n % len(NEON)])


RAINBOW_LAP_S = 90.0


def rainbow(t: float, ctx: dict) -> Frame:
    """Once round the colour wheel every 90 s, steady and bright."""
    return Frame(bri(0.8), rgb_xy(*hue_rgb(t / RAINBOW_LAP_S)))


STORM_SKY = rgb_xy(20, 40, 255)
STORM_FLASH = rgb_xy(200, 215, 255)
STORM_SLOT_S = 0.5
FLASH_S = 0.35  # long enough that a frame or two catch it


def stormy(ctx: dict) -> bool:
    weather = str(ctx.get("weather") or "").upper()
    return any(word in weather for word in STORMY)


def storm(t: float, ctx: dict) -> Frame:
    """A dark blue sky that rolls slowly, and lightning: now and then on a dry
    day, often when the real weather is wet. Some strikes flicker twice."""
    chance = 0.12 if stormy(ctx) else 0.03
    slot = int(t // STORM_SLOT_S)
    into = t - slot * STORM_SLOT_S
    if noise(slot) < chance:
        second = noise(slot, 1) < 0.5
        if into < FLASH_S or (second and FLASH_S + 0.05 <= into < STORM_SLOT_S):
            return Frame(MAX_BRI, STORM_FLASH)
    return Frame(bri(0.06 + 0.06 * wave(t, 11.0)), STORM_SKY)


RADAR = rgb_xy(0, 140, 255)
PING_S = 3.0


def radar(t: float, ctx: dict) -> Frame:
    """A sonar ping every 3 s: a bright blue flash that fades, and a fainter
    echo after it."""
    phase = t % PING_S
    level = math.exp(-phase / 0.5)
    if phase >= 1.2:
        level = max(level, 0.35 * math.exp(-(phase - 1.2) / 0.4))
    return Frame(bri(0.03 + 0.97 * level), RADAR)


RED = rgb_xy(255, 0, 0)


def red_alert(t: float, ctx: dict) -> Frame:
    """A hard red pulse, like a ship's alarm."""
    return Frame(bri(0.1 + 0.9 * wave(t, 1.6)), RED)


FRAMES = {"breathe": breathe, "rainbow": rainbow, "storm": storm, "radar": radar, ALERT: red_alert}
SHOWS = tuple(name for name in FRAMES if name != ALERT)  # the ones to pick; Red alert is armed instead


def playing(show: str, red_alert_armed: bool, ctx: dict) -> str | None:
    """What drives the lamp now: Red alert while it's armed and ALERTS is RED,
    else the show picked, else nothing (the lamp is an ordinary lamp)."""
    if red_alert_armed and ctx.get("condition") == "RED":
        return ALERT
    return show if show in SHOWS else None


def frame(name: str, t: float, ctx: dict) -> Frame:
    return FRAMES[name](t, ctx)


# ---- The lamp's colour on the page (LAMP's swatch) ----


def xy_hex(xy: tuple[float, float]) -> str:
    """A CIE xy colour as the brightest sRGB "#rrggbb" of it (rgb_xy's inverse,
    brightness left out: the swatch shows that apart)."""
    x, y = xy
    if y <= 0:
        return "#ffffff"
    big_x, big_z = x / y, (1 - x - y) / y
    linear = (
        3.2406 * big_x - 1.5372 - 0.4986 * big_z,
        -0.9689 * big_x + 1.8758 + 0.0415 * big_z,
        0.0557 * big_x - 0.2040 + 1.0570 * big_z,
    )
    linear = tuple(max(0.0, c) for c in linear)
    top = max(linear) or 1.0

    def gamma(c: float) -> int:
        c /= top
        c = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
        return round(255 * min(1.0, c))

    return "#" + "".join(f"{gamma(c):02x}" for c in linear)


def mireds_hex(mireds: int) -> str:
    """A white (mireds) as "#rrggbb": warm amber at 500 (2000 K), near white at
    153 (6500 K). Tanner Helland's fit of the black body, in sRGB."""
    k = 10_000 / max(1, mireds)  # kelvin / 100: the fit's unit
    if k <= 66:
        r, g = 255.0, 99.4708025861 * math.log(k) - 161.1195681661
        b = 0.0 if k <= 19 else 138.5177312231 * math.log(k - 10) - 305.0447927307
    else:
        r = 329.698727446 * (k - 60) ** -0.1332047592
        g = 288.1221695283 * (k - 60) ** -0.0755148492
        b = 255.0
    return "#" + "".join(f"{round(max(0.0, min(255.0, c))):02x}" for c in (r, g, b))
