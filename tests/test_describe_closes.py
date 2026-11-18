#!/usr/bin/env python3
"""Describing this unit to the network leaves no database connection open.

    python3 tests/test_describe_closes.py

`_describe_this_unit()` is what the neighbourhood announcer sends, and it is
also asked for every announcement the listener hears - this unit's own
broadcast included. That is several calls a minute, all day, on a unit that
nobody is touching.

It opened a database connection and never closed it. Each connection holds
two files open (the database and its write-ahead log), so a kiosk reached
its limit of open files in under half an hour. After that it could open
neither its database ("unable to open database file", every twenty seconds
in the log) nor the browser's next connection, and every page change spun
for ever. No test caught it because nothing short of hundreds of calls
shows it, and a fresh process is far from any limit.

So this calls it a few hundred times and proves two things: every
connection it opened was closed, and (where the operating system can say)
the count of open files did not climb.
"""
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _isolate  # noqa: E402,F401  - before anything from elmer
from elmer import app as elmer_app  # noqa: E402
from elmer import db  # noqa: E402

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


def main():
    opened = []
    real_connect = db.connect

    def tracking_connect(*args, **kwargs):
        conn = real_connect(*args, **kwargs)
        opened.append(conn)
        return conn

    print("\n-- describing this unit, over and over --")
    db.connect = tracking_connect
    try:
        described = elmer_app._describe_this_unit()        # warm every cache first
        before = open_files()
        for _ in range(CALLS):
            elmer_app._describe_this_unit()
        after = open_files()
    finally:
        db.connect = real_connect

    check("it still describes the unit", bool(described.get("unit")), True)
    check("it opened the database to do it", len(opened) > CALLS, True)
    check("connections it left open",
          sum(1 for c in opened if not is_closed(c)), 0)
    if before is not None:
        # A little slack for a log rotation or a lazy import; a leak is
        # two files a call, six hundred here.
        grew = after - before
        print(f"  open files: {before} before, {after} after {CALLS} calls")
        check("open files did not climb", grew < 10, True)
    else:
        print("  (open files not countable on this platform; the closed check covers it)")

    print()
    if FAILS:
        print(f"{len(FAILS)} FAILED: {', '.join(FAILS)}")
        return 1
    print("all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
