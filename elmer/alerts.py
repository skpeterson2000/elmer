"""The station clock's alerts panel: who may need a radio amateur now.

Scott, 2026-12-06: the clock's empty corner, where the log was, serves
better as an emergency and alert monitor - something that tells a station
from across the room that someone may need what it can do, and helps the
operator at the screen see what comes first and what to send where
(docs/plans/alerts.md).

This module asks nobody anything. It ranks what the clock's sources already
hold - the weather warnings (wxalerts), the earthquakes (quakes), the
volcanoes (volcanoes), the tsunami centers (tsunamis), the cyclone
centers (cyclones), GDACS (gdacs), and the amateur societies' and nets'
notices (notices) - into one list, and puts beside each the band that
reaches it from here now and where to listen. ELMER advises; it never
transmits and never contacts anyone (Scott, 2026-12-06).

The tiers, printed on the Station clock page and nowhere moved by a rule
that is not printed there:

1. **Here** - the operator's own station and family first:
   - a warning over the QTH that the NWS rates Severe or Extreme, or a
     tsunami warning or advisory over it, whatever its severity;
   - an earthquake shaking the QTH at VI or more (quakes.SHAKEN_MMI);
   - a volcano within volcanoes.NEAR_MI at WATCH or ORANGE and up.
2. **Someone may need a station now**:
   - a disaster GDACS rates red;
   - an earthquake the USGS's PAGER rates orange or red;
   - a tsunami warning anywhere, or a PTWC threat message;
   - a hurricane with watches or warnings out;
   - a volcano at WARNING or RED;
   - a post of the last three days in IARU Region 1's emergency news;
   - the Hurricane Watch Net saying it is active.
3. **Worth watching**:
   - a disaster GDACS rates orange;
   - any other warning the QTH's weather radio would sound;
   - an earthquake felt here (IV or V);
   - one PAGER rates yellow, or of M6.5 and up, or with the tsunami flag;
   - one near with no ShakeMap yet, and a small one near;
   - a tsunami advisory or watch;
   - any other storm an official center has named;
   - a volcano raised to WATCH or ORANGE within volcanoes.FRESH_DAYS;
   - one within NEAR_MI at ADVISORY or YELLOW;
   - the Hurricane Watch Net's page changed so that whether the net is
     active cannot be read.

A tsunami from the same quake as a listed earthquake (tsunamis.SAME_KM and
SAME_S) is said on the quake's line rather than a line of its own. So is
GDACS's color for a quake it shares with the USGS (the same distance and
time), for a storm of the same name, and for a volcano of the same name;
the line takes the higher of the two tiers.

Within a tier: those a band reaches from here now first, then the
source's own severity, then the nearest. The clock then puts, within each
tier, the lines on the screen it is showing first (clock.js, Scott,
2026-12-08): so each line keeps its place, as `lat` and `lon`.
"""
import json
import logging
import re

from . import paths

log = logging.getLogger("elmer")

TIER_WORDS = {1: "here", 2: "someone may need a station now", 3: "worth watching"}
SEVERE = ("Extreme", "Severe")          # the NWS's own severity words
# Over the QTH, these are here whatever the NWS's severity: an advisory is
# "Moderate", and a tsunami advisory still empties the beaches and harbors.
HERE_EVENTS = ("Tsunami Warning", "Tsunami Advisory")
PAGER_RANK = {"red": 3, "orange": 2, "yellow": 1, "green": 0}

_centers = None


def centers():
    """The IARU's emergency centers of activity, as shipped
    (data/emergency/iaru-centers.json): {"source", "taken", "regions":
    {"1": {"80m": [kHz, ...], ...}, ...}}."""
    global _centers
    if _centers is None:
        _centers = json.loads((paths.CONTENT / "emergency" / "iaru-centers.json").read_text(encoding="utf-8"))
    return _centers


def region(lat, lon):
    """The ITU region a place is in, 1, 2 or 3 (itu_regions)."""
    from .itu_regions import region as itu
    return itu(lat, lon)


def listen(lat, lon, bands):
    """Where to listen for a place: the first of `bands` (best first) that
    has an IARU emergency center of activity in the place's region, as
    {"region", "band", "khz": [...]}, or None."""
    table = centers()["regions"].get(str(region(lat, lon))) or {}
    for b in bands or []:
        if table.get(b):
            return {"region": region(lat, lon), "band": b, "khz": table[b]}
    return None


