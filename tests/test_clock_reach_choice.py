#!/usr/bin/env python3
"""The bands an alert names for a far place are the reach map's, best first.

    python3 tests/test_clock_reach_choice.py

What is being proved, and why:

- An alert line used to name the band rated best at the QTH (the sky over
  here, path_bands' score), whatever the place: 17 m for nearly every
  place at every hour, and on Scott's clock 12 m, nearly closed there,
  for a place the reach map showed 40 m covering (2026-12-06). Now every
  amateur HF band is scored by the reach map itself where the place is,
  and the bands at REACH_LEAST and up are listed, best chance first, each
  with the words for its score: "good" from 60, "fair" from 35, "worth
  trying" from 20, the Band Plan's own breaks for a spot on its map.
- The list is what the reach map says at that place: the same scores, in
  the same order, as the map read directly, and leaving out the antenna's
  description for the page (describe=False) changes no cell.
- The regression, fixed in time: Jamaica at 03:00 UTC from Minnesota,
  where the old choice was 20 m and the map's best is 40 m, said on a
  storm's line and a GDACS line by alerts.assemble.
- The round trip, not one way (Scott, 2026-12-07: "the calculation should
  be for round-trip communications, not just what should work at the
  volcano"): a band is listed only if a station there would be heard here
  as well as hear you - the sun read at both ends, and the reply heard
  over the noise at the QTH. The regression: Great Sitkin from Minnesota
  at 14:09 UTC, the sun just up here and the Aleutians in the dark, with a
  screwdriver at 40 ft. One way listed 60 m, 80 m and 160 m; the morning
  absorption at this end leaves 60 m alone worth trying. No band scores
  better round trip than one way, and on the afternoon 20 m opening to
  Alaska it is listed.
- The station antenna is the one the reach screen draws for: a dipole
  gives other scores than the sky alone, and an answer kept for one is not
  given for the other.
- The Band Plan's reach map, whose antenna is now built by the same
  helper, still draws the station's antenna as before.

Nothing here touches the network.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer

FAILS = []
PEQUOT = (46.6, -94.31)
JAMAICA = (18.1, -77.3)
SNAP = {"ok": True, "sfi": 150, "k_index": 2, "muf": 22.0, "fof2": 6.5, "hmf2": 290, "elevation_used": 20.0,
        "fetched": "2026-12-06T16:00:00+00:00"}
NIGHT = datetime(2026, 12, 6, 3, 0, tzinfo=timezone.utc)
DIPOLE = {"kind": "dipole", "height_ft": 35.0, "heading_deg": 90.0}


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


def direct(mhz, at, station=None, when=NIGHT, mode="round"):
    """The reach map read at a place the long way: the whole description
    drawn, the cell nearest the place."""
    from elmer import antenna_advice, patterns, propagation
    antenna = patterns.station_reach_antenna(station, mhz)
    watts = 100.0 * (10.0 ** (-antenna_advice.DUCK_LOSS_DB / 10.0) if station and station["kind"] == "duck" else 1.0)
    top = at[0] + 1.0
    made = propagation.reach_map(mhz, *PEQUOT, SNAP, step=1.0, window=(top, top - 2.0, at[1] - 1.0, 2.0),
                                 watts=watts, antenna=antenna, when=when, mode=mode)
    r = round((made["lat0"] - at[0]) / made["step"])
    c = round(((at[1] - made["lon0"]) % 360) / made["step"])
    return round(made["cells"][r * made["cols"] + c])


def words():
    from elmer import quakes
    print("\n-- a score in words --")
    check("60 good, 59 fair, 35 fair, 34 worth trying, 20 worth trying, 19 not offered",
          [quakes.reach_words(s) for s in (60, 59, 35, 34, 20, 19)],
          ["good", "fair", "fair", "worth trying", "worth trying", None])


def the_map():
    from elmer import propagation, quakes
    print("\n-- the list is the reach map's --")
    for name, at, station in (("Jamaica, the sky alone", JAMAICA, None), ("Jamaica, a dipole", JAMAICA, DIPOLE),
                              ("Great Sitkin, the sky alone", (52.08, -176.13), None)):
        got = quakes.far_reach(name, *PEQUOT, SNAP, *at, station=station, when=NIGHT)
        scores = {b: direct(mhz, at, station) for b, mhz, _ in propagation.BANDS
                  if mhz <= 30.0 and b not in propagation.PERSONAL}
        want = sorted((b for b in scores if scores[b] >= quakes.REACH_LEAST), key=lambda b: -scores[b])
        check(name + ": the bands the map scores 20 and up there, best first", [r["band"] for r in got], want)
        check("  each with the map's score and its words",
              all(r["score"] == scores[r["band"]] and r["words"] == quakes.reach_words(r["score"]) for r in got), True)


def regression():
    from elmer import alerts, geo, quakes
    print("\n-- Jamaica at night: the map's band, not the QTH's --")
    km, bearing = geo.great_circle(*PEQUOT, *JAMAICA)
    old = [r["band"] for r in quakes._bands(km, SNAP)][0]
    best = quakes.far_reach("x", *PEQUOT, SNAP, *JAMAICA, when=NIGHT)
    check("the band rated best over the QTH was 20 m; the map's best there is 40 m", (old, best[0]["band"]),
          ("20m", "40m"))
    real = quakes.far_reach
    quakes.far_reach = lambda *a, **k: real(*a, when=NIGHT, **k)
    try:
        storm = {"id": "al992026", "words": "Hurricane", "name": "Example", "cls": "HU", "warnings": True,
                 "category": 2, "kt": 90, "center": "NHC", "updated": "2026-12-06T02:00+00:00",
                 "lat": JAMAICA[0], "lon": JAMAICA[1], "km": round(km), "bearing": round(bearing), "url": ""}
        event = {"id": "TC 1", "hazard": "TC", "name": "OTHER-26", "title": "Tropical cyclone OTHER-26",
                 "level": 3, "color": "Red", "words": "", "country": "Jamaica", "when": "2026-12-05T00:00+00:00",
                 "latest": "2026-12-06T00:00+00:00", "lat": JAMAICA[0] + 0.3, "lon": JAMAICA[1],
                 "km": round(km), "bearing": round(bearing), "url": ""}
        got = alerts.assemble(None, None, None, SNAP, cyclone_view={"storms": [storm]},
                              gdacs_view={"events": [event]}, here=PEQUOT)
    finally:
        quakes.far_reach = real
    lines = {i["kind"]: i for i in got["items"]}
    for kind in ("storm", "gdacs"):
        i = lines[kind]
        check("  the %s line names 40 m first, then the rest best first, with words" % kind,
              (i["band"], i["bands"][0], [r["band"] for r in i["reach"]] == i["bands"],
               all(r["words"] for r in i["reach"])), ("40m", "40m", True, True))
    check("  and where to listen is on the best band with a center of activity",
          lines["storm"]["listen"]["band"], "40m")
    none = alerts.assemble(None, None, None, SNAP, cyclone_view={"storms": [storm]})
    check("  with no QTH, no band and nothing to listen on", (none["items"][0]["bands"], none["items"][0].get("band")),
          ([], None))


def antenna():
    from elmer import quakes
    print("\n-- the station antenna --")
    sky = quakes.far_reach("same", *PEQUOT, SNAP, *JAMAICA, when=NIGHT)
    wire = quakes.far_reach("same", *PEQUOT, SNAP, *JAMAICA, station=DIPOLE, when=NIGHT)
    check("a dipole 35 ft up gives other scores than the sky alone, under the same name",
          [(r["band"], r["score"]) for r in sky] != [(r["band"], r["score"]) for r in wire], True)
    check("  and each answer is its own when asked again",
          (quakes.far_reach("same", *PEQUOT, SNAP, *JAMAICA, when=NIGHT) == sky,
           quakes.far_reach("same", *PEQUOT, SNAP, *JAMAICA, station=DIPOLE, when=NIGHT) == wire), (True, True))


def round_trip():
    from elmer import propagation, quakes
    print("\n-- the round trip: Great Sitkin on a December morning --")
    duluth, sitkin = (46.58, -92.33), (52.08, -176.13)
    morning = datetime(2026, 12, 7, 14, 9, tzinfo=timezone.utc)
    sky = {"ok": True, "sfi": 136, "k_index": 1.67, "a_index": 6, "fetched": "2026-12-07T14:04:00+00:00"}
    screwdriver = {"kind": "screwdriver", "height_ft": 40.0}
    hf = [(b, mhz) for b, mhz, _ in propagation.BANDS if mhz <= 30.0 and b not in propagation.PERSONAL]

    def score(mhz, mode, when=morning):
        antenna = patterns.station_reach_antenna(screwdriver, mhz)
        made = propagation.reach_map(mhz, *duluth, sky, step=1.0, window=(53.08, 51.08, -177.13, 2.0),
                                     antenna=antenna, when=when, mode=mode, describe=False)
        r = round((made["lat0"] - sitkin[0]) / made["step"])
        c = round(((sitkin[1] - made["lon0"]) % 360) / made["step"])
        return made["cells"][r * made["cols"] + c]
    from elmer import patterns
    one = {b: score(mhz, "oneway") for b, mhz in hf}
    both = {b: score(mhz, "round") for b, mhz in hf}
    check("one way, 60 m, 80 m and 160 m reach it",
          sorted(b for b in one if one[b] >= quakes.REACH_LEAST), ["160m", "60m", "80m"])
    check("  round trip, only 60 m carries a contact", [r["band"] for r in quakes.far_reach(
        "sitkin", *duluth, sky, *sitkin, station=screwdriver, when=morning)], ["60m"])
    check("  no band better round trip than one way", all(both[b] <= one[b] for b in one), True)
    check("  160 m, through the morning's absorption here, drops out", both["160m"] < quakes.REACH_LEAST, True)
    afternoon = morning.replace(hour=20, minute=0)
    check("at 20:00 UTC, the afternoon opening to Alaska, 20 m is listed",
          "20m" in [r["band"] for r in quakes.far_reach("sitkin", *duluth, sky, *sitkin, station=screwdriver,
                                                         when=afternoon)], True)


def band_plan():
    from elmer import patterns
    print("\n-- the Band Plan's antenna, through the shared helper --")
    a = patterns.reach_antenna("dipole", 7.1, height_ft=35.0, heading=None, ground="perfect", end_ft=None)
    check("a dipole with no heading is laid north and says so, on average ground",
          (a["heading"], a["heading_assumed"], a["ground"], round(a["height_wl"], 3)), (0.0, True, "average", 0.253))
    v = patterns.reach_antenna("quarter", 7.1, height_ft=10.0)
    check("  a vertical with no heading has none", (v["heading"], v["heading_assumed"]), (None, False))
    check("  the ends of a wire are kept under its height", patterns.reach_antenna("invertedv", 7.1, height_ft=20.0,
                                                                                    end_ft=40.0)["end_ft"], 19.5)
    check("  no antenna, or one not known, is none", (patterns.reach_antenna("none", 7.1),
                                                       patterns.reach_antenna("wet string", 7.1),
                                                       patterns.station_reach_antenna(None, 7.1)), (None, None, None))
    check("  the station record's height of 0 is the page's 30 ft, as the clock asks it",
          patterns.station_reach_antenna({"kind": "dipole", "height_ft": 0.0}, 7.1)["height_ft"], 30.0)


words()
the_map()
regression()
antenna()
round_trip()
band_plan()
if FAILS:
    print("\n%d check(s) failed: %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("\nall checks passed")
