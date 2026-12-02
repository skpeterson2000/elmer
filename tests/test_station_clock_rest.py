#!/usr/bin/env python3
"""The station clock comes up by itself after a quiet spell, on the unit's own
screen, over the pages it may cover - and never anywhere else.

    python3 tests/test_station_clock_rest.py

What is being proved, and why:

- Every page is put somewhere. A page the clock may cover is named in
  shackclock.COVERS, one it must not in NEVER; a page in neither is left
  alone, but the test fails until it is named, so a new page cannot slip
  under the clock by being forgotten. The ones where stillness is the work -
  the exam, a drill, the net, a party table, CW, the log, a book - are NEVER.
- The page carries its quiet spell (body data-rest) only on the unit's own
  screen (kiosk, a loopback request), only over a page it may cover, and
  only while the setting is not off. A phone or a laptop on the network gets
  none.
- The setting takes the form's choices and refuses anything else.
- /api/clock/rest says whether the unit is busy elsewhere, and asking is not
  itself activity.
- In a real browser: after the spell the clock covers the page in a frame;
  a touch on it takes it away and the page is exactly as it was - its own
  state and a half-typed box still there, no reload. On the mock exam it
  never comes by itself, but the clocks in the bar open it by hand. Either
  way it is a screen saver: no Return bar on it (that is the Station clock
  button's page, test_clock_screens), and a touch takes it away. On a
  phone the clocks flip to local time as they always have. A unit busy
  elsewhere is not covered.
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
LOCAL = {"REMOTE_ADDR": "127.0.0.1"}
AWAY = {"REMOTE_ADDR": "192.168.1.40"}
POOL = "tech2026"


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


# Routes that answer with a file or a picture, not a page anybody sits at.
FILES = re.compile(r"\.(svg|png|pdf|ico)$|^/(figure|guide/shot|report|papers/file|papers/page|library/cover|"
                   r"library/page|library/book|awards)/")


def every_page_named():
    from elmer import shackclock
    from elmer.app import app
    print("\n-- every page is put somewhere --")
    pages = sorted({r.rule for r in app.url_map.iter_rules()
                    if "GET" in r.methods and not r.rule.startswith(("/api", "/static")) and not FILES.search(r.rule)})
    sample = lambda rule: re.sub(r"<[^>]+>", "x", rule)
    loose = [p for p in pages if not (shackclock.named(sample(p), shackclock.COVERS)
                                      or shackclock.named(sample(p), shackclock.NEVER))]
    check("no page is in neither list", loose, [])
    for path in ("/exam/x", "/study/x", "/net", "/net/board", "/board", "/party", "/party/x", "/j/x", "/lounge",
                 "/cw", "/logbook", "/library/read/x"):
        check("  never by itself over " + path, shackclock.may_cover(path), False)
    for path in ("/", "/propagation", "/bandplan", "/lab", "/tools", "/library", "/prints/x"):
        check("  may cover " + path, shackclock.may_cover(path), True)


def the_page_flag():
    from elmer import app as appmod, db
    print("\n-- the page carries its quiet spell only where it should --")
    client = appmod.app.test_client()
    flag = lambda path, env=LOCAL: (re.search(r'data-rest="([^"]+)"', client.get(path, environ_base=env)
                                              .get_data(as_text=True)) or [None, None])[1]
    check("not a kiosk: no spell", flag("/propagation"), None)
    appmod.app.config["KIOSK"], appmod.app.config["KIOSK_TOKEN"] = True, "test-token"
    try:
        check("the unit's own screen, the Propagation page: ten minutes", flag("/propagation"), "10.0")
        check("  the dashboard too", flag("/"), "10.0")
        check("  but not the mock exam", flag("/exam/" + POOL), None)
        check("  nor CW", flag("/cw"), None)
        check("a laptop on the network: none", flag("/propagation", AWAY), None)
        r = client.post("/api/settings", json={"rest_minutes": 15}, environ_base=LOCAL)
        check("the setting takes a choice", (r.status_code, flag("/propagation")), (200, "15.0"))
        r = client.post("/api/settings", json={"rest_minutes": 0}, environ_base=LOCAL)
        check("  off is off", (r.status_code, flag("/propagation")), (200, None))
        check("  and refuses seven", client.post("/api/settings", json={"rest_minutes": 7},
                                                 environ_base=LOCAL).status_code, 400)
        check("  and words", client.post("/api/settings", json={"rest_minutes": "soon"},
                                         environ_base=LOCAL).status_code, 400)
        check("the form offers it", 'id="setup-rest"' in client.get("/propagation", environ_base=LOCAL)
              .get_data(as_text=True), True)
    finally:
        appmod.app.config["KIOSK"], appmod.app.config["KIOSK_TOKEN"] = False, None
    conn = db.connect()
    settings = db.get_profile(conn)["settings"]
    settings.pop("rest_minutes", None)
    db.save_settings(conn, settings)


def the_busy_question():
    from elmer import activity, app as appmod
    print("\n-- is the unit busy elsewhere --")
    client = appmod.app.test_client()
    check("idle: not busy", client.get("/api/clock/rest").get_json(), {"busy": None})
    check("  and asking is not activity", activity.busy(fresh=True), None)
    activity.touch("air")
    check("a CW contact on the air: busy", client.get("/api/clock/rest").get_json()["busy"] is not None, True)


SERVE = (
    "import sys; sys.path.insert(0, %r)\n"
    "from elmer import app as appmod, places, propagation, activity\n"
    "propagation.snapshot = lambda *a, **k: {'ok': False, 'error': 'offline in the test'}\n"
    "places.refresh_in_background = lambda *a, **k: None\n"
    "appmod._prefetch_regional = lambda place: None\n"
    "appmod.app.config['KIOSK'], appmod.app.config['KIOSK_TOKEN'] = True, 'test-token'\n"
    "if %%r: activity.busy = lambda *a, **k: 'a game at the table'\n"
    "appmod.app.run(host='127.0.0.1', port=%%d, threaded=True, use_reloader=False)" % str(ROOT))

COVERED = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  window.__mark = 'still here';
  const box = document.getElementById('q-place'); if (box) box.value = 'half typed';
  window.scrollTo(0, 240);
  const scrolled = window.scrollY;
  const rest = document.body.dataset.rest || '';
  const came = !!(await until(() => document.getElementById('station-clock'), 9000));
  const frame = document.getElementById('station-clock');
  let loaded = false, gone = false, barHidden = null, toolbar = null;
  if (frame) {
    // Loaded means clock.js has run, not that its markup is there: the clock's
    // element is in the HTML before the script that listens for the touch,
    // and on a slow runner a touch in that gap went unheard. The script runs
    // in one go, so once its first global is set its listeners are attached.
    loaded = !!(await until(() => frame.contentWindow && frame.contentWindow.ckBeaconsAt, 8000));
    barHidden = getComputedStyle(document.documentElement).overflow === 'hidden';
    toolbar = !frame.contentDocument.getElementById('ck-ctl').hidden;
    frame.contentDocument.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}));
    gone = !!(await until(() => !document.getElementById('station-clock'), 4000));
  }
  resolve(JSON.stringify({rest: rest, came: came, loaded: loaded, gone: gone, mark: window.__mark,
                          box: box ? box.value : null, path: location.pathname, bar_hidden: barHidden, toolbar: toolbar,
                          bar_back: getComputedStyle(document.documentElement).overflow !== 'hidden',
                          scroll_kept: scrolled > 0 && window.scrollY === scrolled}));
})
"""

