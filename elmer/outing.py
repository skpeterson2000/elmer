"""A day out: the parks and summits somebody means to drive to, in order.

The Parks and summits page answers "what is near" and "will it count". The
question the night before is different: these two parks, Saturday, the
first at nine - how far is each leg, how much daylight is left at the
second, which bands will be open from there at that hour, and is it going
to rain. Every one of those has an answer the unit can give from what it
holds or can compute, and none of them is worth working out at the
trailhead. So this keeps the plan, and says each of those things against
each stop.

**What is computed and what is fetched.** The legs are straight lines, the
sun is arithmetic, and the bands are the forecast run from the stop's own
position at the hour of the stop, from today's flux and K index - the sun
is exactly known days ahead, the flux and the field are not, and the page
says so. None of that fetches. What does is **Pack for the day**, a press:
each stop's record from its program, the weather at each stop at its hour
from the National Weather Service, and the towns, parks, summits and
ground around the first stop, as trip.py packs any place. Then a valley
with no bars still has the day's plan in it.

**The UTC day.** A stop that runs past 0000 UTC is two POTA days, and in
the Americas that is the early evening. The plan says so against the stop,
because that is the one fact about an activation most often learned too
late.

The plan is the account's own, kept in its row of the kv table like the
rest of what a person has set up.
"""
import json
import logging
import math
from datetime import datetime, timedelta, timezone

from . import celestial, db, geo, programs, propagation, references

log = logging.getLogger("elmer")

KEY = "outing"
MAX_STOPS = 6
DEFAULT_HOURS = 1.5
# The amateur HF bands the forecast rates. 11 m is CB, and 6 m opens by
# sporadic E, which nothing forecasts a day ahead.
BANDS = [(name, mhz) for name, mhz, _group in propagation.BANDS
         if name not in propagation.PERSONAL and name != "6m"]
# How far ahead the forecast's flux and K are worth a sentence: past this
# the sun is still exact and the rest is today's.
SAME_SKY_HOURS = 36
# A band worth calling CQ on, on the forecast's own scale.
USABLE = 38


class Refused(ValueError):
    """A plan the page sent that cannot be kept, with the reason in words."""


def _parse(text):
    try:
        when = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _stamp(when):
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def plan(conn):
    """This account's plan, as kept - or an empty one."""
    got = db.kv_get(conn, KEY, None)
    if not isinstance(got, dict):
        return {"stops": [], "packed": None, "weather": {}}
    got.setdefault("stops", [])
    got.setdefault("packed", None)
    got.setdefault("weather", {})
    return got


def save(conn, body):
    """Keep a plan the page sent: the stops in order, each a reference, the
    moment the operator means to be on the air there (UTC), and how many
    hours. What was packed for a stop that is still in the plan is kept."""
    stops_in = body.get("stops") if isinstance(body, dict) else None
    if not isinstance(stops_in, list):
        raise Refused("a plan is a list of stops")
    if len(stops_in) > MAX_STOPS:
        raise Refused(f"{MAX_STOPS} stops is a long day already")
    from .logbook import program_of
    stops = []
    for raw in stops_in:
        ref = str((raw or {}).get("ref") or "").strip().upper()
        if not program_of(ref):
            raise Refused(f"{ref or 'that'} is not a park (US-1234) or a summit (W0D/BB-001)")
        at = _parse(raw.get("at"))
        if not at:
            raise Refused(f"when will you be on the air at {ref}?")
        try:
            hours = float(raw.get("hours") or DEFAULT_HOURS)
        except (TypeError, ValueError):
            raise Refused("the time at a stop is a number of hours")
        if not 0.25 <= hours <= 12:
            raise Refused("the time at a stop is between a quarter of an hour and twelve hours")
        stops.append({"ref": ref, "at": _stamp(at), "hours": round(hours, 2)})
    old = plan(conn)
    keep = {s["ref"] for s in stops}
    kept = {"stops": stops, "packed": old.get("packed") if stops else None,
            "weather": {k: v for k, v in (old.get("weather") or {}).items() if k in keep}}
    db.kv_set(conn, KEY, kept)
    return kept


def clear(conn):
    db.kv_set(conn, KEY, {"stops": [], "packed": None, "weather": {}})


# --------------------------------------------------------------------------
# what is said about each stop
# --------------------------------------------------------------------------

