#!/usr/bin/env python3
"""The alerts panel's GDACS disasters and the amateur notices.

    python3 tests/test_clock_gdacs_notices.py

What is being proved, and why:

- GDACS's event list is read as GDACS writes it (tests/_gdacs_notices.py):
  the week of Hurricane Melissa in 2025, Melissa red with GDACS's own
  words for it and its own text of the countries, which names the Bahamas
  where its list of them does not; Montha, Fengshen and an earthquake in
  Türkiye orange. A flood's "Magnitude 0" says nothing and is not shown.
  A week with nothing orange or red is GDACS's 204, which is nothing out
  and not a failure; an answer not in its shape is refused.
- What is asked of GDACS is the whole world's, every hazard but droughts,
  and two dates: nothing about the unit. It is asked behind the page, in
  its own thread, one question at a time however often the page asks, and
  the page is given what is held while it waits; it is not asked again
  before its interval. Not answering keeps what is held and leaves a line
  in the log.
- IARU Region 1's emergency news is read as written, and a post of the
  last three days is a line, an older one not; the feed is asked again
  with its ETag.
- The Hurricane Watch Net's page: active only when it says so in the
  net's own words ("The Net is Active on 14.325.00 MHz (USB)", Melissa's
  week, as the Internet Archive kept it), not active on 2026-12-06's, and
  "changed" when neither sentence is there, which is never taken for
  active and is said once in the log. It is asked only while the NHC lists
  an Atlantic storm.
- The tiers are as printed: GDACS red is "someone may need a station
  now", orange worth watching; an IARU post and the net active, someone
  may need a station; the net's page changed, worth watching. GDACS's
  color goes on the line already there for the same quake (the USGS's
  Ridgecrest, GDACS's orange), the same storm (Melissa) and the same
  volcano, rather than a line of its own, and the line takes the higher
  tier.
- The route, from Minnesota: Melissa with GDACS red, the IARU's post and
  the net among the first tier; the quiet line names GDACS, IARU Region 1
  and the Hurricane Watch Net; nothing asked says where the unit is; a
  source switched off is neither listed nor asked.
- In a real browser: the panel amber, Melissa's line with GDACS's color,
  the net's own sentence, and nothing asked by the page of anywhere but
  the unit.

Nothing here touches the network.
"""
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer
import _browser  # noqa: E402
import _gdacs_notices  # noqa: E402
import _quakes  # noqa: E402
import _tsunamis  # noqa: E402

FAILS = []
DATA = Path(__file__).resolve().parent / "data"
PEQUOT = (46.6, -94.31)
SNAP = {"ok": True, "sfi": 150, "k_index": 2, "muf": 22.0, "fof2": 6.5, "hmf2": 290, "elevation_used": 20.0}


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


def listening():
    lines = Lines()
    logging.getLogger("elmer").addHandler(lines)
    return lines


