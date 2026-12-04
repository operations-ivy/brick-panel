"""RADAR: adsb.lol's answer as the scope's planes, asked on demand (radar.py)."""

from __future__ import annotations

import io
import json

import pytest

from brick_panel.demo import DemoRadar
from brick_panel.metrics import Metrics
from brick_panel.radar import planes
from brick_panel.radar import Radar

URL = "https://adsb.example/v2/point/{lat}/{lon}/{radius}"
DAL = {
    "hex": "ad1c67",
    "flight": "DAL2404 ",
    "t": "B739",
    "r": "N944DZ",
    "alt_baro": 15650,
    "gs": 351.8,
    "track": 237.89,
    "dst": 24.266,
    "dir": 285.3,
    "baro_rate": -1088,
}


def test_a_plane_as_the_scope_draws_it():
    (p,) = planes({"ac": [DAL]})
    assert p == {
        "id": "ad1c67",
        "call": "DAL2404",
        "type": "B739",
        "alt": 15650,
        "kt": 352,
        "track": 237.89,
        "dst": 24.3,
        "dir": 285.3,
        "climb": -1088,
        "emergency": None,
        "military": False,
    }


@pytest.mark.parametrize(
    ("extra", "emergency", "military"),
    [
        ({"squawk": "7700"}, "EMERGENCY", False),
        ({"squawk": "7600"}, "RADIO FAILURE", False),
        ({"emergency": "lifeguard"}, "LIFEGUARD", False),
        ({"emergency": "none", "squawk": "1200"}, None, False),
        ({"dbFlags": 1}, None, True),
    ],
)
def test_emergencies_and_the_military(extra, emergency, military):
    (p,) = planes({"ac": [DAL | extra]})
    assert (p["emergency"], p["military"]) == (emergency, military)


def test_nearest_first_and_only_with_a_place():
    near, unplaced = DAL | {"hex": "a", "dst": 2.0}, {"hex": "b", "flight": "X1"}  # no dst or dir: not on the scope
    on_ground = DAL | {"hex": "c", "alt_baro": "ground", "flight": None, "r": "N1"}
    got = planes({"ac": [DAL, unplaced, near, on_ground, "junk"]})
    assert [p["id"] for p in got] == ["a", "ad1c67", "c"]
    assert got[2]["alt"] == "GROUND" and got[2]["call"] == "N1"  # no callsign: its registration
    assert planes(None) == planes({"ac": None}) == []


class Sky:
    """adsb.lol, faked: counts the asks, can go down."""

    def __init__(self):
        self.asked, self.down, self.urls = 0, False, []

    def __call__(self, request, timeout):
        self.asked += 1
        self.urls.append(request.full_url)
        if self.down:
            raise OSError("no route")
        return io.BytesIO(json.dumps({"ac": [DAL]}).encode())


def radar(now):
    sky = Sky()
    return Radar(URL, (40.71284, -74.00601), 25, Metrics(), opener=sky, clock=lambda: now[0]), sky


def test_asked_only_when_looked_at_and_at_most_every_ten_seconds():
    now = [1000.0]
    r, sky = radar(now)
    assert sky.asked == 0  # nothing polls by itself
    assert r.view()["planes"][0]["call"] == "DAL2404"
    now[0] += 4
    r.view()
    assert sky.asked == 1  # the last answer, not another ask
    now[0] += 7
    r.view()
    assert sky.asked == 2
    assert sky.urls[0] == "https://adsb.example/v2/point/40.71/-74.01/25"  # about 1 km, not the house
    assert r.metrics.get("panel_radar_requests_total", result="ok") == 2


def test_down_keeps_the_last_answer_until_stale():
    now = [1000.0]
    r, sky = radar(now)
    r.view()
    sky.down, now[0] = True, now[0] + 30
    view = r.view()
    assert view["error"] == "ADS-B FEED OFFLINE" and len(view["planes"]) == 1
    now[0] += 40  # 70 s old: too old to draw
    assert r.view()["planes"] == []


def test_from_settings_uses_the_weathers_point(settings):
    settings["weather"]["point"] = "40.71284,-74.00601"
    assert Radar.from_settings(settings).url == "https://api.adsb.lol/v2/point/40.71/-74.01/25"
    settings["radar"]["point"] = "51.5,-0.12"  # its own wins
    assert Radar.from_settings(settings).url.endswith("/51.5/-0.12/25")
    settings["radar"]["url"] = ""
    assert Radar.from_settings(settings) is None


def test_no_point_no_radar(settings):
    assert Radar.from_settings(settings) is None  # the defaults have no point: never in git


@pytest.mark.parametrize("t", range(0, DemoRadar.LOOP_S, 37))
def test_the_demo_sky_stays_on_the_scope(t):
    planes_now = DemoRadar(25, clock=lambda: t).view()["planes"]
    assert planes_now
    assert all(0 <= p["dst"] <= 25 and 0 <= p["dir"] < 360 for p in planes_now)
