#!/usr/bin/env python3
"""The weather on the station clock: radar round the QTH from NOAA's
nowCOAST, and the warnings its NOAA Weather Radio would sound.

    python3 tests/test_clock_weather.py

What is being proved, and why:

- NOAA's transmitter list is read as NOAA writes it (tests/data/
  nwr_ccl_sample.js, real rows of the County Coverage Listing taken
  2026-12-01): call, site, frequency, position, status and the counties
  with their SAME codes; a county NOAA lists with no coverage names no
  transmitter and is left out; a short list is refused rather than kept,
  because it is read out of a web page's script, which can change shape.
- The list the program ships is whole, and the transmitter chosen for a
  QTH is the one a weather radio there would be tuned to: the nearest in
  service; the operator's own while it is in reach; the nearest again once
  a unit that travels is out of its reach; none outside the US.
- Once a month, with the pictures from outside on, the unit reads NOAA's
  list again, into its own state, never into what ships; a failure keeps
  the list held, logs a line and waits a day.
- A warning is watched when it names one of the transmitter's counties'
  SAME codes, and its own area, when it has one, is tested against the
  QTH (tests/data/nws_alerts_sample.json, three real alerts taken
  2026-12-02); one ended is not shown. One with no area of its own - most
  of them: a fog advisory, a winter storm warning - is tested against the
  NWS zones it names, as the NWS draws them and the program ships them:
  the High Surf Advisory for Ventura County Beaches is not over Hollywood,
  and it is over the beach at Ventura.
- Each warning carries a line of the NWS's own words on what it is about
  (tests/data/nws_alerts_text_2026-12-08.json, real alerts with their text,
  taken 2026-12-08; Scott, 2026-12-08): the forecaster's headline, in
  sentence case with the days and the description's place names given their
  capitals back ("Light wintry mix may impact Wednesday morning commute":
  "may" the verb, not the month); where the headline only repeats the event,
  "WIND ADVISORY REMAINS IN EFFECT...", the "* WHAT..." bullet; for a
  storm warning, its "HAZARD..." line, even one opening with its product's
  code (Phoenix's storm, tests/data/radar_arizona.json); with none of
  those, the description's first sentence; never the feed's boilerplate
  "issued ... by NWS". The names come from the whole feed and the alert's
  counties - Maricopa from another warning, Pinal from its own areas - and
  a word in a name, "Weather" in "the National Weather Service", or one
  that opens a bullet, is no name. A long one ends at a whole word. In a real browser,
  from Moorhead under Grand Forks's Special Weather Statement, the alerts
  panel and the radar's words say what it is about.
- Nothing about where the station is goes with a request: the warnings are
  asked by state, the radar by region, and every address asked is checked
  for the QTH's coordinates. Each keeps its floor - warnings every two
  minutes (one after a failure), radar every ten (two) - and the radar
  picture, 250 KB, is asked for only when nowCOAST says there is a newer
  one. A failure keeps what is held, with its age, and logs a line.
- The view round the QTH is cut at the right place: the nearest rain is
  where it was put, a speck is not weather, and the part of the view past
  the region's edge is empty, not filled with somebody else's radar.
- Lightning is NOAA's Ocean Prediction Center's strike density of
  Vaisala's networks, asked for the radar's region at its own 8 km grid,
  every five minutes at most and the picture only when a newer fifteen
  minutes is out. Its cells are read by color as light, moderate or heavy;
  the nearest to the QTH is where it was put, and from the real reading
  over Phoenix (tests/data/lightning_conus.png, 2026-12-02 05:15Z) it is
  27 miles west, as it was that night. A reading past 45 minutes old says
  it is old: an old reading is never shown as a clear sky.
- The aurora is NOAA SWPC's OVATION forecast (tests/data/
  ovation_latest.json.gz, the real one of 2026-12-02 05:52Z, a quiet night
  at Kp 0.67): the whole world's grid read as NOAA writes it, at most every
  thirty minutes; a forecast whose own time is past by half an hour is not
  drawn - the map goes back to the rule, and says so - and its layer is the
  grid, north first and 180 west first, so Fairbanks's chance is where
  Fairbanks is.
- Cloud cover is NOAA's global infrared mosaic, asked for the whole world
  (tests/data/clouds_mosaic.jpg, the real one of 2026-12-02 04:00Z, as
  ELMER asks for it): every twenty minutes at most, and the 160 KB picture
  only when the hour has turned. The layer made of it is clear where there
  is no picture and where it is warm - cold ground at night in Minnesota
  included - and white where it is coldest.
- With the pictures from outside off - as they come - nothing is asked of
  anybody, whatever the page asks. The settings list each source before it
  is on, and refuse a transmitter that is not on NOAA's list.
- In a real browser, with rain round the QTH and a warning over it, the
  radar takes its turn, drawn and named, and so does the cloud, and the alerts panel says the warning
  and its transmitter; with no rain or lightning but an advisory out for a
  zone of the transmitter's, the screen still takes its turn, as a map of
  the warnings, saying there is no rain and naming the advisory on its
  shaded zone; with a clear, quiet sky there is no radar screen, the
  sky panel says so in one line and the alerts that nothing is out; and
  the page asks nothing of
  anywhere but the unit.

The radar pictures are drawn here, a disk of rain at a known place, so the
distances can be checked. Nothing here touches the network.
"""
import io
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).resolve().parent / "data"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer
import _browser  # noqa: E402

FAILS = []
SAMPLE_JS = (DATA / "nwr_ccl_sample.js").read_text(encoding="utf-8")
ALERTS = json.loads((DATA / "nws_alerts_sample.json").read_text(encoding="utf-8"))
TEXT = json.loads((DATA / "nws_alerts_text_2026-12-08.json").read_text(encoding="utf-8"))
MOORHEAD = (46.87, -96.77)
# Inside the Los Angeles flood advisory's own area, 12 miles from KWO37.
LA = (34.11, -118.33)
PEQUOT = (46.6, -94.31)
RAIN = (34.45, -117.95, 0.15)       # a disk of rain: its center, and its radius in degrees
SPECK = (33.2, -116.2)


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


BOLT = (34.30, -118.00)            # lightning: three cells, about 20 miles north-east of LA


