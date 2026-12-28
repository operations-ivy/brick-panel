"""Run the panel's server: python3 -m brick_panel [--demo] [--port N]."""

from __future__ import annotations

import argparse
import logging
import signal
import threading
from pathlib import Path

from . import __version__
from . import bus as bus_mod
from . import feeds as feeds_mod
from . import settings as settings_mod
from .controls import Controls
from .demo import demo_feeds
from .demo import demo_settings
from .demo import DemoHomeAssistant
from .demo import DemoRadar
from .demo import DemoRoom
from .demo import DemoWeather
from .guest import Guest
from .homeassistant import HomeAssistant
from .household import Household
from .lamp import FakeDriver
from .lamp import HueLamp
from .metrics import Metrics
from .night import Backlight
from .night import Night
from .night import sun_times
from .perf import Perf
from .radar import Radar
from .room import CpuHeat
from .room import Room
from .sound import Sound
from .weather import Weather
from .web import Panel
from .web import serve
from .web import surprise_names

log = logging.getLogger("brick_panel")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="brick_panel")
    parser.add_argument("--demo", action="store_true", help="made-up data, no network (for a laptop)")
    parser.add_argument("--port", type=int, help="override server.port")
    parser.add_argument("--host", help="override server.host")
    parser.add_argument("--night", action="store_true", help="with --demo: always night (to try the dark screen)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    settings = settings_mod.load()
    metrics = Metrics()
    metrics.set("panel_info", 1, version=__version__)
    if args.demo:
        settings = demo_settings(settings, night=args.night)
        weather, feeds = DemoWeather(), demo_feeds()
        ha, room = DemoHomeAssistant(settings), DemoRoom()
    else:
        weather_cfg, ha_cfg, room_cfg = settings["weather"], settings["home_assistant"], settings["room"]
        weather = Weather(weather_cfg["point"], weather_cfg["poll_seconds"], metrics=metrics)
        feeds = feeds_mod.from_settings(settings, metrics)
        cal, shop = settings["calendar"], settings["shopping"]
        ha = HomeAssistant(
            ha_cfg["url"],
            ha_cfg["token"],
            [*Controls.entities(settings), settings["night"]["sun_entity"]],
            ha_cfg["poll_seconds"],
            metrics,
            todo=shop["entity"],
            todo_seconds=shop["poll_seconds"],
            calendars=cal["entities"],
            calendar_seconds=cal["poll_seconds"],
            calendar_months=cal["months"],
        )
        room = None
        if room_cfg["sensor"]:
            room = Room(
                room_cfg["i2c_bus"],
                room_cfg["i2c_address"],
                room_cfg["offset"],
                room_cfg["poll_seconds"],
                metrics,
                chip=room_cfg["chip"],
                cpu_heat=CpuHeat(room_cfg["cpu_factor"], room_cfg["cpu_reference"], room_cfg["cpu_minutes"]),
            )
    listener = None if args.demo else bus_mod.from_settings(settings, metrics)
    sources = [weather, *feeds.values(), ha]
    if listener is not None:
        sources.append(listener)
    if room is not None:
        sources.append(room)
    for source in sources:
        source.start()
    sun_entity = settings["night"]["sun_entity"]
    backlight = None if args.demo else Backlight()

    def sun() -> dict:
        return sun_times(ha.attrs(sun_entity))

    guest = Guest.from_settings(settings, metrics)
    night = Night.from_settings(settings, backlight, metrics, sun=sun, guest=guest)
    night.start()
    if args.demo:
        lamp = HueLamp(
            settings["hue_ble"]["name"],
            FakeDriver(),
            metrics,
            saved=Path("/tmp/brick-panel-demo-shows.yaml"),
        )
    else:
        lamp = HueLamp.from_settings(settings, metrics)
    controls = Controls.from_settings(settings, ha, metrics, room, night, lamp)
    household = Household(settings, ha, metrics)
    perf = Perf(settings["perf"], metrics)
    sound = Sound.from_settings(settings, sun=sun, guest=guest)
    panel = Panel(
        settings,
        weather,
        perf,
        metrics,
        feeds,
        controls,
        household,
        night,
        names=surprise_names(),
        sound=sound,
        guest=guest,
        bus=listener.bus if listener is not None else None,
        radar=DemoRadar(settings["radar"]["radius_nm"]) if args.demo else Radar.from_settings(settings, metrics),
    )
    if lamp is not None:
        lamp.context = panel.show_context
        lamp.start()
    host = args.host or settings["server"]["host"]
    port = args.port or settings["server"]["port"]
    server = serve(panel, host, port)
    log.info("brick-panel %s on http://%s:%d/%s", __version__, host, port, " (demo)" if args.demo else "")

    done = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: done.set())
    try:
        done.wait()
    except KeyboardInterrupt:
        pass  # Ctrl-C is a normal stop (--demo on a laptop)
    finally:
        if lamp is not None:
            lamp.stop()  # first: let go of the bulb, or the next start can't reach it
        server.shutdown()


if __name__ == "__main__":
    main()
