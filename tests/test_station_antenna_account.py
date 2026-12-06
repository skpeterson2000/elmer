#!/usr/bin/env python3
"""The station's antenna is kept with the account, on the unit.

    python3 tests/test_station_antenna_account.py

Scott, 2026-12-03: the station clock draws its reach map for the station's
antenna, and that antenna was kept per browser, so the unit's own screen
drew for whatever its browser had last been told while the antenna was set
on a phone. It is the account's now. What is held here:

  - what a page sends is cleaned: a kind this program knows, each field in
    its range, nothing else kept; one with no known kind is refused;
  - every page is handed it, and so is the clock, at load and each minute;
  - the newest word wins, by when it was set: a browser with an older copy
    takes the account's, and one with a newer copy - a change that had not
    reached the unit when the next page opened - keeps it and sends it on;
  - a change on a page reaches the unit;
  - the clock asks for its reach map with the antenna's heading, which it
    read under the wrong name and so drew every beam pointing north.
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
from elmer import patterns  # noqa: E402

FAILS = []
LOCAL = {"REMOTE_ADDR": "127.0.0.1"}
YAGI = {"kind": "yagi", "height_ft": 40, "heading_deg": 90, "ground": "poor", "at": 1000, "from": "lab"}


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


def the_server():
    print("\n-- cleaned, kept and handed out --")
    clean = patterns.station_record({"kind": "tefv", "height_ft": "30", "length_ft": 9999, "ends_ft": 10,
                                     "ground": "perfect", "heading_deg": 45, "note": "<b>x</b>", "from": "x" * 40})
    check("the known fields in range, nothing else",
          clean, {"kind": "tefv", "height_ft": 30.0, "ends_ft": 10.0, "heading_deg": 45.0, "at": 0, "from": "x" * 20})
    check("no known kind, no record", (patterns.station_record({"kind": "phone"}), patterns.station_record("yagi")),
          (None, None))
    from elmer import db
    from elmer.app import app
    c = app.test_client()
    c.post("/api/users/switch", json={"id": 1}, environ_base=LOCAL)
    r = c.post("/api/settings", json={"station_antenna": YAGI}, environ_base=LOCAL)
    kept = db.get_profile(db.connect())["settings"].get("station_antenna")
    check("saved with the account", (r.status_code, kept["kind"], kept["heading_deg"], kept["at"]), (200, "yagi", 90.0, 1000))
    r = c.post("/api/settings", json={"station_antenna": {"kind": "cw"}}, environ_base=LOCAL)
    check("a kind it does not know is refused, and changes nothing",
          (r.status_code, db.get_profile(db.connect())["settings"]["station_antenna"]["kind"]), (400, "yagi"))
    for page in ("/lab", "/bandplan", "/tools"):
        check(f"{page} is handed it", '"kind": "yagi"' in c.get(page).get_data(as_text=True).split(
            "window.STATION_ANTENNA = ")[1].split(";")[0], True)
    check("the clock's minute answer carries it", c.get("/api/clock").get_json()["station_antenna"]["kind"], "yagi")
    check("  and the clock page", '"station_antenna": {"at": 1000' in c.get("/clock").get_data(as_text=True), True)


PAGE = r"""
(async () => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  const out = {};
  await until(() => typeof stationAntenna === 'function', 10000);
  out.opened = stationAntenna() && stationAntenna().kind;
  const frame = src => new Promise(res => {
    const f = document.createElement('iframe'); f.onload = () => res(f); f.src = src; document.body.appendChild(f);
  });
  const server = async () => ((await (await fetch('/api/clock')).json()).station_antenna || {});
  // An older copy in this browser: the account's wins.
  localStorage.setItem('elmer.station.antenna', JSON.stringify({kind: 'tefv', length_ft: 150, at: 500}));
  let f = await frame('/lab');
  await until(() => typeof f.contentWindow.stationAntenna === 'function', 10000);
  out.older = [f.contentWindow.stationAntenna().kind, JSON.parse(localStorage.getItem('elmer.station.antenna')).kind];
  f.remove();
  // A newer one, set a moment ago and not yet on the unit: it stays, and is sent on.
  localStorage.setItem('elmer.station.antenna', JSON.stringify({kind: 'dipole', height_ft: 33, at: Date.now()}));
  f = await frame('/lab');
  await until(() => typeof f.contentWindow.stationAntenna === 'function', 10000);
  out.newer = f.contentWindow.stationAntenna().kind;
  await nap(800);
  out.sentOn = (await server()).kind;
  f.remove();
  // A change on this page reaches the unit.
  // Waited for rather than given a second: on CI's busy Windows runner the
  // send had not landed after one, and the unit still held the dipole.
  setStationAntenna({kind: 'moxon', height_ft: 25, heading_deg: 200}, 'test');
  let got = {};
  for (const t0 = Date.now(); Date.now() - t0 < 15000; await nap(250)) {
    got = await server();
    if (got.kind === 'moxon') break;
  }
  out.changed = [got.kind, got.height_ft, got.heading_deg, got.from];
  return JSON.stringify(out);
})()
"""

CLOCK = r"""
(async () => {
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await new Promise(r => setTimeout(r, 100)); return f(); };
  await until(() => typeof ckReachQuestion === 'function', 10000);
  return JSON.stringify(ckReachQuestion());
})()
"""


def the_pages():
    print("\n-- in the browser --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    port = _browser._free_port()
    server = subprocess.Popen(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, %r)\nfrom elmer import app as appmod\n"
         "appmod._prefetch_regional = lambda place: None\n"
         "appmod.app.run(host='127.0.0.1', port=%d, threaded=True, use_reloader=False)" % (str(ROOT), port)],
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
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/settings",
                                     json.dumps({"station_antenna": YAGI, "focus_band": "20 m",
                                                 "location": {"lat": 46.6, "lon": -94.3, "grid": "EN26"}}).encode(),
                                     {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).close()
        clock = json.loads(_browser.evaluate(f"http://127.0.0.1:{port}/clock", CLOCK, settle=0.5))
        page = json.loads(_browser.evaluate(f"http://127.0.0.1:{port}/tools", PAGE, settle=0.5))
    finally:
        server.terminate()

    check("the clock asks for the account's antenna, laid the way it is laid",
          (clock.get("antenna"), clock.get("heading"), clock.get("height")), ("yagi", 90, 40))
    check("a page opens on the account's antenna", page["opened"], "yagi")
    check("an older copy in the browser gives way to it", page["older"], ["yagi", "yagi"])
    check("a newer one stays", page["newer"], "dipole")
    check("  and is sent on to the unit", page["sentOn"], "dipole")
    check("a change on a page reaches the unit", page["changed"], ["moxon", 25, 200, "test"])


def main():
    the_server()
    the_pages()
    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