def _where(q):
    return {k: q[k] for k in ("km", "bearing") if q.get(k) is not None}


def weather(warn):
    """The weather warnings the QTH's NOAA Weather Radio would sound."""
    out = []
    if not warn or not warn.get("on") or not warn.get("covered") or not warn.get("ok"):
        return out
    tx = warn["tx"]
    for a in warn.get("alerts") or []:
        severe = a.get("severity") in SEVERE
        out.append({"id": "wx " + a["event"] + " " + (a.get("onset") or ""), "kind": "weather", "screen": "radar",
                    "tier": 1 if a.get("over") and (severe or a["event"] in HERE_EVENTS) else 3,
                    "severity": 2 if severe else 1, "title": a["event"], "what": a.get("what") or "",
                    "over": bool(a.get("over")),
                    "ends": a.get("ends"), "source": "NWS",
                    "nwr": {"call": tx["call"], "site": tx["site"], "freq": tx["freq"]}})
    return out


def earthquakes(view, snap, unit):
    """The earthquakes: the one shaking here, the far ones, and those near
    with no ShakeMap yet or small."""
    out = []
    if not view:
        return out
    near = view.get("near")
    if near:
        shaken = bool(near.get("shaken"))
        out.append(dict(_where(near), id="quake " + near["id"], kind="quake", screen="quake",
                        tier=1 if shaken else 3, severity=near["mmi_here"], title="M%.1f earthquake" % near["mag"],
                        mmi_here=near["mmi_here"], shaken=shaken, place=near["place"], when=near["time"],
                        bands=near.get("bands") or [], at=(near["lat"], near["lon"]), source="USGS"))
    for n, q in enumerate(view.get("far") or []):
        pager = PAGER_RANK.get(q.get("pager") or "", 0)
        out.append(dict(_where(q), id="quake " + q["id"], kind="quake", screen="quake" if n == 0 else None,
                        tier=2 if pager >= 2 else 3, severity=pager + q["mag"] / 10.0,
                        title="M%.1f earthquake" % q["mag"], pager=q.get("pager"), tsunami=bool(q.get("tsunami")),
                        place=q["place"], when=q["time"], bands=q.get("bands"), band=q.get("band"), reach=q.get("reach"),
                        at=(q["lat"], q["lon"]), source="USGS"))
    for kind, qs in (("unmapped", view.get("unmapped") or []), ("small", view.get("small") or [])):
        for q in qs[:1]:
            out.append(dict(_where(q), id="quake " + q["id"], kind="quake", screen=None, tier=3, severity=q["mag"] / 10.0,
                            title="M%.1f earthquake" % q["mag"], place=q["place"], when=q["time"],
                            unmapped=kind == "unmapped", bands=[], source="USGS"))
    return out


def volcanoes_(view, snap, unit):
    """The volcanoes the clock gives a turn (volcanoes.listed: WARNING or
    RED, WATCH or ORANGE raised within FRESH_DAYS or near), and any within
    NEAR_MI. One that has stood at WATCH or ORANGE longer is a mark on the
    map, not a line."""
    from . import volcanoes
    out = []
    if not view:
        return out
    first = (view.get("first") or {}).get("vnum")
    for v in view.get("marked") or []:
        near = bool(v.get("near"))
        if not near and not volcanoes.listed(v):
            continue
        tier = 1 if near and v["rank"] >= 2 else 2 if v["rank"] >= 3 else 3
        out.append(dict(_where(v), id="volcano " + v["vnum"], kind="volcano",
                        screen="volcano" if v["vnum"] == first else None, tier=tier, severity=v["rank"],
                        title=v["name"] + " volcano", name=v["name"], region=v.get("region"), alert=v.get("alert"),
                        color=v.get("color"), near=near, since=v.get("changed"), fresh=v.get("fresh"),
                        bands=v.get("bands"), band=v.get("band"),
                        reach=v.get("reach"),
                        at=(v["lat"], v["lon"]), source="USGS"))
    return out


