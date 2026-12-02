"""NOAA Weather Radio's transmitters, and the counties each one covers.

The station clock watches the weather warnings a weather radio at the QTH
would sound, and says so in the words a ham already uses: "WXJ64 Leader,
162.550 MHz, 11 mi." Which warnings those are is worked out here, on the
unit, from the QTH and NOAA's own list of its transmitters, so nothing about
where the station is goes with any request (Scott, 2026-12-01).

The list is NOAA's NWR County Coverage Listing (weather.gov/nwr/
county_coverage): every county, its SAME code, and the transmitter that
covers it - call sign, site, frequency, position, power, status, forecast
office, and the part of the county where only part is covered. Every NWS
alert carries the SAME codes it is for, the same six digits, so a warning
is watched when it names one of the transmitter's counties.

It ships with the program, built by tools/nwrlist.py, and when the clock's
pictures from outside are switched on the unit reads it again once a month
(refresh), because a transmitter's status changes: out of service for
repair, back. NOAA publishes it as the data of a web page's script
(`weather.gov/source/nwr/JS/CCL.js`, "ST[0] = ..." for each field of each
row), not as a data file, so a reading that comes back short is refused
rather than kept: a script can change shape. Public domain
(weather.gov/disclaimer). Nothing about the operator goes with the request.
"""
import json
import logging
import re
import time
import urllib.request
from datetime import datetime, timezone

from . import geo, paths

log = logging.getLogger("elmer")

URL = "https://www.weather.gov/source/nwr/JS/CCL.js"
SOURCE = "NOAA National Weather Service, NWR County Coverage Listing (weather.gov/nwr/county_coverage)"
SHIPPED = paths.CONTENT / "nwr" / "ccl.json"
STORE = paths.STATE / "nwr.json"
USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT_S = 30
EVERY_S = 30 * 86400           # read again once a month (Scott, 2026-12-01)
RETRY_S = 86400                # after a failure, a day
# A reading with fewer than these is not the whole list (6,751 rows and 1,036
# transmitters on 2026-12-01), and is refused.
MIN_ROWS, MIN_TX = 5000, 900
# Farther than this, a weather radio would not hear it, and no transmitter is
# the QTH's: a unit outside the US, or out at sea. NWR's own figure for a
# transmitter's reach is about 40 miles; a hundred leaves room for a good
# antenna and a high one.
REACH_MI = 100
MI_KM = 1.609344

FIELDS = ("ST", "COUNTY", "SAME", "SITENAME", "SITELOC", "SITESTATE", "FREQ", "CALLSIGN",
          "LAT", "LON", "PWR", "STATUS", "WFO", "REMARKS")
_ROW = re.compile(r'^(\w+)\[(\d+)\] = "(.*)";\s*$', re.M)

_cache = {"listing": None, "stamp": None}
_tried = {"at": 0.0}


