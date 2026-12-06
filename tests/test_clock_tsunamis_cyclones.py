#!/usr/bin/env python3
"""The alerts panel's tsunamis and tropical cyclones.

    python3 tests/test_clock_tsunamis_cyclones.py

What is being proved, and why:

- tsunami.gov's list of messages is read as it is written, with a place
  that has a comma in it whole, and each message's CAP file says what the
  list does not: NTWC's first two messages for the Rat Islands M7.5 of
  2026-11-30 a warning, its third an advisory, its fourth a cancellation;
  the PTWC's first threat message a threat, its final one - a CAP with no
  info block - read from its own text as final; an information statement
  nothing. A message of status Test raises nothing.
- Replayed through that night (tests/_tsunamis.py), the panel follows the
  centers: ten minutes after the quake a Tsunami Warning, NTWC and PTWC on
  one line; at an hour, the NTWC's advisory beside the PTWC's threat
  message, still a threat; at eighty minutes, after the PTWC's final
  message, the advisory alone; after the cancellation, nothing. A warning
  ten minutes old is there at the first ask, though three information
  statements came after it. A message that cannot be read does not hold
  up the rest, and leaves a line in the log; the list not answering keeps
  what is held.
- Nothing asked of tsunami.gov, the NHC or the WMO says where the unit
  is, and the list is asked again with If-Modified-Since.
- The NHC's file is read as written: Hurricane Melissa, Category 5 by the
  Saffir-Simpson scale at 140 kt, with watches or warnings out; Tropical
  Storm Sonia with none. The WMO's storms in force come from their own
  centers, Bertrand from RSMC La Réunion at its last position, and a storm
  the WMO lists from Miami or Honolulu is left to the NHC's file and not
  asked for.
- The tiers are as printed: a tsunami warning or a threat message, and a
  hurricane with watches or warnings out, are "someone may need a station
  now"; an advisory and the other storms worth watching; a tsunami advisory
  over the QTH from the NWS is "here", though the NWS calls it Moderate. A
  tsunami from a quake the panel lists goes on the quake's line.
- The route, from Minnesota: the warning and Melissa first, each with a
  band and where to listen; the quiet line names the tsunami centers, the
  NHC and the WMO; a source switched off is neither listed nor asked.
- In a real browser: the panel amber at the top of the column, called
  "Alerts: someone may need a station", the tsunami's and Melissa's lines
  in it, and nothing asked by the page of anywhere but the unit.

Nothing here touches the network.
"""
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer
import _browser  # noqa: E402
import _tsunamis  # noqa: E402

FAILS = []
DATA = Path(__file__).resolve().parent / "data"
PEQUOT = (46.6, -94.31)


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


