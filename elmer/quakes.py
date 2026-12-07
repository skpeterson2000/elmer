"""Earthquakes: where one has struck that a station could help with, and
what the shaking is at the QTH, from the US Geological Survey.

Two reasons for a radio amateur's clock to carry them (Scott, 2026-12-06):

- **The station that can be reached.** A quake that has taken down a
  place's phones somewhere else: where it struck, and which band carries
  the path from here now, so a station that is up can be the one reached.
  These are the far quakes: rated yellow, orange or red by the USGS's
  PAGER, or M6.5 and up, or carrying the tsunami flag, anywhere, for
  FAR_HOURS.
- **The way out.** With the QTH in the shaken area, help is likely to come
  from outside it: where the shaking fades, and which bands reach past it.
  These are the near quakes, IV or more at the QTH on the Modified Mercalli
  scale, read from the USGS's own ShakeMap - not estimated here. A
  ShakeMap is built from the seismometers that recorded the quake and the
  public's "Did You Feel It?" reports as well as a model, and is revised as
  they come in; an equation run on a Pi would disagree with it, and the
  operator would rightly believe the USGS. Until a quake has a ShakeMap,
  nothing is claimed about its shaking here.

What is asked, and none of it says where the unit is:

- The whole world's quakes of M2.5 and up in the last day (FEED), every
  five minutes at most, with If-Modified-Since, so most asks are answered
  "not changed" in a few hundred bytes.
- A quake's details, its ShakeMap's intensity grid at the lowest
  resolution (11 KB for an M5.6, 70 KB for the Ridgecrest M7.1) and its
  intensity contours, for every far quake and every quake of DETAIL_MAG and
  up inside the radar's regions widened by WIDEN_DEG - chosen without the
  QTH, so which quakes a unit asks about says "the US" and no nearer. The
  grid and contours are asked for every such quake, not only those whose
  ShakeMap covers the QTH, for the same reason.

One of the clock's pictures from outside: asked only when the operator has
switched those on and the quakes with them, only while the clock is
showing. A failure keeps what is held, with its age, and leaves a line in
the log. Public domain.
"""
import gzip
import json
import logging
import math
import time
import urllib.request
from datetime import datetime, timezone
from email.utils import formatdate

from . import geo, radar

log = logging.getLogger("elmer")

FEED = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson"
USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT_S = 20
EVERY_S = 300            # the feed, at most this often
RETRY_S = 120            # after a failure
DETAIL_EVERY_S = 300     # a quake's details again, until its ShakeMap is out
ASKS_PER_CALL = 4        # details, grids and contours asked in one call at most; the rest wait
FAR_ALERTS = ("yellow", "orange", "red")     # USGS PAGER
FAR_MAG = 6.5
FAR_HOURS = 24
DETAIL_MAG = 4.5
WIDEN_DEG = 10.0
NEAR_MMI = 4.0           # IV, "felt indoors by many": near
SHAKEN_MMI = 6.0         # VI, "felt by all": in the shaken area, where damage begins
NEAR_HOURS = 24
UNMAPPED_MI = 300        # a quake with no ShakeMap yet this near is said, with nothing claimed
SMALL_MI = 100           # a small quake this near is a line, a fact about where
SMALL_HOURS = 6
PAST_KM = 400            # how far past the shaking's edge the bands are asked to reach
KM_MI = 1.609344

_feed = {"events": None, "fetched": 0.0, "tried": 0.0, "modified": None, "error": None, "failing_since": None}
_detail = {}      # quake id -> {"updated", "fetched", "tried", "shakemap", "pager", "error"}
_grids = {}       # address -> grid
_contours = {}    # address -> [{"mmi", "color", "lines"}]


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


def parse(feed):
    """The feed's quakes as [{id, mag, place, title, time, lat, lon,
    depth_km, alert, tsunami, url, detail, updated}], `time` an ISO UTC
    string. A quake with no position or magnitude is left out."""
    out = []
    for f in (feed or {}).get("features") or []:
        p, g = f.get("properties") or {}, (f.get("geometry") or {}).get("coordinates") or []
        if p.get("mag") is None or len(g) < 2 or p.get("time") is None:
            continue
        out.append({"id": f.get("id"), "mag": float(p["mag"]), "place": p.get("place") or "",
                    "title": p.get("title") or "", "type": p.get("type") or "earthquake",
                    "time": datetime.fromtimestamp(p["time"] / 1000, timezone.utc).isoformat(timespec="seconds"),
                    "lat": float(g[1]), "lon": float(g[0]), "depth_km": float(g[2]) if len(g) > 2 and g[2] is not None else None,
                    "alert": p.get("alert"), "tsunami": bool(p.get("tsunami")), "url": p.get("url") or "",
                    "detail": p.get("detail") or "", "updated": p.get("updated")})
    return out


