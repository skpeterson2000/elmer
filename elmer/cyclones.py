"""Tropical cyclones: the storms the official centers have named, for the
station clock's alerts panel.

A hurricane or a typhoon takes down a coast's power and phones for days,
and its people are left with radio; a station that knows which band
reaches there now can be the one that is reached (docs/plans/alerts.md,
phase 2; Scott, 2026-12-06). Two sources, both whole-basin, so nothing
asked says where the unit is:

- **The National Hurricane Center** (NHC), the WMO's center for the
  Atlantic and the East Pacific, and with it the Central Pacific's in
  Honolulu: `CurrentStorms.json`, every storm it is advising on, with its
  class, its strongest winds, where it is, and whether wind watches or
  warnings are out for it (`windWatchesWarnings`, "null" when there are
  none, in the NHC's own reference for the file). It answers ETag and
  If-Modified-Since, and asks to be kept five minutes; asked every five at
  most.
- **The WMO's Severe Weather Information Centre** (severeweather.wmo.int),
  the storms in force from the official centers of every basin: Tokyo, New
  Delhi, La Réunion, Nadi, Melbourne, Wellington and the rest. Its list
  (`tc_inforce.json`, a few hundred bytes, with Last-Modified) gives a
  storm's name and center but not where it is, so for each storm that is
  not the NHC's, its own file (`tc_<id>.json`, a few KB gzipped) is read
  when its latest time changes, for its last position. Every thirty
  minutes at most. Its terms: "free for re-use by media or other websites",
  with the issuing center credited, which each line does.

Neither says which coast a warning is for. The NHC's says whether there
are any, and the line says so and links the advisory; a hurricane warning
over the QTH comes as an NWS weather alert for the QTH's counties
(wxalerts), and the alerts panel puts it first from there.

One of the clock's pictures from outside: asked only when the operator has
switched those on and the cyclones with them, only while the clock is
showing. A failure keeps what is held, with its age, and leaves a line in
the log. The NHC's is public domain.
"""
import gzip
import json
import logging
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

from . import geo

log = logging.getLogger("elmer")

NHC = "https://www.nhc.noaa.gov/CurrentStorms.json"
WMO_LIST = "https://severeweather.wmo.int/json/tc_inforce.json"
WMO_STORM = "https://severeweather.wmo.int/json/tc_{sysid}.json"
USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT_S = 20
NHC_EVERY_S = 300        # the NHC's own max-age
WMO_EVERY_S = 1800
RETRY_S = 300
READ_A_CALL = 4          # WMO storm files read in one call at most

# The NHC's classes (its reference for CurrentStorms.json).
CLASSES = {"TD": "Tropical Depression", "STD": "Subtropical Depression", "TS": "Tropical Storm",
           "HU": "Hurricane", "STS": "Subtropical Storm", "PTC": "Post-tropical Cyclone",
           "TY": "Typhoon", "PC": "Potential Tropical Cyclone"}
# The Saffir-Simpson Hurricane Wind Scale's lower edges, in knots (NHC).
CATEGORY_KT = ((137, 5), (113, 4), (96, 3), (83, 2), (64, 1))
# The WMO list's centers (its own table), by id. Miami and Honolulu are the
# NHC's, read from the NHC's own file instead.
WMO_CENTERS = {"1": "Hong Kong Observatory", "2": "China Meteorological Administration", "3": "RSMC Honolulu",
               "4": "RSMC Miami", "5": "RSMC Tokyo", "6": "RSMC New Delhi", "7": "RSMC La Réunion",
               "8": "TCWC Melbourne", "9": "TCWC Melbourne", "10": "TCWC Melbourne", "11": "RSMC Nadi",
               "12": "TCWC Wellington", "13": "JTWC", "14": "PAGASA", "15": "Macao"}
NHC_CENTERS = ("3", "4")

_nhc = {"storms": None, "fetched": 0.0, "tried": 0.0, "error": None, "failing_since": None, "etag": None,
        "modified": None}
_wmo = {"storms": None, "fetched": 0.0, "tried": 0.0, "error": None, "failing_since": None, "modified": None}
_tracks = {}     # sysid -> {"latest", "point"}