class Lines(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def reading():
    from elmer import tsunamis
    print("\n-- the messages, as the centers write them --")
    listed = tsunamis.parse_list((_tsunamis.TSUNAMI / "previous.js").read_text(encoding="utf-8"))
    first = [b for b in listed if b["key"].endswith("/tpaoox/1/WEAK51")][0]
    check("the list: every message, a place with a comma in it whole",
          (len(listed), first["center"], first["place"], first["mag"], first["lat"], first["lon"]),
          (40, "NTWC", "65 miles SE of Buldir I., Alaska", 7.5, 51.623, 176.986))
    cap = lambda name: tsunamis.parse_cap((_tsunamis.TSUNAMI / name).read_bytes())  # noqa: E731
    check("NTWC's messages: a warning, a warning, an advisory, a cancellation",
          [cap("tpaoox_%d_WEAK51_PAAQCAP.xml" % n)["level"] for n in (1, 2, 3, 4)], [3, 3, 2, 0])
    check("the PTWC's threat message a threat; its final one has no info block to say",
          (cap("26334000_1_WEPA40_PHEBCAP.xml")["level"], cap("26334000_2_WEPA40_PHEBCAP.xml")["level"]), (3, None))
    check("  and its own text says it is the final one",
          tsunamis.threat_text((_tsunamis.TSUNAMI / "26334000_2_WEPA40_WEPA40.txt").read_text()), 0)
    check("an information statement is nothing", cap("26334000_1_WEHW42_PHEBCAP.xml")["level"], 0)
    test = tsunamis.parse_cap((_tsunamis.TSUNAMI / "tpaoox_1_WEAK51_PAAQCAP.xml").read_bytes()
                              .replace(b"<status>Actual</status>", b"<status>Test</status>"))
    b = dict(first)
    check("the same warning sent as a Test raises nothing",
          tsunamis.standing([b], {b["key"]: test}, first["issued"] + 60), [])


def replayed(at_s, asked=None):
    """The events standing `at_s` seconds after NTWC's first message."""
    from elmer import tsunamis
    now = time.time()
    _tsunamis.stub_tsunamis(tsunamis, now, at_s, asked)
    return tsunamis.view(tsunamis.current(now), *PEQUOT)["events"]


def the_night():
    from elmer import tsunamis
    print("\n-- the night of 2026-11-30, replayed --")
    asked = []
    got = replayed(600, asked)
    check("ten minutes on, at the first ask: a Tsunami Warning, both centers on one line",
          [(e["words"], e["centers"], e["place"]) for e in got],
          [("Tsunami Warning", ["NTWC", "PTWC"], "65 miles SE of Buldir I., Alaska")])
    check("  every address asked is tsunami.gov's, and none says where the unit is",
          (all(u.startswith("https://www.tsunami.gov/events/") for u in asked),
           any("46.6" in u or "94.3" in u for u in asked)), (True, False))
    check("an hour on: the advisory beside the threat message, still a threat",
          [(e["words"], sorted(e["centers"])) for e in replayed(3720)], [("PTWC tsunami threat message", ["NTWC", "PTWC"])])
    check("eighty minutes on, after the PTWC's final message: the advisory alone",
          [(e["words"], e["centers"]) for e in replayed(4800)], [("Tsunami Advisory", ["NTWC"])])
    check("after the cancellation: nothing", replayed(6600), [])

    print("\n-- when something does not answer --")
    lines = Lines()
    logging.getLogger("elmer").addHandler(lines)
    now = time.time()
    _tsunamis.stub_tsunamis(tsunamis, now, 600)
    real = tsunamis._get

    def missing_one(url, modified=None):
        if url.endswith("/26334000/1/WEGM42/PHEBCAP.xml"):
            raise OSError("not this one")
        return real(url, modified)
    tsunamis._get = missing_one
    got = tsunamis.view(tsunamis.current(now), *PEQUOT)["events"]
    check("a message that cannot be read does not hold up the warning",
          [e["words"] for e in got], ["Tsunami Warning"])
    check("  and the log says which", any("WEGM42" in line and "could not be read" in line for line in lines.lines), True)
    seen = []

    def silent(url, modified=None):
        seen.append(modified)
        if url == tsunamis.LIST:
            raise OSError("no route to host")
        return real(url, modified)
    tsunamis._get = silent
    tsunamis._state["tried"] = tsunamis._state["fetched"] = 0
    got = tsunamis.current(now)
    check("tsunami.gov not answering: the warning kept, with since when",
          ([e["level"] for e in got["events"]], bool(got["failing_since"]), got["ok"]), ([3], True, True))
    check("  asked again with If-Modified-Since", seen[:1], ["x"])
    logging.getLogger("elmer").removeHandler(lines)


def storms():
    from elmer import cyclones
    print("\n-- the tropical cyclones --")
    asked = []
    _tsunamis.stub_cyclones(cyclones, asked)
    got = cyclones.view(cyclones.current(time.time()), *PEQUOT)["storms"]
    check("the NHC's as written, then the WMO's from its own center",
          [(s["words"], s["name"], s["category"], s["warnings"], s["center"]) for s in got],
          [("Hurricane", "Melissa", 5, True, "NHC"), ("Tropical Storm", "Sonia", None, False, "NHC"),
           ("Tropical cyclone", "Bertrand", None, None, "RSMC La Réunion")])
    check("  Bertrand where the WMO last placed it", (got[2]["lat"], got[2]["lon"]), (-4.9, 83.8))
    check("  nothing asked says where the unit is", any("46.6" in u or "94.3" in u for u in asked), False)
    listed = json.loads((DATA / "wmo_tc_inforce.json").read_text())
    listed["inforce"].append(["2026999", "MELISSA", "13", "HURRICANE", "2025-10-21 00:00:00", "2025-10-27 12:00:00",
                              None, "4", ""])
    check("a storm the WMO lists from Miami is the NHC's: not taken from the WMO, nor asked for",
          [w["sysid"] for w in cyclones._theirs(cyclones.parse_wmo_list(listed))], ["2026212"])
    check("the Saffir-Simpson scale's edges, in knots", [cyclones.category(k) for k in (63, 64, 83, 96, 113, 137)],
          [None, 1, 2, 3, 4, 5])


def tiers():
    from elmer import alerts
    print("\n-- the tiers --")
    snap = {"ok": True, "sfi": 150, "k_index": 2, "muf": 22.0, "fof2": 6.5, "hmf2": 290, "elevation_used": 20.0}
    events = replayed(600) + [dict(replayed(4800)[0], event="PAAQ other", lat=19.0, lon=-155.0, origin=0)]
    from elmer import cyclones
    _tsunamis.stub_cyclones(cyclones)
    storm_view = cyclones.view(cyclones.current(time.time()), *PEQUOT)
    got = alerts.assemble(None, None, None, snap, tsunami_view={"on": True, "events": events},
                          cyclone_view=dict(storm_view, on=True, nhc={"ok": True}, wmo={"ok": True}))
    check("a warning and a hurricane with warnings out: someone may need a station; an advisory and the rest worth watching",
          {i["title"]: i["tier"] for i in got["items"]},
          {"Tsunami Warning": 2, "Hurricane Melissa": 2, "Tsunami Advisory": 3, "Tropical Storm Sonia": 3,
           "Tropical cyclone Bertrand": 3})
    tx = {"call": "WXJ69", "site": "Seaside", "freq": "162.550"}
    warn = {"on": True, "covered": True, "ok": True, "tx": tx, "alerts": [
        {"event": "Tsunami Advisory", "severity": "Moderate", "over": True, "onset": "a"}]}
    check("a tsunami advisory over the QTH is here, though the NWS calls it Moderate",
          [i["tier"] for i in alerts.weather(warn)], [1])
    e = replayed(600)[0]
    quake = {"far": [{"id": "ak0261", "mag": 7.5, "place": "Rat Islands, Aleutian Islands, Alaska", "lat": e["lat"],
                      "lon": e["lon"], "km": e["km"], "bearing": e["bearing"], "pager": "green", "tsunami": True,
                      "time": e["when"], "bands": ["17m"]}]}
    got = alerts.assemble(None, quake, None, snap, tsunami_view={"on": True, "events": [e]})["items"]
    check("a tsunami from a listed quake goes on the quake's line, at the warning's tier",
          [(i["kind"], i["tier"], i.get("wave")) for i in got],
          [("quake", 2, {"words": "Tsunami Warning", "centers": ["NTWC", "PTWC"]})])


def stub_all(at_s=600):
    import test_clock_alerts
    from elmer import cyclones, tsunamis
    test_clock_alerts.stub_sources()
    _tsunamis.stub_tsunamis(tsunamis, time.time(), at_s)
    _tsunamis.stub_cyclones(cyclones)


def route():
    from elmer import app as appmod
    print("\n-- the route --")
    stub_all()
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    # GDACS and the amateur notices are test_clock_gdacs_notices's.
    client.post("/api/settings", json={"clock_fetch": True, "clock_gdacs": False, "clock_notices": False, "location": {
        "lat": PEQUOT[0], "lon": PEQUOT[1], "short": "Example", "grid": "EN26"}})
    a = client.get("/api/clock/alerts").get_json()
    top = [i for i in a["items"] if i["tier"] == 2]
    check("from Minnesota: the tsunami warning and Melissa first",
          [(i["kind"], i["title"]) for i in top], [("tsunami", "Tsunami Warning"), ("storm", "Hurricane Melissa")])
    check("  each with a band and where to listen", all(i.get("band") and i.get("listen") for i in top), True)
    check("  and the quiet line's sources", [w["source"] for w in a["watching"]],
          ["NWS", "USGS quakes", "USGS volcanoes", "tsunami centers", "NHC", "WMO"])
    from elmer import tsunamis
    asked = []
    _tsunamis.stub_tsunamis(tsunamis, time.time(), 600, asked)
    client.post("/api/settings", json={"clock_tsunamis": False, "clock_cyclones": False})
    a = client.get("/api/clock/alerts").get_json()
    check("both switched off: neither listed, nor said to be read, nor asked",
          ([i["kind"] for i in a["items"] if i["kind"] in ("tsunami", "storm")],
           [w["source"] for w in a["watching"] if w["source"] in ("tsunami centers", "NHC", "WMO")], asked),
          ([], [], []))
    client.post("/api/settings", json={"clock_fetch": False, "clock_tsunamis": True, "clock_cyclones": True,
                                       "clock_gdacs": True, "clock_notices": True})


SERVE = """
import sys
sys.path.insert(0, %(root)r); sys.path.insert(0, %(tests)r)
import test_clock_tsunamis_cyclones as T     # it isolates the state first, as it must
from elmer import app as appmod, places, spotlog
T.stub_all()
spotlog.live = lambda now=None: {'as_of': None, 'stale': False, 'spots': []}
places.refresh_in_background = lambda *a, **k: None
appmod._prefetch_regional = lambda place: None
appmod.app.run(host='127.0.0.1', port=%(port)d, threaded=True, use_reloader=False)
"""

LOOK = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 200));
  for (let i = 0; i < 100 && !(window.ckFitted && ckAlerts && ckAlerts.items && ckAlerts.items.some(x => x.kind === 'storm')); i++) {
    if (i % 8 === 7) await loadAlerts();
    await nap();
  }
  const el = document.getElementById('ck-alerts');
  resolve(JSON.stringify({fitted: window.ckFitted, amber: el.classList.contains('ck-alert-2'),
    title: el.querySelector('h2').textContent, text: el.querySelector('.body').innerText, side: el.parentNode.id,
    away: performance.getEntriesByType('resource').map(e => e.name).filter(u => !u.startsWith(location.origin))}));
})
"""


def in_a_browser():
    print("\n-- in a real browser --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    port = _browser._free_port()
    state = Path(tempfile.mkdtemp(dir=os.environ.get("ELMER_STATE")))
    server = subprocess.Popen([sys.executable, "-c", SERVE % {
        "root": str(ROOT), "tests": str(Path(__file__).parent), "port": port}],
        env=dict(os.environ, ELMER_STATE=str(state)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/ping", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        req = urllib.request.Request(base + "/api/settings", data=json.dumps(
            {"clock_fetch": True, "clock_gdacs": False, "clock_notices": False,
             "location": {"lat": PEQUOT[0], "lon": PEQUOT[1], "short": "Example QTH", "grid": "EN26"}}).encode(),
            headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
        urllib.request.urlopen(req, timeout=10).read()
        got = json.loads(_browser.evaluate(base + "/clock", LOOK, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        text = got.get("text") or ""
        check("the panel at the top of the column beside the map, amber, called what it is",
              ((got.get("fitted") or [None])[0], got.get("side"), got.get("amber"), got.get("title")),
              ("ck-alerts", "ck-side", True, "Alerts: someone may need a station"))
        check("  the tsunami's line and Melissa's",
              ("Tsunami Warning, NTWC and PTWC: M7.5 65 miles SE of Buldir I., Alaska" in text,
               "Hurricane Melissa, Category 5, NHC: watches or warnings out" in text), (True, True))
        check("  nothing asked of anywhere but the unit, by the page", got.get("away"), [])
    finally:
        server.terminate()
        server.wait(timeout=10)


def main():
    reading()
    the_night()
    storms()
    tiers()
    route()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
