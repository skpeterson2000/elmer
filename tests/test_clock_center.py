#!/usr/bin/env python3
"""Where the station clock's world maps are centered.

    python3 tests/test_clock_center.py

What is being proved, and why (Scott, 2026-12-06: a station's interest
starts at its own QTH, and each operator can turn a map to suit what they
are watching, without moving):

- Kept for the account, each world screen its own, its center as whole
  degrees, the longitude from -180 to 179: 200 is -160 and -94.3 is -94;
  how near it is drawn from 1 (whole) to 8, to two places; and the
  latitude only where the poles stay on the map - the equator when whole,
  45 at most when drawn twice as near. A screen's null puts it back on the
  QTH, whole, and null for the lot puts every one back. A screen that is
  not a world map, or a view that is not numbers, is refused and changes
  nothing. What is kept is read back from the database for the clock's
  page, as it will be days later, and a longitude kept alone, as one was
  before the map could be drawn near, reads as that longitude, whole.
- In a real browser, on a clock opened by its button, from Pequot Lakes
  (94.31 W): the world map comes centered on the QTH, the QTH halfway
  across it. Dragged a quarter of the way right with the right mouse
  button, it is centered 90 degrees further west, 176 E, and kept; the
  reach map still follows the QTH. Two fingers drag it too, and do not
  turn the screen as a one-finger swipe does. Whole, a drag up or down
  moves nothing. The wheel turned toward you draws it twice as near about
  the place under the pointer, and kept; two fingers spread draw it
  nearer again; and then a drag down moves it north. A right double-click
  puts it back on the QTH, whole.
- The reach map drawn near is asked again for the part in view at a finer
  step than the world's five degrees, for the same band, and drawn in
  place of the world's cells; whole, nothing more is asked.
- Laid over a page, as a screen saver: the right-button drag, the two
  fingers and the wheel move the map, and a band tapped shows its reach,
  and none of them goes back to the page; a one-finger tap on the map, or a left
  click, still does.
- The Station clock page's button puts every map back on the QTH.

Nothing here touches the network.
"""
import json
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
# A sky with enough in it for the bands' outlook, whose rows are tapped (test_clock_reach's).
SNAP = {"sfi": 150.0, "k_index": 2.0, "hmf2": 300.0, "muf": 18.3, "fof2": 5.1, "muf_source": "test",
        "calibration": {"factor": 1.0, "m3000": 3.1, "nearest": "Example sonde", "nearest_km": 500,
                        "age_minutes": 5, "measured_fof2": 5.1, "stations": 1},
        "elevation_used": 20.0, "fetched": 1, "ok": True}
PEQUOT = {"lat": 46.6, "lon": -94.31, "short": "Pequot Lakes", "grid": "EN26"}


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


def ck_data(html):
    start = html.index('id="ck-data">') + len('id="ck-data">')
    return json.loads(html[start:html.index("</script>", start)])


def kept():
    from elmer import app as appmod
    print("\n-- kept for the account --")
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    client.post("/api/settings", json={"location": PEQUOT})
    check("as it comes, nothing is kept: every map follows the QTH",
          ck_data(client.get("/clock").get_data(as_text=True))["centers"], {})
    r = client.post("/api/settings", json={"clock_centers": {"map": 200, "reach": {"lon": -94.3}}})
    whole = lambda lon: {"lon": lon, "lat": 0, "zoom": 1}  # noqa: E731
    check("200 is kept as -160 and -94.3 as -94, whole, each screen its own, read back from the database",
          (r.status_code, ck_data(client.get("/clock").get_data(as_text=True))["centers"]),
          (200, {"map": whole(-160), "reach": whole(-94)}))
    for body, why in (({"radar": 10}, "the radar is not a world map"), ({"map": "east"}, "not a number"),
                      ({"map": True}, "not a number"), ({"map": {"lon": 10, "zoom": "near"}}, "a nearness not a number"),
                      ({"map": {"lat": 10}}, "no longitude"), ("map", "not by screen")):
        r = client.post("/api/settings", json={"clock_centers": body})
        check("refused, " + why + ", and nothing changed",
              (r.status_code, ck_data(client.get("/clock").get_data(as_text=True))["centers"]),
              (400, {"map": whole(-160), "reach": whole(-94)}))
    client.post("/api/settings", json={"clock_centers": {"drap": {"lon": 10.4, "lat": 80, "zoom": 2},
                                                         "clouds": {"lon": 0, "lat": -30.6, "zoom": 20},
                                                         "volcano": {"lon": 0, "lat": 40, "zoom": 0.5},
                                                         "quake": {"lon": 0, "lat": 0, "zoom": 2.345}}})
    got = ck_data(client.get("/clock").get_data(as_text=True))["centers"]
    check("twice as near, 80 N is kept as 45 N, as far north as the pole stays on the map",
          got.get("drap"), {"lon": 10, "lat": 45, "zoom": 2})
    check("  20 times as near is kept as 8, the nearest", got.get("clouds"), {"lon": 0, "lat": -31, "zoom": 8})
    check("  half as near is whole, and whole is on the equator", got.get("volcano"), whole(0))
    check("  the nearness to two places", got.get("quake"), {"lon": 0, "lat": 0, "zoom": 2.35})
    client.post("/api/settings", json={"clock_centers": {"reach": None, "drap": None, "clouds": None, "volcano": None,
                                                         "quake": None}})
    check("a screen's null puts it back on the QTH",
          ck_data(client.get("/clock").get_data(as_text=True))["centers"], {"map": whole(-160)})
    from elmer import shackclock
    check("a longitude kept alone, as before the map could be drawn near, reads as that longitude, whole",
          shackclock.centers({"clock_centers": {"map": -160, "reach": 500, "drap": {"lon": 5, "zoom": 9}}}),
          {"map": whole(-160)})
    check("  and the Station clock page offers to put every one back",
          'id="cg-centers-reset">' in client.get("/clock/guide").get_data(as_text=True), True)
    client.post("/api/settings", json={"clock_centers": None})
    check("null puts every one back", ck_data(client.get("/clock").get_data(as_text=True))["centers"], {})
    check("  and the page's button is not offered with nothing to put back",
          'id="cg-centers-reset" disabled>' in client.get("/clock/guide").get_data(as_text=True), True)


