#!/usr/bin/env python3
"""Volcanoes on the station clock, from the US Geological Survey.

    python3 tests/test_clock_volcanoes.py

What is being proved, and why:

- The USGS's list of US volcanoes above normal is read as the USGS writes
  it (tests/data/volcanoes_elevated.json, taken 2026-12-06: Great Sitkin
  at WATCH / ORANGE, Kilauea and Ahyi Seamount at ADVISORY / YELLOW): the
  two ratings, the place, the observatory's region, the time of the
  notice and of the last change of level, which is in UTC; the head of a
  synopsis that repeats the ratings is taken off. A list that is not a
  list is refused rather than read as no volcanoes.
- ADVISORY or YELLOW and up are marked. WARNING or RED takes a turn;
  WATCH or ORANGE takes one for three days after the USGS raised it there,
  and near the QTH for as long as it stands (Scott, 2026-12-08). The real
  lists show both: on 2026-12-06 Great Sitkin, at WATCH / ORANGE since
  July 2021, is a mark and no turn; on 2026-12-08 Kilauea, raised an hour
  before, takes its turn, and three days and a minute later it is a mark
  too. A level lowered, RED to ORANGE, starts no days; a volcano with no
  date of change counts as fresh. The highest goes first - Great Sitkin
  at RED before a fresh Kilauea at ORANGE - with the band that carries the
  path from here now chosen from those that do; one within 100 miles says
  so, and keeps its turn past its days.
- Nothing about where the station is goes with the request: current() is
  not told the QTH, and the one address asked is the whole list. It is
  asked every thirty minutes at most; a failure keeps what is held, with
  its age, logs a line and waits five minutes.
- The route answers only with the pictures from outside and the volcanoes
  both on; the guide page has the topic, its switch and the USGS's words.
- In a real browser Kilauea, raised two hours before, takes its turn, drawn
  and named, the alerts panel says it and how long ago it was raised and
  leaves Great Sitkin to the map, and the page asks nothing of anywhere but
  the unit.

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
DATA = Path(__file__).resolve().parent / "data"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer
import _browser  # noqa: E402
import _volcanoes  # noqa: E402

FAILS = []
LISTED = _volcanoes.LISTED
PEQUOT = (46.6, -94.31)
HILO = (19.72, -155.08)
SNAP = {"ok": True, "sfi": 150, "k_index": 2, "muf": 22.0, "fof2": 6.5, "hmf2": 290, "elevation_used": 20.0,
        "fetched": "2026-12-06T16:00:00+00:00"}


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


def forget():
    from elmer import volcanoes
    volcanoes._state.update(list=None, fetched=0.0, tried=0.0, error=None, failing_since=None)


def reading():
    from elmer import volcanoes
    print("\n-- the USGS's list --")
    got = volcanoes.parse(json.loads(LISTED))
    by = {v["name"]: v for v in got}
    check("three volcanoes, as listed", sorted(by), ["Ahyi Seamount", "Great Sitkin", "Kilauea"])
    gs = by["Great Sitkin"]
    check("  Great Sitkin: WATCH / ORANGE, Alaska, at its place",
          (gs["alert"], gs["color"], gs["region"], round(gs["lat"], 2), round(gs["lon"], 2)),
          ("WATCH", "ORANGE", "Alaska", 52.08, -176.11))
    check("  its notice's time and its change of level, in UTC", (gs["sent"], gs["changed"]),
          ("2026-12-04T21:04+00:00", "2021-07-23T22:25+00:00"))
    check("  Kilauea's synopsis without the head that repeats its ratings",
          (by["Kilauea"]["synopsis"].startswith("The Halema"), "YELLOW/ADVISORY" in by["Kilauea"]["synopsis"]), (True, False))
    check("  the two ratings ranked side by side", [volcanoes.rank(by[n]) for n in ("Great Sitkin", "Kilauea", "Ahyi Seamount")],
          [2, 1, 1])
    check("  Great Sitkin was raised, from ADVISORY / YELLOW; Kilauea lowered, from WATCH / ORANGE",
          (volcanoes.raised(by["Great Sitkin"]), volcanoes.raised(by["Kilauea"])), (True, False))
    check("  one with only a color, or only a level, is ranked by the one it has",
          (volcanoes.rank({"color": "RED"}), volcanoes.rank({"alert": "WATCH", "color": "UNASSIGNED"})), (3, 2))
    try:
        volcanoes.parse({"error": "down"})
        refused = False
    except ValueError:
        refused = True
    check("a list that is not a list is refused", refused, True)


def viewing():
    from elmer import volcanoes
    print("\n-- what the clock shows --")
    got = {"volcanoes": volcanoes.parse(json.loads(LISTED))}
    v = volcanoes.view(got, *PEQUOT, SNAP)
    check("2026-12-06 from Minnesota: all three marked; Great Sitkin, ORANGE since July 2021, takes no turn",
          (len(v["marked"]), v["turn"], v["first"]), (3, [], None))
    gs = next(m for m in v["marked"] if m["name"] == "Great Sitkin")
    check("  3,000 to 4,000 miles NW, none near, not fresh",
          (3000 <= gs["km"] / volcanoes.KM_MI <= 4000, 290 <= gs["bearing"] <= 340, any(m["near"] for m in v["marked"]),
           gs["fresh"]), (True, True, False, False))

    raised = {"volcanoes": volcanoes.parse(json.loads(_volcanoes.RAISED))}
    taken = _volcanoes.KILAUEA_RAISED + 3600
    v = volcanoes.view(raised, *PEQUOT, SNAP, now=taken)
    check("2026-12-08, an hour after Kilauea's raise: its turn, and Great Sitkin's still none",
          ([volcanoes.listed(m) for m in v["marked"]], v["first"]["name"], v["first"]["fresh"]),
          ([True, False, False], "Kilauea", True))
    check("  a band chosen from those that carry the path", (bool(v["first"]["bands"]), v["first"]["band"] in v["first"]["bands"]),
          (True, True))
    days = volcanoes.FRESH_DAYS * 86400
    check("  three days less a minute after the raise: still its turn",
          volcanoes.view(raised, *PEQUOT, SNAP, now=_volcanoes.KILAUEA_RAISED + days - 60)["turn"], ["332010"])
    late = volcanoes.view(raised, *PEQUOT, SNAP, now=_volcanoes.KILAUEA_RAISED + days + 60)
    check("  three days and a minute: a mark, and no turn", (len(late["marked"]), late["turn"]), (3, []))
    lowered = {"volcanoes": [dict(x, alert_prev="WARNING", color_prev="RED") if x["name"] == "Kilauea" else x
                             for x in raised["volcanoes"]]}
    check("lowered from WARNING / RED an hour ago: good news, no days and no turn",
          volcanoes.view(lowered, *PEQUOT, SNAP, now=taken)["turn"], [])
    undated = {"volcanoes": [dict(x, changed=None) for x in raised["volcanoes"]]}
    check("with no date of change: fresh, as before the days were counted, so both take a turn",
          sorted(m["name"] for m in volcanoes.view(undated, *PEQUOT, SNAP, now=taken + days * 10)["marked"]
                 if volcanoes.listed(m)), ["Great Sitkin", "Kilauea"])
    v = volcanoes.view(raised, *HILO, SNAP, now=_volcanoes.KILAUEA_RAISED + days * 10)
    check("from Hilo: Kilauea within 100 miles keeps its turn past its days",
          ([m["name"] for m in v["marked"] if m["near"]], v["turn"]), (["Kilauea"], ["332010"]))
    v = volcanoes.view(raised, None, None, None, now=taken)
    check("with no QTH: still marked, the turn with no distance and no band",
          (len(v["marked"]), v["first"]["name"], "km" in v["first"], v["first"].get("band")), (3, "Kilauea", False, None))
    quiet = {"volcanoes": [dict(x, alert="ADVISORY", color="YELLOW") for x in raised["volcanoes"]]}
    check("all at ADVISORY / YELLOW: marked, and no turn", (len(volcanoes.view(quiet, *PEQUOT, SNAP, now=taken)["marked"]),
                                                            volcanoes.view(quiet, *PEQUOT, SNAP, now=taken)["first"]), (3, None))
    red = {"volcanoes": [dict(x, alert="WARNING", color="RED") if x["name"] == "Great Sitkin" else x
                         for x in raised["volcanoes"]]}
    check("Great Sitkin at WARNING / RED, its change years old: a turn, before Kilauea's fresh ORANGE",
          volcanoes.view(red, *PEQUOT, SNAP, now=taken)["turn"], ["311120", "332010"])


def asking():
    from elmer import volcanoes
    print("\n-- what is asked, and how often --")
    forget()
    asked = []
    volcanoes._get = lambda url: asked.append(url) or LISTED
    now = time.time()
    got = volcanoes.current(now)
    check("the whole list, the one address", (got["ok"], len(got["volcanoes"]), asked), (True, 3, [volcanoes.ELEVATED]))
    check("current() is not told the QTH", list(inspect.signature(volcanoes.current).parameters), ["now"])
    volcanoes.current(now + volcanoes.EVERY_S - 5)
    check("  not again for thirty minutes", len(asked), 1)
    volcanoes.current(now + volcanoes.EVERY_S + 1)
    check("  then again", len(asked), 2)
    lines = []
    handler = logging.Handler()
    handler.emit = lambda record: lines.append(record.getMessage())
    logging.getLogger("elmer").addHandler(handler)
    tried = []

    def down(url):
        tried.append(url)
        raise OSError("timed out")
    volcanoes._get = down
    later = now + 2 * volcanoes.EVERY_S + 2
    got = volcanoes.current(later)
    check("the USGS down: the list in hand is kept, with its age, and the failure",
          (got["ok"], len(got["volcanoes"]), got["age_minutes"], got["error"]), (True, 3, 30, "timed out"))
    check("  and a line in the log", any(line.startswith("Volcanoes: the USGS did not answer (timed out)") for line in lines),
          True)
    volcanoes.current(later + volcanoes.RETRY_S - 5)
    check("  not asked again for five minutes", len(tried), 1)
    volcanoes.current(later + volcanoes.RETRY_S + 1)
    check("  then asked again", len(tried), 2)
    volcanoes._get = lambda url: b'{"error": "maintenance"}'
    got = volcanoes.current(later + 2 * volcanoes.RETRY_S + 2)
    check("an answer that is not a list: refused, and the list held kept", (got["ok"], len(got["volcanoes"]), bool(got["error"])),
          (True, 3, True))
    logging.getLogger("elmer").removeHandler(handler)
    forget()


def routes():
    from elmer import app as appmod, propagation, volcanoes
    print("\n-- the route, and its switches --")
    forget()
    asked = []
    listed = _volcanoes.raised(time.time())
    volcanoes._get = lambda url: asked.append(url) or listed
    propagation.snapshot = lambda *a, **k: dict(SNAP)
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    client.post("/api/settings", json={"location": {"lat": PEQUOT[0], "lon": PEQUOT[1], "short": "Pequot Lakes",
                                                    "grid": "EN26"}})
    check("off, as it comes: nothing, and nothing asked", (client.get("/api/clock/volcanoes").get_json(), asked),
          ({"on": False}, []))
    client.post("/api/settings", json={"clock_fetch": True, "clock_volcanoes": False})
    check("the pictures from outside on, the volcanoes off: nothing",
          (client.get("/api/clock/volcanoes").get_json(), asked), ({"on": False}, []))
    client.post("/api/settings", json={"clock_volcanoes": True})
    v = client.get("/api/clock/volcanoes").get_json()
    check("both on: the list, Kilauea's turn, raised two hours ago",
          (v["on"], v["ok"], v["located"], v["first"]["name"], v["first"]["fresh"], bool(v["first"]["band"])),
          (True, True, True, "Kilauea", True, True))
    page = client.get("/clock/guide").get_data(as_text=True)
    check("the guide has the topic, its switch and the USGS's words for WARNING",
          ('id="topic-volcanoes"' in page, 'data-setting="clock_volcanoes"' in page,
           "Hazardous eruption is imminent, underway, or suspected." in page), (True, True, True))
    client.post("/api/settings", json={"clock_fetch": False})
    forget()


SERVE = """
import sys
sys.path.insert(0, %(root)r); sys.path.insert(0, %(tests)r)
import test_clock_volcanoes as T          # it isolates the state first, as it must
from elmer import app as appmod, places, propagation, spotlog, volcanoes
import _isolate, _volcanoes, time
_isolate.nothing_outside()
_volcanoes.stub(volcanoes, time.time())
propagation.snapshot = lambda *a, **k: dict(T.SNAP)
spotlog.live = lambda now=None: {'as_of': None, 'stale': False, 'spots': []}
places.refresh_in_background = lambda *a, **k: None
appmod._prefetch_regional = lambda place: None
appmod.app.run(host='127.0.0.1', port=%(port)d, threaded=True, use_reloader=False)
"""

LOOK = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 200));
  const ready = () => ckVolcano() && ckVolcano().band && ckFarReach[ckVolcano().band];
  for (let i = 0; i < 100 && !(window.ckFitted && ready()); i++) { if (i % 8 === 7) await loadVolcanoes(); await nap(); }
  await loadAlerts();
  const out = {screens: ckScreens(), sky: (document.querySelector('#ck-alerts .body') || {}).innerText || ''};
  const said = () => { const got = [], f = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (t, ...a) { got.push(String(t)); return f.call(this, t, ...a); };
    try { drawScreen(); } finally { CanvasRenderingContext2D.prototype.fillText = f; }
    return got.join(' '); };
  if (out.screens.includes('volcano')) {
    ckShow('volcano'); ckScreenSince = Date.now(); ckWordsUntil = 0;
    out.words = said(); out.label = document.getElementById('ck-canvas').getAttribute('aria-label');
    // The bands panel says 20 m and 17 m are open; the volcano is reached on 60 m alone, both ways.
    const v = ckVolcano();
    ckOutlook = {ok: true, bands: [{band: '20m', mhz: 14.1, now: {score: 90}}, {band: '17m', mhz: 18.1, now: {score: 82}},
                                   {band: '60m', mhz: 5.3, now: {score: 70}}, {band: '40m', mhz: 7.1, now: {score: 40}}]};
    v.reach = [{band: '60m', score: 26, words: 'worth trying'}]; v.band = '60m';
    out.open_elsewhere = said();
    ckOutlook.bands = [{band: '60m', mhz: 5.3, now: {score: 70}}];
    out.none_elsewhere = said();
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
            {"clock_fetch": True, "location": {"lat": PEQUOT[0], "lon": PEQUOT[1], "short": "Example QTH",
                                               "grid": "EN26"}}).encode(),
            headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
        urllib.request.urlopen(req, timeout=10).read()
        got = json.loads(_browser.evaluate(base + "/clock", LOOK, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        words, sky = got.get("words") or "", got.get("sky") or ""
        check("Kilauea, raised two hours ago, takes its turn, drawn and named",
              ("volcano" in (got.get("screens") or []), (got.get("label") or "").startswith("A volcano the USGS has raised to WATCH")),
              (True, True))
        check("  saying where, its levels, and the band",
              ("Kilauea" in words, "Hawaii" in words, "ORANGE" in words, "Round trip now:" in words), (True, True, True, True))
        check("  the alerts panel says it, and how long ago it was raised",
              ("Kilauea volcano, Hawaii, WATCH / ORANGE" in sky, "raised 2 hours ago" in sky), (True, True))
        check("  and leaves Great Sitkin, at ORANGE since 2021, to the map", "Great Sitkin" in sky, False)
        other = got.get("open_elsewhere") or ""
        check("the bands panel's open bands that carry no contact there are named, so the screen agrees with itself",
              ("Open from here, but not both ways there now: 20 m and 17 m" in other, "60 m worth trying" in other,
               "40 m" in other.split("Open from here")[-1]), (True, True, False))
        check("  and with none, nothing is said", "Open from here" in (got.get("none_elsewhere") or ""), False)
        check("  nothing asked of anywhere but the unit, by the page", got.get("away"), [])
    finally:
        server.terminate()
        server.wait(timeout=10)


def main():
    reading()
    viewing()
    asking()
    routes()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
