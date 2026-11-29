#!/usr/bin/env python3
"""The rubber duck - a handheld's own antenna - is one of ELMER's antennas,
everywhere an antenna is chosen, and is told as what it is.

    python3 tests/test_rubber_duck.py

It was missing: the VNA bench, the Lab, the reach map and the printed
sheet knew loaded whips, collinears and rhombics, and not the antenna
nearly every new operator owns first. What is held here:

  - it is offered on the Lab, the VNA bench and the reach map, and the
    station antenna remembers it;
  - its advice is its own, vertical, with the measurement it rests on
    named (G4ILO, 2 m, 2011): about 3 dB under a quarter-wave whip for a
    good full-size duck, about 8 for a stubby; and it is called out of its
    range on HF;
  - on the VNA bench a duck made for 2 m holds under 2:1 across the band,
    one made for another band is not told to be cut, and either way the
    bench says a good match is not a good antenna;
  - its sheet prints, with a drawing and its own note;
  - the reach map charges its loss as power that never leaves the radio,
    and says so, where a quarter-wave vertical is charged nothing;
  - sent to the exposure bench, its measured gap is not used to shave the
    margin;
  - in a real browser the Lab draws and explains it, and the VNA bench,
    asked for a duck with 20 m in its box, opens on 2 m and reads it.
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
# The sky, canned: the map is asked about the antenna, not today's ionosphere.
SNAP = {"sfi": 120.0, "k_index": 2.0, "hmf2": 300.0, "muf": 20.0, "fof2": 6.0, "muf_source": "test",
        "calibration": {"factor": 1.0, "m3000": 3.1}, "fetched": 1, "ok": True}


SERVE = (
    "import sys; sys.path.insert(0, %r)\n"
    "from elmer import app as appmod, places, propagation\n"
    "propagation.snapshot = lambda *a, **k: dict(%r)\n"
    "places.refresh_in_background = lambda *a, **k: None\n"
    "appmod._prefetch_regional = lambda place: None\n"
    "appmod.app.run(host='127.0.0.1', port=%%d, threaded=True, use_reloader=False)" % (str(ROOT), SNAP))

LAB = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => typeof antennaFields === 'function' && document.getElementById('an-advise'), 12000);
  const tab = [...document.querySelectorAll('button, a')].find(b => b.textContent.trim() === 'Antennas');
  if (tab) tab.click();
  const set = (id, v, ev) => { const el = document.getElementById(id); el.value = v; el.dispatchEvent(new Event(ev || 'input')); };
  set('an-type', 'duck');
  await nap(600);
  set('an-f', '146.52');
  await until(() => /G4ILO/.test((document.getElementById('an-out') || {}).textContent || ''), 8000);
  resolve(JSON.stringify({out: (document.getElementById('an-out') || {}).textContent || '',
                          svg: (document.getElementById('an-svg') || {}).innerHTML || ''}));
})
"""

