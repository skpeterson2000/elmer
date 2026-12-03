#!/usr/bin/env python3
"""Spots per band on the station clock: small boxes at the end of each band
row, a count in each.

    python3 tests/test_clock_band_spots.py

What is being proved, and why:

- The counting (shackclock.per_band). The POTA activators on each band in
  the unit's latest sample, the same sample the parks panel lists from. The
  stations WSJT-X decoded here on each band in the last fifteen minutes,
  each once however often it was decoded, and none older - the listener
  keeps half an hour for the reach map, and asking it for less would have
  thrown away what the map keeps, so the clock cuts its own fifteen. A unit
  whose WSJT-X has been silent for fifteen minutes is not hearing: no boxes
  for it, rather than a row of noughts that would read as dead bands.
- The switch (clock_band_spots), off as it comes: /api/clock carries no
  counts until it is on. Nothing is fetched for them either way.
- In a real browser, at the smallest screen and a large one: every band row
  gets its two slots, so the boxes line up; 20 m's WSJT-X box says how many
  were heard, in 20 m's own color, and its POTA box how many are on the air,
  in the parks color (palette.PARK), which is no band's; the key says what
  the boxes are; nothing overflows; and with the switch off, no boxes.

Scott, 2026-12-02: "the count in small, color-specific boxes, and ... an
additional box with a dedicated color" for the parks. Nothing here touches
the network.
"""
import json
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


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


SNAP = {"ok": True, "sfi": 152, "sunspots": 121, "k_index": 2, "a_index": 7, "xray": "B6.2",
        "solar_wind": 412, "aurora": 3, "verdict": "A good sky.", "fetched": "2026-11-29T21:40:00+00:00",
        "muf": 24.0, "fof2": 7.2, "hmf2": 290, "elevation_used": 20.0, "elevation": 20.0,
        "muf_source": "modelled", "regime": "lit", "is_day": True, "bands": [], "vhf": {}}


def spot(n, band):
    return {"call": "K%dABC" % n, "ref": "US-%04d" % (100 + n), "name": "Park %d" % n, "lat": 40.0 + n % 5,
            "lon": -90.0 + n, "mhz": None, "band": band, "mode": "CW", "spotted": "2026-11-29T21:00:00Z",
            "expires": None, "comment": ""}


# Five parks on 20 m, two on 40 m, one on 17 m.
SPOTS = [spot(i, "20 m") for i in range(5)] + [spot(5 + i, "40 m") for i in range(2)] + [spot(9, "17 m")]


def heard(call, band, ago, now):
    return {"call": call, "grid": "FN31", "lat": 41.5, "lon": -73.0, "snr": -10, "mhz": None,
            "band": band, "mode": "FT8", "at": now - ago}


def counting():
    from elmer import shackclock
    print("\n-- the counting --")
    now = 1_800_000_000.0
    decodes = [heard("W1AA", "20 m", 30, now), heard("W2BB", "20 m", 400, now), heard("W3CC", "20 m", 890, now),
               heard("W4DD", "20 m", 20 * 60, now),           # twenty minutes ago: past the clock's fifteen
               heard("W5EE", "40 m", 60, now), heard("W6FF", None, 60, now)]
    got = shackclock.per_band(SPOTS, decodes, now - 45, now)
    check("the parks, by band", got["pota"], {"20m": 5, "40m": 2, "17m": 1})
    check("heard here, the last fifteen minutes only, a band each", got["heard"], {"20m": 3, "40m": 1})
    check("  and hearing, for fifteen minutes", (got["hearing"], got["minutes"]), (True, 15))
    quiet = shackclock.per_band(SPOTS, decodes, now - 16 * 60, now)
    check("WSJT-X silent sixteen minutes: not hearing, and nothing counted",
          (quiet["hearing"], quiet["heard"], quiet["pota"]["20m"]), (False, {}, 5))
    never = shackclock.per_band([], [], None, now)
    check("no WSJT-X ever, and no parks: empty, not an error", (never["hearing"], never["heard"], never["pota"]),
          (False, {}, {}))


def the_api():
    from elmer import app as appmod, propagation, spotlog, wsjtx
    print("\n-- the switch --")
    propagation.snapshot = lambda *a, **k: dict(SNAP)
    spotlog.live = lambda now=None: {"as_of": "2026-11-29T21:40:00Z", "stale": False, "spots": list(SPOTS)}
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    client.post("/api/settings", json={"location": {"lat": 46.6, "lon": -94.3, "short": "Example", "grid": "EN26"}})
    check("off as it comes: no counts", "per_band" in client.get("/api/clock").get_json(), False)
    check("  and the switch is on the Station clock page, off",
          '<input type="checkbox" id="cg-clock_band_spots" data-setting="clock_band_spots">'
          in client.get("/clock/guide").get_data(as_text=True), True)
    client.post("/api/settings", json={"clock_band_spots": True})
    d = client.get("/api/clock").get_json()["per_band"]
    check("on: the parks counted, and no WSJT-X heard from here", (d["pota"]["20m"], d["hearing"]), (5, False))
    listener, now = wsjtx.listener(), time.time()
    listener.state["last_packet"] = now
    for n in range(3):
        listener.heard.stations[("W%dXX" % n, "20 m")] = heard("W%dXX" % n, "20 m", 60 * n, now)
    listener.heard.stations[("W9OLD", "20 m")] = heard("W9OLD", "20 m", 25 * 60, now)
    d = client.get("/api/clock").get_json()["per_band"]
    check("WSJT-X heard from: its decodes counted, the old one not", (d["hearing"], d["heard"]), (True, {"20m": 3}))
    check("  and the reach map still has the old one, inside its half hour",
          ("W9OLD", "20 m") in listener.heard.stations, True)
    client.post("/api/settings", json={"clock_band_spots": False})


