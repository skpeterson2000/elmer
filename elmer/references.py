"""Parks and summits near enough to be a day out, kept for when there is none.

The programs are useless to somebody who cannot say what is near them, and
"near" is the part a program can actually answer. So this fetches the parks
and summits within a day's reach while there is a signal, and holds them, so
that a unit in a valley with no bars can still say what is around it and what
the drive is. It is the same bargain the rest of ELMER makes about places:
look it up once, keep it, and be honest afterwards about what is held.

Radius is stated in kilometers because that is what arithmetic wants, but the
number is chosen in hours. Four hours of driving is about as far as anybody
goes and comes back the same day, and four hours of road is roughly this far
in a straight line - less through mountains, more across a plain. The circle
is a stand-in for a drive and it will be generous where the roads are bad.

**Where the data comes from.** POTA answers per location - a state, a province
- from `api.pota.app`, and SOTA answers per region from `api2.sota.org.uk`,
which also publishes a bounding box for every association and region and so
says who is worth asking without downloading the world. The alternative for
summits is a 24 MB list of all 179,000 of them, which is one request and a
great deal of somebody's bandwidth for a county's worth of hills.

**A center decides who to ask; it never decides what is near.** POTA's
location list carries a coordinate per location, and some of them are simply
wrong - as this was written it placed South Africa's North West province in
Indiana and a Romanian county in Missouri. Trusting those would put a park
2,000 km away on a list of what is nearby. So the centers are used only to
choose whose list to request, and then every reference is measured on its own
coordinates, which are the ones the operator would drive to.
"""
import json
import logging
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import paths
from .geo import great_circle

log = logging.getLogger("elmer")

ROOT = Path(__file__).resolve().parents[1]
# The parks and summits fetched for the places this operator goes: theirs,
# so with the rest of their state, wherever ELMER_STATE puts it. It used to
# be written into the checkout's data/ whatever ELMER_STATE said; a copy
# still there is read until the next fetch writes this one.
STORE = paths.STATE / "references.json"
OLD_STORE = ROOT / "data" / "references.json"
# The National Park Service units, shipped with the program: the places
# people drive across the country for, about four hundred of them, and the
# ones a visitor plans a radio afternoon around. State parks are thousands
# and of interest only near home, so those are fetched for the interested
# and never bundled for the rest. tools/build_national_parks.py makes it.
NATIONAL = ROOT / "data" / "parks" / "national.json"

POTA_LOCATIONS = "https://api.pota.app/locations"
POTA_PARKS = "https://api.pota.app/location/parks/{code}"
SOTA_ASSOCIATIONS = "https://api2.sota.org.uk/api/associations"
SOTA_ASSOCIATION = "https://api2.sota.org.uk/api/associations/{code}"
SOTA_REGION = "https://api2.sota.org.uk/api/regions/{assoc}/{region}"

USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT = 45

# Four hours of driving, give or take the roads.
DEFAULT_RADIUS_KM = 350

# How long a held list stays trustworthy before it is worth fetching again.
#
# Not because it rots - a park that was there last month is almost certainly
# still there - but because the lists move at the edges. POTA adds references
# continually and retires a few; SOTA associations revise summit lists and
# change point values at their own pace. A month is about the cadence at which
# somebody plans another trip, so the reminder lands when it is useful rather
# than while they are packing.
#
# It is a reminder and never a refusal. Stale data in the field beats no data
# in the field, every time, and a unit with no signal cannot act on this
# anyway - which is exactly when it is being read.
STALE_DAYS = 30
# How far outside the circle a location's center may sit and still be worth
# asking. A state is wide, and its center can be hundreds of kilometers from
# the corner of it that is close to you.
CENTER_MARGIN_KM = 600


def _get(url):
    """Ask, and return None rather than raising. Preparing is not worth a
    traceback: a partial answer is still worth keeping, and what is missing
    is recorded instead."""
    try:
        headers = {"User-Agent": USER_AGENT}
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, ValueError, OSError) as exc:
        log.warning("references: %s - %s", url, exc)
        return None


def _box_km(lat, lon, box):
    """How far outside a bounding box a point is - zero when it is inside."""
    if box.get("minLat") is None or box.get("minLong") is None:
        return None
    near_lat = min(max(lat, box["minLat"]), box["maxLat"])
    near_lon = min(max(lon, box["minLong"]), box["maxLong"])
    return great_circle(lat, lon, near_lat, near_lon)[0]


