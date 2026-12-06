#!/usr/bin/env python3
"""Earthquakes on the station clock, from the US Geological Survey.

    python3 tests/test_clock_quakes.py

What is being proved, and why:

- The USGS's feed is read as the USGS writes it (tests/data/
  quakes_feed.json.gz, the whole world's M2.5 and up of a day, taken
  2026-12-06), and the 2019 Ridgecrest M7.1 is put in it as though it had
  struck half an hour ago, with its real details, ShakeMap grid and
  contours (tests/_quakes.py).
- A quake is far - one a station far away could help with - when the
  USGS's PAGER rates it yellow or worse, or it is M6.5 or more, or it
  carries the tsunami flag, within a day; and its details are asked for
  when it is far, or M4.5 and up in or round the US. Neither depends on
  where the unit is.
- The shaking at the QTH is the USGS's own ShakeMap's, read between the
  grid's four nearest points: at a point of the grid it is the grid's own
  value, at the epicenter it is the map's highest, and Ridgecrest town was
  shaken VII while Los Angeles and Las Vegas were not felt by many.
- With the QTH in Ridgecrest the quake is near: shaken, the place nearest
  where the shaking falls below IV is some 50 miles off, and the bands
  that reach past it are amateur bands under 30 MHz, the citizens band
  not among them. From Minnesota it is far: 1,500 miles, with a band
  chosen from those that carry the path. A quake with no ShakeMap yet is
  said and nothing is claimed about its shaking; a small one near is a
  fact about where, for six hours.
- Nothing about where the station is goes with a request: current() is
  not told the QTH, and every address asked is the feed or a quake's own
  products. The feed is asked every five minutes at most, with
  If-Modified-Since, and a quake's details once; a failure keeps what is
  held, logs a line and waits two minutes.
- The route answers only with the pictures from outside and the quakes
  both on; the guide page quotes Part 97 from the copy ELMER ships.
- In a real browser the far screen and the near screen take their turns,
  drawn and named, the alerts panel says each quake, and the page asks
  nothing of anywhere but the unit.

Nothing here touches the network.
"""
import inspect
import json
import logging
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

FAILS = []
RIDGECREST_TOWN = (35.6225, -117.6709)
PEQUOT = (46.6, -94.31)
HF = {"160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m"}
LAS_VEGAS = (36.17, -115.14)
LOS_ANGELES = (34.05, -118.25)
# A sky to work the bands out from, fixed so the answers are the same each run.
SNAP = {"ok": True, "sfi": 150, "k_index": 2, "muf": 22.0, "fof2": 6.5, "hmf2": 290, "elevation_used": 20.0,
        "fetched": "2026-12-06T16:00:00+00:00"}


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


def forget():
    from elmer import quakes
    quakes._feed.update(events=None, fetched=0.0, tried=0.0, modified=None, error=None, failing_since=None)
    quakes._detail.clear()
    quakes._grids.clear()
    quakes._contours.clear()
    quakes._choice.clear()


def event(**kw):
    """A quake as parse() gives it, hours ago."""
    now = kw.pop("now")
    hours = kw.pop("hours", 1.0)
    from datetime import datetime, timezone
    e = {"id": "x", "mag": 5.0, "place": "somewhere", "title": "M 5.0 - somewhere", "type": "earthquake",
         "time": datetime.fromtimestamp(now - hours * 3600, timezone.utc).isoformat(timespec="seconds"),
         "lat": 0.0, "lon": 0.0, "depth_km": 10.0, "alert": None, "tsunami": False, "url": "", "detail": "d",
         "updated": 1}
    e.update(kw)
    return e


