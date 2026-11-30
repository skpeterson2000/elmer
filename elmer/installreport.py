"""When install.sh stops: what it was doing, where to look, and - if the
operator says so - a report home.

An install that fails on a Pi in somebody else's shack used to end in a
screen of apt's words and nothing else. Nobody here saw it, and the person
there had no idea which line mattered. python3-sounddevice was the case
that showed it: apt had no such package on Raspberry Pi OS, refused the
whole list, and the installer stopped, on every Pi, for days, with nothing
reaching anybody who could fix it.

So install.sh keeps a copy of everything it prints (STATE/install-last.log)
and, when it stops, calls this module, which:

- records the stop (STATE/install-last.json): the step it was on, the
  command that failed, its exit code, the last lines it printed, the
  system, the Python and ELMER's commit;
- prints a hint of where to look, by step, in plain words;
- offers a report. The operator is shown exactly what would go and answers
  y; the answer defaults to no, a --yes run never answers it, and a run
  with no terminal is never asked. It goes by the same door as a problem
  report (home.deliver), redacted the same way, with kind "install".

A run that finishes records that it did, and the stop is forgotten. Until
then, the dashboard's Software panel says the last install stopped, with
"Report this" (the problem report form, which carries this record), and a
problem report includes it. Nothing leaves without a press: this module
only ever sends from `send()`, and install.sh only calls that on a y.

Only the standard library and ELMER's own modules: it runs when the
install has failed, and what failed may be a package.
"""
import json
import platform
import re
import sys
import time

from . import paths

RECORD = paths.STATE / "install-last.json"
LOG = paths.STATE / "install-last.log"
TAIL = 40                       # lines of the run that go in the report

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

# Where to look, by the step the installer was on. Matched on the step's
# heading as install.sh prints it; the first match wins.
HINTS = (
    ("system packages", "apt could not install a package, and its own words say why: \"Unable to locate "
                        "package\" means this system's apt has no package by that name, and anything about "
                        "a lock means another install is running - wait for it and run ./install.sh "
                        "again. sudo apt-get update first often clears the rest."),
    ("virtual environment", "pip could not install a package into ELMER's own environment. Most often "
                            "that is the network, or a package that has to be compiled on this machine; "
                            "pip's last words say which."),
    ("question pools", "The question pools could not be built. ./elmer.py --build says which file or "
                       "count was wrong, and poppler-utils has to be installed for it."),
    ("updating", "The update could not be fetched or put in place. Usually the network, or files here "
                 "that were edited by hand; ./elmer.py --update says which."),
    ("this copy was downloaded", "Connecting this copy to where ELMER comes from did not finish. "
                                 "./install.sh --connect tries again and says why."),
    ("icons", "The menu entry or the desktop icon could not be made. ELMER itself is installed; "
              "./elmer.py --kiosk starts it."),
)
ELSE = "./elmer.py --doctor checks the install and names what is missing."


def _strip(line):
    return _ANSI.sub("", line).rstrip()


def hint(step):
    """Where to look, for a stop at `step`, in plain words."""
    low = (step or "").lower()
    for key, words in HINTS:
        if key in low:
            return words
    return ELSE


def _system():
    try:
        for line in open("/etc/os-release", encoding="utf-8"):
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return platform.platform()


def _tail(lines=TAIL):
    try:
        text = LOG.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [_strip(line) for line in text.splitlines() if _strip(line)][-lines:]


def record(ok, step="", command="", code=0):
    """Write the last run's outcome. A run that finished replaces a stop."""
    from . import bugreport
    out = {"ok": bool(ok), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "step": str(step or "").strip(), "command": str(command or "").strip(), "code": int(code or 0),
           "system": _system(), "python": platform.python_version(), "machine": platform.machine(),
           "commit": bugreport.build_stamp().get("commit") or "unknown",
           "tail": [] if ok else _tail(), "sent": False, "dismissed": False}
    if not ok:
        out["hint"] = hint(out["step"])
    try:
        RECORD.parent.mkdir(parents=True, exist_ok=True)
        RECORD.write_text(json.dumps(out, indent=1), encoding="utf-8")
    except OSError:
        pass
    return out


