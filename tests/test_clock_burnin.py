#!/usr/bin/env python3
"""The station clock moves against burn-in, and turns red by the hours.

    python3 tests/test_clock_burnin.py

What is being proved, and why:

- A clock left up all day keeps the same picture on the same pixels: on an
  OLED or a plasma screen that wears in for good. Scott chose two measures
  (2026-12-06), behind one switch on as it comes, Move the layout against
  burn-in: the whole page drifts inside its own margin, a step every
  minute; and on the hour, every other hour, it is mirrored - the panels
  on the left, the clocks and the map on the right, the clocks' order
  turned round.
- The drift never takes anything off the screen: over a day and more of
  steps, the page stays inside the window, and each step is a pixel or two
  on a laptop's screen, too small to see.
- Mirrored, the page is still whole: the panels fitted and none
  overflowing, the map its full size, the clocks the other way round; on a
  tall screen, where there is one column, only the clocks turn round.
- A mirror waits while somebody has touched the clock in the last two
  minutes, so the page never moves under a hand.
- Off, the page is where it always was.
- Night vision by the hours (the screen-saver plan's section 6): between
  the hours chosen, the second the next morning, or from sunset to sunrise
  at the QTH, the page is red, and outside them it is not; with Protect
  night vision on, it is red all the time. The choice is one of those
  offered, and anything else is refused.

Nothing here touches the network.
"""
import json
import re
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
PEQUOT = {"lat": 46.6, "lon": -94.31, "short": "Pequot Lakes", "grid": "EN26"}
SNAP = {"ok": True, "k_index": 2, "sfi": 150, "muf": 22.0, "fof2": 6.5, "hmf2": 290, "elevation_used": 20.0,
        "fetched": None}


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


def ck_data(page):
    return json.loads(re.search(r'id="ck-data">(.*?)</script>', page, re.S).group(1))


def settings():
    from elmer import app as appmod, shackclock
    print("\n-- the switch and the hours --")
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    data = ck_data(client.get("/clock").get_data(as_text=True))
    check("as it comes: moving against burn-in, night vision not by the hours", (data["shift"], data["night_hours"]),
          (True, ""))
    check("  the red filter is on the page either way, for the hours to put on",
          'id="ck-red"' in client.get("/clock").get_data(as_text=True), True)
    check("a choice not offered is refused",
          client.post("/api/settings", json={"clock_night_hours": "18-9"}).status_code, 400)
    client.post("/api/settings", json={"clock_night_hours": "22-6", "clock_shift": False})
    data = ck_data(client.get("/clock").get_data(as_text=True))
    check("one offered is kept, and the switch off is off", (data["night_hours"], data["shift"]), ("22-6", False))
    check("  a value left from elsewhere reads as none", shackclock.night_hours({"clock_night_hours": "x"}), "")
    guide = client.get("/clock/guide").get_data(as_text=True)
    check("the Station clock page offers each choice, the one kept chosen, and the switch",
          (len(re.findall(r'<option value="[^"]*"', guide.split('id="cg-clock_night_hours"')[1].split("</select>")[0])),
           'value="22-6" selected' in guide, 'data-setting="clock_shift"' in guide),
          (len(shackclock.NIGHT_HOURS), True, True))
    client.post("/api/settings", json={"clock_night_hours": "", "clock_shift": True})


SERVE = (
    "import sys; sys.path.insert(0, %r)\n"
    "from elmer import app as appmod, places, propagation, spotlog\n"
    "_SNAP = %r\n"
    "propagation.snapshot = lambda *a, **k: dict(_SNAP)\n"
    "spotlog.live = lambda now=None: {'as_of': None, 'stale': False, 'spots': []}\n"
    "places.refresh_in_background = lambda *a, **k: None\n"
    "appmod._prefetch_regional = lambda place: None\n"
    "appmod.app.run(host='127.0.0.1', port=%%d, threaded=True, use_reloader=False)" % (str(ROOT), SNAP))