def reading():
    from elmer import quakes
    print("\n-- the feed, and which quakes are far --")
    now = time.time()
    held = _quakes.files(now)
    feed = json.loads(held[quakes.FEED])
    got = quakes.parse(feed)
    check("every quake in the feed with a magnitude and a place is read", len(got),
          sum(1 for f in feed["features"] if f["properties"].get("mag") is not None))
    rc = [e for e in got if e["id"] == "ci38457511"][0]
    check("  Ridgecrest as the USGS gives it", (rc["mag"], round(rc["lat"], 2), round(rc["lon"], 2), rc["alert"]),
          (7.1, 35.77, -117.6, "yellow"))
    check("  and far", quakes.far(rc, now), True)
    cases = [("an M6.0 at sea, green, no tsunami flag", dict(mag=6.0, alert="green"), False),
             ("  the same with the tsunami flag", dict(mag=6.0, alert="green", tsunami=True), True),
             ("  an M6.5", dict(mag=6.5), True),
             ("  an M5.0 that PAGER rates yellow", dict(alert="yellow"), True),
             ("  an M6.5 of 25 hours ago", dict(mag=6.5, hours=25), False)]
    for label, kw, want in cases:
        check(label + (": far" if want else ": not far"), quakes.far(event(now=now, **kw), now), want)
    cases = [("an M4.6 in California", dict(mag=4.6, lat=36.0, lon=-120.0), True),
             ("an M4.4 in California", dict(mag=4.4, lat=36.0, lon=-120.0), False),
             ("an M4.6 in Japan", dict(mag=4.6, lat=36.0, lon=139.0), False),
             ("an M4.6 in the Aleutians, past 180", dict(mag=4.6, lat=52.0, lon=178.0), True),
             ("an M6.6 in Japan, far", dict(mag=6.6, lat=36.0, lon=139.0), True)]
    for label, kw, want in cases:
        check(label + (": its details asked" if want else ": not asked"), quakes.wanted(event(now=now, **kw), now), want)
    check("which are asked is decided without a QTH", list(inspect.signature(quakes.wanted).parameters), ["e", "now"])


def shakemap():
    from elmer import quakes
    print("\n-- the USGS's ShakeMap --")
    rc = _quakes.ridgecrest()
    sm, pager = quakes.shakemap(rc)
    check("the preferred ShakeMap, its box and its highest shaking, and PAGER's level",
          (bool(sm["grid"].endswith("coverage_mmi_low_res.covjson")), bool(sm["contours"].endswith("cont_mmi.json")),
           len(sm["box"]), sm["maxmmi"] >= 8.0, pager), (True, True, 4, True, "yellow"))
    check("a quake with no products: no ShakeMap, no PAGER", quakes.shakemap({"properties": {"products": {}}}), (None, None))
    grid = quakes.read_grid(json.loads(_quakes._read("quake_ridgecrest_mmi.covjson.gz")))
    check("the grid: every value, row by row", len(grid["values"]), grid["nx"] * grid["ny"])
    j, i = grid["ny"] // 2, grid["nx"] // 3
    at = quakes.mmi_at(grid, grid["y0"] + j * grid["dy"], grid["x0"] + i * grid["dx"])
    check("  at a point of the grid, the grid's own value", round(at, 6), round(grid["values"][j * grid["nx"] + i], 6))
    epi = quakes.mmi_at(grid, _quakes.RIDGECREST[0], _quakes.RIDGECREST[1])
    check("  at the epicenter, VIII or more", epi >= 8.0, True)
    check("  Ridgecrest town, VII", int(quakes.mmi_at(grid, *RIDGECREST_TOWN) + 0.5), 7)
    check("  Las Vegas and Los Angeles, below IV",
          [quakes.mmi_at(grid, *p) < quakes.NEAR_MMI for p in (LAS_VEGAS, LOS_ANGELES)], [True, True])
    check("  Minnesota, off the grid: nothing", quakes.mmi_at(grid, *PEQUOT), None)
    km, beyond = quakes.edge_km(grid, *RIDGECREST_TOWN)
    check("from Ridgecrest town, the shaking falls below IV 40 to 70 miles off, on the map",
          (40 <= km / quakes.KM_MI <= 70, beyond), (True, False))
    lines = quakes.read_contours(json.loads(_quakes._read("quake_ridgecrest_cont_mmi.json.gz")))
    check("the contours: each level with its color and its lines",
          (len(lines) > 4, all(c["color"].startswith("#") and c["lines"] for c in lines),
           {int(c["mmi"]) for c in lines} >= {4, 5, 6, 7}), (True, True, True))


