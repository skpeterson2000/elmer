"""Tsunamis: the warnings, advisories, watches and threat messages of the
two US Tsunami Warning Centers, for the station clock's alerts panel.

The National Tsunami Warning Center in Palmer, Alaska (NTWC, "PAAQ"), and
the Pacific Tsunami Warning Center in Honolulu (PTWC, "PHEB") are NOAA's,
and the official US warning centers. A tsunami that has reached a coast
leaves its people with what a quake leaves them, and a station that knows
which band reaches there now can be the one that is reached (docs/plans/
alerts.md, phase 2; Scott, 2026-12-06).

**Which bulletins.** Each center's Atom feed holds only its latest
bulletin, and after the Rat Islands quake of 2026-11-30 the PTWC sent a
threat message and two information statements within two and a half
minutes: a feed asked every two minutes could have missed the threat
message altogether. So the list read is the one tsunami.gov's own page of
previous messages is built from, `events/js/previous.js`: every bulletin
of the last weeks, both centers, a JavaScript object literal of about
16 KB that answers If-Modified-Since with 304, asked every two minutes at
most. Each new bulletin of the last day is then read once, as its CAP file
(a few KB), for what the list does not say: its level, its status, and
when it expires.

**What a bulletin says**, in the centers' own words (tsunami.gov, "Tsunami
Message Definitions"):

- a warning: "a tsunami with the potential to generate widespread
  inundation is imminent, expected, or occurring";
- an advisory: "a tsunami with the potential to generate strong currents or
  waves dangerous to those in or very near the water is imminent, expected,
  or occurring";
- a watch: "a tsunami may later impact the watch area";
- an information statement: "In most cases, information statements are
  issued to indicate there is no threat of a destructive basin-wide tsunami
  and to prevent unnecessary evacuations" - not an alert, and not listed;
- a threat message: the PTWC's to the national authorities of the Pacific
  and the Caribbean, "when a potential or confirmed tsunami is forecast to
  affect some or all coasts within those systems". Its CAP says only
  "Tsunami Undetermined" with the headline "PTWC TSUNAMI THREAT MESSAGE";
  the final one has no info block at all, so for that one the bulletin's
  own text is read for "FINAL".

Only CAP status Actual counts: an exercise or a test raises nothing. A
cancellation ends what it cancels. The products of one event - NTWC's
public message for Alaska and the West Coast, the PTWC's for Hawaii, for
the Pacific, for the Caribbean - each stand until their next bulletin, and
the event is as high as the highest still standing and not expired. A
threat message carries no expiry, and stands for NO_EXPIRY_S (chosen).

**Here.** A warning or advisory for the QTH's own coast also comes as an
NWS weather alert for the QTH's counties (wxalerts), "Tsunami Warning" or
"Tsunami Advisory", and the alerts panel puts it first from there.

One of the clock's pictures from outside: asked only when the operator has
switched those on and the tsunamis with them, only while the clock is
showing. Neither the list nor a bulletin says anything about the unit. A
failure keeps what is held, with its age, and leaves a line in the log.
Public domain.
"""
import gzip
import logging
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import formatdate
from xml.etree import ElementTree

from . import geo

log = logging.getLogger("elmer")

SITE = "https://www.tsunami.gov"
LIST = SITE + "/events/js/previous.js"
USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT_S = 20
EVERY_S = 120            # the list, at most this often
RETRY_S = 120            # after a failure
RECENT_S = 24 * 3600     # bulletins this recent are read
NO_EXPIRY_S = 6 * 3600   # a bulletin with no expiry of its own stands this long (chosen)
READ_A_CALL = 8          # bulletins read in one call at most, the newest first
SAME_KM = 100            # two centers' events this near ...
SAME_S = 3600            # ... and this near in time are one event (chosen)
SKEW_S = 120             # a bulletin this far ahead of the unit's clock still counts
CENTERS = {"PAAQ": "NTWC", "PHEB": "PTWC"}
CAP = "{urn:oasis:names:tc:emergency:cap:1.2}"

# The levels, highest last; a bulletin of level 0 ends what it updates.
LEVELS = {"Tsunami Warning": 3, "Tsunami Advisory": 2, "Tsunami Watch": 1}
THREAT = 3
WORDS = {3: "Tsunami Warning", 2: "Tsunami Advisory", 1: "Tsunami Watch"}

_state = {"list": None, "fetched": 0.0, "tried": 0.0, "error": None, "failing_since": None, "modified": None}
_read = {}       # bulletin key -> what it says, read once


def _get(url, modified=None):
    """The body, gunzipped, and its Last-Modified; (None, modified) when
    the server says it has not changed since `modified`."""
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    if modified:
        headers["If-Modified-Since"] = modified
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            body = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return body, response.headers.get("Last-Modified") or formatdate(usegmt=True)
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return None, modified
        raise