def parse(text):
    """CCL.js as the listing ELMER keeps - {"source", "read", "tx", "cover"} -
    or None when it is not the whole list. `tx` is {call: {site, loc, st,
    freq, lat, lon, pwr, status, wfo}}, lat and lon None when NOAA gives no
    position; `cover` is [same, state, county, call, part] for each row.
    The rows that name no transmitter - NOAA's "No NWR Coverage" counties,
    and a few Pacific islands without a six-digit code - are left out:
    nothing broadcasts there for a radio to sound."""
    rows = {}
    for name, index, value in _ROW.findall(text or ""):
        if name in FIELDS:
            rows.setdefault(int(index), {})[name] = value.strip()
    tx, cover = {}, []

    def number(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    for index in sorted(rows):
        row = rows[index]
        call, same = row.get("CALLSIGN", ""), row.get("SAME", "")
        if not call or not re.fullmatch(r"\d{6}", same):
            continue
        cover.append([same, row.get("ST", ""), row.get("COUNTY", ""), call, row.get("REMARKS", "")])
        if call not in tx:
            tx[call] = {"site": row.get("SITENAME", ""), "loc": row.get("SITELOC", ""),
                        "st": row.get("SITESTATE", row.get("ST", "")), "freq": row.get("FREQ", ""),
                        "lat": number(row.get("LAT")), "lon": number(row.get("LON")),
                        "pwr": row.get("PWR", ""), "status": row.get("STATUS", ""),
                        "wfo": row.get("WFO", "").replace("|", ", ")}
    if len(cover) < MIN_ROWS or len(tx) < MIN_TX:
        return None
    return {"source": SOURCE, "read": datetime.now(timezone.utc).date().isoformat(), "tx": tx, "cover": cover}


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if len(data["cover"]) >= MIN_ROWS and len(data["tx"]) >= MIN_TX:
            return data
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def listing():
    """The list ELMER holds: the unit's own monthly reading when it is newer
    than the one shipped, else the shipped one; None if neither reads."""
    stamp = tuple(p.stat().st_mtime if p.exists() else 0 for p in (SHIPPED, STORE))
    if _cache["stamp"] != stamp:
        shipped, kept = _read(SHIPPED), _read(STORE)
        best = max((d for d in (shipped, kept) if d), key=lambda d: d.get("read", ""), default=None)
        _cache.update(listing=best, stamp=stamp)
    return _cache["listing"]


def nearest(lat, lon, n=6):
    """The transmitters nearest a place, nearest first: [{call, site, freq,
    mi, bearing, status, ...}]. Those NOAA gives no position for are left
    out, since how far they are is not known."""
    data = listing()
    if not data or lat is None or lon is None:
        return []
    out = []
    for call, t in data["tx"].items():
        if t["lat"] is None or t["lon"] is None:
            continue
        km, bearing = geo.great_circle(lat, lon, t["lat"], t["lon"])
        out.append(dict(t, call=call, mi=round(km / MI_KM, 1), bearing=round(bearing)))
    out.sort(key=lambda t: t["mi"])
    return out[:n]


def choose(lat, lon, call=None):
    """The transmitter whose warnings the clock watches from here. The
    operator's own choice while it is within reach - the one their radio is
    tuned to - and otherwise the nearest in service, so a unit that travels
    follows its own position, not the town it was set up in. None when none
    is within reach: outside the US, or out of any transmitter's range."""
    near = nearest(lat, lon, n=40)
    near = [t for t in near if t["mi"] <= REACH_MI]
    if call:
        mine = next((t for t in near if t["call"] == call), None)
        if mine:
            return dict(mine, chosen=True)
    on_air = next((t for t in near if t["status"] != "OUT OF SERVICE"), None)
    return dict(on_air, chosen=False) if on_air else None


def counties(call):
    """The counties a transmitter covers: [{same, st, county, part}], in
    NOAA's order."""
    data = listing()
    if not data:
        return []
    return [{"same": same, "st": st, "county": county, "part": part}
            for same, st, county, c, part in data["cover"] if c == call]


def known(call):
    """Whether a call sign is one of NOAA's transmitters, for the setting."""
    data = listing()
    return bool(data and call in data["tx"])


def _fetch():
    request = urllib.request.Request(URL, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return response.read().decode("utf-8", "replace")


def refresh(now=None):
    """Read NOAA's list again when the one held is a month old - asked only
    by the clock, with its pictures from outside switched on. A short or
    unreadable answer is refused and logged, the list held is kept, and it
    is not asked again for a day. True when a new list was kept."""
    now = now or time.time()
    data = listing()
    try:
        age_s = now - datetime.fromisoformat(data["read"]).replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError, KeyError):
        age_s = EVERY_S
    if age_s < EVERY_S or now - _tried["at"] < RETRY_S:
        return False
    _tried["at"] = now
    try:
        fresh = parse(_fetch())
        if fresh is None:
            raise ValueError("the answer was not the whole list")
        STORE.write_text(json.dumps(fresh, separators=(",", ":")), encoding="utf-8")
        log.info("NOAA Weather Radio: read NOAA's transmitter list again (%d transmitters)", len(fresh["tx"]))
        return True
    except Exception as exc:
        log.warning("NOAA Weather Radio: the transmitter list was not read again (%s); keeping the one from %s",
                    str(exc) or exc.__class__.__name__, (data or {}).get("read", "the program"))
        return False