WIDE = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  const out = {};
  try {
    await until(() => window.ckFitted && ckClock, 15000);
    const H = 3600000, even = Math.floor(Date.now() / H / 2) * 2 * H, odd = even + H;
    const page = document.getElementById('ck');
    const box = id => document.getElementById(id).getBoundingClientRect();
    const vmin = Math.min(innerWidth, innerHeight) / 100;
    ckTouched = 0;
    // The drift: every step of a day and a half, worked out and laid on the page.
    let most = 0, step = 0, inside = true, prev = null, places = new Set();
    for (let t = even; t < even + 36 * H; t += 60000) {
      const [x, y] = ckShiftAt(t);
      most = Math.max(most, Math.abs(x), Math.abs(y));
      if (prev) step = Math.max(step, Math.hypot(x - prev[0], y - prev[1]) * vmin);
      prev = [x, y]; places.add(x.toFixed(2) + ',' + y.toFixed(2));
    }
    for (let k = 0; k < 40; k++) {
      ckShift(even + k * 37 * 60000);
      const r = page.getBoundingClientRect(), m = box('ck-map'), s = box('ck-side');
      inside = inside && [m, s].every(b => b.left >= 0 && b.top >= 0 && b.right <= innerWidth && b.bottom <= innerHeight);
    }
    out.most = Math.round(most * 100) / 100; out.step_px = Math.round(step * 10) / 10;
    out.places = places.size; out.inside = inside;
    out.moves_in_an_hour = new Set([...Array(60).keys()].map(k => ckShiftAt(even + k * 60000).join())).size;
    // Mirrored, on an odd hour. The page's own tick moves it every second to
    // the real hour, so while this looks the page's clock is held on the hour
    // being looked at: otherwise the real hour's side can come back in the
    // wait, and the check passes or fails by the time of day.
    const realNow = Date.now;
    let pinned = even + 30 * 60000;
    Date.now = () => pinned;
    ckShift(even); await nap(300);
    const before = {side: box('ck-side').left, map: box('ck-map').left, utc: box('ck-utc').left, loc: box('ck-local').left,
                    canvas: document.getElementById('ck-canvas').width};
    pinned = odd + 30 * 60000;
    ckShift(odd); await nap(300);
    const after = {side: box('ck-side').left, map: box('ck-map').left, utc: box('ck-utc').left, loc: box('ck-local').left,
                   canvas: document.getElementById('ck-canvas').width};
    out.plain = [before.side > before.map, before.utc < before.loc];
    out.mirrored = [page.classList.contains('mirrored'), after.side < after.map, after.utc > after.loc];
    out.same_map = before.canvas === after.canvas;
    out.fitted = (window.ckFitted || []).length > 0;
    const side = document.getElementById('ck-side');
    out.overflow = side.scrollHeight > side.clientHeight + 1;
    // A hand on it: the hour turns, the page waits.
    ckTouched = Date.now();
    ckShift(even + 2 * H);
    out.waits = page.classList.contains('mirrored');
    ckTouched = 0;
    ckShift(even + 2 * H);
    out.after_wait = page.classList.contains('mirrored');
    Date.now = realNow;
    // Night by the hours.
    const at = h => { const d = new Date(); d.setHours(h, 30, 0, 0); return d; };
    CK.night = false;
    CK.night_hours = '22-6';
    out.hours = [21, 22, 3, 5, 6, 12].map(h => ckNightAt(at(h), null));
    CK.night_hours = '0-6';
    out.midnight = [23, 0, 5, 6].map(h => ckNightAt(at(h), null));
    CK.night_hours = 'sun';
    out.sun = [ckNightAt(at(12), -5), ckNightAt(at(12), 10), ckNightAt(at(12), null)];
    CK.night_hours = '22-6';
    ckNight(at(23)); out.red_at_23 = [document.documentElement.classList.contains('night'),
                                     getComputedStyle(document.documentElement).filter];
    ckNight(at(9)); out.red_at_9 = document.documentElement.classList.contains('night');
    CK.night = true; ckNight(at(9)); out.always = document.documentElement.classList.contains('night');
    CK.night = false; ckNight(at(9));
    // Off: where it always was.
    CK.shift = false; ckShift(odd);
    out.off = [page.style.transform, page.classList.contains('mirrored')];
  } catch (e) { out.error = String(e && e.stack || e); }
  resolve(JSON.stringify(out));
})
"""

TALL = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  const out = {};
  try {
    await until(() => window.ckFitted && ckClock, 15000);
    const H = 3600000, odd = Math.floor(Date.now() / H / 2) * 2 * H + H;
    const box = id => document.getElementById(id).getBoundingClientRect();
    ckTouched = 0; ckShift(odd); await nap(300);
    out.side_under_map = box('ck-side').top >= box('ck-map').bottom - 1;
    out.clocks_turned = box('ck-utc').left > box('ck-local').left;
    const side = document.getElementById('ck-side');
    out.overflow = side.scrollHeight > side.clientHeight + 1;
  } catch (e) { out.error = String(e && e.stack || e); }
  resolve(JSON.stringify(out));
})
"""