def _utc(text):
    """tsunami.gov's "2026-11-30 03:14:19.0", which is UTC, as a timestamp."""
    try:
        return datetime.strptime(text.split(".")[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except (AttributeError, ValueError):
        return None


_ITEM = re.compile(r"'(\w+)'\s*:\s*('(?:[^'\\]|\\.)*'|-?[\d.]+)")


def parse_list(text):
    """previous.js as [{key, center, twc, wmo, event, number, issued, origin,
    lat, lon, mag, place, url}], newest first. A list with no bulletins in
    it at all is refused, as a page that has changed its shape would be."""
    out = []
    for block in re.findall(r"\{([^{}]*)\}", text):
        d = {}
        for k, v in _ITEM.findall(block):
            d[k] = v[1:-1].replace("\\'", "'") if v.startswith("'") else v
        try:
            issued = _utc(d["issueTime"])
            lat, lon = float(d["lat"]), float(d["lon"])
            twc, wmo, path = d["TWCID"], d["WMOID"], d["URL"]
        except (KeyError, ValueError):
            continue
        if issued is None or not re.fullmatch(r"[A-Z]{4}", twc) or not re.fullmatch(r"[A-Z0-9]{6}", wmo) \
                or not path.startswith("/events/"):
            continue
        try:
            mag = float(d.get("magnitude"))
        except (TypeError, ValueError):
            mag = None
        out.append({"key": path.rstrip("/") + "/" + wmo, "twc": twc, "center": CENTERS.get(twc, twc), "wmo": wmo,
                    "event": twc + " " + (d.get("id") or ""), "number": int(float(d.get("bulletinNumber") or 0)),
                    "issued": issued, "origin": _utc(d.get("originTime") or ""), "lat": lat, "lon": lon, "mag": mag,
                    "place": " ".join((d.get("quakeLocation") or "").split()),
                    "url": SITE + path.rstrip("/") + "/" + wmo + "/" + wmo + ".txt"})
    if "prevEvents" not in text and not out:
        raise ValueError("tsunami.gov's list of messages is not in the shape it was")
    return sorted(out, key=lambda b: -b["issued"])


def _iso_ts(text):
    try:
        return datetime.fromisoformat((text or "").strip()).timestamp()
    except ValueError:
        return None


def parse_cap(xml):
    """A bulletin's CAP file as {status, msg, event, level, headline, area,
    sent, expires}: `level` 3, 2 or 1 for a warning (or a threat message),
    an advisory or a watch, 0 for the rest, and None when it has no info
    block to say."""
    root = ElementTree.fromstring(xml)
    text = lambda el, tag: ((el.findtext(CAP + tag) if el is not None else None) or "").strip()  # noqa: E731
    info = root.find(CAP + "info")
    out = {"status": text(root, "status"), "msg": text(root, "msgType"), "sent": _iso_ts(text(root, "sent")),
           "event": text(info, "event"), "headline": " ".join(text(info, "headline").split()),
           "expires": _iso_ts(text(info, "expires")),
           "area": " ".join(text(info.find(CAP + "area") if info is not None else None, "areaDesc").split())}
    if info is None:
        out["level"] = None
    elif out["event"] in LEVELS:
        out["level"] = LEVELS[out["event"]]
    elif "THREAT MESSAGE" in out["headline"].upper():
        out["level"] = 0 if "FINAL" in out["headline"].upper() else THREAT
    else:
        out["level"] = 0
    if out["msg"] == "Cancel":
        out["level"] = 0
    return out


def threat_text(text):
    """A threat message's level from its own words, when its CAP has none:
    the final one ends it."""
    upper = text.upper()
    if "FINAL TSUNAMI THREAT MESSAGE" in upper:
        return 0
    return THREAT if "TSUNAMI THREAT MESSAGE" in upper else 0


def _read_bulletin(b):
    """What one bulletin says, from its CAP file (and, for a threat message
    with no info block, its text)."""
    base = SITE + b["key"].rsplit("/", 1)[0] + "/" + b["wmo"] + "/"
    body, _ = _get(base + b["twc"] + "CAP.xml")
    got = parse_cap(body)
    if got["level"] is None:
        text, _ = _get(base + b["wmo"] + ".txt")
        got["level"] = threat_text(text.decode("utf-8", "replace"))
    return got


def _ask(now):
    s = _state
    wait = RETRY_S if s["error"] else EVERY_S
    if now - max(s["fetched"], s["tried"]) >= wait:
        s["tried"] = now
        try:
            body, modified = _get(LIST, s["modified"] if s["list"] is not None else None)
            if body is not None:
                s["list"] = parse_list(body.decode("utf-8", "replace"))
            s.update(fetched=now, modified=modified, error=None, failing_since=None)
        except Exception as exc:
            s["error"] = str(exc) or exc.__class__.__name__
            s["failing_since"] = s["failing_since"] or now
            log.warning("Tsunamis: tsunami.gov did not answer (%s); %s", s["error"],
                        "keeping the list from %d minutes ago" % ((now - s["fetched"]) / 60)
                        if s["list"] is not None else "there is none in hand yet")
    if s["list"] is None:
        return
    # The bulletins not read yet, at every call rather than with the list:
    # after the Rat Islands quake the warning came behind three information
    # statements, and waited a whole turn of the list for them.
    unread = [b for b in s["list"] if b["key"] not in _read and now - RECENT_S <= b["issued"] <= now + SKEW_S]
    for b in unread[:READ_A_CALL]:
        try:
            _read[b["key"]] = _read_bulletin(b)
        except Exception as exc:
            # Read again at the next call: a bulletin not read is not taken
            # to say nothing, and does not hold up the ones behind it.
            log.warning("Tsunamis: %s's bulletin %s could not be read (%s); trying again next time",
                        b["center"], b["key"], str(exc) or exc.__class__.__name__)
    for key in [k for k in _read if not any(b["key"] == k for b in s["list"])]:
        del _read[key]


def standing(bulletins, read, now):
    """The events with something standing: for each, every product's latest
    bulletin that has been read, its level if it is Actual, above 0, and
    not expired. [{event, center, level, products, place, mag, lat, lon,
    origin, issued, headline, area, url}], the highest first."""
    latest = {}
    for b in bulletins:                       # newest first
        if b["key"] not in read or b["issued"] > now + SKEW_S:
            continue
        product = (b["event"], b["wmo"])
        if product not in latest:
            latest[product] = (b, read[b["key"]])
    events = {}
    for (event, _), (b, said) in latest.items():
        if said.get("status") != "Actual" or not said.get("level"):
            continue
        ends = said.get("expires") or (said.get("sent") or b["issued"]) + NO_EXPIRY_S
        if ends <= now:
            continue
        e = events.setdefault(event, {"event": event, "center": b["center"], "level": 0, "products": [],
                                      "place": b["place"], "mag": b["mag"], "lat": b["lat"], "lon": b["lon"],
                                      "origin": b["origin"], "issued": b["issued"]})
        e["products"].append(b["wmo"])
        e["issued"] = max(e["issued"], b["issued"])
        if said["level"] > e["level"] or (said["level"] == e["level"] and not e.get("headline")):
            e.update(level=said["level"], headline=said.get("headline") or "", area=said.get("area") or "",
                     url=b["url"], threat=said["level"] == THREAT and said.get("event") not in LEVELS)
    # A center's own warning names the line before a threat message of the
    # same level: it is the one with a coast in it.
    return sorted(events.values(), key=lambda e: (-e["level"], bool(e.get("threat")), -e["issued"]))


def together(events):
    """The two centers' events for one quake, as one: those within SAME_KM
    and SAME_S of each other's origin, the highest level kept, and every
    center named."""
    out = []
    for e in events:
        for o in out:
            near = geo.great_circle(o["lat"], o["lon"], e["lat"], e["lon"])[0] <= SAME_KM
            if near and abs((o["origin"] or 0) - (e["origin"] or 0)) <= SAME_S:
                if e["center"] not in o["centers"]:
                    o["centers"].append(e["center"])
                break
        else:
            out.append(dict(e, centers=[e["center"]]))
    return out


def current(now=None):
    """The events standing now, asking tsunami.gov when it is time: {ok,
    events, age_minutes, error, failing_since}."""
    now = now or time.time()
    _ask(now)
    s = _state
    events = together(standing(s["list"] or [], _read, now)) if s["list"] is not None else []
    out = {"ok": s["list"] is not None, "events": events, "error": s["error"],
           "failing_since": datetime.fromtimestamp(s["failing_since"], timezone.utc).isoformat(timespec="minutes")
           if s["failing_since"] else None}
    if s["list"] is not None:
        out["age_minutes"] = round((now - s["fetched"]) / 60)
    return out


def view(got, lat, lon):
    """The events, each with its words, its time as ISO, and its distance
    and bearing from the QTH when there is one."""
    out = []
    for e in got["events"]:
        e = dict(e, words="PTWC tsunami threat message" if e.get("threat") else WORDS[e["level"]],
                 when=datetime.fromtimestamp(e["origin"] or e["issued"], timezone.utc).isoformat(timespec="minutes"))
        if lat is not None and lon is not None:
            km, bearing = geo.great_circle(lat, lon, e["lat"], e["lon"])
            e.update(km=round(km), bearing=round(bearing))
        out.append(e)
    return {"events": out}
