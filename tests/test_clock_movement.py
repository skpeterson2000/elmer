#!/usr/bin/env python3
"""The radar's last three hours and the cloud's last eight, played in a loop.

    python3 tests/test_clock_movement.py

What is being proved, and why:

- Scott asked for the radar and the clouds to show movement (2026-12-06):
  the radar's last three hours a picture every twenty minutes, the cloud's
  every hourly picture NOAA keeps, played round and round while the screen
  is up, behind a Show movement switch that is on as it comes.
- The radar's pictures are the ones nearest :00, :20 and :40 UTC, fixed
  clock times, not counted back from the newest: when a newer picture
  comes, every mark already held stays held, and only what is new is asked
  for. Counted from the newest, every mark would move and the whole three
  hours be asked for again each time.
- The past pictures are asked for exactly as the newest is - the whole
  region's, or the whole world's, with only the time added - so nothing
  about where the station is goes with them. They are asked for behind the
  page, not while the unit is busy with somebody, and one that fails
  leaves those held to play and a line in the log.
- The newest, when it is passed, is kept as a past picture rather than
  asked for again; those no longer in the window are let go; and with the
  switch off, all of them are, and none is asked for.
- The routes list the pictures held and serve each one asked for by time,
  and nothing else: a time not held is a 404, never a path.
- In a real browser the clock plays them oldest first, half a second each,
  holds the newest two seconds, and goes round again; the time of the
  picture showing is at the top of the map, with "the newest" on the last;
  and the words stay where the newest picture put them as it moves.

Nothing here touches the network: every fetch is stubbed.
"""
import io
import json
import logging
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).resolve().parent / "data"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer
import _browser  # noqa: E402

FAILS = []
LA = (34.11, -118.33)
CAPS = ('<WMS_Capabilities><Capability><Layer><Name>x</Name>'
        '<Dimension name="time" default="%s" units="ISO8601" nearestValue="1">%s</Dimension>'
        '</Layer></Capability></WMS_Capabilities>')


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def every(start, end, minutes):
    """nowCOAST's times: one every `minutes` from start to end."""
    out, t = [], start
    while t <= end:
        out.append(iso(t))
        t += timedelta(minutes=minutes)
    return out


def caps(times):
    return CAPS % (times[-1], ",".join(times))