def lightning_png(strikes=True):
    """A lower-48 lightning picture as nowCOAST sends one - 1000 by 500 at
    the 8 km grid - with a light, a moderate and a heavy cell at BOLT."""
    from PIL import Image
    im = Image.new("RGBA", (1000, 500), (0, 0, 0, 0))
    if strikes:
        x, y = int((BOLT[1] + 130) / 70 * 1000), int((55 - BOLT[0]) / 35 * 500)
        for dx, color in ((0, (255, 255, 204, 255)), (1, (255, 164, 0, 255)), (2, (255, 0, 0, 255))):
            im.putpixel((x + dx, y), color)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def ovation_text(now=None):
    """The real OVATION file, as text; with `now`, its times moved so it is
    a current forecast: observed five minutes ago, for an hour ahead."""
    import gzip
    text = gzip.decompress((DATA / "ovation_latest.json.gz").read_bytes()).decode("utf-8")
    if now is not None:
        d = json.loads(text)
        d["Observation Time"] = (now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:00Z")
        d["Forecast Time"] = (now + timedelta(minutes=60)).strftime("%Y-%m-%dT%H:%M:00Z")
        text = json.dumps(d)
    return text


def radar_png(rain=True, speck=True):
    """A lower-48 picture as nowCOAST sends one - 4000 by 2000, transparent
    where there is nothing - with a disk of rain and a speck."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (4000, 2000), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    px = lambda lat, lon: ((lon + 130) / 70 * 4000, (55 - lat) / 35 * 2000)
    if rain:
        (x0, y0), (x1, y1) = px(RAIN[0] + RAIN[2], RAIN[1] - RAIN[2]), px(RAIN[0] - RAIN[2], RAIN[1] + RAIN[2])
        draw.ellipse([x0, y0, x1, y1], fill=(0, 200, 80, 255))
    if speck:
        x, y = px(*SPECK)
        draw.rectangle([x, y, x + 3, y + 3], fill=(60, 120, 255, 255))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def shifted(alerts, now):
    """The sample alerts with their times moved to now, so they have not ended
    for a test that runs on the real clock: each keeps its length."""
    out = json.loads(json.dumps(alerts))
    for f in out["features"]:
        p = f["properties"]
        sent = datetime.fromisoformat(p["sent"])
        for k in ("sent", "effective", "onset", "expires", "ends"):
            if p.get(k):
                p[k] = (now + (datetime.fromisoformat(p[k]) - sent) + timedelta(hours=1)).isoformat()
    return out


CAPS = ('<WMS_Capabilities><Capability><Layer><Name>conus_base_reflectivity_mosaic</Name>'
        '<Dimension name="time" default="%s" units="ISO8601" nearestValue="1">'
        '2026-12-02T03:40:12.000Z,2026-12-02T03:44:09.000Z</Dimension></Layer></Capability></WMS_Capabilities>')


def transmitters():
    from elmer import nwr
    print("\n-- NOAA Weather Radio's transmitters --")
    floor = (nwr.MIN_ROWS, nwr.MIN_TX)
    check("a few rows are not the whole list: refused", nwr.parse(SAMPLE_JS), None)
    nwr.MIN_ROWS, nwr.MIN_TX = 1, 1
    data = nwr.parse(SAMPLE_JS)
    nwr.MIN_ROWS, nwr.MIN_TX = floor
    wx = data["tx"]["WXJ64"]
    check("read as NOAA writes it: WXJ64 at Leader, 162.550 MHz, in service",
          (wx["site"], wx["freq"], round(wx["lat"], 2), round(wx["lon"], 2), wx["status"]),
          ("Leader", "162.550", 46.55, -94.52, "NORMAL"))
    check("  its counties with their SAME codes and the part covered",
          [c for c in data["cover"] if c[3] == "WXJ64" and c[2] == "Crow Wing"], [["027035", "MN", "Crow Wing", "WXJ64", "N"]])
    check("  a county with no coverage names no transmitter, and is left out",
          ("" in data["tx"], any(not row[3] for row in data["cover"])), (False, False))
    check("  an out-of-service transmitter is kept, and says so", data["tx"]["WXM65"]["status"], "OUT OF SERVICE")

    shipped = nwr.listing()
    check("the list the program ships is whole", (len(shipped["tx"]) >= nwr.MIN_TX, len(shipped["cover"]) >= nwr.MIN_ROWS),
          (True, True))
    t = nwr.choose(*PEQUOT)
    check("from Pequot Lakes, the nearest in service: WXJ64 Leader, 162.550, 10.5 mi WSW",
          (t["call"], t["freq"], t["mi"], t["bearing"], t["chosen"]), ("WXJ64", "162.550", 10.5, 252, False))
    check("  the operator's own, in reach, is kept", (nwr.choose(*PEQUOT, call="KZZ84") or {}).get("call"), "KZZ84")
    duluth = nwr.choose(46.78, -92.10, call="WXJ64")
    check("  out of its reach - the unit has gone to Duluth - the nearest there instead",
          (duluth["call"] != "WXJ64", duluth["mi"] < 20, duluth["chosen"]), (True, True, False))
    oos = shipped["tx"]["WXM65"]
    at_it = nwr.choose(oos["lat"], oos["lon"])
    check("  standing at an out-of-service transmitter, the nearest one on the air",
          (at_it["call"] != "WXM65", at_it["status"] != "OUT OF SERVICE"), (True, True))
    check("  outside the US, none: London", nwr.choose(51.5, -0.1), None)
    check("  Anchorage has its own", (nwr.choose(61.2, -149.9) or {}).get("st"), "AK")


def refreshing():
    from elmer import nwr, paths
    print("\n-- once a month, NOAA's list read again --")
    shipped_bytes = nwr.SHIPPED.read_bytes()
    check("the unit's own copy goes in its state, not with what ships",
          (nwr.STORE.parent == paths.STATE, nwr.SHIPPED.parent.parent == paths.CONTENT), (True, True))
    asked = []
    month = time.time() + nwr.EVERY_S + 3600
    nwr._fetch = lambda: asked.append(1) or SAMPLE_JS            # short: not the whole list
    records = []
    handler = logging.Handler()
    handler.emit = records.append
    logging.getLogger("elmer").addHandler(handler)
    check("within the month, nothing is asked", (nwr.refresh(), asked), (False, []))
    check("a month on, it is asked; a short answer is refused", (nwr.refresh(month), len(asked)), (False, 1))
    check("  and leaves a line in the log", any("not read again" in r.getMessage() for r in records), True)
    check("  and the list held is kept", nwr.listing()["read"] <= datetime.now(timezone.utc).date().isoformat(), True)
    check("  not asked again for a day", (nwr.refresh(month + 600), len(asked)), (False, 1))

    data = nwr.listing()
    whole = []
    for n, (same, st, county, call, part) in enumerate(data["cover"]):
        t = data["tx"][call]
        whole += ['ST[%d] = "%s";' % (n, st), 'COUNTY[%d] = "%s";' % (n, county), 'SAME[%d] = "%s";' % (n, same),
                  'SITENAME[%d] = "%s";' % (n, t["site"]), 'FREQ[%d] = "%s";' % (n, t["freq"]),
                  'CALLSIGN[%d] = "%s";' % (n, call), 'LAT[%d] = "%s";' % (n, t["lat"] or ""),
                  'LON[%d] = "%s";' % (n, t["lon"] or ""), 'STATUS[%d] = "%s";' % (n, t["status"]),
                  'REMARKS[%d] = "%s";' % (n, part)]
    nwr._fetch = lambda: asked.append(1) or "\n".join(whole)
    nwr._tried["at"] = 0
    real_parse = nwr.parse

    def tomorrow(text):
        got = real_parse(text)
        if got:
            got["read"] = (datetime.now(timezone.utc) + timedelta(days=31)).date().isoformat()
        return got

    nwr.parse = tomorrow
    check("a whole answer is kept", nwr.refresh(month), True)
    nwr.parse = real_parse
    check("  in the unit's state", nwr.STORE.exists(), True)
    check("  and it is the list used now", nwr.listing()["read"] > datetime.now(timezone.utc).date().isoformat(), True)
    check("  and what ships is untouched", nwr.SHIPPED.read_bytes() == shipped_bytes, True)
    logging.getLogger("elmer").removeHandler(handler)
    nwr.STORE.unlink()
    nwr._fetch = lambda: (_ for _ in ()).throw(AssertionError("no fetch in a test"))


def warnings():
    from elmer import nwr, wxalerts
    print("\n-- the warnings a weather radio at the QTH would sound --")
    alerts = wxalerts.parse(ALERTS)
    check("read as the NWS writes them", [(a["event"], bool(a["polygon"])) for a in alerts],
          [("Flood Advisory", True), ("High Surf Advisory", False), ("Small Craft Advisory", False)])
    tx = nwr.choose(*LA)
    codes = [c["same"] for c in nwr.counties(tx["call"])]
    check("Los Angeles listens to KWO37, covering Los Angeles and Ventura counties", (tx["call"], sorted(codes)),
          ("KWO37", ["006037", "006111"]))
    at = datetime(2026, 12, 2, 4, 30, tzinfo=timezone.utc)
    got = wxalerts.watched(alerts, codes, *LA, now=at)
    check("watched: the two for its counties, the one over the QTH first",
          [(a["event"], a["over"]) for a in got], [("Flood Advisory", True), ("High Surf Advisory", False)])
    got = wxalerts.watched(alerts, codes, 34.6, -118.9, now=at)
    check("  from elsewhere in its counties, the flood advisory is not over the QTH; both Minor, the sooner ending first",
          [(a["event"], a["over"]) for a in got], [("Flood Advisory", False), ("High Surf Advisory", False)])
    got = wxalerts.watched(alerts, codes, 34.27, -119.27, now=at)
    check("  on the beach at Ventura, the surf advisory's zone is over the QTH",
          [(a["event"], a["over"]) for a in got if a["event"] == "High Surf Advisory"], [("High Surf Advisory", True)])
    check("  its zone is the NWS's, as the program ships it", (len(wxalerts.area_rings("CAZ354")) > 0,
          wxalerts.area_rings("XXZ999")), (True, []))
    check("  the Alaska marine advisory is not this radio's", any(a["event"] == "Small Craft Advisory" for a in got), False)
    later = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)
    check("  once the flood advisory has ended, it is gone",
          [a["event"] for a in wxalerts.watched(alerts, codes, *LA, now=later)], ["High Surf Advisory"])

    asked = []
    wxalerts._fetch = lambda area: asked.append(area) or ALERTS
    now = time.time()
    first = wxalerts.current({"ca"}, now)
    check("asked by state only, and answered", (asked, first["ok"], len(first["alerts"])), (["CA"], True, 3))
    check("  a transmitter's counties over a state line ask both, sorted", (wxalerts.current({"WI", "MN"}, now), asked[-1])[1],
          "MN,WI")
    wxalerts.current({"CA"}, now + 60)
    check("  not again within two minutes", asked.count("CA"), 1)
    wxalerts._fetch = lambda area: (_ for _ in ()).throw(OSError("timed out"))
    kept = wxalerts.current({"CA"}, now + 130)
    check("  a failure keeps what was held, with its age and since when",
          (kept["ok"], len(kept["alerts"]), kept["age_minutes"], kept["failing_since"] is not None), (True, 3, 2, True))
    wxalerts._fetch = lambda area: asked.append(area) or ALERTS
    wxalerts.current({"CA"}, now + 160)
    check("  and asks again a minute after a failure, not sooner", asked.count("CA"), 1)
    wxalerts.current({"CA"}, now + 191)
    check("  but does after it", asked.count("CA"), 2)
    wxalerts._state.clear()


def statements():
    from elmer import wxalerts
    print("\n-- the NWS's words on what each is about --")
    by = {}
    for f in TEXT["features"]:
        by.setdefault((f["properties"]["senderName"], f["properties"]["event"]), f["properties"])
    gist = lambda sender, event: wxalerts.gist(by[(sender, event)])  # noqa: E731
    check("Grand Forks's statement: its headline, in sentence case, 'may' the verb and Wednesday a day",
          gist("NWS Grand Forks ND", "Special Weather Statement"), "Light wintry mix may impact Wednesday morning commute")
    check("Spokane's, with no headline: the description's first sentence, its place names as written",
          gist("NWS Spokane WA", "Special Weather Statement"),
          "Strong winds with gusts of up to 50 to 60 mph will occur in the Lewiston Area and on the Camas Prairie "
          "through 800 PM this evening.")
    wind = next(p for k, p in by.items() if k[1] == "Wind Advisory")
    check("a wind advisory whose headline only repeats it: the WHAT bullet instead",
          (wind["parameters"]["NWSheadline"][0].startswith("WIND ADVISORY"), wxalerts.gist(wind)),
          (True, "Northeast winds 15 to 25 mph with gusts up to 40 mph expected."))
    every = [wxalerts.gist(f["properties"]) for f in TEXT["features"]]
    check("every one has a line, none the boilerplate, none longer than its limit",
          (all(every), any("issued" in g.lower() and "by NWS" in g for g in every), max(len(g) for g in every) <= wxalerts.GIST_CHARS + 1),
          (True, False, True))
    long = [g for g in every if g.endswith("\u2026")]
    check("  a long one ends at a whole word", bool(long) and all(not g[-2].isspace() for g in long), True)
    check("parse() carries it as `what`", [a["what"] for a in wxalerts.parse(TEXT)] == every, True)
    check("a headline in capitals: hours, zones, roads and days kept",
          wxalerts.sentence_case("BLACK ICE POSSIBLE ON I-94 AFTER 9 PM CST TUESDAY. USE CAUTION"),
          "Black ice possible on I-94 after 9 PM CST Tuesday. Use caution")
    check("  May the month only before a date", wxalerts.sentence_case("RIVER FLOODING THROUGH MAY 3"),
          "River flooding through May 3")
    phoenix = json.loads((DATA / "radar_arizona.json").read_text(encoding="utf-8"))["alerts"]
    got = {(a["event"], a["what"]) for a in wxalerts.parse(phoenix)}
    check("Phoenix's storm (tests/data/radar_arizona.json): a severe thunderstorm warning opening with its code, "
          "SVRPSR, says its HAZARD line",
          ("Severe Thunderstorm Warning", "60 mph wind gusts.") in got and not any("Svrpsr" in w for _, w in got), True)
    check("  its statement's headline gives Maricopa, from another warning in the feed, and Pinal, from its own areas, "
          "their capitals; 'until' after a bullet is no name",
          ("Special Weather Statement", "A line of strong thunderstorms will impact Maricopa and Pinal counties until 1045 PM MST")
          in got, True)
    check("  and 'Weather', a name's word in 'the National Weather Service', is no name in a headline",
          wxalerts.sentence_case("WINTRY WEATHER LIKELY", wxalerts._proper(phoenix["features"][i]["properties"]
                                                                          for i in range(len(phoenix["features"])))),
          "Wintry weather likely")
    check("an alert with no words of its own: an empty line, not an error",
          wxalerts.gist({"event": "Test Message", "description": None, "parameters": {}}), "")


def radar_asking():
    from elmer import radar
    print("\n-- radar: the region asked for, never the QTH --")
    check("the region for each place: Anchorage, Honolulu, San Juan, Guam, Miami, Pequot Lakes, London",
          [(radar.region_for(*p) or {}).get("key") for p in
           ((61.2, -149.9), (21.3, -157.8), (18.4, -66.1), (13.5, 144.8), (25.8, -80.2), PEQUOT, (51.5, -0.1))],
          ["alaska", "hawaii", "caribbean", "guam", "conus", "conus", None])
    check("the newest picture's time, from the capabilities", radar.latest_time(CAPS % "2026-12-02T03:44:09Z"),
          "2026-12-02T03:44:09Z")
    urls, newest = [], ["2026-12-02T03:44:09Z"]
    png = radar_png()

    def get(url, gzip_ok=False):
        urls.append(url)
        return (CAPS % newest[0]).encode() if "GetCapabilities" in url else png

    radar._get = get
    conus = radar.region_for(*LA)
    now = time.time()
    got = radar.current(conus, now)
    check("asked: the time, then the picture", (got["ok"], [("GetCapabilities" in u, "GetMap" in u) for u in urls]),
          (True, [(True, False), (False, True)]))
    check("  the picture is the whole region's, 4000 by 2000, at the newest time",
          all(s in urls[1] for s in ("bbox=20.0,-130.0,55.0,-60.0", "width=4000", "height=2000",
                                     "time=2026-12-02T03:44:09Z")), True)
    qth = [str(LA[0]), str(LA[1]), "34.1", "-118.3"]
    check("  and no address asked carries the QTH", [u for u in urls if any(q in u for q in qth)], [])
    radar.current(conus, now + 120)
    check("  not again within ten minutes", len(urls), 2)
    radar.current(conus, now + 610)
    check("  ten minutes on, the time is asked; the same picture is not asked again",
          ["GetMap" in u for u in urls[2:]], [False])
    newest[0] = "2026-12-02T03:48:02Z"
    got = radar.current(conus, now + 1220)
    check("  a newer one is", (["GetMap" in u for u in urls[3:]], got["time"]), ([False, True], "2026-12-02T03:48:02Z"))
    records = []
    handler = logging.Handler()
    handler.emit = records.append
    logging.getLogger("elmer").addHandler(handler)
    radar._get = lambda url, gzip_ok=False: (_ for _ in ()).throw(OSError("timed out"))
    kept = radar.current(conus, now + 1830)
    check("a failure keeps the picture held, and says since when",
          (kept["ok"], kept["time"], kept["failing_since"] is not None), (True, "2026-12-02T03:48:02Z", True))
    check("  and leaves a line in the log", any("Radar: nowCOAST did not answer" in r.getMessage() for r in records), True)
    radar._get = lambda url, gzip_ok=False: (CAPS % "2026-12-02T03:52:00Z").encode() if "GetCapabilities" in url else png[:200]
    bad = radar.current(conus, now + 1960)
    check("  a picture that does not read is refused, and the old one kept", (bad["time"], bad["error"] is not None),
          ("2026-12-02T03:48:02Z", True))
    logging.getLogger("elmer").removeHandler(handler)

    print("\n-- radar: the view round the QTH --")
    v = radar.view(conus, *LA, "2026-12-02T03:48:02Z")
    check("five degrees of latitude high, twice as wide in miles",
          (round(v["north"] - v["south"], 1), round((v["east"] - v["west"]) * math.cos(math.radians(LA[0])) / (v["north"] - v["south"]), 1)),
          (5.0, 2.0))
    # The rain's near edge: the distance to its center less its radius.
    dx = (RAIN[1] - LA[1]) * math.cos(math.radians(LA[0])) * 111.32
    dy = (RAIN[0] - LA[0]) * 110.57
    edge_mi = (math.hypot(dx, dy) - RAIN[2] * 110.9) / 1.609344
    check("the nearest rain is where it was put: about %d mi NE" % round(edge_mi),
          (abs(v["nearest"]["mi"] - edge_mi) <= 3, 30 <= v["nearest"]["bearing"] <= 60), (True, True))
    from PIL import Image
    radar._get = lambda url, gzip_ok=False: (CAPS % "2026-12-02T04:00:00Z").encode() if "GetCapabilities" in url \
        else radar_png(rain=False)
    radar._state.clear()
    radar.current(conus, now + 3000)
    dry = radar.view(conus, *LA, "2026-12-02T04:00:00Z")
    check("a speck alone is not weather: the view is clear", (dry["echoes"] > 0, dry["nearest"]), (True, None))
    edge = radar.view(conus, 40.4, -124.4, "2026-12-02T04:00:00Z")    # Cape Mendocino: the view runs past the lower 48's west edge
    im = Image.open(io.BytesIO(edge["png"]))
    check("past the region's edge, the view is empty, not filled", (edge["west"] < -130, im.getpixel((2, im.height // 2))[3]),
          (True, 0))
    forget_radar()


def forget_radar():
    """What a section held of the radar, in memory and on disk: the sections
    run on clocks of their own, and a picture kept with a time an hour ahead
    would not be asked again by the next."""
    from elmer import radar
    radar._state.clear()
    radar._views.clear()
    radar._image.clear()
    for f in radar.STORE.glob("*"):
        shutil.rmtree(f) if f.is_dir() else f.unlink()   # the movement's past pictures are a folder


def lightning_asking():
    from elmer import lightning, radar
    print("\n-- lightning: the radar's region, at its own grid --")
    check("the picture for each region at 8 km: the lower 48, Alaska, Hawaii, the Caribbean, Guam",
          [lightning.size(r) for r in radar.REGIONS], [(1000, 500), (714, 314), (186, 157), (429, 214), (143, 129)])
    check("its colors as light, moderate, heavy: pale yellow, yellow, orange, red, magenta",
          [lightning.level(c) for c in ((255, 255, 204), (255, 255, 0), (255, 164, 0), (255, 0, 0), (204, 0, 102))],
          [1, 1, 2, 3, 3])
    urls, newest, png = [], ["2026-12-02T05:15:00Z"], lightning_png()

    def get(url, gzip_ok=False):
        urls.append(url)
        return ('<Dimension name="time" default="%s">' % newest[0]).encode() if "GetCapabilities" in url else png

    lightning._get = get
    conus = radar.region_for(*LA)
    made = datetime(2026, 12, 2, 5, 15, tzinfo=timezone.utc).timestamp()
    now = made + 8 * 60
    got = lightning.current(conus, now)
    check("asked: the time, then the picture", (got["ok"], got["age_minutes"], got["stale"], len(urls)), (True, 8, False, 2))
    check("  the region's, 1000 by 500, at the newest time, and nothing of the QTH",
          (all(s in urls[1] for s in ("bbox=20.0,-130.0,55.0,-60.0", "width=1000", "height=500", "time=2026-12-02T05:15:00Z")),
           [u for u in urls if str(LA[0]) in u or str(LA[1]) in u]), (True, []))
    lightning.current(conus, now + 120)
    check("  not again within five minutes", len(urls), 2)
    lightning.current(conus, now + 310)
    check("  five minutes on, the time is asked; the same fifteen minutes is not", ["GetMap" in u for u in urls[2:]], [False])
    near = lightning.near(conus, "2026-12-02T05:15:00Z", *LA)
    dx = (BOLT[1] - LA[1]) * math.cos(math.radians(LA[0])) * 111.32
    dy = (BOLT[0] - LA[0]) * 110.57
    check("the strikes in view, and the nearest where they were put, NE, the light one nearest",
          (len(near["cells"]), abs(near["nearest"]["mi"] - math.hypot(dx, dy) / 1.609344) <= 4,
           30 <= near["nearest"]["bearing"] <= 70, near["nearest"]["level"]), (3, True, True, 1))
    check("  none from London's view of them, which is no view", lightning.near(conus, "2026-12-02T05:15:00Z", 51.5, -0.1),
          {"cells": [], "nearest": None})
    lightning._get = lambda url, gzip_ok=False: (_ for _ in ()).throw(OSError("timed out"))
    old = lightning.current(conus, made + 50 * 60)
    check("an hour gone without an answer: kept, but said to be old - never a clear sky",
          (old["ok"], old["stale"], old["failing_since"] is not None), (True, True, True))
    forget_lightning()

    print("\n-- lightning: the real reading over Phoenix --")
    real = (DATA / "lightning_conus.png").read_bytes()
    lightning._get = lambda url, gzip_ok=False: (b'<Dimension name="time" default="2026-12-02T05:15:00Z">'
                                                 if "GetCapabilities" in url else real)
    lightning.current(conus, made + 11 * 60)
    phx = lightning.near(conus, "2026-12-02T05:15:00Z", 33.45, -112.07)
    check("the nearest strike that night: 27 miles west of Phoenix, light", phx["nearest"], {"mi": 27, "bearing": 274, "level": 1})
    check("  among 262 cells in view", len(phx["cells"]), 262)
    forget_lightning()


def forget_lightning():
    from elmer import lightning
    lightning._state.clear()
    lightning._cells.clear()
    for f in lightning.STORE.glob("*"):
        f.unlink()


def aurora_asking():
    from elmer import ovation
    import numpy as np
    from PIL import Image
    print("\n-- the aurora: NOAA's OVATION forecast --")
    data = ovation.parse(ovation_text())
    check("read as NOAA writes it: the whole world a degree a point, a quiet night's 19 percent at most",
          (len(data["grid"]), len(data["grid"][0]), data["observed"], data["forecast"], data["max"]),
          (181, 360, "2026-12-02T05:52:00Z", "2026-12-02T07:09:00Z", 19))
    check("  the chance overhead: Pequot Lakes, Fairbanks, Tromso",
          [ovation.at(data, *p) for p in (PEQUOT, (64.8, -147.7), (69.6, 18.9))], [0, 6, 1])
    check("  what is not OVATION's grid is refused", [ovation.parse(x) for x in ("{}", '{"coordinates": [[0, 0, 5]]}', "<html>")],
          [None, None, None])
    check("  the whole world is asked for: the address names nothing", ovation.URL,
          "https://services.swpc.noaa.gov/json/ovation_aurora_latest.json")
    asked = []
    ovation._fetch = lambda: asked.append(1) or ovation_text()
    made = datetime(2026, 12, 2, 5, 52, tzinfo=timezone.utc).timestamp()
    got = ovation.current(made + 5 * 60)
    check("asked, and a forecast for 07:09 in hand", (len(asked), got["ok"], got["stale"], got["forecast"]),
          (1, True, False, "2026-12-02T07:09:00Z"))
    ovation.current(made + 20 * 60)
    check("  not again within thirty minutes", len(asked), 1)
    ovation._fetch = lambda: (_ for _ in ()).throw(OSError("timed out"))
    kept = ovation.current(made + 40 * 60)
    check("  a failure keeps the forecast while it is still ahead", (kept["ok"], kept["failing_since"] is not None), (True, True))
    late = ovation.current(made + 120 * 60)
    check("  past its time by half an hour, it is not drawn: the rule instead", (late["ok"], late["stale"]), (False, True))

    layer = np.asarray(Image.open(io.BytesIO(ovation.layer())))
    grid = np.asarray(data["grid"])
    check("its layer: a pixel a degree, green", (layer.shape, tuple(int(c) for c in layer[0, 0, :3])), ((181, 360, 4), (90, 255, 140)))
    row, col = lambda lat: 90 - int(round(lat)), lambda lon: (int(round(lon)) + 180) % 360
    check("  north first and 180 west first: Fairbanks's cell is Fairbanks's",
          (int(layer[row(64.8), col(-147.7), 3]), int(grid[65 + 90, 212])),
          (int(round((6 / 100) ** 0.6 * 0.85 * 255)), 6))
    check("  clear under 5 percent, and nowhere opaque on a quiet night",
          (int(layer[:, :, 3][np.roll(grid[::-1], 180, axis=1) < 5].max()), int(layer[:, :, 3].max()) < 120), (0, True))
    forget_aurora()


def forget_aurora():
    from elmer import ovation
    ovation._state.update(data=None, fetched=0.0, tried=0.0, error=None, failing_since=None, loaded=False)
    ovation._layer.clear()
    if ovation.STORE.exists():
        ovation.STORE.unlink()


def clouds_asking():
    from elmer import clouds
    import numpy as np
    from PIL import Image
    print("\n-- clouds: the whole world asked for --")
    mosaic = (DATA / "clouds_mosaic.jpg").read_bytes()
    made = json.loads((DATA / "clouds_mosaic.json").read_text(encoding="utf-8"))["time"]
    urls, newest = [], [made]

    def get(url, gzip_ok=False):
        urls.append(url)
        return ('<Dimension name="time" default="%s">' % newest[0]).encode() if "GetCapabilities" in url else mosaic

    clouds._get = get
    now = time.time()
    got = clouds.current(now)
    check("asked: the time, then the picture", (got["ok"], got["time"], [("GetCapabilities" in u, "GetMap" in u) for u in urls]),
          (True, made, [(True, False), (False, True)]))
    check("  the whole world, 2048 by 1024, a JPEG on black, at the newest time",
          all(s in urls[1] for s in ("bbox=-90,-180,90,180", "width=2048", "height=1024", "format=image/jpeg",
                                     "bgcolor=0x000000", "time=" + made)), True)
    clouds.current(now + 600)
    check("  not again within twenty minutes", len(urls), 2)
    clouds.current(now + 1210)
    check("  twenty minutes on, the time is asked; the same hour's picture is not", ["GetMap" in u for u in urls[2:]], [False])
    newest[0] = "2026-12-02T05:00:00Z"
    clouds.current(now + 2420)
    check("  the next hour's is", ["GetMap" in u for u in urls[3:]], [False, True])
    clouds._get = lambda url, gzip_ok=False: (('<Dimension name="time" default="2026-12-02T06:00:00Z">').encode()
                                              if "GetCapabilities" in url else mosaic[:300])
    bad = clouds.current(now + 3630)
    check("a picture that does not read is refused, and the old one kept, saying since when",
          (bad["time"], bad["error"] is not None, bad["failing_since"] is not None), ("2026-12-02T05:00:00Z", True, True))

    print("\n-- clouds: the layer --")
    check("brightness to cloud: no picture, open Pacific, Minnesota's cold ground at night, rain over LA, the coldest",
          [int(a) for a in clouds.cloud([0, 70, 120, 189, 240])], [0, 0, 0, 151, 255])
    layer = Image.open(io.BytesIO(clouds.layer("2026-12-02T05:00:00Z")))
    gray = np.asarray(Image.open(io.BytesIO(mosaic)).convert("L"))
    alpha = np.asarray(layer)[:, :, 3]
    check("the layer is the picture's size, white, its opacity the cloud's",
          (layer.size, layer.mode, bool(np.array_equal(alpha, clouds.cloud(gray))), int(np.asarray(layer)[:, :, :3].min())),
          ((2048, 1024), "RGBA", True, 255))
    px = lambda lat, lon: (int((90 - lat) / 180 * 1024), int((lon + 180) / 360 * 2048))
    check("  clear past 73 degrees, where there is no picture, and over Pequot Lakes on a clear night",
          (int(alpha[px(85, 0)]), int(alpha[px(-85, 0)]), int(alpha[px(*PEQUOT)])), (0, 0, 0))
    check("  and some of the world is cloud", 0.02 < float((alpha > 128).mean()) < 0.5, True)
    forget_clouds()


def forget_clouds():
    from elmer import clouds
    clouds._state.update(time=None, fetched=0.0, tried=0.0, error=None, failing_since=None, loaded=False)
    clouds._layer.clear()
    for f in clouds.STORE.glob("*"):
        shutil.rmtree(f) if f.is_dir() else f.unlink()   # the movement's past pictures are a folder


def routes():
    from elmer import app as appmod, clouds, lightning, nwr, ovation, radar, shackclock, wxalerts
    print("\n-- the routes, and the switch --")
    asked = []
    ovation._fetch = lambda: asked.append("ovation") or ovation_text(datetime.now(timezone.utc))
    lightning._get = lambda url, gzip_ok=False: asked.append(url) or (
        ('<Dimension name="time" default="%s">' % datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:00Z")).encode()
        if "GetCapabilities" in url else lightning_png())
    mosaic = (DATA / "clouds_mosaic.jpg").read_bytes()
    clouds._get = lambda url, gzip_ok=False: asked.append(url) or (
        b'<Dimension name="time" default="2026-12-02T04:00:00Z">' if "GetCapabilities" in url else mosaic)
    radar._get = lambda url, gzip_ok=False: asked.append(url) or ((CAPS % "2026-12-02T03:48:02Z").encode()
                                                                  if "GetCapabilities" in url else radar_png())
    wxalerts._fetch = lambda area: asked.append(area) or shifted(ALERTS, datetime.now(timezone.utc))
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    client.post("/api/settings", json={"location": {"lat": LA[0], "lon": LA[1], "short": "Los Angeles", "grid": "DM04"}})
    off = (client.get("/api/clock/radar").get_json(), client.get("/api/clock/warnings").get_json(),
           client.get("/api/clock/clouds").get_json(), client.get("/api/clock/lightning").get_json(),
           client.get("/api/clock/aurora").get_json(), client.get("/api/clock/radar.png").status_code,
           client.get("/api/clock/clouds.png").status_code, client.get("/api/clock/aurora.png").status_code)
    check("off, as it comes: nothing", off,
          ({"on": False}, {"on": False}, {"on": False}, {"on": False}, {"on": False}, 404, 404, 404))
    check("  and nothing was asked of anybody", asked, [])
    from markupsafe import escape
    page = client.get("/clock/guide").get_data(as_text=True)
    check("the switch lists each source before it is on",
          [f["key"] for f in shackclock.FETCHED if str(escape(f["what"] + ": " + f["who"])) in page],
          ["drap", "ovation", "radar", "lightning", "clouds", "warnings", "nwr", "quakes", "volcanoes", "tsunamis",
           "cyclones", "gdacs", "notices"])
    client.post("/api/settings", json={"clock_fetch": True})
    r = client.get("/api/clock/radar").get_json()
    check("on: the radar, wet, the nearest rain NE", (r["ok"], r["covered"], r["region"], r["wet"], 30 <= r["nearest"]["bearing"] <= 60),
          (True, True, "the lower 48", True, True))
    pic = client.get("/api/clock/radar.png")
    check("  its picture from the unit", (pic.status_code, pic.mimetype, pic.data[:4]), (200, "image/png", b"\x89PNG"))
    w = client.get("/api/clock/warnings").get_json()
    check("  the warnings: KWO37's, the flood advisory over the QTH first",
          (w["tx"]["call"], [(a["event"], a["over"]) for a in w["alerts"]]),
          ("KWO37", [("Flood Advisory", True), ("High Surf Advisory", False)]))
    check("  each with the zones and counties it names, for the clock to shade",
          [a["ugc"] for a in w["alerts"]], [["CAC037", "CAC111"], ["CAZ354"]])
    check("  asked of the NWS for California only", [a for a in asked if not a.startswith("http")], ["CA"])
    lt = client.get("/api/clock/lightning").get_json()
    check("  the lightning: three cells, the nearest NE, fresh", (lt["ok"], len(lt["cells"]), lt["stale"],
                                                                   30 <= lt["nearest"]["bearing"] <= 70), (True, 3, False, True))
    au = client.get("/api/clock/aurora").get_json()
    check("  the aurora: a current forecast, and the chance at the QTH", (au["ok"], au["here"]), (True, 0))
    pic = client.get("/api/clock/aurora.png")
    check("  and its layer from the unit", (pic.status_code, pic.data[:4]), (200, b"\x89PNG"))
    c = client.get("/api/clock/clouds").get_json()
    check("  the clouds, the hour's picture", (c["on"], c["ok"], c["time"]), (True, True, "2026-12-02T04:00:00Z"))
    pic = client.get("/api/clock/clouds.png")
    check("  and its layer from the unit", (pic.status_code, pic.mimetype, pic.data[:4]), (200, "image/png", b"\x89PNG"))
    t = client.get("/api/clock/transmitters").get_json()
    check("the settings offer the nearest transmitters, nearest first",
          (t["near"][0]["call"], t["near"] == sorted(t["near"], key=lambda x: x["mi"])), ("KWO37", True))
    check("  a transmitter on NOAA's list is taken",
          client.post("/api/settings", json={"clock_nwr": "kwo37"}).status_code, 200)
    check("  one that is not is refused", client.post("/api/settings", json={"clock_nwr": "W1AW"}).status_code, 400)
    client.post("/api/settings", json={"location": {"lat": 51.5, "lon": -0.1, "short": "London", "grid": "IO91"}})
    check("London: no radar region, no transmitter",
          (client.get("/api/clock/radar").get_json().get("covered"), client.get("/api/clock/warnings").get_json().get("covered")),
          (False, False))
    client.post("/api/settings", json={"clock_fetch": False, "clock_nwr": ""})
    forget_radar()
    forget_clouds()
    forget_lightning()
    forget_aurora()
    wxalerts._state.clear()
    nwr._cache.update(listing=None, stamp=None)


SERVE = """
import io, json, sys
sys.path.insert(0, %(root)r); sys.path.insert(0, %(tests)r)
from datetime import datetime, timezone
import test_clock_weather as T            # the fixtures; it isolates the state first, as it must
from elmer import app as appmod, clouds, drap, lightning, nwr, ovation, places, propagation, radar, spotlog, wxalerts
import _isolate
_isolate.nothing_outside()        # the quakes and the volcanoes too: nobody is asked; the weather's own are stubbed below
drap._fetch = lambda: open(%(quiet)r).read()
propagation.snapshot = lambda *a, **k: {'ok': True, 'k_index': 2, 'sfi': 150, 'fetched': None}
spotlog.live = lambda now=None: {'as_of': None, 'stale': False, 'spots': []}
places.refresh_in_background = lambda *a, **k: None
appmod._prefetch_regional = lambda place: None
_png = T.radar_png(rain=%(wet)r)
radar._get = lambda url, gzip_ok=False: (T.CAPS %% datetime.now(timezone.utc).strftime('%%Y-%%m-%%dT%%H:%%M:00Z')).encode() \\
    if 'GetCapabilities' in url else _png
_alerts = {'features': [f for f in (T.TEXT if %(text)r else T.ALERTS)['features']
                         if f['properties']['event'] in %(alerts)r and %(sender)r in f['properties']['senderName']]}
wxalerts._fetch = lambda area: T.shifted(_alerts, datetime.now(timezone.utc))
nwr._fetch = lambda: (_ for _ in ()).throw(OSError('not in a test'))
_bolts = T.lightning_png(strikes=%(wet)r)
lightning._get = lambda url, gzip_ok=False: (T.CAPS %% datetime.now(timezone.utc).strftime('%%Y-%%m-%%dT%%H:%%M:00Z')).encode() \
    if 'GetCapabilities' in url else _bolts
ovation._fetch = lambda: T.ovation_text(datetime.now(timezone.utc))
_mosaic = open(%(mosaic)r, 'rb').read()
clouds._get = lambda url, gzip_ok=False: b'<Dimension name="time" default="2026-12-02T04:00:00Z">' \
    if 'GetCapabilities' in url else _mosaic
appmod.app.run(host='127.0.0.1', port=%(port)d, threaded=True, use_reloader=False)
"""

LOOK = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => window.ckFitted && ckClock && ckRadar && ckWarn && ckLightning && (!ckRadar.wet || ckRadarImg) && ckCloudImg
                    && ckAuroraImg && (!ckMapped().length || (ckRadarImg && ckRegionalMaps && ckRegionalMaps.alertAreas))
                    && ckAlerts && ckAlerts.on, 15000);
  const out = {screens: ckScreens(), sky: (document.querySelector('#ck-sky .body') || {}).innerText || '',
               alerts: (document.querySelector('#ck-alerts .body') || {}).innerText || '',
               aurora: !!(ckAurora && ckAurora.ok && ckAuroraImg && ckAuroraImg.naturalWidth === 360)};
  // What a screen writes, full and then short: every fillText while it is
  // drawn, joined, so a phrase wrapped across two rows still reads whole.
  const said = () => { const got = [], f = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (t, ...a) { got.push(String(t)); return f.call(this, t, ...a); };
    try { drawScreen(); } finally { CanvasRenderingContext2D.prototype.fillText = f; }
    return got.join(' '); };
  const both = () => { ckScreenSince = Date.now(); ckWordsUntil = 0; const full = said();
                       ckScreenSince = Date.now() - 9000; const short = said(); ckScreenSince = Date.now(); return {full, short}; };
  const label = () => document.getElementById('ck-canvas').getAttribute('aria-label');
  if (out.screens.includes('radar')) { ckShow('radar'); out.label = label(); out.radar_words = both(); }
  if (out.screens.includes('clouds')) { ckShow('clouds'); out.clouds = label(); out.cloud_words = both(); }
  ckShow('map'); out.map_words = both();
  out.away = performance.getEntriesByType('resource').map(e => e.name).filter(u => !u.startsWith(location.origin));
  resolve(JSON.stringify(out));
})
"""


def in_a_browser():
    print("\n-- in a real browser --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    every = [f["properties"]["event"] for f in ALERTS["features"]]
    for case, alerts in (("wet", every), ("warned", ["High Surf Advisory", "Small Craft Advisory"]),
                         ("clear", ["Small Craft Advisory"]), ("statement", ["Special Weather Statement"])):
        wet = case == "wet"
        port = _browser._free_port()
        state = Path(tempfile.mkdtemp(dir=os.environ.get("ELMER_STATE")))
        server = subprocess.Popen([sys.executable, "-c", SERVE % {
            "root": str(ROOT), "tests": str(Path(__file__).parent), "quiet": str(DATA / "drap_quiet.txt"),
            "wet": wet, "alerts": alerts, "port": port, "mosaic": str(DATA / "clouds_mosaic.jpg"),
            "text": case == "statement", "sender": "Grand Forks" if case == "statement" else ""}],
            env=dict(os.environ, ELMER_STATE=str(state)),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            base = f"http://127.0.0.1:{port}"
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + "/api/ping", timeout=1)
                    break
                except OSError:
                    time.sleep(0.2)
            req = urllib.request.Request(base + "/api/settings", data=json.dumps(
                {"clock_fetch": True, "location": {"lat": MOORHEAD[0], "lon": MOORHEAD[1], "short": "Moorhead", "grid": "EN16"}
                 if case == "statement" else
                 {"lat": LA[0], "lon": LA[1], "short": "Los Angeles", "grid": "DM04"}}).encode(),
                headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
            urllib.request.urlopen(req, timeout=10).read()
            got = json.loads(_browser.evaluate(base + "/clock", LOOK, width=1280, height=720, settle=1.0,
                                               cookies={"elmer_user": "1"}) or "{}")
            sky = got.get("sky", "")
            if wet:
                check("rain round the QTH: the radar takes its turn", "radar" in (got.get("screens") or []), True)
                check("  drawn and named", (got.get("label") or "").startswith("Weather radar"), True)
                check("  the world's cloud takes its turn too, drawn and named", (got.get("clouds") or "").startswith("Cloud cover"),
                      True)
                check("  and the map has NOAA's aurora forecast in hand, in place of the rule", got.get("aurora"), True)
                r = got.get("radar_words") or {"full": "", "short": ""}
                check("  the radar's words in full when it comes up, then only the vital lines",
                      ("Light echoes blue and green" in r["full"], "Light echoes" in r["short"]), (True, False))
                check("    which keep what is near, the warning and the picture's time and source",
                      ("Nearest rain or snow" in r["short"] or "over the QTH" in r["short"], "Flood Advisory" in r["short"],
                       "NOAA nowCOAST, " in r["short"], "NOAA data, drawn by ELMER" in r["short"]), (True, True, True, True))
                c = got.get("cloud_words") or {"full": "", "short": ""}
                check("  the clouds': the infrared explained, then only its time and age",
                      ("Infrared, day and night alike" in c["full"], "Infrared" in c["short"], " old" in c["short"],
                       "NOAA data, drawn by ELMER" in c["short"]), (True, False, True, True))
                m = got.get("map_words") or {"full": "", "short": ""}
                check("  the map's aurora line: the forecast said in full, then the chance here and its time",
                      ("NOAA's OVATION forecast for" in m["full"], "% here, OVATION" in m["short"]
                       or "Aurora: OVATION" in m["short"]), (True, True))
                check("  and the lightning, in a line of its own", bool(re.search(r"Lightning \d+ mi (NE|ENE|NNE), the last 15 minutes", sky)),
                      True)
                alerts = got.get("alerts") or ""
                check("  the alerts say the warning over the QTH, and the transmitter to listen on",
                      ("Flood Advisory" in alerts and "over the QTH" in alerts, "NWR KWO37 Los Angeles, 162.550 MHz" in alerts),
                      (True, True))
                check("  and the sky panel leaves the warnings to them", "Flood Advisory" in sky, False)
            elif case == "warned":
                r = got.get("radar_words") or {"full": "", "short": ""}
                check("no rain and no lightning, but a surf advisory out: the map of it takes the radar's turn",
                      "radar" in (got.get("screens") or []), True)
                check("  called what it is, saying there is no rain, and naming the advisory on its shaded zone",
                      ("Weather warnings" in r["full"], "No rain or snow in view" in r["full"],
                       r["full"].count("High Surf Advisory") >= 2), (True, True, True))
            elif case == "statement":
                alerts = got.get("alerts") or ""
                check("from Moorhead, under Grand Forks's statement: the alerts say what it is about, and the transmitter",
                      ("Special Weather Statement" in alerts, "Light wintry mix may impact Wednesday morning commute" in alerts,
                       "NWR WXK42 Fargo" in alerts), (True, True, True))
                r = got.get("radar_words") or {"full": "", "short": ""}
                check("  the map of it says so in full, and leaves it off the short words",
                      ("radar" in (got.get("screens") or []), "Light wintry mix may impact" in r["full"],
                       "Light wintry mix" in r["short"]), (True, True, False))
            else:
                check("a clear sky: no radar screen", "radar" in (got.get("screens") or ["radar"]), False)
                check("  one line in the sky panel says so",
                      bool(re.search(r"Radar: no rain or snow within 170 mi, no lightning within 100 mi", sky)), True)
                check("  and the alerts say nothing is out, with how old the warnings' reading is",
                      bool(re.search(r"Nothing out\. Read: NWS (just now|\d+ minutes ago)", got.get("alerts") or "")), True)
            check("  nothing asked of anywhere but the unit, by the page", got.get("away"), [])
        finally:
            server.terminate()
            server.wait(timeout=10)


def main():
    transmitters()
    refreshing()
    warnings()
    statements()
    radar_asking()
    lightning_asking()
    aurora_asking()
    clouds_asking()
    routes()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
