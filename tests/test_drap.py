#!/usr/bin/env python3
"""HF absorption on the station clock: NOAA SWPC's D-RAP.

    python3 tests/test_drap.py

What is being proved, and why:

- The D-RAP table is read as NOAA writes it (tests/data/drap_quiet.txt, a
  real file taken 2026-12-01): 90 latitudes by 90 longitudes, the valid
  time, the X-ray and proton messages; a quiet sun is quiet - nothing at
  160 m's edge or above - and a flare is not.
- It is asked of NOAA no more than once in ten minutes, five after a
  failure. A failure keeps the last map, says how old it is and since when
  NOAA has not answered, and leaves a line in the log; with no map at all
  it says so. Never silent, never a blank.
- With the clock's pictures from outside switched off - as they come -
  nothing is asked of NOAA at all, whatever the page asks for. The same
  with them on and the absorption screen's own switch off, as it comes
  (Scott, 2026-12-02: on all the time it crowded the gray line); the list
  on the pictures switch says D-RAP waits for its own.
- In a real browser, with a flare: the screen takes its turn, named, and
  the sky panel points to it; its words are in full when it comes up and,
  eight seconds on, only the vital lines - the bands lost at the QTH and
  the map's time; with a quiet sun the screen is skipped and
  the sky panel says "No HF absorption". The screen is a plain map: a
  place on the night side, where nothing is absorbed, is as bright as the
  bare map draws it, not darkened by the night as the map screen has it.

The flare is made here from the real file, shaped as a flare's absorption
is - strongest under the sun, nothing past the terminator. Nothing here
touches the network.
"""
import json
import logging
import math
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer
import _browser  # noqa: E402

FAILS = []
QUIET = (Path(__file__).resolve().parent / "data" / "drap_quiet.txt").read_text(encoding="utf-8")


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


def flare(text=QUIET, peak=22.0, sub_lat=-22.0, sub_lon=-90.0):
    """The real table with a flare's absorption written in: peak MHz under
    the sun, falling as cos(zenith)^0.75 to nothing at the terminator."""
    out = []
    for line in text.splitlines():
        if "|" in line and not line.startswith("#"):
            head, _, cells = line.partition("|")
            lat = float(head)
            lons = [-178 + 4 * j for j in range(len(cells.split()))]
            vals = []
            for lon in lons:
                r = math.radians
                cz = (math.sin(r(lat)) * math.sin(r(sub_lat))
                      + math.cos(r(lat)) * math.cos(r(sub_lat)) * math.cos(r(lon - sub_lon)))
                vals.append(peak * cz ** 0.75 if cz > 0 else 0.0)
            line = head + "|" + "".join("%5.1f" % v for v in vals)
        elif line.startswith("#  X-RAY Message"):
            line = "#  X-RAY Message : An example flare, made for this test"
        out.append(line)
    return "\n".join(out) + "\n"


def parsing():
    from elmer import drap
    print("\n-- the table, as NOAA writes it --")
    d = drap.parse(QUIET)
    check("90 latitudes, 89 to -89", (len(d["lats"]), d["lats"][0], d["lats"][-1]), (90, 89.0, -89.0))
    check("90 longitudes, -178 to 178", (len(d["lons"]), d["lons"][0], d["lons"][-1]), (90, -178.0, 178.0))
    check("every row whole", all(len(r) == 90 for r in d["grid"]), True)
    check("the time it is valid for", d["valid"], "2026-12-01T04:13+00:00")
    check("the messages", (d["xray"], d["proton"]), ("Normal X-ray Background", "Normal Proton Background"))
    check("a quiet sun: nothing at 160 m's edge", d["max"] < drap.QUIET_MHZ, True)
    f = drap.parse(flare())
    check("a flare: absorbed to 20 MHz and more", f["max"] > 20, True)
    check("  under the sun", drap.at(f, -22, -90) > 20, True)
    check("  and nothing on the night side", drap.at(f, 22, 90), 0.0)
    check("not the table: nothing", drap.parse("<html>Service Unavailable</html>"), None)