def _hours(e, now):
    return (now - datetime.fromisoformat(e["time"]).timestamp()) / 3600.0


def far(e, now=None):
    """Whether a quake is one a station far away could help with: PAGER
    yellow or worse, M6.5 or more, or the tsunami flag, in FAR_HOURS."""
    now = now or time.time()
    return 0 <= _hours(e, now) <= FAR_HOURS and (
        e.get("alert") in FAR_ALERTS or e["mag"] >= FAR_MAG or e.get("tsunami"))


def in_regions(lat, lon):
    """Inside the radar's regions widened by WIDEN_DEG - the US and its
    territories and round them, with no QTH in it."""
    for r in radar.REGIONS:
        w, e, s, n = r["box"]
        if s - WIDEN_DEG <= lat <= n + WIDEN_DEG:
            for x in (lon, lon - 360.0, lon + 360.0):
                if w - WIDEN_DEG <= x <= e + WIDEN_DEG:
                    return True
    return False


def wanted(e, now=None):
    """Whether a quake's details, grid and contours are asked for: every far
    one, and every one of DETAIL_MAG and up in the widened regions, in the
    last day. Decided without the QTH."""
    now = now or time.time()
    return far(e, now) or (e["mag"] >= DETAIL_MAG and 0 <= _hours(e, now) <= NEAR_HOURS
                           and in_regions(e["lat"], e["lon"]))


def shakemap(detail):
    """From a quake's details: its preferred ShakeMap, as {box: (w, e, s, n),
    maxmmi, grid, contours, version}, or None while it has none; and its
    PAGER alert level, or None."""
    products = ((detail or {}).get("properties") or {}).get("products") or {}
    pager = None
    for p in products.get("losspager") or []:
        pager = (p.get("properties") or {}).get("alertlevel") or None
        break
    for sm in products.get("shakemap") or []:
        props, contents = sm.get("properties") or {}, sm.get("contents") or {}
        grid = contents.get("download/coverage_mmi_low_res.covjson") or contents.get("download/coverage_mmi_medium_res.covjson")
        lines = contents.get("download/cont_mmi.json")
        try:
            box = tuple(float(props[k]) for k in ("minimum-longitude", "maximum-longitude",
                                                   "minimum-latitude", "maximum-latitude"))
        except (KeyError, TypeError, ValueError):
            continue
        if not grid:
            continue
        maxmmi = props.get("maxmmi")
        try:
            maxmmi = float(maxmmi)
            maxmmi = None if math.isnan(maxmmi) else maxmmi
        except (TypeError, ValueError):
            maxmmi = None
        return {"box": box, "maxmmi": maxmmi, "grid": grid["url"], "contours": lines["url"] if lines else None,
                "version": props.get("version"), "source": sm.get("source")}, pager
    return None, pager


def read_grid(covjson):
    """A ShakeMap's CoverageJSON intensity grid as {x0, dx, nx, y0, dy, ny,
    values}: values row by row from the south, as the USGS writes them."""
    ax = covjson["domain"]["axes"]
    x, y = ax["x"], ax["y"]
    rng = covjson["ranges"]["MMI"]
    nx, ny = int(x["num"]), int(y["num"])
    values = [float(v) if v is not None else float("nan") for v in rng["values"]]
    if len(values) != nx * ny:
        raise ValueError("the grid is %d values, not %d by %d" % (len(values), nx, ny))
    return {"x0": float(x["start"]), "dx": (float(x["stop"]) - float(x["start"])) / max(1, nx - 1), "nx": nx,
            "y0": float(y["start"]), "dy": (float(y["stop"]) - float(y["start"])) / max(1, ny - 1), "ny": ny,
            "values": values}


def mmi_at(grid, lat, lon):
    """The intensity at a place, between the grid's four nearest points, or
    None outside the grid."""
    fx, fy = (lon - grid["x0"]) / grid["dx"], (lat - grid["y0"]) / grid["dy"]
    if not (0 <= fx <= grid["nx"] - 1 and 0 <= fy <= grid["ny"] - 1):
        return None
    i, j = min(int(fx), grid["nx"] - 2), min(int(fy), grid["ny"] - 2)
    tx, ty = fx - i, fy - j
    v = grid["values"]
    at = lambda jj, ii: v[jj * grid["nx"] + ii]  # noqa: E731
    got = ((1 - tx) * (1 - ty) * at(j, i) + tx * (1 - ty) * at(j, i + 1)
           + (1 - tx) * ty * at(j + 1, i) + tx * ty * at(j + 1, i + 1))
    return None if math.isnan(got) else got


