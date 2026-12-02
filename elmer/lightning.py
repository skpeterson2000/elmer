"""Lightning round the QTH: where it struck in the last fifteen minutes.

The source is NOAA's lightning strike density, from the National Weather
Service's Ocean Prediction Center (OPC): Vaisala's ground networks - the
US National Lightning Detection Network (NLDN) and the global GLD360 -
gridded by OPC at 8 km, as strikes per square kilometer per minute over
each fifteen minutes. Vaisala's own data is licensed, and is not shown
here; OPC's grid of it is, in OPC's words (ocean.weather.gov/lightning/
lightning_pdd.php), "considered a derived product and is therefore
acceptable for distribution to the public". nowCOAST (nowcoast.noaa.gov),
NOAA's operational map service, serves it as a WMS layer, a new step
every fifteen minutes, about eight minutes behind (2026-12-02).

The request names the radar's region and nothing else - the lower 48,
Alaska, Hawaii, the Caribbean or Guam, at the grid's own 8 km, about 3 KB
- and the strikes round the QTH are found here, on the unit. It is asked
at most every five minutes, the picture only when a newer step is out:
lightning is what changes fastest, and the pictures are small.

What the clock does with it: marks on the radar, and a line in the sky
panel when it is within LIGHTNING_NEAR_MI. An old reading is the one
thing it must not pass off as a clear sky - nowCOAST has had outages of
this layer - so past STALE_MIN the clock says how old it is instead of
"no lightning".

One of the clock's pictures from outside: asked for only when the operator
has switched those on, only while the clock is showing. A failure keeps
the last step, with its age, and leaves a line in the log.
"""
import io
import json
import logging
import math
import time
import urllib.request
from datetime import datetime, timezone

from . import paths, radar

log = logging.getLogger("elmer")

LAYER = "ldn_lightning_strike_density"
BASE = "https://nowcoast.noaa.gov/geoserver/lightning_detection/" + LAYER + "/ows"
CAPS = BASE + "?service=WMS&version=1.3.0&request=GetCapabilities"
MAP = (BASE + "?service=WMS&version=1.3.0&request=GetMap&layers=" + LAYER + "&styles="
       "&crs=EPSG:4326&bbox={s},{w},{n},{e}&width={width}&height={height}"
       "&format=image/png&transparent=true&time={time}")
EVERY_S = 300
RETRY_S = 120
GRID_DEG = 0.07          # OPC's 8 km grid, about
STORE = paths.STATE / "lightning"
LIGHTNING_NEAR_MI = 100  # nearer than this, a line in the sky panel
STALE_MIN = 45           # older than this, the clock says so rather than "no lightning"
KM_MI = 1.609344

_state = {}       # region key -> {"time", "fetched", "tried", "error", "failing_since"}
_cells = {}       # (key, time) -> [[lat, lon, level], ...]


USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT_S = 30


def _get(url, gzip_ok=False):
    headers = {"User-Agent": USER_AGENT}
    if gzip_ok:
        headers["Accept-Encoding"] = "gzip"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        body = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            import gzip
            body = gzip.decompress(body)
    return body


def size(region):
    """The picture asked for: the region at the grid's own grain."""
    w, e, s, n = region["box"]
    return max(50, round((e - w) / GRID_DEG)), max(50, round((n - s) / GRID_DEG))


def level(rgb):
    """How heavy a cell is, from its color in nowCOAST's palette, which runs
    pale yellow (a few strikes) through orange to red and magenta: 1, 2 or
    3 - light, moderate, heavy."""
    r, g, b = (int(c) for c in rgb[:3])
    if g >= 200:
        return 1
    if g >= 100:
        return 2
    return 3


def _paths(key):
    return STORE / (key + ".png"), STORE / (key + ".json")


def _load(key):
    s = _state.get(key)
    if s is None:
        s = _state[key] = {"time": None, "fetched": 0.0, "tried": 0.0, "error": None, "failing_since": None}
        png, meta = _paths(key)
        try:
            kept = json.loads(meta.read_text(encoding="utf-8"))
            if png.exists():
                s.update(time=kept["time"], fetched=kept["fetched"])
        except (OSError, ValueError, KeyError):
            pass
    return s