SERVE = (
    "import sys; sys.path.insert(0, %r)\n"
    "from elmer import app as appmod, places, propagation, spotlog\n"
    "_SNAP = %r\n"
    "propagation.snapshot = lambda *a, **k: dict(_SNAP)\n"
    "spotlog.live = lambda now=None: {'as_of': None, 'stale': False, 'spots': []}\n"
    "places.refresh_in_background = lambda *a, **k: None\n"
    "appmod._prefetch_regional = lambda place: None\n"
    "appmod.app.run(host='127.0.0.1', port=%%d, threaded=True, use_reloader=False)" % (str(ROOT), SNAP))

# Pointer events as a mouse and fingers send them, on a canvas in window `win`.
EVENTS = """
const mouse = (win, c, type, button, buttons, fx, fy) => {
  const r = c.getBoundingClientRect();
  return c.dispatchEvent(new win.PointerEvent(type, {bubbles: true, cancelable: true, pointerId: 1, pointerType: 'mouse',
    isPrimary: true, button, buttons, clientX: r.left + r.width * fx, clientY: r.top + r.height * (fy == null ? 0.5 : fy)}));
};
const finger = (win, c, type, id, fx) => {
  const r = c.getBoundingClientRect();
  return c.dispatchEvent(new win.PointerEvent(type, {bubbles: true, cancelable: true, pointerId: id, pointerType: 'touch',
    isPrimary: id === 11, button: type === 'pointermove' ? -1 : 0, buttons: type === 'pointerup' ? 0 : 1,
    clientX: r.left + r.width * fx, clientY: r.top + r.height / 2}));
};
const rightDrag = (win, c, from, to, fy0, fy1) => {
  mouse(win, c, 'pointerdown', 2, 2, from, fy0); mouse(win, c, 'pointermove', -1, 2, to, fy1);
  mouse(win, c, 'pointerup', 2, 0, to, fy1);
};
// The wheel turned toward you by `by` pixels, at the middle of the canvas.
const wheel = (win, c, by) => {
  const r = c.getBoundingClientRect();
  return c.dispatchEvent(new win.WheelEvent('wheel', {bubbles: true, cancelable: true, deltaY: by, deltaMode: 0,
    clientX: r.left + r.width / 2, clientY: r.top + r.height / 2}));
};
const spreadFingers = (win, c, from, to) => {
  finger(win, c, 'pointerdown', 31, 0.5 - from); finger(win, c, 'pointerdown', 32, 0.5 + from);
  finger(win, c, 'pointermove', 31, 0.5 - to); finger(win, c, 'pointermove', 32, 0.5 + to);
  finger(win, c, 'pointerup', 31, 0.5 - to); finger(win, c, 'pointerup', 32, 0.5 + to);
};
const view = (W, name) => { const v = W.ckViewOf(name); return [Math.round(v.lon), Math.round(v.lat), Math.round(v.zoom * 100) / 100]; };
const twoFingers = (win, c, by) => {
  finger(win, c, 'pointerdown', 11, 0.4); finger(win, c, 'pointerdown', 12, 0.6);
  finger(win, c, 'pointermove', 11, 0.4 + by); finger(win, c, 'pointermove', 12, 0.6 + by);
  finger(win, c, 'pointerup', 11, 0.4 + by); finger(win, c, 'pointerup', 12, 0.6 + by);
};
"""

