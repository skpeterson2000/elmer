#!/usr/bin/env python3
"""The station clock shows where the focal band reaches, and the focal band
is one band for the account, on the clock and on the Band Plan alike.

    python3 tests/test_clock_reach.py

Scott, 2026-12-03: the Band Plan's reach map on the station clock, for the
band selected on the Band Plan; opened by its button the clock can change
the band, and the change stays until it is changed again there or on the
Band Plan. What is held here:

  - the focal band is kept on the unit, for the account: a band pressed on
    the Band Plan or tapped on the clock, in either spelling, "20 m" or
    "20m", and nothing that is not a band;
  - the clock draws the last band it can - HF, CB, and 6 m and 2 m as
    spots - so a band above 2 m picked on the Band Plan leaves it where it
    was;
  - the reach screen is a switch of its own, on as it comes, and off on a
    unit that had quieted the turn;
  - on the clock opened by its button, the reach screen is in the turn, the
    focal band is marked in the bands panel, and a band tapped there is
    kept, shown and held; one picked elsewhere reaches the clock;
  - the Band Plan opens on the focal band, a link to another band changes
    nothing, and a band button pressed there does.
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
from elmer import shackclock  # noqa: E402

FAILS = []
LOCAL = {"REMOTE_ADDR": "127.0.0.1"}
SNAP = {"sfi": 150.0, "k_index": 2.0, "hmf2": 300.0, "muf": 18.3, "fof2": 5.1, "muf_source": "test",
        "calibration": {"factor": 1.0, "m3000": 3.1, "nearest": "Example sonde", "nearest_km": 500,
                        "age_minutes": 5, "measured_fof2": 5.1, "stations": 1},
        "fetched": 1, "ok": True}


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


def the_server():
    print("\n-- the focal band, kept on the unit --")
    from elmer import db
    from elmer.app import app
    c = app.test_client()
    c.post("/api/users/switch", json={"id": 1}, environ_base=LOCAL)

    def kept():
        s = db.get_profile(db.connect())["settings"]
        return s.get("focus_band"), s.get("clock_band")

    check("nothing picked: the clock draws 20 m", shackclock.reach_band({}), "20m")
    r = c.post("/api/settings", json={"focus_band": "40m"}, environ_base=LOCAL)
    check("a band asked for as 40m is kept in the band plan's own name", (r.status_code, kept()), (200, ("40 m", "40m")))
    c.post("/api/settings", json={"focus_band": "70 cm"}, environ_base=LOCAL)
    check("70 cm is the focal band, and the clock stays on the last it can draw", kept(), ("70 cm", "40m"))
    c.post("/api/settings", json={"focus_band": "11 m"}, environ_base=LOCAL)
    check("CB, which the clock can draw", kept(), ("11 m", "11m"))
    c.post("/api/settings", json={"focus_band": "6 m"}, environ_base=LOCAL)
    check("6 m, which it draws as the spots", kept(), ("6 m", "6m"))
    r = c.post("/api/settings", json={"focus_band": "<b>9 m</b>"}, environ_base=LOCAL)
    check("something that is not a band is refused and changes nothing", (r.status_code, kept()), (400, ("6 m", "6m")))
    check("the clock's minute answer says which band", c.get("/api/clock").get_json()["reach_band"], "6m")
    page = c.get("/clock").get_data(as_text=True)
    check("  and so does the clock page", '"reach_band": "6m"' in page, True)
    page = c.get("/bandplan").get_data(as_text=True)
    check("  and the Band Plan, which opens on it", 'window.BP_FOCUS = "6 m"' in page, True)

    print("\n-- its switch --")
    check("on as it comes", shackclock.switches({})["clock_reach"], True)
    check("off on a unit that had quieted the turn", shackclock.switches({"clock_cycle": False})["clock_reach"], False)
    c.post("/api/settings", json={"clock_reach": False}, environ_base=LOCAL)
    check("kept when switched off", shackclock.switches(db.get_profile(db.connect())["settings"])["clock_reach"], False)
    c.post("/api/settings", json={"clock_reach": True}, environ_base=LOCAL)


CLOCK = r"""
(async () => { try {
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await new Promise(r => setTimeout(r, 100)); return f(); };
  const out = {};
  await until(() => typeof ckReach !== 'undefined' && ckReach && ckReach.ok && window.ckFitted, 15000);
  // The bands panel, from an outlook of the test's own: the sky stubbed here
  // is enough for the reach map and not for the hour-by-hour outlook.
  const row = (band, mhz) => ({band: band, mhz: mhz, now: {score: 60, label: 'Good'}, hours: []});
  ckOutlook = {ok: true, located: true, bands: [row('40m', 7.0), row('20m', 14.0), row('15m', 21.0)]};
  paintBands(ckOutlook); fit();
  out.band = ckReachBand;
  out.inTurn = ckScreens().includes('reach');
  out.focal = [...document.querySelectorAll('#ck-bands .ck-band.focal')].map(e => e.dataset.band);
  ckHeld = true; ckShow('reach');
  out.drawn = document.getElementById('ck-canvas').getAttribute('aria-label');
  out.named = [...document.querySelectorAll('#ck-ctl .ck-names button')].map(b => b.textContent).includes('Reach');
  // A band tapped in the bands panel.
  document.querySelector('#ck-bands .ck-band[data-band="40m"]').click();
  await until(() => ckReachBand === '40m' && ckReach && ckReach.ok && ckReach.band_key === '40m' && ckScreen === 'reach', 15000);
  out.tapped = [ckReachBand, ckScreen, ckHeld, document.getElementById('ck-canvas').getAttribute('aria-label')];
  await new Promise(r => setTimeout(r, 500));
  out.kept = (await (await fetch('/api/clock')).json()).reach_band;
  out.focalNow = [...document.querySelectorAll('#ck-bands .ck-band.focal')].map(e => e.dataset.band);
  // Picked on the Band Plan, somewhere else: the clock follows at its next minute.
  await fetch('/api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({focus_band: '2 m'})});
  await loadClock();
  await until(() => ckReach && ckReach.band_key === '2m', 15000);
  out.followed = [ckReachBand, !!ckReach.spots_only];
  drawScreen();
  out.spotsDrawn = document.getElementById('ck-canvas').getAttribute('aria-label');
  return JSON.stringify(out);
  } catch (e) { return JSON.stringify({error: String(e && e.stack || e), href: location.href}); }
})()
"""

BANDPLAN = r"""
(async () => {
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await new Promise(r => setTimeout(r, 100)); return f(); };
  await until(() => typeof bpBand !== 'undefined' && bpBand && document.querySelector('#bp-bands [data-band]'), 20000);
  const out = {opened: bpBand};
  if (location.hash) return JSON.stringify(out);
  document.querySelector('#bp-bands [data-band="15 m"]').click();
  await new Promise(r => setTimeout(r, 800));
  out.pressed = (await (await fetch('/api/clock')).json()).reach_band;
  return JSON.stringify(out);
})()
"""


def the_pages():
    print("\n-- on the clock, opened by its button, and on the Band Plan --")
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
        for _ in range(150):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1).close()
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise SystemExit("the throwaway server never answered")

        def post(body):
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/settings", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=10).close()
        post({"location": {"lat": 46.6, "lon": -94.3, "grid": "EN26", "short": "Example QTH"},
              "license_class": "General", "focus_band": "20 m"})
        clock = json.loads(_browser.evaluate(f"http://127.0.0.1:{port}/clock", CLOCK, width=1280, height=720, settle=1.0))
        opened = json.loads(_browser.evaluate(f"http://127.0.0.1:{port}/bandplan", BANDPLAN, settle=1.0))
        linked = json.loads(_browser.evaluate(f"http://127.0.0.1:{port}/bandplan#40m", BANDPLAN, settle=1.0))
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/clock", timeout=10) as r:
            after_link = json.loads(r.read())["reach_band"]
    finally:
        server.terminate()

    if "error" in clock:
        print("  the page said:", clock)
    check("the clock opens on the focal band", clock.get("band"), "20m")
    check("  its reach is in the turn, named on the bar", (clock["inTurn"], clock["named"]), (True, True))
    check("  and drawn", clock["drawn"], "Where 20 m reaches from here now")
    check("  the focal band is marked in the bands panel", clock["focal"], ["20m"])
    check("a band tapped there is shown and held", clock["tapped"],
          ["40m", "reach", True, "Where 40 m reaches from here now"])
    check("  kept on the unit", clock["kept"], "40m")
    check("  and marked", clock["focalNow"], ["40m"])
    check("one picked elsewhere reaches the clock, 2 m as the spots", clock["followed"], ["2m", True])
    check("  drawn as who is on it", clock["spotsDrawn"], "Who is on 2 m now, heard here and spotted")
    check("the Band Plan opens on the focal band", opened["opened"], "2 m")
    check("  a band pressed there is the clock's", opened["pressed"], "15m")
    check("a link to another band opens on it", linked["opened"], "40 m")
    check("  and changes nothing", after_link, "15m")


def main():
    the_server()
    the_pages()
    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
