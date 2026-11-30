#!/usr/bin/env python3
"""When install.sh stops, it says where and where to look, and a report of
it goes home only if the operator says so.

    python3 tests/test_install_report.py

What is being proved, and why:

- A stop is recorded with its step, the command, the exit code and the
  last lines the run printed - its colors taken out - and a hint chosen by
  the step: "System packages" points at apt's own words.
- The report that would go is redacted as a problem report is: an address
  on the network in apt's output does not leave.
- Recording a stop, showing it and printing the hint send nothing. Only
  send() sends, by the same door as a problem report, as kind "install",
  and once sent the dashboard stops offering it. A finished install, or a
  press of "Put away", clears the offer too.
- The dashboard's Software panel carries the stop to the unit's own screen
  only, and a problem report carries the record while it is unanswered.
- The real block from install.sh, run in bash on a command that fails,
  keeps what the run printed, records the step and the command, prints
  where to look, and with no terminal to answer on asks nothing and sends
  nothing. (Linux and the Pi only: install.sh is not the Windows installer.)
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer

FAILS = []


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


APT_SAID = ("Reading package lists...\n"
            "\x1b[1;31mE: \x1b[0mUnable to locate package python3-sounddevice\n"
            "Err:1 http://192.168.1.40/debian bookworm InRelease\n")


def the_record():
    from elmer import home, installreport
    print("\n-- a stop is recorded, with where to look --")
    sent = []
    real = home.deliver
    home.deliver = lambda subject, body, kind="report": sent.append((subject, body, kind)) or (True, "dropped")
    try:
        installreport.LOG.parent.mkdir(parents=True, exist_ok=True)
        installreport.LOG.write_text(APT_SAID, encoding="utf-8")
        got = installreport.record(False, "System packages needed", "sudo apt-get install -y python3-sounddevice", 100)
        check("the step, the command and the exit", (got["step"], got["command"], got["code"]),
              ("System packages needed", "sudo apt-get install -y python3-sounddevice", 100))
        check("  apt's own words, with the colors taken out",
              "E: Unable to locate package python3-sounddevice" in got["tail"], True)
        check("  a hint for the step, about apt", "Unable to locate" in got["hint"], True)
        check("  a step it does not know still gets somewhere to look",
              "--doctor" in installreport.hint("Something new"), True)
        check("the dashboard would offer it", installreport.failed() is not None, True)
        body = installreport.text()
        check("the report that would go leaves the network address out", "192.168.1.40" in body, False)
        check("  and keeps what finds the fault", ("Unable to locate" in body, "System packages needed" in body),
              (True, True))
        check("recording and showing it sent nothing", sent, [])

        print("\n-- only a send sends, and then it is answered --")
        ok, _ = installreport.send()
        check("sent once, as an install report", (ok, len(sent), sent[0][2] if sent else None), (True, 1, "install"))
        check("  the body is the redacted text", sent[0][1] if sent else None, body)
        check("  and the dashboard no longer offers it", installreport.failed(), None)

        installreport.record(False, "Question pools", "./elmer.py --build", 1)
        check("a new stop is offered again", installreport.failed() is not None, True)
        installreport.dismiss()
        check("  put away, it is not", installreport.failed(), None)
        installreport.record(False, "Question pools", "./elmer.py --build", 1)
        installreport.record(True)
        check("  and a finished install clears it", installreport.failed(), None)
    finally:
        home.deliver = real


def the_dashboard():
    from elmer import app as appmod, installreport
    print("\n-- the dashboard and the problem report --")
    installreport.LOG.write_text(APT_SAID, encoding="utf-8")
    installreport.record(False, "System packages needed", "sudo apt-get install -y python3-sounddevice", 100)
    client = appmod.app.test_client()
    here = client.get("/api/update", environ_base={"REMOTE_ADDR": "127.0.0.1"}).get_json()
    away = client.get("/api/update", environ_base={"REMOTE_ADDR": "192.168.1.40"}).get_json()
    check("the unit's own screen is told where it stopped",
          ((here.get("install_failed") or {}).get("step"), bool((here.get("install_failed") or {}).get("hint"))),
          ("System packages needed", True))
    check("  a laptop on the network is not", away.get("install_failed"), None)
    from elmer import bugreport
    text, _ = bugreport.build(kind="problem")
    check("a problem report carries the install's record", ("The last install" in text,
                                                             "Unable to locate package" in text), (True, True))
    r = client.post("/api/install-report/dismiss", json={}, environ_base={"REMOTE_ADDR": "127.0.0.1"})
    check("Put away, from the unit's own screen", (r.status_code, installreport.failed()), (200, None))
    r = client.post("/api/install-report/dismiss", json={}, environ_base={"REMOTE_ADDR": "192.168.1.40"})
    check("  and refused from anywhere else", r.status_code, 403)


def _block():
    """The 'when it stops' block of install.sh, as it is in the file."""
    text = (ROOT / "install.sh").read_text(encoding="utf-8")
    start = text.index("# ------------------------------------------------------------ when it stops")
    end = text.index("# ------------------------------------------------------- (end: when it stops)")
    return text[start:end]


DRIVER = """set -euo pipefail
cd %(root)s
PY=%(py)s
MODE=install
HERE=%(root)s
DIM=""; OFF=""
head2(){ STEP="$*"; printf '\\n%%s\\n' "$*"; }
STEP=""
%(block)s
head2 "System packages needed"
echo "E: Unable to locate package python3-imaginary"
%(then)s
echo "after"
"""


def in_bash():
    from elmer import host, installreport
    print("\n-- the real block from install.sh, in bash --")
    if host.WINDOWS:
        print("  (install.sh is the Linux and Pi installer; install.ps1 is Windows')")
        return
    for name in ("install-last.json", "install-last.log"):
        (installreport.RECORD.parent / name).unlink(missing_ok=True)
    env = dict(os.environ)
    env.pop("ELMER_INSTALL_LOG", None)
    run = lambda then: subprocess.run(
        ["bash", "-c", DRIVER % {"root": str(ROOT), "py": sys.executable, "block": _block(), "then": then}],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env, timeout=120)
    done = run("false")
    said = re.sub(r"\x1b\[[0-9;]*m", "", done.stdout + done.stderr)
    got = installreport.last() or {}
    check("a failing command stops the run, with its code", (done.returncode, "after" in said), (1, False))
    check("  recorded: the step and the command", (got.get("step"), got.get("command")),
          ("System packages needed", "false"))
    check("  with what the run printed", "E: Unable to locate package python3-imaginary" in (got.get("tail") or []),
          True)
    check("  and it says where to look", ("The install stopped at: System packages needed" in said,
                                          "Where to look" in said), (True, True))
    check("  with no terminal it asks nothing and sends nothing", ("[y/N]" in said, got.get("sent")), (False, False))
    check("  the whole run is kept", "python3-imaginary" in installreport.LOG.read_text(encoding="utf-8"), True)
    done = run("true")
    check("a run that finishes records that it did", (done.returncode, (installreport.last() or {}).get("ok")),
          (0, True))


def main():
    the_record()
    the_dashboard()
    in_bash()
    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
