#!/usr/bin/env python3
"""The station log: each account's own, counted the way the programs count,
and written the way the programs take it.

    python3 tests/test_logbook.py

An activation is made or lost in the log, and the ways it is lost are all
quiet ones: the tenth contact made at 7:02 pm Central is tomorrow's first,
two of the ten were the same station on the same band and mode, a file
with a length that does not match its text is a file the uploader reads
wrong. So this proves the counting against the programs' rules, the UTC day
against a contact on each side of midnight, and the files byte for byte.

It also proves whose log it is. On a shared unit the log that loads is the
signed-in account's, and nobody else's contacts appear in it, can be
exported from it or deleted through it; removing an account takes its log.
And an activation left open over several days - read back from the
database, not made a moment ago - is still the one contacts go to.
"""
import struct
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


# --- QDataStream, as WSJT-X writes it ---------------------------------------
def u8(v): return struct.pack(">B", v)           # noqa: E704
def u32(v): return struct.pack(">I", v)          # noqa: E704
def i64(v): return struct.pack(">q", v)          # noqa: E704
def u64(v): return struct.pack(">Q", v)          # noqa: E704


def utf8(s):
    b = s.encode("utf-8")
    return u32(len(b)) + b


def qdatetime(when):
    """A QDateTime in UTC: the Julian day, ms since midnight, spec 1."""
    julian = when.date().toordinal() + 1721425
    ms = ((when.hour * 60 + when.minute) * 60 + when.second) * 1000
    return i64(julian) + u32(ms) + u8(1)


def logged(call, when, hz=14_074_000, mode="FT8", grid="FN42", my_call="K0ELM", sent="-10", rcvd="-07"):
    """QSO Logged (5), schema 2, as WSJT-X 2.x sends it."""
    return (u32(0xADBCCBDA) + u32(2) + u32(5) + utf8("WSJT-X") + qdatetime(when + timedelta(seconds=45))
            + utf8(call) + utf8(grid) + u64(hz) + utf8(mode) + utf8(sent) + utf8(rcvd) + utf8("5")
            + utf8("") + utf8("") + qdatetime(when) + utf8("") + utf8(my_call) + utf8("EN34")
            + utf8("") + utf8("") + utf8(""))


def read_adif(text):
    """Every record of an ADI file as a dict, read by the lengths it gives -
    which is how an uploader reads it, so a length that is wrong shows."""
    import re
    body = text.split("<EOH>", 1)[1]
    records, rec, at = [], {}, 0
    tag = re.compile(r"<([A-Za-z_]+)(?::(\d+))?>")
    while True:
        m = tag.search(body, at)
        if not m:
            break
        name, n = m.group(1).upper(), m.group(2)
        if name == "EOR":
            records.append(rec)
            rec = {}
            at = m.end()
            continue
        n = int(n)
        rec[name] = body[m.end():m.end() + n]
        at = m.end() + n
    return records


