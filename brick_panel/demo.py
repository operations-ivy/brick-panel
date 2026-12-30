"""Made-up data for trying the page on a laptop: python3 -m brick_panel --demo."""

from __future__ import annotations

import base64
import math
import tempfile
import time
from collections.abc import Callable
from datetime import datetime
from datetime import timedelta
from pathlib import Path
from typing import NamedTuple

from . import calendar as cal
from .feeds import DemoFeed


class DemoWeather:
    point = (0.0, 0.0)
    source = "demo"
    error = ""

    def __init__(self) -> None:
        self.updated = time.time()

    def current(self) -> dict:
        return {
            "temperature": 58.6,
            "condition": "LIGHT RAIN",
            "humidity": 87,
            "wind_mph": 9,
            "wind_from": "SW",
            "time": None,
        }

    def periods(self) -> list[dict]:
        return [
            {"name": "TONIGHT", "temperature": 49, "forecast": "RAIN SHOWERS LIKELY", "rain": 70, "day": False},
            {"name": "MONDAY", "temperature": 61, "forecast": "PARTLY SUNNY", "rain": 20, "day": True},
            {"name": "MONDAY NIGHT", "temperature": 44, "forecast": "MOSTLY CLEAR", "rain": None, "day": False},
            {"name": "TUESDAY", "temperature": 57, "forecast": "SUNNY", "rain": None, "day": True},
            {"name": "TUESDAY NIGHT", "temperature": 41, "forecast": "PARTLY CLOUDY", "rain": 10, "day": False},
            {"name": "WEDNESDAY", "temperature": 52, "forecast": "CHANCE THUNDERSTORMS", "rain": 40, "day": True},
        ]

    def alerts(self) -> list:
        return []

    def age(self) -> float:
        return time.time() - self.updated

    def start(self) -> None:
        pass


def demo_feeds() -> dict[str, DemoFeed]:
    """A homelab with something to show on ALERTS: one firing alert,
    overwatch learning."""
    now = time.time()
    prometheus = {
        "data": {
            "alerts": [
                {
                    "state": "firing",
                    "activeAt": "2026-11-22T20:01:00Z",
                    "labels": {"alertname": "TargetDown", "severity": "warning", "job": "lcars"},
                },
                {"state": "firing", "labels": {"alertname": "Watchdog", "severity": "none"}},
            ]
        }
    }
    overwatch = {
        "feeds": [
            {
                "name": "scanner",
                "error": "",
                "state": {
                    "panel": {"headline": {"word": "all clear", "line": "8 devices, all known", "severity": 0}},
                    "alerts": [{"kind": "tracker", "label": "AirTag", "detail": "seen twice", "at": now - 900}],
                },
            },
            {
                "name": "wifi",
                "error": "",
                "state": {
                    "panel": {"headline": {"word": "learning", "line": "day 3 of 7", "severity": 1}},
                    "alerts": [],
                },
            },
        ]
    }
    return {"prometheus": DemoFeed(prometheus), "overwatch": DemoFeed(overwatch), "photos": DemoFeed(demo_photos(now))}


def _sunset(w: int, h: int, top: str, bottom: str) -> str:
    """A made-up photo (a sky, a sun, hills), as an SVG data URL: the demo
    needs no network."""
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        f'<defs><linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/>'
        f'<stop offset="1" stop-color="{bottom}"/></linearGradient></defs>'
        f'<rect width="{w}" height="{h}" fill="url(#s)"/>'
        f'<circle cx="{w * 0.62:.0f}" cy="{h * 0.58:.0f}" r="{min(w, h) * 0.16:.0f}" fill="#ffd27a"/>'
        f'<path d="M0 {h * 0.7:.0f} Q{w * 0.3:.0f} {h * 0.55:.0f} {w * 0.55:.0f} {h * 0.72:.0f} T{w} {h * 0.66:.0f}'
        f'V{h}H0Z" fill="#1b1030"/></svg>'
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def demo_photos(now: float) -> dict:
    """The Presto's manifest with three photos: landscape, portrait, a square
    one from before the copies had dates."""
    shapes = [
        (440, 330, "#ff6fb5", "#3a1a6e", "2019-07-04"),
        (440, 587, "#40c8ff", "#162a5c", "2023-12-24"),
        (440, 440, "#ffb347", "#5a1d3a", None),
    ]
    return {
        "version": 1,
        "photos": [
            {
                "id": f"demo{i}",
                "added": now - timedelta(days=30 - i).total_seconds(),
                "taken": taken,
                "panel_w": w,
                "panel_h": h,
                "panel": _sunset(w, h, top, bottom),
            }
            for i, (w, h, top, bottom, taken) in enumerate(shapes)
        ],
    }


