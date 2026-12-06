"""Weather warnings for the QTH: the ones its NOAA Weather Radio would sound.

The station clock says in a line of its sky panel when a watch, warning or
advisory is out for the counties of the QTH's weather radio transmitter
(nwr.choose), and whether a storm warning's own area is over the QTH. A
warning over the QTH is when a SKYWARN net comes up and when an operator
thinks about the antennas, so it is worth its line.

It is asked of the National Weather Service's alerts feed, by state only:

    api.weather.gov/alerts/active?area=MN&status=actual

and matched to the QTH here, on the unit: an alert is watched when it
carries one of the transmitter's counties' SAME codes, as a weather radio
set to sound everything its transmitter sends would sound it. Storm-based
warnings (tornado, severe thunderstorm, flash flood, a special marine
warning) also carry their polygon, and the QTH is tested against it. The
rest name the NWS forecast zones or counties they are for, by UGC code, and
the QTH is tested against those areas as the NWS draws them, which ship with
the program (elmer/static/maps/alert-areas.json, tools/alertareas.py) - so a
dense fog advisory says whether it is over the QTH too, and the clock can
shade where it is.
Nothing about where the station is goes with the request: the state, or
the two or three states a transmitter's counties span, is all it says.

One of the clock's pictures from outside: asked for only when the operator
has switched those on, only while the clock is showing, and no more often
than every two minutes. The NWS's own guidance for short-fused warnings is
once or twice a minute (weather.gov/disclaimer, "Know your data refresh
frequency"); every two is gentler, and its retries are no more often than
once a minute, as the same page asks. Public domain.
"""
import json
import logging
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("elmer")

URL = "https://api.weather.gov/alerts/active?area={area}&status=actual"
USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT_S = 15
EVERY_S = 120
RETRY_S = 60
# The NWS's own severities, worst first; a warning over the QTH comes before
# one only in the transmitter's area.
SEVERITY = {"Extreme": 0, "Severe": 1, "Moderate": 2, "Minor": 3}

_state = {}       # area -> {"alerts", "fetched", "tried", "error", "failing_since"}

# The NWS's zones and counties, by UGC code, as the clock draws them.
AREAS = Path(__file__).resolve().parent / "static" / "maps" / "alert-areas.json"
_areas = None     # {"z": {code: rings}, "c": {code: rings}}, read the first time it is wanted
_rings = {}       # code -> rings of [lon, lat], decoded the first time it is wanted


def parse(geojson):
    """The feed's alerts as [{id, event, severity, headline, onset, ends,
    same, polygon, sender}]: `ends` is when it stops (its end, or failing
    that its expiry), `polygon` the outer ring as [[lon, lat], ...] when the
    alert has an area of its own, else None."""
    out = []
    for feature in (geojson or {}).get("features") or []:
        p = feature.get("properties") or {}
        if not p.get("event"):
            continue
        geometry = feature.get("geometry") or {}
        rings = []
        if geometry.get("type") == "Polygon":
            rings = [geometry["coordinates"][0]]
        elif geometry.get("type") == "MultiPolygon":
            rings = [poly[0] for poly in geometry["coordinates"]]
        out.append({"id": p.get("id") or feature.get("id"), "event": p["event"],
                    "severity": p.get("severity") or "Unknown", "headline": p.get("headline") or "",
                    "onset": p.get("onset") or p.get("effective"), "ends": p.get("ends") or p.get("expires"),
                    "same": list((p.get("geocode") or {}).get("SAME") or []),
                    "ugc": list((p.get("geocode") or {}).get("UGC") or []),
                    "polygon": rings or None, "sender": p.get("senderName") or ""})
    return out


