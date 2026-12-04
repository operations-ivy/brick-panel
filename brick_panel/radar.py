"""RADAR: the planes overhead, from adsb.lol's public ADS-B feed.

adsb.lol answers "what's within R nautical miles of a point" with every
aircraft its receivers hear: callsign, type, altitude, speed, heading, and
its distance and bearing from the point (`dst`, `dir`), which is all the
scope needs. No key; its data is ODbL.

The point is the panel's own (`radar.point`, else `weather.point`): only in
the panel's settings file, and rounded to 2 decimals (about 1 km) before it
leaves the Pi. The feed is asked only while RADAR is open (the page asks
`GET /api/radar` every few seconds then), at most once per `min_seconds`
whoever asks, and its answer kept: nothing polls when nobody's looking.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
from collections.abc import Callable

from .feeds import USER_AGENT
from .metrics import Metrics
from .weather import parse_point

log = logging.getLogger(__name__)

EMERGENCY_SQUAWKS = {"7500": "HIJACK", "7600": "RADIO FAILURE", "7700": "EMERGENCY"}
MILITARY = 1  # adsb.lol's dbFlags bit for a military aircraft
MAX_PLANES = 40  # the nearest; a busy sky round an airport is hundreds
NO_RADAR = {"available": False, "planes": []}  # no url or no point: RADAR says so


def _number(v: object) -> float | None:
    """A JSON number, or None (not True or False, which are ints in Python)."""
    return v if isinstance(v, int | float) and not isinstance(v, bool) else None


def _altitude(alt: object) -> int | str | None:
    """Feet, "GROUND" (adsb.lol's word for a plane on the ground), or None."""
    if alt == "ground":
        return "GROUND"
    feet = _number(alt)
    return None if feet is None else round(feet)


def plane(a: dict) -> dict | None:
    """One aircraft as the scope draws it, or None without a place on it."""
    if a.get("dst") is None or a.get("dir") is None:
        return None
    squawk = str(a.get("squawk") or "")
    emergency = EMERGENCY_SQUAWKS.get(squawk)
    if not emergency and a.get("emergency") not in (None, "", "none"):
        emergency = str(a["emergency"]).upper()
    knots = _number(a.get("gs"))
    return {
        "id": a.get("hex") or "",
        "call": (a.get("flight") or a.get("r") or a.get("hex") or "?").strip().upper(),
        "type": (a.get("t") or "").upper(),
        "alt": _altitude(a.get("alt_baro")),
        "kt": None if knots is None else round(knots),
        "track": a.get("track"),
        "dst": round(float(a["dst"]), 1),
        "dir": round(float(a["dir"]), 1),
        "climb": _number(a.get("baro_rate")),
        "emergency": emergency,
        "military": bool((a.get("dbFlags") or 0) & MILITARY),
    }


def planes(answer: object) -> list[dict]:
    """adsb.lol's answer as the scope's planes, nearest first."""
    aircraft = answer.get("ac") if isinstance(answer, dict) else None
    out = [p for a in aircraft or [] if isinstance(a, dict) and (p := plane(a))]
    return sorted(out, key=lambda p: p["dst"])[:MAX_PLANES]


class Radar:
    """adsb.lol, asked on demand and at most once per min_seconds."""

    def __init__(
        self,
        url: str,
        point: tuple[float, float],
        radius_nm: int,
        metrics: Metrics | None = None,
        min_seconds: float = 10,
        stale_seconds: float = 60,
        opener: Callable = urllib.request.urlopen,
        clock: Callable[[], float] = time.time,
    ) -> None:
        lat, lon = (round(v, 2) for v in point)  # about 1 km: all the scope needs
        self.url = url.format(lat=lat, lon=lon, radius=radius_nm)
        self.radius_nm, self.metrics = radius_nm, metrics
        self.min_seconds, self.stale_seconds = min_seconds, stale_seconds
        self.opener, self.clock = opener, clock
        self._lock = threading.Lock()  # one request at a time; the others get the last answer
        self._asked: float | None = None
        self._planes: list[dict] = []
        self._updated: float | None = None
        self.error = ""

    @classmethod
    def from_settings(cls, settings: dict, metrics: Metrics | None = None) -> Radar | None:
        """None without a url or a point (RADAR then says so)."""
        s = settings["radar"]
        point = parse_point(s.get("point") or settings["weather"].get("point"))
        if not (s.get("url") and point):
            return None
        return cls(s["url"], point, s["radius_nm"], metrics, s["min_seconds"])

    def refresh(self) -> None:
        """Ask adsb.lol, unless it was asked less than min_seconds ago."""
        if not self._lock.acquire(blocking=False):
            return  # someone's asking now
        try:
            now = self.clock()
            if self._asked is not None and now - self._asked < self.min_seconds:
                return
            self._asked = now
            try:
                found = self._fetch()
            except (OSError, ValueError) as e:  # down, timed out, not JSON: the error and the last answer
                if not self.error:
                    log.warning("radar: %s", e)
                self.error = "ADS-B FEED OFFLINE"
                self._count("error")
                return
            self._planes, self._updated, self.error = found, self.clock(), ""
            self._count("ok")
        finally:
            self._lock.release()

    def _fetch(self) -> list[dict]:
        request = urllib.request.Request(self.url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
        with self.opener(request, timeout=8) as response:
            return planes(json.loads(response.read()))

    def _count(self, result: str) -> None:
        if self.metrics:
            self.metrics.inc("panel_radar_requests_total", result=result)

    def view(self) -> dict:
        """The scope's planes (asking first if it's time), or none once stale."""
        self.refresh()
        updated = self._updated
        age = None if updated is None else self.clock() - updated
        fresh = age is not None and age <= self.stale_seconds
        return {
            "available": True,
            "radius_nm": self.radius_nm,
            "planes": self._planes if fresh else [],
            "age": age,
            "error": self.error,
        }