def parks_near(lat, lon, radius_km, say=None):
    """Every POTA park within the radius, measured park by park."""
    say = say or (lambda *_: None)
    locations = _get(POTA_LOCATIONS)
    if not locations:
        return None
    def worth_asking(place):
        if place.get("latitude") is None or place.get("longitude") is None:
            return False
        away = great_circle(lat, lon, place["latitude"], place["longitude"])[0]
        return away < radius_km + CENTER_MARGIN_KM

    asking = [l for l in locations if worth_asking(l)]
    say(f"POTA: {len(asking)} location lists to read")
    found = []
    for place in asking:
        rows = _get(POTA_PARKS.format(code=place["locationDesc"]))
        for park in rows or ():
            if park.get("latitude") is None or park.get("longitude") is None:
                continue
            km, bearing = great_circle(lat, lon, park["latitude"],
                                       park["longitude"])
            if km > radius_km:
                continue
            found.append({
                "kind": "park", "ref": park["reference"],
                "name": park.get("name") or park["reference"],
                "lat": round(park["latitude"], 4),
                "lon": round(park["longitude"], 4),
                "where": park.get("locationDesc") or "",
                "grid": park.get("grid") or "",
                "activations": park.get("activations") or 0,
                "km": round(km), "bearing": round(bearing),
            })
    return sorted(found, key=lambda p: p["km"])


def summits_near(lat, lon, radius_km, say=None):
    """Every valid SOTA summit within the radius, region by region."""
    say = say or (lambda *_: None)
    associations = _get(SOTA_ASSOCIATIONS)
    if not associations:
        return None
    close = [a for a in associations
             if (_box_km(lat, lon, a) or 1e9) < radius_km]
    say(f"SOTA: {len(close)} association"
        f"{'' if len(close) == 1 else 's'} overlapping the circle")
    found = []
    for association in close:
        code = association["associationCode"]
        detail = _get(SOTA_ASSOCIATION.format(code=code))
        for region in (detail or {}).get("regions") or ():
            if (_box_km(lat, lon, region) or 1e9) >= radius_km:
                continue
            rows = _get(SOTA_REGION.format(assoc=code,
                                           region=region["regionCode"]))
            for summit in (rows or {}).get("summits") or ():
                if summit.get("latitude") is None:
                    continue
                # A delisted summit is still in the data and is worth no
                # points; offering one is sending somebody up a hill for
                # nothing.
                if not summit.get("valid", True):
                    continue
                km, bearing = great_circle(lat, lon, summit["latitude"],
                                           summit["longitude"])
                if km > radius_km:
                    continue
                found.append({
                    "kind": "summit", "ref": summit["summitCode"],
                    "name": summit.get("name") or summit["summitCode"],
                    "lat": round(summit["latitude"], 4),
                    "lon": round(summit["longitude"], 4),
                    "where": summit.get("regionName") or "",
                    "alt_m": summit.get("altM"),
                    "points": summit.get("points"),
                    "activations": summit.get("activationCount") or 0,
                    "km": round(km), "bearing": round(bearing),
                })
    return sorted(found, key=lambda s: s["km"])


def fetch(lat, lon, radius_km=DEFAULT_RADIUS_KM, label=None, say=None):
    """Fetch and hold what is within reach of one place.

    Returns the area record. A program that could not be reached leaves its
    list absent rather than empty, because those are different answers and an
    operator told "no summits near you" when the truth is "nobody asked" has
    been told the wrong thing.
    """
    say = say or (lambda *_: None)
    parks = parks_near(lat, lon, radius_km, say)
    summits = summits_near(lat, lon, radius_km, say)
    area = {
        "label": label or "here", "lat": round(lat, 4), "lon": round(lon, 4),
        "radius_km": radius_km, "fetched": time.time(),
        "parks": parks, "summits": summits,
        "missing": [name for name, rows in
                    (("parks", parks), ("summits", summits)) if rows is None],
    }
    areas = [a for a in held() if a.get("label") != area["label"]]
    areas.append(area)
    _write(areas=areas)
    return area


def _write(areas=None, states=None):
    """Write the held lists; whichever of the two is not given is kept."""
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text(json.dumps({
        "note": "Parks and summits fetched while connected, held for when "
                "there is no signal. Yours, keyed to where you go.",
        "areas": held() if areas is None else areas,
        "states": held_states() if states is None else states}, indent=1))