def edge_km(grid, lat, lon, below=NEAR_MMI):
    """How far from a place to the nearest point of the grid where the
    shaking is below `below`, and whether that is past the grid's edge
    instead (the whole map shaking at least that much): (km, beyond)."""
    best = None
    v, nx = grid["values"], grid["nx"]
    for j in range(grid["ny"]):
        y = grid["y0"] + j * grid["dy"]
        for i in range(nx):
            m = v[j * nx + i]
            if m < below:
                km = geo.distance_km(lat, lon, y, grid["x0"] + i * grid["dx"])
                if best is None or km < best:
                    best = km
    if best is not None:
        return best, False
    w, e = grid["x0"], grid["x0"] + (nx - 1) * grid["dx"]
    s, n = grid["y0"], grid["y0"] + (grid["ny"] - 1) * grid["dy"]
    return min(geo.distance_km(lat, lon, lat, w), geo.distance_km(lat, lon, lat, e),
               geo.distance_km(lat, lon, s, lon), geo.distance_km(lat, lon, n, lon)), True


def read_contours(geojson):
    """A ShakeMap's intensity contours as [{mmi, color, lines}], each line
    [[lon, lat], ...] to a thousandth of a degree."""
    out = []
    for f in (geojson or {}).get("features") or []:
        p, g = f.get("properties") or {}, f.get("geometry") or {}
        parts = [g["coordinates"]] if g.get("type") == "LineString" else g.get("coordinates") or []
        lines = [[[round(x, 3), round(y, 3)] for x, y, *_ in part] for part in parts if len(part) > 1]
        if lines and p.get("value") is not None:
            out.append({"mmi": float(p["value"]), "color": p.get("color") or "#ffffff", "lines": lines})
    return out


def _ask_feed(now):
    s = _feed
    wait = RETRY_S if s["error"] else EVERY_S
    if now - max(s["fetched"], s["tried"]) < wait:
        return
    s["tried"] = now
    try:
        body, modified = _get(FEED, s["modified"] if s["events"] is not None else None)
        if body is not None:
            s["events"] = parse(json.loads(body.decode("utf-8", "replace")))
        s.update(fetched=now, modified=modified, error=None, failing_since=None)
    except Exception as exc:
        s["error"] = str(exc) or exc.__class__.__name__
        s["failing_since"] = s["failing_since"] or now
        log.warning("Earthquakes: the USGS did not answer (%s); %s", s["error"],
                    "keeping the quakes from %d minutes ago" % ((now - s["fetched"]) / 60)
                    if s["events"] is not None else "there are none in hand yet")


def _ask_details(now):
    """Details, grids and contours for the quakes wanted, ASKS_PER_CALL at
    most a call, the newest first; a quake whose details are in hand is
    asked again when the feed says it was updated, or, with no ShakeMap
    yet, after DETAIL_EVERY_S."""
    asks = 0
    for e in sorted(_feed["events"] or [], key=lambda q: q["time"], reverse=True):
        if asks >= ASKS_PER_CALL:
            return
        if not wanted(e, now) or not e["detail"]:
            continue
        d = _detail.setdefault(e["id"], {"updated": None, "fetched": 0.0, "tried": 0.0, "shakemap": None,
                                         "pager": None, "error": None})
        stale = d["updated"] != e["updated"] and (d["shakemap"] is not None or now - d["tried"] >= DETAIL_EVERY_S)
        if d["fetched"] == 0.0 and now - d["tried"] >= (RETRY_S if d["error"] else 0) or stale:
            d["tried"] = now
            asks += 1
            try:
                body, _ = _get(e["detail"])
                d["shakemap"], d["pager"] = shakemap(json.loads(body.decode("utf-8", "replace")))
                d.update(updated=e["updated"], fetched=now, error=None)
            except Exception as exc:
                d["error"] = str(exc) or exc.__class__.__name__
                log.warning("Earthquakes: the USGS did not give the details of %s (%s)", e["title"] or e["id"], d["error"])
                continue
        sm = d["shakemap"]
        if not sm:
            continue
        for address, held, read in ((sm["grid"], _grids, lambda b: read_grid(json.loads(b))),
                                    (sm["contours"], _contours, lambda b: read_contours(json.loads(b)))):
            if not address or address in held or asks >= ASKS_PER_CALL:
                continue
            asks += 1
            try:
                body, _ = _get(address)
                held[address] = read(body.decode("utf-8", "replace"))
            except Exception as exc:
                log.warning("Earthquakes: the ShakeMap of %s did not come (%s)", e["title"] or e["id"], exc)


