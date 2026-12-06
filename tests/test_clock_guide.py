#!/usr/bin/env python3
"""The Station clock page (/clock/guide): every part of the station clock,
a topic at a time, each with a picture of it, what it is for, its switches,
and the page in ELMER that goes deeper.

    python3 tests/test_clock_guide.py

What is being proved, and why:

- Scott, 2026-12-02: the clock's settings had become a list under the gear
  that meant little to somebody new to the hobby. They moved to a page that
  explains the clock part by part, each switch beside what it changes.
- The switches (shackclock.switches). Each screen that takes the map's
  place in turn has one of its own, where there was one for "the moon and
  the night sky in turn"; a unit that had turned that one off keeps every
  screen off, and the old switch, still taken, sets them all. The parks,
  the beacons and the log may each be left off, and come on.
- The page: a switch for every one of the clock's switches, checked as
  saved; every topic the clock opens is there; every picture it shows is a
  figure the unit serves; the list of what pictures from outside would ask.
- The gear keeps only when the clock comes up, and points to the page.
- In a real browser: a switch saves the moment it is changed and says so;
  a sked partner that is not a grid square is refused, and says why; the
  topics needing pictures from outside say so while they are off.
- On the clock: the parks, the beacons and the log left off are not shown,
  and no parks are marked on the map or counted beside the bands. Opened by
  the button, a tap on a panel opens its topic, About opens the screen's,
  and the page's Back returns to the clock, whose Return still goes back to
  where the clock was opened from.

Nothing here touches the network.
"""
import json
import os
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

SPOTS = [{"call": "K%dABC" % n, "ref": "US-%04d" % (100 + n), "name": "Park %d" % n, "lat": 40.0 + n,
          "lon": -90.0 + n, "mhz": None, "band": "20 m", "mode": "CW", "spotted": "2026-11-29T21:00:00Z",
          "expires": None, "comment": ""} for n in range(3)]


def the_switches():
    from elmer import shackclock
    print("\n-- the switches --")
    fresh = shackclock.switches({})
    check("as it comes: the screens in turn, the panels and the alerts' own sources on",
          [k for k in shackclock.TURN_SCREENS + shackclock.PANELS + shackclock.ALERT_SOURCES if not fresh[k]], [])
    check("  and the rest off", [k for k in shackclock.OFF_AS_IT_COMES if fresh[k]], [])
    quiet = shackclock.switches({"clock_cycle": False})
    check("the old single switch off: every screen in turn off",
          [k for k in shackclock.TURN_SCREENS if quiet[k]], [])
    check("  and the panels still on", [k for k in shackclock.PANELS if not quiet[k]], [])
    check("  a screen switched on since then is on",
          shackclock.switches({"clock_cycle": False, "clock_moon": True})["clock_moon"], True)


def the_page():
    from elmer import app as appmod, shackclock
    print("\n-- the page --")
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    page = client.get("/clock/guide").get_data(as_text=True)

    def box(key):
        m = re.search(r'<input type="checkbox" id="cg-%s" data-setting="%s"( checked)?>' % (key, key), page)
        return None if not m else bool(m.group(1))

    check("a switch for every one of the clock's",
          [k for k in shackclock.SWITCHES if box(k) is None], [])
    check("  each checked as it comes", {k: box(k) for k in shackclock.SWITCHES}, shackclock.switches({}))
    check("the weather radio, the sked partner and the quiet spell are there too",
          [i for i in ("cg-clock_nwr", "cg-clock_eme_partner", "cg-rest_minutes") if 'id="%s"' % i not in page], [])
    js = (ROOT / "elmer" / "static" / "clock.js").read_text(encoding="utf-8")
    topics = set()
    for name in ("SCREEN_TOPIC", "PANEL_TOPIC"):
        block = re.search(r"const %s = \{(.*?)\};" % name, js, re.S).group(1)
        topics |= set(re.findall(r":\s*'([a-z]+)'", block))
    check("every topic the clock opens is on the page",
          sorted(t for t in topics if 'id="topic-%s"' % t not in page), [])
    check("  and every link to a topic goes somewhere",
          sorted({t for t in re.findall(r'href="#topic-([a-z]+)"', page)} - set(re.findall(r'id="topic-([a-z]+)"', page))), [])
    pics = re.findall(r'src="/guide/shot/([a-z-]+\.png)"', page)
    check("a picture for every topic but the switch for outside", len(pics) >= 15, True)
    check("  each one a figure the unit serves",
          [p for p in pics if client.get("/guide/shot/" + p).status_code != 200], [])
    check("what pictures from outside would ask, listed with the switch",
          all(f["who"].split(",")[0] in page for f in shackclock.FETCHED), True)

    gear = client.get("/").get_data(as_text=True)
    check("the gear keeps when the clock comes up, and points here",
          ('id="setup-rest"' in gear, 'href="/clock/guide"' in gear), (True, True))
    check("  and none of the clock's other switches",
          [w for w in ("setup-local-first", "setup-clock-night", "setup-clock-fetch", "setup-clock-drap",
                       "setup-clock-band-spots", "setup-clock-cycle", "setup-clock-eme", "setup-eme-partner",
                       "setup-clock-nwr") if w in gear], [])

    print("\n-- saving --")
    for key in shackclock.TURN_SCREENS + shackclock.PANELS + shackclock.ALERT_SOURCES:
        client.post("/api/settings", json={key: False})
    page = client.get("/clock/guide").get_data(as_text=True)
    check("each screen, panel and alert source switched off, saved off",
          [k for k in shackclock.TURN_SCREENS + shackclock.PANELS + shackclock.ALERT_SOURCES if box(k)], [])
    clock = client.get("/clock").get_data(as_text=True)
    check("  and the clock is told",
          ('"panels": {"beacons": false, "parks": false}' in clock,
           '"screens": {"clouds": false, "moon": false, "quakes": false, "radar": false, "reach": false, "sky": false, "volcanoes": false}' in clock),
          (True, True))
    client.post("/api/settings", json={"clock_fetch": True})
    check("  the clouds off, with pictures from outside on: nothing asked for them",
          client.get("/api/clock/clouds").get_json(), {"on": False})
    client.post("/api/settings", json={"clock_fetch": False})
    for key in shackclock.TURN_SCREENS + shackclock.PANELS + shackclock.ALERT_SOURCES:
        client.post("/api/settings", json={key: True})


