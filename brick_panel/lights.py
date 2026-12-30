"""LIGHTS: every bulb on the Hue Bridge, as Home Assistant's sensor.hue_bulbs
lists them (home-assistant's k8s_config/ha/lights.yaml). The list is the
Bridge's, never this panel's: a new bulb shows up by itself.

A bulb is on, off, by_hand (the Bridge can't reach it: someone switched it off
at the wall) or unknown (the Bridge itself is gone). Only the first two take
commands, and a command names exactly one bulb, never a room."""

from __future__ import annotations

from collections.abc import Iterator
from typing import NamedTuple

REACHABLE = ("on", "off")


class Look(NamedTuple):
    """What a tap sets a bulb to. The Presto's scenes are the same."""

    label: str
    data: dict  # for light.turn_on
    colour: str  # its key's, on the page


LOOKS = {
    "bright": Look("BRIGHT", {"brightness_pct": 100, "color_temp_kelvin": 4000}, "#ffe4be"),
    "relax": Look("RELAX", {"brightness_pct": 55, "color_temp_kelvin": 2700}, "#ff963c"),
    "hax": Look("HAX", {"brightness_pct": 70, "rgb_color": [0, 255, 65]}, "#00ff41"),
    "night": Look("NIGHT", {"brightness_pct": 5, "color_temp_kelvin": 2000}, "#ff5000"),
}


def colour(rgb: object) -> str | None:
    """[r, g, b] as "#rrggbb"; None unless it's three channels."""
    if not isinstance(rgb, list | tuple) or len(rgb) != 3:
        return None
    return "#" + "".join(f"{max(0, min(255, int(channel))):02x}" for channel in rgb)


def bulbs(attrs: dict) -> Iterator[dict]:
    """The sensor's bulbs, as the page shows them."""
    for bulb in attrs.get("bulbs") or []:
        yield {
            "id": bulb["id"],
            "name": bulb["name"],
            "room": bulb.get("room") or "",
            "state": bulb["state"],
            "level": bulb.get("level"),
            "colour": colour(bulb.get("rgb")),
        }


def view(attrs: dict) -> dict:
    """What LIGHTS shows. No attributes: Home Assistant has no such sensor (yet)."""
    return {
        "available": bool(attrs),
        "bridge": bool(attrs.get("bridge")),
        "bulbs": list(bulbs(attrs)),
        "looks": [{"id": key, "label": look.label, "colour": look.colour} for key, look in LOOKS.items()],
    }


def command(attrs: dict, bulb_id: object, on: object, level: object = None, look: object = None) -> tuple[str, dict]:
    """The light service and its data for one bulb; ValueError says why not."""
    bulb = next((bulb for bulb in bulbs(attrs) if bulb["id"] == bulb_id), None)
    if bulb is None:
        raise ValueError("not a bulb on the bridge")
    if bulb["state"] not in REACHABLE:
        raise ValueError("off at the switch" if bulb["state"] == "by_hand" else "bridge offline")
    if not isinstance(on, bool):
        raise ValueError("on must be true or false")
    if not on:
        return "turn_off", {"entity_id": bulb["id"]}
    data = {"entity_id": bulb["id"]}
    if look is not None:
        if not isinstance(look, str) or look not in LOOKS:
            raise ValueError("not one of the looks")
        return "turn_on", data | LOOKS[look].data
    if level is not None:
        if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 100:
            raise ValueError("level is 1-100")
        data["brightness_pct"] = level
    return "turn_on", data