def current(now=None):
    """The quakes in hand, asking the USGS when it is time: {ok, quakes,
    age_minutes, error, failing_since}, each quake with `shakemap`, `pager`
    and, when its grid and contours are in hand, those."""
    now = now or time.time()
    _ask_feed(now)
    if _feed["events"] is not None:
        _ask_details(now)
    quakes = []
    for e in _feed["events"] or []:
        d = _detail.get(e["id"]) or {}
        sm = d.get("shakemap")
        quakes.append(dict(e, pager=d.get("pager") or e.get("alert"), shakemap=sm,
                           grid=_grids.get(sm["grid"]) if sm else None,
                           contours=_contours.get(sm["contours"]) if sm and sm.get("contours") else None))
    out = {"ok": _feed["events"] is not None, "quakes": quakes, "error": _feed["error"],
           "failing_since": datetime.fromtimestamp(_feed["failing_since"], timezone.utc).isoformat(timespec="minutes")
           if _feed["failing_since"] else None}
    if _feed["events"] is not None:
        out["age_minutes"] = round((now - _feed["fetched"]) / 60)
    return out


def _bands(km, snap, unit=None):
    """The bands that carry a path this long from here now, best first."""
    from . import propagation
    got = propagation.path_bands(max(km, 1.0), fof2=snap.get("fof2"),
                                 hmf2=snap.get("hmf2") or propagation.HMF2_DEFAULT,
                                 elevation=snap.get("elevation_used") or 0.0,
                                 k_index=snap.get("k_index") or 2.0, muf=snap.get("muf"), unit=unit)
    # The amateur bands: 11 m is the citizens band, not a station's way out.
    rows = [r for r in got["bands"] if r["works"] and r["mhz"] <= 30.0 and r["band"] not in propagation.PERSONAL]
    return sorted(rows, key=lambda r: -(r.get("score") or 0))


def _reach_here(mhz, lat, lon, snap, at_lat, at_lon, station=None, when=None):
    """The reach map's score for a band at one place, from a window of a few
    cells round it - the map the far screen draws, for the station antenna
    as it draws it, read where the place is. The round trip, not one way:
    a station there has to be heard here as well as hear you, with the sun
    at both ends and the noise at both (Scott, 2026-12-07)."""
    from . import antenna_advice, patterns, propagation
    antenna = patterns.station_reach_antenna(station, mhz)
    watts = 100.0 * (10.0 ** (-antenna_advice.DUCK_LOSS_DB / 10.0) if antenna and station["kind"] == "duck" else 1.0)
    top = max(-89.0, min(89.0, at_lat + 1.0))
    made = propagation.reach_map(mhz, lat, lon, snap, step=1.0, window=(top, top - 2.0, at_lon - 1.0, 2.0),
                                 watts=watts, antenna=antenna, mode="round", describe=False, when=when)
    cells, cols = made["cells"], made["cols"]
    r = max(0, min(made["rows"] - 1, round((made["lat0"] - at_lat) / made["step"])))
    c = max(0, min(cols - 1, round(((at_lon - made["lon0"]) % 360) / made["step"])))
    return cells[r * cols + c]


_choice = {}      # (where, the sky's reading, the antenna) -> the reach, best first
CHOICES_KEPT = 64
# The reach map's score at a place, in words: the Band Plan's own breaks
# for a spot on its map (bandplan.js, bpSpotReach), where under 20 is "all
# but shut" and is not offered at all, and 20 to 35, its "poor", is the
# band still worth trying (Scott, 2026-12-06).
REACH_WORDS = ((60, "good"), (35, "fair"), (20, "worth trying"))
REACH_LEAST = REACH_WORDS[-1][0]


def reach_words(score):
    return next((words for least, words in REACH_WORDS if score >= least), None)