def in_a_browser():
    print("\n-- in a real browser --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    port = _browser._free_port()
    server = subprocess.Popen([sys.executable, "-c", SERVE % port], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/ping", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        req = urllib.request.Request(base + "/api/settings", data=json.dumps({"location": PEQUOT}).encode(),
                                     headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
        urllib.request.urlopen(req, timeout=10).read()
        got = json.loads(_browser.evaluate(base + "/clock", WIDE, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        tall = json.loads(_browser.evaluate(base + "/clock", TALL, width=600, height=1000, settle=1.0,
                                            cookies={"elmer_user": "1"}) or "{}")
    finally:
        server.terminate()
        server.wait(timeout=10)
    for g in (got, tall):
        if g.get("error"):
            print("        the script threw: " + g["error"])
    check("the drift is never more than 1.2 vmin, inside the page's 1.6 vmin margin", got.get("most"), 1.2)
    check("  a step is at most a pixel and a half at 1280 by 720", (got.get("step_px") or 99) <= 1.5, True)
    check("  it goes to many places, a new one every minute",
          ((got.get("places") or 0) > 600, got.get("moves_in_an_hour")), (True, 60))
    check("  and the map and the panels stay on the screen", got.get("inside"), True)
    check("as it comes, on an even hour: the panels on the right, UTC first", got.get("plain"), [True, True])
    check("on an odd hour, mirrored: the panels on the left, the clocks turned round", got.get("mirrored"),
          [True, True, True])
    check("  the map the same size, the panels fitted, none overflowing",
          (got.get("same_map"), got.get("fitted"), got.get("overflow")), (True, True, False))
    check("a hand on it: the hour turns and the page waits, then moves", (got.get("waits"), got.get("after_wait")),
          (True, False))
    check("night 10 PM to 6 AM: 9:30 no, 10:30 yes, 3:30 yes, 5:30 yes, 6:30 no, 12:30 no", got.get("hours"),
          [False, True, True, True, False, False])
    check("  midnight to 6 AM, the same day", got.get("midnight"), [False, True, True, False])
    check("  sunset to sunrise: the sun down, up, and no QTH", got.get("sun"), [True, False, False])
    red = got.get("red_at_23") or [None, ""]
    check("  at 11:30 PM the page is red, through the filter", (red[0], "ck-red" in (red[1] or "")), (True, True))
    check("  at 9:30 AM it is not; with Protect night vision on, it is",
          (got.get("red_at_9"), got.get("always")), (False, True))
    check("off: no drift, no mirror", got.get("off"), ["", False])
    check("a tall screen mirrored: one column still, the panels under the map, the clocks turned round",
          (tall.get("side_under_map"), tall.get("clocks_turned"), tall.get("overflow")), (True, True, False))


def main():
    settings()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
