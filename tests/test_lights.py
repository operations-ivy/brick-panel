"""LIGHTS: every bulb on the Hue Bridge (lights.py), one at a time."""

from __future__ import annotations

import pytest

from brick_panel import lights
from brick_panel import lock as L
from brick_panel.controls import Controls
from brick_panel.demo import DemoHomeAssistant
from brick_panel.metrics import Metrics

ATTRS = {
    "bridge": True,
    "bulbs": [
        {"id": "light.den", "name": "Den", "room": "Den", "state": "on", "level": 80, "rgb": [255, 0, 300]},
        {"id": "light.hall", "name": "Hall", "room": None, "state": "by_hand", "level": None, "rgb": None},
        {"id": "light.attic", "name": "Attic", "room": "Attic", "state": "unknown", "level": None, "rgb": None},
    ],
}


def test_the_view_is_whatever_the_bridge_has():
    view = lights.view(ATTRS)
    assert view["available"] and view["bridge"]
    assert [bulb["id"] for bulb in view["bulbs"]] == ["light.den", "light.hall", "light.attic"]
    assert view["bulbs"][0]["colour"] == "#ff00ff"  # clamped
    assert view["bulbs"][1]["state"] == "by_hand" and view["bulbs"][1]["room"] == ""
    assert [look["id"] for look in view["looks"]] == ["bright", "relax", "hax", "night"]


def test_no_sensor_no_lights():
    view = lights.view({})
    assert not view["available"] and not view["bridge"] and view["bulbs"] == []


@pytest.mark.parametrize(
    ("asked", "sent"),
    [
        ({"on": False}, ("turn_off", {"entity_id": "light.den"})),
        ({"on": True}, ("turn_on", {"entity_id": "light.den"})),
        ({"on": True, "level": 30}, ("turn_on", {"entity_id": "light.den", "brightness_pct": 30})),
        (
            {"on": True, "look": "night"},
            ("turn_on", {"entity_id": "light.den", "brightness_pct": 5, "color_temp_kelvin": 2000}),
        ),
    ],
)
def test_a_command_names_one_bulb(asked, sent):
    assert lights.command(ATTRS, "light.den", **asked) == sent


@pytest.mark.parametrize(
    ("bulb", "asked", "why"),
    [
        ("light.hall", {"on": True}, "off at the switch"),
        ("light.attic", {"on": True}, "bridge offline"),
        ("light.den_room", {"on": True}, "not a bulb on the bridge"),
        ("all", {"on": False}, "not a bulb on the bridge"),
        (["light.den", "light.hall"], {"on": False}, "not a bulb on the bridge"),
        ("light.den", {"on": "yes"}, "on must be true or false"),
        ("light.den", {"on": True, "level": 0}, "level is 1-100"),
        ("light.den", {"on": True, "level": True}, "level is 1-100"),
        ("light.den", {"on": True, "look": "disco"}, "not one of the looks"),
        ("light.den", {"on": True, "look": ["night"]}, "not one of the looks"),
    ],
)
def test_anything_else_is_refused(bulb, asked, why):
    with pytest.raises(ValueError, match=why):
        lights.command(ATTRS, bulb, **asked)


@pytest.fixture
def panel(settings):
    ha = DemoHomeAssistant(settings)
    return Controls(settings, ha, L.PanelLock("2468", idle_seconds=120), Metrics()), ha


def test_lights_need_the_lock_and_home_assistant(panel):
    controls, ha = panel
    assert controls.set_light("light.den", False) == (False, "locked")
    controls.unlock("2468")
    ha.error = "NO SIGNAL"
    assert controls.set_light("light.den", False) == (False, "no home assistant")
    ha.error = ""
    assert controls.set_light("light.hall", True) == (False, "off at the switch")
    assert controls.set_light("light.den", True, 40) == (True, "")
    assert controls.view()["lights"]["bulbs"][0]["level"] == 40
    assert controls.metrics.get("panel_commands_total", action="light_level") == 1


def test_the_panel_polls_the_bridges_list(settings):
    assert "sensor.hue_bulbs" in Controls.entities(settings)