BUTTON = """
new Promise(async (resolve0) => {
  // A script that throws says so, rather than leaving the test waiting.
  const resolve = v => resolve0(v);
  window.onunhandledrejection = e => resolve0(JSON.stringify({error: String(e.reason && e.reason.stack || e.reason)}));
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  """ + EVENTS + """
  try {
  await until(() => window.ckFitted && ckClock && ckClock.located, 15000);
  const c = document.getElementById('ck-canvas'), w = c.clientWidth;
  const seen = {};
  ckHeld = true; ckShow('map');
  seen.home = [ckCenter('map'), Math.round(ckX(w)(ckClock.lon) / w * 100) / 100];
  rightDrag(window, c, 0.5, 0.75);
  seen.right = [ckScreen, ckCenter('map'), ckCenter('reach'), Math.round(ckX(w)(ckClock.lon) / w * 100) / 100];
  await nap(300);
  const screen = ckScreen;
  twoFingers(window, c, -0.125);
  seen.fingers = [ckScreen === screen, ckCenter('map')];
  await nap(300);
  rightDrag(window, c, 0.5, 0.5, 0.5, 0.8);
  seen.whole = view(window, 'map');
  await nap(300);
  // e^(462 x 0.0015) is 2: twice as near, about the middle, which stays where it was.
  wheel(window, c, -462);
  seen.wheel = view(window, 'map');
  await nap(900);
  seen.wheelKept = view(window, 'map');
  spreadFingers(window, c, 0.1, 0.15);
  seen.spread = [ckScreen === screen, view(window, 'map')];
  await nap(300);
  // A fifth of the height down at three times as near: 180 / 3 / 5 = 12 degrees north.
  rightDrag(window, c, 0.5, 0.5, 0.4, 0.6);
  seen.north = view(window, 'map');
  await nap(300);
  mouse(window, c, 'pointerdown', 2, 2, 0.5); mouse(window, c, 'pointerup', 2, 0, 0.5);
  mouse(window, c, 'pointerdown', 2, 2, 0.5); mouse(window, c, 'pointerup', 2, 0, 0.5);
  seen.double = [ckCenters.map === undefined, view(window, 'map')];
  await nap(300);
  rightDrag(window, c, 0.5, 0.75);
  await nap(500);
  // The reach map: whole, nothing more is asked; three times as near, the view at a finer step.
  await until(() => ckReach && ckReach.ok, 15000);
  ckShow('reach');
  await nap(900);
  seen.reachWhole = ckFine === null;
  ckCenters.reach = {lon: -94, lat: 40, zoom: 3};
  drawScreen();
  await until(() => ckFine && ckFine.screen === 'reach', 15000);
  const f = ckFine;
  seen.fine = f ? [f.d.window, f.d.step < 5, f.band === ckReach.band_key, ckFineCovers(f.d, ckViewOf('reach'))] : null;
  seen.fineDrawn = f ? ckFineFor('reach', ckReach.band_key, ckReach) === f : null;
  resolve(JSON.stringify(seen));
  } catch (e) { resolve(JSON.stringify({error: String(e && e.stack || e)})); }
})
"""

