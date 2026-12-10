"""The office lamp, driven by this Pi over its own Bluetooth: no Home Assistant.

The user's call (2026-12-04): brick1982 sits in the office, and Home
Assistant's radio on brick2000 can't reach the lamp there. The Pi pairs with
the Hue Bluetooth bulb itself (HueBLE, the library Home Assistant's own
integration uses) and holds the one connection the bulb allows. LAMP, the
plus's left arm, reads and sets it here, and only this lamp can play the
shows (shows.py): nothing else is wired to them.

    Director  pure: which writes make the lamp look right now (tested)
    HueLamp   the link: a thread with its own asyncio loop, connecting,
              reconnecting, and sending the Director's writes a few a second
    BleDriver / FakeDriver   the bulb itself, or a stand-in (--demo, tests)

A manual command (on, off, brightness) always wins: it stops the show. When a
show or Red alert ends by itself, the lamp goes back to how it was before.

The link heals itself (homelab-context docs/stability.md, workstream 4): a
hand command whose write fails waits for the reconnect and is sent then (up to
HAND_TTL_S old), a link that worked reconnects at once, and connects that keep
failing power-cycle the Bluetooth adapter, then restart bluetoothd.
The choices (the show, Red alert armed) are saved in
~/.config/brick-panel/shows.yaml, so they survive a restart.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import threading
import time
from collections.abc import Awaitable
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field
from dataclasses import replace
from pathlib import Path
from typing import Literal

import yaml

from . import shows as S

log = logging.getLogger(__name__)

SAVED = Path("~/.config/brick-panel/shows.yaml")
BRI_STEP = 3  # smaller brightness changes aren't worth a write
XY_STEP = 0.004  # nor smaller colour changes
GONE_S = 30  # the bulb silent this long: drop the link and reconnect
WARM_MIREDS = 370  # a warm white (2700 K): a lamp on that hasn't said its colour
HAND_TTL_S = 60  # a hand command not sent by then (the link down) is dropped
RESET_EVERY = 3  # connects failed in a row: reset Bluetooth (power-cycle, then restart, alternating)
Reset = Literal["power-cycle", "restart"]
ADAPTER_COMMANDS: dict[Reset, tuple[tuple[str, ...], ...]] = {
    "power-cycle": (("bluetoothctl", "power", "off"), ("bluetoothctl", "power", "on")),
    "restart": (("sudo", "-n", "systemctl", "restart", "bluetooth.service"),),
}


def pct_bri(pct: int) -> int:
    return max(S.MIN_BRI, min(S.MAX_BRI, round(pct * S.MAX_BRI / 100)))


def bri_pct(value: int | None) -> int | None:
    return None if value is None else max(1, round(value * 100 / S.MAX_BRI))


@dataclass
class Look:
    """What the bulb shows (or should): on, brightness, and either a colour
    or a white (mireds)."""

    on: bool = False
    bri: int | None = None
    xy: tuple[float, float] | None = None
    mireds: int | None = None


@dataclass
class Director:
    """Turns the choices and the clock into writes: ("power", bool),
    ("bri", int), ("xy", (x, y)) or ("mireds", int)."""

    show: str = "off"
    red_alert: bool = False
    driving: str | None = None  # the show or alert on the lamp now
    saved: Look | None = None  # the lamp before the automation, to put back
    sent: Look = field(default_factory=Look)  # what the last frames set

    def manual(self) -> None:
        """Someone set the lamp by hand: that's the lamp now, show over."""
        self.show = "off"
        self.driving, self.saved = None, None

    def tick(self, now: float, ctx: dict, lamp: Look) -> list[tuple]:
        name = S.playing(self.show, self.red_alert, ctx)
        ops: list[tuple] = []
        if name is None:
            if self.driving is not None:  # the show or the alert ended by itself
                ops = restore(self.saved) if self.saved else []
                self.driving, self.saved = None, None
            return ops
        if self.driving is None:
            self.saved = Look(lamp.on, lamp.bri, lamp.xy, lamp.mireds)
            self.sent = Look()
        if not self.sent.on:
            ops.append(("power", True))
            self.sent.on = True
        self.driving = name
        f = S.frame(name, now, ctx)
        if self.sent.xy is None or math.dist(self.sent.xy, f.xy) >= XY_STEP:
            ops.append(("xy", f.xy))
            self.sent.xy = f.xy
        far = self.sent.bri is None or abs(self.sent.bri - f.bri) >= BRI_STEP
        at_end = f.bri != self.sent.bri and f.bri in (S.MIN_BRI, S.MAX_BRI)  # always reach the ends
        if far or at_end:
            ops.append(("bri", f.bri))
            self.sent.bri = f.bri
        return ops