def _get(url, etag=None, modified=None):
    """(body gunzipped, ETag, Last-Modified); body None when the server
    says it has not changed."""
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip", "Accept": "application/json"}
    if etag:
        headers["If-None-Match"] = etag
    if modified:
        headers["If-Modified-Since"] = modified
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            body = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return body, response.headers.get("ETag"), response.headers.get("Last-Modified")
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return None, etag, modified
        raise


def category(kt):
    for edge, cat in CATEGORY_KT:
        if kt is not None and kt >= edge:
            return cat
    return None


def parse_nhc(data):
    """CurrentStorms.json as [{id, name, cls, words, kt, category, lat, lon,
    warnings, updated, url, center}]. A file without its list is refused."""
    if not isinstance(data, dict) or not isinstance(data.get("activeStorms"), list):
        raise ValueError("the NHC's CurrentStorms.json is not in the shape it was")
    out = []
    for s in data["activeStorms"]:
        try:
            # The file says latitudeNumeric; the NHC's reference for it, latitude_numeric.
            lat = float(s["latitudeNumeric"] if "latitudeNumeric" in s else s["latitude_numeric"])
            lon = float(s["longitudeNumeric"] if "longitudeNumeric" in s else s["longitude_numeric"])
        except (KeyError, TypeError, ValueError):
            continue
        try:
            kt = int(float(s.get("intensity")))
        except (TypeError, ValueError):
            kt = None
        cls = (s.get("classification") or "").upper()
        out.append({"id": s.get("id") or "", "name": s.get("name") or "", "cls": cls,
                    "words": CLASSES.get(cls, cls), "kt": kt,
                    "category": category(kt) if cls == "HU" else None, "lat": lat, "lon": lon,
                    "warnings": bool(s.get("windWatchesWarnings")), "updated": s.get("lastUpdate"),
                    "url": (s.get("publicAdvisory") or {}).get("url") or "",
                    "center": "NHC" if not (s.get("id") or "").lower().startswith("cp") else "CPHC"})
    return out


def parse_wmo_list(data):
    """tc_inforce.json as [{sysid, name, words, start, latest, same,
    centers}]."""
    if not isinstance(data, dict) or not isinstance(data.get("inforce"), list):
        raise ValueError("the WMO's list of storms in force is not in the shape it was")
    fields = data.get("fields") or ["sysid", "name", "id", "intensity", "start", "latest", "same", "centerid", "gts"]
    out = []
    for row in data["inforce"]:
        r = dict(zip(fields, row))
        out.append({"sysid": str(r.get("sysid") or ""), "name": (r.get("name") or "").title(),
                    "words": (r.get("intensity") or "").capitalize(), "start": r.get("start"),
                    "latest": r.get("latest"), "same": [x for x in str(r.get("same") or "").split(",") if x],
                    "centers": [x for x in str(r.get("centerid") or "").split(",") if x]})
    return out


def parse_wmo_storm(data):
    """A storm's own file: its last analyzed point, {lat, lon, at, words,
    kt}, or None."""
    track = (data or {}).get("track") or []
    for p in reversed(track):
        try:
            lat, lon = float(p["lat"]), float(p["lng"])
        except (KeyError, TypeError, ValueError):
            continue
        try:
            kt = int(float(p.get("max_wind_speed")))
        except (TypeError, ValueError):
            kt = None
        return {"lat": lat, "lon": lon, "at": p.get("analysis_time"), "words": (p.get("intensity") or "").capitalize(),
                "kt": kt}
    return None


def _failed(s, name, exc, now, what):
    s["error"] = str(exc) or exc.__class__.__name__
    s["failing_since"] = s["failing_since"] or now
    log.warning("Tropical cyclones: %s did not answer (%s); %s", name, s["error"],
                "keeping the %s from %d minutes ago" % (what, (now - s["fetched"]) / 60)
                if s["storms"] is not None else "there are none in hand yet")