def reading():
    from elmer import gdacs, notices
    print("\n-- reading them as they are written --")
    week = gdacs.parse((DATA / "gdacs_2025-10-27.json").read_bytes())
    check("Melissa's week: Melissa red, the rest orange",
          [(e["title"], e["color"]) for e in week],
          [("Tropical Cyclone MELISSA-25", "red"), ("Tropical Cyclone MONTHA-25", "orange"),
           ("Earthquake in Türkiye", "orange"), ("Tropical Cyclone FENGSHEN-25", "orange")])
    m = week[0]
    check("  Melissa in GDACS's own words, and its own text of the countries",
          (m["words"], m["country"], m["name"]),
          ("Hurricane/Typhoon > 74 mph (maximum wind speed of 296 km/h)", "Jamaica, Cuba, Bahamas, Bermuda, Haiti, Canada",
           "MELISSA-25"))
    flood = gdacs.parse((DATA / "gdacs_2019-07-06.json").read_bytes())[0]
    check("a flood's \"Magnitude 0\" is not said", (flood["title"], flood["words"]), ("Flood in India", ""))
    check("a 204 is nothing out", gdacs.parse(b""), [])
    try:
        gdacs.parse(b'{"events": []}')
        refused = False
    except ValueError:
        refused = True
    check("an answer not in its shape is refused", refused, True)
    url = gdacs.address(datetime(2026, 12, 6, 20, tzinfo=timezone.utc).timestamp())
    check("the question: the whole world's, every hazard but droughts, and two dates", url,
          "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH?eventlist=EQ;TC;FL;VO;WF"
          "&alertlevel=Orange;Red&fromDate=2026-11-29&toDate=2026-12-07")
    posts = notices.parse_iaru((DATA / "iaru_r1_emergency_2026-12-06.xml").read_bytes())
    check("IARU Region 1's news: ten posts, the Radio Club of Honduras's newest",
          (len(posts), posts[0]["title"], datetime.fromtimestamp(posts[0]["posted"], timezone.utc).isoformat()),
          (10, "Radio Club of Honduras requests protection for emergency frequencies — UPDATE 20/Nov/2026",
           "2026-11-18T14:47:16+00:00"))
    for state, want in (("active", {"state": "active", "words": "The Net is Active on 14.325.00 MHz (USB)",
                                    "level": "HWN Alert Level 5 - Catastrophic Response Mode - A Major Hurricane is "
                                             "threatening or currently affecting land within the HWN area of interest."}),
                        ("not active", {"state": "not active", "words": None,
                                        "level": "HWN Alert Level 1 - Normal Status - There are no named Tropical "
                                                 "Cyclones which threaten Atlantic Basin land masses."}),
                        ("changed", {"state": "changed", "words": None,
                                     "level": "HWN Alert Level 1 - Normal Status - There are no named Tropical "
                                              "Cyclones which threaten Atlantic Basin land masses."})):
        check("the Hurricane Watch Net's page, " + state,
              notices.parse_hwn(_gdacs_notices.hwn_body(state).decode("utf-8")), want)
    page = _gdacs_notices.hwn_body("not active").decode("utf-8")
    check("  its \"active\" section is in the 2026-12-06 page, switched off by its comment, and not read",
          ("The Net is Active on 14.325.00 MHz" in page, notices.parse_hwn(page)["state"]), (True, "not active"))


def asking():
    from elmer import gdacs, notices
    print("\n-- asking --")
    now = time.time()
    asked = []
    _gdacs_notices.stub_gdacs(gdacs, now, "melissa", asked=asked)
    got = gdacs.current(now, wait=True)
    check("GDACS, asked: Melissa's week, moved to this one, red first",
          (got["ok"], [e["title"] for e in got["events"]][:2], got["age_minutes"]),
          (True, ["Tropical Cyclone MELISSA-25", "Tropical Cyclone MONTHA-25"], 0))
    gdacs.current(now + gdacs.EVERY_S - 60, wait=True)
    check("  not asked again before its interval", len(asked), 1)
    gdacs.current(now + gdacs.EVERY_S + 1, wait=True)
    check("  and asked again after it", len(asked), 2)

    # Behind the page: a GDACS that has not answered yet does not hold the page up.
    started, release = threading.Event(), threading.Event()

    def slow(url):
        started.set()
        release.wait(20)
        return _gdacs_notices.gdacs_body("melissa", now)
    _gdacs_notices.stub_gdacs(gdacs, now)
    gdacs._get = slow
    first = gdacs.current(now)
    again = gdacs.current(now + 1)
    check("asked behind the page: the page is answered while GDACS is still being asked, with nothing yet",
          (started.wait(10), release.is_set(), first["ok"], again["ok"]), (True, False, False, False))
    calls = []
    gdacs._get = lambda url: calls.append(url) or b""
    gdacs.current(now + gdacs.EVERY_S + 1)        # due again, and the first still asking
    check("  and one question at a time, however often the page asks", calls, [])
    release.set()
    for _ in range(100):
        if gdacs._state["events"] is not None:
            break
        time.sleep(0.05)
    check("  when it answers, the next page has it", gdacs.current(now + 3)["ok"], True)

    lines = listening()
    _gdacs_notices.stub_gdacs(gdacs, now, "melissa")
    gdacs.current(now, wait=True)

    def down(url):
        raise OSError("timed out")
    gdacs._get = down
    got = gdacs.current(now + gdacs.EVERY_S + 1, wait=True)
    check("GDACS not answering: what is held is kept, with its age, and a line in the log",
          (got["ok"], len(got["events"]), got["age_minutes"], bool(got["failing_since"]),
           any("GDACS did not answer (timed out); keeping its list from 30 minutes ago" in x for x in lines.lines)),
          (True, 4, 30, True, True))
    _gdacs_notices.stub_gdacs(gdacs, now, "none")
    got = gdacs.current(now, wait=True)
    check("a week with nothing orange or red: nothing out, and not a failure",
          (got["ok"], got["events"], got["error"]), (True, [], None))

    asked = []
    _gdacs_notices.stub_notices(notices, now, ago=3 * 3600, hwn="active", asked=asked)
    got = notices.current(atlantic=False, now=now)
    check("the IARU's post three hours old is a line; the net's page not asked with no Atlantic storm",
          ([p["title"][:30] for p in got["posts"]], got["hwn"], asked),
          (["Radio Club of Honduras request"], None, [notices.IARU]))
    got = notices.current(atlantic=True, now=now)
    check("  with an Atlantic storm, the net's page is asked, and the net is active",
          (got["hwn"]["state"], asked), ("active", [notices.IARU, notices.HWN]))
    seen = []
    real = notices._get
    notices._get = lambda url, etag=None, modified=None: (seen.append((url, etag)), real(url, etag, modified))[1]
    notices.current(atlantic=False, now=now + notices.EVERY_S + 1)
    check("  the IARU's feed asked again with its ETag", seen, [(notices.IARU, '"x"')])
    _gdacs_notices.stub_notices(notices, now, ago=80 * 3600)
    check("a post older than three days is not a line", notices.current(now=now)["posts"], [])
    lines = listening()
    _gdacs_notices.stub_notices(notices, now, hwn="changed")
    got = notices.current(atlantic=True, now=now)
    notices.current(atlantic=True, now=now + notices.HWN_EVERY_S + 1)
    said = [x for x in lines.lines if "Hurricane Watch Net's page no longer says" in x]
    check("the net's page changed: said so, never taken for active, and said once in the log",
          (got["hwn"]["state"], len(said)), ("changed", 1))
    _gdacs_notices.stub_notices(notices, now, hwn="active")
    notices.current(atlantic=True, now=now)

    def down(url, etag=None, modified=None):
        raise OSError("timed out")
    notices._get = down
    got = notices.current(atlantic=True, now=now + notices.HWN_STALE_S + 60)
    check("the net's page not answering for hours: its last \"active\" is not shown, and it is said not to answer",
          (got["hwn"], got["hwn_read"]["ok"], bool(got["hwn_read"]["failing_since"])), (None, False, True))
    _gdacs_notices.stub_notices(notices, now, hwn="active")
    notices.current(atlantic=True, now=now)
    notices.current(atlantic=False, now=now + 60)
    notices._get = down
    got = notices.current(atlantic=True, now=now + 120)
    check("  and a new Atlantic storm starts from the page, never from the last storm's status",
          got["hwn"], None)


