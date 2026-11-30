"""Turn place names into coordinates, and coordinates into place names.

Uses OpenStreetMap's Nominatim, which needs no key but does ask for a
identifying User-Agent and no more than one request a second.  Both are
honored here, and every lookup is cached on disk, so the same place costs
nothing to look up twice.

Grid squares, decimal coordinates and place names are all accepted by
:func:`resolve`, because asking someone for a Maidenhead locator when they
know the name of the lake they are pointing at is the wrong way round.
"""
import json
import logging
import math
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from . import paths

log = logging.getLogger("elmer")

ROOT = Path(__file__).resolve().parents[1]
CACHE = paths.STATE / "geocode"
SEARCH = "https://nominatim.openstreetmap.org/search"
REVERSE = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
MIN_INTERVAL = 1.1                      # Nominatim's stated fair-use limit

RE_LATLON = re.compile(r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*[, ]\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
RE_GRID = re.compile(r"^[A-Ra-r]{2}\d{2}(?:[A-Xa-x]{2})?$")

_last_call = [0.0]


def to_grid(lat, lon, precision=6):
    """Latitude and longitude to a Maidenhead locator."""
    lat = max(-90.0, min(90.0, float(lat))) + 90.0
    lon = max(-180.0, min(180.0, float(lon))) + 180.0
    field = chr(int(lon // 20) + 65) + chr(int(lat // 10) + 65)
    square = f"{int((lon % 20) // 2)}{int(lat % 10)}"
    if precision <= 4:
        return field + square
    sub = (chr(int((lon % 2) / (2 / 24)) + 97)
           + chr(int((lat % 1) / (1 / 24)) + 97))
    return field + square + sub


def from_grid(grid):
    """Maidenhead locator to the coordinates at the center of the square."""
    g = (grid or "").strip()
    if not RE_GRID.match(g):
        return None
    g = g[:2].upper() + g[2:4] + g[4:].lower()
    lon = (ord(g[0]) - 65) * 20 - 180 + int(g[2]) * 2
    lat = (ord(g[1]) - 65) * 10 - 90 + int(g[3])
    if len(g) == 6:
        lon += (ord(g[4]) - 97) * (2 / 24) + (1 / 24)
        lat += (ord(g[5]) - 97) * (1 / 24) + (0.5 / 24)
    else:
        lon += 1
        lat += 0.5
    return round(lat, 5), round(lon, 5)


def _throttle():
    wait = MIN_INTERVAL - (time.monotonic() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.monotonic()


def _cached(name, fetch):
    CACHE.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^a-z0-9._-]+", "_", name.lower())[:120]
    path = CACHE / f"{safe}.json"
    if path.is_file():
        try:
            return json.loads(path.read_text())
        except ValueError:
            path.unlink(missing_ok=True)
    value = fetch()
    # Nothing found is not kept: OpenStreetMap answering a name with nothing
    # once - a moment's trouble on its side - used to be remembered for good.
    if value:
        path.write_text(json.dumps(value))
        # A place looked up is one this unit now holds, and the log must not
        # name it - see bugreport.held_names, which reads this cache.
        from . import logs
        for row in (value if isinstance(value, list) else [value]):
            if isinstance(row, dict):
                logs.remember_private(row.get("short"), row.get("name"))
    return value


def _get(url, params):
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(f"{url}?{query}",
                                     headers={"User-Agent": USER_AGENT,
                                              "Accept-Language": "en"})
    _throttle()
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read())


def _place(row):
    lat, lon = float(row["lat"]), float(row["lon"])
    return {
        "name": row.get("display_name", ""),
        "short": row.get("name") or row.get("display_name", "").split(",")[0],
        "kind": row.get("type"),
        "lat": round(lat, 6), "lon": round(lon, 6),
        "grid": to_grid(lat, lon),
    }


# Whether the last name lookup reached OpenStreetMap at all, so a page can
# tell "there is no such place" from "the lookup could not be reached" - the
# second is a unit with its connection down, and said as that.
_last = {"failed": False}


def lookup_failed():
    """True when the last name lookup could not reach OpenStreetMap."""
    return _last["failed"]


def search(query, limit=6):
    """Places matching a name, best match first. Empty list if nothing found."""
    query = (query or "").strip()
    if not query:
        return []

    def fetch():
        try:
            rows = _get(SEARCH, {"q": query, "format": "jsonv2",
                                 "limit": max(1, min(10, limit)),
                                 "addressdetails": 0})
        except Exception as exc:
            # Said in the log, without the name asked for (bugreport keeps
            # place names out of it). It used to be nothing at all, and a
            # unit with no connection said only that it could not place a
            # city everybody knows.
            _last["failed"] = True
            log.warning("place lookup: could not reach OpenStreetMap (%s: %s)", type(exc).__name__, exc)
            return None
        _last["failed"] = False
        return [_place(r) for r in rows]

    return _cached(f"s_{query}_{limit}", fetch) or []


# --- towns held on the unit ---------------------------------------------------
#
# A town ELMER already holds - the few hundred shipped with it, and the ones
# fetched around this station - is found by name with no network at all, and
# a name typed a little wrong is read as the nearest it holds, said so. The
# world is full of bad spellers, and OpenStreetMap is no help to them: it
# answers "Corpus Cristi" with nothing.

STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA",
    "hawaii": "HI", "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD", "massachusetts": "MA",
    "michigan": "MI", "minnesota": "MN", "mississippi": "MS", "missouri": "MO", "montana": "MT",
    "nebraska": "NE", "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM",
    "new york": "NY", "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT",
    "virginia": "VA", "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
    "district of columbia": "DC", "puerto rico": "PR", "alberta": "AB", "british columbia": "BC",
    "manitoba": "MB", "new brunswick": "NB", "newfoundland and labrador": "NL", "nova scotia": "NS",
    "ontario": "ON", "prince edward island": "PE", "quebec": "QC", "saskatchewan": "SK",
}
CLOSE_ENOUGH = 0.82            # how alike a typed name must be to a held one


def _norm(text):
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower()).split())