SERVE = (
    "import sys; sys.path.insert(0, %r)\n"
    "import _isolate\n"
    "from elmer import app as appmod, places, propagation, spotlog\n"
    "_isolate.nothing_outside()\n"
    "propagation.snapshot = lambda *a, **k: dict(%r)\n"
    "spotlog.live = lambda now=None: {'as_of': '2026-11-29T21:40:00Z', 'stale': False, 'spots': %r}\n"
    "places.refresh_in_background = lambda *a, **k: None\n"
    "appmod._prefetch_regional = lambda place: None\n"
    "appmod.app.run(host='127.0.0.1', port=%%d, threaded=True, use_reloader=False)")

ON_THE_PAGE = r"""
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  const out = {};
  const note = id => { const n = document.getElementById(id).closest('.cg-sets').querySelector('.cg-saved');
                       return n ? {text: n.textContent, bad: n.classList.contains('bad')} : null; };
  out.needs_at_first = [...document.querySelectorAll('.cg-needs')].filter(p => !p.hidden).length;
  document.getElementById('cg-clock_alert_tone').click();
  await until(() => (note('cg-clock_alert_tone') || {}).text, 5000);
  out.log = note('cg-clock_alert_tone');
  const partner = document.getElementById('cg-clock_eme_partner');
  partner.value = 'nowhere';
  partner.dispatchEvent(new Event('change'));
  await until(() => (note('cg-clock_eme_partner') || {}).text, 5000);
  out.partner = note('cg-clock_eme_partner');
  document.getElementById('cg-clock_fetch').click();
  await until(() => [...document.querySelectorAll('.cg-needs')].every(p => p.hidden), 5000);
  out.needs_after = [...document.querySelectorAll('.cg-needs')].filter(p => !p.hidden).length;
  document.getElementById('cg-clock_fetch').click();
  await nap(800);
  await until(() => document.getElementById('cg-clock_nwr').dataset.filled, 5000);
  out.nwr = {filled: !!document.getElementById('cg-clock_nwr').dataset.filled,
             options: document.getElementById('cg-clock_nwr').options.length};
  resolve(JSON.stringify(out));
})
"""

ON_THE_CLOCK = r"""
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => window.ckFitted && ckClock && document.querySelector('#ck-bands .ck-band'), 15000);
  await nap(1500);
  resolve(JSON.stringify({fitted: window.ckFitted, pins: ckPins.length,
                          pota: document.querySelectorAll('#ck-bands .ck-n.pota').length,
                          about: !!document.getElementById('ck-about')}));
})
"""