VNA = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => document.getElementById('vn-kind'), 12000);
  const tab = [...document.querySelectorAll('button')].find(b => b.dataset.tab === 'vna');
  if (tab) tab.click();
  document.getElementById('vn-f0').value = '14.200';
  const k = document.getElementById('vn-kind');
  k.value = 'duck'; k.dispatchEvent(new Event('change'));
  await until(() => /good match is not/.test(document.getElementById('vn-read').textContent), 8000);
  resolve(JSON.stringify({f0: document.getElementById('vn-f0').value,
                          read: document.getElementById('vn-read').textContent}));
})
"""


def in_a_browser():
    print("\n-- in a real browser --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    port = _browser._free_port()
    server = subprocess.Popen([sys.executable, "-c", SERVE % port], env=dict(os.environ),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        lab = json.loads(_browser.evaluate(f"http://127.0.0.1:{port}/lab#ant", LAB, width=1300, height=1500,
                                           settle=1.0, cookies={"elmer_user": "1"}) or "{}")
        bench = json.loads(_browser.evaluate(f"http://127.0.0.1:{port}/tools", VNA, width=1300, height=1500,
                                             settle=1.0, cookies={"elmer_user": "1"}) or "{}")
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
    out = lab.get("out") or ""
    check("the Lab gives the measured gap, not a dBd it does not have",
          ("about \u22123\u00a0dB" in out, "dBd" in out.split("What this figure is")[0]), (True, False))
    check("  says what the figure is and whose", "A measurement, not a model" in out and "G4ILO" in out, True)
    check("  and draws the radio, its spring and the whip beside it",
          ("polyline" in lab.get("svg", ""), "quarter-wave whip" in lab.get("svg", "")), (True, True))
    check("the VNA bench, asked for a duck with 20 m in its box, opens on 2 m", bench.get("f0"), "146.000")
    check("  and reads it as a duck", "a good match is not a good antenna" in (bench.get("read") or ""), True)


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


def main():
    from elmer import antenna_advice as A, antennadraw, antennapdf, patterns, vna
    from reportlab.graphics.shapes import Drawing

    print("\n-- offered wherever an antenna is chosen --")
    for page in ("lab.html", "tools.html", "bandplan.html"):
        html = (ROOT / "elmer" / "templates" / page).read_text(encoding="utf-8")
        check(f"{page} offers it", '<option value="duck"' in html, True)
    station = (ROOT / "elmer" / "static" / "elmer.js").read_text(encoding="utf-8")
    kinds = re.search(r"const ANTENNA_KINDS = \[(.*?)\];", station, re.S).group(1)
    check("and the station antenna remembers it", "'duck'" in kinds, True)
    check("the VNA bench can sweep it", "duck" in patterns.ANTENNA_Q, True)

    print("\n-- its advice is its own --")
    spec = A.TYPES["duck"]
    words = " ".join(spec["why"] + spec["watch"] + spec["better"])
    check("vertical, with its measurement named", (spec["polarisation"], "G4ILO" in spec["source"]),
          ("vertical", True))
    check("  the gap to a quarter-wave whip, both ends of it",
          ("about 3 dB down" in words, "about 8 dB down" in words), (True, True))
    check("  and that a good match is not a good antenna", "A good SWR is not a good antenna" in words, True)
    check("the reach map charges the good duck's figure", A.DUCK_LOSS_DB, 3.0)
    fm = A.recommend(146.52, "local", "duck")
    check("for a 2 m repeater it is the right shape, held at head height",
          (fm["type"], fm["fit"]["verdict"], fm["height_ft"]), ("duck", "suits it", 5))
    check("on 40 m it is out of its range, and told so",
          A.recommend(7.1, "dx", "duck")["fit"]["verdict"], "out of its range")

    print("\n-- on the VNA bench --")
    made = vna.sweep("duck", 146.0, "rg58", 0, 146.0, 0.1)
    band = made["antenna"]["band_2to1"]
    check("a duck made for 2 m is under 2:1 across 144 to 148 MHz",
          band["low_mhz"] <= 144.0 and band["high_mhz"] >= 148.0, True)
    read = " ".join(made["read"])
    check("  and the bench says the match is not the antenna", "a good match is not a good antenna" in read, True)
    check("  nor tells anyone the reactance's sign says which way to cut", "That sign is the instruction" in read,
          False)
    scanner = " ".join(vna.sweep("duck", 158.0, "rg58", 0, 146.0, 0.2)["read"])
    check("one resonant at 158 MHz was made for another band - and is not told to be cut",
          ("made for another band" in scanner, "Shorten" in scanner or "Lengthen" in scanner), (True, False))
    near = " ".join(vna.sweep("duck", 146.6, "rg58", 0, 146.0, 0.2)["read"])
    check("  one a hair off is close enough", "Close enough" in near, True)
    dipole = " ".join(vna.sweep("dipole", 14.0, "rg58", 0, 14.2, 0.1)["read"])
    check("a dipole resonant low is still told to cut it shorter", "Shorten it" in dipole, True)

    print("\n-- the sheet --")
    say = antennapdf._feet_inches
    check("its drawing", isinstance(antennadraw.sketch("duck", 146.52, 5, say), Drawing), True)
    check("its note: bought, not cut, with the measurement",
          ("bought, not cut" in antennapdf.NOT_CUT["duck"], "G4ILO" in antennapdf.NOT_CUT["duck"]), (True, True))
    check("and the sheet prints", antennapdf.build("duck", 146.52, 5, "wire18", "house")[:5], b"%PDF-")

    print("\n-- the reach map charges its loss, and says so --")
    from elmer import app as appmod, propagation
    from elmer.app import app
    from datetime import datetime, timezone
    propagation.snapshot = lambda *a, **k: dict(SNAP)
    appmod._prefetch_regional = lambda place: None
    noon = datetime(2026, 6, 21, 18, 0, tzinfo=timezone.utc)
    real_reach = propagation.reach_map
    propagation.reach_map = lambda *a, **k: real_reach(*a, **dict(k, when=noon))
    c = app.test_client()
    c.post("/api/settings", json={"location": {"lat": 46.60, "lon": -94.31, "short": "Pequot Lakes", "grid": "EN36"}},
           environ_base=LOCAL)

    def reach(kind):
        q = {"band": "10m", "height": "5", "watts": "5", "ground": "average", "antenna": kind, "emission": "fm"}
        return c.get("/api/bandplan/reach?" + "&".join(f"{k}={v}" for k, v in q.items()),
                     environ_base=LOCAL).get_json()

    duck, quarter = reach("duck"), reach("quarter")
    check("the duck's map is drawn at half the radio's power", (duck["antenna_loss_db"], duck["watts"],
                                                                 duck["watts_in"]), (3.0, 2.5, 5.0))
    check("  a quarter-wave vertical's at all of it", (quarter["antenna_loss_db"], quarter["watts"]), (0.0, 5.0))
    check("  and it carries less far on the ground", duck["ground_km"] < quarter["ground_km"], True)
    js = (ROOT / "elmer" / "static" / "bandplan.js").read_text(encoding="utf-8")
    check("the page says what was charged and why", "radiates about ' + d.antenna_loss_db" in js, True)

    print("\n-- the exposure bench --")
    lab = (ROOT / "elmer" / "static" / "lab.js").read_text(encoding="utf-8")
    check("a duck goes to it at 0 dBd, never its measured -3",
          "if (a.type === 'duck') row.gain_dbd = 0;" in lab, True)
    check("  and is told the distances there do not describe a radio at the face",
          "47 CFR 1.1310 and 2.1093" in lab, True)

    in_a_browser()

    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
