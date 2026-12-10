"""The office lamp over the Pi's Bluetooth (lamp.py) and its shows (shows.py)."""

from __future__ import annotations

import asyncio
import time

import pytest

from brick_panel import lock as L
from brick_panel import shows as S
from brick_panel.controls import Controls
from brick_panel.demo import DemoHomeAssistant
from brick_panel.demo import DemoRoom
from brick_panel.lamp import bri_pct
from brick_panel.lamp import colour
from brick_panel.lamp import Director
from brick_panel.lamp import FakeDriver
from brick_panel.lamp import HueLamp
from brick_panel.lamp import load_choices
from brick_panel.lamp import Look
from brick_panel.lamp import pct_bri
from brick_panel.lamp import restore
from brick_panel.metrics import Metrics

CALM = {"condition": "GREEN", "weather": "CLEAR"}
RED = {"condition": "RED", "weather": "CLEAR"}


# ---- The shows ----


def test_colours_are_cie_xy():
    assert S.rgb_xy(255, 0, 0) == pytest.approx((0.64, 0.33), abs=0.01)
    assert S.rgb_xy(0, 0, 255) == pytest.approx((0.15, 0.06), abs=0.01)
    assert S.rgb_xy(0, 0, 0) == (0.3127, 0.3290)  # black: the white point, not a division by zero


@pytest.mark.parametrize("name", [*S.SHOWS, S.ALERT])
def test_every_frame_is_in_the_bulbs_range(name):
    for i in range(400):
        f = S.frame(name, 1_700_000_000 + i * 0.17, {"condition": "RED", "weather": "THUNDERSTORM"})
        assert S.MIN_BRI <= f.bri <= S.MAX_BRI
        assert 0 < f.xy[0] < 0.8 and 0 < f.xy[1] < 0.9


def test_breathe_goes_dark_then_changes_colour():
    assert S.breathe(0.0, {}).bri == S.bri(0.08)  # the dark point
    assert S.breathe(2.0, {}).bri == S.MAX_BRI  # the top of the breath
    assert S.breathe(1.0, {}).xy != S.breathe(5.0, {}).xy  # the next breath, the next colour
    assert S.breathe(12.0, {}).xy == S.breathe(0.0, {}).xy  # three colours round


def test_rainbow_goes_round_the_wheel():
    colours = {S.rainbow(t, {}).xy for t in range(0, 90, 15)}
    assert len(colours) == 6
    assert S.rainbow(0, {}).xy == S.rainbow(S.RAINBOW_LAP_S, {}).xy


def test_storm_strikes_more_in_wet_weather():
    def strikes(ctx):
        return sum(S.storm(k * S.STORM_SLOT_S, ctx).bri == S.MAX_BRI for k in range(2000))

    dry, wet = strikes({"weather": "CLEAR"}), strikes({"weather": "LIGHT RAIN"})
    assert 0 < dry < wet
    assert S.stormy({"weather": "Thunderstorms"}) and not S.stormy({"weather": None})


def test_radar_pings_every_three_seconds():
    assert S.radar(0.0, {}).bri == S.MAX_BRI
    assert S.radar(1.1, {}).bri < 40  # faded
    assert S.radar(1.2, {}).bri > S.radar(1.1, {}).bri  # the echo
    assert S.radar(3.0, {}).bri == S.MAX_BRI
    assert S.radar(0.5, {}).xy == S.RADAR


def test_red_alert_only_while_armed_and_red():
    assert S.playing("off", True, RED) == S.ALERT
    assert S.playing("rainbow", True, RED) == S.ALERT  # over any show
    assert S.playing("rainbow", True, CALM) == "rainbow"
    assert S.playing("rainbow", False, RED) == "rainbow"  # not armed
    assert S.playing("off", True, CALM) is None
    assert S.playing("nonsense", False, CALM) is None


# ---- The Director ----


def test_a_show_starts_from_the_lamp_and_puts_it_back():
    d = Director(show="radar")
    before = Look(True, 120, None, 370)  # a warm white
    ops = d.tick(0.0, CALM, before)
    assert ops[0] == ("power", True)
    assert ("xy", S.RADAR) in ops and ("bri", S.MAX_BRI) in ops
    assert d.saved == before
    d.show = "off"
    assert d.tick(1.0, CALM, Look(True, 30, S.RADAR, None)) == [("power", True), ("mireds", 370), ("bri", 120)]
    assert d.driving is None and d.saved is None


