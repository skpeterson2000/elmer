#!/usr/bin/env python3
"""The station clock's other screens: the moon, the night sky, the aurora.

    python3 tests/test_clock_screens.py

What is being proved, and why:

- The planets are where JPL puts them. JPL Horizons' astrometric positions
  for 2026-12-01 00:00 UTC (fetched once, written in here) are held to a
  few arcminutes: JPL's own approximate elements, which nightsky.py uses,
  are good to that for these four.
- The new and full moon are when the US Naval Observatory says (its moon
  phases for December 2026, written in here), to within a quarter hour.
- Polaris stands at the latitude, within a degree, from two latitudes:
  the navigator's oldest check, and the one the sky screen offers.
- The moon is lit on the side the sun is: the bright limb's angle on the
  screen is the direction from the moon to the sun in the sky, both up.
- The three stars offered for a fix are well up and spread round the
  horizon, never bunched where their circles would cross at a shallow angle.
- The aurora's edge is NOAA's rule: every point of the ring 90 - (66 - 2 Kp)
  degrees of arc from the geomagnetic pole, both hemispheres; a Kp that is
  not a number draws nothing.
- The bundled star table is the almanac's 57 and Polaris, each once.
- /api/clock carries the aurora and the moon as it looks, its distance in
  the operator's units; /api/clock/sky answers with a QTH and says it has
  none without one; the setting turns the cycle off and on.
- In a real browser, the map's place turns to the moon and the sky and
  back, each drawn and named; with the setting off it stays the map; and
  nothing is asked of anywhere but the unit.

Nothing here touches the network.
"""
import json
import math
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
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


def sep_deg(ra1, d1, ra2, d2):
    r = math.radians
    c = math.sin(r(d1)) * math.sin(r(d2)) + math.cos(r(d1)) * math.cos(r(d2)) * math.cos(r(ra1 - ra2))
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


# JPL Horizons, observer 500@399, QUANTITIES=1 (astrometric RA/Dec, ICRF),
# 2026-Dec-01 00:00 UT.
HORIZONS = {"Venus": (206.17600, -9.27228), "Mars": (154.41676, 13.08056),
            "Jupiter": (148.92313, 13.46663), "Saturn": (8.03773, 0.65435)}
# USNO, aa.usno.navy.mil/api/moon/phases/date?date=2026-12-01&nump=4.
USNO_NEW = datetime(2026, 12, 9, 0, 52, tzinfo=timezone.utc)
USNO_FULL = datetime(2026, 12, 24, 1, 28, tzinfo=timezone.utc)

SNAP = {"ok": True, "sfi": 152, "sunspots": 121, "k_index": 3, "a_index": 7, "xray": "B6.2",
        "solar_wind": 412, "aurora": 3, "verdict": "A good sky.", "fetched": "2026-11-29T21:40:00+00:00",
        "muf": 24.0, "fof2": 7.2, "hmf2": 290, "elevation_used": 20.0, "elevation": 20.0,
        "muf_source": "modelled", "regime": "lit", "is_day": True, "bands": [], "vhf": {}}


