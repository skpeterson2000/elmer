#!/usr/bin/env python3
"""Work that runs all day leaves no database connection open behind it.

    python3 tests/test_connections_close.py

Each connection ELMER leaves open holds two files: the database and its
write-ahead log. A kiosk has a limit on open files, often 1,024. When it
reaches it, it can open neither its database ("unable to open database
file" in the log) nor the browser's next connection, and every page change
spins for ever. Nothing short of hundreds of calls shows this, and a fresh
process is far from any limit, so no ordinary test caught it.

Three places did it:

- Describing this unit to the network. That runs for every announcement
  sent and every one heard, this unit's own broadcast included: several a
  minute on a unit nobody is touching. A kiosk left open locked up in under
  half an hour.
- The check that asks who is at the controls, which runs before every page
  of somebody's, and the /who page itself. A stress test of 25,000 page
  loads left over 700 connections waiting for the garbage collector.
- The self-check's database-reading checks, which the dashboard runs
  through /api/doctor: about nine connections each time.

Each is run here a few hundred times, and two things are proved: every
connection opened was closed, and (where the operating system can say)
the count of open files did not climb. The self-check's network checks are
left out on purpose; a test does not touch the network.
"""
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _isolate  # noqa: E402,F401  - before anything from elmer
from elmer import app as elmer_app  # noqa: E402
from elmer import db, diagnostics  # noqa: E402

FAILS = []
CALLS = 300


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}"
          + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


def open_files():
    """How many files this process has open, or None where that cannot be
    read cheaply (Windows): the closed-connection check covers it there."""
    fd_dir = Path("/proc/self/fd")
    if fd_dir.is_dir():
        return len(os.listdir(fd_dir))
    return None


def is_closed(conn):
    try:
        conn.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return True
    return False


def hammer(title, once, calls=CALLS):
    """Run `once` many times, and say whether it left anything open."""
    print(f"\n-- {title}, {calls} times --")
    opened = []
    real_connect = db.connect

    def tracking_connect(*args, **kwargs):
        conn = real_connect(*args, **kwargs)
        opened.append(conn)
        return conn

    db.connect = tracking_connect
    try:
        first = once()                      # warm every cache first
        before = open_files()
        for _ in range(calls):
            once()
        after = open_files()
    finally:
        db.connect = real_connect

    check("it opened the database", len(opened) >= calls, True)
    check("connections it left open", sum(1 for c in opened if not is_closed(c)), 0)
    if before is not None:
        # A little slack for a log rotation or a lazy import; a leak is
        # two files a call, hundreds here.
        print(f"  open files: {before} before, {after} after")
        check("open files did not climb", after - before < 10, True)
    return first


def main():
    described = hammer("describing this unit to the network", elmer_app._describe_this_unit)
    check("it still describes the unit", bool(described.get("unit")), True)

    client = elmer_app.app.test_client()
    home = hammer("a page of somebody's (the who-is-it check runs first)",
                  lambda: client.get("/").status_code)
    check("the page still opens", home, 200)
    who = hammer("the page that asks who is at the controls",
                 lambda: client.get("/who").status_code)
    check("it still opens", who, 200)

    checks = (diagnostics.check_accounts, diagnostics.check_manual,
              diagnostics.check_net_role, diagnostics.check_op25,
              diagnostics.check_start, diagnostics.check_towerwitch_service)

    def self_check():
        for one in checks:
            one()
    hammer("the self-check's database checks", self_check, calls=50)

    print()
    if FAILS:
        print(f"{len(FAILS)} FAILED: {', '.join(FAILS)}")
        return 1
    print("all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