def main():
    from elmer import db, logbook as L, wsjtx
    conn = db.connect()
    alice = db.add_user(conn, "Alice", "")["id"]
    bob = db.add_user(conn, "Bob")["id"]
    conn.user_id = alice

    print("\n-- reading what was typed --")
    check("a call is upper-cased and trimmed", L.clean_call(" k1abc/p "), "K1ABC/P")
    check("  a word is not a call", L.clean_call("hello"), None)
    check("  a number is not a call", L.clean_call("12345"), None)
    check("the station inside a call", L.base_call("VE3/K1ABC/P"), "K1ABC")
    check("parks and summits are told apart", L.clean_refs("us-1234, w0d/bb-001"), ["US-1234", "W0D/BB-001"])
    try:
        L.clean_refs("US-1234", "sota")
        check("a park refused for a SOTA activation", False, True)
    except L.Refused:
        check("a park refused for a SOTA activation", True, True)
    check("14285 kHz is 20m", L.band_for(14285), "20m")
    check("446000 kHz is 70cm", L.band_for(446000), "70cm")
    check("a frequency outside the bands is none", L.band_for(13000), None)
    now = datetime(2026, 11, 28, 18, 30, tzinfo=timezone.utc)
    check("a time alone is today, UTC", L.when_from("", "1432", now=now),
          datetime(2026, 11, 28, 14, 32, tzinfo=timezone.utc))
    try:
        L.when_from("", "2200", now=now)
        check("a time still to come is refused", False, True)
    except L.Refused as exc:
        check("a time still to come is refused, and says UTC", "UTC" in str(exc), True)

    print("\n-- POTA counts a station again on another band, mode or park --")
    act = L.start(conn, "pota", "US-1234,US-5678", "k1abc", "EN35ld", now=now)
    t0 = datetime(2026, 11, 28, 20, 0, tzinfo=timezone.utc)

    def log(call, band_khz, mode, minutes, **more):
        body = dict(call=call, freq_khz=band_khz, mode=mode, utc=t0 + timedelta(minutes=minutes), **more)
        return L.add(conn, body, now=t0 + timedelta(minutes=minutes))

    _, dupe = log("W1AW", 14285, "SSB", 0)
    check("the first is no duplicate", dupe, None)
    _, dupe = log("W1AW", 14290, "SSB", 1)
    check("  the same station on 20m SSB again is one, though the dial moved", bool(dupe), True)
    _, dupe = log("W1AW", 14290, "FM", 2)
    check("  on 20m FM it counts again: the mode is the mode", dupe, None)
    _, dupe = log("W1AW", 7200, "SSB", 3)
    check("  and on 40m", dupe, None)
    _, dupe = log("W1AW", 14060, "CW", 4)
    check("  and on 20m CW", dupe, None)
    _, dupe = log("W1AW", 14074, "FT8", 5)
    check("  and on 20m FT8", dupe, None)
    _, dupe = log("W1AW/P", 14285, "SSB", 6)
    check("  the call is compared as logged, as POTA's uploader does", dupe, None)
    _, dupe = log("W1AW", 14285, "SSB", 7, their_refs="US-0001")
    check("  and from a park of their own it is a new contact", dupe, None)
    try:
        log("K1ABC/P", 14285, "SSB", 8)
        check("a contact with our own call is refused", False, True)
    except L.Refused:
        check("a contact with our own call is refused", True, True)
    rows = L.contacts(conn, act["id"])
    t = L.tally(act, rows, now=t0)
    check("eight logged, seven counted", (t["days"][0]["contacts"], t["days"][0]["counted"]), (8, 7))
    check("the duplicate is logged and marked", t["days"][0]["dupes"], 1)
    check("POTA asks for ten", t["needs"], 10)

    print("\n-- the UTC day is the program's day, and in Minnesota it ends at six --")
    for i in range(3):
        log(f"K{i}AA", 14285, "SSB", 10 + i)
    # 23:58 UTC and 00:02 UTC: one contact on each side of midnight.
    _, _ = log("N0LAST", 14285, "SSB", 238)
    _, _ = log("N0NEXT", 14285, "SSB", 242)
    rows = L.contacts(conn, act["id"])
    t = L.tally(act, rows, now=t0)
    check("two UTC days", [d["day"] for d in t["days"]], ["2026-11-28", "2026-11-29"])
    check("the first day made its ten", (t["days"][0]["counted"], t["days"][0]["made"]), (11, True))
    check("  the contact after midnight is the next day's first", t["days"][1]["counted"], 1)
    clock = L.clock(datetime(2026, 11, 28, 23, 30, tzinfo=timezone.utc))
    check("half an hour before 0000 UTC is the closing hour",
          (clock["minutes_left"], clock["closing"]), (30, True))
    check("  and at noon it is not", L.clock(datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc))["closing"], False)

    print("\n-- park-to-park: their reference is kept, and never our own --")
    row, _ = log("KX0P2P", 14286, "SSB", 30, their_refs="us-9999, US-1234")
    check("their park is kept, ours dropped", row["their_refs"], ["US-9999"])
    spots = [{"call": "KX0P2P", "ref": "US-9999", "name": "Far Park", "mhz": 14.286, "mode": "SSB", "band": "20 m"}]
    check("a spotted station's park is found from the sample", L.spotted("kx0p2p/p", spots)["ref"], "US-9999")
    check("  and nobody else's", L.spotted("W1AW", spots), None)

    print("\n-- the files POTA takes: one per park, lengths that read back --")
    rows = L.contacts(conn, act["id"])
    files = L.pota_files(act, rows)
    check("a two-fer writes two files", [n for n, _ in files],
          ["K1ABC@US-1234-20261128.adi", "K1ABC@US-5678-20261128.adi"])
    recs = read_adif(files[1][1])
    check("duplicates are left out of the upload", len(recs), len(rows) - 1)
    first = recs[0]
    check("each record names the park it is from", (first["MY_SIG"], first["MY_SIG_INFO"], first["MY_POTA_REF"]),
          ("POTA", "US-5678", "US-5678"))
    check("  and the station", first["STATION_CALLSIGN"], "K1ABC")
    check("  and the date and time", (first["QSO_DATE"], first["TIME_ON"]), ("20261128", "200000"))
    check("  and the frequency in MHz", first["FREQ"], "14.285")
    p2p = [r for r in recs if r["CALL"] == "KX0P2P"][0]
    check("a park-to-park carries their park", (p2p["SIG"], p2p["SIG_INFO"], p2p["POTA_REF"]),
          ("POTA", "US-9999", "US-9999"))
    ft8 = [r for r in recs if r.get("MODE") == "FT8"]
    check("FT8 is written as FT8", len(ft8), 1)

    print("\n-- SOTA: four different stations, and its own CSV --")
    sota = L.start(conn, "sota", "w0d/bb-001", "K1ABC", now=now)
    check("starting a summit ends the park", L.get_activation(conn, act["id"])["ended"] is not None, True)
    for i, call in enumerate(["W1AW", "W1AW/P", "K2BB", "K3CC", "K4DD"]):
        L.add(conn, {"call": call, "band": "40m" if not i else "20m", "freq_khz": 14062.5 if i == 3 else None,
                     "mode": "FT8" if i == 4 else "CW", "utc": t0 + timedelta(minutes=i),
                     "their_refs": "W7A/AA-001" if call == "K4DD" else "",
                     "note": "QRP, 5 W" if call == "K2BB" else ""})
    L.add(conn, {"call": "K6NEXT", "band": "20m", "mode": "CW", "utc": t0 + timedelta(hours=5)})
    rows = L.contacts(conn, sota["id"])
    t = L.tally(sota, rows)
    check("SOTA counts stations: W1AW and W1AW/P are one", t["days"][0]["counted"], 4)
    check("  four makes the points", t["made"], True)
    check("the contacts fall in two UTC days", L.sota_days(rows), ["2026-11-28", "2026-11-29"])
    csv = L.sota_csv(sota, rows)
    lines = csv.split("\r\n")
    check("one line per contact of the first day, CRLF between", len([x for x in lines if x]), 5)
    check("the V2 line, the band from the database's list", lines[0], "V2,K1ABC,W0D/BB-001,28/11/26,2000,7MHz,CW,W1AW,,")
    check("  a dial frequency is written in MHz", lines[3].split(",")[5], "14.0625MHz")
    check("  FT8 is Data", lines[4].split(",")[6], "Data")
    check("  a summit-to-summit names theirs", lines[4].split(",")[8], "W7A/AA-001")
    check("  a note with a comma is quoted", lines[2].split(",", 9)[9], '"QRP, 5 W"')
    check("the second day is its own file", L.sota_csv(sota, rows, "2026-11-29").count("\r\n"), 1)
    check("  named for its day, with no slash", L.sota_file_name(sota, rows, "2026-11-29"),
          "K1ABC@W0D_BB-001-20261129.csv")

    print("\n-- whose log it is --")
    conn.user_id = bob
    check("Bob has no open activation", L.current(conn), None)
    check("  and sees none of Alice's", L.activations(conn), [])
    check("  and cannot read one of hers by id", L.get_activation(conn, act["id"]), None)
    check("  nor delete her contacts", L.remove(conn, rows[0]["id"]), 0)
    L.add(conn, {"call": "W9XYZ", "band": "40m", "mode": "SSB"})
    check("Bob's contact at home is his", len(L.contacts(conn, None)), 1)
    conn.user_id = alice
    check("Alice's contacts at home are still none", len(L.contacts(conn, None)), 0)

    print("\n-- an activation left open for days is still the one --")
    days_ago = (datetime.now(timezone.utc) - timedelta(days=4)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute("UPDATE activation SET started = ? WHERE id = ?", (days_ago, sota["id"]))
    conn.commit()
    conn.close()
    conn = db.connect(user_id=alice)
    again = L.current(conn)
    check("read back from the database, it is open", again and again["id"], sota["id"])
    check("  its reference is a list again", again["refs"], ["W0D/BB-001"])
    row, _ = L.add(conn, {"call": "K5EE", "band": "20m", "mode": "CW"})
    check("  and a contact goes to it", row["activation_id"], sota["id"])

    print("\n-- WSJT-X's logged contacts go to the account that asked --")
    when = datetime(2026, 11, 28, 21, 15, 0, tzinfo=timezone.utc)
    msg = wsjtx.parse(logged("K7FT", when))
    check("QSO Logged is read", (msg["type"], msg["call"], msg["mode"], msg["hz"]), (5, "K7FT", "FT8", 14_074_000))
    check("  with its start time, in UTC", msg["on"], when)
    check("  and the call it was made under", msg["my_call"], "K0ELM")
    check("nobody asked, so it goes nowhere", L.from_wsjtx(msg, connect=db.connect), None)
    L.set_wsjtx_account(conn, bob)
    row = L.from_wsjtx(msg, connect=db.connect)
    check("Bob asked, so it is Bob's", row and row["user_id"], bob)
    check("  as FT8 on 20m, from WSJT-X", (row["band"], row["mode"], row["source"]), ("20m", "FT8", "wsjtx"))
    check("  with the reports", (row["rst_sent"], row["rst_rcvd"]), ("-10", "-07"))
    check("  and none of it in Alice's log", len([r for r in L.contacts(conn, everything=True)
                                                  if r["call"] == "K7FT"]), 0)
    listener = wsjtx.Listener(on_logged=lambda m: None)
    listener.logged(msg)
    check("one that goes nowhere is counted", listener.state["logged_nowhere"], 1)
    bad = wsjtx.Listener(on_logged=lambda m: 1 / 0)
    bad.logged(msg)
    check("one the log refuses does not stop the listener", bad.state["logged_nowhere"], 1)
    zoned = logged("K7FT", when)
    zoned = zoned.replace(qdatetime(when + timedelta(seconds=45)),
                          qdatetime(when + timedelta(seconds=45))[:-1] + u8(3), 1)
    try:
        wsjtx.parse(zoned)
        check("a time zone by name is refused, not guessed", False, True)
    except wsjtx.Malformed:
        check("a time zone by name is refused, not guessed", True, True)

    print("\n-- removing an account takes its log --")
    conn.user_id = bob
    db.remove_user(conn, bob)
    left = conn.execute("SELECT COUNT(*) c FROM qso WHERE user_id = ?", (bob,)).fetchone()["c"]
    check("Bob's contacts are gone with him", left, 0)
    check("  and WSJT-X goes to nobody", L.wsjtx_account(conn), None)
    conn.user_id = alice
    check("Alice's are all still there", len(L.contacts(conn, everything=True)) > 20, True)
    conn.close()

    print("\n-- the page asks who is at the controls, and shows only theirs --")
    from elmer.app import app
    client = app.test_client()
    got = client.get("/logbook")
    check("with two accounts and nobody signed in, the page asks who", got.status_code, 302)
    client.set_cookie("elmer_user", str(alice))
    check("signed in, it opens", client.get("/logbook").status_code, 200)
    state = client.get("/api/logbook").get_json()
    check("Alice's open activation loads", state["activation"]["refs"], ["W0D/BB-001"])
    refused = client.post("/api/logbook/qso", json={"call": "K1ABC", "freq_khz": "7032", "band": "20m",
                                                     "mode": "CW"})
    check("a frequency on the wrong band is refused in words", refused.status_code, 400)
    check("  saying which band it is", "40m" in refused.get_json()["message"], True)
    exported = client.get(f"/api/logbook/export/{act['id']}?ref=US-5678")
    check("her park's file downloads", exported.status_code, 200)
    check("  under POTA's name for it", "K1ABC@US-5678-20261128.adi" in exported.headers["Content-Disposition"], True)
    import os
    kept = Path(os.environ["ELMER_STATE"]) / "logbook" / "K1ABC@US-5678-20261128.adi"
    check("  and a copy is kept on the unit", kept.exists(), True)

    print("\n" + ("FAILED: " + ", ".join(FAILS) if FAILS else "all good"))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
