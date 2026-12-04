"""PHOTOS: the Presto's manifest as the page's photos (photos.py)."""

from __future__ import annotations

import datetime

from brick_panel.photos import photos_view
from brick_panel.photos import plate
from brick_panel.photos import when

URL = "https://presto.example/manifest.json"


def photo(i, **extra):
    return {"id": f"p{i}", "panel": f"/photo/p{i}.panel.jpg?v=7", "panel_w": 440, "panel_h": 330, **extra}


def test_the_copies_in_order_with_absolute_urls():
    view = photos_view({"photos": [photo(1, taken="2019-07-04"), photo(2, taken="2023-12-24")]}, URL)
    assert view["available"] is True
    assert [p["src"] for p in view["photos"]] == [
        "https://presto.example/photo/p1.panel.jpg?v=7",
        "https://presto.example/photo/p2.panel.jpg?v=7",
    ]
    assert view["photos"][0] | {"src": ""} == {"id": "p1", "src": "", "w": 440, "h": 330, "date": "4 JUL 2019",
                                               "dated": "TAKEN"}


def test_photos_without_a_copy_are_left_out():
    older = {"id": "old", "jpg": "/photo/old.jpg", "rgb565": "/photo/old.rgb565"}  # before presto-photos 0.24.0
    view = photos_view({"photos": [older, photo(1), "junk", {**photo(2), "panel_w": 0}]}, URL)
    assert [p["id"] for p in view["photos"]] == ["p1"]


def test_off_or_down():
    assert photos_view(None, URL) == {"available": False, "photos": []}
    assert photos_view({"photos": []}, URL) == {"available": True, "photos": []}


def test_the_plate_says_taken_else_added():
    added = datetime.datetime(2026, 11, 3, 12).timestamp()
    assert when({"taken": "2019-07-04", "added": added}) == ("TAKEN", "4 JUL 2019")
    assert when({"taken": None, "added": added}) == ("ADDED", "3 NOV 2026")
    assert when({"taken": "not a date"}) is None
    assert when({}) is None
    assert plate(datetime.date(2024, 2, 29)) == "29 FEB 2024"