def tsunamis_(view, snap, unit):
    """The tsunami events standing: a warning or a threat message is
    tier 2, an advisory or a watch tier 3."""
    out = []
    for e in (view or {}).get("events") or []:
        out.append(dict(_where(e), id="tsunami " + e["event"], kind="tsunami", screen=None,
                        tier=2 if e["level"] >= 3 else 3, severity=e["level"] + (e.get("mag") or 0) / 10.0,
                        title=e["words"], centers=e["centers"], place=e["place"], mag=e.get("mag"),
                        area=e.get("area") or "", when=e["when"], origin=e.get("origin"), bands=None,
                        at=(e["lat"], e["lon"]), source="NOAA tsunami centers", url=e.get("url")))
    return out


def cyclones_(view, snap, unit):
    """The named storms: a hurricane with watches or warnings out is tier 2,
    the rest tier 3."""
    out = []
    for c in (view or {}).get("storms") or []:
        title = (c["words"] + " " + c["name"]).strip()
        out.append(dict(_where(c), id="storm " + c["id"], kind="storm", screen=None,
                        tier=2 if c["cls"] == "HU" and c["warnings"] else 3, severity=(c.get("kt") or 0) / 100.0,
                        title=title, name=c["name"], category=c.get("category"), kt=c.get("kt"),
                        warnings=c.get("warnings"),
                        center=c["center"], when=c.get("updated"), bands=None, at=(c["lat"], c["lon"]),
                        source=c["center"], url=c.get("url")))
    return out


def gdacs_(view, snap, unit):
    """GDACS's disasters: red is tier 2, orange tier 3."""
    out = []
    for e in (view or {}).get("events") or []:
        out.append(dict(_where(e), id="gdacs " + e["id"], kind="gdacs", screen=None, tier=2 if e["level"] >= 3 else 3,
                        severity=e["level"], title=e["title"], hazard=e["hazard"], name=e["name"], color=e["color"],
                        words=e["words"], country=e["country"], when=e["when"], latest=e["latest"],
                        bands=None, at=(e["lat"], e["lon"]), source="GDACS",
                        url=e["url"]))
    return out


def notices_(view):
    """The amateur notices: an IARU Region 1 post, or the Hurricane Watch
    Net saying it is active, is tier 2; the net's page no longer readable,
    tier 3. None has a place, so none has a band."""
    out = []
    view = view or {}
    for p in view.get("posts") or []:
        out.append({"id": "iaru " + p["url"], "kind": "notice", "screen": None, "tier": 2, "severity": 0,
                    "title": p["title"], "when": p["when"], "bands": [], "source": "IARU Region 1", "url": p["url"]})
    hwn = view.get("hwn")
    if hwn and hwn["state"] in ("active", "changed"):
        from . import notices
        out.append({"id": "hwn " + hwn["state"], "kind": "net", "screen": None, "tier": 2 if hwn["state"] == "active" else 3,
                    "severity": 0, "title": "Hurricane Watch Net", "state": hwn["state"], "words": hwn["words"],
                    "level": hwn["level"], "bands": [], "source": "Hurricane Watch Net", "url": notices.HWN})
    return out


def _same_name(a, b):
    """GDACS's "MELISSA-25" and the NHC's "Melissa"; "Kanlaon" and "Kanlaon"."""
    a = re.sub(r"-\d\d$", "", (a or "").strip()).strip().lower()
    return bool(a) and a == (b or "").strip().lower()


def _with_gdacs(items, events):
    """GDACS's color on the line already there for the same quake, storm or
    volcano, which takes the higher of the two tiers; the rest stand on
    their own."""
    from . import geo, tsunamis
    from datetime import datetime
    left = []
    for g in events:
        for i in items:
            if g["hazard"] == "EQ" and i["kind"] == "quake" and i.get("at"):
                try:
                    apart_s = abs(datetime.fromisoformat(i["when"]).timestamp() - datetime.fromisoformat(g["when"]).timestamp())
                except (KeyError, TypeError, ValueError):
                    continue
                same = (apart_s <= tsunamis.SAME_S and
                        geo.great_circle(i["at"][0], i["at"][1], g["at"][0], g["at"][1])[0] <= tsunamis.SAME_KM)
            else:
                same = (g["hazard"], i["kind"]) in (("TC", "storm"), ("VO", "volcano")) and _same_name(g["name"], i.get("name"))
            if same:
                i.setdefault("gdacs", g["color"])
                i["tier"] = min(i["tier"], g["tier"])
                break
        else:
            left.append(g)
    return items + left


