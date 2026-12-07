#!/usr/bin/env python3
"""The station clock: the shack at a glance, on whatever screen it is on.

    python3 tests/test_station_clock.py

What is being proved, and why:

- The NCDXF/IARU beacons are where NCDXF's own table puts them. The table
  (ncdxf.org/beacon) gives each beacon's first slot on each band within the
  hour; a handful of those are checked here, and the cycle repeating every
  three minutes. The page works the same schedule out in the browser every
  second, and it is checked against this one at the same instants.
- The log in a line counts this account's contacts in the current UTC day
  only - not yesterday's, not another account's - and names the last one.
- The spots are rated from here: the ones the sky carries first, best
  score first, with distance and bearing; with no QTH, nothing is rated
  and the freshest come first.
- /api/clock answers with no network (the sky is stubbed here, as it is
  the snapshot every page reads), and awards nothing: the Propagation
  page's medal is for somebody looking at the sky.
- The bands' first box is the word beside it. The outlook used to start at
  the top of the hour, so at 07:59 a unit showed 15 m "Excellent" over a red
  box from 07:00, before sunrise (Scott, 2026-12-06). Its first hour is now
  this minute, scored as the word is, and the next the next whole hour. The
  stubbed sky has the sun up whatever the hour the test runs at, so the old
  first box, worked out for the real sun at the top of the hour, would not
  have matched it.
- In a real browser at 800x480, 1280x720, 1920x1080 and 3840x2160, and
  on a tall 600x1024: nothing overflows; the parks pinned on the map are
  the ones the panel lists - its rows trimmed to fit, or the panel left out,
  and the pins follow - each a tree in its band's color, as on the reach map; the clocks and the map are always
  there; panels are left out whole and only from the lowest rank; the sky
  carries its age; the bands say what their strip is, and the forecast's
  score only once there is one, with its count; and the page asks nothing of
  anywhere but the unit.
- No panel is left out while the column beside the map has room for it: the
  log used to go missing under the map with the column beside it half empty.
- Local time large, when the operator asks: it trades sizes and places with
  UTC, keeps the seconds, and still fits the smallest and the tall screen.
- The line under the bands says whether the calibration still stands, by
  the guide's rules for when to run it - never run, a month no run
  measured, older than a third of a year, the station moved - and the
  forecast's live score only once there is one, with its count.
- Protect night vision: a screenshot of the page, read pixel by pixel, has
  no green or blue in it at all, and the band words still run brightest to
  darkest from Excellent to Closed, since brightness is all that is left.
- The moon for EME, when switched on: the panel is the EME page's own
  outlook, the sked windows are its own common window, a partner must be a
  grid square, and the footprint's edge drawn on the map is where the moon
  stands on the horizon - read back from the page and held to celestial.py.
- When the readings stop - the sky not renewed and its source not answering,
  as on a unit that lost its connection overnight - a strip across the top
  says since when, the sky panel says why rather than "a new one on its
  way", and the bands say which reading they come from. A current reading
  shows none of it. And when the unit itself stops answering the page, the
  strip says that instead.
"""
import json
import os
import subprocess
import tempfile
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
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


# The sky, canned - the clock is asked to show a reading, not to fetch one.
SNAP = {"ok": True, "sfi": 152, "sunspots": 121, "k_index": 2, "a_index": 7, "xray": "B6.2",
        "solar_wind": 412, "aurora": 3, "verdict": "A good sky.", "fetched": "2026-11-29T21:40:00+00:00",
        "muf": 24.0, "fof2": 7.2, "hmf2": 290, "elevation_used": 20.0, "elevation": 20.0,
        "muf_source": "modelled", "regime": "lit", "is_day": True, "bands": [], "vhf": {}}


# The band as spotlog writes it - the band plan's own name, "20 m". The first
# version of this test wrote "20m", the propagation model's spelling, and so
# never saw that the two did not match: on a real unit every spot went
# unrated and every band but 11 m was dimmed.
def spot(n, lat, lon, band="20 m", mhz=14.062, mode="CW"):
    return {"call": "K%dABC" % n, "ref": "US-%04d" % (100 + n), "name": "Park %d" % n, "lat": lat, "lon": lon,
            "mhz": mhz, "band": band, "mode": mode, "spotted": "2026-11-29T21:%02d:00Z" % n,
            "expires": None, "comment": ""}


SPOTS = [spot(i, 30 + i, -100 + 3 * i) for i in range(15)]


