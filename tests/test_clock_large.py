#!/usr/bin/env python3
"""The station clock's map can be made large, as a browser's large player
widens a video, and keeps turning.

    python3 tests/test_clock_large.py

Scott, 2026-12-03: opened by its button, the clock should offer a way to
make the map nearly full screen, like the large player in some browsers,
rather than the browser's own full screen, so the pertinent information
stays with it, and the map should still turn or hold. What is held here:

  - the bar on the map has a Large button, pressed or not;
  - pressed, the map runs across the screen under the clocks, wider than
    it was, the panels are set aside, and the clocks, the bar and the map
    all stay inside the screen;
  - the turn goes on as before: a step, Hold, Resume and a swipe;
  - pressed again, or the L key, the panels come back where they fit and
    nothing overflows;
  - the choice is kept in the browser, so the clock opens large again;
  - on a seven-inch screen the bar with Large on it still fits on the map,
    large or not;
  - a screen taller than it is wide has the map across it already: Large
    is not offered there, and a clock kept large opens as it comes.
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
SNAP = {"sfi": 150.0, "k_index": 2.0, "hmf2": 300.0, "muf": 18.3, "fof2": 5.1, "muf_source": "test",
        "calibration": {"factor": 1.0, "m3000": 3.1, "nearest": "Example sonde", "nearest_km": 500,
                        "age_minutes": 5, "measured_fof2": 5.1, "stations": 1},
        "fetched": 1, "ok": True}


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


PAGE = r"""
(async () => { try {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => window.ckFitted && ckClock, 15000);
  const W = innerWidth, H = innerHeight;
  const box = id => document.getElementById(id).getBoundingClientRect();
  const inside = r => r.left >= -1 && r.top >= -1 && r.right <= W + 1 && r.bottom <= H + 1;
  const shown = id => { const r = box(id); return r.width > 0 && r.height > 0; };
  const bar = document.getElementById('ck-ctl'), large = document.getElementById('ck-large');
  const canvas = document.getElementById('ck-canvas');
  const barOnMap = () => { const b = box('ck-ctl'), m = box('ck-canvas'); return b.left >= m.left - 1 && b.right <= m.right + 1; };
  const out = {};
  out.button = [!bar.hidden, !large.hidden, large.textContent, large.getAttribute('aria-pressed')];
  out.before = Math.round(box('ck-canvas').width);
  out.barFitsBefore = barOnMap();
  large.click();
  await nap(300);
  out.pressed = [document.getElementById('ck').classList.contains('large'), large.getAttribute('aria-pressed')];
  out.after = Math.round(box('ck-canvas').width);
  out.aside = [shown('ck-side'), shown('ck-under')];
  out.kept = [shown('ck-head'), inside(box('ck-head')), inside(box('ck-canvas')), inside(box('ck-ctl'))];
  out.barFitsLarge = barOnMap();
  out.stored = localStorage.getItem('elmer.clock.large');
  // The turn, as before.
  const list = ckScreens();
  out.many = list.length > 1;
  const first = ckScreen;
  bar.querySelector('[data-go="1"]').click();
  out.stepped = [ckScreen !== first, ckHeld, out.pressed[0] && document.getElementById('ck').classList.contains('large')];
  ckScreenSince = Date.now() - 120 * 1000; turnScreens();
  out.held = ckScreen === list[(list.indexOf(first) + 1) % list.length];
  document.getElementById('ck-hold').click();
  ckScreenSince = Date.now() - 120 * 1000; turnScreens();
  out.resumed = [ckHeld, ckScreen !== list[(list.indexOf(first) + 1) % list.length]];
  const at = (type, x) => canvas.dispatchEvent(new PointerEvent(type, {bubbles: true, clientX: x, clientY: 200}));
  const was = ckScreen;
  at('pointerdown', 600); at('pointerup', 450);
  out.swiped = ckScreen !== was && ckHeld;
  out.sameSize = Math.round(box('ck-canvas').width) === out.after;
  // Opened again, it opens large.
  const f = document.createElement('iframe');
  f.style.cssText = 'position:fixed;left:0;top:0;width:' + W + 'px;height:' + H + 'px;border:0;opacity:0';
  f.src = '/clock';
  document.body.appendChild(f);
  await until(() => f.contentWindow && f.contentWindow.ckFitted, 15000);
  out.reopened = f.contentDocument.getElementById('ck').classList.contains('large');
  f.remove();
  // The L key, and back to the panels.
  document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'l', bubbles: true}));
  await nap(300);
  out.byKey = [document.getElementById('ck').classList.contains('large'), localStorage.getItem('elmer.clock.large')];
  out.back = Math.round(box('ck-canvas').width);
  out.panels = shown('ck-side');
  out.over = ['ck-side', 'ck-under'].map(i => { const e = document.getElementById(i); return e.scrollHeight - e.clientHeight; });
  out.fitted = (window.ckFitted || []).slice(0, 2);
  return JSON.stringify(out);
  } catch (e) { return JSON.stringify({error: String(e && e.stack || e)}); }
})()
"""

# A small screen and a tall one: the bar, with Large on it, on the map.
SIZE = r"""
(async () => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => window.ckFitted && ckClock, 15000);
  const box = id => document.getElementById(id).getBoundingClientRect();
  const onMap = () => { const b = box('ck-ctl'), m = box('ck-canvas');
    return b.left >= m.left - 1 && b.right <= m.right + 1 && b.bottom <= innerHeight + 1; };
  const out = {offered: getComputedStyle(document.getElementById('ck-large')).display !== 'none',
               normal: onMap(), w0: Math.round(box('ck-canvas').width), h0: Math.round(box('ck-canvas').height)};
  ckLargeSet(true);
  await nap(300);
  out.large = onMap();
  out.w1 = Math.round(box('ck-canvas').width); out.h1 = Math.round(box('ck-canvas').height);
  out.inside = box('ck-canvas').bottom <= innerHeight + 1 && box('ck-canvas').right <= innerWidth + 1;
  out.panels = box('ck-side').height > 0;
  return JSON.stringify(out);
})()
"""


def in_a_browser():
    print("\n-- in a real browser --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    port = _browser._free_port()
    server = subprocess.Popen(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, %r)\nfrom elmer import app as appmod, propagation\n"
         "propagation.snapshot = lambda *a, **k: dict(%r)\nappmod._prefetch_regional = lambda place: None\n"
         "appmod.app.run(host='127.0.0.1', port=%d, threaded=True, use_reloader=False)" % (str(ROOT), SNAP, port)],
        env=dict(os.environ), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(150):
            try:
                urllib.request.urlopen(base + "/api/ping", timeout=1).close()
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise SystemExit("the throwaway server never answered")
        req = urllib.request.Request(base + "/api/settings",
                                     json.dumps({"location": {"lat": 46.6, "lon": -94.3, "grid": "EN26",
                                                              "short": "Example QTH"},
                                                 "license_class": "General", "focus_band": "20 m"}).encode(),
                                     {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).close()
        got = json.loads(_browser.evaluate(base + "/clock", PAGE, width=1280, height=720, settle=1.0))
        sizes = {}
        for w, h in ((800, 480), (1920, 1080), (600, 1024)):
            sizes[(w, h)] = json.loads(_browser.evaluate(base + "/clock", SIZE, width=w, height=h, settle=1.0))
    finally:
        server.terminate()

    if "error" in got:
        print("  the page said:", got)
    check("the bar on the map has Large, not pressed", got.get("button"), [True, True, "Large", "false"])
    check("  the bar fits on the map", got.get("barFitsBefore"), True)
    check("pressed, the clock is large", got.get("pressed"), [True, "true"])
    check("  the map wider than it was (%s to %s px)" % (got.get("before"), got.get("after")),
          (got.get("after") or 0) > (got.get("before") or 0) * 1.2, True)
    check("  the panels set aside", got.get("aside"), [False, False])
    check("  the clocks, the map and the bar shown, inside the screen", got.get("kept"), [True, True, True, True])
    check("  the bar fits on the map", got.get("barFitsLarge"), True)
    check("  kept in this browser", got.get("stored"), "1")
    check("the map has more than one screen to turn through", got.get("many"), True)
    check("  a step goes to the next, held, and stays large", got.get("stepped"), [True, True, True])
    check("  held, the turn waits", got.get("held"), True)
    check("  Resume, and the turn goes on", got.get("resumed"), [False, True])
    check("  a swipe steps", got.get("swiped"), True)
    check("  every screen the same size", got.get("sameSize"), True)
    check("opened again, it opens large", got.get("reopened"), True)
    check("the L key puts the panels back, and that is kept", got.get("byKey"), [False, "0"])
    check("  the map as it was", got.get("back"), got.get("before"))
    check("  the panels beside it, nothing overflowing", (got.get("panels"), got.get("over")), (True, [0, 0]))
    check("  fitted again, the bands and the sky first", got.get("fitted"), ["ck-bands", "ck-sky"])
    for (w, h), s in sizes.items():
        name = "%dx%d" % (w, h)
        if w < h:
            check(name + ": tall, Large is not offered", s["offered"], False)
            check(name + ":   kept large, the clock is as it comes: the map and the panels the same",
                  (s["w1"], s["h1"], s["panels"]), (s["w0"], s["h0"], True))
            continue
        check(name + ": Large offered, the bar on the map as it comes and large",
              (s["offered"], s["normal"], s["large"]), (True, True, True))
        check(name + ":   large, the map inside the screen, the panels aside", (s["inside"], s["panels"]), (True, False))
        check(name + ":   and larger (%dx%d to %dx%d)" % (s["w0"], s["h0"], s["w1"], s["h1"]),
              s["w1"] > s["w0"] and s["h1"] > s["h0"], True)


def main():
    in_a_browser()
    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
