#!/usr/bin/env python3
"""The log is for any contact, not only a park's or a summit's.

    python3 tests/test_log_any_contact.py

Scott, 2026-12-03: the Log page offered POTA and SOTA and nothing else;
some operators make contact to make contact, or chase another goal, and
there should be a None. What is held here:

  - at home nothing is started: a contact goes in "Your log";
  - away from home, a session with no program: the call and the grid it
    signs with, a label if wanted, no park, and no duplicates - a second
    contact with a friend is a second contact - and nothing counted;
  - its own ADIF, signed with that call and grid and no program's fields;
  - what the log has worked, from every contact: stations, the fifty states
    (DC and the provinces are not among them), grid squares by their four
    characters, parks and summits - worked, not confirmed;
  - a contact says what it added the first time, and nothing the second;
  - on the page: None is the program offered first, with a label in place
    of a park, and the words say there is nothing to start at home; the
    session's title, its count with nothing asked for, the Worked panel
    with the states lit, and a new state said when it is logged.
"""
import json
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
LOCAL = {"REMOTE_ADDR": "127.0.0.1"}


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


def the_log():
    from elmer import db, logbook as L
    print("\n-- at home, nothing started --")
    conn = db.connect()
    when = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
    row, dupe = L.add(conn, {"call": "K1ABC", "band": "20m", "mode": "SSB", "their_state": "ma",
                             "their_grid": "FN42ab", "utc": when})
    check("a contact goes in the log with no activation", (row["activation_id"], dupe), (None, None))
    check("  and is the first of everything it works", L.firsts(conn, row),
          {"stations": ["K1ABC"], "states": ["MA"], "grids": ["FN42"]})

    print("\n-- a session away, with no program --")
    try:
        L.start(conn, "none", "US-1234", "K0ELM", "EN26", note="  Field   Day  ")
        started = L.current(conn)
    except L.Refused as exc:
        started = {"refused": str(exc)}
    check("started with a label and no park", (started.get("program"), started.get("refs"), started.get("note"),
                                                started.get("my_call"), started.get("my_grid")),
          ("none", [], "Field Day", "K0ELM", "EN26"))
    a, _ = L.add(conn, {"call": "W9XYZ", "band": "40m", "mode": "CW", "their_state": "WI", "utc": when})
    b, dupe = L.add(conn, {"call": "W9XYZ", "band": "40m", "mode": "CW", "utc": when.replace(minute=20)})
    check("a second contact with the same station is not a duplicate", dupe, None)
    rows = L.contacts(conn, started["id"])
    check("  and none is marked", [r["dupe"] for r in L.marked(rows, "none")], [False, False])
    t = L.tally(started, rows)
    check("nothing asked for, nothing made", (t["needs"], t["made"], t["days"][0]["contacts"]), (None, False, 2))
    check("a contact in it carries the session's call", a["station_call"], "K0ELM")
    name, text = L.session_file(started, rows)
    check("its file is named for the call, the day and the label", name, "K0ELM-20261203-field-day.adi")
    check("  signed with the call and the grid, and no program's fields",
          ("<STATION_CALLSIGN:5>K0ELM" in text, "<MY_GRIDSQUARE:4>EN26" in text, "MY_SIG" in text,
           "POTA" in text, "Field Day" in text, text.count("<EOR>")),
          (True, True, False, False, True, 2))
    L.finish(conn)
    try:
        L.start(conn, "pota", "", "K0ELM", note="Field Day")
        refused = None
    except L.Refused as exc:
        refused = str(exc)
    check("an activation still wants its park", (refused or "").startswith("which park or summit?"), True)

    print("\n-- what the log has worked --")
    L.add(conn, {"call": "VE3AAA", "band": "20m", "mode": "SSB", "their_state": "ON", "utc": when})
    L.add(conn, {"call": "W3DC", "band": "20m", "mode": "SSB", "their_state": "DC", "utc": when})
    L.add(conn, {"call": "N0PRK", "band": "20m", "mode": "SSB", "their_state": "MN", "their_grid": "EN35",
                 "their_refs": "US-2120, W0M/LR-001", "utc": when})
    w = L.worked(conn)
    check("stations, by the station, not the suffix", w["stations"], ["K1ABC", "N0PRK", "VE3AAA", "W3DC", "W9XYZ"])
    check("the states are the fifty: not DC, not Ontario", (w["states"], w["states_of"]), (["MA", "MN", "WI"], 50))
    check("grid squares by their four characters", w["grids"], ["EN35", "FN42"])
    check("parks and summits hunted", (w["parks"], w["summits"]), (["US-2120"], ["W0M/LR-001"]))
    check("from every contact, a session's too", w["contacts"], 6)
    again, _ = L.add(conn, {"call": "N0PRK", "band": "40m", "mode": "SSB", "their_state": "MN",
                            "their_refs": "US-2120", "utc": when.replace(hour=16)})
    check("the second time, nothing new is said", L.firsts(conn, again), {})

    print("\n-- through the page's routes --")
    from elmer.app import app
    c = app.test_client()
    c.post("/api/users/switch", json={"id": 1}, environ_base=LOCAL)
    r = c.post("/api/logbook/start", json={"program": "none", "note": "the jeep", "my_call": "K0ELM"},
               environ_base=LOCAL)
    st = r.get_json()
    check("a session starts", (r.status_code, st["activation"]["program"], st["activation"]["note"]),
          (200, "none", "the jeep"))
    r = c.post("/api/logbook/qso", json={"call": "KH6AA", "band": "20m", "mode": "SSB", "their_state": "HI"},
               environ_base=LOCAL)
    check("a contact logged says it is a new state", r.get_json().get("new", {}).get("states"), ["HI"])
    check("  and the state the page is handed carries what was worked", "HI" in r.get_json()["worked"]["states"], True)
    act = st["activation"]["id"]
    r = c.get(f"/api/logbook/export/{act}", environ_base=LOCAL)
    check("its export is one ADIF", (r.status_code, r.headers.get("Content-Disposition", "").endswith('-the-jeep.adi"')),
          (200, True))
    r = c.get("/api/logbook/check?call=KH6AA&band=20m&mode=SSB", environ_base=LOCAL)
    check("the check says no duplicate in a session", r.get_json()["dupe"], None)
    r = c.post("/api/logbook/start", json={"program": "FT8", "my_call": "K0ELM"}, environ_base=LOCAL)
    check("a program it does not know is refused", r.status_code, 400)
    c.post("/api/logbook/finish", json={}, environ_base=LOCAL)


