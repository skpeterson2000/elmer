"""Cloud cover over the whole world, from NOAA's global satellite mosaic.

NOAA/NESDIS's Global Mosaic of Geostationary Satellite Imagery (GMGSI),
served by nowCOAST (nowcoast.noaa.gov), NOAA's operational map service, is
the world's geostationary satellites laid together - GOES East and West,
Himawari, Meteosat - so unlike NASA GIBS's three layers it has Europe,
Africa and the Middle East, which the first plan for this screen had to draw
as a gap (docs/plans/clock-screens.md, question 2). It is the longwave
infrared band, so it sees day and night alike: the colder, the whiter. High
cloud tops are coldest and brightest; low cloud is close to the ground's
temperature and faint; and in winter frozen ground and ice - Siberia,
Greenland - are as cold as cloud and show too. That is what every infrared
satellite picture shows, and the screen says so.

Hourly, about 3 km to a pixel, and - in NOAA's own description of it -
"the data latency is two to three hours", which the screen also says. It
covers 73 degrees north to 73 south; past that there is no picture.

The whole world is asked for, as a JPEG 2048 by 1024 on black (about 160
KB): nothing about where the station is goes with the request. The
capabilities (11 KB gzipped) say when the newest picture was made, and a
picture held is not asked for again, so the twenty-minute floor costs
little while the hour has not turned. Here, on the unit, the picture is
turned into a layer of cloud - white, as opaque as the infrared is cold -
for the clock to lay on its own map - over the night, since the infrared
sees cloud at night as well as by day - and night vision reddens it with
everything else.

Movement (Scott, 2026-12-06): with the clock's Show movement switch on, the
cloud screen plays every picture nowCOAST keeps - hourly, the last eight
or so - before it holds on the newest. The capabilities already asked for
list them; each is the whole world's, asked for exactly as the newest is.
The first fill is about seven pictures, 1.1 MB; after that one an hour,
the newest becoming a past frame when it is passed without being asked
for again. They are asked for one at a time, behind the page, and not
while the unit is busy with somebody (activity.busy); each one's layer of
cloud is made once and kept beside it.

One of the clock's pictures from outside: asked for only when the operator
has switched those on, and only while the clock is showing. A failure
keeps the last picture, with its age, and leaves a line in the log.
NOAA's data is public domain (weather.gov/disclaimer); what ELMER draws
from it is ELMER's drawing, not an official product.
"""
import io
import json
import logging
import re
import shutil
import threading
import time
import urllib.request
from datetime import datetime, timezone

from . import paths, radar

log = logging.getLogger("elmer")

LAYER = "global_longwave_imagery_mosaic"
BASE = "https://nowcoast.noaa.gov/geoserver/satellite/" + LAYER + "/ows"
CAPS = BASE + "?service=WMS&version=1.3.0&request=GetCapabilities"
SIZE = (2048, 1024)
# WMS 1.3.0 in EPSG:4326 takes its box as south, west, north, east. On black,
# so where there is no picture - past 73 degrees - is told from the coldest
# cloud, which is white.
MAP = (BASE + "?service=WMS&version=1.3.0&request=GetMap&layers=" + LAYER + "&styles="
       "&crs=EPSG:4326&bbox=-90,-180,90,180&width=%d&height=%d&format=image/jpeg&bgcolor=0x000000&time={time}" % SIZE)
USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT_S = 60
EVERY_S = 1200           # the capabilities at most every twenty minutes; the picture is hourly
RETRY_S = 300
STORE = paths.STATE / "clouds"
# From brightness to cloud: below CLEAR, nothing - warm sea and land, and
# cold land at night (northern Minnesota in December reads about 120);
# from there to WHITE, more and more opaque. Below NO_DATA is the black
# background: no picture there. Read off the mosaic of 2026-12-02 04:00Z:
# open Pacific 70, the Sahara at night 110, rain over Los Angeles 189,
# Siberia 174 and Greenland 190 (frozen ground, which shows), the tops of
# tropical storms past 230.
NO_DATA, CLEAR, WHITE = 20, 150, 225
# Movement: every picture nowCOAST keeps, up to this many, with a pause
# between those asked for so the first fill is not a burst.
MOVE_MOST = 8
MOVE_PAUSE_S = 2.0