_held = {"stamp": None, "areas": [], "states": {}}


# --------------------------------------------------------------------------
# a state's parks, held whole, for finding a park by its name
# --------------------------------------------------------------------------
#
# "Fetch what is near" holds what is within a day's drive of one place. A
# park asked for by name - in Make Contact, in a location box - may be
# anywhere, and fetching every state's list to be ready for it would be fifty
# requests and tens of thousands of parks on a card for somebody who goes to
# five or six. So a state's whole list is held when the operator presses for
# it, on the Parks page or from Make Contact when a park's state is not held:
# one request to POTA (api.pota.app/location/parks/US-TX), nothing else sent.
# The National Park Service units ship with the program and need none of it.

REGIONS = {
    "US-AL": "Alabama", "US-AK": "Alaska", "US-AZ": "Arizona", "US-AR": "Arkansas",
    "US-CA": "California", "US-CO": "Colorado", "US-CT": "Connecticut", "US-DE": "Delaware",
    "US-DC": "District of Columbia", "US-FL": "Florida", "US-GA": "Georgia", "US-HI": "Hawaii",
    "US-ID": "Idaho", "US-IL": "Illinois", "US-IN": "Indiana", "US-IA": "Iowa", "US-KS": "Kansas",
    "US-KY": "Kentucky", "US-LA": "Louisiana", "US-ME": "Maine", "US-MD": "Maryland",
    "US-MA": "Massachusetts", "US-MI": "Michigan", "US-MN": "Minnesota", "US-MS": "Mississippi",
    "US-MO": "Missouri", "US-MT": "Montana", "US-NE": "Nebraska", "US-NV": "Nevada",
    "US-NH": "New Hampshire", "US-NJ": "New Jersey", "US-NM": "New Mexico", "US-NY": "New York",
    "US-NC": "North Carolina", "US-ND": "North Dakota", "US-OH": "Ohio", "US-OK": "Oklahoma",
    "US-OR": "Oregon", "US-PA": "Pennsylvania", "US-RI": "Rhode Island", "US-SC": "South Carolina",
    "US-SD": "South Dakota", "US-TN": "Tennessee", "US-TX": "Texas", "US-UT": "Utah",
    "US-VT": "Vermont", "US-VA": "Virginia", "US-WA": "Washington", "US-WV": "West Virginia",
    "US-WI": "Wisconsin", "US-WY": "Wyoming", "US-PR": "Puerto Rico",
    "CA-AB": "Alberta", "CA-BC": "British Columbia", "CA-MB": "Manitoba", "CA-NB": "New Brunswick",
    "CA-NL": "Newfoundland and Labrador", "CA-NS": "Nova Scotia", "CA-ON": "Ontario",
    "CA-PE": "Prince Edward Island", "CA-QC": "Quebec", "CA-SK": "Saskatchewan",
}


def held_states():
    """{code: {"fetched", "parks"}} for every state whose whole list is held."""
    held()
    return _held["states"]


def state_counts():
    """[{"code", "name", "parks", "fetched"}] for the states held, by name."""
    return sorted(({"code": code, "name": REGIONS.get(code, code), "parks": len(row.get("parks") or []),
                    "fetched": row.get("fetched")} for code, row in held_states().items()),
                  key=lambda r: r["name"])


def region_code(text):
    """The POTA location code for a state or province named or abbreviated
    ("TX", "Texas", "US-TX"), or None."""
    t = " ".join((text or "").replace(".", " ").split()).strip()
    if not t:
        return None
    up = t.upper()
    if up in REGIONS:
        return up
    for code, name in REGIONS.items():
        if up == code.split("-")[1] or t.lower() == name.lower():
            return code
    return None


def hold_state(code):
    """Fetch and hold one state's whole park list. Returns how many parks,
    or None when POTA could not be reached (said in the log by _get)."""
    code = region_code(code)
    if not code:
        return None
    rows = _get(POTA_PARKS.format(code=code))
    if rows is None:
        return None
    parks = [{"kind": "park", "ref": p["reference"], "name": p.get("name") or p["reference"],
              "lat": round(p["latitude"], 4), "lon": round(p["longitude"], 4),
              "where": p.get("locationDesc") or code, "grid": p.get("grid") or "",
              "activations": p.get("activations") or 0}
             for p in rows if p.get("reference") and p.get("latitude") is not None
             and p.get("longitude") is not None]
    states = dict(held_states())
    states[code] = {"fetched": time.time(), "parks": parks}
    _write(states=states)
    log.info("references: held %d parks for %s", len(parks), code)
    return len(parks)