def last():
    try:
        return json.loads(RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def failed():
    """The last run's stop, while it is the last run and nobody has sent or
    put it away; None otherwise."""
    got = last()
    if not got or got.get("ok") or got.get("sent") or got.get("dismissed"):
        return None
    return got


def _mark(**changes):
    got = last()
    if not got:
        return
    got.update(changes)
    try:
        RECORD.write_text(json.dumps(got, indent=1), encoding="utf-8")
    except OSError:
        pass


def dismiss():
    _mark(dismissed=True)


def mark_sent():
    _mark(sent=True)


def report_lines(got=None):
    """The record as a report section: for the install report itself, and
    inside a problem report while the stop is unanswered."""
    got = got if got is not None else last()
    if not got:
        return ["no install has been recorded on this unit"]
    if got.get("ok"):
        return [f"the last install finished, {got.get('at')}"]
    lines = [f"stopped:  {got.get('at')}",
             f"step:     {got.get('step') or '(before the first step)'}",
             f"command:  {got.get('command') or '(not caught)'}",
             f"exit:     {got.get('code')}",
             f"system:   {got.get('system')} ({got.get('machine')}), Python {got.get('python')}",
             f"build:    {got.get('commit')}",
             f"hint:     {got.get('hint') or hint(got.get('step'))}",
             f"the last {len(got.get('tail') or [])} lines it printed:"]
    lines += ["  " + line for line in got.get("tail") or []]
    return lines


def text():
    """The install report as it would be sent: redacted as a problem report
    is, of the unit's callsigns, its places and addresses."""
    from . import bugreport
    body = "ELMER install report\n" + "-" * 60 + "\n" + "\n".join(report_lines()) + "\n"
    try:
        from . import db
        calls, places = bugreport.held_names(db.connect())
    except Exception:  # noqa: BLE001 - a unit whose install failed may have no database yet
        calls, places = (), ()
    return bugreport.redact(body, places=places, callsigns=calls)


def send():
    """Send the install report home. Only ever called on the operator's y."""
    from . import home
    got = last() or {}
    subject = f"install stopped at {got.get('step') or 'the start'} - build {got.get('commit') or 'unknown'}"
    ok, detail = home.deliver(subject, text(), kind="install")
    if ok:
        _mark(sent=True)
    return ok, detail


def _say_stop(got):
    print()
    print(f"  The install stopped at: {got.get('step') or 'the start'}")
    if got.get("command"):
        print(f"  The command that failed: {got['command']} (exit {got.get('code')})")
    print()
    print("  Where to look:")
    for line in _wrap(got.get("hint") or ELSE):
        print("    " + line)
    print(f"\n  Everything it printed is in {LOG}.")


def _wrap(words, width=70):
    out, line = [], ""
    for word in words.split():
        if line and len(line) + 1 + len(word) > width:
            out.append(line)
            line = word
        else:
            line = (line + " " + word).strip()
    return out + ([line] if line else [])


def main(argv=None):
    """install.sh's way in:

        python3 -m elmer.installreport ok
        python3 -m elmer.installreport stop STEP COMMAND CODE
        python3 -m elmer.installreport show
        python3 -m elmer.installreport send
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    what = argv[0] if argv else ""
    if what == "ok":
        record(True)
        return 0
    if what == "stop":
        step, command, code = (argv[1:] + ["", "", "1"])[:3]
        _say_stop(record(False, step, command, int(code or 1)))
        return 0
    if what == "show":
        print()
        print("  This is what would be sent, and all of it:")
        print()
        for line in text().splitlines():
            print("    " + line)
        print()
        return 0
    if what == "send":
        ok, detail = send()
        print(f"  {'Sent' if ok else 'Not sent'}: {detail}")
        if not ok:
            print(f"  The record is {RECORD}; it can be sent by hand.")
        return 0 if ok else 1
    print(main.__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