def colour(look: Look) -> str | None:
    """The lamp's colour as "#rrggbb", or None when it's off; a lamp that's on
    but hasn't said its colour is a warm white."""
    if not look.on:
        return None
    if look.xy is not None:
        return S.xy_hex(look.xy)
    return S.mireds_hex(look.mireds or WARM_MIREDS)


def restore(look: Look) -> list[tuple]:
    """The writes that put the lamp back as it was. Power first: the bulb
    refuses a brightness or colour while it's off."""
    if not look.on:
        return [("power", False)]
    ops: list[tuple] = [("power", True)]
    if look.mireds is not None:
        ops.append(("mireds", look.mireds))
    elif look.xy is not None:
        ops.append(("xy", look.xy))
    if look.bri is not None:
        ops.append(("bri", look.bri))
    return ops


def load_choices(path: Path) -> tuple[str, bool]:
    try:
        saved = yaml.safe_load(path.read_text()) or {}
    except (OSError, yaml.YAMLError):
        return "off", False
    show = saved.get("show") if saved.get("show") in S.SHOWS else "off"
    return show, saved.get("red_alert") is True


async def reset_adapter(how: Reset) -> None:
    """Reset this Pi's Bluetooth: "power-cycle" the adapter or "restart"
    bluetoothd. Clears the stuck states a reconnect can't (a phantom link, a
    wedged controller)."""
    for argv in ADAPTER_COMMANDS[how]:
        proc = await asyncio.create_subprocess_exec(
            *argv, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
        )
        try:
            rc = await asyncio.wait_for(proc.wait(), 30)
        except TimeoutError:
            proc.kill()  # a hung bluetoothctl is the very case this is for: don't leave it behind
            await proc.wait()
            raise
        if rc != 0:
            raise RuntimeError(f"{' '.join(argv)} failed")
        await asyncio.sleep(2)  # let the adapter settle before the next step or connect


# ---- The bulb ----


class BleDriver:
    """The Hue bulb over this Pi's Bluetooth (HueBLE)."""

    def __init__(self, address: str):
        self.address = address
        self.light = None

    async def connect(self) -> None:
        from bleak import BleakScanner  # only on the Pi: the laptop's tests never load them
        from HueBLE import HueBleLight

        device = await BleakScanner.find_device_by_address(self.address, timeout=20)
        if device is None:
            raise ConnectionError(f"{self.address} not heard")
        light = HueBleLight(device)
        await light.connect()
        await light.poll_state()
        self.light = light

    async def disconnect(self) -> None:
        light, self.light = self.light, None
        if light is not None:
            await light.disconnect()

    @property
    def available(self) -> bool:
        return self.light is not None and bool(self.light.available)

    def look(self) -> Look:
        light = self.light
        if light is None:
            return Look()
        white = light.colour_temp_mode
        return Look(
            bool(light.power_state),
            light.brightness,
            None if white else light.colour_xy,
            light.colour_temp if white else None,
        )

    async def write(self, op: str, value) -> None:
        light = self.light
        if op == "power":
            await light.set_power(value)
        elif op == "bri":
            await light.set_brightness(value)
        elif op == "xy":
            await light.set_colour_xy(*value)
        elif op == "mireds":
            await light.set_colour_temp(value)


class FakeDriver:
    """A lamp in memory, for --demo and the tests."""

    def __init__(self, look: Look | None = None):
        self.state = look or Look(True, 200, None, 370)
        self.writes: list[tuple] = []
        self.available = False
        self.fail_connects = 0  # the tests: this many connects fail
        self.fail_writes = 0  # and this many writes

    async def connect(self) -> None:
        if self.fail_connects:
            self.fail_connects -= 1
            raise ConnectionError("not heard")
        self.available = True

    async def disconnect(self) -> None:
        self.available = False

    def look(self) -> Look:
        return Look(self.state.on, self.state.bri, self.state.xy, self.state.mireds)

    async def write(self, op: str, value) -> None:
        if self.fail_writes:
            self.fail_writes -= 1
            raise RuntimeError(f"Failed to write {op}")
        if op != "power" and not self.state.on:  # as the Hue bulb does
            raise RuntimeError(f"Failed to write {op} while the lamp is off")
        self.writes.append((op, value))
        if op == "power":
            self.state.on = value
        elif op == "bri":
            self.state.bri = value
        elif op == "xy":
            self.state.xy, self.state.mireds = value, None
        elif op == "mireds":
            self.state.mireds, self.state.xy = value, None


