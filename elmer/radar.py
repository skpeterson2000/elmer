"""Weather radar around the QTH, from NOAA's nowCOAST.

nowCOAST (nowcoast.noaa.gov) is NOAA's operational map service. Its radar
is the National Weather Service's base reflectivity mosaic: rain and snow
now, a new picture about every four minutes, for five regions - the lower
48, Alaska, Hawaii, the Caribbean and Guam. It serves each as a WMS picture
in plain latitude and longitude (EPSG:4326), the projection ELMER's own map
is drawn in, with a transparent background, so it lays straight onto
ELMER's map and the clock's night vision reddens it with everything else.
Its capabilities declare no fees and no access constraints; NOAA's data is
public domain (weather.gov/disclaimer), and what ELMER draws from it is
ELMER's drawing, not an official product, which the screen says.

The request names the region and nothing else. The whole region is asked
for - the lower 48 at 4000 by 2000, about 250 KB, a pixel every 1.9 km -
and the few hundred miles round the QTH are cut out of it here, on the
unit, so where the station is never goes with the request (Scott's plan,
docs/plans/clock-screens.md, section 6). Before the picture, the region's
capabilities (10 KB gzipped) say when the newest one was made, and a
picture already held is not asked for again.

Movement (Scott, 2026-12-06): with the clock's Show movement switch on, the
radar screen plays the last three hours, a picture every twenty minutes,
before it holds on the newest. The same capabilities list every picture
nowCOAST keeps (about eight hours, one every four minutes or so); the ones
nearest :00, :20 and :40 UTC in the last three hours are asked for, the
whole region each time, exactly as the newest is. The marks are fixed
clock times, not counted back from the newest, so a newer picture adds one
frame at the end and lets one go at the start, rather than moving every
mark and asking for them all again. The first fill is about ten pictures,
2.5 MB on the lower 48; after that about one every twenty minutes, and the
newest, when it is passed, becomes a past frame without being asked for
again. They are asked for one at a time, behind the page, and not while
the unit is busy with somebody (activity.busy).

One of the clock's pictures from outside: asked for only when the operator
has switched those on, only while the clock is showing, and no more often
than every ten minutes - kind to a unit on a cellular connection, a jeep's
(Scott, 2026-12-01) - and after a failure no sooner than two, which is
within the NWS's "no more than once a minute". A failure keeps the last
picture, with its age, and leaves a line in the log.
"""
import io
import json
import logging
import math
import re
import shutil
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from . import paths

log = logging.getLogger("elmer")

BASE = "https://nowcoast.noaa.gov/geoserver/weather_radar/{layer}/ows"
CAPS = BASE + "?service=WMS&version=1.3.0&request=GetCapabilities"
# WMS 1.3.0 in EPSG:4326 takes its box as south, west, north, east.
MAP = (BASE + "?service=WMS&version=1.3.0&request=GetMap&layers={layer}&styles="
       "&crs=EPSG:4326&bbox={s},{w},{n},{e}&width={width}&height={height}"
       "&format=image/png&transparent=true&time={time}")
USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT_S = 30
EVERY_S = 600
RETRY_S = 120
STORE = paths.STATE / "radar"

# Each region as nowCOAST bounds it (its capabilities, read 2026-12-01), as
# west, east, south, north, and the size it is asked for: about a pixel
# every 2 km, the radar's own grain being about 1. The first that holds the
# QTH is its region, so Florida, in both the lower 48 and the Caribbean's
# box, is the lower 48's.
REGIONS = (
    {"key": "conus", "name": "the lower 48", "layer": "conus_base_reflectivity_mosaic",
     "box": (-130.0, -60.0, 20.0, 55.0), "size": (4000, 2000)},
    {"key": "alaska", "name": "Alaska", "layer": "alaska_base_reflectivity_mosaic",
     "box": (-176.0, -126.0, 50.0, 72.0), "size": (2600, 1144)},
    {"key": "hawaii", "name": "Hawaii", "layer": "hawaii_base_reflectivity_mosaic",
     "box": (-164.0, -151.0, 15.0, 26.0), "size": (1300, 1100)},
    {"key": "caribbean", "name": "the Caribbean", "layer": "caribbean_base_reflectivity_mosaic",
     "box": (-90.0, -60.0, 10.0, 25.0), "size": (1600, 800)},
    {"key": "guam", "name": "Guam", "layer": "guam_base_reflectivity_mosaic",
     "box": (140.0, 150.0, 9.0, 18.0), "size": (1000, 900)},
)
# The view round the QTH: five degrees of latitude high (345 miles) and
# twice as wide in miles, to fill the map's 2:1 place.
VIEW_HALF_LAT = 2.5
# Fewer echo pixels than this in the view (about 110 km^2 at the lower 48's
# grain) is a speck - a bird, a bit of clutter - and not weather to show.
MIN_ECHO_PX = 30
KM_MI = 1.609344
# Movement: the last three hours, a picture every twenty minutes on the
# clock's :00, :20 and :40 UTC, each the one nowCOAST holds nearest the mark
# and no further from it than half the step. A pause between the past
# pictures asked for, so the first fill is not a burst.
MOVE_SPAN_S = 3 * 3600
MOVE_STEP_S = 20 * 60
MOVE_PAUSE_S = 2.0
# The cut views kept, a frame each: a whole loop and the newest, and room.
VIEWS_KEPT = 32