ROUND_TRIP = r"""
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  const f = document.createElement('iframe');
  f.style.cssText = 'width:1200px;height:700px';
  document.body.appendChild(f);
  const where = () => { try { return f.contentWindow.location.pathname + f.contentWindow.location.hash; } catch (e) { return ''; } };
  // Loaded as well as drawn: a page that navigates before its load is
  // complete, with no user gesture behind it - and a script's click is
  // none - replaces its own entry in the history (the HTML standard), so on
  // a slow runner the clock's entry was replaced by the guide's and Back
  // went past it to /api/ping. A person's tap is a gesture, and is not.
  const ready = () => where() === '/clock' && f.contentDocument.readyState === 'complete' &&
    f.contentWindow.ckFitted && f.contentDocument.querySelector('#ck-sky:not([hidden])');
  const seen = {};
  // Its waits add up past the browser's sixty seconds, so on a busy run a
  // slow step showed only as "the browser said nothing". It answers by
  // itself at fifty-five instead, saying which step it was waiting on.
  setTimeout(() => resolve(JSON.stringify(Object.assign(seen, {stalled: seen.step || 'the start'}))), 55000);
  f.src = '/api/ping';
  await until(() => where() === '/api/ping', 8000);
  seen.step = 'the clock opening';
  f.contentWindow.location.href = '/clock';
  await until(ready, 15000);
  seen.step = 'the sky panel tapped';
  f.contentDocument.querySelector('#ck-sky .body').click();
  await until(() => where().startsWith('/clock/guide'), 8000);
  seen.panel = where();
  // Once the page's own script is in: Back goes back in the history then.
  await until(() => f.contentDocument.readyState === 'complete' && f.contentDocument.getElementById('cg-back'), 8000);
  seen.step = 'Back on the guide';
  f.contentDocument.getElementById('cg-back').click();
  await until(ready, 15000);
  seen.back = where();
  f.contentWindow.ckHeld = true; f.contentWindow.ckShow('map');
  seen.step = 'About on the bar';
  f.contentDocument.getElementById('ck-about').click();
  await until(() => where().startsWith('/clock/guide'), 8000);
  seen.about = where();
  seen.step = 'back from About';
  f.contentWindow.history.back();
  await until(ready, 15000);
  seen.step = 'Return';
  f.contentDocument.getElementById('ck-return').click();
  await until(() => where() === '/api/ping', 8000);
  seen.returned = where();
  resolve(JSON.stringify(seen));
})
"""


def in_a_browser():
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

        def page(path):
            req = urllib.request.Request(base + path, headers={"Cookie": "elmer_user=1"})
            return urllib.request.urlopen(req, timeout=10).read().decode()

        post({"location": {"lat": 46.6, "lon": -94.3, "short": "Example", "grid": "EN26"}, "clock_band_spots": True})
        got = json.loads(_browser.evaluate(base + "/clock/guide", ON_THE_PAGE, width=1280, height=900, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("pictures from outside off: the topics that need them say so", got.get("needs_at_first"), 6)
        check("a switch changed: saved at once, and said", got.get("log"),
              {"text": "Saved. The clock follows it the next time it opens.", "bad": False})
        check("  and it is on on the unit",
              '<input type="checkbox" id="cg-clock_alert_tone" data-setting="clock_alert_tone" checked>' in page("/clock/guide"),
              True)
        check("a sked partner that is not a grid square: refused, and why", got.get("partner"),
              {"text": "the sked partner is a grid square, like FN31 or FN31pr", "bad": True})
        check("pictures from outside on: the notes go", got.get("needs_after"), 0)
        check("the weather radio transmitters near the QTH are listed",
              ((got.get("nwr") or {}).get("filled"), (got.get("nwr") or {}).get("options", 0) > 1), (True, True))

        got = json.loads(_browser.evaluate(base + "/clock", ON_THE_CLOCK, width=1280, height=900, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("the parks and the beacons are there, and the log has left the clock for the alerts",
              [p in (got.get("fitted") or []) for p in ("ck-spots", "ck-beacons", "ck-log")], [True, True, False])
        check("  the parks marked on the map and counted by the bands",
              (got.get("pins", 0) > 0, got.get("pota", 0) > 0), (True, True))
        post({"clock_parks": False, "clock_beacons": False})
        got = json.loads(_browser.evaluate(base + "/clock", ON_THE_CLOCK, width=1280, height=900, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("the parks and the beacons off: neither shown",
              [p in (got.get("fitted") or []) for p in ("ck-spots", "ck-beacons", "ck-log")], [False, False, False])
        check("  no parks on the map, and no parks box by the bands", (got.get("pins"), got.get("pota")), (0, 0))
        check("  and the bar has its About", got.get("about"), True)
        post({"clock_parks": True, "clock_beacons": True})

        got = json.loads(_browser.evaluate(base + "/api/ping", ROUND_TRIP, width=1280, height=900, settle=0.5,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("opened by the button, a tap on the sky panel opens its topic", got.get("panel"), "/clock/guide#topic-sky")
        check("  the page's Back comes to the clock again", got.get("back"), "/clock")
        check("  About on the map opens the map's topic", got.get("about"), "/clock/guide#topic-map")
        check("  and the clock's Return still goes to where it was opened from", got.get("returned"), "/api/ping")
        check("  with no step left waiting", got.get("stalled"), None)
    finally:
        server.terminate()
        server.wait(timeout=10)


def main():
    the_switches()
    the_page()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