def drop_state(code):
    """Let one state's whole list go. True if it was held."""
    code = region_code(code)
    states = dict(held_states())
    if code not in states:
        return False
    del states[code]
    _write(states=states)
    return True


def held():
    """Every area prepared so far - read from disk once per change of the
    file, not once per call. This is asked several times a page and, on
    the activations page, per keystroke; a Pi's card is not a place to
    read a list of parks from that often."""
    path = STORE
    if not STORE.exists() and OLD_STORE != STORE and OLD_STORE.exists():
        path = OLD_STORE
    try:
        # The size as well as the time: two writes inside one tick of the
        # filesystem's clock (seen on a Windows CI runner) share an mtime,
        # and the second list was never read.
        st = path.stat()
        stamp = (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        _held["states"] = {}
        return []
    if _held["stamp"] != stamp:
        try:
            whole = json.loads(path.read_text())
            _held["areas"] = whole.get("areas", [])
            _held["states"] = whole.get("states") or {}
        except (OSError, ValueError) as exc:
            log.warning("references: could not read %s, holding nothing: %s", path, exc)
            _held["areas"], _held["states"] = [], {}
        _held["stamp"] = stamp
    return _held["areas"]


_national = None


def national():
    """The bundled National Park Service units, or [] without the file."""
    global _national
    if _national is None:
        try:
            _national = json.loads(NATIONAL.read_text(encoding="utf-8")).get("parks", [])
        except (OSError, ValueError):
            _national = []
    return _national


def find(ref):
    """One held reference - a park or a summit - by its code, or None."""
    ref = (ref or "").strip().upper()
    for row in national():
        if row["ref"] == ref:
            return dict(row)
    for row in _every_held():
        if row["ref"].upper() == ref:
            return dict(row)
    return None


def _every_held():
    """Every held reference that is not a shipped national one: what was
    fetched around places, and every state's whole list."""
    rows = [r for a in held() for r in (a.get("parks") or []) + (a.get("summits") or [])]
    for state in held_states().values():
        rows += state.get("parks") or []
    return rows


def search(text, limit=8):
    """Held references whose name or code contains the words typed."""
    words = [w for w in (text or "").lower().split() if w]
    if not words:
        return []
    seen, out = set(), []
    for row in national() + _every_held():
        hay = (row["name"] + " " + row["ref"]).lower()
        if row["ref"] in seen or not all(w in hay for w in words):
            continue
        seen.add(row["ref"])
        out.append(dict(row))
    out.sort(key=lambda r: (not r["ref"].lower().startswith(words[0]), -(r.get("activations") or 0)))
    return out[:limit]


PARKISH = ("park", "forest", "wildlife", "recreation", "refuge", "preserve", "seashore", "lakeshore",
           "monument", "trail", "area", "historic", "battlefield", "memorial", "reservoir", "wilderness")


def _norm(text):
    return " ".join("".join(c if c.isalnum() else " " for c in (text or "").lower()).split())


def by_name(text, close=False, plainly=False):
    """One park ELMER holds, by what was typed: its POTA code (US-0690), or
    its name or enough of it ("Padre Island", "Goose Island State Park, TX").
    A state at the end narrows it to that state's parks. Several matching and
    none plainly the one meant is no answer - "Grand" is not a park. With
    `close`, a name typed a little wrong is read as the nearest park name
    held, marked with what was typed. With `plainly`, only what plainly means
    a park - its exact name, or words that say park ("Goose Island State
    Park") - so a town that shares a park's name is still the network's to
    answer first: "Gettysburg" is a town before it is a battlefield. Returns
    a place, or None."""
    raw = (text or "").strip()
    if not raw:
        return None
    if re.fullmatch(r"[A-Za-z]{1,3}-\d{4,5}", raw):
        row = find(raw)
        return _as_place(row) if row else None
    name, region = raw, None
    if "," in raw:
        head, _, tail = raw.rpartition(",")
        region = region_code(tail)
        if region:
            name = head
    words = _norm(name)
    if not words:
        return None
    rows = [r for r in national() + _every_held() if r.get("kind", "park") == "park"
            and (not region or region in (r.get("where") or ""))]
    hits = [r for r in rows if all(w in _norm(r["name"]) for w in words.split())]
    exact = [r for r in hits if _norm(r["name"]) == words]
    begins = [r for r in hits if _norm(r["name"]).startswith(words)]
    if plainly and not exact and not any(w in words.split() for w in PARKISH):
        return None
    for group in (exact, hits if len({r["ref"] for r in hits}) == 1 else [], begins if len({r["ref"] for r in begins}) == 1 else []):
        if group:
            return _as_place(group[0])
    if hits or not close:
        return None
    import difflib
    names = {}
    for r in rows:
        names.setdefault(_norm(r["name"]), []).append(r)
    near = difflib.get_close_matches(words, list(names), n=1, cutoff=0.82)
    if near and len({r["ref"] for r in names[near[0]]}) == 1:
        return _as_place(names[near[0]][0], read_as=raw)
    return None


def _as_place(row, read_as=None):
    from .geocode import to_grid
    out = {"name": f"{row['name']} ({row['ref']})", "short": row["name"], "kind": "park", "ref": row["ref"],
           "lat": float(row["lat"]), "lon": float(row["lon"]),
           "grid": row.get("grid") or to_grid(float(row["lat"]), float(row["lon"])), "held": True}
    if read_as:
        out["read_as"] = read_as
    return out


def state_not_held(text):
    """For a park asked for by name and not found: the state named at the
    end of it, when that state's whole list is not held - {"code", "name"} -
    so the page can offer to hold it. None otherwise, or when what was typed
    does not look like a park."""
    raw = (text or "").strip()
    if "," not in raw:
        return None
    head, _, tail = raw.rpartition(",")
    code = region_code(tail)
    if not code or code in held_states() or not any(w in _norm(head).split() for w in PARKISH):
        return None
    return {"code": code, "name": REGIONS.get(code, code)}


def nearby(lat, lon, kind=None, limit=12, radius_km=None):
    """The references held for anywhere, nearest to here first.

    `limit` of None is all of them, which is how a caller counts what is held
    without its own display cap quietly becoming the answer.

    Distances are recomputed against this position rather than trusted from
    the fetch, because the operator has moved since - that is the entire point
    of having driven somewhere.
    """
    seen, out = set(), []
    # The fetched lists first, because they are newer than the bundle and
    # carry today's activation counts; the bundle fills in behind them.
    for area in held() + [{"parks": national()}]:
        for row in (area.get("parks") or []) + (area.get("summits") or []):
            if kind and row["kind"] != kind:
                continue
            if row["ref"] in seen:
                continue
            seen.add(row["ref"])
            km, bearing = great_circle(lat, lon, row["lat"], row["lon"])
            if radius_km is not None and km > radius_km:
                continue
            out.append(dict(row, km=round(km), bearing=round(bearing)))
    out.sort(key=lambda r: r["km"])
    return out if limit is None else out[:limit]


def age_days(area):
    """How long ago this area was fetched, in days."""
    when = area.get("fetched")
    if not when:
        return None
    return max(0.0, (time.time() - float(when)) / 86400.0)


def coverage(lat, lon):
    """Whether anything has been prepared for *here*.

    Nothing held means two different things - there is nothing near you, or
    nobody has ever looked here - and saying the first when the truth is the
    second is how a program loses an operator's trust.
    """
    areas = held()
    if not areas:
        return {"known": False, "reason": "none", "areas": 0,
                "nearest_km": None, "national": len(national())}
    def away(area):
        return great_circle(lat, lon, area["lat"], area["lon"])[0]

    nearest = min(away(a) for a in areas)
    inside = any(away(a) <= a["radius_km"] for a in areas)
    # nearby() draws on every held area at once, so the list in front of
    # somebody can be a mix of ages. The one worth reporting is the oldest
    # that is contributing, because that is the one that could mislead.
    ages = [d for d in (age_days(a) for a in areas) if d is not None]
    oldest = max(ages) if ages else None
    return {"known": inside, "reason": "here" if inside else "elsewhere",
            "areas": len(areas), "nearest_km": round(nearest),
            "national": len(national()),
            "oldest_days": round(oldest) if oldest is not None else None,
            "stale": bool(oldest is not None and oldest >= STALE_DAYS),
            "stale_days": STALE_DAYS}