def _sun(lat, lon, at, until):
    """When the sun sets after the operator arrives, and how much light is
    left then - or that they arrive in the dark."""
    marks = celestial.crossings(lat, lon, at - timedelta(hours=12), 36.0, celestial.SUN_UPPER_LIMB)
    sets = [t for t, up in marks if not up and t > at - timedelta(hours=12)]
    rises = [t for t, up in marks if up]
    up_now = celestial._altitude(lat, lon, at) > celestial.SUN_UPPER_LIMB
    after = next((t for t in sets if t >= at), None)
    rise = next((t for t in rises if t >= at), None)
    out = {"up": up_now, "sets": _stamp(after) if after else None, "rises": _stamp(rise) if rise else None}
    if up_now and after:
        out["light_minutes"] = int((after - at).total_seconds() // 60)
        out["dark_before_end"] = after < until
    return out


def _utc_day(at, until):
    """Whether a stop runs past 0000 UTC, and when that is."""
    midnight = (at + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if until <= midnight:
        return None
    return {"at": _stamp(midnight), "minutes_in": int((midnight - at).total_seconds() // 60)}


def _bands(lat, lon, at, hours, snap):
    """How each HF band looks from the stop over the stay, best first: the
    forecast's score averaged over the hours there."""
    if not snap or not snap.get("ok"):
        return None
    k = snap.get("k_index") or 0
    span = max(1, int(math.ceil(hours)))
    start = at.replace(minute=0, second=0, microsecond=0)
    out = []
    for name, mhz in BANDS:
        try:
            rows = propagation.outlook(mhz, lat, lon, snap["sfi"], k, hours=span, start=start,
                                       hmf2=snap.get("hmf2") or propagation.HMF2_DEFAULT)
        except Exception as exc:     # noqa: BLE001 - one band's forecast is not worth the stop
            log.warning("outing: the forecast for %s could not be run: %s", name, exc)
            continue
        rows = rows[:span]
        score = round(sum(r["score"] for r in rows) / len(rows))
        out.append({"band": name, "score": score, "word": propagation._as_wall_word(score),
                    "usable": score >= USABLE})
    out.sort(key=lambda b: -b["score"])
    return out


def _record(ref):
    """What the program's record says, from disk only - never a fetch."""
    path = programs.CACHE / f"{ref.replace('/', '_')}.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not record.get("ok"):
        return None
    return {"sentence": programs.sentence(record), "fetched_at": record.get("fetched_at")}


def describe(conn, here, snap=None, now=None):
    """The plan with everything that can be said about each stop. `here` is
    where the day starts - the QTH, or the GPS - with lat and lon."""
    p = plan(conn)
    now = now or datetime.now(timezone.utc)
    stops, prev = [], here if here and here.get("lat") is not None else None
    for stop in p["stops"]:
        at = _parse(stop["at"])
        until = at + timedelta(hours=stop["hours"])
        held = references.find(stop["ref"]) or {}
        row = {"ref": stop["ref"], "at": stop["at"], "hours": stop["hours"], "ends": _stamp(until),
               "kind": held.get("kind") or ("summit" if "/" in stop["ref"] else "park"),
               "name": held.get("name") or "", "lat": held.get("lat"), "lon": held.get("lon"),
               "where": held.get("where") or "", "alt_m": held.get("alt_m"), "points": held.get("points"),
               "grid": held.get("grid") or ""}
        if row["lat"] is None:
            row["unknown"] = True
            stops.append(row)
            continue
        if prev is not None:
            km, bearing = geo.great_circle(prev["lat"], prev["lon"], row["lat"], row["lon"])
            row["leg"] = {"km": round(km), "bearing": round(bearing), "from": prev.get("label") or ""}
        row["sun"] = _sun(row["lat"], row["lon"], at, until)
        row["utc_day"] = _utc_day(at, until)
        row["bands"] = _bands(row["lat"], row["lon"], at, stop["hours"], snap)
        row["record"] = _record(stop["ref"])
        row["weather"] = (p.get("weather") or {}).get(stop["ref"])
        row["past"] = until < now
        stops.append(row)
        prev = {"lat": row["lat"], "lon": row["lon"], "label": stop["ref"]}
    first = _parse(p["stops"][0]["at"]) if p["stops"] else None
    return {"stops": stops, "packed": p.get("packed"),
            "same_sky": bool(first and (first - now).total_seconds() < SAME_SKY_HOURS * 3600),
            "sky": {"sfi": (snap or {}).get("sfi"), "k": (snap or {}).get("k_index")} if snap else None,
            "from": {"label": (here or {}).get("label") or ""}}


# --------------------------------------------------------------------------
# packing for the day
# --------------------------------------------------------------------------

def pack(conn, say=None):
    """Fetch and keep what the day will need: each stop's record, the
    weather at each stop at its hour, and the towns, parks, summits and
    ground around the first stop. Returns the lines said, and keeps the
    weather in the plan. Never raises: a stop that cannot be packed is said."""
    from . import trip, weather
    say = say or (lambda *_: None)
    p = plan(conn)
    lines = []

    def tell(text):
        lines.append(text)
        say(text)

    if not p["stops"]:
        tell("there are no stops to pack for")
        return lines
    got_weather = dict(p.get("weather") or {})
    for stop in p["stops"]:
        ref = stop["ref"]
        record = programs.lookup(ref, refresh=True)
        if record.get("ok") and not record.get("stale"):
            tell(f"{ref}: the program's record, kept")
        else:
            tell(f"{ref}: the program's record could not be had - {record.get('error') or 'no answer'}")
        held = references.find(ref) or {}
        if held.get("lat") is None:
            tell(f"{ref}: not in the held lists, so no position to ask the weather about")
            continue
        try:
            got = weather.at_hour(held["lat"], held["lon"], _parse(stop["at"]))
        except Exception as exc:     # noqa: BLE001 - weather is a bonus, never a fault
            log.warning("outing: the weather at a stop could not be fetched: %s", exc)
            got = None
            tell(f"{ref}: the weather could not be fetched - the National Weather Service covers the "
                 f"United States, and only about a week ahead")
        if got:
            got_weather[ref] = got
            tell(f"{ref}: the weather at that hour, kept")
    p = plan(conn)
    p["weather"] = {k: v for k, v in got_weather.items() if k in {s["ref"] for s in p["stops"]}}
    first = references.find(p["stops"][0]["ref"]) or {}
    if first.get("lat") is not None:
        ok, message, record = trip.prepare(f"{first['lat']},{first['lon']}", progress=say)
        for line in (record or {}).get("have", []):
            tell(f"around {p['stops'][0]['ref']}: {line}")
        for line in (record or {}).get("missing", []):
            tell(f"around {p['stops'][0]['ref']}: {line}")
    p["packed"] = _stamp(datetime.now(timezone.utc))
    db.kv_set(conn, KEY, p)
    return lines