_state = {"time": None, "fetched": 0.0, "tried": 0.0, "error": None, "failing_since": None, "loaded": False,
          "frames": None}
_layer = {}       # time -> PNG bytes, the newest's
_filling = threading.Lock()


def latest_time(capabilities):
    """When the newest picture was made: the time dimension's default."""
    for tag in re.findall(r"<Dimension\b[^>]*>", capabilities or ""):
        if re.search(r'\bname="time"', tag):
            m = re.search(r'\bdefault="([^"]+)"', tag)
            if m:
                return m.group(1)
    return None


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


def _paths():
    return STORE / "mosaic.jpg", STORE / "mosaic.json"


def _frame_path(when, ext=".jpg"):
    """Where a past picture is kept, a file a time named for its digits and
    letters; its layer of cloud beside it as .png."""
    return STORE / "frames" / (re.sub(r"[^0-9A-Za-z]", "", when) + ext)


def _load():
    if not _state["loaded"]:
        _state["loaded"] = True
        picture, meta = _paths()
        try:
            kept = json.loads(meta.read_text(encoding="utf-8"))
            if picture.exists():
                _state.update(time=kept["time"], fetched=kept["fetched"], frames=kept.get("frames"))
        except (OSError, ValueError, KeyError):
            pass
    return _state


def _save(s):
    STORE.mkdir(parents=True, exist_ok=True)
    _paths()[1].write_text(json.dumps({"time": s["time"], "fetched": s["fetched"], "frames": s["frames"]}),
                           encoding="utf-8")


def _check(body):
    """A picture decoded whole before it is kept: opening one reads only its header."""
    from PIL import Image

    with Image.open(io.BytesIO(body)) as im:
        if im.size != SIZE:
            raise ValueError("the picture came back %dx%d" % im.size)
        im.load()


def _start(job, *args):
    threading.Thread(target=job, args=args, daemon=True, name="cloud-frames").start()


def _prune(keep):
    """Every past picture, and its layer, not among those to play, let go."""
    folder = STORE / "frames"
    stems = {_frame_path(t).stem for t in keep}
    for f in list(folder.iterdir()) if folder.is_dir() else ():
        if f.stem not in stems:
            try:
                f.unlink()
            except OSError:
                pass


def _fill(wanted):
    """Ask nowCOAST for the past pictures to play not held yet, one at a
    time with a pause between, and let go of those no longer wanted. One
    fill at a time; it stops at the first failure, keeping what it has, and
    while the unit is busy with somebody, and the next look takes it up."""
    from . import activity

    if not _filling.acquire(blocking=False):
        return
    try:
        _prune(wanted)
        for when in wanted:
            path = _frame_path(when)
            if when == _load()["time"] or path.exists():
                continue
            doing = activity.busy()
            if doing:
                log.info("Clouds: the past pictures for the movement wait while the unit is busy (%s)", doing)
                return
            try:
                body = _get(MAP.format(time=when))
                _check(body)
            except Exception as exc:
                log.warning("Clouds: nowCOAST did not answer for the picture at %s (%s); the movement plays "
                            "the ones held", when, str(exc) or exc.__class__.__name__)
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            time.sleep(MOVE_PAUSE_S)
    finally:
        _filling.release()


def filling():
    """Whether pictures to play are still to come: chosen, and not all held."""
    s = _load()
    return bool(s["frames"]) and len(frames()) < len(s["frames"])


def frames():
    """The pictures held to play, oldest first, ending with the newest; []
    when the movement is off or there is no picture."""
    s = _load()
    if not s["time"] or not s["frames"]:
        return []
    return [t for t in s["frames"] if t == s["time"] or _frame_path(t).exists()]


def held():
    """When the picture held was made, or None. Asks nothing."""
    return _load()["time"]


