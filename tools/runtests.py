#!/usr/bin/env python3
"""Run the test scripts side by side, and say which failed.

    python3 tools/runtests.py                 # every tests/test_*.py
    python3 tools/runtests.py cw station      # the ones whose names hold these
    python3 tools/runtests.py -j 4            # four at a time (default: half the cores)
    python3 tools/runtests.py -v              # a line for every script, not only failures

The scripts were always independent - each is its own process, and _isolate
gives each its own state folder - but they ran one after another, on a
machine with sixteen cores and on CI runners with four, so most of the
hardware waited. A whole run took about nineteen minutes here and outgrew
the Windows runner's thirty.

What makes running them together safe:

- **Ports.** A script's servers and browsers take ports from
  _browser._free_port(), which used to ask the system for any free one and
  let it go before the server bound it; a script running beside it could be
  handed the same port in that gap, and talk to the wrong ELMER. Each worker
  here hands its scripts a block of ports of their own (ELMER_TEST_PORTS),
  below the range the system hands out, so no two scripts running at once
  can meet.
- **Scripts that must run alone** say so with a line `# runtests: alone`
  and why: the ones that assert on how long something took, and the one
  that listens on ELMER's fixed discovery port. They run one at a time after
  the rest, on an idle machine.
- **A script that hangs** is stopped after --timeout seconds, with everything
  it started: its servers and its browsers are in its own process group.

The slowest scripts start first, by the times this machine recorded last
run (.test-times.json, beside the README, not tracked), so the run does not
end with one long script on its own. On GitHub Actions a failure is also an
annotation on the run, as the loop it replaces made it.

Only the standard library.
"""
import argparse
import concurrent.futures
import json
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
TIMES = ROOT / ".test-times.json"
ALONE = re.compile(r"^# runtests: alone\b", re.M)
# Below Linux's ephemeral range (32768 up) and Windows' (49152 up), so a port
# here is never one the system is also handing to somebody's bind(0).
PORT_BASE, PORT_BLOCK = 20000, 400
MOST_JOBS = 30          # 20000 + 30 blocks of 400 ends at 32000, under both
WINDOWS = os.name == "nt"


def scripts(names):
    every = sorted(TESTS.glob("test_*.py"))
    if not names:
        return every
    return [p for p in every if any(n in p.stem for n in names)]


def alone(path):
    try:
        return bool(ALONE.search(path.read_text(encoding="utf-8", errors="replace")))
    except OSError:
        return False


def load_times():
    try:
        return json.loads(TIMES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _stop(proc):
    """Stop a script and everything it started."""
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        proc.kill()


def run_one(path, block, timeout, logs):
    """Run one script with its own block of ports. (name, rc, seconds, output)."""
    env = dict(os.environ)
    if block is not None:
        lo = PORT_BASE + block * PORT_BLOCK
        env["ELMER_TEST_PORTS"] = f"{lo}-{lo + PORT_BLOCK}"
    else:
        env.pop("ELMER_TEST_PORTS", None)
    # Where the script's state folders go (tests/_isolate.py), so that a
    # failure can be shown with the end of the server's own log.
    states = logs / (path.stem + "-state")
    states.mkdir(exist_ok=True)
    env["ELMER_TEST_STATE_ROOT"] = str(states)
    site = logs / "_site"
    if not (site / "sitecustomize.py").exists():
        site.mkdir(exist_ok=True)
        (site / "sitecustomize.py").write_text(SITE, encoding="utf-8")
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(site), env.get("PYTHONPATH", "")) if p)
    # A script's output is read back as UTF-8, so it is written as UTF-8. On
    # Windows a pipe is otherwise cp1252: a degree sign came back garbled, and
    # a character cp1252 has no room for stopped the script printing it.
    env["PYTHONIOENCODING"] = "utf-8"
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}
    started = time.perf_counter()
    proc = subprocess.Popen([sys.executable, "-u", str(path)], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)
    try:
        out, _ = proc.communicate(timeout=timeout)
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        _stop(proc)
        out, _ = proc.communicate()
        rc = "timeout"
    took = time.perf_counter() - started
    text = out.decode("utf-8", "replace")
    if rc != 0:
        text += server_log(states)
    (logs / (path.stem + ".log")).write_text(text, encoding="utf-8")
    return path.stem, rc, took, text