_state = {}       # region key -> {"time", "fetched", "tried", "error", "failing_since", "frames"}
_image = {}       # region key -> (time, RGBA array)
_views = {}       # (key, time, lat, lon) -> view
_filling = threading.Lock()


def region_for(lat, lon):
    """The region whose radar covers a place, or None (outside the US and
    its territories)."""
    if lat is None or lon is None:
        return None
    for r in REGIONS:
        w, e, s, n = r["box"]
        if w <= lon <= e and s <= lat <= n:
            return r
    return None


def latest_time(capabilities):
    """When the newest picture was made, from the layer's capabilities: its
    time dimension's default, as nowCOAST gives it. None if not there."""
    for tag in re.findall(r"<Dimension\b[^>]*>", capabilities or ""):
        if re.search(r'\bname="time"', tag):
            m = re.search(r'\bdefault="([^"]+)"', tag)
            if m:
                return m.group(1)
    return None


def _stamp(when):
    return datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp()


def _period_s(period):
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", period.strip())
    if not m:
        return 0
    d, h, mi, se = (int(g or 0) for g in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + se


def all_times(capabilities):
    """Every time the layer holds, oldest first, as nowCOAST writes them:
    its time dimension's list. A start/end/period in the list, which WMS
    allows, is spelled out. [] if there is none."""
    for attrs, body in re.findall(r"<Dimension\b([^>]*)>([^<]*)</Dimension>", capabilities or ""):
        if not re.search(r'\bname="time"', attrs):
            continue
        out = []
        for item in body.split(","):
            item = item.strip()
            try:
                if "/" in item:
                    start, end, period = item.split("/")
                    step = _period_s(period)
                    t, last = datetime.fromisoformat(start.replace("Z", "+00:00")), _stamp(end)
                    while step and t.timestamp() <= last and len(out) < 5000:
                        out.append(t.strftime("%Y-%m-%dT%H:%M:%S.000Z"))
                        t += timedelta(seconds=step)
                elif item:
                    _stamp(item)
                    out.append(item)
            except ValueError:
                continue
        return sorted(set(out), key=_stamp)
    return []


def marks(times, span_s=MOVE_SPAN_S, step_s=MOVE_STEP_S):
    """The pictures to play, oldest first, ending with the newest: for each
    mark - a whole multiple of the step since the epoch, so :00, :20 and
    :40 UTC for twenty minutes - from the newest back across the span, the
    time held nearest it, if one is within half a step."""
    stamped = sorted((_stamp(t), t) for t in times)
    if not stamped:
        return []
    newest_s, newest = stamped[-1]
    chosen = {newest}
    mark = newest_s // step_s * step_s
    while mark >= newest_s - span_s:
        s, t = min(stamped, key=lambda p: abs(p[0] - mark))
        if abs(s - mark) <= step_s / 2:
            chosen.add(t)
        mark -= step_s
    return [t for _, t in stamped if t in chosen]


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


def _fetch_caps(region):
    return _get(CAPS.format(layer=region["layer"]), gzip_ok=True).decode("utf-8", "replace")


def _fetch_map(region, when):
    w, e, s, n = region["box"]
    width, height = region["size"]
    return _get(MAP.format(layer=region["layer"], s=s, w=w, n=n, e=e, width=width, height=height, time=when))


def _paths(key):
    return STORE / (key + ".png"), STORE / (key + ".json")


def _frame_path(key, when):
    """Where a past picture of a region is kept: a folder of the region's,
    a file a time, named for the time with only its digits and letters."""
    return STORE / (key + "-frames") / (re.sub(r"[^0-9A-Za-z]", "", when) + ".png")


def _picture(key, when):
    """The file holding a region's picture of a time: the newest, or a past one."""
    return _paths(key)[0] if when == _load(key)["time"] else _frame_path(key, when)


def _load(key):
    s = _state.get(key)
    if s is None:
        s = _state[key] = {"time": None, "fetched": 0.0, "tried": 0.0, "error": None, "failing_since": None,
                           "frames": None}
        png, meta = _paths(key)
        try:
            kept = json.loads(meta.read_text(encoding="utf-8"))
            if png.exists():
                s.update(time=kept["time"], fetched=kept["fetched"], frames=kept.get("frames"))
        except (OSError, ValueError, KeyError):
            pass
    return s


def _save(key, s):
    STORE.mkdir(parents=True, exist_ok=True)
    _paths(key)[1].write_text(json.dumps({"time": s["time"], "fetched": s["fetched"], "frames": s["frames"]}),
                              encoding="utf-8")


def _check(region, body):
    """A picture decoded whole before it is kept: opening one reads only its
    header, and a cut-off one passed that and broke the view later."""
    from PIL import Image

    with Image.open(io.BytesIO(body)) as im:
        if im.size != tuple(region["size"]):
            raise ValueError("the picture came back %dx%d" % im.size)
        im.load()


def _start(job, *args):
    threading.Thread(target=job, args=args, daemon=True, name="radar-frames").start()


def _prune(key, keep):
    """Every past picture of a region not among those to play, let go."""
    folder = STORE / (key + "-frames")
    names = {_frame_path(key, t).name for t in keep}
    for f in folder.glob("*.png") if folder.is_dir() else ():
        if f.name not in names:
            try:
                f.unlink()
            except OSError:
                pass


def _fill(region, wanted):
    """Ask nowCOAST for the past pictures to play that are not held yet, one
    at a time with a pause between, oldest first; and let go of those no
    longer wanted. One fill at a time. Stops at the first failure, keeping
    what it has, and while the unit is busy with somebody; the next look at
    the radar takes it up again."""
    from . import activity

    if not _filling.acquire(blocking=False):
        return
    key = region["key"]
    try:
        _prune(key, wanted)
        for when in wanted:
            path = _frame_path(key, when)
            if when == _load(key)["time"] or path.exists():
                continue
            doing = activity.busy()
            if doing:
                log.info("Radar: the past pictures for the movement wait while the unit is busy (%s)", doing)
                return
            try:
                body = _fetch_map(region, when)
                _check(region, body)
            except Exception as exc:
                log.warning("Radar: nowCOAST did not answer for the picture of %s at %s (%s); the movement "
                            "plays the ones held", region["name"], when, str(exc) or exc.__class__.__name__)
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            time.sleep(MOVE_PAUSE_S)
    finally:
        _filling.release()


def filling(region):
    """Whether pictures to play are still to come: chosen, and not all held."""
    s = _load(region["key"])
    return bool(s["frames"]) and len(frames(region)) < len(s["frames"])


def frames(region):
    """The pictures held to play for a region, oldest first, ending with the
    newest; [] when the movement is off or there is no picture."""
    s = _load(region["key"])
    if not s["time"] or not s["frames"]:
        return []
    return [t for t in s["frames"] if t == s["time"] or _frame_path(region["key"], t).exists()]


def current(region, now=None, movement=False):
    """The region's newest picture held - asking nowCOAST when ten minutes
    have passed (two after a failure), and asking for the picture only when
    there is a newer one. With the movement on, the past pictures to play
    are chosen from the same capabilities (marks) and asked for behind the
    page (_fill); switched on, the capabilities are read at once rather
    than at the next ten minutes. {ok, time, age_minutes, error,
    failing_since}."""
    now = now or time.time()
    key = region["key"]
    s = _load(key)
    wait = RETRY_S if s["error"] else EVERY_S
    due = now - max(s["fetched"], s["tried"]) >= wait
    if movement and s["frames"] is None and now - s["tried"] >= RETRY_S:
        due = True
    if not movement and s["frames"] is not None:
        s["frames"] = None
        _prune(key, ())
        if s["time"]:
            _save(key, s)
    if due:
        s["tried"] = now
        try:
            caps = _fetch_caps(region)
            newest = latest_time(caps)
            if not newest:
                raise ValueError("nowCOAST's capabilities gave no time for the radar")
            if newest != s["time"]:
                body = _fetch_map(region, newest)
                _check(region, body)
                STORE.mkdir(parents=True, exist_ok=True)
                png = _paths(key)[0]
                if movement and s["time"] and png.exists():
                    # The picture passed is a past frame now, kept rather
                    # than asked for again.
                    _frame_path(key, s["time"]).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(png, _frame_path(key, s["time"]))
                png.write_bytes(body)
                s["time"] = newest
            s.update(fetched=now, error=None, failing_since=None)
            if movement:
                held = all_times(caps)
                s["frames"] = marks(held if newest in held else held + [newest])
            _save(key, s)
            if movement:
                _start(_fill, region, list(s["frames"]))
        except Exception as exc:
            s["error"] = str(exc) or exc.__class__.__name__
            s["failing_since"] = s["failing_since"] or now
            log.warning("Radar: nowCOAST did not answer for %s (%s); %s", region["name"], s["error"],
                        "keeping the picture from %s" % s["time"] if s["time"] else "there is no picture yet")
    out = {"ok": s["time"] is not None, "time": s["time"], "error": s["error"],
           "failing_since": datetime.fromtimestamp(s["failing_since"], timezone.utc).isoformat(timespec="minutes")
           if s["failing_since"] else None}
    if s["time"]:
        made = datetime.fromisoformat(s["time"].replace("Z", "+00:00"))
        out["age_minutes"] = max(0, round((now - made.timestamp()) / 60))
    return out


def view_box(lat, lon):
    """The view round the QTH as (west, east, south, north), before it is
    cut to the picture's pixels: what lightning.py keeps its marks to."""
    half_lon = VIEW_HALF_LAT * 2 / max(0.2, math.cos(math.radians(lat)))
    return lon - half_lon, lon + half_lon, lat - VIEW_HALF_LAT, lat + VIEW_HALF_LAT


def held(region):
    """When the picture held for a region was made, or None. Asks nothing."""
    return _load(region["key"])["time"]


def _pixels(region, when):
    """The region's picture as an RGBA array, decoded once a picture."""
    import numpy as np
    from PIL import Image

    held = _image.get(region["key"])
    if held and held[0] == when:
        return held[1]
    with Image.open(_picture(region["key"], when)) as im:
        arr = np.asarray(im.convert("RGBA"))
    _image[region["key"]] = (when, arr)
    return arr


def view(region, lat, lon, when):
    """The radar round the QTH: {png, west, east, south, north, echoes,
    nearest} - the picture cut from the region's, at its own grain, the
    bounds it covers, how many echo pixels are in it, and the nearest echo
    as {mi, bearing}, or None when the view is clear. A part of the view
    past the region's edge is left transparent: there is no radar there."""
    import numpy as np
    from PIL import Image

    cache_key = (region["key"], when, round(lat, 3), round(lon, 3))
    if cache_key in _views:
        return _views[cache_key]
    arr = _pixels(region, when)
    height, width = arr.shape[:2]
    w, e, s, n = region["box"]
    vw, ve, vs, vn = view_box(lat, lon)
    x0 = int(round((vw - w) / (e - w) * width))
    x1 = int(round((ve - w) / (e - w) * width))
    y0 = int(round((n - vn) / (n - s) * height))
    y1 = int(round((n - vs) / (n - s) * height))
    cut = np.zeros((y1 - y0, x1 - x0, 4), dtype=np.uint8)
    sx0, sx1, sy0, sy1 = max(0, x0), min(width, x1), max(0, y0), min(height, y1)
    if sx1 > sx0 and sy1 > sy0:
        cut[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = arr[sy0:sy1, sx0:sx1]
    bounds = {"west": w + x0 / width * (e - w), "east": w + x1 / width * (e - w),
              "north": n - y0 / height * (n - s), "south": n - y1 / height * (n - s)}
    rows, cols = np.nonzero(cut[:, :, 3])
    nearest = None
    if len(rows) >= MIN_ECHO_PX:
        plat = bounds["north"] - (rows + 0.5) / cut.shape[0] * (bounds["north"] - bounds["south"])
        plon = bounds["west"] + (cols + 0.5) / cut.shape[1] * (bounds["east"] - bounds["west"])
        dx = (plon - lon) * math.cos(math.radians(lat)) * 111.32
        dy = (plat - lat) * 110.57
        km = np.hypot(dx, dy)
        i = int(np.argmin(km))
        nearest = {"mi": round(float(km[i]) / KM_MI), "bearing": round(math.degrees(math.atan2(dx[i], dy[i])) % 360)}
    out_png = io.BytesIO()
    Image.fromarray(cut, "RGBA").save(out_png, "PNG", optimize=False)
    result = dict(bounds, png=out_png.getvalue(), echoes=int(len(rows)), nearest=nearest)
    if len(_views) > VIEWS_KEPT:
        _views.clear()
    _views[cache_key] = result
    return result
