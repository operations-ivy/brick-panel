"""PHOTOS: the Presto's photos (presto-photos' /manifest.json), whole and in
their own shape, for the bottom arm's neon frame.

presto-photos 0.24.0 makes each photo a copy for this panel: uncropped, fitted
inside 440x600 (`panel`, `panel_w`, `panel_h`), and records the day the camera
took it (`taken`). The page loads the copies straight from presto-photos
(they're cached for good: a copy's URL changes when its picture does). Pure:
tested on the laptop.
"""

from __future__ import annotations

import datetime
from urllib.parse import urljoin

MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def plate(day: datetime.date) -> str:
    """The date plate's words: "4 JUL 2019"."""
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def when(photo: dict) -> tuple[str, str] | None:
    """(what the date is, the plate's words): the camera's day if it said, else
    the day it was added (an older photo's EXIF went with its original)."""
    try:
        if photo.get("taken"):
            return "TAKEN", plate(datetime.date.fromisoformat(photo["taken"]))
        if photo.get("added"):
            return "ADDED", plate(datetime.date.fromtimestamp(photo["added"]))
    except (TypeError, ValueError, OverflowError, OSError):  # not a date: no plate, the photo still shows
        pass
    return None


def photos_view(manifest: object, url: str) -> dict:
    """The page's photos, in the Presto's order (oldest first): each with its
    copy's URL (made absolute against the manifest's), its size, and its date.
    Photos without a copy yet (the converter makes older ones' on its next
    pass) are left out. manifest is the feed's JSON, whatever it is: None when
    the feed is off or down, and anything but a dict is treated the same."""
    if not isinstance(manifest, dict):
        return {"available": False, "photos": []}
    out = []
    for p in manifest.get("photos") or []:
        if not (isinstance(p, dict) and p.get("panel") and p.get("panel_w") and p.get("panel_h")):
            continue
        dated, words = when(p) or ("", "")
        out.append(
            {
                "id": p.get("id"),
                "src": urljoin(url, p["panel"]),
                "w": int(p["panel_w"]),
                "h": int(p["panel_h"]),
                "date": words,
                "dated": dated,
            }
        )
    return {"available": True, "photos": out}