def _with_quakes(items, waves):
    """A tsunami from a listed quake goes on the quake's line, which takes
    the higher of the two tiers; the rest stand on their own."""
    from . import geo, tsunamis
    from datetime import datetime
    left = []
    for t in waves:
        for q in items:
            if q["kind"] != "quake" or not q.get("at") or t.get("origin") is None:
                continue
            try:
                apart_s = abs(datetime.fromisoformat(q["when"]).timestamp() - t["origin"])
            except (KeyError, TypeError, ValueError):
                continue
            if apart_s <= tsunamis.SAME_S and geo.great_circle(q["at"][0], q["at"][1], t["at"][0], t["at"][1])[0] <= tsunamis.SAME_KM:
                q.setdefault("wave", {"words": t["title"], "centers": t["centers"]})
                q["tier"] = min(q["tier"], t["tier"])
                q["severity"] = max(q.get("severity") or 0, t["severity"])
                break
        else:
            left.append(t)
    return items + left


def rank(items):
    """The tiers in order; within one, those a band reaches now first,
    then the source's own severity, then the nearest."""
    return sorted(items, key=lambda i: (i["tier"], 0 if i.get("bands") or i["kind"] == "weather" else 1,
                                        -(i.get("severity") or 0), i.get("km") if i.get("km") is not None else 0))


def assemble(warn, quake_view, volcano_view, snap, unit=None, tsunami_view=None, cyclone_view=None,
             gdacs_view=None, notice_view=None, here=None, station=None):
    """The panel: {items, watching}. Each item ranked, with where to listen
    beside it; `watching` each source on, with the age of its reading.

    `here` is the QTH (lat, lon) and `station` the station antenna record:
    a line with a place whose view did not already choose its band has it
    chosen here as the far screens choose theirs (quakes.far_reach): every
    band the reach map scores at the place, best chance first, so the line
    and the map agree."""
    from . import quakes
    items = _with_quakes(weather(warn) + earthquakes(quake_view, snap, unit), tsunamis_(tsunami_view, snap, unit))
    items += volcanoes_(volcano_view, snap, unit) + cyclones_(cyclone_view, snap, unit)
    items = _with_gdacs(items, gdacs_(gdacs_view, snap, unit)) + notices_(notice_view)
    for i in items:
        if i.get("bands") is None:
            i["reach"] = (quakes.far_reach(i["id"], here[0], here[1], snap, i["at"][0], i["at"][1], station=station)
                          if here and i.get("at") else [])
            i["bands"] = [r["band"] for r in i["reach"]]
        if i.get("at") and i.get("bands"):
            i["band"] = i.get("band") or i["bands"][0]
            order = [i["band"]] + [b for b in i["bands"] if b != i["band"]]
            i["listen"] = listen(i["at"][0], i["at"][1], order)
        at = i.pop("at", None)
        if at:
            i["lat"], i["lon"] = at
        i["tier_words"] = TIER_WORDS[i["tier"]]
    watching = []
    sources = [("NWS", warn if warn and warn.get("covered") else None), ("USGS quakes", quake_view),
               ("USGS volcanoes", volcano_view), ("tsunami centers", tsunami_view)]
    if cyclone_view and cyclone_view.get("on"):
        sources += [("NHC", dict(cyclone_view["nhc"], on=True)), ("WMO", dict(cyclone_view["wmo"], on=True))]
    sources.append(("GDACS", gdacs_view))
    if notice_view and notice_view.get("on"):
        sources.append(("IARU Region 1", dict(notice_view["iaru"], on=True)))
        if notice_view.get("hwn_read"):
            sources.append(("Hurricane Watch Net", dict(notice_view["hwn_read"], on=True)))
    for name, got in sources:
        if got and got.get("on"):
            watching.append({"source": name, "ok": bool(got.get("ok")), "age_minutes": got.get("age_minutes"),
                             "failing_since": got.get("failing_since")})
    return {"items": rank(items), "watching": watching}
