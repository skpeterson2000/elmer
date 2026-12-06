"""GDACS: the disasters of the whole world that the Global Disaster Alert
and Coordination System rates orange or red, for the station clock's
alerts panel.

GDACS is a cooperation of the United Nations and the European
Commission's Joint Research Centre. It covers what no US source here does:
a flood in South Asia, a cyclone in the Bay of Bengal, a wildfire in the
Mediterranean, an eruption in Indonesia - places where a disaster leaves
people with radio, and where a station that knows which band reaches them
now can be the one that is reached (docs/plans/alerts.md, phase 3; Scott,
2026-12-06).

**What is asked.** Its event list, `gdacsapi/api/events/geteventlist/
SEARCH`, for every hazard but droughts, orange and red, of the last
WINDOW_DAYS days: earthquakes, tropical cyclones, floods, volcanoes and
wildfires. Droughts are left out: slow to come, and long past where a
station helps (Scott, 2026-12-06). The question is the whole world's and
the dates; nothing in it says where the unit is. A few KB, with no
validators to make a repeat cheaper, so every EVERY_S at most. It answers
204, with nothing, when there is nothing orange or red, which is "nothing
out" and not a failure.

**Its levels are its own, and automatic.** GDACS says so in its terms:
its notifications "are automatic, produced by algorithms and not reviewed
by human experts before being issued", and are "not meant to substitute
nor to override any official information or alert message from local or
national disaster management authorities." The Station clock page says
this. An event's level is its overall one (`alertlevel`), the color GDACS
gives the event in its own words ("Red Tropical Cyclone MURASU-26 in
India"), and not only that of its latest episode.

**The same event twice.** GDACS's quakes are the USGS's, its cyclones the
NHC's and the WMO's centers', its eruptions sometimes the USGS's; the
alerts panel puts GDACS's color on the line it already has (alerts.py)
rather than a second one.

**Slow.** Its API took 24 to 40 seconds twice on 2026-12-06, so it is
asked behind the page, in its own thread with a TIMEOUT_S timeout, one at
a time, and the page is given what is held.

One of the clock's pictures from outside: asked only when the operator has
switched those on and GDACS with them, only while the clock is showing. A
failure keeps what is held, with its age, and leaves a line in the log.
CC BY 4.0: every line is credited "GDACS", and NOTICE says so.
"""
import gzip
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from . import geo

log = logging.getLogger("elmer")

SITE = "https://www.gdacs.org"
LIST = SITE + "/gdacsapi/api/events/geteventlist/SEARCH"
HAZARDS = ("EQ", "TC", "FL", "VO", "WF")       # every hazard but droughts (DR)
LEVELS = {"Orange": 2, "Red": 3}               # GDACS's own alertscore
WORDS = {"EQ": "Earthquake", "TC": "Tropical cyclone", "FL": "Flood", "VO": "Eruption", "WF": "Wildfire"}
USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT_S = 60
EVERY_S = 1800
RETRY_S = 600
WINDOW_DAYS = 7          # an event whose latest episode is this recent (chosen)
SKEW_S = 120

_state = {"events": None, "fetched": 0.0, "tried": 0.0, "error": None, "failing_since": None}
_asking = threading.Lock()


def address(now):
    """The question, for the last WINDOW_DAYS days to tomorrow (UTC): the
    whole world's, never the unit's."""
    day = datetime.fromtimestamp(now, timezone.utc).date()
    return (LIST + "?eventlist=" + ";".join(HAZARDS) + "&alertlevel=Orange;Red&fromDate=" +
            (day - timedelta(days=WINDOW_DAYS)).isoformat() + "&toDate=" + (day + timedelta(days=1)).isoformat())


def _get(url):
    """The body, gunzipped; b"" for a 204."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip",
                                                   "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        body = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        return b"" if response.status == 204 else body


def _utc(text):
    """GDACS's "2026-11-01T00:00:00", which is UTC, as a timestamp."""
    try:
        at = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).timestamp()