def beacons():
    from elmer import shackclock
    print("\n-- the NCDXF beacons, against NCDXF's table --")
    at = lambda h, m, s: shackclock.beacons_at(datetime(2026, 11, 29, h, m, s, tzinfo=timezone.utc))
    on = lambda got, khz: next(b["call"] for b in got if b["khz"] == khz)
    check("00:00:00 - 4U1UN starts the hour on 14.100", on(at(0, 0, 0), 14100), "4U1UN")
    check("  and CS3B is on 28.200 at the same moment", on(at(0, 0, 0), 28200), "CS3B")
    check("00:00:10 - VE8AT on 14.100, 4U1UN stepped up to 18.110",
          (on(at(0, 0, 10), 14100), on(at(0, 0, 10), 18110)), ("VE8AT", "4U1UN"))
    check("00:00:30 - 4U1UN on 24.930, YV5B on 28.200", (on(at(0, 0, 30), 24930), on(at(0, 0, 30), 28200)),
          ("4U1UN", "YV5B"))
    check("00:00:50 - VE8AT on 28.200", on(at(0, 0, 50), 28200), "VE8AT")
    check("00:02:20 - CS3B on 14.100", on(at(0, 2, 20), 14100), "CS3B")
    check("00:02:50 - YV5B, the last slot", on(at(0, 2, 50), 14100), "YV5B")
    check("the cycle starts again every three minutes, any hour", on(at(17, 3, 0), 14100), "4U1UN")
    check("  and no two beacons share a moment", len({b["call"] for b in at(9, 41, 27)}), 5)
    check("seconds left in the slot", at(0, 0, 3)[0]["left"], 7.0)
    check("the Hawaii beacon is KH6RS, as NCDXF lists it", on(at(0, 0, 30), 14100), "KH6RS")


def the_log():
    from elmer import db, logbook
    print("\n-- the log in a line --")
    conn = db.connect(user_id=1)
    now = datetime(2026, 11, 29, 21, 0, tzinfo=timezone.utc)
    stamp = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
    # Yesterday's, two of today's, and one of today's in another account.
    for c, when, user in (("W1AW", now - timedelta(days=1), 1), ("K9XYZ", now - timedelta(hours=3), 1),
                          ("N0CALL", now - timedelta(minutes=5), 1), ("KA1ZZZ", now, 2)):
        conn.execute("INSERT INTO qso (user_id, utc, call, band, mode, created) VALUES (?, ?, ?, '20m', 'CW', ?)",
                     (user, stamp(when), c, stamp(when)))
    conn.commit()
    got = logbook.glance(conn, now)
    check("today's contacts are this UTC day's, and this account's", got["today"], 2)
    check("  the last one named", (got["last"]["call"], got["last"]["band"], got["last"]["mode"]),
          ("N0CALL", "20m", "CW"))
    conn.user_id = 3                                   # an account with nothing in its log
    check("an account with nothing logged has no last contact", logbook.glance(conn, now), {"today": 0, "last": None,
                                                                                         "day": "2026-11-29"})


def the_spots():
    from elmer import shackclock, spotlog
    print("\n-- the spots, rated from here --")
    check("a spot's band is the band plan's name, as the feed gives it", spotlog._band(14062), "20 m")
    check("  and matches the model's either way", shackclock.band_key("20 m") == shackclock.band_key("20m"), True)
    near = spot(1, 46.0, -93.0)                       # a few dozen miles: inside 20 m's skip
    far = spot(2, 35.0, -80.0)                        # about 1,700 km: one hop
    got = shackclock.spots_from_here([near, far], 46.60, -94.31, SNAP)
    check("both rated", [r["rated"] for r in got], [True, True])
    check("the one the sky carries comes first", got[0]["call"], far["call"])
    check("  with a distance and a bearing", (got[0]["km"] > 1000, 90 < got[0]["bearing"] < 180), (True, True))
    check("  and the near one is inside the skip zone", (got[1]["works"], got[1]["label"]),
          (False, "Inside the skip zone"))
    plain = shackclock.spots_from_here([near, far], None, None, SNAP)
    check("with no QTH nothing is rated, and the freshest come first",
          ([r["rated"] for r in plain], plain[0]["call"]), ([False, False], far["call"]))
    check("a limit keeps the best", len(shackclock.spots_from_here(SPOTS, 46.6, -94.3, SNAP, limit=4)), 4)
    six = shackclock.spots_from_here([spot(3, 40.0, -90.0, band="6 m", mhz=50.313, mode="FT8")], 46.6, -94.3, SNAP)
    check("6 m is rated too", six[0]["rated"], True)

    print("\n-- the bands a class may use --")
    general = shackclock.permitted("General")
    check("a General may use every HF band", [b for b in ("160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m",
                                                           "12m", "10m") if b not in general], [])
    tech = shackclock.permitted("Technician")
    check("a Technician has 10 m and 80 m, not 20 m or 160 m",
          ("10m" in tech, "80m" in tech, "20m" in tech, "160m" in tech), (True, True, False, False))
    check("11 m, CB, is never dimmed", ("11m" in tech, "11m" in general), (True, True))
    check("no class on the record dims nothing", shackclock.permitted("none"), None)


