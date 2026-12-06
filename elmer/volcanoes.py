"""Volcanoes: the US volcanoes the US Geological Survey has raised above
normal, for the station clock.

For the same two reasons as the earthquakes (quakes.py; Scott, 2026-12-06),
more rarely: an eruption can cut a place off and ground its aircraft, and
a station that is up and knows which band reaches there can be the one
that is reached; and ash falls where people live.

The USGS's volcano observatories - Alaska, Hawaii, the Cascades,
California, Yellowstone and the Northern Mariana Islands - each give a
volcano two ratings, and change them with a notice (USGS, "Alert Level
System"):

- an alert level for the people on the ground: NORMAL, ADVISORY, WATCH,
  WARNING;
- an aviation color code for the aircraft above: GREEN, YELLOW, ORANGE,
  RED.

The list asked for (ELEVATED) is every US volcano above NORMAL and GREEN,
a few KB, every thirty minutes at most: the whole list, so it says nothing
about where the unit is. The clock marks YELLOW (ADVISORY) and up on its
map; ORANGE or RED (WATCH or WARNING) gets a line in the sky panel and a
turn, with the band that carries the path from here now (quakes.far_reach).

One of the clock's pictures from outside: asked only when the operator has
switched those on and the volcanoes with them, only while the clock is
showing. A failure keeps what is held, with its age, and leaves a line in
the log. Worldwide eruptions wait: there is no equally simple public list.
Public domain.
"""
import json
import logging
import time
import urllib.request
from datetime import datetime, timezone

from . import geo

log = logging.getLogger("elmer")

ELEVATED = "https://volcanoes.usgs.gov/vsc/api/volcanoApi/elevated"
USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT_S = 20
EVERY_S = 1800           # the list, at most this often
RETRY_S = 300            # after a failure
NEAR_MI = 100            # a volcano this near says so first
KM_MI = 1.609344

# The two ratings side by side, one step each (USGS, "Alert Level System").
ALERT_RANK = {"NORMAL": 0, "ADVISORY": 1, "WATCH": 2, "WARNING": 3}
COLOR_RANK = {"GREEN": 0, "YELLOW": 1, "ORANGE": 2, "RED": 3}
MARKED = 1               # ADVISORY or YELLOW: marked on the map
TURN = 2                 # WATCH or ORANGE: a line and a turn
# Which observatory issued it, as the place it watches.
REGION = {"avo": "Alaska", "hvo": "Hawaii", "cvo": "the Cascades", "calvo": "California",
          "yvo": "Yellowstone", "nmi": "the Northern Mariana Islands"}

_state = {"list": None, "fetched": 0.0, "tried": 0.0, "error": None, "failing_since": None}


def _get(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return response.read()


def _utc(text):
    """The USGS's "2026-12-05 18:08:08", which is UTC, as ISO with its zone."""
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).isoformat(timespec="minutes")
    except (TypeError, ValueError):
        return None


def rank(v):
    """The higher of a volcano's two ratings, 0 (normal) to 3 (warning)."""
    return max(ALERT_RANK.get(v.get("alert") or "", 0), COLOR_RANK.get(v.get("color") or "", 0))


def parse(rows):
    """The USGS's list as [{name, vnum, lat, lon, alert, color, alert_prev,
    color_prev, synopsis, sent, changed, obs, region, url}]. A list that is
    not a list is refused; a volcano with no position is left out."""
    if not isinstance(rows, list):
        raise ValueError("the USGS's volcano list is not a list")
    out = []
    for r in rows:
        try:
            lat, lon = float(r["lat"]), float(r["long"])
        except (KeyError, TypeError, ValueError):
            continue
        synopsis = (r.get("noticeSynopsis") or "").strip()
        # "HVO Kilauea YELLOW/ADVISORY - The eruption ..." : the head repeats the rest.
        head, sep, rest = synopsis.partition(" - ")
        if sep and "/" in head and len(head) < 80:
            synopsis = rest.strip()
        obs = (r.get("obs") or "").lower()
        out.append({"name": r.get("vName") or "", "vnum": r.get("vnum") or "", "lat": lat, "lon": lon,
                    "alert": (r.get("alertLevel") or "").upper(), "color": (r.get("colorCode") or "").upper(),
                    "alert_prev": (r.get("alertLevelPrev") or "").upper(),
                    "color_prev": (r.get("colorCodePrev") or "").upper(),
                    "synopsis": synopsis, "sent": _utc(r.get("sentUtc")), "changed": _utc(r.get("codeChangeDate")),
                    "obs": obs, "region": REGION.get(obs, ""), "url": r.get("noticeUrl") or ""})
    return out


def current(now=None):
    """The list in hand, asking the USGS when it is time: {ok, volcanoes,
    age_minutes, error, failing_since}."""
    now = now or time.time()
    s = _state
    wait = RETRY_S if s["error"] else EVERY_S
    if now - max(s["fetched"], s["tried"]) >= wait:
        s["tried"] = now
        try:
            s["list"] = parse(json.loads(_get(ELEVATED).decode("utf-8", "replace")))
            s.update(fetched=now, error=None, failing_since=None)
        except Exception as exc:
            s["error"] = str(exc) or exc.__class__.__name__
            s["failing_since"] = s["failing_since"] or now
            log.warning("Volcanoes: the USGS did not answer (%s); %s", s["error"],
                        "keeping the list from %d minutes ago" % ((now - s["fetched"]) / 60)
                        if s["list"] is not None else "there is none in hand yet")
    out = {"ok": s["list"] is not None, "volcanoes": list(s["list"] or []), "error": s["error"],
           "failing_since": datetime.fromtimestamp(s["failing_since"], timezone.utc).isoformat(timespec="minutes")
           if s["failing_since"] else None}
    if s["list"] is not None:
        out["age_minutes"] = round((now - s["fetched"]) / 60)
    return out


def view(got, lat, lon, snap, unit=None, station=None):
    """What the clock shows, from current(): `marked`, every volcano at
    ADVISORY or YELLOW and up, for the map; `turn`, those at WATCH or ORANGE
    and up, highest first, then nearest, the first with the bands that
    carry the path from here now and the one its screen draws. Each with
    its distance and bearing from the QTH, and `near` within NEAR_MI."""
    from . import quakes
    located = lat is not None and lon is not None
    marked = []
    for v in got["volcanoes"]:
        level = rank(v)
        if level < MARKED:
            continue
        v = dict(v, rank=level)
        if located:
            km, bearing = geo.great_circle(lat, lon, v["lat"], v["lon"])
            v.update(km=round(km), bearing=round(bearing), near=km <= NEAR_MI * KM_MI)
        marked.append(v)
    turn = sorted((v for v in marked if v["rank"] >= TURN), key=lambda v: (-v["rank"], v.get("km") or 0))
    if turn and located and snap and snap.get("ok"):
        v = turn[0]
        v["reach"] = quakes.far_reach("volcano " + v["vnum"], lat, lon, snap, v["lat"], v["lon"], station=station)
        v["bands"] = [r["band"] for r in v["reach"]]
        v["band"] = v["bands"][0] if v["bands"] else None
    return {"marked": marked, "turn": [v["vnum"] for v in turn], "first": turn[0] if turn else None}
