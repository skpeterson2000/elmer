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
- The moon's face is turned as it is: the libration (the point under the
  earth), the point under the sun and the axis's position angle, held to
  JPL Horizons for two dates. The picture drawn from them has its lit
  side where the bright limb's angle says, once turned by the axis and
  the sky's tilt, and its corners clear.
- The moon's screen comes up only when there is a moon to see or work:
  up, rising within the hour, or a sked window open or opening within
  the hour - and not for a moon that rose hours ago and set, or one that
  rises tomorrow.
- The three stars offered for a fix are well up and spread round the
  horizon, never bunched where their circles would cross at a shallow angle.
  None is offered in the day or at dusk, until the sun is six degrees down:
  bearings to stars the sun hides are no help to anybody.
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
- The sky takes its turn only once the sun is down: with the sun up it is
  left out of the turn, and a sky showing at sunrise gives way to the map.
- Opened by the Station clock button, as a page of its own, the clock is to
  be looked at, not a screen saver: a touch on it stays; a bar on the map
  names the screens there are, with the one showing lit; an arrow, a swipe,
  a key or a name steps to one and holds it, past its time; Resume gives it
  its whole time and the turn goes on; a held screen with nothing left to
  show gives way to the map and the hold ends; and Return or Escape goes
  back to the page before. (Laid over a page it stays a screen saver:
  test_station_clock_rest.)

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
# JPL Horizons, the moon (301) from 500@399, QUANTITIES=14,15,17: the
# sub-observer and sub-solar points (east longitude) and the north pole's
# position angle.
HORIZONS_FACE = {datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc): (6.669340, 1.345975, -79.936024, -1.470809, 19.9863),
                 datetime(2026, 12, 17, 21, 0, tzinfo=timezone.utc): (-7.878039, -4.339100, 74.546841, -1.324921, -22.2664)}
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

    print("\n-- the moon's face, against JPL Horizons --")
    for when, (l, b, l0, b0, axis) in HORIZONS_FACE.items():
        f = nightsky.moon_face(when)
        day = when.strftime("%d %b")
        check(f"{day}: libration in longitude within 0.3 degrees ({f['l']} vs {l})", abs(f["l"] - l) < 0.3, True)
        check(f"{day}: and in latitude ({f['b']} vs {b})", abs(f["b"] - b) < 0.3, True)
        check(f"{day}: the sun over the moon within 0.3 degrees ({f['l0']}, {f['b0']})",
              abs(f["l0"] - l0) < 0.3 and abs(f["b0"] - b0) < 0.3, True)
        check(f"{day}: the axis within 0.3 degrees ({f['axis']} vs {axis})", abs(f["axis"] - axis) < 0.3, True)

    print("\n-- the picture's lit side --")
    import io
    import numpy as np
    from PIL import Image
    for when in (datetime(2026, 12, 6, 12, tzinfo=timezone.utc), datetime(2026, 12, 13, 22, tzinfo=timezone.utc),
                 datetime(2026, 12, 19, 3, tzinfo=timezone.utc)):
        pic = np.asarray(Image.open(io.BytesIO(nightsky.moon_picture(when, size=200))).convert("RGBA"), dtype=float)
        view = nightsky.moon_view(46.6, -94.3, when)
        lum = pic[..., :3].mean(axis=2) * (pic[..., 3] / 255.0)
        bright = lum > 60
        ys, xs = np.nonzero(bright)
        dx, dy = xs.mean() - 100, ys.mean() - 100
        got = math.degrees(math.atan2(-dx, -dy)) % 360          # counterclockwise from up
        want = (view["limb_angle"] - view["north_angle"]) % 360
        gap = abs((got - want + 180) % 360 - 180)
        check(f"{when:%d %b}: lit side where the limb angle puts it ({gap:.1f} degrees off)", gap < 8, True)
        check(f"{when:%d %b}: corners clear", float(pic[0, 0, 3]) + float(pic[-1, -1, 3]), 0.0)

    print("\n-- when the moon has a screen --")
    from elmer import shackclock
    now = datetime(2026, 12, 1, 3, tzinfo=timezone.utc)
    soon, later = "2026-12-01T03:40+00:00", "2026-12-01T05:30+00:00"
    check("up: shown", shackclock.moon_screen({"up": True, "rise": later}, None, now), "up")
    check("rising within the hour: shown", shackclock.moon_screen({"up": False, "rise": soon}, None, now), "rising")
    check("rising in two and a half hours: not yet", shackclock.moon_screen({"up": False, "rise": later}, None, now), None)
    check("down, and rose yesterday: not shown",
          shackclock.moon_screen({"up": False, "rise": "2026-11-30T23:00+00:00"}, None, now), None)
    win = {"partner": {"windows": [["2026-12-01T03:50+00:00", "2026-12-01T06:00+00:00"]]}}
    check("a sked window opening within the hour: shown", shackclock.moon_screen({"up": False}, win, now), "sked")
    win = {"partner": {"windows": [["2026-12-01T02:00+00:00", "2026-12-01T04:00+00:00"]]}}
    check("a sked window open now: shown", shackclock.moon_screen({"up": False}, win, now), "sked")
    win = {"partner": {"windows": [["2026-12-01T09:00+00:00", "2026-12-01T11:00+00:00"]]}}
    check("a sked window six hours off: not yet", shackclock.moon_screen({"up": False}, win, now), None)

    print("\n-- three stars for a fix, spread round the horizon --")
    for hour in (3, 9, 12):
        s = nightsky.sky(46.6, -94.3, datetime(2026, 12, 1, hour, tzinfo=timezone.utc))
        trio = [x for x in s["stars"] if x["name"] in s["fix"]]
        check(f"{hour:02d}Z: three named", len(trio), 3)
        check(f"{hour:02d}Z: all between 15 and 70 degrees up",
              all(nightsky.FIX_LOW <= x["alt"] <= nightsky.FIX_HIGH for x in trio), True)
        az = sorted(x["az"] for x in trio)
        gaps = [az[1] - az[0], az[2] - az[1], 360 - az[2] + az[0]]
        check(f"{hour:02d}Z: no two within 60 degrees of bearing", min(min(g, 360 - g) for g in gaps) >= 60, True)
    # 15Z is nine in the morning there, 18Z noon, 22:45Z a quarter hour
    # after sunset and 23Z the sun five degrees down, the stars not yet out.
    for hour, minute in ((15, 0), (18, 0), (22, 45), (23, 0)):
        s = nightsky.sky(46.6, -94.3, datetime(2026, 12, 1, hour, minute, tzinfo=timezone.utc))
        check(f"{hour:02d}{minute:02d}Z, the sun {s['sun_alt']} degrees: {s['dark']}, no stars offered for a fix",
              (s["dark"] in ("day", "dusk"), s["fix"]), (True, []))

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
    from elmer import app as appmod, nightsky, propagation
    print("\n-- the routes --")
    propagation.snapshot = lambda *a, **k: dict(SNAP)
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    check("no QTH: the sky says so", client.get("/api/clock/sky").get_json(), {"located": False})
    client.post("/api/settings", json={"location": {"lat": 46.6, "lon": -94.31, "short": "Pequot Lakes",
                                                    "grid": "EN26"}, "units": "imperial"})
    d = client.get("/api/clock").get_json()
    check("the clock carries the aurora at the sky's Kp", (d.get("aurora") or {}).get("kp"), 3.0)
    check("  and the moon as it looks", sorted(k for k in ("lit", "limb_angle", "north_angle", "next_full", "show")
                                               if k in d.get("moon_view", {})),
          ["limb_angle", "lit", "next_full", "north_angle", "show"])
    r = client.get("/api/clock/moon.png")
    check("the moon's picture is a PNG from the unit", (r.status_code, r.mimetype, r.data[:4]), (200, "image/png", b"\x89PNG"))
    km = d["moon_view"]["distance_km"]
    check("  its distance in the operator's miles", d["moon_view"]["distance"], round(km / 1.609344))
    s = client.get("/api/clock/sky").get_json()
    # Three for a fix at night, none while the sun hides them - whichever
    # this run is.
    check("with a QTH, the sky answers", (s.get("located"), len(s.get("fix", []))),
          (True, 3 if s.get("sun_alt", 0) < nightsky.CIVIL else 0))
    page = client.get("/clock").get_data(as_text=True)
    on = '"screens": {"clouds": true, "moon": true, "quakes": true, "radar": true, "reach": true, "sky": true, "volcanoes": true}'
    check("the screens in turn are on as they come", on in page, True)
    client.post("/api/settings", json={"clock_cycle": False})
    check("  and the old single switch still turns every one off",
          '"screens": {"clouds": false, "moon": false, "quakes": false, "radar": false, "reach": false, "sky": false, "volcanoes": false}'
          in client.get("/clock").get_data(as_text=True), True)
    client.post("/api/settings", json={"clock_cycle": True, "clock_sky": False})
    check("  each has a switch of its own now",
          '"screens": {"clouds": true, "moon": true, "quakes": true, "radar": true, "reach": true, "sky": false, "volcanoes": true}'
          in client.get("/clock").get_data(as_text=True), True)
    client.post("/api/settings", json={"clock_sky": True})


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
  // The real moon may be down; this proves the turn, so it is declared up.
  // (moon_screen's own rule is held above, without a browser.)
  ckClock.moon_view.show = 'up';
  // And the real sun may be up; the sky's turn is after sunset.
  ckClock.sun.altitude = -20;
  const seen = {screens: ckScreens(), first: label()};
  // A minute on the map, then the moon; twenty seconds, then the sky.
  ckScreenSince = Date.now() - 61 * 1000; turnScreens();
  seen.moon = label();
  await until(() => window.ckMoonImg, 8000);
  seen.picture = !!window.ckMoonImg && ckMoonImg.naturalWidth;
  ckScreenSince = Date.now() - 21 * 1000; turnScreens();
  await until(() => label().startsWith('The sky'), 8000);
  seen.sky = label();
  ckScreenSince = Date.now() - 21 * 1000; turnScreens();
  seen.back = label();
  // The sun up: no sky in the turn, and one showing gives way to the map.
  ckShow('sky');
  await until(() => label().startsWith('The sky'), 8000);
  ckClock.sun.altitude = 10;
  seen.day = ckScreens();
  ckScreenSince = Date.now() - 21 * 1000; turnScreens();
  seen.sunrise = label();
  seen.away = performance.getEntriesByType('resource').map(e => e.name).filter(u => !u.startsWith(location.origin));
  resolve(JSON.stringify(seen));
})
"""

BUTTON = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => window.ckFitted && ckClock, 15000);
  const bar = document.getElementById('ck-ctl'), hold = document.getElementById('ck-hold');
  const canvas = document.getElementById('ck-canvas');
  // The real moon and sun may be anywhere: declared, so all three are there.
  ckClock.moon_view.show = 'up';
  ckClock.sun.altitude = -20;
  ckBar.key = null; ckBar();
  const names = () => [...bar.querySelectorAll('.ck-names button')]
    .map(b => b.textContent + (b.getAttribute('aria-pressed') === 'true' ? '*' : ''));
  const seen = {bar: !bar.hidden, hint: document.getElementById('ck-hint').hidden, names: names()};
  document.body.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}));
  await nap(600);
  seen.stayed = location.pathname;
  bar.querySelector('[data-go="1"]').click();
  seen.next = [ckScreen, ckHeld, hold.textContent, names()];
  ckScreenSince = Date.now() - 120 * 1000; turnScreens();
  seen.held = ckScreen;
  hold.click();
  seen.resumed = [ckHeld, hold.textContent];
  turnScreens();
  seen.whole = ckScreen;
  ckScreenSince = Date.now() - 21 * 1000; turnScreens();
  seen.turned = ckScreen;
  const at = (type, x) => canvas.dispatchEvent(new PointerEvent(type, {bubbles: true, clientX: x, clientY: 200}));
  at('pointerdown', 600); at('pointerup', 450);
  seen.swiped = [ckScreen, ckHeld];
  at('pointerdown', 450); at('pointerup', 600);
  seen.back = ckScreen;
  document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true}));
  seen.right = ckScreen;
  document.body.dispatchEvent(new KeyboardEvent('keydown', {key: ' ', bubbles: true}));
  seen.space = ckHeld;
  bar.querySelector('[data-screen="sky"]').click();
  seen.named = [ckScreen, ckHeld];
  ckClock.sun.altitude = 10;
  turnScreens();
  seen.sunrise = [ckScreen, ckHeld];
  resolve(JSON.stringify(seen));
})
"""