def test_a_show_that_started_with_the_lamp_off_turns_it_off_again():
    d = Director(show="breathe")
    d.tick(0.0, CALM, Look(False, None, None, None))
    d.show = "off"
    assert d.tick(1.0, CALM, Look()) == [("power", False)]


def test_only_changes_are_written():
    d = Director(show="rainbow")
    d.tick(0.0, CALM, Look())
    assert d.tick(0.01, CALM, Look()) == []  # the same colour a moment later: nothing to send
    assert [op for op, _ in d.tick(30.0, CALM, Look())] == ["xy"]  # a new colour, the same brightness


def test_red_alert_takes_over_and_hands_back():
    d = Director(show="breathe", red_alert=True)
    d.tick(0.0, CALM, Look(True, 200, None, 300))
    ops = d.tick(1.0, RED, Look())
    assert d.driving == S.ALERT and ("xy", S.RED) in ops
    d.tick(2.0, CALM, Look())
    assert d.driving == "breathe"  # back to the show, not to the lamp
    d.red_alert, d.show = True, "off"
    d.tick(3.0, RED, Look())
    assert d.tick(4.0, CALM, Look()) == [("power", True), ("mireds", 300), ("bri", 200)]  # the lamp from before


def test_a_hand_command_ends_the_show_without_putting_anything_back():
    d = Director(show="storm")
    d.tick(0.0, CALM, Look(True, 100, None, 300))
    d.manual()
    assert d.show == "off" and d.tick(1.0, CALM, Look()) == []


def test_restore_colour():
    assert restore(Look(True, 50, (0.3, 0.3), None)) == [("power", True), ("xy", (0.3, 0.3)), ("bri", 50)]


def test_colours_for_the_page():
    assert S.xy_hex(S.rgb_xy(255, 0, 0)) == "#ff0000"  # rgb_xy's way back, near enough
    assert S.xy_hex(S.RADAR).startswith("#00")  # the radar's blue
    assert S.mireds_hex(500)[:3] == "#ff" and S.mireds_hex(153) > S.mireds_hex(500)  # warm amber to near white
    assert colour(Look(False, 100, (0.3, 0.3), None)) is None  # off: no colour
    assert colour(Look(True, 100, None, None)) == S.mireds_hex(370)  # on, colour unknown: warm white


def test_percent_and_brightness():
    assert pct_bri(100) == 254 and pct_bri(1) == 3 and pct_bri(0) == 1
    assert bri_pct(254) == 100 and bri_pct(1) == 1 and bri_pct(None) is None


def test_choices_survive_and_ignore_rubbish(tmp_path):
    saved = tmp_path / "shows.yaml"
    assert load_choices(saved) == ("off", False)
    saved.write_text("show: radar\nred_alert: true\n")
    assert load_choices(saved) == ("radar", True)
    saved.write_text("show: disco\nred_alert: yes please\n")
    assert load_choices(saved) == ("off", False)


# ---- The link, with a fake bulb ----


def connected(tmp_path, driver=None) -> HueLamp:
    lamp = HueLamp("OFFICE", driver or FakeDriver(), Metrics(), saved=tmp_path / "shows.yaml")
    asyncio.run(lamp.driver.connect())
    lamp.error = ""
    return lamp


def test_nothing_until_connected(tmp_path):
    lamp = HueLamp("OFFICE", FakeDriver(), saved=tmp_path / "shows.yaml")
    assert lamp.view()["available"] is False
    assert lamp.command(True, 50) == (False, "lamp not connected")
    assert lamp.choose("radar") == (False, "lamp not connected")


