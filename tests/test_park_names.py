#!/usr/bin/env python3
"""A park is found by its name, and a state's parks are held only when asked.

    python3 tests/test_park_names.py

Every National Park Service unit ships with ELMER, and a state's parks are
fetched from POTA one state at a time - so a park typed into Make Contact or
a location box can be found with no connection, and an operator who goes to
five states holds five lists, not fifty.

What is being proved:

- A national park is found by name, by enough of its name, or by its POTA
  code, with no network: "Padre Island", "Acadia", "US-0690". A name typed a
  little wrong is read as the nearest park, marked with what was typed.
- Nothing is guessed: "Grand" fits too many parks, and "Springfield" is a
  name of towns, not the Springfield Armory because it is the one park whose
  name holds the word. A town that shares a park's name is the network's to
  answer first - Gettysburg the town, not the battlefield.
- A state park in a state not held is not found, and Make Contact offers to
  hold that state's parks - offered, never fetched without the press.
- Holding a state is one request to POTA for that state's list, kept: a
  park in it is then found by name. "Fetch what is near" does not lose it,
  and letting it go takes it away. The routes are a press from the unit's own
  screen only.
- On the Parks page the held states are shown with their counts, and the
  QTH's own state is offered first. In Make Contact, a park in a state not
  held comes with the button that holds it, and the press holds it.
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
LOCAL = {"REMOTE_ADDR": "127.0.0.1"}
TEXAS = [{"reference": "US-1234", "name": "Goose Island State Park", "latitude": 28.13, "longitude": -96.98,
          "locationDesc": "US-TX", "grid": "EL18", "activations": 50},
         {"reference": "US-1235", "name": "Mustang Island State Park", "latitude": 27.67, "longitude": -97.17,
          "locationDesc": "US-TX", "activations": 80}]


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


def offline(url, params):
    raise OSError("no route to host")


def by_name():
    from elmer import geocode
    print("\n-- national parks, by name, with no connection --")
    geocode._get = offline
    park = lambda q: (lambda g: g and (g.get("short"), g.get("ref"), g.get("read_as")))(geocode.resolve(q))  # noqa: E731
    check("'Padre Island' is the National Seashore", park("Padre Island"),
          ("Padre Island National Seashore", "US-0690", None))
    check("'Acadia'", park("Acadia"), ("Acadia National Park", "US-0001", None))
    check("its POTA code", park("US-0690"), ("Padre Island National Seashore", "US-0690", None))
    check("spelled a little wrong, and said so", park("Yelowstone National Park"),
          ("Yellowstone National Park", "US-0070", "Yelowstone National Park"))
    check("'Grand' fits too many to guess", geocode.resolve("Grand"), None)
    check("'Springfield' is towns, not the Armory", geocode.resolve("Springfield"), None)

    print("\n-- a town that shares a park's name is the network's first --")
    geocode._get = lambda url, params: [{"lat": "39.83", "lon": "-77.23", "name": "Gettysburg", "type": "town",
                                         "display_name": "Gettysburg, Adams County, Pennsylvania"}]
    check("'Gettysburg' online is the town", park("Gettysburg")[:2], ("Gettysburg", None))
    check("  and the battlefield by its name is the park", park("Gettysburg National Military Park")[1], "US-0027")
    geocode._get = offline


def states():
    from elmer import app as appmod, pathto, references
    print("\n-- a state's parks, held only when asked --")
    got = pathto.resolve_to("Goose Island State Park, TX")
    check("a state park in a state not held is not found", got.get("lat"), None)
    check("  and Make Contact is offered Texas to hold", got.get("hold_state"), {"code": "US-TX", "name": "Texas"})
    asked = []
    references._get = lambda url: asked.append(url) or list(TEXAS)
    check("nothing was asked of POTA by the offer", asked, [])
    client = appmod.app.test_client()
    r = client.post("/api/references/state", json={"code": "Texas"}, environ_base={"REMOTE_ADDR": "192.168.1.40"})
    check("holding is refused from anywhere but the unit's own screen", r.status_code, 403)
    r = client.post("/api/references/state", json={"code": "Texas"}, environ_base=LOCAL)
    check("held: one request, for Texas's list", (r.status_code, r.get_json().get("parks"), asked),
          (200, 2, ["https://api.pota.app/location/parks/US-TX"]))
    got = pathto.resolve_to("Goose Island State Park, TX")
    check("  and the park is found by name", (got.get("short"), got.get("ref")), ("Goose Island State Park", "US-1234"))
    check("  without the state too", (pathto.resolve_to("Mustang Island State Park") or {}).get("ref"), "US-1235")
    references.parks_near = lambda *a, **k: []
    references.summits_near = lambda *a, **k: []
    references.fetch(46.6, -94.3, label="here")
    check("'Fetch what is near' keeps the state's list", [s["code"] for s in references.state_counts()], ["US-TX"])
    got = client.get("/api/references/states", environ_base=LOCAL).get_json()
    check("the states held, with their counts", got["held"][0]["parks"], 2)
    r = client.post("/api/references/state", json={"code": "US-TX", "drop": True}, environ_base=LOCAL)
    check("let go, it is gone", (r.get_json()["ok"], references.state_counts()), (True, []))
    check("  and a word that is no state is refused",
          client.post("/api/references/state", json={"code": "Narnia"}, environ_base=LOCAL).status_code, 400)


SERVE = (
    "import sys; sys.path.insert(0, %r)\n"
    "from elmer import app as appmod, geocode, places, references\n"
    "references.OLD_STORE = references.STORE\n"
    "geocode._get = lambda *a, **k: []\n"                  # no network: OpenStreetMap finds nothing
    "references._get = lambda url: %r\n"
    "places.refresh_in_background = lambda *a, **k: None\n"
    "appmod._prefetch_regional = lambda place: None\n"
    "appmod.app.run(host='127.0.0.1', port=%%d, threaded=True, use_reloader=False)" % (str(ROOT), TEXAS))

PAGE = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(50); return f(); };
  const pick = document.getElementById('ac-state-pick');
  await until(() => pick && pick.options.length, 10000);
  const first = pick.value;
  pick.value = 'US-TX';
  document.getElementById('ac-state-hold').click();
  await until(() => document.querySelector('[data-state-drop="US-TX"]'), 10000);
  resolve(JSON.stringify({first: first, held: document.getElementById('ac-states-held').textContent,
                          offered: [...pick.options].some(o => o.value === 'US-TX'),
                          said: document.getElementById('ac-state-say').textContent}));
})
"""