def current(now=None, movement=False):
    """The newest picture held - asking nowCOAST when twenty minutes have
    passed (five after a failure), and asking for the picture only when
    there is a newer one. With the movement on, the past pictures listed in
    the same capabilities are asked for behind the page (_fill); switched
    on, the capabilities are read at once. {ok, time, age_minutes, error,
    failing_since}."""
    now = now or time.time()
    s = _load()
    wait = RETRY_S if s["error"] else EVERY_S
    due = now - max(s["fetched"], s["tried"]) >= wait
    if movement and s["frames"] is None and now - s["tried"] >= RETRY_S:
        due = True
    if not movement and s["frames"] is not None:
        s["frames"] = None
        _prune(())
        if s["time"]:
            _save(s)
    if due:
        s["tried"] = now
        try:
            caps = _get(CAPS, gzip_ok=True).decode("utf-8", "replace")
            newest = latest_time(caps)
            if not newest:
                raise ValueError("nowCOAST's capabilities gave no time for the cloud mosaic")
            if newest != s["time"]:
                body = _get(MAP.format(time=newest))
                _check(body)
                STORE.mkdir(parents=True, exist_ok=True)
                picture = _paths()[0]
                if movement and s["time"] and picture.exists():
                    # The picture passed is a past frame now, kept rather
                    # than asked for again.
                    _frame_path(s["time"]).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(picture, _frame_path(s["time"]))
                picture.write_bytes(body)
                s["time"] = newest
            s.update(fetched=now, error=None, failing_since=None)
            if movement:
                held = [t for t in radar.all_times(caps) if radar._stamp(t) <= radar._stamp(newest)]
                s["frames"] = sorted(set(held + [newest]), key=radar._stamp)[-MOVE_MOST:]
            _save(s)
            if movement:
                _start(_fill, list(s["frames"]))
        except Exception as exc:
            s["error"] = str(exc) or exc.__class__.__name__
            s["failing_since"] = s["failing_since"] or now
            log.warning("Clouds: nowCOAST did not answer (%s); %s", s["error"],
                        "keeping the picture from %s" % s["time"] if s["time"] else "there is no picture yet")
    out = {"ok": s["time"] is not None, "time": s["time"], "error": s["error"],
           "failing_since": datetime.fromtimestamp(s["failing_since"], timezone.utc).isoformat(timespec="minutes")
           if s["failing_since"] else None}
    if s["time"]:
        made = datetime.fromisoformat(s["time"].replace("Z", "+00:00"))
        out["age_minutes"] = max(0, round((now - made.timestamp()) / 60))
    return out


def cloud(values):
    """How opaque the cloud is for each infrared brightness (0-255): none
    where there is no picture or it is warm, rising to whole at WHITE."""
    import numpy as np

    v = np.asarray(values, dtype=float)
    alpha = np.clip((v - CLEAR) / (WHITE - CLEAR), 0.0, 1.0) ** 0.8
    alpha[v < NO_DATA] = 0.0
    return np.round(alpha * 255).astype(np.uint8)


def layer(when):
    """A picture held as a layer of cloud: white, its opacity the cloud's,
    as a PNG the size of the picture. Made once a picture: the newest's
    kept in memory, a past one's on disk beside it."""
    import numpy as np
    from PIL import Image

    if when in _layer:
        return _layer[when]
    newest = when == _load()["time"]
    kept = None if newest else _frame_path(when, ".png")
    if kept is not None and kept.exists():
        return kept.read_bytes()
    with Image.open(_paths()[0] if newest else _frame_path(when)) as im:
        gray = np.asarray(im.convert("L"))
    rgba = np.full(gray.shape + (4,), 255, dtype=np.uint8)
    rgba[:, :, 3] = cloud(gray)
    out = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(out, "PNG")
    if kept is not None:
        kept.write_bytes(out.getvalue())
        return out.getvalue()
    _layer.clear()
    _layer[when] = out.getvalue()
    return _layer[when]
