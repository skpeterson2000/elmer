#!/usr/bin/env python3
"""The station clock's alerts panel: who may need a radio amateur now.

    python3 tests/test_clock_alerts.py

What is being proved, and why:

- The ITU Region of a place is the Radio Regulations' (2024, Nos. 5.2 to
  5.9; 47 CFR 2.104(b)): lines A, B and C pass through the points the text
  gives; London is Region 1, Minnesota and Hawaii - Kure Atoll too, a third
  of a degree inside line C - Region 2, Tokyo, Guam and Wellington Region
  3; and the countries the text names go where it puts them whatever the
  lines say: Vladivostok, Anadyr, Baku, Ulaanbaatar and eastern Türkiye
  Region 1, all of Iran Region 3, while China across the border from
  Vladivostok stays Region 3. The Arctic north of Russia is Region 1.
- Where to listen is the IARU's emergency center of activity for the
  place's region on the first band that has one, as each region's band
  plan gives it: 80 m is 3750 or 3985 in Region 2, 3600 in Region 3; 30 m
  and 12 m have none, so the next band is taken.
- The tiers are as printed: a Severe warning over the QTH is "here" and an
  advisory over it is worth watching; a quake shaking the QTH at VI is
  here, at IV worth watching; PAGER orange is "someone may need a station
  now", yellow worth watching; a volcano at WARNING is tier 2 however long
  it has stood there, one raised to WATCH within three days tier 3, and at
  WATCH within 100 miles tier 1; one that has stood at WATCH longer, far
  off, is not listed (Scott, 2026-12-08). Within a tier those a band
  reaches come first, then the more severe.
- The route answers only with the pictures from outside on, and asks
  nobody anything its sources would not: from Ridgecrest the 2019 quake
  (replayed, tests/_quakes.py) is first, here, with the bands past the
  shaking and 80 m's Region 2 centers to listen on; from Minnesota it is
  worth watching beside Kilauea, raised two hours before (replayed,
  tests/_volcanoes.py), each with a band and a frequency, and with its
  place for the clock to order by; Great Sitkin, at WATCH since 2021, is
  not listed; with nothing out the panel says which sources it read.
- In a real browser, from Ridgecrest, the panel is at the top of the column
  beside the map, red, called "Alerts: here", and a tap on the quake's line
  shows the quake's screen; from Minnesota it stays under the map; and the
  page asks nothing of anywhere but the unit.
- The panel follows the screen showing (Scott, 2026-12-08): within each
  tier, what is on it comes first. The map drawn near over Hawaii puts
  Kilauea first, over California the Ridgecrest quake, and drawn whole
  the server's order is back. On the radar a weather warning, the QTH's
  own, goes above a volcano off the picture in the same tier, but never
  above a tier 2 line off it; a notice, with no place, keeps its place in
  its tier; and the moon, not a map, leaves the order as it came.

Nothing here touches the network.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer
import _browser  # noqa: E402
import _quakes  # noqa: E402
import _volcanoes  # noqa: E402

FAILS = []
RIDGECREST_TOWN = (35.62, -117.67)
PEQUOT = (46.6, -94.31)
SNAP = {"ok": True, "sfi": 150, "k_index": 2, "muf": 22.0, "fof2": 6.5, "hmf2": 290, "elevation_used": 20.0,
        "fetched": "2026-12-06T16:00:00+00:00"}


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


def regions():
    from elmer import itu_regions as itu
    print("\n-- the ITU Regions --")
    check("line A: 40 E north of 40 N, 60 E south of the Tropic",
          (itu.line_a(60.0), round(itu.line_a(40.0), 2), itu.line_a(0.0)), (40.0, 40.0, 60.0))
    check("line B: 10 W north of 72 N, through 50 W 40 N, 20 W south of 10 S",
          (itu.line_b(80.0), round(itu.line_b(40.0), 1), itu.line_b(-30.0)), (-10.0, -50.0, -20.0))
    check("line C: through 165 E 50 N and 170 W 10 N, then 120 W",
          (round(itu.line_c(50.0), 1), round(itu.line_c(10.0), 1), itu.line_c(0.0)), (165.0, -170.0, -120.0))
    cases = {"London": (51.5, -0.1, 1), "Cape Town": (-33.9, 18.4, 1), "Reykjavik": (64.1, -21.9, 1),
             "Pequot Lakes": (46.6, -94.3, 2), "Honolulu": (21.3, -157.9, 2), "Kure Atoll": (28.4, -178.29, 2),
             "Attu": (52.9, 173.0, 2), "Nuuk": (64.2, -51.7, 2),
             "Tokyo": (35.7, 139.7, 3), "Guam": (13.4, 144.8, 3), "Wellington": (-41.3, 174.8, 3),
             "Kabul": (34.5, 69.2, 3), "Harbin": (45.8, 126.6, 3), "Hunchun, across from Vladivostok": (42.87, 130.36, 3)}
    check("places by the lines", {k: itu.region(a, b) for k, (a, b, _) in cases.items()},
          {k: w for k, (_, _, w) in cases.items()})
    named = {"Vladivostok": (43.1, 131.9, 1), "Anadyr": (64.7, 177.5, 1), "Baku": (40.4, 49.9, 1),
             "Ulaanbaatar": (47.9, 106.9, 1), "Erzurum": (39.9, 41.3, 1), "Almaty": (43.2, 76.9, 1),
             "Tabriz, west of line A": (38.1, 46.3, 3), "Tehran": (35.7, 51.4, 3),
             "the Arctic north of Siberia": (80.0, 100.0, 1)}
    check("the countries the text names, wherever the lines fall", {k: itu.region(a, b) for k, (a, b, _) in named.items()},
          {k: w for k, (_, _, w) in named.items()})


def listening():
    from elmer import alerts
    print("\n-- where to listen --")
    check("Region 2 on 80 m: 3750 or 3985", alerts.listen(46.6, -94.3, ["80m"]), {"region": 2, "band": "80m", "khz": [3750, 3985]})
    check("Region 3 on 80 m: 3600", alerts.listen(35.7, 139.7, ["80m"])["khz"], [3600])
    check("30 m and 12 m have none: the next band that has one",
          alerts.listen(51.5, -0.1, ["30m", "12m", "17m"]), {"region": 1, "band": "17m", "khz": [18160]})
    check("no band with one: nothing", alerts.listen(51.5, -0.1, ["30m", "10m"]), None)


def tiers():
    from elmer import alerts
    print("\n-- the tiers --")
    tx = {"call": "KWO37", "site": "Los Angeles", "freq": "162.550"}
    warn = {"on": True, "covered": True, "ok": True, "tx": tx, "alerts": [
        {"event": "Tornado Warning", "severity": "Extreme", "over": True, "onset": "a"},
        {"event": "Dense Fog Advisory", "severity": "Minor", "over": True, "onset": "b"},
        {"event": "Winter Storm Warning", "severity": "Severe", "over": False, "onset": "c"}]}
    got = {i["title"]: i["tier"] for i in alerts.weather(warn)}
    check("a Severe warning over the QTH is here; an advisory over it, or a warning not over it, worth watching",
          got, {"Tornado Warning": 1, "Dense Fog Advisory": 3, "Winter Storm Warning": 3})
    near = {"id": "a", "mag": 6.4, "place": "x", "time": "2026-12-06T16:00:00+00:00", "lat": 35.0, "lon": -117.0,
            "km": 20, "bearing": 90}
    q = lambda **kw: dict(near, **kw)  # noqa: E731
    shaken = alerts.earthquakes({"near": q(mmi_here=6.2, shaken=True, bands=["80m"])}, SNAP, None)[0]["tier"]
    felt = alerts.earthquakes({"near": q(mmi_here=4.3, shaken=False)}, SNAP, None)[0]["tier"]
    check("a quake shaking the QTH at VI is here, at IV worth watching", (shaken, felt), (1, 3))
    far = alerts.earthquakes({"far": [q(id="o", pager="orange", bands=["20m"]), q(id="y", pager="yellow", bands=["20m"])]},
                             SNAP, None)
    check("PAGER orange: someone may need a station now; yellow: worth watching", [i["tier"] for i in far], [2, 3])
    v = lambda **kw: dict({"vnum": "1", "name": "V", "lat": 50.0, "lon": -170.0, "km": 4000, "bearing": 300,  # noqa: E731
                           "near": False, "fresh": True, "bands": ["20m"]}, **kw)
    got = alerts.volcanoes_({"marked": [v(vnum="w", rank=3, alert="WARNING", fresh=False), v(vnum="o", rank=2, alert="WATCH"),
                                        v(vnum="s", rank=2, alert="WATCH", fresh=False),
                                        v(vnum="n", rank=2, alert="WATCH", near=True, km=80, fresh=False),
                                        v(vnum="y", rank=1, alert="ADVISORY")]}, SNAP, None)
    check("a volcano at WARNING tier 2 however old, raised to WATCH tier 3, WATCH within 100 miles tier 1; "
          "WATCH standing longer, far off, and ADVISORY far, not listed",
          {i["id"]: i["tier"] for i in got}, {"volcano w": 2, "volcano o": 3, "volcano n": 1})
    ranked = alerts.rank([{"tier": 3, "kind": "quake", "bands": [], "severity": 3, "km": 10, "id": "none reaches"},
                          {"tier": 3, "kind": "quake", "bands": ["20m"], "severity": 1, "km": 900, "id": "reached"},
                          {"tier": 2, "kind": "quake", "bands": [], "severity": 1, "km": 900, "id": "tier 2"},
                          {"tier": 3, "kind": "quake", "bands": ["20m"], "severity": 2, "km": 900, "id": "reached, worse"}])
    check("in order: the tier, then a band reaching it, then severity", [i["id"] for i in ranked],
          ["tier 2", "reached, worse", "reached", "none reaches"])


def stub_sources():
    from elmer import propagation, quakes, volcanoes
    _isolate.nothing_outside()
    _quakes.stub(quakes, time.time())
    _volcanoes.stub(volcanoes, time.time())
    propagation.snapshot = lambda *a, **k: dict(SNAP)


def routes():
    from elmer import app as appmod, quakes, volcanoes
    print("\n-- the route --")
    stub_sources()
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    where = lambda lat, lon, grid: client.post("/api/settings", json={  # noqa: E731
        "location": {"lat": lat, "lon": lon, "short": "Example", "grid": grid}})
    where(*RIDGECREST_TOWN, "DM15")
    check("off, as it comes: nothing", client.get("/api/clock/alerts").get_json(), {"on": False})
    # The tsunami and cyclone centers are test_clock_tsunamis_cyclones's, GDACS and the
    # notices test_clock_gdacs_notices's.
    client.post("/api/settings", json={"clock_fetch": True, "clock_tsunamis": False, "clock_cyclones": False,
                       "clock_gdacs": False, "clock_notices": False})
    for _ in range(4):
        a = client.get("/api/clock/alerts").get_json()
    first = a["items"][0]
    check("from Ridgecrest: the quake first, here, shaking the QTH",
          (first["kind"], first["tier"], first["shaken"]), ("quake", 1, True))
    check("  with the bands past the shaking and 80 m's Region 2 centers to listen on",
          (first["band"] in first["bands"], first.get("listen")), (True, {"region": 2, "band": "80m", "khz": [3750, 3985]}))
    where(*PEQUOT, "EN26")
    a = client.get("/api/clock/alerts").get_json()
    check("from Minnesota: nothing here, the quake and Kilauea, raised two hours ago, worth watching",
          sorted((i["title"], i["tier"]) for i in a["items"]), [("Kilauea volcano", 3), ("M7.1 earthquake", 3)])
    check("  each with a band and a frequency on it", all(i.get("band") and i.get("listen") for i in a["items"]), True)
    check("  and its place, for the clock to put what is on its screen first",
          all(isinstance(i.get("lat"), float) and isinstance(i.get("lon"), float) and "at" not in i for i in a["items"]), True)
    check("  and the sources it read, with their age", [w["source"] for w in a["watching"]],
          ["NWS", "USGS quakes", "USGS volcanoes"])
    client.post("/api/settings", json={"clock_quakes": False, "clock_volcanoes": False})
    a = client.get("/api/clock/alerts").get_json()
    check("the quakes and the volcanoes off: neither listed, nor said to be read",
          ([i["kind"] for i in a["items"]], [w["source"] for w in a["watching"]]), ([], ["NWS"]))
    client.post("/api/settings", json={"clock_fetch": False, "clock_quakes": True, "clock_volcanoes": True,
                                       "clock_tsunamis": True, "clock_cyclones": True, "clock_gdacs": True,
                                       "clock_notices": True})
    quakes._feed.update(events=None, fetched=0.0, tried=0.0, modified=None, error=None, failing_since=None)
    volcanoes._state.update(list=None, fetched=0.0, tried=0.0, error=None, failing_since=None)


SERVE = """
import sys
sys.path.insert(0, %(root)r); sys.path.insert(0, %(tests)r)
import test_clock_alerts as T             # it isolates the state first, as it must
from elmer import app as appmod, places, spotlog
T.stub_sources()
spotlog.live = lambda now=None: {'as_of': None, 'stale': False, 'spots': []}
places.refresh_in_background = lambda *a, **k: None
appmod._prefetch_regional = lambda place: None
appmod.app.run(host='127.0.0.1', port=%(port)d, threaded=True, use_reloader=False)
"""

LOOK = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 200));
  for (let i = 0; i < 100 && !(window.ckFitted && ckAlerts && ckAlerts.items && ckAlerts.items.length >= 2); i++) {
    if (i % 8 === 7) { await loadQuakes(); await loadAlerts(); }
    await nap();
  }
  const el = document.getElementById('ck-alerts');
  const out = {fitted: window.ckFitted, red: el.classList.contains('ck-alert-1'), title: el.querySelector('h2').textContent,
               text: el.querySelector('.body').innerText, side: el.parentNode.id,
               // Every line, those the panel had no room for too: how many fit is the font's and the screen's.
               all: el.querySelector('.body').textContent};
  const line = el.querySelector('.ck-alert-line[data-screen]');
  if (line && out.red) { line.click(); await nap(300); out.tapped = ckScreen; }
  // The order following the screen showing (Scott, 2026-12-08).
  const firstLine = () => (el.querySelector('.ck-alert-line b') || {}).textContent || '';
  const look = (view) => { ckHeld = true; if (view) ckCenters.map = view; else delete ckCenters.map; ckShow('map'); return firstLine(); };
  out.order = {served: ckAlerts.items.map(i => i.title), hawaii: look({lon: -155, lat: 20, zoom: 8}),
               california: look({lon: -117, lat: 36, zoom: 8}), whole: look(null)};
  // A made-up panel, to prove the rules: a tier 2 flood in Pakistan and a
  // notice with no place, a tier 3 volcano in Hawaii and the QTH's own warning.
  const held = ckAlerts, radar = ckRadar, screen = ckScreen;
  ckAlerts = {on: true, items: [{id: 'flood', tier: 2, kind: 'gdacs', lat: 30, lon: 70}, {id: 'iaru', tier: 2, kind: 'notice'},
                                {id: 'kilauea', tier: 3, kind: 'volcano', lat: 19.4, lon: -155.3}, {id: 'wx', tier: 3, kind: 'weather'}]};
  ckRadar = {ok: true, west: ckClock.lon - 6, east: ckClock.lon + 6, south: ckClock.lat - 3, north: ckClock.lat + 3};
  const ids = () => alertsInOrder().map(i => i.id);
  ckScreen = 'radar'; out.radar = ids();
  ckCenters.map = {lon: -155, lat: 20, zoom: 8}; ckScreen = 'map'; out.hawaii_made_up = ids();
  ckScreen = 'moon'; out.moon = ids();
  ckAlerts = held; ckRadar = radar; ckScreen = screen; delete ckCenters.map;
  out.away = performance.getEntriesByType('resource').map(e => e.name).filter(u => !u.startsWith(location.origin));
  resolve(JSON.stringify(out));
})
"""