def demo_settings(settings: dict, night: bool = False) -> dict:
    """The settings --demo needs: a code (1982) and a calendar,
    unless the settings have their own; never dark, unless night (then always);
    sound choices kept in a temporary file, and no quiet hours."""
    settings["climate"]["pin"] = settings["climate"]["pin"] or "1982"
    settings["calendar"]["entities"] = settings["calendar"]["entities"] or ["calendar.demo"]
    settings["night"]["window"] = "00:00-23:59" if night else ""
    settings["sound"]["file"] = str(Path(tempfile.gettempdir()) / "brick-panel-demo-sound.yaml")
    settings["sound"]["quiet_hours"] = ""
    settings["guest"]["file"] = str(Path(tempfile.gettempdir()) / "brick-panel-demo-guest.yaml")
    return settings


def demo_events(now: datetime) -> list[dict]:
    """A month with something on most screens' worth of days: one starting
    soon, one running, one over, an all-day, a trip over three days."""
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def timed(start: datetime, minutes: int, summary: str, **more: str) -> dict:
        end = start + timedelta(minutes=minutes)
        return {
            "summary": summary,
            "start": {"dateTime": start.isoformat()},
            "end": {"dateTime": end.isoformat()},
            **more,
        }

    def at(days: int, hour: float, minutes: int, summary: str, **more: str) -> dict:
        return timed(day + timedelta(days=days, hours=hour), minutes, summary, **more)

    def all_day(days: int, length: int, summary: str) -> dict:
        start = (day + timedelta(days=days)).date()
        return {
            "summary": summary,
            "start": {"date": start.isoformat()},
            "end": {"date": (start + timedelta(days=length)).isoformat()},
        }

    soon = now + timedelta(minutes=12)
    raw = [
        all_day(0, 1, "Recycling out"),
        at(0, 7.5, 30, "Coffee with the neighbours"),
        timed(
            soon,
            45,
            "Dentist",
            location="Suite 200, the clinic on the corner",
            description="<p>Bring the insurance card.</p><p>Cleaning and X-rays.</p>",
        ),
        at(0, 19, 120, "Movie night"),
        at(1, 9, 60, "Plumber visit", description="Kitchen sink, back left."),
        at(1, 18.5, 90, "Climbing gym"),
        all_day(3, 3, "Trip to the coast"),
        at(5, 12, 60, "Lunch with Sam"),
        at(8, 10, 30, "Car service"),
        at(8, 15, 60, "Haircut"),
        at(8, 17, 60, "Book club"),
        at(8, 20, 60, "Call home"),
        at(12, 14, 60, "Vet: annual checkup"),
        at(17, 8, 600, "Work offsite"),
        at(23, 19, 180, "Concert"),
        at(-2, 10, 60, "Farmers market"),
    ]
    return [e for e in (cal.parse(r, "calendar.demo", now.tzinfo) for r in raw) if e]


DEMO_ITEMS = [
    "Milk",
    "Eggs",
    "Coffee beans",
    "Dish soap",
    "Bananas",
    "Tortillas",
    "Olive oil",
    "AA batteries",
    "Cat food",
    "Lemons",
    "Sourdough",
    "Paper towels",
    "Greek yogurt",
    "Spinach",
]


def demo_bulbs() -> list[dict]:
    """sensor.hue_bulbs' list: two on, one off, two switched off by hand."""
    rows = [
        ("den", "Den", "Den", "on", 80, [0, 255, 65]),
        ("den_2", "Den 2", "Den", "on", 35, [255, 167, 87]),
        ("garage", "Garage", "Garage", "off", None, None),
        ("hall", "Hall", "Hall", "by_hand", None, None),
        ("studio", "Studio", "Studio", "by_hand", None, None),
    ]
    keys = ("name", "room", "state", "level", "rgb")
    return [{"id": f"light.{slug}", **dict(zip(keys, row, strict=True))} for slug, *row in rows]


class DemoRoom:
    """The bedroom, made up."""

    temperature, humidity, pressure = 71.4, 41.0, 1016.2

    def fresh(self) -> bool:
        return True

    def document(self) -> dict:
        return {
            "up": True,
            "temperature_f": self.temperature,
            "humidity": self.humidity,
            "pressure_hpa": self.pressure,
        }

    def start(self) -> None:
        pass