def tiers():
    from elmer import alerts, cyclones, gdacs
    print("\n-- the tiers --")
    now = time.time()
    _gdacs_notices.stub_gdacs(gdacs, now, "melissa")
    week = gdacs.view(gdacs.current(now, wait=True), *PEQUOT)
    _tsunamis.stub_cyclones(cyclones)
    storms = cyclones.view(cyclones.current(now), *PEQUOT)
    got = alerts.assemble(None, None, None, SNAP, cyclone_view=dict(storms, on=True, nhc={"ok": True}, wmo={"ok": True}),
                          gdacs_view=dict(week, on=True, ok=True))
    check("Melissa's week: GDACS's red on the NHC's Melissa, the orange ones worth watching on their own",
          sorted((i["title"], i["tier"], i.get("gdacs")) for i in got["items"] if i["kind"] in ("storm", "gdacs")),
          [("Earthquake in Türkiye", 3, None), ("Hurricane Melissa", 2, "red"),
           ("Tropical Cyclone FENGSHEN-25", 3, None), ("Tropical Cyclone MONTHA-25", 3, None),
           ("Tropical Storm Sonia", 3, None), ("Tropical cyclone Bertrand", 3, None)])
    # The bands are the reach map's at each place (quakes.far_reach), at an
    # hour fixed so the sun is the same every run: 03:00 UTC.
    from elmer import quakes
    real = quakes.far_reach
    quakes.far_reach = lambda *a, **k: real(*a, when=datetime(2026, 12, 6, 3, 0, tzinfo=timezone.utc), **k)
    try:
        alone = alerts.assemble(None, None, None, SNAP, gdacs_view=dict(week, on=True, ok=True), here=PEQUOT)["items"]
    finally:
        quakes.far_reach = real
    check("  a GDACS line with the bands that reach it, best first, and where to listen, or none from here now",
          [(i["title"], i.get("band"), i.get("listen")) for i in alone],
          [("Tropical Cyclone MELISSA-25", "40m", {"region": 2, "band": "40m", "khz": [7060, 7240, 7275]}),
           ("Earthquake in Türkiye", None, None), ("Tropical Cyclone FENGSHEN-25", None, None),
           ("Tropical Cyclone MONTHA-25", None, None)])

    _gdacs_notices.stub_gdacs(gdacs, now, "ridgecrest")
    rc = gdacs.view(gdacs.current(now, wait=True), *PEQUOT)
    at = datetime.fromtimestamp(now - 1800 + 1, timezone.utc).isoformat(timespec="seconds")
    quake = {"far": [{"id": "ci38457511", "mag": 7.1, "place": "Ridgecrest Earthquake Sequence", "lat": _quakes.RIDGECREST[0],
                      "lon": _quakes.RIDGECREST[1], "km": 2400, "bearing": 250, "pager": "yellow", "time": at,
                      "bands": ["20m"]}]}
    got = alerts.assemble(None, quake, None, SNAP, gdacs_view=dict(rc, on=True, ok=True))["items"]
    check("GDACS's Ridgecrest is the USGS's: its orange on the quake's line; the flood in India its own",
          [(i["kind"], i["title"], i["tier"], i.get("gdacs")) for i in got],
          [("quake", "M7.1 earthquake", 3, "orange"), ("gdacs", "Flood in India", 3, None)])
    red = dict(rc, events=[dict(e, level=3, color="red") for e in rc["events"] if e["hazard"] == "EQ"])
    got = alerts.assemble(None, quake, None, SNAP, gdacs_view=dict(red, on=True, ok=True))["items"]
    check("  had GDACS rated it red, the quake's line is someone may need a station",
          [(i["kind"], i["tier"], i.get("gdacs")) for i in got], [("quake", 2, "red")])
    volcano = {"marked": [{"vnum": "311120", "name": "Great Sitkin", "rank": 2, "alert": "WATCH", "color": "ORANGE",
                           "fresh": True, "lat": 52.076, "lon": -176.13, "km": 4000, "bearing": 290, "bands": ["20m"]}]}
    eruption = dict(rc["events"][0], id="VO 1", hazard="VO", name="Great Sitkin", title="Eruption Great Sitkin",
                    level=3, color="red")
    got = alerts.assemble(None, None, volcano, SNAP, gdacs_view={"on": True, "ok": True, "events": [eruption]})["items"]
    check("  an eruption of the same name is the USGS's volcano, at the higher tier",
          [(i["kind"], i["tier"], i.get("gdacs")) for i in got], [("volcano", 2, "red")])
    standing = {"marked": [dict(volcano["marked"][0], fresh=False)]}
    got = alerts.assemble(None, None, standing, SNAP, gdacs_view={"on": True, "ok": True, "events": [eruption]})["items"]
    check("  the USGS's at WATCH for years is no line, so GDACS's red stands on its own",
          [(i["kind"], i["tier"]) for i in got], [("gdacs", 2)])

    iaru = {"title": "Venezuela Earthquake", "url": "https://www.iaru-r1.org/x/", "when": at}
    for hwn, want in (("active", [("notice", 2), ("net", 2)]), ("changed", [("notice", 2), ("net", 3)]),
                      ("not active", [("notice", 2)])):
        view = {"on": True, "ok": True, "posts": [iaru], "iaru": {"ok": True}, "hwn_read": {"ok": True},
                "hwn": {"state": hwn, "words": "The Net is Active" if hwn == "active" else None, "level": None}}
        got = alerts.assemble(None, None, None, SNAP, notice_view=view)["items"]
        check("an IARU post, and the net " + hwn, [(i["kind"], i["tier"]) for i in got], want)


