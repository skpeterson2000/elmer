#!/usr/bin/env python3
"""A day out, a spot from the field, and where a summit's zone is.

    python3 tests/test_outing.py

The plan is somebody's Saturday, and what it says has to be true of the
Saturday rather than of now: the sun at the second park at the hour they
get there, the bands from that park at that hour, and above all the end of
the UTC day, which in the Americas falls in the early evening and splits a
POTA activation in two without anybody noticing. So this proves the sun
and the UTC day against a stop whose answers are known, that the bands are
asked of the stop's position and hour rather than the QTH's, and that the
plan read back from the database days later is the same plan.

Then the two things that leave the unit or come from outside it. A spot
goes to POTA only on the second press - the first shows what would go and
sends nothing - and carries the activator, the park, the frequency, the
mode and a comment, and nothing else. A spot that cannot be sent is said
in words. Nothing here touches the network: the spot's request and the
weather are caught before they leave.
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _isolate  # noqa: E402,F401  - before anything from elmer

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}"
          + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


SNAP = {"ok": True, "sfi": 150.0, "k_index": 2.0, "hmf2": 300.0}


def main():
    from elmer import db, logbook, outing, propagation, spotlog, weather, programs
    conn = db.connect()

    print("\n-- the plan is kept, and checked --")
    at = datetime(2026, 11, 29, 21, 0, tzinfo=timezone.utc)      # 3 pm Central
    kept = outing.save(conn, {"stops": [
        {"ref": "us-0690", "at": at.isoformat(), "hours": 4},
        {"ref": "US-0001", "at": "2026-11-30T14:00:00Z", "hours": 1.5}]})
    check("two stops, references upper-cased", [s["ref"] for s in kept["stops"]], ["US-0690", "US-0001"])
    check("  times kept in UTC", kept["stops"][0]["at"], "2026-11-29T21:00:00Z")
    for bad, why in (({"stops": [{"ref": "nowhere", "at": at.isoformat()}]}, "a reference"),
                     ({"stops": [{"ref": "US-0690"}]}, "a time"),
                     ({"stops": [{"ref": "US-0690", "at": at.isoformat(), "hours": 30}]}, "sane hours")):
        try:
            outing.save(conn, bad)
            check(f"a stop without {why} is refused", False, True)
        except outing.Refused:
            check(f"a stop without {why} is refused", True, True)
    check("  and the plan that was there is untouched", len(outing.plan(conn)["stops"]), 2)

    print("\n-- read back days later, it is the same plan --")
    conn.close()
    conn = db.connect()
    check("the stops survive the database", [s["ref"] for s in outing.plan(conn)["stops"]], ["US-0690", "US-0001"])
    db.kv_set(conn, outing.KEY, "not a plan")
    check("a plan that is not one reads as empty, not as a fault", outing.plan(conn)["stops"], [])
    outing.save(conn, {"stops": [{"ref": "US-0690", "at": at.isoformat(), "hours": 4},
                                 {"ref": "US-0001", "at": "2026-11-30T14:00:00Z", "hours": 1.5}]})

    print("\n-- what is said about each stop is about that stop, at that hour --")
    asked = []
    real_outlook = propagation.outlook

    def outlook(mhz, lat, lon, sfi, k, **kw):
        asked.append((round(lat, 2), round(lon, 2), kw.get("start")))
        return real_outlook(mhz, lat, lon, sfi, k, **kw)

    propagation.outlook = outlook
    try:
        here = {"lat": 46.6, "lon": -94.3, "label": "Pequot Lakes"}
        d = outing.describe(conn, here, SNAP, now=at - timedelta(days=1))
    finally:
        propagation.outlook = real_outlook
    first, second = d["stops"]
    check("the first stop is named from the held list", first["name"], "Padre Island National Seashore")
    check("  its leg is from the start, southward", (first["leg"]["from"], 150 < first["leg"]["bearing"] < 220),
          ("Pequot Lakes", True))
    check("  the second leg is from the first stop", second["leg"]["from"], "US-0690")
    check("the bands are asked of the park, not the QTH", (27.28, -97.39) in {(a, b) for a, b, _ in asked}, True)
    check("  at the hour of the stop", any(w == at for _a, _b, w in asked), True)
    check("  best first", [b["score"] for b in first["bands"]] == sorted((b["score"] for b in first["bands"]),
                                                                       reverse=True), True)
    check("  and never CB or 6 m", {"11m", "6m"} & {b["band"] for b in first["bands"]}, set())
    sun = first["sun"]
    check("the sun is up at 3 pm on Padre Island", sun["up"], True)
    sets = datetime.fromisoformat(sun["sets"].replace("Z", "+00:00"))
    check("  and sets a little after 5:30 pm Central", (23, 30) <= (sets.hour, sets.minute) <= (23, 45), True)
    check("  so a four-hour stop ends in the dark", sun["dark_before_end"], True)
    check("the four-hour stop runs past 0000 UTC", first["utc_day"]["at"], "2026-11-30T00:00:00Z")
    check("  three hours in", first["utc_day"]["minutes_in"], 180)
    check("the morning stop does not", second["utc_day"], None)
    check("nothing fetched, so no weather", first["weather"], None)
    check("with no space weather, the bands say so rather than guess",
          outing.describe(conn, here, None)["stops"][0]["bands"], None)

    print("\n-- packing fetches, and only when pressed --")
    calls = {"lookup": 0, "weather": 0, "trip": 0}
    real = (programs.lookup, weather.at_hour)
    from elmer import trip
    real_trip = trip.prepare

    def fake_lookup(ref, refresh=False):
        calls["lookup"] += 1
        return {"ok": True, "ref": ref}

    def fake_weather(lat, lon, when):
        calls["weather"] += 1
        if lat > 40:
            raise OSError("no route")
        return {"temperature_f": 68, "wind_mph": 12, "wind_from": "SE", "sky_text": "Sunny", "rain_chance": 0.1}

    def fake_trip(where, radius_km=None, progress=None):
        calls["trip"] += 1
        return True, "prepared", {"have": ["12 towns"], "missing": []}

    programs.lookup, weather.at_hour, trip.prepare = fake_lookup, fake_weather, fake_trip
    try:
        outing.describe(conn, here, SNAP)
        check("describing fetched nothing", calls, {"lookup": 0, "weather": 0, "trip": 0})
        lines = outing.pack(conn)
    finally:
        programs.lookup, weather.at_hour = real
        trip.prepare = real_trip
    check("packing asked for each stop's record", calls["lookup"], 2)
    check("  and each stop's weather", calls["weather"], 2)
    check("  and the area around the first stop, once", calls["trip"], 1)
    check("a stop whose weather could not be had is said", any("could not be fetched" in x for x in lines), True)
    p = outing.plan(conn)
    check("the weather that came is kept with the plan", sorted(p["weather"]), ["US-0690"])
    check("  and the plan says when it was packed", bool(p["packed"]), True)
    outing.save(conn, {"stops": [{"ref": "US-0001", "at": "2026-11-30T14:00:00Z"}]})
    check("dropping a stop drops its weather", outing.plan(conn)["weather"], {})

    print("\n-- the summit's zone, from a GPS height --")
    summit = {"lat": 39.5, "lon": -105.5, "alt_m": 3000}
    z = logbook.zone(summit, {"lat": 39.5005, "lon": -105.5, "alt_m": 2985, "source": "gps"})
    check("fifteen meters below the top is inside the usual zone", (z["below_m"], z["inside"]), (15, True))
    z = logbook.zone(summit, {"lat": 39.5005, "lon": -105.5, "alt_m": 2900, "source": "phone"})
    check("a hundred below is not", (z["below_m"], z["inside"]), (100, False))
    z = logbook.zone(summit, {"lat": 40.5, "lon": -105.5, "alt_m": 2995})
    check("a fix a hundred kilometers away says nothing about the zone", (z["far"], z["inside"]), (True, False))
    check("no height in the fix, nothing said", logbook.zone(summit, {"lat": 39.5, "lon": -105.5, "alt_m": None}),
          None)

    print("\n-- a spot: shown first, sent on the second press, and nothing else in it --")
    from elmer.app import app
    sent = []

    class Answer:
        status = 200

        def read(self, n=-1):
            return b'{"ok": true}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(request, timeout=None):
        sent.append((request.full_url, request.get_method(), json.loads(request.data.decode())))
        return Answer()

    client = app.test_client()
    client.set_cookie("elmer_user", "1")
    client.post("/api/logbook/start", json={"program": "pota", "refs": "US-0690, US-0001", "my_call": "K0DEMO"})
    import urllib.request
    real_urlopen = urllib.request.urlopen
    urllib.request.urlopen = fake_urlopen
    try:
        shown = client.post("/api/logbook/spot", json={"freq_khz": "14285.0", "mode": "ssb", "comment": "5 W"})
        check("the first press sends nothing", sent, [])
        check("  and shows what would go", shown.get_json()["spot"],
              {"activator": "K0DEMO", "spotter": "K0DEMO", "frequency": "14285", "reference": "US-0690",
               "mode": "SSB", "source": "ELMER", "comments": "5 W n-fer: US-0690 US-0001"})
        client.post("/api/logbook/spot", json={"freq_khz": "14285", "mode": "SSB", "comment": "5 W", "send": True})
        check("the second press sends it, to POTA's spot list",
              [(u, m) for u, m, _b in sent], [("https://api.pota.app/spot", "POST")])
        check("  with exactly those fields", sorted(sent[0][2]),
              ["activator", "comments", "frequency", "mode", "reference", "source", "spotter"])

        def no_route(request, timeout=None):
            raise OSError("network is unreachable")

        urllib.request.urlopen = no_route
        got = client.post("/api/logbook/spot", json={"freq_khz": "14285", "mode": "SSB", "send": True}).get_json()
        check("no route is said in words, not a fault", (got["sent"], "not sent" in got["message"]), (False, True))
        bad = client.post("/api/logbook/spot", json={"freq_khz": "13000", "mode": "SSB", "send": True})
        check("a frequency off the bands is refused before anything goes", bad.status_code, 400)
    finally:
        urllib.request.urlopen = real_urlopen
    client.post("/api/logbook/start", json={"program": "sota", "refs": "W0D/BB-001", "my_call": "K0DEMO"})
    refused = client.post("/api/logbook/spot", json={"freq_khz": "14285", "mode": "SSB", "send": True})
    check("there is no spotting to SOTA", refused.status_code, 400)

    print("\n-- the reach map from a park, at the hour of the stop --")
    real_snapshot = propagation.snapshot
    propagation.snapshot = lambda lat=None, lon=None, force=False: dict(SNAP, muf=18.0, fof2=6.0, elevation_used=30.0)
    seen = {}
    real_reach = propagation.reach_map

    def reach(mhz, lat, lon, snap, **kw):
        seen.update(lat=round(lat, 2), lon=round(lon, 2), when=kw.get("when"))
        return {"cells": []}

    propagation.reach_map = reach
    try:
        s = db.get_profile(conn)["settings"]
        s["location"] = {"lat": 46.6, "lon": -94.3, "grid": "EN26"}
        db.save_settings(conn, s)
        got = client.get("/api/bandplan/reach?band=20m&at=us-0690&when=2026-11-29t21:00:00z")
        check("drawn from the park", (got.status_code, seen.get("lat"), seen.get("lon")), (200, 27.28, -97.39))
        check("  at the stop's hour", seen.get("when"), at)
        check("  and says so", got.get_json()["from_ref"], "US-0690")
        check("a reference nobody holds is refused", client.get("/api/bandplan/reach?band=20m&at=US-99999").status_code,
              404)
    finally:
        propagation.snapshot = real_snapshot
        propagation.reach_map = real_reach
    conn.close()

    print("\n" + ("FAILED: " + ", ".join(FAILS) if FAILS else "all good"))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