def test_a_hand_command_is_sent_and_stops_the_show(tmp_path):
    lamp = connected(tmp_path)
    assert lamp.choose("rainbow") == (True, "")
    asyncio.run(lamp._step(0.0))
    assert lamp.shows_view()["playing"] == "RAINBOW DRIFT"
    assert lamp.command(True, 40) == (True, "")
    assert lamp.view()["pct"] == 40  # shown at once, before it's sent
    asyncio.run(lamp._step(1.0))
    assert lamp.driver.writes[-2:] == [("power", True), ("bri", pct_bri(40))]
    assert lamp.shows_view()["show"] == "off" and lamp.view()["playing"] is None
    assert lamp.metrics.get("panel_lamp_writes_total", source="hand") == 1


def test_on_by_hand_from_off_powers_first(tmp_path):
    # The bulb refuses a brightness while it's off: the panel sent brightness
    # first, so ON never worked once the lamp was off (2026-12-06 to 12-07).
    lamp = connected(tmp_path, FakeDriver(Look(False, 254, None, 370)))
    assert lamp.command(True, 100) == (True, "")
    asyncio.run(lamp._step(0.0))
    assert lamp.driver.writes == [("power", True), ("bri", pct_bri(100))]
    assert lamp.driver.look().on is True


def test_choices_are_checked_and_saved(tmp_path):
    lamp = connected(tmp_path)
    assert lamp.choose("disco") == (False, "not one of the shows")
    assert lamp.choose(red_alert="yes") == (False, "red_alert must be true or false")
    assert lamp.choose("storm", True) == (True, "")
    assert load_choices(tmp_path / "shows.yaml") == ("storm", True)
    again = HueLamp("OFFICE", FakeDriver(), saved=tmp_path / "shows.yaml")
    assert again.shows_view()["show"] == "storm" and again.shows_view()["red_alert"] is True


def test_shows_follow_the_context(tmp_path):
    lamp = connected(tmp_path)
    lamp.context = lambda: RED
    lamp.choose(red_alert=True)
    asyncio.run(lamp._step(0.0))
    assert ("xy", S.RED) in lamp.driver.writes
    assert lamp.metrics.get("panel_lamp_writes_total", source="show") >= 2


def test_the_view_shows_what_a_show_sends(tmp_path):
    lamp = connected(tmp_path)
    assert lamp.view()["colour"] == S.mireds_hex(370)  # the fake bulb: a warm white
    lamp.choose("radar")
    asyncio.run(lamp._step(0.0))
    view = lamp.view()
    assert view["playing"] == "RADAR PING" and view["colour"] == S.xy_hex(S.RADAR)


def test_from_settings_needs_an_address():
    assert HueLamp.from_settings({"hue_ble": {"name": "OFFICE", "address": ""}}) is None
    lamp = HueLamp.from_settings({"hue_ble": {"name": "", "address": "AA:BB:CC:DD:EE:FF"}})
    assert lamp.name == "LAMP"  # no name: LAMP


# ---- On LAMP ----


@pytest.fixture
def panel(settings, tmp_path):
    settings["climate"]["pin"] = "2468"
    ha = DemoHomeAssistant(settings)
    lamp = connected(tmp_path)
    lock = L.PanelLock("2468", idle_seconds=120)
    return Controls(settings, ha, lock, Metrics(), DemoRoom(), lamp=lamp), ha, lamp


def test_lamp_comes_from_the_pi_not_home_assistant(panel):
    c, ha, lamp = panel
    view = c.view()
    assert view["lamp"]["name"] == "OFFICE"
    assert view["lamp"]["available"] is True and view["lamp"]["pct"] == bri_pct(200)
    assert view["shows"]["choices"][0] == {"id": "breathe", "label": "NEON BREATHE"}
    assert view["step_pct"] == 10


def test_the_lamp_and_its_shows_need_the_lock_but_not_home_assistant(panel):
    c, ha, lamp = panel
    assert c.set_show("radar") == (False, "locked")
    assert c.set_lamp(True, 30) == (False, "locked")
    c.unlock("2468")
    ha.error = "DOWN"  # Home Assistant gone: the lamp still works
    assert c.set_lamp(True, 30) == (True, "")
    assert c.set_show("radar") == (True, "")
    assert c.set_lamp(True, 300) == (False, "brightness is 1-100")
    assert c.set_lamp("yes") == (False, "on must be true or false")
    assert c.metrics.get("panel_commands_total", action="light_brightness") == 1