def the_moon_for_eme():
    from elmer import celestial, geocode, shackclock
    print("\n-- the moon for EME --")
    when = datetime(2026, 11, 29, 21, 0, tzinfo=timezone.utc)
    got = shackclock.eme_view(46.60, -94.31, "fn31PR", when)
    want = celestial.eme_outlook(46.60, -94.31, when)
    keys = ("altitude", "azimuth", "declination", "loss_db", "sun_separation", "verdict", "reasons", "rise", "set")
    check("the panel is the EME page's own outlook", {k: got[k] for k in keys}, {k: want[k] for k in keys})
    check("  the moon's hour angle and declination, for the footprint",
          (got["gha"], got["dec"]), (round(celestial.moon_position(when)["gha"], 3),
                                     round(celestial.moon_position(when)["dec"], 3)))
    plat, plon = geocode.from_grid("FN31pr")
    spans = celestial.common_window(46.60, -94.31, plat, plon, start=when, hours=24)
    check("a partner's grid, kept in its usual cases", got["partner"]["grid"], "FN31pr")
    check("  the windows are the EME page's common window", got["partner"]["windows"],
          [[a.isoformat(timespec="minutes"), b.isoformat(timespec="minutes")] for a, b in spans])
    check("  and there is one in a day", len(spans) >= 1, True)
    check("not a grid square: no partner", "partner" in shackclock.eme_view(46.60, -94.31, "Boston", when), False)
    check("grid squares as the clock keeps them",
          [shackclock.partner_grid(g) for g in ("FN31", "fn31pr", " EN 36 ", "FN3", "ZZ99", "", None)],
          ["FN31", "FN31pr", "EN36", None, None, None, None])


def the_standing():
    from elmer import forecastlog as F
    print("\n-- whether the calibration still stands --")
    now = datetime(2026, 11, 30, tzinfo=timezone.utc)
    table = {"made": "2026-11-28T15:00:00+00:00", "lat": 46.6, "lon": -94.3,
             "months": {"11": {"_made": "2026-11-28T15:00:00+00:00"}, "10": {"_made": "2026-06-01T00:00:00+00:00"}}}
    state = lambda t, lat, lon, when=now: F.standing(t, lat, lon, when)["state"]  # noqa: E731
    check("never run: none", state(None, 46.6, -94.3), "none")
    check("this month from a run two days ago: current", state(table, 46.6, -94.3), "current")
    check("this month from a run four months and more ago: due",
          state(table, 46.6, -94.3, datetime(2026, 10, 15, tzinfo=timezone.utc)), "due")
    check("a month no run measured: month", state(table, 46.6, -94.3, datetime(2026, 12, 2, tzinfo=timezone.utc)),
          "month")
    check("the station 2,100 km from where it was run: moved", state(table, 27.8, -97.4), "moved")
    from elmer import app as appmod
    far = appmod._standing_here(table, 27.8, -97.4, {"units": "imperial"})
    check("  how far, in the operator's units, from the server", (far["km"], far["distance"]), (2108, 1310))
    check("  a table from before runs kept their place is never said to have moved",
          state({k: v for k, v in table.items() if k not in ("lat", "lon")}, 27.8, -97.4), "current")


