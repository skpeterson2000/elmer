"""The aurora as NOAA forecasts it: SWPC's OVATION Prime model.

Without it, the station clock draws the aurora's edge by NOAA's rule of
thumb for the K index (nightsky.aurora): a line, the same every night at a
given Kp. With the clock's pictures from outside switched on, it draws
NOAA's own forecast instead - the OVATION model's chance of seeing the
aurora overhead, everywhere on Earth on a 1-degree grid, for 30 to 90
minutes ahead, which NOAA renews about every five minutes:

    services.swpc.noaa.gov/json/ovation_aurora_latest.json

{"Observation Time", "Forecast Time", "Data Format": "[Longitude,
Latitude, Aurora]", "coordinates": [[lon, lat, percent], ...]}, longitude 0
to 359 and latitude -90 to 90, 65,160 points: about 150 KB gzipped, 900
KB as it unpacks. Public domain (weather.gov/disclaimer), as D-RAP is.

It is asked for at most every thirty minutes, not the plan's ten: each one
is 150 KB, which at ten minutes would be 22 MB a day for a clock up all
day - as much as the radar, on a jeep Pi's cellular connection - and each
forecast reaches half an hour to an hour and a half ahead, so a half-hourly
one is still ahead of the clock. A forecast whose own time is more than
STALE_MIN past is not drawn: the map goes back to the rule, and says so.

The whole world is asked for, so nothing about the operator goes with the
request. A failure keeps the last forecast while it is still a forecast,
and leaves a line in the log.
"""
import gzip
import io
import json
import logging
import time
import urllib.request
from datetime import datetime, timezone

from . import paths

log = logging.getLogger("elmer")

URL = "https://services.swpc.noaa.gov/json/ovation_aurora_latest.json"
USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT_S = 30
EVERY_S = 1800
RETRY_S = 300
STORE = paths.STATE / "ovation.json"
STALE_MIN = 30           # past its forecast time by more than this, the rule instead

_state = {"data": None, "fetched": 0.0, "tried": 0.0, "error": None, "failing_since": None, "loaded": False}
_layer = {}


def parse(text):
    """The file as {observed, forecast, grid, max}: grid[lat + 90][lon] for
    lon 0..359, the chance in percent. None if it is not OVATION's file."""
    try:
        d = json.loads(text)
        points = d["coordinates"]
        grid = [[0] * 360 for _ in range(181)]
        seen = 0
        for lon, lat, chance in points:
            lon, lat = int(lon) % 360, int(lat)
            if -90 <= lat <= 90:
                grid[lat + 90][lon] = max(0, min(100, int(chance)))
                seen += 1
        if seen < 60000:
            return None
        return {"observed": d.get("Observation Time"), "forecast": d.get("Forecast Time"), "grid": grid,
                "max": max(max(row) for row in grid)}
    except (ValueError, KeyError, TypeError):
        return None


def at(data, lat, lon):
    """The chance overhead at a place: its 1-degree cell's."""
    return data["grid"][int(round(lat)) + 90][int(round(lon)) % 360]


def _fetch():
    request = urllib.request.Request(URL, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        body = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return body.decode("utf-8", "replace")


def _load():
    if not _state["loaded"]:
        _state["loaded"] = True
        try:
            kept = json.loads(STORE.read_text(encoding="utf-8"))
            _state.update(data=kept["data"], fetched=kept["fetched"])
        except (OSError, ValueError, KeyError):
            pass
    return _state


def _minutes_past(iso, now):
    try:
        return (now - datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()) / 60
    except (AttributeError, TypeError, ValueError):
        return None


def current(now=None):
    """The latest forecast, asking NOAA again when thirty minutes have passed
    (five after a failure): {ok, observed, forecast, max, stale, error,
    failing_since}. Not ok, and stale, once its forecast time is more than
    STALE_MIN past: the rule is drawn instead."""
    now = now or time.time()
    s = _load()
    wait = RETRY_S if s["error"] else EVERY_S
    if now - max(s["fetched"], s["tried"]) >= wait:
        s["tried"] = now
        try:
            data = parse(_fetch())
            if data is None:
                raise ValueError("the answer was not OVATION's grid")
            s.update(data=data, fetched=now, error=None, failing_since=None)
            try:
                STORE.write_text(json.dumps({"data": data, "fetched": now}, separators=(",", ":")), encoding="utf-8")
            except OSError as exc:
                log.warning("OVATION: could not keep the forecast: %s", exc)
        except Exception as exc:
            s["error"] = str(exc) or exc.__class__.__name__
            s["failing_since"] = s["failing_since"] or now
            log.warning("OVATION: NOAA SWPC did not answer (%s); %s", s["error"],
                        "keeping the forecast for %s while it lasts" % s["data"]["forecast"] if s["data"]
                        else "the map keeps the rule of thumb")
    data = s["data"]
    past = _minutes_past(data["forecast"], now) if data else None
    stale = data is None or past is None or past > STALE_MIN
    return {"ok": not stale, "stale": stale and data is not None,
            "observed": data["observed"] if data else None, "forecast": data["forecast"] if data else None,
            "max": data["max"] if data else None, "error": s["error"],
            "failing_since": datetime.fromtimestamp(s["failing_since"], timezone.utc).isoformat(timespec="minutes")
            if s["failing_since"] else None}


def layer(now=None):
    """The held forecast as a layer for the clock's map: 360 by 181, a
    pixel a degree from 180 west and 90 north, green, as opaque as the
    chance of seeing the aurora is high, against the whole of 0 to 100, so
    a quiet night's 20 percent is faint and a storm's 90 is not; clear under
    5 percent."""
    import numpy as np
    from PIL import Image

    data = _load()["data"]
    key = data and data["forecast"]
    if key in _layer:
        return _layer[key]
    grid = np.asarray(data["grid"], dtype=float)[::-1]                    # north first
    grid = np.roll(grid, 180, axis=1)                                     # 180 W first
    alpha = np.clip(grid / 100.0, 0, 1) ** 0.6 * 0.85
    alpha[grid < 5] = 0
    rgba = np.zeros(grid.shape + (4,), dtype=np.uint8)
    rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2] = 90, 255, 140
    rgba[:, :, 3] = np.round(alpha * 255).astype(np.uint8)
    out = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(out, "PNG")
    _layer.clear()
    _layer[key] = out.getvalue()
    return _layer[key]