def _split(text):
    """("corpus christi", "TX") from "Corpus Christi, Tx", "corpus christi
    texas" or "Corpus Christi TX"; the region is None when none is given."""
    raw = (text or "").strip()
    if "," in raw:
        name, _, region = raw.rpartition(",")
        region = _norm(region)
        code = STATES.get(region) or (region.upper() if len(region) == 2 else None)
        if code:
            return _norm(name), code
        return _norm(raw), None
    words = _norm(raw).split()
    for n in (3, 2, 1):                    # "new mexico" before "mexico"; "tx"
        if len(words) > n:
            tail = " ".join(words[-n:])
            code = STATES.get(tail) or (tail.upper() if n == 1 and len(tail) == 2
                                        and tail.upper() in STATES.values() else None)
            if code:
                return " ".join(words[:-n]), code
    return " ".join(words), None


def _held():
    """Every town on the unit: the shipped list and those fetched around it."""
    from . import places
    rows = list(places._load_bundled())
    try:
        for path in sorted(places.CACHE.glob("*.json")):
            try:
                rows += json.loads(path.read_text()).get("places") or []
            except (OSError, ValueError, AttributeError):
                continue
    except OSError:
        pass
    return [r for r in rows if r.get("name") and r.get("lat") is not None]


def _as_place(row, read_as=None):
    region = row.get("region") or ""
    short = row["name"] + (", " + region if region else "")
    out = {"name": short, "short": short, "kind": "town", "lat": float(row["lat"]),
           "lon": float(row["lon"]), "grid": to_grid(float(row["lat"]), float(row["lon"])), "held": True}
    if read_as:
        out["read_as"] = read_as
    return out