def the_api():
    from elmer import app as appmod, game, propagation, spotlog
    print("\n-- /api/clock, with no network --")
    propagation.snapshot = lambda *a, **k: dict(SNAP)
    spotlog.live = lambda now=None: {"as_of": "2026-11-29T21:40:00Z", "stale": False, "spots": list(SPOTS)}
    awarded = []
    real_award = game.award
    game.award = lambda *a, **k: awarded.append(a) or real_award(*a, **k)
    client = appmod.app.test_client()
    client.post("/api/settings", json={"location": {"lat": 46.60, "lon": -94.31, "short": "Pequot Lakes",
                                                    "grid": "EN36"}, "units": "imperial"})
    o = client.get("/api/propagation/outlook").get_json()
    hf = [b for b in o["bands"] if b["hours"]]
    check("the outlook's first hour is the word beside it, band by band",
          [(b["band"], b["hours"][0]["score"]) for b in hf], [(b["band"], b["now"]["score"]) for b in hf])
    first = datetime.fromisoformat(hf[0]["hours"][0]["at"])
    check("  and it is this minute, not the top of the hour",
          abs((datetime.now(timezone.utc) - first).total_seconds()) < 120, True)
    after = datetime.fromisoformat(hf[0]["hours"][1]["at"])
    check("  and the next is the next whole hour",
          (after.minute, after.second, timedelta(0) < after - first <= timedelta(hours=1)), (0, 0, True))
    d = client.get("/api/clock").get_json()
    check("answers, located", (d["located"], d["qth"]), (True, "Pequot Lakes"))
    check("the sun's subpoint is within the tropics", -23.5 <= d["sun"]["lat"] <= 23.5, True)
    check("  sunrise and sunset from here", bool(d["sun"].get("rise") or d["sun"].get("up_all_day")
                                                  or d["sun"].get("down_all_day")), True)
    check("the moon's phase", "name" in d["moon"]["phase"], True)
    check("the sky is the snapshot's, with its age", (d["sky"]["sfi"], d["sky"]["fetched"]),
          (152, SNAP["fetched"]))
    check("the spots rated, twelve at most, with the count beside them",
          (len(d["spots"]["rows"]), d["spots"]["count"], d["spots"]["rows"][0]["rated"]), (12, 15, True))
    check("  distances in the operator's units", "distance" in d["spots"]["rows"][0], True)
    check("five beacons", len(d["beacons"]), 5)
    check("it awards nothing", awarded, [])
    game.award = real_award
    check("the page itself", client.get("/clock").status_code, 200)
    check("no moon for EME unless switched on", "eme" in d, False)
    check("the sked partner refuses a word", client.post("/api/settings", json={"clock_eme_partner": "Boston"})
          .status_code, 400)
    client.post("/api/settings", json={"clock_eme": True, "clock_eme_partner": "fn31pr"})
    d = client.get("/api/clock").get_json()
    check("switched on, the moon for EME", (d["eme"]["verdict"] in ("good", "fair", "poor", "down"),
                                            d["eme"]["partner"]["grid"]), (True, "FN31pr"))
    check("  the partner's distance in the operator's units", "distance" in d["eme"]["partner"], True)
    client.post("/api/settings", json={"clock_eme_partner": ""})
    check("  a blank grid clears the partner", "partner" in client.get("/api/clock").get_json()["eme"], False)
    client.post("/api/settings", json={"clock_eme": False})


SERVE = (
    "import sys; sys.path.insert(0, %r)\n"
    "from elmer import app as appmod, places, propagation, spotlog\n"
    # The sky is SNAP unless the test has written another into CK_SKY's file:
    # the stale-reading checks change it under a running server.
    "import json, os\n_SNAP = %r\n"
    "propagation.snapshot = lambda *a, **k: (json.load(open(os.environ['CK_SKY']))\n"
    "    if os.path.exists(os.environ.get('CK_SKY', '')) else dict(_SNAP))\n"
    "spotlog.live = lambda now=None: {'as_of': '2026-11-29T21:40:00Z', 'stale': False, 'spots': %r}\n"
    "places.refresh_in_background = lambda *a, **k: None\n"
    "appmod._prefetch_regional = lambda place: None\n"
    "appmod.app.run(host='127.0.0.1', port=%%d, threaded=True, use_reloader=False)" % (str(ROOT), SNAP, SPOTS))