def arithmetic():
    from elmer import celestial, nightsky
    print("\n-- the planets, against JPL Horizons --")
    when = datetime(2026, 12, 1, tzinfo=timezone.utc)
    for name, (ra, dec) in HORIZONS.items():
        r, d, _ = nightsky.planet_radec(name, when)
        off = sep_deg(r, d, ra, dec) * 60
        check(f"{name} within 10 arcminutes of Horizons ({off:.1f}')", off < 10, True)

    print("\n-- the moon's phases, against the Naval Observatory --")
    view = nightsky.moon_view(46.6, -94.3, datetime(2026, 12, 1, 3, tzinfo=timezone.utc))
    new = datetime.fromisoformat(view["next_new"])
    full = datetime.fromisoformat(view["next_full"])
    check(f"next new moon within 15 minutes of USNO's ({new:%d %H:%M})",
          abs((new - USNO_NEW).total_seconds()) < 900, True)
    check(f"next full moon within 15 minutes of USNO's ({full:%d %H:%M})",
          abs((full - USNO_FULL).total_seconds()) < 900, True)
    check("a last-quarter moon is waning", view["waxing"], False)
    check("  and about half lit", 0.4 < view["lit"] < 0.6, True)

    print("\n-- Polaris stands at the latitude --")
    for lat in (46.6, 21.3):
        s = nightsky.sky(lat, -94.3, when)
        pol = next(x for x in s["stars"] if x["name"] == "Polaris")
        check(f"at {lat}, Polaris within a degree of it ({pol['alt']})", abs(pol["alt"] - lat) < 1.0, True)

    print("\n-- the moon is lit on the sun's side --")
    # First quarter, a December afternoon in Minnesota: both up.
    at = datetime(2026, 12, 17, 21, 0, tzinfo=timezone.utc)
    lat, lon = 46.6, -94.3
    salt, saz = celestial.altitude_azimuth(lat, lon, at)
    malt, maz = celestial.moon_altitude_azimuth(lat, lon, at)
    check("both the sun and the moon are up for this check", salt > 0 and malt > 0, True)
    r = math.radians
    # The way from the moon to the sun in the sky, from straight up, turning
    # toward rising azimuth - to the right, facing the moon.
    toward = math.degrees(math.atan2(math.cos(r(salt)) * math.sin(r(saz - maz)),
                                     math.sin(r(salt)) * math.cos(r(malt))
                                     - math.cos(r(salt)) * math.sin(r(malt)) * math.cos(r(saz - maz))))
    limb = nightsky.moon_view(lat, lon, at)["limb_angle"]   # counterclockwise from up
    gap = abs(((limb + toward) + 180) % 360 - 180)
    check(f"the bright limb faces the sun, within 5 degrees ({gap:.1f})", gap < 5, True)

    print("\n-- three stars for a fix, spread round the horizon --")
    for hour in (3, 9, 15):
        s = nightsky.sky(46.6, -94.3, datetime(2026, 12, 1, hour, tzinfo=timezone.utc))
        trio = [x for x in s["stars"] if x["name"] in s["fix"]]
        check(f"{hour:02d}Z: three named", len(trio), 3)
        check(f"{hour:02d}Z: all between 15 and 70 degrees up",
              all(nightsky.FIX_LOW <= x["alt"] <= nightsky.FIX_HIGH for x in trio), True)
        az = sorted(x["az"] for x in trio)
        gaps = [az[1] - az[0], az[2] - az[1], 360 - az[2] + az[0]]
        check(f"{hour:02d}Z: no two within 60 degrees of bearing", min(min(g, 360 - g) for g in gaps) >= 60, True)

    print("\n-- the aurora's edge is NOAA's rule --")
    for kp in (0, 3, 9):
        a = nightsky.aurora(kp)
        want = 90 - (66 - 2 * kp)
        north = [sep_deg(p[0], p[1], nightsky.DIPOLE_POLE[1], nightsky.DIPOLE_POLE[0]) for p in a["overhead"][0]]
        south = [sep_deg(p[0], p[1], nightsky.DIPOLE_POLE[1] + 180, -nightsky.DIPOLE_POLE[0]) for p in a["overhead"][1]]
        check(f"Kp {kp}: the northern ring {want} degrees from the pole",
              all(abs(x - want) < 0.05 for x in north), True)
        check(f"Kp {kp}: and the southern from its own", all(abs(x - want) < 0.05 for x in south), True)
    check("a Kp that is not a number draws nothing", nightsky.aurora("n/a"), None)
    check("a Kp past 9 is held at 9", nightsky.aurora(12)["edge_mag_lat"], 48.0)

    print("\n-- the star table --")
    cat = nightsky.catalogue()
    check("58 named stars", len(cat["nav"]), 58)
    check("  numbered 0 to 57, each once", sorted(s["n"] for s in cat["nav"]), list(range(58)))
    check("  Polaris is 0", next(s["name"] for s in cat["nav"] if s["n"] == 0), "Polaris")
    check("  and the field to magnitude 4.5", max(m for _, _, m in cat["field"]) <= 4.5, True)