PAGE = r"""
(async () => { try {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  await until(() => document.getElementById('lb-prog'), 15000);
  const $ = id => document.getElementById(id);
  const shown = id => !$(id).hidden && $(id).getBoundingClientRect().height > 0;
  const out = {};
  out.first = [$('lb-prog').value, $('lb-prog').options[0].textContent, shown('lb-label-field'), shown('lb-refs-field'),
               $('lb-start').textContent, $('lb-start-say').textContent.startsWith('At home there is nothing to start')];
  out.titles = [$('lb-entry-title').textContent, $('lb-list-title').textContent];
  $('lb-prog').value = 'pota'; $('lb-prog').dispatchEvent(new Event('change'));
  out.pota = [shown('lb-label-field'), shown('lb-refs-field'), $('lb-start').textContent];
  $('lb-prog').value = 'none'; $('lb-prog').dispatchEvent(new Event('change'));
  $('lb-label').value = 'Field Day';
  $('lb-mycall').value = 'K0ELM/P';
  $('lb-start').click();
  await until(() => lbState && lbState.activation, 8000);
  out.open = [document.querySelector('#lb-act .panel-title').textContent, $('lb-entry-title').textContent,
              $('lb-list-title').textContent, !!$('lb-finish') && $('lb-finish').textContent,
              !!document.querySelector('#lb-act a.btn') ? 'export' : 'none yet', !!$('lb-spot-look')];
  out.remembered = localStorage.getItem('elmer.logbook.program');
  $('lb-call').value = 'K7ABC'; $('lb-state').value = 'AZ'; $('lb-grid').value = 'DM43';
  $('lb-form').requestSubmit();
  await until(() => $('lb-say').textContent.startsWith('Logged K7ABC'), 8000);
  out.said = $('lb-say').textContent;
  out.count = document.querySelector('#lb-act .lb-count').textContent;
  out.export = [...document.querySelectorAll('#lb-act a.btn')].map(a => a.textContent);
  out.lit = [...document.querySelectorAll('.lb-states span.on')].map(s => s.textContent);
  out.worked = [...document.querySelectorAll('.lb-worked .tiny')].map(e => e.textContent);
  out.past = document.querySelector('#lb-past tbody tr td:nth-child(2)').textContent;
  return JSON.stringify(out);
  } catch (e) { return JSON.stringify({error: String(e && e.stack || e)}); }
})()
"""


def the_page():
    print("\n-- on the page --")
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
        got = json.loads(_browser.evaluate(f"http://127.0.0.1:{port}/logbook", PAGE, width=1200, height=900,
                                           settle=1.0, cookies={"elmer_user": "1"}))
    finally:
        server.terminate()
    if "error" in got:
        print("  the page said:", got)
    check("None is the program offered first, with a label in place of a park",
          got.get("first"), ["none", "None - just operating", True, False, "Start a session", True])
    check("  and at home the form and the list say nothing of home",
          got.get("titles"), ["Log a contact", "Your log"])
    check("POTA asks for the park", got.get("pota"), [False, True, "Start the activation"])
    check("a session started: its name, the form's, the list's, and End this session, no POTA spot",
          got.get("open"), ["Operating · Field Day", "Log a contact - Field Day", "Contacts in this session",
                            "End this session", "none yet", False])
    check("  None remembered for next time", got.get("remembered"), "none")
    check("a contact logged says the new state and grid",
          ("a new state, AZ" in got.get("said", ""), "a new grid square, DM43" in got.get("said", "")), (True, True))
    check("  counted as a contact, with nothing asked for", got.get("count"), "1 contact")
    check("  its one file", got.get("export"), ["ADIF"])
    check("the Worked panel lights the state", "AZ" in (got.get("lit") or []), True)
    words = got.get("worked") or []
    check("  and says what it counts, the states of the fifty",
          (words[0].startswith("station"), words[1].startswith("state") and words[1].endswith("of 50")), (True, True))
    check("the session is in the list by its label", got.get("past"), "Operating Field Day open")


def main():
    the_log()
    the_page()
    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