def stub_all():
    import test_clock_alerts
    from elmer import cyclones, gdacs, notices, tsunamis
    test_clock_alerts.stub_sources()
    _tsunamis.stub_tsunamis(tsunamis, time.time(), 600)
    _tsunamis.stub_cyclones(cyclones)
    _gdacs_notices.stub_gdacs(gdacs, time.time(), "melissa")
    _gdacs_notices.stub_notices(notices, time.time(), hwn="active")


def route():
    from elmer import app as appmod, gdacs, notices
    print("\n-- the route --")
    stub_all()
    asked = []
    _gdacs_notices.stub_gdacs(gdacs, time.time(), "melissa", asked=asked)
    _gdacs_notices.stub_notices(notices, time.time(), hwn="active", asked=asked)
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    client.post("/api/settings", json={"clock_fetch": True, "location": {
        "lat": PEQUOT[0], "lon": PEQUOT[1], "short": "Example", "grid": "EN26"}})
    client.get("/api/clock/alerts")
    for _ in range(100):           # GDACS answers behind the page
        if gdacs._state["events"] is not None:
            break
        time.sleep(0.05)
    a = client.get("/api/clock/alerts").get_json()
    top = [(i["kind"], i["title"], i.get("gdacs")) for i in a["items"] if i["tier"] == 2]
    check("from Minnesota: the tsunami warning, Melissa with GDACS's red, the IARU's post and the net first",
          top, [("tsunami", "Tsunami Warning", None), ("storm", "Hurricane Melissa", "red"),
                ("notice", "Radio Club of Honduras requests protection for emergency frequencies — UPDATE 20/Nov/2026",
                 None), ("net", "Hurricane Watch Net", None)])
    check("  GDACS's orange ones worth watching",
          sorted((i["title"], i["tier"]) for i in a["items"] if i["kind"] == "gdacs"),
          [("Earthquake in Türkiye", 3), ("Tropical Cyclone FENGSHEN-25", 3), ("Tropical Cyclone MONTHA-25", 3)])
    check("  and the quiet line's sources", [w["source"] for w in a["watching"]][-3:],
          ["GDACS", "IARU Region 1", "Hurricane Watch Net"])
    check("nothing asked says where the unit is",
          (sorted(set(asked)) == sorted({gdacs.address(time.time()), notices.IARU, notices.HWN}),
           [u for u in asked if any(x in u for x in ("46.6", "94.3", "EN26", "Example"))]), (True, []))
    asked.clear()
    _gdacs_notices.stub_gdacs(gdacs, time.time(), "melissa", asked=asked)
    _gdacs_notices.stub_notices(notices, time.time(), hwn="active", asked=asked)
    client.post("/api/settings", json={"clock_gdacs": False, "clock_notices": False})
    a = client.get("/api/clock/alerts").get_json()
    time.sleep(0.2)
    check("both switched off: neither listed, nor said to be read, nor asked",
          ([i["kind"] for i in a["items"] if i["kind"] in ("gdacs", "notice", "net") or i.get("gdacs")],
           [w["source"] for w in a["watching"] if w["source"] in ("GDACS", "IARU Region 1", "Hurricane Watch Net")],
           asked), ([], [], []))
    client.post("/api/settings", json={"clock_fetch": False, "clock_gdacs": True, "clock_notices": True})