def asking():
    from elmer import quakes
    print("\n-- what is asked, and how often --")
    forget()
    now = time.time()
    asked = []
    held = _quakes.stub(quakes, now, asked=asked)
    modified = []
    get = quakes._get
    quakes._get = lambda url, m=None: (modified.append(m) if url == quakes.FEED else None) or get(url, m)
    got = quakes.current(now)
    check("the first call: the feed, then no more than four of the quakes' products",
          (asked[0], len(asked) - 1 <= quakes.ASKS_PER_CALL), (quakes.FEED, True))
    check("current() is not told the QTH", list(inspect.signature(quakes.current).parameters), ["now"])
    for _ in range(5):
        got = quakes.current(now + 1)
    check("  Ridgecrest's details, grid and contours, in a few calls",
          [a for a in held if a in asked and a != quakes.FEED].__len__(), 3)
    rc = [q for q in got["quakes"] if q["id"] == "ci38457511"][0]
    check("  and in hand", (got["ok"], rc["pager"], bool(rc["grid"]), bool(rc["contours"])), (True, "yellow", True, True))
    feeds = asked.count(quakes.FEED)
    check("  the feed only once in five minutes", feeds, 1)
    n = len(asked)
    quakes.current(now + quakes.EVERY_S + 2)
    check("  then again, asking only whether it has changed",
          (asked.count(quakes.FEED), modified[-1]), (2, "Sun, 06 Dec 2026 16:00:00 GMT"))
    check("  and a quake's details are not asked again until it is updated",
          [a for a in asked[n:] if a.endswith("ci38457511.geojson")], [])
    check("every address asked is the feed or a quake's own, with nothing of a QTH",
          all(a == quakes.FEED or a.startswith("https://earthquake.usgs.gov/") for a in asked), True)

    print("\n-- a failure --")
    lines = []
    handler = logging.Handler()
    handler.emit = lambda record: lines.append(record.getMessage())
    logging.getLogger("elmer").addHandler(handler)
    tried = []

    def down(url, m=None):
        tried.append(url)
        raise OSError("timed out")
    quakes._get = down
    later = now + 2 * quakes.EVERY_S + 4
    got = quakes.current(later)
    check("the USGS down: the quakes in hand are kept, with their age, and the failure",
          (got["ok"], len(got["quakes"]) > 40, got["age_minutes"], got["error"]), (True, True, 5, "timed out"))
    check("  and a line in the log", any(line.startswith("Earthquakes: the USGS did not answer (timed out)")
                                         for line in lines), True)
    quakes.current(later + quakes.RETRY_S - 5)
    check("  not asked again for two minutes", tried, [quakes.FEED])
    quakes.current(later + quakes.RETRY_S + 1)
    check("  then asked again", tried, [quakes.FEED, quakes.FEED])
    logging.getLogger("elmer").removeHandler(handler)
    forget()