def routes():
    from elmer import app as appmod, propagation
    print("\n-- the routes --")
    propagation.snapshot = lambda *a, **k: dict(SNAP)
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    check("no QTH: the sky says so", client.get("/api/clock/sky").get_json(), {"located": False})
    client.post("/api/settings", json={"location": {"lat": 46.6, "lon": -94.31, "short": "Pequot Lakes",
                                                    "grid": "EN26"}, "units": "imperial"})
    d = client.get("/api/clock").get_json()
    check("the clock carries the aurora at the sky's Kp", (d.get("aurora") or {}).get("kp"), 3.0)
    check("  and the moon as it looks", sorted(k for k in ("lit", "limb_angle", "next_full") if k in d.get("moon_view", {})),
          ["limb_angle", "lit", "next_full"])
    km = d["moon_view"]["distance_km"]
    check("  its distance in the operator's miles", d["moon_view"]["distance"], round(km / 1.609344))
    s = client.get("/api/clock/sky").get_json()
    check("with a QTH, the sky answers", (s.get("located"), len(s.get("fix", []))), (True, 3))
    page = client.get("/clock").get_data(as_text=True)
    check("the cycle is on as it comes", '"cycle": true' in page, True)
    client.post("/api/settings", json={"clock_cycle": False})
    check("  and the setting turns it off", '"cycle": false' in client.get("/clock").get_data(as_text=True), True)
    client.post("/api/settings", json={"clock_cycle": True})


SERVE = (
    "import sys; sys.path.insert(0, %r)\n"
    "from elmer import app as appmod, places, propagation, spotlog\n"
    "_SNAP = %r\n"
    "propagation.snapshot = lambda *a, **k: dict(_SNAP)\n"
    "spotlog.live = lambda now=None: {'as_of': None, 'stale': False, 'spots': []}\n"
    "places.refresh_in_background = lambda *a, **k: None\n"
    "appmod._prefetch_regional = lambda place: None\n"
    "appmod.app.run(host='127.0.0.1', port=%%d, threaded=True, use_reloader=False)" % (str(ROOT), SNAP))

TURN = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => window.ckFitted && ckClock, 15000);
  const label = () => document.getElementById('ck-canvas').getAttribute('aria-label');
  const seen = {screens: ckScreens(), first: label()};
  // A minute on the map, then the moon; twenty seconds, then the sky.
  ckScreenSince = Date.now() - 61 * 1000; turnScreens();
  seen.moon = label();
  ckScreenSince = Date.now() - 21 * 1000; turnScreens();
  await until(() => label().startsWith('The sky'), 8000);
  seen.sky = label();
  ckScreenSince = Date.now() - 21 * 1000; turnScreens();
  seen.back = label();
  seen.away = performance.getEntriesByType('resource').map(e => e.name).filter(u => !u.startsWith(location.origin));
  resolve(JSON.stringify(seen));
})
"""

STAY = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => window.ckFitted && ckClock, 15000);
  ckScreenSince = Date.now() - 61 * 1000; turnScreens();
  resolve(JSON.stringify({screens: ckScreens(), label: document.getElementById('ck-canvas').getAttribute('aria-label')}));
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

        post({"location": {"lat": 46.6, "lon": -94.31, "short": "Pequot Lakes", "grid": "EN26"}})
        got = json.loads(_browser.evaluate(base + "/clock", TURN, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("with a QTH, the map, the moon and the sky take turns", got.get("screens"), ["map", "moon", "sky"])
        check("  the map first", (got.get("first") or "").startswith("The world"), True)
        check("  then the moon, drawn and named", (got.get("moon") or "").startswith("The moon"), True)
        check("  then the sky", (got.get("sky") or "").startswith("The sky"), True)
        check("  then the map again", (got.get("back") or "").startswith("The world"), True)
        check("  and nothing asked of anywhere but the unit", got.get("away"), [])
        post({"clock_cycle": False})
        got = json.loads(_browser.evaluate(base + "/clock", STAY, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("switched off, the map stays", (got.get("screens"), (got.get("label") or "")[:9]), (["map"], "The world"))
    finally:
        server.terminate()
        server.wait(timeout=10)


def main():
    arithmetic()
    routes()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