PAGE = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => window.ckFitted && document.querySelector('#ck-bands .ck-band'), 15000);
  await nap(800);
  const over = ['ck-side', 'ck-under'].map(i => { const e = document.getElementById(i); return e.scrollHeight - e.clientHeight; });
  const box = el => { const r = el.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const inside = el => { const [l, t, r, b] = box(el); return l >= -1 && t >= -1 && r <= innerWidth + 1 && b <= innerHeight + 1; };
  const panels = [...document.querySelectorAll('.ck-p')].filter(p => !p.hidden);
  const moments = [[0, 0, 0], [0, 0, 30], [0, 2, 50], [13, 7, 41]].map(([h, m, s]) =>
    ckBeaconsAt(new Date(Date.UTC(2026, 10, 29, h, m, s))).map(b => b.call));
  resolve(JSON.stringify({
    fitted: window.ckFitted, over: over,
    all_inside: panels.every(inside) && inside(document.getElementById('ck-canvas')),
    utc: document.getElementById('ck-utc').textContent,
    local: document.getElementById('ck-local').textContent,
    sizes: ['ck-utc', 'ck-local'].map(i => parseFloat(getComputedStyle(document.getElementById(i)).fontSize)),
    local_left: (() => { const l = document.getElementById('ck-local').getBoundingClientRect(),
                               u = document.getElementById('ck-utc').getBoundingClientRect();
                         return l.right <= u.left || l.bottom <= u.top; })(),   // before it: to its left, or above
    head_inside: inside(document.getElementById('ck-head')),
    map: document.getElementById('ck-canvas').getBoundingClientRect().width,
    sky: (document.querySelector('#ck-sky .body') || {}).textContent || '',
    bands: (document.querySelector('#ck-bands .body') || {}).textContent || '',
    dimmed: [...document.querySelectorAll('#ck-bands .ck-band.not-yours .name')].map(e => e.textContent),
    rated: [...document.querySelectorAll('#ck-spots .ck-spot .how')].length,
    // The parks the panel shows, and the parks pinned on the map.
    listed: (() => { const s = document.getElementById('ck-spots');
                     return s.hidden ? [] : [...s.querySelectorAll('.ck-spot')].filter(r => !r.hidden)
                       .map(r => r.querySelector('b').textContent); })(),
    pins: typeof ckPins === 'undefined' ? null : ckPins.map(r => r.call),
    pin_color: (() => {
      if (typeof ckPins === 'undefined' || !ckPins.length) return null;
      ckShow('map');
      const p = ckPins[0], c = document.getElementById('ck-canvas'), k = c.width / parseFloat(c.style.width);
      // Where the clock puts the park: the map is centered on the QTH (ckX).
      const d = c.getContext('2d').getImageData(Math.round(ckX(parseFloat(c.style.width))(p.lon) * k),
                                                Math.round((90 - p.lat) / 180 * parseFloat(c.style.height) * k), 1, 1).data;
      return {band: p.band, rgb: [d[0], d[1], d[2]]}; })(),
    eme: (document.querySelector('#ck-eme .body') || {}).textContent || '',
    now: ckClock && ckClock.now,
    edge: typeof CK !== 'undefined' && CK.eme && window.ckFootprint ? [-150, -90, -30, 30, 90, 150].map(l => [l, ckFootprint(l)]) : null,
    // The first panel left out, and whether it would have fitted in the room
    // left in the column beside the map: it must not have.
    room: (() => { const side = document.getElementById('ck-side');
                   const used = [...side.children].filter(c => !c.hidden).reduce((h, c) => h + c.offsetHeight, 0);
                   const out = [...document.querySelectorAll('.ck-p')].filter(p => p.hidden && p.dataset.has)
                                 .sort((a, b) => a.dataset.rank - b.dataset.rank)[0];
                   if (!out) return null;
                   out.hidden = false; const need = out.offsetHeight; out.hidden = true;
                   return {left_out: out.id, fits: need + 8 < side.clientHeight - used}; })(),
    scored: (() => { if (typeof ckOutlook === 'undefined' || !ckOutlook) return '';
                     const o = JSON.parse(JSON.stringify(ckOutlook));
                     o.record = {skill: {by_lead: {'6': {n: 30, mae: 1.234}}}};
                     paintBands(o); const t = document.querySelector('#ck-bands .body').textContent;
                     paintBands(ckOutlook); return t; })(),
    calwords: typeof calibrationWords === 'function'
      ? [calibrationWords({state: 'due', made: '2026-06-01T12:00:00+00:00'}), calibrationWords({state: 'moved', km: 1000, distance: 621}),
         calibrationWords({state: 'month'}), calibrationWords({state: 'current', made: '2026-11-28T15:00:00+00:00'})] : [],
    away: performance.getEntriesByType('resource').map(e => e.name).filter(u => !u.startsWith(location.origin)),
    beacons: moments}));
})
"""

NIGHT = """
(() => {
  const lum = c => { const m = c.match(/\\d+(\\.\\d+)?/g).map(Number); return .2126 * m[0] + .7152 * m[1] + .0722 * m[2]; };
  const probe = q => { const e = document.createElement('span'); e.className = 'ck-band ' + q;
                       const w = document.createElement('span'); w.className = 'word'; w.textContent = 'x'; e.appendChild(w);
                       document.body.appendChild(e); const c = getComputedStyle(w).color; e.remove(); return lum(c); };
  return JSON.stringify({night: document.documentElement.classList.contains('night'),
                         ramp: ['q4', 'q3', 'q2', 'q1', 'q0'].map(probe)});
})()
"""

STALE = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => window.ckFitted && document.querySelector('#ck-bands .ck-band'), 15000);
  await nap(500);
  const el = document.getElementById('ck-stale');
  resolve(JSON.stringify({shown: !el.hidden, strip: el.textContent,
    sky: (document.querySelector('#ck-sky .body') || {}).textContent || '',
    bands: (document.querySelector('#ck-bands .body') || {}).textContent || '',
    over: ['ck-side', 'ck-under'].map(i => { const e = document.getElementById(i); return e.scrollHeight - e.clientHeight; })}));
})
"""

