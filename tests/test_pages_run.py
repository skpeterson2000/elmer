#!/usr/bin/env python3
"""Every page's script actually runs, in a real browser.

    python3 tests/test_pages_run.py

Twice in one day a page's inline script died at parse time and the page ran
with no script at all: once from a stray "});" left by an edit, once from a
`let seats` declared beside an existing `function seats`. The first was
caught by a bracket-balance check; the second is not a bracket problem, and
nothing short of a JavaScript engine can say whether a script runs. So this
loads each page in the Chromium the kiosk already runs, on a throwaway ELMER
on a throwaway state directory, and asks it whether a function the script
defines exists. If the script died, it does not.

This test requires Chromium and fails - not skips - without it. A test that
skips when its tool is missing is a test that never runs on the machine
where it matters.
"""
import subprocess
import sys
import tempfile
import time
import os
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _isolate  # noqa: E402,F401  - before anything from elmer
import _browser  # noqa: E402

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}"
          + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


ROOT = Path(__file__).resolve().parents[1]
check("chromium is on this machine", bool(_browser.available()), True)
if not _browser.available():
    print("\nFAILED: this test needs chromium")
    sys.exit(1)

# A throwaway server, on the isolated state directory _isolate already set,
# on whatever port is free - a fixed one is still held by the last run's
# server for a moment after it is told to stop.
PORT = _browser._free_port()
server = subprocess.Popen(
    [sys.executable, "-c",
     "import sys; sys.path.insert(0, %r)\n"
     "from elmer.app import app\n"
     "app.run(host='127.0.0.1', port=%d, threaded=True, use_reloader=False)"
     % (str(ROOT), PORT)],
    env=dict(os.environ), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=1)
            break
        except Exception:
            time.sleep(0.2)
    else:
        raise SystemExit("the throwaway server never answered")

    # Each page, and a name its inline script defines. A dead script defines
    # nothing, so `typeof` says "undefined".
    PAGES = [
        ("/party", "tick"),
        ("/net", "tick"),
        ("/net/board", "tick"),
        ("/j/1", "tick"),
        ("/lab", "calcAnt"),
        ("/bandplan", "bpRender"),
        # The station log, where an activation is counted in the field.
        ("/logbook", "lbLoad"),
        ("/", "api"),
        # The drill loop, and the two scripts that hang off it: the run
        # ladder's painter and the sound switch. chime.js is loaded only
        # here, so a page that lost it would still drill and would silently
        # answer nothing when the operator pressed the speaker.
        ("/study/tech2026", "paintLadder"),
        ("/study/tech2026", "chimeControl"),
    ]
    print("\nevery page's script runs")
    # Waited for, not sampled: a Pi with something else running took longer
    # than a fixed settle to finish a page's scripts, and the test called a
    # slow load a dead script. Up to eight seconds, checked every fifth.
    for path, name in PAGES:
        got = _browser.evaluate(
            f"http://127.0.0.1:{PORT}{path}",
            "new Promise(r => { const t0 = Date.now(); const f = () => {"
            f" if (typeof {name} === 'function' || Date.now() - t0 > 8000) r(typeof {name});"
            " else setTimeout(f, 200); }; f(); })",
            settle=0.5, port=9341, cookies={'elmer_user': '1'})
        check(f"{path} defines {name}()", got, "function")

    # Every choice in the antenna selector, through the calculator. The
    # screwdriver was in the selector and the advice and nowhere else, and
    # died reading .shape of undefined the first time anybody picked it -
    # which the kiosk's log recorded twice before anyone read the log.
    print("\nevery antenna type calculates")
    # Waited for, like the loop above and for the same reason. A fixed second
    # and a half was enough on a quiet machine and not enough on one running
    # the rest of the suite, where the page had not finished evaluating its
    # script - so every antenna came back "antennaFields is not defined" and
    # the test reported twelve dead calculators rather than one slow load.
    got = _browser.evaluate(
        f"http://127.0.0.1:{PORT}/lab",
        "new Promise(r => { const t0 = Date.now(); const go = () => {"
        "  if (typeof antennaFields !== 'function' && Date.now() - t0 < 8000)"
        "    return setTimeout(go, 200);"
        "  const out = {}; const sel = document.getElementById('an-type');"
        "  for (const o of [...sel.options].map(o => o.value)) { sel.value = o;"
        "   try { antennaFields(o); calcAnt(); out[o] = 'ok'; }"
        "   catch (e) { out[o] = String(e).slice(0, 80); } }"
        "  r(JSON.stringify(out)); }; go(); })",
        settle=0.5, port=9341, cookies={'elmer_user': '1'})
    import json as _json
    results = _json.loads(got or "{}")
    check("the selector has its antennas", len(results) >= 12, True)
    for kind, verdict in sorted(results.items()):
        check(f"  {kind or '(suggest)'}", verdict, "ok")
finally:
    server.terminate()
    try:
        server.wait(timeout=5)
    except subprocess.TimeoutExpired:
        server.kill()

print("\n" + ("FAILED: " + ", ".join(FAILS) if FAILS else "all good"))
sys.exit(1 if FAILS else 0)