def viewing():
    from elmer import quakes
    print("\n-- near and far --")
    forget()
    now = time.time()
    _quakes.stub(quakes, now)
    for i in range(6):
        got = quakes.current(now + i)
    v = quakes.view(got, *RIDGECREST_TOWN, SNAP, now=now)
    n = v["near"]
    check("in Ridgecrest: the quake is near, shaken, VII here", (n and n["id"], n and n["shaken"],
                                                                 n and int(n["mmi_here"] + 0.5)), ("ci38457511", True, 7))
    check("  and not also far", [q["id"] for q in v["far"]].count("ci38457511"), 0)
    check("  the shaking falls below IV 40 to 70 miles off", 40 <= n["edge_km"] / quakes.KM_MI <= 70, True)
    check("  the bands that reach past it: amateur HF bands, not the citizens band",
          (bool(n["bands"]), set(n["bands"]) <= HF), (True, True))
    check("  each with how it gets there", set(n["bands"]) <= set(n["how"]), True)
    check("  with its contours, for the screen", bool(n["contours"]), True)
    v = quakes.view(got, *PEQUOT, SNAP, now=now)
    f = v["far"][0] if v["far"] else {}
    check("in Minnesota: nothing near; Ridgecrest far, the first, 1,400 to 1,600 miles WSW",
          (v["near"], f.get("id"), 1400 <= f.get("km", 0) / quakes.KM_MI <= 1600, 230 <= f.get("bearing", 0) <= 260),
          (None, "ci38457511", True, True))
    check("  a band chosen from those that carry the path", (bool(f.get("bands")), f.get("band") in (f.get("bands") or [])),
          (True, True))
    check("  the far quake's contours go to the page, the others' do not",
          (bool(f.get("contours")), any("contours" in q for q in v["far"][1:] + v["unmapped"] + v["small"])), (True, False))
    v = quakes.view(got, None, None, None, now=now)
    check("with no QTH: the far quake, with no distance and no band", (v["near"], v["far"][0]["id"], "km" in v["far"][0],
                                                                       v["far"][0].get("band")), (None, "ci38457511", False, None))

    print("\n-- with nothing to say about the shaking --")
    near = (36.0, -120.0)
    plain = {"shakemap": None, "grid": None, "contours": None, "pager": None}
    made = {"quakes": [dict(event(now=now, id="new", mag=4.8, lat=36.2, lon=-120.3, hours=0.2), **plain),
                       dict(event(now=now, id="small", mag=3.1, lat=36.4, lon=-120.4, hours=2), **plain),
                       dict(event(now=now, id="old", mag=3.1, lat=36.4, lon=-120.4, hours=8), **plain),
                       dict(event(now=now, id="blast", mag=2.9, lat=36.1, lon=-120.1, hours=1, type="quarry blast"), **plain)]}
    v = quakes.view(made, *near, SNAP, now=now)
    check("an M4.8 close by with no ShakeMap yet: said, with nothing claimed about the shaking",
          ([q["id"] for q in v["unmapped"]], v["near"], "mmi_here" in v["unmapped"][0]), (["new"], None, False))
    check("a small one close by: a line for six hours, and a quarry blast is not an earthquake",
          [q["id"] for q in v["small"]], ["small"])
    forget()


def routes():
    from elmer import app as appmod, propagation, quakes
    print("\n-- the route, and its switches --")
    forget()
    asked = []
    _quakes.stub(quakes, time.time(), asked=asked)
    propagation.snapshot = lambda *a, **k: dict(SNAP)
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    client.post("/api/settings", json={"location": {"lat": PEQUOT[0], "lon": PEQUOT[1], "short": "Pequot Lakes",
                                                    "grid": "EN26"}})
    check("off, as it comes: nothing, and nothing asked", (client.get("/api/clock/quakes").get_json(), asked),
          ({"on": False}, []))
    client.post("/api/settings", json={"clock_fetch": True, "clock_quakes": False})
    check("the pictures from outside on, the quakes off: nothing", (client.get("/api/clock/quakes").get_json(), asked),
          ({"on": False}, []))
    client.post("/api/settings", json={"clock_quakes": True})
    for _ in range(3):
        q = client.get("/api/clock/quakes").get_json()
    check("both on: the quakes, Ridgecrest far", (q["on"], q["ok"], q["located"], q["far"][0]["id"], bool(q["far"][0]["band"])),
          (True, True, True, "ci38457511", True))
    page = client.get("/clock/guide").get_data(as_text=True)
    from elmer import explain
    check("the guide quotes Part 97 from the copy ELMER ships, and links the pool's T2C",
          (explain.part97()["97.403"]["paragraphs"][0] in page, 'href="/browse/tech2026?section=T2C"' in page,
           'id="topic-quakes"' in page, 'data-setting="clock_quakes"' in page), (True, True, True, True))
    client.post("/api/settings", json={"clock_fetch": False})
    forget()