def held(text, close=False):
    """A town ELMER holds, by name: exactly (any case, any punctuation, the
    state as its two letters or its name), or with `close`, the nearest
    spelling it holds - marked with what was typed, so the page can say it
    read one as the other. None when it holds no such town, or the name
    alone fits more than one (Springfield) and no state was given."""
    name, region = _split(text)
    if not name:
        return None
    rows = [r for r in _held() if not region or (r.get("region") or "").upper() == region]
    exact = [r for r in rows if _norm(r["name"]) == name]
    if len({(r["name"], r.get("region")) for r in exact}) == 1:
        return _as_place(exact[0])
    if exact or not close:
        return None
    import difflib
    names = {}
    for r in rows:
        names.setdefault(_norm(r["name"]), []).append(r)
    near = difflib.get_close_matches(name, list(names), n=1, cutoff=CLOSE_ENOUGH)
    if near and len({(r["name"], r.get("region")) for r in names[near[0]]}) == 1:
        return _as_place(names[near[0]][0], read_as=text.strip())
    return None


def reverse(lat, lon):
    """The name of the place at these coordinates, or None."""
    def fetch():
        try:
            row = _get(REVERSE, {"lat": lat, "lon": lon, "format": "jsonv2",
                                 "zoom": 12})
        except Exception:
            return None
        if not row or "lat" not in row:
            return None
        return _place(row)

    return _cached(f"r_{float(lat):.3f}_{float(lon):.3f}", fetch)


def resolve(text, allow_lookup=True):
    """Accept a grid square, a lat,lon pair or a place name.

    Returns a place dict, or None. Grid squares and coordinates resolve without
    touching the network; only a name needs a lookup.
    """
    text = (text or "").strip()
    if not text:
        return None

    if RE_GRID.match(text):
        point = from_grid(text)
        if point:
            return {"name": text.upper(), "short": text.upper(), "kind": "grid",
                    "lat": point[0], "lon": point[1],
                    "grid": to_grid(point[0], point[1])}

    m = RE_LATLON.match(text)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return {"name": f"{lat:.4f}, {lon:.4f}", "short": f"{lat:.4f}, {lon:.4f}",
                    "kind": "coordinates", "lat": lat, "lon": lon,
                    "grid": to_grid(lat, lon)}

    # A spot inside a place people operate from - a visitor center, a mile
    # marker, a summit - held with the program, so it costs no lookup and
    # answers where there is no network to ask.
    from . import landmarks
    spot = landmarks.resolve(text)
    if spot:
        return spot

    # A town held on the unit, spelled as held: no network, no wait.
    town = held(text)
    if town:
        return town
    # A park held on the unit - every National Park Service unit ships with
    # the program, and a state's whole list is held when the operator asks -
    # by its POTA code or its name.
    from . import references
    # Only what plainly means a park, here: "Gettysburg" is the town before
    # the battlefield, and the town is the network's to find.
    park = references.by_name(text, plainly=True)
    if park:
        return park

    # Not asked to look further: what is plain stops here, and the looser
    # readings below wait for the network to have had its turn - Make
    # Contact asks this way first, before it tries the text as a callsign.
    if not allow_lookup:
        return None
    found = search(text, limit=1)
    if found:
        return found[0]
    # Nothing from OpenStreetMap - no such name, or no connection: a park
    # held whose name holds what was typed ("Padre Island"), then the nearest
    # spelling of a town, then of a park, the unit holds, said as such.
    # Not for a name the unit holds as a town: "Springfield" is several
    # towns, and not the Springfield Armory because it is the one park whose
    # name holds the word.
    if _names_a_town(text):
        return held(text, close=True)
    return references.by_name(text) or held(text, close=True) or references.by_name(text, close=True)


def _names_a_town(text):
    """Whether what was typed is the name of a town the unit holds."""
    name, region = _split(text)
    return any(_norm(r["name"]) == name and (not region or (r.get("region") or "").upper() == region)
               for r in _held())