def radar_png(shift=0):
    """A lower-48 picture, 4000 by 2000, transparent but for a disk of rain
    near Los Angeles, `shift` hundredths of a degree further east each
    picture."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (4000, 2000), (0, 0, 0, 0))
    lon, lat = -117.9 + shift * 0.05, 34.4
    x, y = (lon + 130.0) / 70.0 * 4000, (55.0 - lat) / 35.0 * 2000
    ImageDraw.Draw(im).ellipse((x - 9, y - 9, x + 9, y + 9), fill=(40, 200, 60, 255))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def parsing():
    from elmer import radar
    print("\n-- the times nowCOAST keeps --")
    check("a list, oldest first, as written",
          radar.all_times(caps(["2026-12-06T01:04:00.000Z", "2026-12-06T01:00:00.000Z"])),
          ["2026-12-06T01:00:00.000Z", "2026-12-06T01:04:00.000Z"])
    check("  a start/end/period spelled out",
          radar.all_times(CAPS % ("x", "2026-12-06T01:00:00Z/2026-12-06T02:00:00Z/PT20M")),
          ["2026-12-06T01:00:00.000Z", "2026-12-06T01:20:00.000Z", "2026-12-06T01:40:00.000Z",
           "2026-12-06T02:00:00.000Z"])
    check("  none, or another dimension only, is none",
          (radar.all_times(""), radar.all_times('<Dimension name="elevation">0,1</Dimension>')), ([], []))


def choosing():
    from elmer import radar
    print("\n-- the radar's marks: :00, :20 and :40, the last three hours --")
    start = datetime(2026, 12, 5, 18, 1, 30, tzinfo=timezone.utc)
    held = every(start, datetime(2026, 12, 6, 2, 13, 30, tzinfo=timezone.utc), 4)
    got = radar.marks(held)
    want_marks = [datetime(2026, 12, 5, 23, 20, tzinfo=timezone.utc) + timedelta(minutes=20 * i) for i in range(9)]
    check("ten pictures: nine marks from 23:20 to 02:00 and the newest, 02:13:30", (len(got), got[-1]),
          (10, "2026-12-06T02:13:30.000Z"))
    stamps = [datetime.fromisoformat(t.replace("Z", "+00:00")) for t in got[:-1]]
    check("  each the one held nearest its mark", all(
        min(held, key=lambda t: abs(datetime.fromisoformat(t.replace("Z", "+00:00")) - m)) == t
        for m, t in zip(want_marks, got)), True)
    check("  and within two minutes of it", max(abs((s - m).total_seconds()) for s, m in zip(stamps, want_marks)),
          90.0)
    later = radar.marks(held + every(start + timedelta(hours=8, minutes=16), start + timedelta(hours=8, minutes=32), 4))
    check("a newer picture, 02:33:30: the marks held stay held, the first goes, 02:20 comes",
          (sorted(set(got[:-1]) - set(later)), sorted(set(later) - set(got)), later[-1]),
          (["2026-12-05T23:21:30.000Z"], ["2026-12-06T02:21:30.000Z", "2026-12-06T02:33:30.000Z"],
           "2026-12-06T02:33:30.000Z"))
    gap = radar.marks([t for t in held if not t.startswith("2026-12-06T00")])
    check("  an hour missing from what nowCOAST keeps: 23:57:30 stands for 00:00, within ten minutes of it, "
          "and 00:20 and 00:40 are left out, not filled with a picture far from them",
          (len(gap), "2026-12-05T23:57:30.000Z" in gap, [t for t in gap if t.startswith("2026-12-06T00")]),
          (8, True, []))


class Asked:
    """A stub for nowCOAST: the capabilities given, a picture for any time,
    and every map asked for, by its time."""

    def __init__(self, times, body):
        self.times, self.body, self.maps, self.fail = times, body, [], set()

    def __call__(self, url, gzip_ok=False):
        if "GetCapabilities" in url:
            return caps(self.times).encode()
        when = re.search(r"time=([^&]+)", url).group(1)
        check_box = "bbox=20.0,-130.0,55.0,-60.0" in url or "bbox=-90,-180,90,180" in url
        if not check_box:
            raise AssertionError("a picture asked for some other box: " + url)
        self.maps.append(when)
        if when in self.fail:
            raise OSError("timed out")
        return self.body(when) if callable(self.body) else self.body


def radar_filling():
    from elmer import activity, radar
    print("\n-- the radar's past pictures, asked for and kept --")
    radar._start = lambda job, *a: job(*a)          # the fill in line, not behind
    radar.MOVE_PAUSE_S = 0
    conus = radar.REGIONS[0]
    start = datetime(2026, 12, 5, 18, 1, 30, tzinfo=timezone.utc)
    stub = Asked(every(start, datetime(2026, 12, 6, 2, 13, 30, tzinfo=timezone.utc), 4), radar_png())
    radar._get = stub
    now = datetime(2026, 12, 6, 2, 20, tzinfo=timezone.utc).timestamp()
    got = radar.current(conus, now, movement=True)
    check("on: the newest and nine past pictures asked for, the whole region each, the newest first",
          (got["ok"], len(stub.maps), stub.maps[0]), (True, 10, "2026-12-06T02:13:30.000Z"))
    check("  and held to play, oldest first, none still to come", (radar.frames(conus), radar.filling(conus)),
          (radar.marks(stub.times), False))
    check("  in a folder of the region's, a file each", len(list((radar.STORE / "conus-frames").glob("*.png"))), 9)
    stub.maps.clear()
    radar.current(conus, now + 300, movement=True)
    check("five minutes on, nothing asked", stub.maps, [])
    stub.times.append("2026-12-06T02:17:30.000Z")
    stub.times.append("2026-12-06T02:21:30.000Z")
    radar.current(conus, now + 600, movement=True)
    check("ten minutes on, a newer picture: only it is asked for", stub.maps, ["2026-12-06T02:21:30.000Z"])
    stub.maps.clear()
    stub.times += every(start + timedelta(hours=8, minutes=24), start + timedelta(hours=8, minutes=32), 4)
    radar.current(conus, now + 1200, movement=True)
    check("  and the next: 02:21:30 is the 02:20 mark now, kept when it was passed, not asked for again",
          stub.maps, ["2026-12-06T02:33:30.000Z"])
    check("  the frames are the new marks, and the one out of the window let go",
          (radar.frames(conus) == radar.marks(stub.times),
           radar._frame_path("conus", "2026-12-05T23:21:30.000Z").exists()), (True, False))
    def again():
        radar._state["conus"]["fetched"] = radar._state["conus"]["tried"] = 0.0
    lost = radar.frames(conus)[2]
    radar._frame_path("conus", lost).unlink()
    real_busy = activity.busy
    activity.busy = lambda *a, **k: "a mock exam"
    stub.maps.clear()
    again()
    radar.current(conus, now + 1300, movement=True)
    activity.busy = real_busy
    check("busy with a mock exam: the capabilities only, no past picture", stub.maps, [])
    check("  the one missing is left out of the loop meanwhile, and still to come",
          (lost in radar.frames(conus), radar.filling(conus)), (False, True))
    stub.fail.add(lost)
    again()
    logs = io.StringIO()
    handler = logging.StreamHandler(logs)
    logging.getLogger("elmer").addHandler(handler)
    radar.current(conus, now + 1400, movement=True)
    logging.getLogger("elmer").removeHandler(handler)
    check("a past picture that fails: those held still play, and the log says so",
          (len(radar.frames(conus)), "did not answer for the picture" in logs.getvalue()),
          (len(radar.marks(stub.times)) - 1, True))
    stub.fail.clear()
    stub.maps.clear()
    again()
    radar.current(conus, now + 1500, movement=True)
    check("  and the next look asks for it again", stub.maps, [lost])
    stub.maps.clear()
    got = radar.current(conus, now + 1600, movement=False)
    check("off: no past picture held, none listed, nothing asked",
          (list((radar.STORE / "conus-frames").glob("*.png")), radar.frames(conus), stub.maps, got["ok"]),
          ([], [], [], True))
    radar._state.clear()
    check("  and so after a restart", radar.frames(conus), [])
    radar.current(conus, now + 1800, movement=True)
    check("on again: the capabilities read at once, not at the next ten minutes, and the three hours asked",
          len(stub.maps), len(radar.marks(stub.times)) - 1)
    radar._state.clear()
    check("  after a restart the pictures held still play", radar.frames(conus), radar.marks(stub.times))


def clouds_filling():
    from elmer import clouds
    print("\n-- the clouds' past pictures --")
    clouds._start = lambda job, *a: job(*a)
    clouds.MOVE_PAUSE_S = 0
    mosaic = (DATA / "clouds_mosaic.jpg").read_bytes()
    start = datetime(2026, 12, 5, 19, 0, tzinfo=timezone.utc)
    stub = Asked(every(start, start + timedelta(hours=9), 60), mosaic)
    clouds._get = stub
    now = (start + timedelta(hours=11)).timestamp()
    clouds.current(now, movement=True)
    check("on: the newest and the seven before it, eight in all, the whole world each",
          (len(stub.maps), clouds.frames()), (8, stub.times[-8:]))
    past = clouds.frames()[0]
    layer = clouds.layer(past)
    check("a past picture's layer of cloud is made once and kept beside it",
          (clouds._frame_path(past, ".png").read_bytes() == layer, clouds.layer(past) == layer), (True, True))
    stub.times.append(iso(start + timedelta(hours=10)))
    stub.maps.clear()
    clouds.current(now + 1300, movement=True)
    check("a newer one: only it asked for, the oldest let go, its layer too",
          (stub.maps, clouds._frame_path(past).exists(), clouds._frame_path(past, ".png").exists(),
           clouds.frames() == stub.times[-8:]), ([stub.times[-1]], False, False, True))
    stub.maps.clear()
    clouds.current(now + 2600, movement=False)
    check("off: none held, none asked", (list((clouds.STORE / "frames").iterdir()), clouds.frames(), stub.maps),
          ([], [], []))


def routes():
    from elmer import app as appmod, clouds, radar
    print("\n-- the routes and the switch --")
    start = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(hours=5)
    times = every(start, start + timedelta(hours=5), 4)
    radar._get = Asked(times, lambda when: radar_png(times.index(when) if when in times else 0))
    cloud_times = every(start, start + timedelta(hours=5), 60)
    clouds._get = Asked(cloud_times, (DATA / "clouds_mosaic.jpg").read_bytes())
    for mod in (radar, clouds):
        mod._state.clear() if mod is radar else mod._state.update(time=None, fetched=0.0, tried=0.0, error=None,
                                                                   failing_since=None, loaded=False, frames=None)
    client = appmod.app.test_client()
    client.set_cookie("elmer_user", "1")
    client.post("/api/settings", json={"location": {"lat": LA[0], "lon": LA[1], "short": "Los Angeles", "grid": "DM04"},
                                       "clock_fetch": True})
    page = client.get("/clock").get_data(as_text=True)
    data = json.loads(re.search(r'id="ck-data">(.*?)</script>', page, re.S).group(1))
    check("Show movement is on as it comes", data["movement"], True)
    r = client.get("/api/clock/radar").get_json()
    check("the radar lists the pictures held to play, oldest first, the newest last",
          (r["frames"] == radar.marks(times), len(r["frames"]) >= 9, r["frames"][-1] == r["time"]), (True, True, True))
    newest = client.get("/api/clock/radar.png")
    old = client.get("/api/clock/radar.png?time=" + r["frames"][0])
    check("  a past one's view is served by its time, and it is not the newest's",
          (old.status_code, old.mimetype, old.data != newest.data), (200, "image/png", True))
    check("  a time not held is a 404, and so is a path",
          (client.get("/api/clock/radar.png?time=2026-01-01T00:00:00.000Z").status_code,
           client.get("/api/clock/radar.png?time=../../profile").status_code), (404, 404))
    c = client.get("/api/clock/clouds").get_json()
    check("the clouds list theirs", (len(c["frames"]), c["frames"][-1] == c["time"]), (6, True))
    check("  each served as a layer, and a time not held is a 404",
          (client.get("/api/clock/clouds.png?time=" + c["frames"][0]).mimetype,
           client.get("/api/clock/clouds.png?time=nope").status_code), ("image/png", 404))
    client.post("/api/settings", json={"clock_radar": False})
    r = client.get("/api/clock/radar").get_json()
    check("the radar screen off: no frames, and none kept", ("frames" in r, radar.frames(radar.REGIONS[0])),
          (False, []))
    client.post("/api/settings", json={"clock_radar": True, "clock_movement": False})
    r, c = client.get("/api/clock/radar").get_json(), client.get("/api/clock/clouds").get_json()
    data = json.loads(re.search(r'id="ck-data">(.*?)</script>', client.get("/clock").get_data(as_text=True),
                                re.S).group(1))
    check("Show movement off: none listed, none kept, and the page told",
          ("frames" in r, "frames" in c, radar.frames(radar.REGIONS[0]), clouds.frames(), data["movement"]),
          (False, False, [], [], False))
    check("  the past picture is a 404 then", client.get("/api/clock/radar.png?time=" + times[-2]).status_code, 404)
    guide = client.get("/clock/guide").get_data(as_text=True)
    check("the switch is on the Station clock page, with what the first fill costs",
          ('data-setting="clock_movement"' in guide, "2.5 MB" in guide, "1.1 MB" in guide), (True, True, True))


SERVE = """
import sys, re
sys.path.insert(0, %(root)r); sys.path.insert(0, %(tests)r)
from datetime import datetime, timedelta, timezone
import test_clock_movement as M           # the fixtures; it isolates the state first, as it must
import test_clock_weather as T
from elmer import app as appmod, clouds, drap, lightning, nwr, ovation, places, propagation, radar, spotlog, wxalerts
import _isolate
_isolate.nothing_outside()
drap._fetch = lambda: (_ for _ in ()).throw(OSError('not in a test'))
propagation.snapshot = lambda *a, **k: {'ok': True, 'k_index': 2, 'sfi': 150, 'fetched': None}
spotlog.live = lambda now=None: {'as_of': None, 'stale': False, 'spots': []}
places.refresh_in_background = lambda *a, **k: None
appmod._prefetch_regional = lambda place: None
radar.MOVE_PAUSE_S = clouds.MOVE_PAUSE_S = 0
_start = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(hours=4)
_times = M.every(_start, _start + timedelta(hours=4), 4)
_pngs = {}
def _radar(when):
    i = _times.index(when) if when in _times else 0
    return _pngs.setdefault(i, M.radar_png(i // 5))
radar._get = M.Asked(_times, _radar)
_clouds = M.every(_start - timedelta(hours=4), _start + timedelta(hours=3), 60)
clouds._get = M.Asked(_clouds, open(%(mosaic)r, 'rb').read())
wxalerts._fetch = lambda area: {'features': []}
nwr._fetch = lambda: (_ for _ in ()).throw(OSError('not in a test'))
_bolts = T.lightning_png(strikes=False)
lightning._get = lambda url, gzip_ok=False: (T.CAPS %% datetime.now(timezone.utc).strftime('%%Y-%%m-%%dT%%H:%%M:00Z')).encode() \\
    if 'GetCapabilities' in url else _bolts
ovation._fetch = lambda: T.ovation_text(datetime.now(timezone.utc))
appmod.app.run(host='127.0.0.1', port=%(port)d, threaded=True, use_reloader=False)
"""

LOOK = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms || 150));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(); return f(); };
  const out = {};
  try {
    // The fill runs behind the page: look again until every picture listed is loaded.
    await until(() => ckRadarImg && ckCloudImg && ckRadar.frames && ckClouds.frames, 20000);
    // The fill is behind the page: while it is, the page says so and asks again itself, sooner than at ten minutes.
    out.asks_again = !ckRadar.filling || !!ckFramesAgain.radar;
    for (let k = 0; k < 40 && (ckRadar.filling || ckClouds.filling || !ckRadar.frames.length); k++) {
      await nap(700); await loadRadar(); await loadClouds();
    }
    out.radar_listed = ckRadar.frames.length; out.clouds_listed = ckClouds.frames.length;
    await until(() => (ckMoving('radar') || []).length === ckRadar.frames.length
                      && (ckMoving('clouds') || []).length === ckClouds.frames.length, 15000);
    const said = () => { const got = [], f = CanvasRenderingContext2D.prototype.fillText;
      CanvasRenderingContext2D.prototype.fillText = function (t, ...a) { got.push(String(t)); return f.call(this, t, ...a); };
      try { drawScreen(); } finally { CanvasRenderingContext2D.prototype.fillText = f; }
      return got.join(' '); };
    const boxes = [], realWords = window.wordsClear;
    window.wordsClear = (...a) => { const b = realWords(...a); boxes.push(b.map(Math.round).join(',')); return b; };
    const play = kind => {
      ckShow(kind); ckMoveStep();
      const seen = [], shown = [], frames = ckMoving(kind);
      out[kind + '_times'] = frames.map(f => f[0]);
      for (let k = 0; k < frames.length; k++) {
        seen.push(ckMoveIndex); shown.push(ckShown(kind, null).src);
        const text = said();
        if (k === 0) out[kind + '_first'] = text;
        if (k === frames.length - 1) out[kind + '_last'] = text;
        ckMoveAt = Date.now() - 600; ckMoveStep();
      }
      out[kind + '_seen'] = seen;
      out[kind + '_distinct'] = new Set(shown).size;
      out[kind + '_newest_src'] = shown[shown.length - 1];
      // At the newest now: half a second is not enough to leave it, two seconds is.
      ckMoveIndex = frames.length - 1; ckMoveAt = Date.now() - 600; ckMoveStep();
      out[kind + '_held'] = ckMoveIndex;
      ckMoveAt = Date.now() - 2100; ckMoveStep();
      out[kind + '_round'] = ckMoveIndex;
    };
    play('radar');
    out.radar_boxes = new Set(boxes).size; boxes.length = 0;
    play('clouds');
    out.cloud_boxes = new Set(boxes).size;
    window.wordsClear = realWords;
    out.radar_ordered = out.radar_times.every((t, i, a) => !i || a[i - 1] < t);
    ckShow('map'); ckMoveStep();
    out.map_index = ckMoveScreen;
    out.away = performance.getEntriesByType('resource').map(e => e.name).filter(u => !u.startsWith(location.origin));
  } catch (e) { out.error = String(e && e.stack || e); }
  resolve(JSON.stringify(out));
})
"""


def in_a_browser():
    print("\n-- in a real browser --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    from elmer import clouds, radar
    for store in (radar.STORE, clouds.STORE):
        if store.exists():
            shutil.rmtree(store)
    port = _browser._free_port()
    script = SERVE % {"root": str(ROOT), "tests": str(Path(__file__).resolve().parent), "port": port,
                      "mosaic": str(DATA / "clouds_mosaic.jpg")}
    server = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(150):
            try:
                urllib.request.urlopen(base + "/api/ping", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        req = urllib.request.Request(base + "/api/settings", data=json.dumps(
            {"location": {"lat": LA[0], "lon": LA[1], "short": "Los Angeles", "grid": "DM04"}, "clock_fetch": True,
             "clock_movement": True, "clock_radar": True}).encode(),
            headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
        urllib.request.urlopen(req, timeout=10).read()
        got = json.loads(_browser.evaluate(base + "/clock", LOOK, width=1280, height=720, settle=1.0,
                                           cookies={"elmer_user": "1"}) or "{}")
    finally:
        server.terminate()
        server.wait(timeout=10)
    if got.get("error"):
        print("        the script threw: " + got["error"])
    n = got.get("radar_listed") or 0
    check("the radar plays every picture listed, nine or more, oldest first, a picture each step",
          (n >= 9, got.get("radar_seen"), got.get("radar_distinct"), got.get("radar_ordered")),
          (True, list(range(n)), n, True))
    check("  the time of the oldest at the top, and 'the newest' on the last only",
          ("the newest" in (got.get("radar_first") or ""), "the newest" in (got.get("radar_last") or "")),
          (False, True))
    check("  with the words saying so", "Moving: the last three hours" in (got.get("radar_first") or ""), True)
    check("  held on the newest past half a second, and round again after two",
          (got.get("radar_held"), got.get("radar_round")), (n - 1, 0))
    check("  the words where the newest picture put them, frame after frame", got.get("radar_boxes"), 1)
    check("the clouds play all eight", (got.get("clouds_listed"), got.get("clouds_seen"), got.get("clouds_distinct")),
          (8, list(range(8)), 8))
    check("  held and round the same way", (got.get("clouds_held"), got.get("clouds_round")), (7, 0))
    check("  the words still", got.get("cloud_boxes"), 1)
    check("the map has no movement", got.get("map_index"), "")
    check("while the past pictures are still coming, the page asks again itself", got.get("asks_again"), True)
    check("nothing was asked of anywhere but the unit", got.get("away"), [])


def main():
    parsing()
    choosing()
    radar_filling()
    clouds_filling()
    routes()
    in_a_browser()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