SERVE = """
import sys
sys.path.insert(0, %(root)r); sys.path.insert(0, %(tests)r)
import test_clock_gdacs_notices as T     # it isolates the state first, as it must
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
  for (let i = 0; i < 100 && !(window.ckFitted && ckAlerts && ckAlerts.items && ckAlerts.items.some(x => x.kind === 'gdacs')
                              && ckAlerts.items.some(x => x.kind === 'net')); i++) {
    if (i % 8 === 7) await loadAlerts();
    await nap();
  }
  const el = document.getElementById('ck-alerts');
  resolve(JSON.stringify({fitted: window.ckFitted, amber: el.classList.contains('ck-alert-2'),
    title: el.querySelector('h2').textContent, text: el.querySelector('.body').innerText,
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
            {"clock_fetch": True, "location": {"lat": PEQUOT[0], "lon": PEQUOT[1], "short": "Example QTH",
                                               "grid": "EN26"}}).encode(),
            headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
        urllib.request.urlopen(req, timeout=10).read()
        got = json.loads(_browser.evaluate(base + "/clock", LOOK, width=1920, height=1080, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
        text = got.get("text") or ""
        check("the panel at the top of the column, amber, called what it is",
              ((got.get("fitted") or [None])[0], got.get("amber"), got.get("title")),
              ("ck-alerts", True, "Alerts: someone may need a station"))
        check("  Melissa's line with GDACS's color, the IARU's post and the net's own sentence",
              ("Hurricane Melissa, Category 5, NHC, GDACS red: watches or warnings out" in text,
               "Radio Club of Honduras requests protection for emergency frequencies" in text,
               "Hurricane Watch Net: “The Net is Active on 14.325.00 MHz (USB)”; "
               "HWN Alert Level 5 - Catastrophic Response Mode" in text), (True, True, True))
        check("  nothing asked of anywhere but the unit, by the page", got.get("away"), [])
    finally:
        server.terminate()
        server.wait(timeout=10)


def main():
    reading()
    asking()
    tiers()
    route()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
