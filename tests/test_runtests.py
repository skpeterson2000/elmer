#!/usr/bin/env python3
"""The scripts can run side by side without meeting each other.

    python3 tests/test_runtests.py

What is being proved, and why:

- Ports. With ELMER_TEST_PORTS set, _browser._free_port() hands out ports
  from that block only, in turn, skipping one something already holds, so
  two scripts running at once - each with its own block - never pick the
  same port. With it unset, a script run by itself asks the system as it
  always did. Every block tools/runtests.py can hand out sits below the
  ports the system gives to bind(0) on Linux and Windows, so a block port
  is never one another script was also handed.
- The scripts that must run alone - they time themselves, or take a fixed
  port - are found by their line, and an ordinary one is not.
- A script that hangs is stopped at the timeout with everything it started,
  so a stuck server or browser cannot outlive it and hold a port or a core.
- A script is given its worker's block of ports, and none when it runs alone
  without one.
- A script that fails is reported with the end of its servers' own log, so a
  500 the test saw only as a number comes with the traceback behind it.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer
import _browser  # noqa: E402
import runtests  # noqa: E402

FAILS = []
# The block past the last a worker can be given: this test runs inside a full
# run of the suite, where every block below it belongs to a real worker, and
# a stand-in that borrowed one reached another script's ELMER (a 404).
SPARE = runtests.MOST_JOBS


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


def alive(pid):
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def ports():
    print("\n-- ports from the script's own block --")
    was = os.environ.get("ELMER_TEST_PORTS")
    # The block just past the last a worker can be given, so this test can
    # hold one of its ports while real scripts run beside it.
    lo = runtests.PORT_BASE + runtests.MOST_JOBS * runtests.PORT_BLOCK
    held = socket.socket()
    held.bind(("127.0.0.1", lo + 1))          # something already has the second one
    try:
        os.environ["ELMER_TEST_PORTS"] = f"{lo}-{lo + runtests.PORT_BLOCK}"
        _browser._next_port[0] = 0
        got = [_browser._free_port() for _ in range(3)]
        check("three ports, all in the block", all(lo <= p < lo + runtests.PORT_BLOCK for p in got), True)
        check("  each different, in turn", got == sorted(set(got)), True)
        check("  stepping over the one already held", lo + 1 in got, False)
        os.environ.pop("ELMER_TEST_PORTS")
        check("run by itself, a port from the system", _browser._free_port() > 0, True)
    finally:
        held.close()
        if was is None:
            os.environ.pop("ELMER_TEST_PORTS", None)
        else:
            os.environ["ELMER_TEST_PORTS"] = was
    top = runtests.PORT_BASE + (runtests.MOST_JOBS + 1) * runtests.PORT_BLOCK
    check("every block, and this test's own, sits below the system's range (Linux 32768, Windows 49152)",
          top <= 32768, True)


def alone():
    print("\n-- the scripts that run alone --")
    marked = sorted(p.stem for p in runtests.scripts([]) if runtests.alone(p))
    check("the ones that time themselves or take a fixed port are marked",
          all(n in marked for n in ("test_sky_cache", "test_discovery", "test_report_speed")), True)
    check("  and an ordinary one is not", "test_station_clock" in marked, False)


HANGS = """
import subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
print("child", child.pid, flush=True)
import os
print("ports", os.environ.get("ELMER_TEST_PORTS"), flush=True)
time.sleep(120)
"""


def hangs():
    print("\n-- a script that hangs is stopped, with what it started --")
    where = Path(tempfile.mkdtemp())
    script = where / "test_hangs.py"
    script.write_text(HANGS, encoding="utf-8")
    t0 = time.perf_counter()
    name, rc, took, text = runtests.run_one(script, SPARE, 3, where)
    pid = int(next(line.split()[1] for line in text.splitlines() if line.startswith("child")))
    time.sleep(0.5)
    check("stopped at the timeout", (rc, time.perf_counter() - t0 < 20), ("timeout", True))
    check("  and the server it started is gone too", alive(pid), False)
    lo = runtests.PORT_BASE + SPARE * runtests.PORT_BLOCK
    check("  it was given its worker's block of ports",
          f"ports {lo}-{lo + runtests.PORT_BLOCK}" in text, True)
    check("  and what it printed is kept", (where / "test_hangs.log").exists(), True)


BREAKS = """
import logging, sys
sys.path[:0] = [%r, %r]
import _isolate  # noqa: F401
from elmer import logs  # noqa: F401  - the server's log, in the state folder
logs.setup() if hasattr(logs, "setup") else None
logging.getLogger("elmer").error("the traceback behind a 500, which the test only saw as a number")
for h in logging.getLogger("elmer").handlers:
    h.flush()
sys.exit(1)
"""


def shows_the_server():
    print("\n-- a failed script shows its server's own log --")
    where = Path(tempfile.mkdtemp())
    script = where / "test_breaks.py"
    script.write_text(BREAKS % (str(ROOT / "tests"), str(ROOT)), encoding="utf-8")
    name, rc, took, text = runtests.run_one(script, SPARE, 60, where)
    check("the end of the server's log is in what the runner reports",
          (rc, "which the test only saw as a number" in text), (1, True))


SERVER_500 = """
import subprocess, sys, time, urllib.request
sys.path[:0] = [%r, %r]
import _isolate, _browser  # noqa: F401
port = _browser._free_port()
code = ("import sys; sys.path.insert(0, %r)\\nfrom elmer import app as A\\n"
        "@A.app.route('/boom')\\ndef boom():\\n    raise RuntimeError('the reason behind the 500')\\n"
        "A.app.run(host='127.0.0.1', port=%%d, use_reloader=False)" %% port)
srv = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(300):              # a minute: under a full run, importing ELMER is slow
    try:
        urllib.request.urlopen("http://127.0.0.1:%%d/api/ping" %% port, timeout=1)
        break
    except OSError:
        time.sleep(0.2)
try:
    urllib.request.urlopen("http://127.0.0.1:%%d/boom" %% port)
finally:
    srv.terminate()
    srv.wait()
"""


def shows_a_spawned_server():
    print("\n-- a server a script started, which answered 500 --")
    where = Path(tempfile.mkdtemp())
    script = where / "test_boom.py"
    script.write_text(SERVER_500 % (str(ROOT / "tests"), str(ROOT), str(ROOT)), encoding="utf-8")
    name, rc, took, text = runtests.run_one(script, SPARE, 120, where)
    check("its traceback is in what the runner reports, though it never set up a log",
          (rc, "the reason behind the 500" in text), (1, True))
    if "the reason behind the 500" not in text:
        print("        what it printed: " + " | ".join(text.strip().splitlines()[-6:]))


def main():
    ports()
    alone()
    hangs()
    shows_the_server()
    shows_a_spawned_server()
    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