STAYS = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  await nap(6000);
  const came = !!document.getElementById('station-clock');
  document.getElementById('clocks').click();
  await nap(400);
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  const frame = document.getElementById('station-clock');
  let toolbar = null, gone = null;
  if (frame && await until(() => frame.contentWindow && frame.contentWindow.ckBeaconsAt, 8000)) {
    toolbar = !frame.contentDocument.getElementById('ck-ctl').hidden;
    frame.contentDocument.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}));
    gone = !!(await until(() => !document.getElementById('station-clock'), 4000));
  }
  resolve(JSON.stringify({rest: document.body.dataset.rest || '', came: came, asked: !!frame,
                          toolbar: toolbar, gone: gone,
                          local: document.getElementById('clocks').classList.contains('show-local')}));
})
"""


def in_a_browser():
    from elmer import db
    print("\n-- in a real browser --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    # Three seconds rather than ten minutes: a fraction no form offers, so
    # the test can see it happen.
    conn = db.connect()
    settings = db.get_profile(conn)["settings"]
    settings["rest_minutes"] = 0.05
    db.save_settings(conn, settings)

    def serve(busy):
        port = _browser._free_port()
        proc = subprocess.Popen([sys.executable, "-c", SERVE % (busy, port)], env=dict(os.environ),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        return proc, f"http://127.0.0.1:{port}"

    proc, base = serve(False)
    try:
        run = lambda path, js, w=1300: json.loads(_browser.evaluate(base + path, js, width=w, height=900, settle=0.5,
                                                                    cookies={"elmer_user": "1"}) or "{}")
        got = run("/propagation", COVERED)
        check("the Propagation page carries the spell", got.get("rest"), "0.05")
        check("  the clock comes up over it", (got.get("came"), got.get("loaded")), (True, True))
        check("  a screen saver: no Return bar on it", got.get("toolbar"), False)
        check("  a touch takes it away", got.get("gone"), True)
        check("  and the page is as it was - its state, the half-typed box, no reload",
              (got.get("mark"), got.get("box"), got.get("path")), ("still here", "half typed", "/propagation"))
        check("  the page's scrollbar is hidden under the clock, and back after",
              (got.get("bar_hidden"), got.get("bar_back")), (True, True))
        check("  and it is scrolled where it was", got.get("scroll_kept"), True)
        got = run("/exam/" + POOL, STAYS)
        check("the mock exam carries no spell, and is never covered by itself",
              (got.get("rest"), got.get("came")), ("", False))
        check("  but the clocks in the bar open it by hand", got.get("asked"), True)
        check("  as a screen saver too: no Return bar, and a touch takes it away",
              (got.get("toolbar"), got.get("gone")), (False, True))
        # The exam page, which never gets the clock by itself, so the tap is
        # the only thing that could bring it.
        got = run("/exam/" + POOL, STAYS, w=420)
        check("on a phone the clocks flip to local time, as before", (got.get("asked"), got.get("local")),
              (False, True))
    finally:
        proc.terminate()
        proc.wait(timeout=10)
    proc, base = serve(True)
    try:
        got = json.loads(_browser.evaluate(base + "/propagation", STAYS, width=1300, height=900, settle=0.5,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("a unit busy with a game elsewhere is not covered", got.get("came"), False)
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def main():
    every_page_named()
    the_page_flag()
    the_busy_question()
    in_a_browser()
    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