def test_no_lamp_no_lamp_screen(settings):
    c = Controls(settings, DemoHomeAssistant(settings), L.PanelLock("1"), Metrics())
    assert c.view()["lamp"] is None and c.view()["shows"] is None
    assert c.set_show("radar") == (False, "no lamp of the panel's own")
    assert c.set_lamp(True) == (False, "no lamp of the panel's own")


def wait_until(predicate, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.02)


def test_stop_lets_go_of_the_bulb(tmp_path):
    # A link left open by a dying process stays a phantom in bluetoothd.
    driver = FakeDriver()
    lamp = HueLamp("OFFICE", driver, saved=tmp_path / "shows.yaml")
    lamp.start()
    try:
        wait_until(lambda: driver.available)
        lamp.stop()
        assert not driver.available
        assert not lamp._thread.is_alive()
    finally:
        lamp.stop()


# ---- The link heals itself (homelab-context docs/stability.md, workstream 4) ----


def recorder():
    """A Bluetooth reset that only notes what it was asked to do."""
    resets: list[str] = []

    async def reset(how: str) -> None:
        resets.append(how)

    return resets, reset


def test_a_hand_command_whose_write_fails_is_sent_after_the_reconnect(tmp_path):
    # 2026-12-08 12:42: ON failed, the link came back 11 s later, and the tap was lost.
    lamp = connected(tmp_path, FakeDriver(Look(False, 254, None, 370)))
    assert lamp.command(True, 40) == (True, "")
    lamp.driver.fail_writes = 1
    with pytest.raises(RuntimeError):
        asyncio.run(lamp._step(0.0))
    assert lamp.view()["on"] is True  # still shown as asked
    asyncio.run(lamp._step(1.0))
    assert lamp.driver.writes == [("power", True), ("bri", pct_bri(40))]


def test_a_newer_hand_command_wins_over_a_failed_one(tmp_path):
    lamp = connected(tmp_path)
    lamp.command(True, 40)
    lamp.driver.fail_writes = 1
    with pytest.raises(RuntimeError):
        asyncio.run(lamp._step(0.0))
    lamp.command(False, None)
    asyncio.run(lamp._step(1.0))
    assert lamp.driver.writes == [("power", False)]


def test_a_hand_command_too_old_to_matter_is_dropped(tmp_path):
    lamp = connected(tmp_path)
    lamp.command(False, None)
    lamp._manual_at -= 61
    asyncio.run(lamp._step(0.0))
    assert lamp.driver.writes == []
    assert lamp.view()["on"] is True  # the lamp as it is


def test_failed_connects_power_cycle_then_restart_bluetooth(tmp_path):
    resets, reset = recorder()
    lamp = HueLamp("OFFICE", FakeDriver(), Metrics(), saved=tmp_path / "shows.yaml", reset=reset)
    for fails in range(1, 13):
        asyncio.run(lamp._heal(fails))
    assert resets == ["power-cycle", "restart", "power-cycle", "restart"]
    assert lamp.metrics.get("panel_lamp_adapter_resets_total", how="restart") == 2


def test_a_reset_that_fails_does_not_end_the_link(tmp_path, caplog):
    async def reset(how: str) -> None:
        raise RuntimeError("bluetoothctl failed")

    lamp = HueLamp("OFFICE", FakeDriver(), Metrics(), saved=tmp_path / "shows.yaml", reset=reset)
    asyncio.run(lamp._heal(3))  # logged, not raised
    assert "Bluetooth power-cycle failed: bluetoothctl failed" in caplog.text


def test_the_link_heals_after_connects_fail(tmp_path, monkeypatch):
    resets, reset = recorder()

    async def no_wait(self, seconds: float) -> None:
        await asyncio.sleep(0)

    monkeypatch.setattr(HueLamp, "_sleep", no_wait)
    driver = FakeDriver()
    driver.fail_connects = 3
    lamp = HueLamp("OFFICE", driver, Metrics(), saved=tmp_path / "shows.yaml", reset=reset)
    lamp.start()
    try:
        wait_until(lambda: driver.available)
        assert resets == ["power-cycle"]
        assert lamp.metrics.get("panel_lamp_reconnects_total") == 3
    finally:
        lamp.stop()