def current(region, now=None):
    """The region's newest step held - asking nowCOAST when five minutes
    have passed (two after a failure), the picture only when there is a
    newer step. {ok, time, age_minutes, stale, error, failing_since}."""
    from PIL import Image

    now = now or time.time()
    key = region["key"]
    s = _load(key)
    wait = RETRY_S if s["error"] else EVERY_S
    if now - max(s["fetched"], s["tried"]) >= wait:
        s["tried"] = now
        try:
            newest = radar.latest_time(_get(CAPS, gzip_ok=True).decode("utf-8", "replace"))
            if not newest:
                raise ValueError("nowCOAST's capabilities gave no time for the lightning")
            if newest != s["time"]:
                w, e, south, n = region["box"]
                width, height = size(region)
                body = _get(MAP.format(s=south, w=w, n=n, e=e, width=width, height=height, time=newest))
                with Image.open(io.BytesIO(body)) as im:
                    if im.size != (width, height):
                        raise ValueError("the picture came back %dx%d" % im.size)
                    im.load()
                STORE.mkdir(parents=True, exist_ok=True)
                png, meta = _paths(key)
                png.write_bytes(body)
                meta.write_text(json.dumps({"time": newest, "fetched": now}), encoding="utf-8")
                s["time"] = newest
            s.update(fetched=now, error=None, failing_since=None)
        except Exception as exc:
            s["error"] = str(exc) or exc.__class__.__name__
            s["failing_since"] = s["failing_since"] or now
            log.warning("Lightning: nowCOAST did not answer for %s (%s); %s", region["name"], s["error"],
                        "keeping the reading from %s" % s["time"] if s["time"] else "there is no reading yet")
    out = {"ok": s["time"] is not None, "time": s["time"], "error": s["error"],
           "failing_since": datetime.fromtimestamp(s["failing_since"], timezone.utc).isoformat(timespec="minutes")
           if s["failing_since"] else None}
    if s["time"]:
        made = datetime.fromisoformat(s["time"].replace("Z", "+00:00"))
        out["age_minutes"] = max(0, round((now - made.timestamp()) / 60))
        out["stale"] = out["age_minutes"] > STALE_MIN
    return out


def cells(region, when):
    """Every lit cell of the held step: [[lat, lon, level], ...]."""
    import numpy as np
    from PIL import Image

    if (region["key"], when) in _cells:
        return _cells[(region["key"], when)]
    with Image.open(_paths(region["key"])[0]) as im:
        arr = np.asarray(im.convert("RGBA"))
    height, width = arr.shape[:2]
    w, e, s, n = region["box"]
    out = []
    for y, x in zip(*np.nonzero(arr[:, :, 3])):
        out.append([round(n - (y + 0.5) / height * (n - s), 3), round(w + (x + 0.5) / width * (e - w), 3),
                    level(arr[y, x])])
    _cells.clear()
    _cells[(region["key"], when)] = out
    return out


def near(region, when, lat, lon):
    """The strikes round the QTH: {cells, nearest} - the cells in the
    radar's view (with a cell's margin), and the nearest as {mi, bearing,
    level}, or None."""
    vw, ve, vs, vn = radar.view_box(lat, lon)
    m = GRID_DEG
    inside = [c for c in cells(region, when) if vs - m <= c[0] <= vn + m and vw - m <= c[1] <= ve + m]
    nearest = None
    for clat, clon, lvl in inside:
        dx = (clon - lon) * math.cos(math.radians(lat)) * 111.32
        dy = (clat - lat) * 110.57
        km = math.hypot(dx, dy)
        if nearest is None or km < nearest[0]:
            nearest = (km, math.degrees(math.atan2(dx, dy)) % 360, lvl)
    return {"cells": inside, "nearest": {"mi": round(nearest[0] / KM_MI), "bearing": round(nearest[1]),
                                         "level": nearest[2]} if nearest else None}
