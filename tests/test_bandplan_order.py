#!/usr/bin/env python3
"""The Band Plan opens on what is wanted in the field, in that order.

    python3 tests/test_bandplan_order.py

The page used to open on its settings - the class picker, the regional
coordinator, the printed charts, the trip sheet - with a key to every kind
of activity under them, and the band only after that. It opens on the
class held and the coordinator for the QTH, so those are settings, looked
at once. What is held here:

  - the band buttons come first, then how the band is doing, then its bar,
    then the settings at the foot of the page;
  - the conditions panel does not stay on "reading" once the outlook has
    answered, even when it answers with nothing;
  - the key lists only the kinds of activity on the band showing, and the
    hatching only where there is some, named for the class being read.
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

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


DRIVE = r"""
(async () => {
  for (let i = 0; i < 60 && !(window.bpData || typeof bpData !== 'undefined' && bpData); i++)
    await new Promise(r => setTimeout(r, 250));
  for (let i = 0; i < 60 && /Reading the band conditions/.test(document.getElementById('bp-cond').textContent); i++)
    await new Promise(r => setTimeout(r, 250));
  const top = id => document.getElementById(id).getBoundingClientRect().top + window.scrollY;
  const legend = () => [...document.querySelectorAll('#bp-out .bp-legend .legend')].map(e => e.textContent);
  const kinds = () => new Set(bpData.bands.find(b => b.name === bpBand).activity.map(a => a.kind)).size;
  const out = {order: ['bp-bands', 'bp-cond', 'bp-out', 'bp-setup', 'bp-class'].map(top),
               cond: document.getElementById('bp-cond').textContent,
               oldLegend: !!document.getElementById('bp-legend')};
  const show = name => { bpBand = name; bpRender(); return {legend: legend(), kinds: kinds()}; };
  out.m20 = show('20 m');
  out.m60 = show('60 m');
  out.m2 = show('2 m');
  const sel = document.getElementById('bp-class');
  sel.value = 'Technician'; await bpLoad();
  out.tech20 = show('20 m');
  sel.value = 'Extra'; await bpLoad();
  out.extra20 = show('20 m');
  return JSON.stringify(out);
})()
"""


def main():
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        print("\nFAILED: this test needs chromium")
        return 1
    port = _browser._free_port()
    server = subprocess.Popen(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, %r)\nfrom elmer.app import app\n"
         "app.run(host='127.0.0.1', port=%d, threaded=True, use_reloader=False)" % (str(ROOT), port)],
        env=dict(os.environ), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(150):
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=1).close()
                break
            except Exception:
                time.sleep(0.2)
        else:
            raise SystemExit("the throwaway server never answered")
        req = urllib.request.Request("http://127.0.0.1:%d/api/settings" % port,
                                     json.dumps({"license_class": "General"}).encode(),
                                     {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).close()
        got = json.loads(_browser.evaluate("http://127.0.0.1:%d/bandplan#20m" % port, DRIVE,
                                           width=1280, height=900, settle=1.0))
    finally:
        server.terminate()

    print("\n-- the order --")
    check("bands, then conditions, then the bar, then the settings, the class among them",
          got["order"] == sorted(got["order"]) and len(set(got["order"])) == 5, True)
    check("  the key over every band is gone", got["oldLegend"], False)
    check("  the conditions are not left reading once the outlook has answered",
          "Reading the band conditions" in got["cond"], False)

    print("\n-- the key: what is on this band, and nothing else --")
    check("20 m: one entry a kind on the bar", len(got["m20"]["legend"]), got["m20"]["kinds"] + 1)
    check("  with the hatching, for the class held", got["m20"]["legend"][-1], "outside your privileges")
    check("  and no satellites or repeaters, which are not on 20 m",
          [w for w in got["m20"]["legend"] if w in ("Satellite", "Repeaters")], [])
    check("60 m: its one kind and the hatching", got["m60"]["legend"], ["Special use", "outside your privileges"])
    check("2 m for a General: no hatching, for there is nothing outside it",
          ("outside your privileges" in got["m2"]["legend"], len(got["m2"]["legend"]), "Repeaters" in got["m2"]["legend"]),
          (False, got["m2"]["kinds"], True))
    check("reading Technician on 20 m names the class being read", got["tech20"]["legend"][-1],
          "outside Technician privileges")
    check("reading Extra on 20 m: nothing hatched, so no hatching in the key",
          any("outside" in w for w in got["extra20"]["legend"]), False)

    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
