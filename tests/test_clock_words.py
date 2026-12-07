#!/usr/bin/env python3
"""The station clock's words: in full when a screen comes up, then, after
eight seconds, only the vital lines.

    python3 tests/test_clock_words.py

What is being proved, and why:

- Scott, 2026-12-02: the boxes of words over the clock's screens are useful,
  but what they explain does not change from one turn to the next, and
  every time in full they cover the map. So each screen's words are whole
  when it comes up, and after eight seconds give way to the vital lines -
  for the moon its phase, where it is and when it rises and sets; for the
  night sky the stars for a fix and Polaris's height; for the map's aurora
  line the K index alone. (The absorption, radar and cloud screens are
  checked in test_drap and test_clock_weather, where their pictures are.)
- The change is made by the clock's own turn, which looks every second: a
  screen eight seconds up is redrawn short, with the screen as it was laid
  over it and faded out, and the layer put away once it has faded.
- Opened by the button, a tap on the map - not a swipe - brings the full
  words back, for another eight seconds.
- Scott, 2026-12-06: on a screen held, the short words still covered the
  map. So twenty seconds after a screen comes up - a screen's whole turn,
  so only the map and a held screen see it - the box of words goes
  altogether, faded out as before, and the map is whole; a tap brings the
  full words back. A screen with something old or failing to say keeps its
  box.

Nothing here touches the network.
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

SERVE = (
    "import sys; sys.path.insert(0, %r); sys.path.insert(0, %r)\n"
    "import _isolate\n"
    "from elmer import app as appmod, places, propagation, spotlog\n"
    "_isolate.nothing_outside()\n"
    "propagation.snapshot = lambda *a, **k: dict(%r)\n"
    "spotlog.live = lambda now=None: {'as_of': None, 'stale': False, 'spots': []}\n"
    "places.refresh_in_background = lambda *a, **k: None\n"
    "appmod._prefetch_regional = lambda place: None\n"
    "appmod.app.run(host='127.0.0.1', port=%%d, threaded=True, use_reloader=False)")

LOOK = r"""
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => window.ckFitted && ckClock, 15000);
  const out = {};
  // What a screen writes, every fillText while it is drawn, joined, so a
  // phrase wrapped across two rows still reads whole.
  const said = draw => { const got = [], f = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (t, ...a) { got.push(String(t)); return f.call(this, t, ...a); };
    try { draw(); } finally { CanvasRenderingContext2D.prototype.fillText = f; }
    return got.join(' '); };
  const both = draw => { ckScreenSince = Date.now(); ckWordsUntil = 0; const full = said(draw);
                         ckScreenSince = Date.now() - 9000; const short = said(draw); ckScreenSince = Date.now();
                         return {full, short}; };
  ckHeld = true;                     // the turn stays on whatever is put up here
  ckShow('map');
  out.map = both(drawMap);
  // The moon and the night sky are drawn whether or not they would take
  // their turn now: the words are what is looked at.
  if (ckClock.moon_view) out.moon = both(drawMoon);
  await loadSky();
  if (ckSky && ckSky.located) out.sky = both(drawSky);

  // The turn, by itself: the map seven seconds up, then the clock's own
  // once-a-second look makes it short, laid over with the screen as it was.
  ckShow('map');
  ckScreenSince = Date.now() - 7000;
  out.at_first = ckDrawnShort;
  await until(() => ckDrawnShort, 4000);
  const fade = document.getElementById('ck-fade');
  out.turned = {short: ckDrawnShort, layer: !!fade && !fade.hidden,
                fading: fade ? getComputedStyle(fade).transitionProperty : ''};
  await until(() => fade && fade.hidden, 3000);
  out.put_away = !!fade && fade.hidden;

  // A tap on the map brings the full words back, and a swipe does not.
  const canvas = document.getElementById('ck-canvas'), r = canvas.getBoundingClientRect();
  const press = (dx) => {
    const at = {clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, bubbles: true, pointerId: 1};
    canvas.dispatchEvent(new PointerEvent('pointerdown', at));
    canvas.dispatchEvent(new PointerEvent('pointerup', Object.assign({}, at, {clientX: at.clientX + dx})));
  };
  press(0);
  out.tapped = {short: ckDrawnShort, until: Math.round((ckWordsUntil - Date.now()) / 1000)};

  // Twenty seconds up: the box of words goes, by the turn's own look.
  await until(() => ckReach && ckReach.ok, 10000);
  ckShow('reach');
  out.reach_up = said(drawReach).includes('from here, now');
  ckScreenSince = Date.now() - 19000; ckWordsUntil = 0;
  out.reach_19 = [ckWordsLevel(), said(drawReach).includes('from here, now')];
  await until(() => ckDrawnWords === 'gone', 4000);
  const fading = document.getElementById('ck-fade');
  out.reach_gone = [ckDrawnWords, !!fading && !fading.hidden, said(drawReach).includes('from here, now')];
  out.stale_keeps = [ckGone(), ckGone(true)];
  press(0);
  out.reach_tapped = [ckDrawnWords, said(drawReach).includes('from here, now')];
  ckWordsUntil = Date.now() - 12100;
  out.after_tap = ckWordsLevel();
  resolve(JSON.stringify(out));
})
"""


def in_a_browser():
    print("\n-- in a real browser --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    port = _browser._free_port()
    server = subprocess.Popen([sys.executable, "-c", SERVE % (str(ROOT), str(Path(__file__).parent), SNAP) % port],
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
            {"location": {"lat": 46.6, "lon": -94.3, "short": "Example", "grid": "EN26"}}).encode(),
            headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
        urllib.request.urlopen(req, timeout=10).read()
        got = json.loads(_browser.evaluate(base + "/clock", LOOK, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        m = got.get("map") or {"full": "", "short": ""}
        check("the map's aurora line: the rule said in full, then the K index alone",
              ("by NOAA's rule of thumb" in m["full"], "rule of thumb" in m["short"], "Aurora, Kp 2" in m["short"]),
              (True, False, True))
        moon = got.get("moon")
        check("the moon is in hand to be drawn", moon is not None, True)
        if moon:
            check("  in full: how long since new, the next full moon, how far, how it is drawn",
                  ("days since new" in moon["full"], "Full moon " in moon["full"], " away" in moon["full"]),
                  (True, True, True))
            check("  short: its phase and where it is, and no more",
                  ("% lit" in moon["short"], any(w in moon["short"] for w in ("Up now", "Rising", "Below the horizon")),
                   "days since new" in moon["short"], "Full moon " in moon["short"], " away" in moon["short"]),
                  (True, True, False, False, False))
        sky = got.get("sky")
        check("the night sky is in hand to be drawn", sky is not None, True)
        if sky:
            check("  in full: how the chart is turned", "North at the top" in sky["full"], True)
            check("  short: not that, and not the planets or the star-sight times",
                  ("North at the top" in sky["short"], "Planets up" in sky["short"], "Star sights" in sky["short"]),
                  (False, False, False))
        check("a screen not yet eight seconds up is in full", got.get("at_first"), False)
        check("the clock's own turn makes it short, the screen as it was laid over it to fade",
              (got.get("turned") or {}).get("short") and (got.get("turned") or {}).get("layer"), True)
        check("  fading by its opacity", (got.get("turned") or {}).get("fading"), "opacity")
        check("  and the layer put away once it has faded", got.get("put_away"), True)
        check("a tap on the map: the full words, for another eight seconds",
              ((got.get("tapped") or {}).get("short"), (got.get("tapped") or {}).get("until") in (7, 8)), (False, True))
        check("the Reach screen has its box of words as it comes up", got.get("reach_up"), True)
        check("  at 19 seconds, still there, short", got.get("reach_19"), ["short", True])
        check("  at 20 the turn takes it away, faded out, and the map is whole", got.get("reach_gone"),
              ["gone", True, False])
        check("  a screen with something old or failing to say keeps it", got.get("stale_keeps"), [True, False])
        check("  a tap brings it back in full", got.get("reach_tapped"), ["full", True])
        check("  and it goes again twenty seconds after the tap", got.get("after_tap"), "gone")
    finally:
        server.terminate()
        server.wait(timeout=10)


def main():
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