# The unit stops answering: the page's last answer put back two and a half
# minutes, and every fetch refused, then the clock asks again.
SILENT = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => window.ckFitted, 15000);
  ckAnswered = Date.now() - 200 * 1000;
  window.fetch = () => Promise.reject(new Error('the unit has gone'));
  await loadClock();
  const el = document.getElementById('ck-stale');
  resolve(JSON.stringify({shown: !el.hidden, strip: el.textContent}));
})
"""

# The log left the clock for the alerts (2026-12-06), which need the
# pictures from outside, off here.
RANK = ["ck-bands", "ck-sky", "ck-sun", "ck-spots", "ck-beacons"]
RANK_EME = ["ck-bands", "ck-sky", "ck-eme", "ck-sun", "ck-spots", "ck-beacons"]


def in_a_browser():
    from elmer import celestial, shackclock
    print("\n-- in a real browser, on five screens --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    port = _browser._free_port()
    sky_file = Path(tempfile.mkdtemp()) / "sky.json"
    server = subprocess.Popen([sys.executable, "-c", SERVE % port], env=dict(os.environ, CK_SKY=str(sky_file)),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/ping", timeout=1)
                break
            except OSError:
                time.sleep(0.2)

        def post(path, body):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
            urllib.request.urlopen(req, timeout=10).read()

        # The layout as it stands: the order of the clocks is read off the
        # screen, and in an odd hour the burn-in mirror turns it round
        # (tests/test_clock_burnin.py proves the mirror).
        post("/api/settings", {"location": {"lat": 46.60, "lon": -94.31, "short": "Pequot Lakes", "grid": "EN36"},
                               "units": "imperial", "clock_shift": False})
        post("/api/logbook/qso", {"call": "W1AW", "band": "20m", "mode": "CW"})
        post("/api/settings", {"license_class": "General"})
        want_beacons = [[b["call"] for b in shackclock.beacons_at(datetime(2026, 11, 29, h, m, s, tzinfo=timezone.utc))]
                        for h, m, s in ((0, 0, 0), (0, 0, 30), (0, 2, 50), (13, 7, 41))]
        for w, h in ((800, 480), (1280, 720), (1920, 1080), (3840, 2160), (600, 1024)):
            got = json.loads(_browser.evaluate(base + "/clock", PAGE, width=w, height=h, settle=1.0,
                                               cookies={"elmer_user": "1"}) or "{}")
            name = "%dx%d" % (w, h)
            fitted = got.get("fitted") or []
            check(name + ": nothing overflows", got.get("over"), [0, 0])
            check(name + ":   every panel and the map inside the screen", got.get("all_inside"), True)
            check(name + ":   the clock is running", len(got.get("utc", "")) == 8 and got["utc"][2] == ":", True)
            check(name + ":   the map is there", (got.get("map") or 0) > 200, True)
            check(name + ":   the bands and the sky always shown", fitted[:2], RANK[:2])
            check(name + ":   left out whole, and only from the lowest rank", fitted, RANK[:len(fitted)])
            check(name + ":   the sky carries its age", "read " in got.get("sky", ""), True)
            check(name + ":   the bands say what the strip is, and nothing of a record not yet made",
                  ("Now and the next six hours" in got.get("bands", ""), "Not yet enough" in got.get("bands", "")),
                  (True, False))
            check(name + ":   nothing asked of anywhere but the unit", got.get("away"), [])
            check(name + ":   the parks on the map are the ones the panel shows (%d)" % len(got.get("listed") or []),
                  got.get("pins"), got.get("listed"))
            room = got.get("room")
            check(name + ":   no panel left out while the column beside the map has room for it",
                  bool(room and room.get("fits") and w > h), False)
            if w == 1920:
                check("a unit never calibrated says so, and where to do it",
                      "Not calibrated for this place yet: Calibrate my forecast, on the Propagation page."
                      in got.get("bands", ""), True)
                words = got.get("calwords") or ["", "", "", ""]
                check("  one due says from when, and what would bring it up to date",
                      ("Jun 1, 2026" in words[0], "a quarter run" in words[0]), (True, True))
                check("  one fitted elsewhere says how far, in the operator's units", "about 621 mi from here" in words[1],
                      True)
                check("  a month never measured says so", "This month is not calibrated yet" in words[2], True)
                check("  and a current one says so quietly", words[3], "Calibrated for here: this month from a run on "
                      "Nov 28, 2026.")
                check("once there is a record, the score is said with its count",
                      "off by 1.2 MHz on average here (30 readings)" in got.get("scored", ""), True)
                check("the page's beacons are the server's, at the same instants", got.get("beacons"), want_beacons)
                check("on a full HD screen, all five panels", fitted, RANK)
                check("a General's bands are none of them dimmed", got.get("dimmed"), [])
                check("the parks on show are rated, each with its word", (got.get("rated") or 0) >= 3, True)
                from elmer import palette
                pin = got.get("pin_color") or {}
                want = palette.band_color(pin.get("band") or "") or "#000000"
                want = [int(want[i:i + 2], 16) for i in (1, 3, 5)]
                check("  and each a tree on the map in its band's color, as on the reach map (%s, %s)"
                      % (pin.get("band"), pin.get("rgb")),
                      all(abs(a - b) <= 12 for a, b in zip(pin.get("rgb") or [0, 0, 0], want)), True)
        post("/api/settings", {"license_class": "Technician"})
        got = json.loads(_browser.evaluate(base + "/clock", PAGE, width=1920, height=1080, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        dimmed = got.get("dimmed") or []
        check("a Technician's: 20 m and 160 m dimmed, 10 m and 80 m not",
              ("20m" in dimmed, "160m" in dimmed, "10m" in dimmed, "80m" in dimmed), (True, True, False, False))
        sizes = got.get("sizes") or [0, 0]
        check("UTC is the large clock, with its seconds, unless asked", (sizes[0] > sizes[1], got.get("local_left")),
              (True, False))

        # Local time large: the two trade sizes and places, the large one
        # keeps the seconds, and a 12-hour time still fits the smallest screen.
        post("/api/settings", {"clock_local_first": True})
        for w, h in ((800, 480), (1920, 1080), (600, 1024)):
            got = json.loads(_browser.evaluate(base + "/clock", PAGE, width=w, height=h, settle=1.0,
                                               cookies={"elmer_user": "1"}) or "{}")
            name = "local time large, %dx%d" % (w, h)
            sizes = got.get("sizes") or [0, 0]
            check(name + ": local is the large clock, and first", (sizes[1] > sizes[0], got.get("local_left")),
                  (True, True))
            check(name + ":   with its seconds, and UTC to the minute",
                  (got.get("local", "").count(":"), len(got.get("utc", ""))), (2, 5))
            check(name + ":   the clocks inside the screen", got.get("head_inside"), True)
            check(name + ":   nothing overflows", got.get("over"), [0, 0])
        # Protect night vision: the screen itself, read back pixel by pixel,
        # has no green or blue anywhere in it - the type, the panels, the map
        # and its glyphs alike - and the bands' brightness runs in their order.
        from PIL import Image
        day_fitted = json.loads(_browser.evaluate(base + "/clock", PAGE, width=1280, height=720, settle=1.0,
                                                  cookies={"elmer_user": "1"}) or "{}").get("fitted")
        post("/api/settings", {"clock_night": True})
        shot = Path(tempfile.mkdtemp()) / "night.png"
        got = json.loads(_browser.evaluate(base + "/clock", NIGHT, width=1280, height=720, settle=2.0,
                                           cookies={"elmer_user": "1"}, out=str(shot)) or "{}")
        img = Image.open(shot).convert("RGB")
        laid = json.loads(_browser.evaluate(base + "/clock", PAGE, width=1280, height=720, settle=1.0,
                                            cookies={"elmer_user": "1"}) or "{}")
        check("night vision: laid out as by day - the map, the same panels, nothing overflowing",
              ((laid.get("map") or 0) > 200, laid.get("fitted"), laid.get("over")), (True, day_fitted, [0, 0]))
        reds = [px for px in img.getdata()]
        check("  not a trace of green or blue on the screen",
              max(max(g, b) for _, g, b in reds), 0)
        check("  and it is not blank: the type and the map are there in red",
              (max(r for r, _, _ in reds) > 200, len({r for r, _, _ in reds}) > 50), (True, True))
        check("  the band words run brightest to darkest, Excellent to Closed", got.get("ramp"),
              sorted(got.get("ramp") or [], reverse=True))
        check("  the switch is the operator's", got.get("night"), True)
        post("/api/settings", {"clock_night": False, "clock_local_first": False, "clock24": True})
        got = json.loads(_browser.evaluate(base + "/clock", NIGHT, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("  and off, it is off", got.get("night"), False)

        # The moon for EME: ranked third, under the sky; a partner in it.
        post("/api/settings", {"clock_eme": True, "clock_eme_partner": "FN31pr"})
        for w, h in ((800, 480), (1920, 1080), (600, 1024)):
            got = json.loads(_browser.evaluate(base + "/clock", PAGE, width=w, height=h, settle=1.0,
                                               cookies={"elmer_user": "1"}) or "{}")
            name = "EME, %dx%d" % (w, h)
            fitted = got.get("fitted") or []
            check(name + ": left out whole, and only from the lowest rank", fitted, RANK_EME[:len(fitted)])
            check(name + ":   nothing overflows", got.get("over"), [0, 0])
            if w == 1920:
                check(name + ":   the moon's panel is shown, with the sked",
                      ("ck-eme" in fitted, "Sked, FN31pr" in got.get("eme", ""), "Path loss" in got.get("eme", "")),
                      (True, True, True))
                now = datetime.fromisoformat(got["now"])
                edge = got.get("edge") or []
                check(name + ":   the footprint's edge is where the moon is on the horizon",
                      (len(edge), max(abs(celestial.moon_altitude_azimuth(lat, lon, now)[0]) for lon, lat in edge)
                       < 0.1 if edge else None), (6, True))
        post("/api/settings", {"clock_eme": False})

        # The readings stop: the sky not renewed overnight and its source not
        # answering. A strip across the top says so; the sky panel says why
        # it is old; the bands say which reading they are worked out from.
        now = datetime.now(timezone.utc)
        sky_file.write_text(json.dumps(dict(SNAP, stale=True, age_minutes=912, refreshing=False,
                                            failing_since=(now - timedelta(hours=15)).isoformat(),
                                            tried=(now - timedelta(minutes=3)).isoformat())), encoding="utf-8")
        got = json.loads(_browser.evaluate(base + "/clock", STALE, width=1280, height=720, settle=1.5,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("the readings stopped: a strip says so, from when",
              (got.get("shown"), "No new readings since" in got.get("strip", "")), (True, True))
        check("  and that the source has not answered, and when it last tried",
              ("has not answered since" in got.get("strip", ""), "last tried" in got.get("strip", "")), (True, True))
        check("  the sky panel says why it is old, not that a new one is coming",
              ("has not answered since" in got.get("sky", ""), "on its way" in got.get("sky", "")), (True, False))
        check("  the bands say which reading they come from", "From the sky as read" in got.get("bands", ""), True)
        check("  and nothing overflows for it", got.get("over"), [0, 0])
        sky_file.unlink()
        got = json.loads(_browser.evaluate(base + "/clock", STALE, width=1280, height=720, settle=1.5,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("a current reading: no strip, and the bands say nothing of it",
              (got.get("shown"), "From the sky as read" in got.get("bands", "")), (False, False))
        got = json.loads(_browser.evaluate(base + "/clock", SILENT, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("the unit stops answering the page: the strip says since when",
              (got.get("shown"), "The unit has not answered since" in got.get("strip", "")), (True, True))
        got = json.loads(_browser.evaluate(base + "/clock", PAGE, width=1920, height=1080, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("off again, UTC is large and local in 24-hour to the minute",
              (len(got.get("utc", "")), len(got.get("local", "")), "M" in got.get("local", "")), (8, 5, False))
    finally:
        server.terminate()
        server.wait(timeout=10)


def main():
    beacons()
    the_log()
    the_moon_for_eme()
    the_spots()
    the_standing()
    the_api()
    in_a_browser()
    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