def in_a_browser():
    print("\n-- in a real browser --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    for case, (lat, lon, grid) in (("here", (RIDGECREST_TOWN[0], RIDGECREST_TOWN[1], "DM15")),
                                   ("far", (PEQUOT[0], PEQUOT[1], "EN26"))):
        port = _browser._free_port()
        state = Path(tempfile.mkdtemp(dir=os.environ.get("ELMER_STATE")))
        server = subprocess.Popen([sys.executable, "-c", SERVE % {
            "root": str(ROOT), "tests": str(Path(__file__).parent), "port": port}],
            env=dict(os.environ, ELMER_STATE=str(state)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            base = f"http://127.0.0.1:{port}"
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + "/api/ping", timeout=1)
                    break
                except OSError:
                    time.sleep(0.2)
            req = urllib.request.Request(base + "/api/settings", data=json.dumps(
                {"clock_fetch": True, "clock_tsunamis": False, "clock_cyclones": False,
                       "clock_gdacs": False, "clock_notices": False,
                 "location": {"lat": lat, "lon": lon, "short": "Example QTH", "grid": grid}}).encode(),
                headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
            urllib.request.urlopen(req, timeout=10).read()
            got = json.loads(_browser.evaluate(base + "/clock", LOOK, width=1280, height=720, settle=1.0,
                                               cookies={"elmer_user": "1"}) or "{}")
            text = got.get("text") or ""
            if case == "here":
                check("from Ridgecrest: the panel first in the column beside the map, red, called what it is",
                      ((got.get("fitted") or [None])[0], got.get("side"), got.get("red"), got.get("title")),
                      ("ck-alerts", "ck-side", True, "Alerts: here"))
                check("  the quake first, with the shaking here, the bands past it and where to listen",
                      ("shaking here VII" in text, "Past the shaking," in text, "listen on 3750 or 3985 kHz" in text),
                      (True, True, True))
                check("  a tap on its line shows the quake's screen", got.get("tapped"), "quake")
            else:
                check("from Minnesota: worth watching, under the map, not red",
                      (got.get("side"), got.get("red"), got.get("title")), ("ck-under", False, "Alerts"))
                every = got.get("all") or ""
                check("  Kilauea first and the quake, each with the bands reaching it, and not Great Sitkin",
                      ("Kilauea volcano" in text, "M7.1 earthquake" in every, every.count("Round trip now:"), "Great Sitkin" in every),
                      (True, True, 2, False))
                order = got.get("order") or {}
                check("  the map drawn near over Hawaii: Kilauea first; over California: the quake first",
                      (order.get("hawaii"), order.get("california")), ("Kilauea volcano", "M7.1 earthquake"))
                check("  drawn whole: the server's order back", order.get("whole"), (order.get("served") or [None])[0])
                check("  on the radar: the QTH's warning above the volcano off it, never above tier 2",
                      got.get("radar"), ["flood", "iaru", "wx", "kilauea"])
                check("  over Hawaii: the volcano above the warning; the notice keeps its place in its tier",
                      got.get("hawaii_made_up"), ["flood", "iaru", "kilauea", "wx"])
                check("  on the moon, not a map: the order as it came", got.get("moon"), ["flood", "iaru", "kilauea", "wx"])
            check("  nothing asked of anywhere but the unit, by the page", got.get("away"), [])
        finally:
            server.terminate()
            server.wait(timeout=10)


def main():
    regions()
    listening()
    tiers()
    routes()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