def parse(body):
    """The event list as [{id, hazard, name, title, level, color, words,
    country, lat, lon, start, end, url}]. An empty body is no events; a
    body not in its shape is refused."""
    if not body.strip():
        return []
    data = json.loads(body.decode("utf-8", "replace"))
    if not isinstance(data, dict) or not isinstance(data.get("features"), list):
        raise ValueError("GDACS's event list is not in the shape it was")
    out = []
    for f in data["features"]:
        p = (f or {}).get("properties") or {}
        try:
            lon, lat = (float(x) for x in f["geometry"]["coordinates"][:2])
        except (KeyError, TypeError, ValueError):
            continue
        hazard, color = p.get("eventtype"), p.get("alertlevel")
        start, end = _utc(p.get("fromdate")), _utc(p.get("todate"))
        if hazard not in HAZARDS or color not in LEVELS or start is None:
            continue
        words = re.sub(r"\s+", " ", (p.get("severitydata") or {}).get("severitytext") or "").strip()
        if re.fullmatch(r"Magnitude 0(\.0*)?", words):       # GDACS's floods and fires say this: nothing
            words = ""
        # Its own text of the countries, which is fuller than its list of them (Melissa's lacks the Bahamas).
        country = re.sub(r"\s+", " ", p.get("country") or "").strip() or ", ".join(
            c.get("countryname") for c in p.get("affectedcountries") or [] if c.get("countryname"))
        out.append({"id": "%s %s" % (hazard, p.get("eventid")), "hazard": hazard,
                    "name": (p.get("eventname") or "").strip(),
                    "title": re.sub(r"\s+", " ", p.get("name") or WORDS[hazard]).strip(),
                    "level": LEVELS[color], "color": color.lower(), "words": words,
                    "country": country,
                    "lat": lat, "lon": lon, "start": start, "end": end if end is not None else start,
                    "url": (p.get("url") or {}).get("report") or SITE})
    return out


def _ask(now):
    """Ask GDACS for the list, keeping what is held when it does not answer."""
    s = _state
    s["tried"] = now
    try:
        s["events"] = parse(_get(address(now)))
        s.update(fetched=now, error=None, failing_since=None)
    except Exception as exc:
        s["error"] = str(exc) or exc.__class__.__name__
        s["failing_since"] = s["failing_since"] or now
        log.warning("GDACS did not answer (%s); %s", s["error"],
                    "keeping its list from %d minutes ago" % ((now - s["fetched"]) / 60)
                    if s["events"] is not None else "there is none in hand yet")


def _due(now):
    s = _state
    return now - max(s["fetched"], s["tried"]) >= (RETRY_S if s["error"] else EVERY_S)


def current(now=None, wait=False):
    """The events standing, asking GDACS behind the page when it is time:
    {ok, events, age_minutes, error, failing_since}. With `wait`, the
    asking is done before this answers (the tests, the guide's figures)."""
    now = now or time.time()
    if _due(now) and (_asking.acquire(timeout=TIMEOUT_S + 5) if wait else _asking.acquire(blocking=False)):
        _state["tried"] = now          # one question at a time, however often the page asks

        def work():
            try:
                _ask(now)
            finally:
                _asking.release()
        if wait:
            work()
        else:
            threading.Thread(target=work, name="gdacs", daemon=True).start()
    s = _state
    events = [e for e in s["events"] or [] if now - WINDOW_DAYS * 86400 <= e["end"] and e["start"] <= now + SKEW_S]
    out = {"ok": s["events"] is not None, "events": sorted(events, key=lambda e: (-e["level"], -e["end"])),
           "error": s["error"],
           "failing_since": datetime.fromtimestamp(s["failing_since"], timezone.utc).isoformat(timespec="minutes")
           if s["failing_since"] else None}
    if s["events"] is not None:
        out["age_minutes"] = round((now - s["fetched"]) / 60)
    return out


def view(got, lat, lon):
    """The events, each with its times as ISO and its distance and bearing
    from the QTH when there is one."""
    out = []
    for e in got["events"]:
        e = dict(e, when=datetime.fromtimestamp(e["start"], timezone.utc).isoformat(timespec="minutes"),
                 latest=datetime.fromtimestamp(e["end"], timezone.utc).isoformat(timespec="minutes"))
        if lat is not None and lon is not None:
            km, bearing = geo.great_circle(lat, lon, e["lat"], e["lon"])
            e.update(km=round(km), bearing=round(bearing))
        out.append(e)
    return {"events": out}