OFFER = """
new Promise(async resolve => {
  const nap = ms => new Promise(r => setTimeout(r, ms));
  const until = async (f, ms) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < ms) await nap(50); return f(); };
  document.getElementById('ro-to').value = 'Goose Island State Park, TX';
  roPath();
  const btn = await until(() => document.querySelector('[data-ro-hold]'), 10000);
  const out = {note_says: document.getElementById('ro-path').textContent.includes("does not hold Texas"),
               button: btn ? btn.textContent : null};
  if (btn) btn.click();
  let held = [];
  await until(async () => false, 0);
  for (let i = 0; i < 100 && !held.length; i++) {
    await nap(100);
    held = ((await (await fetch('/api/references/states')).json()).held || []).map(s => s.code);
  }
  out.held_after = held;
  resolve(JSON.stringify(out));
})
"""


def in_a_browser():
    print("\n-- the Parks page --")
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        return
    port = _browser._free_port()
    server = subprocess.Popen([sys.executable, "-c", SERVE % port], env=dict(os.environ),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/ping", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        req = urllib.request.Request(base + "/api/settings", data=json.dumps({"location": {
            "lat": 46.60, "lon": -94.31, "short": "Pequot Lakes", "grid": "EN36"}}).encode(),
            headers={"Content-Type": "application/json", "Cookie": "elmer_user=1"})
        urllib.request.urlopen(req, timeout=10).read()
        got = json.loads(_browser.evaluate(base + "/activations", PAGE, width=1280, height=900, settle=0.3,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("the QTH's own state is offered first", got.get("first"), "US-MN")
        check("held, Texas is shown with its count", "Texas · 2" in got.get("held", ""), True)
        check("  and no longer offered to hold", got.get("offered"), False)
        check("  and the page says what it held", got.get("said"), "2 parks held for US-TX.")
        # Make Contact, for a park in a state not held: the offer, and the press.
        urllib.request.urlopen(urllib.request.Request(base + "/api/references/state", data=json.dumps(
            {"code": "US-TX", "drop": True}).encode(), headers={"Content-Type": "application/json"}), timeout=10).read()
        got = json.loads(_browser.evaluate(base + "/out", OFFER, width=1280, height=900, settle=0.3,
                                           cookies={"elmer_user": "1"}) or "{}")
        check("Make Contact offers Texas's parks for a park it cannot find there",
              (got.get("note_says"), got.get("button")), (True, "Hold Texas’s parks"))
        check("  and the press holds them", got.get("held_after"), ["US-TX"])
    finally:
        server.terminate()
        server.wait(timeout=10)


def main():
    from elmer import references
    # This checkout's own data/references.json, if a developer has one, is not
    # this test's: hold nothing but what the test holds.
    references.OLD_STORE = references.STORE
    references._held["stamp"] = None
    by_name()
    states()
    in_a_browser()
    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