SERVE = (
    "import sys, time; sys.path.insert(0, %r)\n"
    "import _isolate\n"
    "from elmer import app as appmod, places, propagation, spotlog, wsjtx\n"
    "_isolate.nothing_outside()\n"
    "propagation.snapshot = lambda *a, **k: dict(%r)\n"
    "spotlog.live = lambda now=None: {'as_of': '2026-11-29T21:40:00Z', 'stale': False, 'spots': %r}\n"
    "places.refresh_in_background = lambda *a, **k: None\n"
    "appmod._prefetch_regional = lambda place: None\n"
    "L, now = wsjtx.listener(), time.time()\n"
    "L.state['last_packet'] = now + 3600\n"            # heard from all through the test
    "for n in range(7):\n"
    "    L.heard.stations[('W' + str(n) + 'XX', '20 m')] = {'call': 'W' + str(n) + 'XX', 'grid': 'FN31', 'lat': 41.5,\n"
    "        'lon': -73.0, 'snr': -10, 'mhz': None, 'band': '20 m', 'mode': 'FT8', 'at': now + 3600}\n"
    "appmod.app.run(host='127.0.0.1', port=%%d, threaded=True, use_reloader=False)")

LOOK = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => window.ckFitted && document.querySelector('#ck-bands .ck-band') && ckClock, 15000);
  await nap(500);
  const rows = [...document.querySelectorAll('#ck-bands .ck-band')];
  const row = name => rows.find(r => r.querySelector('.name').textContent.trim() === name);
  const box = (r, kind) => { const b = r && r.querySelector('.ck-n.' + kind);
                             return b ? {n: b.textContent, bg: getComputedStyle(b).backgroundColor} : null; };
  const tw = row('20m');
  resolve(JSON.stringify({
    rows: rows.length, slots: rows.filter(r => r.querySelectorAll('.ck-counts .ck-n').length === 2).length,
    heard: box(tw, 'heard'), pota: box(tw, 'pota'), forty_heard: box(row('40m'), 'heard'),
    lined_up: new Set(rows.map(r => { const c = r.querySelector('.ck-counts'); return c ? Math.round(c.getBoundingClientRect().left) : null; })).size,
    key: (document.querySelector('#ck-bands .body') || {}).textContent || '',
    over: ['ck-side', 'ck-under'].map(i => { const e = document.getElementById(i); return e.scrollHeight - e.clientHeight; })}));
})
"""


def rgb(hex_color):
    return "rgb(%d, %d, %d)" % tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def in_a_browser():
    from elmer import palette
    print("\n-- in a real browser --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    port = _browser._free_port()
    server = subprocess.Popen([sys.executable, "-c", SERVE % (str(ROOT), SNAP, SPOTS) % port],
                              env=dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parent)),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/ping", timeout=1)
                break
            except OSError:
                time.sleep(0.2)

        def post(body):
            req = urllib.request.Request(base + "/api/settings", data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
            urllib.request.urlopen(req, timeout=10).read()

        post({"location": {"lat": 46.6, "lon": -94.3, "short": "Example", "grid": "EN26"}, "clock_band_spots": True})
        for w, h in ((800, 480), (1920, 1080)):
            got = json.loads(_browser.evaluate(base + "/clock", LOOK, width=w, height=h, settle=1.0,
                                               cookies={"elmer_user": "1"}) or "{}")
            name = "%dx%d" % (w, h)
            check(name + ": every band row has its two slots", (got.get("rows", 0) > 5, got.get("slots") == got.get("rows")),
                  (True, True))
            check(name + ":   lined up down the panel", got.get("lined_up"), 1)
            check(name + ":   20 m's WSJT-X box: seven heard, in 20 m's color",
                  got.get("heard"), {"n": "7", "bg": rgb(palette.band_color("20 m"))})
            check(name + ":   20 m's parks box: five, in the parks color",
                  got.get("pota"), {"n": "5", "bg": rgb(palette.PARK)})
            check(name + ":   nothing heard on 40 m, so no box there", got.get("forty_heard"), None)
            check(name + ":   the key says what they are",
                  "stations WSJT-X decoded here in the last 15 minutes" in got.get("key", "")
                  and "POTA activators" in got.get("key", ""), True)
            check(name + ":   nothing overflows", got.get("over"), [0, 0])
        post({"clock_band_spots": False})
        got = json.loads(_browser.evaluate(base + "/clock", LOOK, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("switched off: no boxes, and no key", (got.get("slots"), "POTA activators" in got.get("key", "")),
              (0, False))
    finally:
        server.terminate()
        server.wait(timeout=10)


def main():
    counting()
    the_api()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