def _ask_nhc(now):
    s = _nhc
    if now - max(s["fetched"], s["tried"]) < (RETRY_S if s["error"] else NHC_EVERY_S):
        return
    s["tried"] = now
    try:
        held = s["storms"] is not None
        body, etag, modified = _get(NHC, s["etag"] if held else None, s["modified"] if held else None)
        if body is not None:
            s["storms"] = parse_nhc(json.loads(body.decode("utf-8", "replace")))
        s.update(fetched=now, etag=etag, modified=modified, error=None, failing_since=None)
    except Exception as exc:
        _failed(s, "the National Hurricane Center", exc, now, "storms")


def _ask_wmo(now):
    s = _wmo
    if now - max(s["fetched"], s["tried"]) >= (RETRY_S if s["error"] else WMO_EVERY_S):
        s["tried"] = now
        try:
            held = s["storms"] is not None
            body, _, modified = _get(WMO_LIST, None, s["modified"] if held else None)
            if body is not None:
                s["storms"] = parse_wmo_list(json.loads(body.decode("utf-8", "replace")))
            s.update(fetched=now, modified=modified, error=None, failing_since=None)
        except Exception as exc:
            _failed(s, "the WMO's Severe Weather Information Centre", exc, now, "list")
    wanted = [w for w in _theirs(s["storms"] or []) if (_tracks.get(w["sysid"]) or {}).get("latest") != w["latest"]]
    for w in wanted[:READ_A_CALL]:
        try:
            body, _, _ = _get(WMO_STORM.format(sysid=w["sysid"]))
            _tracks[w["sysid"]] = {"latest": w["latest"], "point": parse_wmo_storm(json.loads(body.decode("utf-8", "replace")))}
        except Exception as exc:
            log.warning("Tropical cyclones: the WMO's file for %s could not be read (%s); trying again next time",
                        w["name"] or w["sysid"], str(exc) or exc.__class__.__name__)
    for sysid in [k for k in _tracks if not any(w["sysid"] == k for w in s["storms"] or [])]:
        del _tracks[sysid]


def _theirs(listed):
    """The WMO's storms that are not the NHC's, each once: a storm another
    center also tracks (`same`) is taken from the first listed."""
    out, seen = [], set()
    for w in listed:
        if not w["centers"] or w["centers"][0] in NHC_CENTERS or w["sysid"] in seen:
            continue
        seen.update(w["same"])
        seen.add(w["sysid"])
        out.append(w)
    return out


def _state_out(s, now):
    return {"ok": s["storms"] is not None, "error": s["error"],
            "failing_since": datetime.fromtimestamp(s["failing_since"], timezone.utc).isoformat(timespec="minutes")
            if s["failing_since"] else None,
            "age_minutes": round((now - s["fetched"]) / 60) if s["storms"] is not None else None}


def current(now=None):
    """The storms in hand, asking when it is time: {ok, storms, nhc, wmo},
    `nhc` and `wmo` each {ok, error, failing_since, age_minutes}."""
    now = now or time.time()
    _ask_nhc(now)
    _ask_wmo(now)
    storms = list(_nhc["storms"] or [])
    for w in _theirs(_wmo["storms"] or []):
        point = (_tracks.get(w["sysid"]) or {}).get("point")
        if not point:
            continue
        center = WMO_CENTERS.get(w["centers"][0], "WMO center " + w["centers"][0])
        storms.append({"id": "wmo" + w["sysid"], "name": w["name"], "cls": None,
                       "words": point["words"] or w["words"], "kt": point["kt"], "category": None,
                       "lat": point["lat"], "lon": point["lon"], "warnings": None, "updated": point["at"],
                       "url": "https://severeweather.wmo.int/", "center": center})
    nhc, wmo = _state_out(_nhc, now), _state_out(_wmo, now)
    return {"ok": nhc["ok"] or wmo["ok"], "storms": storms, "nhc": nhc, "wmo": wmo}


def view(got, lat, lon):
    """The storms, each with its distance and bearing from the QTH when
    there is one."""
    out = []
    for s in got["storms"]:
        s = dict(s)
        if lat is not None and lon is not None:
            km, bearing = geo.great_circle(lat, lon, s["lat"], s["lon"])
            s.update(km=round(km), bearing=round(bearing))
        out.append(s)
    return {"storms": out}