def _inside(lat, lon, ring):
    """Whether a place is inside a ring of [lon, lat] points (even-odd)."""
    inside, j = False, len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def area_rings(code):
    """A zone's or county's outline as rings of [lon, lat], from the areas
    that ship with the program; [] for a code they do not have. Written in
    whole hundredths of a degree, each point the step from the last."""
    global _areas
    if code in _rings:
        return _rings[code]
    if _areas is None:
        try:
            _areas = json.loads(AREAS.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.warning("Weather warnings: the zones' and counties' outlines could not be read (%s)", exc)
            _areas = {}
    kind = code[2:3].lower() if len(code) == 6 else ""
    out = []
    for flat in (_areas.get(kind) or {}).get(code, []):
        x, y, ring = flat[0], flat[1], [[flat[0] / 100, flat[1] / 100]]
        for i in range(2, len(flat), 2):
            x, y = x + flat[i], y + flat[i + 1]
            ring.append([x / 100, y / 100])
        out.append(ring)
    _rings[code] = out
    return out


def _when(iso):
    try:
        return datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None


def watched(alerts, codes, lat, lon, now=None):
    """The alerts a weather radio on this transmitter would sound - those
    naming one of `codes`, the transmitter's counties' SAME codes - that have
    not ended, each with `over`: True when its area covers the QTH, False
    when it does not, None when there is no area to tell by. Its area is its
    own polygon when it has one, else the zones and counties it names, as
    the NWS draws them; a polygon is tested by the even-odd rule, and a
    zone's rings together, so a hole in it is a hole. Over the QTH first,
    then the worst."""
    now = now or datetime.now(timezone.utc)
    codes = set(codes)
    out = []
    for a in alerts:
        if not codes.intersection(a["same"]):
            continue
        ends = _when(a["ends"])
        if ends is not None and ends <= now:
            continue
        over = None
        if lat is not None and lon is not None:
            if a["polygon"]:
                over = any(_inside(lat, lon, ring) for ring in a["polygon"])
            else:
                areas = [area_rings(code) for code in a.get("ugc") or []]
                if any(areas):
                    over = any(sum(_inside(lat, lon, ring) for ring in rings) % 2 == 1 for rings in areas)
        out.append(dict(a, over=over))
    out.sort(key=lambda a: (a["over"] is not True, SEVERITY.get(a["severity"], 4), a["ends"] or ""))
    return out


def _fetch(area):
    request = urllib.request.Request(URL.format(area=urllib.parse.quote(area, safe=",")), headers={
        "User-Agent": USER_AGENT, "Accept": "application/geo+json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return json.loads(response.read().decode("utf-8", "replace"))


def current(states, now=None):
    """The alerts out for these states (postal codes), asking the NWS again
    when two minutes have passed (one after a failure). A failed ask keeps
    the last answer, with its age, and leaves a line in the log."""
    now = now or time.time()
    area = ",".join(sorted({s.upper() for s in states if s}))
    if not area:
        return {"ok": False, "error": "no state", "alerts": []}
    s = _state.setdefault(area, {"alerts": None, "fetched": 0.0, "tried": 0.0, "error": None,
                                 "failing_since": None})
    wait = RETRY_S if s["error"] else EVERY_S
    if now - max(s["fetched"], s["tried"]) >= wait:
        s["tried"] = now
        try:
            s.update(alerts=parse(_fetch(area)), fetched=now, error=None, failing_since=None)
        except Exception as exc:
            s["error"] = str(exc) or exc.__class__.__name__
            s["failing_since"] = s["failing_since"] or now
            log.warning("Weather warnings: the National Weather Service did not answer for %s (%s); %s",
                        area, s["error"], "keeping the warnings from %d minutes ago" % ((now - s["fetched"]) / 60)
                        if s["alerts"] is not None else "there are none in hand yet")
    out = {"ok": s["alerts"] is not None, "area": area, "error": s["error"], "alerts": s["alerts"] or [],
           "failing_since": datetime.fromtimestamp(s["failing_since"], timezone.utc).isoformat(timespec="minutes")
           if s["failing_since"] else None}
    if s["alerts"] is not None:
        out["age_minutes"] = round((now - s["fetched"]) / 60)
    return out