# ---- The link ----


class HueLamp:
    """One Hue Bluetooth lamp: LAMP's view, its commands and its shows."""

    def __init__(
        self,
        name: str,
        driver,
        metrics=None,
        max_fps: float = 6.0,
        saved: Path | None = None,
        context: Callable[[], dict] | None = None,
        reset: Callable[[Reset], Awaitable[None]] = reset_adapter,
    ):
        self.name = name
        self.driver = driver
        self.metrics = metrics
        self.frame_s = 1 / max(0.5, max_fps)
        self.saved = (saved or SAVED).expanduser()
        self.context = context or dict
        self.reset = reset
        show, red_alert = load_choices(self.saved)
        self.director = Director(show=show, red_alert=red_alert)
        self.error = "CONNECTING"
        self._lock = threading.Lock()
        self._manual: Look | None = None  # the last hand command, not yet sent
        self._manual_at = 0.0  # when it was given (time.monotonic())
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self._stop = False
        self._thread = threading.Thread(target=self._run, name="hue-lamp", daemon=True)

    @classmethod
    def from_settings(cls, settings: dict, metrics=None, context=None) -> HueLamp | None:
        h = settings.get("hue_ble") or {}
        if not h.get("address"):
            return None
        name = str(h.get("name") or "LAMP")
        return cls(name, BleDriver(h["address"]), metrics, h.get("max_fps", 6.0), context=context)

    # The page's side (the web server's threads).

    @property
    def available(self) -> bool:
        return bool(self.driver.available) and not self.error

    def view(self) -> dict:
        """LAMP's lamp: on, brightness, its colour now ("#rrggbb", what a show
        last sent while one plays) and the show or alert playing. Cheap: the
        page asks a few times a second while LAMP is open (GET /api/lamp)."""
        look = self.driver.look() if self.available else Look()
        with self._lock:
            pending, driving = self._manual, self.director.driving
            sent = replace(self.director.sent)
        if pending is not None:
            look = pending
        elif driving is not None and sent.xy is not None:
            look = sent
        return {
            "name": self.name,
            "available": self.available,
            "on": look.on,
            "pct": bri_pct(look.bri) if look.on else None,
            "colour": colour(look),
            "playing": S.LABELS.get(driving) if driving else None,
            "link": self.error,
        }

    def shows_view(self) -> dict:
        with self._lock:
            d = self.director
            return {
                "choices": [{"id": s, "label": S.LABELS[s]} for s in S.SHOWS],
                "show": d.show,
                "red_alert": d.red_alert,
                "playing": S.LABELS.get(d.driving) if d.driving else None,
                "available": self.available,
            }

    def command(self, on: bool, pct: int | None) -> tuple[bool, str]:
        """On, off or a brightness, by hand: it stops the show."""
        if not self.available:
            return False, "lamp not connected"
        look = self.driver.look()
        with self._lock:
            self.director.manual()
            bri = pct_bri(pct) if pct is not None else look.bri
            self._manual = Look(on, bri if bri is not None else S.MAX_BRI, None, None)
            self._manual_at = time.monotonic()
        self._save()
        self._poke()
        return True, ""

    def choose(self, show: object = None, red_alert: object = None) -> tuple[bool, str]:
        """Pick a show ("off" for none), or arm or disarm Red alert."""
        if show is not None and show != "off" and show not in S.SHOWS:
            return False, "not one of the shows"
        if red_alert is not None and not isinstance(red_alert, bool):
            return False, "red_alert must be true or false"
        if not self.available:
            return False, "lamp not connected"
        with self._lock:
            if show is not None:
                self.director.show = show
            if red_alert is not None:
                self.director.red_alert = red_alert
        self._save()
        self._poke()
        return True, ""

    def _save(self) -> None:
        with self._lock:
            data = {"show": self.director.show, "red_alert": self.director.red_alert}
        try:
            self.saved.parent.mkdir(parents=True, exist_ok=True)
            self.saved.write_text(yaml.safe_dump(data))
        except OSError as e:
            log.warning("lamp: can't save the shows' choices: %s", e)

    def _poke(self) -> None:
        loop, wake = self._loop, self._wake
        if loop is not None and wake is not None:
            with contextlib.suppress(RuntimeError):  # the loop has ended: nothing to wake
                loop.call_soon_threadsafe(wake.set)

    # The link's own thread.

    def start(self) -> None:
        self._thread.start()

    def stop(self, wait_s: float = 5.0) -> None:
        """End the link and let go of the bulb, waiting up to wait_s. A link
        the process dies holding stays a phantom in bluetoothd: the bulb stops
        advertising and the next start can't connect (a deploy's restart,
        2026-12-05)."""
        self._stop = True
        self._poke()
        if self._thread.is_alive():
            self._thread.join(wait_s)

    def _run(self) -> None:
        asyncio.run(self._main())

    def _gauge(self, value: int) -> None:
        if self.metrics is not None:
            self.metrics.set("panel_lamp_connected", value)

    async def _main(self) -> None:
        self._loop, self._wake = asyncio.get_running_loop(), asyncio.Event()
        backoff, fails = 5.0, 0
        while not self._stop:
            linked_at = None
            try:
                self.error = "CONNECTING"
                await self.driver.connect()
                linked_at = time.monotonic()
                self.error = ""
                self._gauge(1)
                log.info("lamp: %s connected", self.name)
                await self._serve()
            except Exception as e:  # noqa: BLE001 - any failure means: drop the link and try again
                log.warning("lamp: %s: %s", self.name, e)
                if self.metrics is not None:
                    self.metrics.inc("panel_lamp_reconnects_total")
            self.error = "NOT CONNECTED"
            self._gauge(0)
            with contextlib.suppress(Exception):  # it's gone either way
                await self.driver.disconnect()
            if self._stop:
                break
            # A link that held: straight back (a hand command may be waiting).
            # One that dropped within GONE_S counts as a failed connect.
            if linked_at is not None and time.monotonic() - linked_at >= GONE_S:
                backoff, fails = 5.0, 0
                await self._sleep(1.0)
                continue
            fails += 1
            await self._heal(fails)
            await self._sleep(backoff)
            backoff = min(backoff * 2, 60.0)

    async def _heal(self, fails: int) -> None:
        """Every RESET_EVERY connects failed in a row, reset Bluetooth: the
        adapter power-cycled the first time, bluetoothd restarted the second,
        alternating. A reconnect loop alone never cleared a wedged adapter."""
        if fails % RESET_EVERY:
            return
        how: Reset = "restart" if (fails // RESET_EVERY) % 2 == 0 else "power-cycle"
        log.warning("lamp: %s: %d connects failed in a row: %s Bluetooth", self.name, fails, how)
        if self.metrics is not None:
            self.metrics.inc("panel_lamp_adapter_resets_total", how=how)
        try:
            await self.reset(how)
        except Exception as e:  # noqa: BLE001 - a reset that fails: the next round tries again
            log.warning("lamp: %s: Bluetooth %s failed: %s", self.name, how, e)

    async def _sleep(self, seconds: float) -> None:
        self._wake.clear()
        if self._stop:  # a stop() that poked before the clear() isn't lost
            return
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._wake.wait(), seconds)

    async def _serve(self) -> None:
        gone_since = None
        while not self._stop:
            if not self.driver.available:
                if gone_since is None:
                    gone_since = time.monotonic()
                if time.monotonic() - gone_since > GONE_S:
                    raise ConnectionError("the bulb stopped answering")
                await self._sleep(1.0)
                continue
            gone_since = None
            await self._step(time.time())
            with self._lock:
                busy = self.director.driving is not None or self.director.show in S.SHOWS
            await self._sleep(self.frame_s if busy else 1.0)  # an armed Red alert looks once a second

    async def _step(self, now: float) -> None:
        """One round: a hand command first, else the show's next frame."""
        with self._lock:
            manual, manual_at, self._manual = self._manual, self._manual_at, None
        if manual is not None:
            if time.monotonic() - manual_at > HAND_TTL_S:
                log.warning("lamp: %s: a hand command not sent in %d s dropped", self.name, HAND_TTL_S)
                return
            try:
                for op in restore(manual):  # power first: the bulb refuses a brightness while it's off
                    await self.driver.write(*op)
            except Exception:
                with self._lock:  # keep it for after the reconnect, unless a newer one came
                    if self._manual is None:
                        self._manual, self._manual_at = manual, manual_at
                raise
            if self.metrics is not None:
                self.metrics.inc("panel_lamp_writes_total", source="hand")
            return
        try:
            ctx = self.context() or {}
        except Exception:  # noqa: BLE001 - a show without context still plays
            ctx = {}
        lamp = self.driver.look()
        with self._lock:
            ops = self.director.tick(now, ctx, lamp)
        for op in ops:
            await self.driver.write(*op)
        if ops and self.metrics is not None:
            self.metrics.inc("panel_lamp_writes_total", len(ops), source="show")
