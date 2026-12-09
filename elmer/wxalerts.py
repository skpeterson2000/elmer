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

Each alert carries a line of the NWS's own words on what it is about
(gist): a Special Weather Statement is otherwise only its name, and could be
about black ice or a squall line (Scott, 2026-12-08). The feed's `headline`
is the NWS's boilerplate ("Special Weather Statement issued December 8 at
3:31PM CST by NWS Grand Forks ND") and is not it. The line is, in order:
the forecaster's own headline (`NWSheadline`), unless it only repeats the
event and its times ("WIND ADVISORY REMAINS IN EFFECT UNTIL 4 PM PST
WEDNESDAY"); else the description's "* WHAT..." bullet, which warnings and
advisories open with; else a storm warning's "HAZARD..." line ("60 mph wind
gusts."); else the description's first sentence. The NWS
writes its headlines in capitals, hard to read from across a room, so they
are put in sentence case, with the days, the months, the zones of time and
the proper names the NWS writes in its own words, across the alerts in hand,
given their capitals back. Nothing more
is asked for it: it is in the alert already fetched.

One of the clock's pictures from outside: asked for only when the operator
has switched those on, only while the clock is showing, and no more often
than every two minutes. The NWS's own guidance for short-fused warnings is
once or twice a minute (weather.gov/disclaimer, "Know your data refresh
frequency"); every two is gentler, and its retries are no more often than
once a minute, as the same page asks. Public domain.
"""
import json
import logging
import re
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


GIST_CHARS = 160         # the most of the NWS's words a line carries (chosen)
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
# Kept in capitals: the hours, and the zones of time the NWS writes them in.
UPPER = {"AM", "PM", "NWS", "UTC", "EST", "EDT", "CST", "CDT", "MST", "MDT", "PST", "PDT", "AKST", "AKDT",
         "HST", "SST", "CHST"}


# Words that are in names - "the National Weather Service", "Estrella
# Mountain Park" - but are ordinary words in a headline: never given a capital.
GENERIC = {"national", "weather", "service", "county", "counties", "parish", "borough", "area", "areas", "valley",
           "mountain", "mountains", "river", "lake", "lakes", "park", "desert", "monument", "field", "station", "dam",
           "district", "village", "highway", "road", "route", "bay", "coast", "island", "islands", "north", "south",
           "east", "west", "northern", "southern", "eastern", "western", "central", "upper", "lower", "the", "and"}


def _proper(props_list):
    """The names the NWS writes with a capital in the middle of a sentence -
    "the Lewiston Area", "into northwest Minnesota", "Warning for... Maricopa
    County" - across the alerts given, by their lower case: what a headline
    in capitals put in sentence case should give its capitals back to. A
    word after a full stop, or first, is a sentence's, not a name, and the
    NWS's "..." leads into a list and is not a full stop. A word also
    written in lower case anywhere, or a GENERIC one, is not a name. The
    counties, parishes and boroughs an alert is for (`areaDesc`) are."""
    caps, lower, out = {}, set(), {}
    for props in props_list:
        start = True
        for token in (props.get("description") or "").split():
            core = token.strip("*.,;:!?()\"'")
            if re.fullmatch(r"[a-z]+", core):
                lower.add(core)
            elif not start and re.fullmatch(r"[A-Z][a-z]+", core):
                caps[core.lower()] = core
            # A bullet's first word starts a sentence too ("* Until 1100 PM MST.").
            start = token == "*" or bool(re.search(r"(?<!\.\.)[.!?][\"')]*$", token))
        for name in re.findall(r"([A-Z][a-z]+)\s+(?:County|Parish|Borough)\b", props.get("areaDesc") or ""):
            out[name.lower()] = name
    out.update({k: v for k, v in caps.items() if k not in lower and k not in GENERIC})
    return out


def sentence_case(text, proper=None):
    """Capitals as a sentence: the first word and each after a full stop
    capitalized, the rest in lower case, except the days, the months, the
    hours and zones of time (UPPER), a road's number ("I-94") and the names
    in `proper` (lower case -> as written)."""
    # "May" is a month only before a date: "MAY IMPACT" is the verb.
    names = {w.lower(): w for w in DAYS + MONTHS if w != "May"}
    names.update(proper or {})
    out, start = [], True
    for part in re.split(r"(\s+)", text.strip()):
        if not part or part.isspace():
            out.append(part)
            continue
        lead, core, tail = re.match(r"^(\W*)(.*?)(\W*)$", part).groups()
        low = core.lower()
        if core.upper() in UPPER or re.fullmatch(r"[A-Za-z]{1,3}-\d+[A-Za-z]?", core):
            word = core.upper()
        elif low in names:
            word = names[low]
        else:
            word = low
        if start and word:
            word = word[0].upper() + word[1:]
        out.append(lead + word + tail)
        if core:
            start = bool(re.search(r"[.!?]$", tail))
    return re.sub(r"\bmay(?=\s+\d)", "May", "".join(out))


def _cut(text):
    """At most GIST_CHARS, ending at a whole word."""
    text = " ".join(text.split())
    if len(text) <= GIST_CHARS:
        return text
    return text[:GIST_CHARS].rsplit(" ", 1)[0].rstrip(" ,;:.-") + "\u2026"


def _plain(text, proper):
    """The NWS's words, in sentence case if they came in capitals alone."""
    return sentence_case(text, proper) if not re.search(r"[a-z]", text) else text


def gist(props, names=None):
    """A line of the NWS's own words on what an alert is about: its
    headline unless that only repeats the event, else the "* WHAT..."
    bullet, else a storm warning's "HAZARD..." line, else the description's
    first sentence; "" when it has none. `names` are the proper names of
    the whole feed (_proper), the alert's own when not given."""
    event = (props.get("event") or "").upper()
    description = props.get("description") or ""
    proper = names if names is not None else _proper([props])
    for head in (props.get("parameters") or {}).get("NWSheadline") or []:
        head = (head or "").strip(" .")
        if head and event not in head.upper():
            return _cut(_plain(head, proper))
    what = re.search(r"\*\s*WHAT\.\.\.(.+?)(?:\n\s*\n|\n\s*\*|$)", description, re.S)
    if what:
        return _cut(_plain(" ".join(what.group(1).split()), proper))
    hazard = re.search(r"^HAZARD\.\.\.(.+?)(?:\n\s*\n|$)", description, re.S | re.M)
    if hazard:
        return _cut(_plain(" ".join(hazard.group(1).split()), proper))
    for para in re.split(r"\n\s*\n", description):
        text = " ".join(para.split())
        # "...HEAVY SNOW WEDNESDAY..." repeats a headline; ".A low pressure..." opens a synopsis;
        # "SVRPSR" is the product's code, and "...has issued a" leads into a bullet: no sentence.
        if not text or (text.startswith("...") and text.endswith("...")) or not re.search(r"[.!?]", text.strip(".")):
            continue
        text = _plain(text.lstrip(".* "), proper)
        first = re.match(r"(.+?[.!?])(?=\s+[A-Z]|$)", text)
        return _cut(first.group(1) if first else text)
    return ""


def parse(geojson):
    """The feed's alerts as [{id, event, severity, headline, what, onset,
    ends, same, polygon, sender}]: `what` the NWS's line on what it is
    about (gist), `ends` is when it stops (its end, or failing
    that its expiry), `polygon` the outer ring as [[lon, lat], ...] when the
    alert has an area of its own, else None."""
    out = []
    features = (geojson or {}).get("features") or []
    names = _proper([f.get("properties") or {} for f in features])
    for feature in features:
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
                    "what": gist(p, names),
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