def asking():
    from elmer import drap
    print("\n-- how often, and when NOAA does not answer --")
    calls, answers = [], [QUIET]

    def fake():
        calls.append(1)
        a = answers[0]
        if isinstance(a, Exception):
            raise a
        return a

    drap._fetch = fake
    records = []

    class Keep(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    logging.getLogger("elmer").addHandler(Keep())
    t = 1_800_000_000.0
    first = drap.current(t)
    check("first asked", (len(calls), first["ok"], first["quiet"]), (1, True, True))
    drap.current(t + 300)
    check("not again within ten minutes", len(calls), 1)
    drap.current(t + 601)
    check("again after ten", len(calls), 2)
    answers[0] = OSError("network is unreachable")
    failed = drap.current(t + 1300)
    check("a failure keeps the last map", (failed["ok"], failed["age_minutes"]), (True, 12))
    check("  says NOAA did not answer, and since when", (bool(failed["error"]), bool(failed["failing_since"])), (True, True))
    check("  and leaves a line in the log", any("D-RAP" in r and "did not answer" in r for r in records), True)
    drap.current(t + 1300 + 200)
    check("tried again after five minutes, not before", len(calls), 3)
    drap.current(t + 1300 + 301)
    check("  then tried", len(calls), 4)
    answers[0] = QUIET
    back = drap.current(t + 1300 + 301 + 301)
    check("answering again: the error clears", (back["error"], back["failing_since"]), (None, None))
    drap._state.update(data=None, fetched=0.0, tried=0.0, error=None, failing_since=None)
    if drap.STORE.exists():
        drap.STORE.unlink()
    answers[0] = OSError("no route")
    none = drap.current(t + 9000)
    check("no map at all: says so", (none["ok"], bool(none["error"])), (False, True))


def routes():
    from elmer import app as appmod, drap, propagation
    print("\n-- the switch --")
    asked = []
    drap._fetch = lambda: asked.append(1) or flare()
    drap._state.update(data=None, fetched=0.0, tried=0.0, error=None, failing_since=None)
    propagation.snapshot = lambda *a, **k: {"ok": False}
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    check("off as it comes: the clock's D-RAP says off", client.get("/api/clock/drap").get_json(), {"on": False})
    check("  and nothing was asked of NOAA", asked, [])
    settings_page = client.get("/clock/guide").get_data(as_text=True)
    check("the switch lists what it would ask, before it is on",
          "HF absorption (D-RAP), when its own switch is on as well: NOAA SWPC, services.swpc.noaa.gov, "
          "every ten minutes at most" in settings_page, True)
    check("  and the absorption screen's own switch is on the Station clock page, off",
          '<input type="checkbox" id="cg-clock_drap" data-setting="clock_drap">' in settings_page, True)
    client.post("/api/settings", json={"clock_fetch": True,
                                       "location": {"lat": -20.0, "lon": -88.0, "short": "Example", "grid": "EH30"}})
    check("pictures from outside on, absorption off: still off", client.get("/api/clock/drap").get_json(), {"on": False})
    check("  and still nothing asked of NOAA", asked, [])
    client.post("/api/settings", json={"clock_drap": True})
    d = client.get("/api/clock/drap").get_json()
    check("on: asked, and answered with the map", (d["on"], d["ok"], len(asked)), (True, True, 1))
    check("  with what it is at the QTH", d["here"] > 20, True)
    client.post("/api/settings", json={"clock_fetch": False, "clock_drap": False})


SERVE = (
    "import sys; sys.path.insert(0, %r); sys.path.insert(0, %r)\n"
    "import _isolate\n"
    "from elmer import app as appmod, drap, places, propagation, spotlog\n"
    # The clock asks for every picture from outside once they are on: none
    # but D-RAP is asked of anybody here.
    "_isolate.nothing_outside()\n"
    "drap._fetch = lambda: open(%r).read()\n"
    "propagation.snapshot = lambda *a, **k: {'ok': True, 'k_index': 2, 'sfi': 150, 'muf': 21.0, 'fof2': 7.0, 'muf_source': 'modelled', 'elevation_used': -30.0, 'xray': 'M5.0', 'fetched': None}\n"
    "spotlog.live = lambda now=None: {'as_of': None, 'stale': False, 'spots': []}\n"
    "places.refresh_in_background = lambda *a, **k: None\n"
    "appmod._prefetch_regional = lambda place: None\n"
    "appmod.app.run(host='127.0.0.1', port=%%d, threaded=True, use_reloader=False)")

LOOK = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  // The relief picture too, and the canvas laid out: a slow machine can
  // have the clock and D-RAP in hand before either, and a pixel read off a
  // map not yet painted is black on both screens.
  await until(() => window.ckFitted && ckClock && typeof ckDrap !== 'undefined' && ckDrap && ckRelief
    && parseFloat(document.getElementById('ck-canvas').style.width) > 0, 30000);
  const out = {screens: ckScreens(), sky: (document.querySelector('#ck-sky .body') || {}).textContent || ''};
  // Deep in the real night - 40 degrees round from the point opposite the
  // sun, which is where a full moon's mark sits, and the other way round if
  // the moon is there - where the flare, made under a sun of its own at
  // 22 S 90 W, absorbs nothing unless the two happen to fall together: its
  // pixel on the map screen, with the night over it, and on the absorption
  // screen's map, read before the words go on it.
  const lat = -ckClock.sun.lat, round = off => ((ckClock.sun.lon + off + 720) % 360) - 180;
  let lon = round(40);
  if (Math.abs(ckClock.moon.lat - lat) < 15 && Math.abs(ckClock.moon.lon - lon) < 15) lon = round(-40);
  out.where = [lat, lon, ckDrap.grid[Math.max(0, Math.min(ckDrap.lats.length - 1,
    ckDrap.lats.reduce((b, v, i) => Math.abs(v - lat) < Math.abs(ckDrap.lats[b] - lat) ? i : b, 0)))]
    [ckDrap.lons.reduce((b, v, i) => Math.abs(v - lon) < Math.abs(ckDrap.lons[b] - lon) ? i : b, 0)]];
  const pixel = () => {
    const c = document.getElementById('ck-canvas'), k = c.width / parseFloat(c.style.width);
    const x = Math.round((lon + 180) / 360 * parseFloat(c.style.width) * k), y = Math.round((90 - lat) / 180 * parseFloat(c.style.height) * k);
    const p = c.getContext('2d').getImageData(x, y, 1, 1).data;
    return p[0] + p[1] + p[2];
  };
  // What a screen writes, full and then short: every fillText while it is
  // drawn, joined, so a phrase wrapped across two rows still reads whole.
  const said = () => { const got = [], f = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (t, ...a) { got.push(String(t)); return f.call(this, t, ...a); };
    try { drawScreen(); } finally { CanvasRenderingContext2D.prototype.fillText = f; }
    return got.join(' '); };
  const both = () => { ckScreenSince = Date.now(); ckWordsUntil = 0; const full = said();
                       ckScreenSince = Date.now() - 9000; const short = said(); ckScreenSince = Date.now(); return {full, short}; };
  if (out.screens.includes('drap')) {
    ckShow('drap'); out.words = both();
    ckShow('map'); out.night = pixel();
    ckShow('drap'); out.label = document.getElementById('ck-canvas').getAttribute('aria-label');
    drawMap(); out.plain = pixel(); drawScreen();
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
    import tempfile
    for name, text in (("flare", flare()), ("quiet", QUIET)):
        table = Path(tempfile.mkdtemp()) / "drap.txt"
        table.write_text(text, encoding="utf-8")
        port = _browser._free_port()
        # A state folder each: the map is kept between starts (drap.STORE), and
        # the quiet run must not be shown the flare's.
        state = Path(tempfile.mkdtemp(dir=os.environ.get("ELMER_STATE")))
        server = subprocess.Popen([sys.executable, "-c", SERVE % (str(ROOT), str(Path(__file__).parent), str(table)) % port],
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
                {"clock_fetch": True, "clock_drap": True, "location": {"lat": -20.0, "lon": -88.0, "short": "Example", "grid": "EH30"}}).encode(),
                headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
            urllib.request.urlopen(req, timeout=10).read()
            got = json.loads(_browser.evaluate(base + "/clock", LOOK, width=1280, height=720, settle=1.0,
                                               cookies={"elmer_user": "1"}) or "{}")
            if name == "flare":
                check("a flare: the absorption screen takes its turn", "drap" in (got.get("screens") or []), True)
                check("  drawn and named", (got.get("label") or "").startswith("HF absorption"), True)
                check("  the sky panel points to it", "HF absorption to" in got.get("sky", ""), True)
                words = got.get("words") or {"full": "", "short": ""}
                check("  its words in full when it comes up: what the colors mean, the source",
                      ("Each color is the highest frequency" in words["full"], "NOAA SWPC D-RAP, valid" in words["full"]),
                      (True, True))
                check("  after eight seconds only the vital lines: what is lost here, and the map's time",
                      ("Each color" in words["short"], "At your QTH: up to" in words["short"], "D-RAP, " in words["short"]),
                      (False, True, True))
                where = got.get("where") or [None, None, None]
                if where[2]:
                    print("  (the point in the night is under the made-up flare today: %s; not looked at)" % where)
                else:
                    check("  on a plain map: the middle of the night not darkened (%s on the map, %s here)"
                          % (got.get("night"), got.get("plain")), (got.get("plain") or 0) > (got.get("night") or 0) + 30, True)
            else:
                check("a quiet sun: no absorption screen", "drap" in (got.get("screens") or ["drap"]), False)
                check("  the sky panel says so", "No HF absorption" in got.get("sky", ""), True)
            check(f"  ({name}) nothing asked of anywhere but the unit, by the page", got.get("away"), [])
        finally:
            server.terminate()
            server.wait(timeout=10)


def main():
    parsing()
    asking()
    routes()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