# Started in every Python the runner starts - the scripts, and the servers a
# script starts in turn. A test's server often never sets up ELMER's own log,
# and sends what it prints nowhere, so a 500 it answered was a number and no
# more. In a process whose ELMER_STATE is one of the runner's (tests/_isolate
# puts it there), warnings and errors go to a file in that state folder too,
# which server_log() shows when the script fails. Nothing else changes.
SITE = """import logging, os
_state, _root = os.environ.get("ELMER_STATE"), os.environ.get("ELMER_TEST_STATE_ROOT")
if _state and _root and os.path.abspath(_state).startswith(os.path.abspath(_root)) and os.path.isdir(_state):
    _h = logging.FileHandler(os.path.join(_state, "process-%d.log" % os.getpid()), encoding="utf-8", delay=True)
    _h.setLevel(logging.WARNING)
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(_h)
"""


def server_log(states, lines=40):
    """The end of every log the failed script's servers wrote - ELMER's own,
    and the warnings and errors SITE kept: a test sees a 500 as a number,
    and the traceback behind it is only here."""
    out = []
    for log in sorted(list(states.rglob("elmer.log")) + list(states.rglob("process-*.log"))):
        try:
            tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
        except OSError:
            continue
        if tail:
            out.append(f"\n--- the end of {log.relative_to(states)} ---\n" + "\n".join(tail))
    return "".join(out)


def why(text):
    lines = [line.strip() for line in text.splitlines()
             if re.search(r"FAIL|Traceback|Error|BREACH", line)]
    return " | ".join(lines[:6])[:900]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run ELMER's test scripts side by side.")
    ap.add_argument("names", nargs="*", help="run only the scripts whose names hold one of these")
    ap.add_argument("-j", "--jobs", type=int, default=max(2, (os.cpu_count() or 2) // 2),
                    help="how many scripts at once (default: half the cores)")
    ap.add_argument("--timeout", type=int, default=300, help="seconds before a script is stopped (300)")
    ap.add_argument("-v", "--verbose", action="store_true", help="a line for every script")
    args = ap.parse_args(argv)

    args.jobs = max(1, min(args.jobs, MOST_JOBS))
    # The report must never be what fails. A Windows console is cp1252, and
    # a failing script's own words, quoted in its FAIL line, once had a
    # character it could not print: the runner died there, and the one line
    # that would have named the failure was the one never written.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    chosen = scripts(args.names)
    if not chosen:
        print("no test scripts match " + " ".join(args.names))
        return 2
    times = load_times()
    together = sorted((p for p in chosen if not alone(p)), key=lambda p: -times.get(p.stem, 1e6))
    by_itself = [p for p in chosen if alone(p)]
    logs = Path(tempfile.mkdtemp(prefix="elmer-tests-"))
    gha = bool(os.environ.get("GITHUB_ACTIONS"))
    results, lock = [], threading.Lock()
    t0 = time.perf_counter()
    print(f"{len(chosen)} scripts: {len(together)} {args.jobs} at a time, then {len(by_itself)} alone")

    def report(name, rc, took, text):
        with lock:
            results.append((name, rc, took))
            done = len(results)
            if rc != 0:
                said = "timed out" if rc == "timeout" else f"rc {rc}"
                print(f"  FAIL  {name}  ({said}, {took:.0f} s)  {why(text)}", flush=True)
                if gha:
                    print(f"::group::{name}\n{text}\n::endgroup::")
                    print(f"::error file=tests/{name}.py::{name} failed ({said}): {why(text)}")
            elif args.verbose:
                print(f"  ok    {name}  ({took:.1f} s)", flush=True)
            elif done % 50 == 0:
                print(f"  ... {done} of {len(chosen)}", flush=True)

    blocks = queue.Queue()
    for b in range(args.jobs):
        blocks.put(b)

    def work(path):
        block = blocks.get()
        try:
            report(*run_one(path, block, args.timeout, logs))
        finally:
            blocks.put(block)

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(work, together))
    for path in by_itself:
        report(*run_one(path, 0, args.timeout, logs))

    wall = time.perf_counter() - t0
    for name, _, took in results:
        times[name] = round(took, 1)
    try:
        TIMES.write_text(json.dumps(dict(sorted(times.items())), indent=0), encoding="utf-8")
    except OSError:
        pass
    failed = [name for name, rc, _ in results if rc != 0]
    own = sum(took for _, _, took in results)
    print(f"\n{len(results)} scripts, {len(failed)} failed, {wall:.0f} s "
          f"(the scripts' own time {own:.0f} s); each one's output is in {logs}")
    slow = sorted(results, key=lambda r: -r[2])[:5]
    print("slowest: " + ", ".join(f"{n} {t:.0f} s" for n, _, t in slow))
    if failed:
        print("failed: " + " ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