# Return and Escape, in a frame that was somewhere first, so there is a page
# before to go back to. (No ?over: a page of its own, as the button opens it.)
RETURN = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  const f = document.createElement('iframe');
  f.style.cssText = 'width:1200px;height:700px';
  document.body.appendChild(f);
  const where = () => { try { return f.contentWindow.location.pathname; } catch (e) { return ''; } };
  const seen = {};
  for (const how of ['return', 'escape']) {
    f.src = '/api/ping';
    await until(() => where() === '/api/ping', 8000);
    f.contentWindow.location.href = '/clock';
    await until(() => where() === '/clock' && f.contentWindow.ckBeaconsAt, 15000);
    if (how === 'return') f.contentDocument.getElementById('ck-return').click();
    else f.contentDocument.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
    await until(() => where() === '/api/ping', 8000);
    seen[how] = where();
  }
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

        # The band's reach is a screen in the turn too, held in
        # test_clock_reach; off here, so the turn is the moon's and the sky's.
        post({"location": {"lat": 46.6, "lon": -94.31, "short": "Pequot Lakes", "grid": "EN26"},
              "clock_reach": False})
        got = json.loads(_browser.evaluate(base + "/clock", TURN, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("with a QTH, the map, the moon and the sky take turns", got.get("screens"), ["map", "moon", "sky"])
        check("  the map first", (got.get("first") or "").startswith("The world"), True)
        check("  then the moon, drawn and named", (got.get("moon") or "").startswith("The moon"), True)
        check("  its face from the unit's own picture", got.get("picture"), 480)
        check("  then the sky", (got.get("sky") or "").startswith("The sky"), True)
        check("  then the map again", (got.get("back") or "").startswith("The world"), True)
        check("with the sun up, the sky has no turn", got.get("day"), ["map", "moon"])
        check("  and a sky showing at sunrise gives way to the map", (got.get("sunrise") or "").startswith("The world"), True)
        check("  and nothing asked of anywhere but the unit", got.get("away"), [])

        got = json.loads(_browser.evaluate(base + "/clock", BUTTON, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("by the button: the bar on the map, the screens named, the map lit, no touch-to-leave hint",
              (got.get("bar"), got.get("names"), got.get("hint")), (True, ["Map*", "Moon", "Sky"], True))
        check("  a touch on the clock stays", got.get("stayed"), "/clock")
        check("  the arrow steps to the moon and holds it", got.get("next"), ["moon", True, "Resume", ["Map", "Moon*", "Sky"]])
        check("  held, it stays past its time", got.get("held"), "moon")
        check("  Resume lets go", got.get("resumed"), [False, "Hold"])
        check("  and gives it its whole time", got.get("whole"), "moon")
        check("  then the turn goes on", got.get("turned"), "sky")
        check("  a swipe right to left steps on, held", got.get("swiped"), ["map", True])
        check("  and left to right steps back", got.get("back"), "sky")
        check("  the right arrow key steps on", got.get("right"), "map")
        check("  the space bar lets go", got.get("space"), False)
        check("  a name shows that screen, held", got.get("named"), ["sky", True])
        check("  the sun up on a held sky: the map, and the hold ends", got.get("sunrise"), ["map", False])
        got = json.loads(_browser.evaluate(base + "/clock", RETURN, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("  Return goes back to the page before", got.get("return"), "/api/ping")
        check("  and so does Escape", got.get("escape"), "/api/ping")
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
