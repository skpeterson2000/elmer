#!/usr/bin/env python3
"""A new database opened by several at once comes up whole, once.

    python3 tests/test_db_first_open.py

A unit's first moments open its database from more than one place at once -
the server's warm-up and the first page asked for, threads of one process -
and a test's server is the same, which is where it was seen: on a busy
Windows runner a test server's first request answered 500, "database is
locked" in one run, "no such table: exam" in another. A new database was
created a statement at a time, each committed on its own, with its version
set last; a second connection arriving in between saw the tables and
version 0, took it for an old database to be upgraded, and began renaming
tables the first was still creating.

What is being proved: many threads, and several processes, opening the same
brand-new database at the same moment all get a connection, no error, and
one database at the current version with every table in it - many times
over, because a race is a matter of chance.
"""
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer

FAILS = []
ROUNDS = 25
THREADS = 8


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


def whole(path):
    from elmer import db
    conn = db.connect(path)
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    conn.close()
    wanted = {s.split("CREATE TABLE IF NOT EXISTS ", 1)[1].split(" ", 1)[0].split("(", 1)[0]
              for s in db._statements() if s.startswith("CREATE TABLE IF NOT EXISTS ")}
    return version == db.SCHEMA_VERSION and wanted <= tables and not any(t.endswith("_old") for t in tables)


def threads():
    from elmer import db
    print(f"\n-- {THREADS} threads opening a new database at once, {ROUNDS} times --")
    errors, broken = [], 0
    for _ in range(ROUNDS):
        path = Path(tempfile.mkdtemp()) / "elmer.db"
        start = threading.Barrier(THREADS)

        def open_it():
            try:
                start.wait()
                db.connect(path).close()
            except Exception as exc:  # noqa: BLE001 - what went wrong is what is being counted
                errors.append(f"{type(exc).__name__}: {exc}")
        workers = [threading.Thread(target=open_it) for _ in range(THREADS)]
        for w in workers:
            w.start()
        for w in workers:
            w.join(60)
        broken += 0 if whole(path) else 1
    check("every thread got a connection, with no error", sorted(set(errors))[:3], [])
    check("  and every database came up whole, at the current version", broken, 0)


OPEN = """
import sys, time
sys.path.insert(0, %r)
from elmer import db
go = float(sys.argv[2])
while time.time() < go:
    time.sleep(0.001)
db.connect(sys.argv[1]).close()
"""


def processes():
    import time
    print("\n-- four processes opening a new database at once, five times --")
    failed, broken = [], 0
    for _ in range(5):
        path = Path(tempfile.mkdtemp()) / "elmer.db"
        go = time.time() + 1.5
        procs = [subprocess.Popen([sys.executable, "-c", OPEN % str(ROOT), str(path), str(go)],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for _ in range(4)]
        for p in procs:
            _, err = p.communicate(timeout=120)
            if p.returncode:
                failed.append(err.decode("utf-8", "replace").strip().splitlines()[-1:])
        broken += 0 if whole(path) else 1
    check("every process got a connection, with no error", failed[:2], [])
    check("  and every database came up whole", broken, 0)


def main():
    threads()
    processes()
    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