OVER = """
new Promise(async (resolve0) => {
  // A script that throws says so, rather than leaving the test waiting.
  const resolve = v => resolve0(v);
  window.onunhandledrejection = e => resolve0(JSON.stringify({error: String(e.reason && e.reason.stack || e.reason)}));
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  """ + EVENTS + """
  try {
  let left = 0;
  window.addEventListener('message', e => { if (e.data && e.data.elmer === 'clock-leave') left++; });
  const f = document.createElement('iframe');
  f.style.cssText = 'width:1280px;height:720px';
  document.body.appendChild(f);
  f.src = '/clock?over=1';
  await until(() => f.contentWindow.ckFitted && f.contentWindow.ckClock && f.contentWindow.ckClock.located, 15000);
  const W = f.contentWindow, D = f.contentDocument, c = D.getElementById('ck-canvas');
  W.ckHeld = true; W.ckShow('map');
  const seen = {};
  const was = W.ckCenter('map');
  rightDrag(W, c, 0.5, 0.75);
  await nap(400);
  seen.right = [left, W.ckCenter('map') !== was];
  twoFingers(W, c, -0.125);
  await nap(400);
  seen.fingers = [left, W.ckCenter('map')];
  wheel(W, c, -462);
  await nap(300);
  seen.wheel = [left, view(W, 'map')[2]];
  await until(() => D.querySelectorAll('.ck-band[data-band]').length > 1, 15000);
  const row = [...D.querySelectorAll('.ck-band[data-band]')].find(r => !r.classList.contains('focal'));
  const r0 = row.getBoundingClientRect();
  row.dispatchEvent(new W.PointerEvent('pointerdown', {bubbles: true, pointerType: 'mouse', button: 0, buttons: 1,
    clientX: r0.left + 4, clientY: r0.top + 4}));
  row.click();
  const focal = () => (D.querySelector('.ck-band.focal') || {dataset: {}}).dataset.band;
  await until(() => focal() === row.dataset.band, 5000);
  seen.band = [left, focal() === row.dataset.band];
  await nap(300);
  finger(W, c, 'pointerdown', 21, 0.5); finger(W, c, 'pointerup', 21, 0.5);
  await nap(200);
  seen.tap = left;
  mouse(W, c, 'pointerdown', 0, 1, 0.5);
  await nap(200);
  seen.click = left;
  resolve(JSON.stringify(seen));
  } catch (e) { resolve(JSON.stringify({error: String(e && e.stack || e)})); }
})
"""

RESET = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const b = document.getElementById('cg-centers-reset');
  const was = b.disabled;
  b.click();
  for (let i = 0; i < 40 && !b.disabled; i++) await nap();
  resolve(JSON.stringify({was, now: b.disabled}));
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

        def post(body):
            req = urllib.request.Request(base + "/api/settings", data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
            urllib.request.urlopen(req, timeout=10).read()

        def centers():
            req = urllib.request.Request(base + "/clock", headers={"Cookie": "elmer_user=1"})
            return ck_data(urllib.request.urlopen(req, timeout=10).read().decode())["centers"]

        post({"location": PEQUOT, "clock_centers": None})
        got = json.loads(_browser.evaluate(base + "/clock", BUTTON, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        if got.get("error"):
            print("        the script threw: " + got["error"])
        check("opened by its button: the world map centered on the QTH, the QTH halfway across",
              got.get("home"), [-94, 0.5])
        check("  dragged a quarter right by the right button: 90 degrees west, 176 E; the reach map still on the QTH",
              got.get("right"), ["map", 176, -94, 0.75])
        check("  two fingers a sixteenth left: 45 degrees east, and the screen not turned", got.get("fingers"), [True, -139])
        check("  whole, dragged down: nothing moves north or south", got.get("whole"), [-139, 0, 1])
        check("  the wheel: twice as near, about the middle", got.get("wheel"), [-139, 0, 2])
        check("  and kept once the wheel is still", got.get("wheelKept"), [-139, 0, 2])
        check("  two fingers spread half again: three times as near, and the screen not turned",
              got.get("spread"), [True, [-139, 0, 3]])
        check("  near, dragged a fifth of the height down: 12 degrees north", got.get("north"), [-139, 12, 3])
        check("  a right double-click: back on the QTH, whole", got.get("double"), [True, [-94, 0, 1]])
        check("  kept for the account, to the whole degree", centers(), {"map": {"lon": 176, "lat": 0, "zoom": 1}})
        check("the reach map whole: nothing more asked", got.get("reachWhole"), True)
        check("  three times as near: the view asked at a finer step, for the same band, covering it",
              got.get("fine"), [True, True, True, True])
        check("  and drawn in place of the world's cells", got.get("fineDrawn"), True)
        post({"clock_centers": None})
        got = json.loads(_browser.evaluate(base + "/clock", OVER, width=1300, height=760, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        if got.get("error"):
            print("        the script threw: " + got["error"])
        check("over a page: the right button turns the map, and does not go back to the page",
              got.get("right"), [0, True])
        check("  two fingers turn it too, and do not", got.get("fingers"), [0, -139])
        check("  the wheel draws it near, and does not", got.get("wheel"), [0, 2])
        check("  a band tapped shows its reach, and does not", got.get("band"), [0, True])
        check("  one finger tapped on the map goes back to the page", got.get("tap"), 1)
        check("  and so does a left click", got.get("click"), 2)
        got = json.loads(_browser.evaluate(base + "/clock/guide", RESET, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("the Station clock page's button puts every map back on the QTH",
              (got.get("was"), got.get("now"), centers()), (False, True, {}))
    finally:
        server.terminate()
        server.wait(timeout=10)


def main():
    kept()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