class DemoHomeAssistant:
    """Home Assistant, made up, that does what it's told: a heating
    thermostat and its guardrails."""

    connected, error, unit = True, "", "°F"

    def __init__(self, settings: dict) -> None:
        c = settings["climate"]
        self.thermostat = c["thermostat"]
        self.lights_entity = settings["lights"]["entity"]
        self.states = {
            self.thermostat: {
                "state": "heat",
                "attributes": {
                    "temperature": 70,
                    "target_temp_low": None,
                    "target_temp_high": None,
                    "current_temperature": 68.5,
                    "hvac_action": "heating",
                    "hvac_modes": ["heat", "cool", "heat_cool", "off"],
                },
            },
            c["lock_entity"]: {"state": "normal", "attributes": {}},
            c["setpoint_min_entity"]: {"state": "64", "attributes": {}},
            c["setpoint_max_entity"]: {"state": "76", "attributes": {}},
            self.lights_entity: {"state": "2", "attributes": {"bridge": True, "bulbs": demo_bulbs()}},
        }
        self._events = demo_events(self.now())
        self._items = [
            {"uid": f"item-{i}", "summary": name, "status": "completed" if i in (2, 6) else "needs_action"}
            for i, name in enumerate(DEMO_ITEMS)
        ]

    def now(self) -> datetime:
        return datetime.now().astimezone()

    def events(self) -> list[dict]:
        return list(self._events)

    def events_age(self) -> float:
        return 0.0

    def items(self) -> list[dict]:
        return [dict(i) for i in self._items]

    def set_item_status(self, uid: str, status: str) -> None:
        for item in self._items:
            if item["uid"] == uid:
                item["status"] = status

    def state(self, entity_id: str) -> dict | None:
        return self.states.get(entity_id)

    def attrs(self, entity_id: str) -> dict:
        return dict((self.states.get(entity_id) or {}).get("attributes") or {})

    def value(self, entity_id: str, default: str | None = None) -> str | None:
        return (self.states.get(entity_id) or {}).get("state", default)

    def number(self, entity_id: str, default: float) -> float:
        try:
            return float(self.value(entity_id))
        except (TypeError, ValueError):
            return default

    def call(self, domain: str, service: str, **data: object) -> None:
        if domain == "todo":
            self.set_item_status(data["item"], data["status"])
            return
        entity = data.pop("entity_id")
        if domain == "light":
            self._light(entity, service == "turn_on", data)
            return
        s = self.states[entity]
        attrs = s["attributes"]
        if service == "set_temperature":
            attrs.update(data)
        elif service == "set_hvac_mode":
            mode = data["hvac_mode"]
            s["state"] = mode
            auto = mode == "heat_cool"
            attrs.update(
                temperature=None if auto or mode == "off" else 70,
                target_temp_low=67 if auto else None,
                target_temp_high=74 if auto else None,
                hvac_action={"heat": "heating", "cool": "idle", "heat_cool": "idle"}.get(mode, "off"),
            )

    def _light(self, entity: str, on: bool, data: dict) -> None:
        """Home Assistant builds a new list for every change; so does this."""
        attrs = self.states[self.lights_entity]["attributes"]
        change = {"state": "on" if on else "off", "level": None, "rgb": None}
        if on:
            warm = [255, 167, 87] if data.get("color_temp_kelvin", 0) < 3500 else [255, 228, 190]
            change |= {"level": data.get("brightness_pct", 80), "rgb": data.get("rgb_color", warm)}
        attrs["bulbs"] = [bulb | change if bulb["id"] == entity else bulb for bulb in attrs["bulbs"]]

    def start(self) -> None:
        pass


class Flight(NamedTuple):
    """A made-up plane: where it is at t = 0 (nm east and north of the house)
    and how it flies."""

    call: str
    kind: str
    alt: int
    kt: int
    track: int
    x0: float
    y0: float
    emergency: str | None = None
    military: bool = False


class DemoRadar:
    """A made-up sky: planes on straight lines across the scope, one squawking
    7700 and one military, moving with the clock (no network)."""

    FLIGHTS = (
        Flight("DAL2404", "B739", 15650, 352, 238, 14.0, 9.0),
        Flight("SWA1187", "B38M", 31000, 448, 75, -18.0, -4.0),
        Flight("N172SP", "C172", 2500, 105, 310, 3.0, -2.5),
        Flight("UAL88", "B77W", 37000, 489, 120, -6.0, 15.0),
        Flight("RCH455", "C17", 24000, 410, 20, 4.0, -19.0, military=True),
        Flight("AAL1966", "A321", 8200, 260, 200, 9.0, 6.0, emergency="EMERGENCY"),
    )
    LOOP_S = 600  # the sky repeats every 10 minutes

    def __init__(self, radius_nm: int = 25, clock: Callable[[], float] = time.time) -> None:
        self.radius_nm = radius_nm
        self.clock = clock

    def _wrap(self, v: float) -> float:
        """Off one edge of the square, back on at the other."""
        return (v + self.radius_nm) % (2 * self.radius_nm) - self.radius_nm

    def _position(self, f: Flight, hours: float) -> tuple[float, float]:
        rad = math.radians(f.track)
        return self._wrap(f.x0 + math.sin(rad) * f.kt * hours), self._wrap(f.y0 + math.cos(rad) * f.kt * hours)

    def view(self) -> dict:
        hours = self.clock() % self.LOOP_S / 3600
        out = []
        for f in self.FLIGHTS:
            x, y = self._position(f, hours)
            dst = math.hypot(x, y)
            if dst > self.radius_nm:
                continue  # in the square's corners: off the round scope
            out.append(
                {
                    "id": f.call.lower(),
                    "call": f.call,
                    "type": f.kind,
                    "alt": f.alt,
                    "kt": f.kt,
                    "track": f.track,
                    "dst": round(dst, 1),
                    "dir": round(math.degrees(math.atan2(x, y)) % 360, 1),
                    "climb": None,
                    "emergency": f.emergency,
                    "military": f.military,
                }
            )
        out.sort(key=lambda p: p["dst"])
        return {"available": True, "radius_nm": self.radius_nm, "planes": out, "age": 2.0, "error": ""}