def far_reach(key, lat, lon, snap, at_lat, at_lon, station=None, when=None):
    """Every amateur HF band that carries a contact with a far place from
    here now, both ways, best chance first, as [{band, score, words}]: each
    scored by the reach map's round trip where the place is, for the
    station antenna, so that what a line
    says and the map drawn for it cannot disagree (Scott, 2026-12-06: an
    alert named 12 m, nearly closed here, where the reach map showed 40 m
    covering the place - the line had taken the band rated best at the QTH,
    not the band that reaches there). A band the map scores under
    REACH_LEAST there is not listed. `key` names the place (a quake's id,
    a volcano's number, a storm's); the answer is kept until the sky's
    reading or the antenna changes. Used for every alert with a place, and
    the far quake's and volcano's screens draw the first. `when` is now
    unless given, which only a test does."""
    from . import propagation
    if not snap or not snap.get("ok"):
        return []
    whose = (key, round(at_lat, 1), round(at_lon, 1), snap.get("fetched"), snap.get("muf"),
             json.dumps(station, sort_keys=True) if station else None, when)
    if whose not in _choice:
        scored = [(round(_reach_here(mhz, lat, lon, snap, at_lat, at_lon, station, when)), name)
                  for name, mhz, _group in propagation.BANDS
                  if mhz <= 30.0 and name not in propagation.PERSONAL]
        if len(_choice) >= CHOICES_KEPT:
            _choice.clear()
        _choice[whose] = [{"band": name, "score": score, "words": reach_words(score)}
                          for score, name in sorted(scored, key=lambda s: -s[0]) if score >= REACH_LEAST]
    return [dict(r) for r in _choice[whose]]


def view(got, lat, lon, snap, now=None, unit=None, station=None):
    """What the clock shows, from current(): the near quake, if one is
    shaking the QTH; the far ones; those near with no ShakeMap yet; and the
    small ones near. Each with its distance and bearing from the QTH."""
    now = now or time.time()
    located = lat is not None and lon is not None
    out = {"near": None, "far": [], "unmapped": [], "small": []}
    for e in got["quakes"]:
        q = {k: e[k] for k in ("id", "mag", "place", "title", "time", "lat", "lon", "depth_km", "pager",
                               "tsunami", "url")}
        q["hours"] = round(_hours(e, now), 2)
        if located:
            km, bearing = geo.great_circle(lat, lon, e["lat"], e["lon"])
            q.update(km=round(km), bearing=round(bearing))
        q["maxmmi"] = (e["shakemap"] or {}).get("maxmmi")
        q["contours"] = e["contours"]
        mmi = mmi_at(e["grid"], lat, lon) if located and e["grid"] else None
        if mmi is not None and mmi >= NEAR_MMI and q["hours"] <= NEAR_HOURS:
            q["mmi_here"] = round(mmi, 1)
            q["shaken"] = mmi >= SHAKEN_MMI
            if out["near"] is None or mmi > out["near"]["mmi_here"]:
                out["near"] = (q, e)
            continue
        if far(e, now):
            out["far"].append(q)
        elif located and e["shakemap"] is None and wanted(e, now) and q["km"] <= UNMAPPED_MI * KM_MI:
            out["unmapped"].append(q)
        elif located and q["km"] <= SMALL_MI * KM_MI and q["hours"] <= SMALL_HOURS and e["type"] == "earthquake":
            out["small"].append(q)
    if out["near"]:
        q, e = out["near"]
        km, beyond = edge_km(e["grid"], lat, lon)
        q["edge_km"], q["edge_beyond"] = round(km), beyond
        if snap and snap.get("ok"):
            at_edge = {r["band"] for r in _bands(km, snap, unit)}
            past = _bands(km + PAST_KM, snap, unit)
            q["bands"] = [r["band"] for r in past if r["band"] in at_edge] or [r["band"] for r in past]
            q["how"] = {r["band"]: r["how"] for r in past}
        out["near"] = q
    rank = {"red": 0, "orange": 1, "yellow": 2}
    out["far"].sort(key=lambda q: (rank.get(q["pager"], 3), -q["mag"]))
    out["unmapped"].sort(key=lambda q: q["km"])
    out["small"].sort(key=lambda q: q["km"])
    if out["far"] and located and snap and snap.get("ok"):
        q = out["far"][0]
        q["reach"] = far_reach(q["id"], lat, lon, snap, q["lat"], q["lon"], station=station)
        q["bands"] = [r["band"] for r in q["reach"]]
        q["band"] = q["bands"][0] if q["bands"] else None
    # Only the quakes a screen draws carry their contours to the page.
    for q in out["far"][1:] + out["unmapped"] + out["small"]:
        q.pop("contours", None)
    return out