SERVE = """
import sys
sys.path.insert(0, %(root)r); sys.path.insert(0, %(tests)r)
import time
import test_clock_quakes as T             # it isolates the state first, as it must
import _quakes
from elmer import app as appmod, places, propagation, quakes, spotlog
import _isolate
_isolate.nothing_outside()
_quakes.stub(quakes, time.time())
propagation.snapshot = lambda *a, **k: dict(T.SNAP)
spotlog.live = lambda now=None: {'as_of': None, 'stale': False, 'spots': []}
places.refresh_in_background = lambda *a, **k: None
appmod._prefetch_regional = lambda place: None
appmod.app.run(host='127.0.0.1', port=%(port)d, threaded=True, use_reloader=False)
"""

LOOK = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 200));
  const ready = () => ckQuakes && ((ckQuakes.near && ckQuakes.near.contours && ckRegionalMaps)
                                   || (ckQuakes.far && ckQuakes.far.length && ckQuakes.far[0].band && ckFarReach[ckQuakes.far[0].band]));
  for (let i = 0; i < 100 && !(window.ckFitted && ready()); i++) { if (i %% 8 === 7) await loadQuakes(); await nap(); }
  await loadAlerts();
  const out = {screens: ckScreens(), sky: (document.querySelector('#ck-alerts .body') || {}).innerText || ''};
  const said = () => { const got = [], f = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (t, ...a) { got.push(String(t)); return f.call(this, t, ...a); };
    try { drawScreen(); } finally { CanvasRenderingContext2D.prototype.fillText = f; }
    return got.join(' '); };
  if (out.screens.includes('quake')) {
    ckShow('quake'); ckScreenSince = Date.now(); ckWordsUntil = 0;
    out.words = said(); out.label = document.getElementById('ck-canvas').getAttribute('aria-label');
  }
  out.away = performance.getEntriesByType('resource').map(e => e.name).filter(u => !u.startsWith(location.origin));
  resolve(JSON.stringify(out));
})
"""


def in_a_browser():
    print("\n-- in a real browser --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    for case, (lat, lon, grid) in (("far", (PEQUOT[0], PEQUOT[1], "EN26")),
                                   ("near", (RIDGECREST_TOWN[0], RIDGECREST_TOWN[1], "DM15"))):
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
                {"clock_fetch": True, "location": {"lat": lat, "lon": lon, "short": "Example QTH", "grid": grid}}).encode(),
                headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
            urllib.request.urlopen(req, timeout=10).read()
            got = json.loads(_browser.evaluate(base + "/clock", LOOK % {}, width=1280, height=720, settle=1.0,
                                               cookies={"elmer_user": "1"}) or "{}")
            words, sky = got.get("words") or "", got.get("sky") or ""
            if case == "far":
                check("far: the quake takes its turn, drawn and named",
                      ("quake" in (got.get("screens") or []), (got.get("label") or "").startswith("An earthquake far")),
                      (True, True))
                check("  saying where it struck, and PAGER's color", ("M7.1" in words, "PAGER" in words), (True, True))
                check("  the alerts panel says it", "M7.1 earthquake" in sky, True)
            else:
                check("near: the quake takes its turn, drawn and named",
                      ("quake" in (got.get("screens") or []), (got.get("label") or "").startswith("An earthquake shaking here")),
                      (True, True))
                check("  saying the shaking here, and the way out",
                      ("VII" in words, "To reach past it" in words), (True, True))
                check("  the alerts panel says the shaking here", "shaking here" in sky, True)
            check("  nothing asked of anywhere but the unit, by the page", got.get("away"), [])
        finally:
            server.terminate()
            server.wait(timeout=10)


def main():
    reading()
    shakemap()
    asking()
    viewing()
    routes()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
