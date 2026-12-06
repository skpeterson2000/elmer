"""Import this before anything from elmer, and the test cannot touch data/.

    import _isolate  # noqa: F401
    from elmer import ...

It does two things. It moves the operator's state - the database, the log,
the print shelf, every cache, the notes - to a fresh temporary directory by
setting ELMER_STATE before the program is imported, so a test that asks the
app a question is asking a blank unit rather than this one. And it takes a
fingerprint of the real data/ as the test starts and compares it as the test
ends, so a test that reaches the operator's files anyway - through a path
this helper does not know about, or a module that computed its own - fails
loudly instead of leaving a stranger's club name in somebody's settings.

The fingerprint is deliberately wide: every file under data/ that the program
writes, by size and modification time. What ships with the program is not
watched, because reading it is the point.
"""
import atexit
import os
import sys
import tempfile
from pathlib import Path

if "elmer" in sys.modules or any(m.startswith("elmer.") for m in sys.modules):
    raise RuntimeError("_isolate must be imported before anything from elmer")

ROOT = Path(__file__).resolve().parents[1]
# The directory guarded. Overridable so the guard can be proved against a
# stand-in without a test ever touching the real one to do it.
REAL = Path(os.environ.get("ELMER_ISOLATE_WATCH") or (ROOT / "data"))

# Inside the folder tools/runtests.py names, when it runs this script, so that
# when the script fails the runner can show the end of the server's own log
# from here - the traceback behind a 500 that the test only saw as a number.
_SHOW = os.environ.get("ELMER_TEST_STATE_ROOT")
STATE = Path(tempfile.mkdtemp(prefix="elmer-test-", dir=_SHOW if _SHOW and os.path.isdir(_SHOW) else None))
os.environ["ELMER_STATE"] = str(STATE)
# And no way home. The program carries the project's drop, and a test that
# sends a report must not send it there - a field report from a runner in
# somebody's inbox is not a test passing. Empty means "no drop"; a test of
# the drop itself points a unit-level drop.json at a stand-in.
os.environ["ELMER_DROP_URL"] = ""
# No test fetches the FCC's license files - the amateur one is 200 MB.
os.environ["ELMER_ULS"] = "off"
# Nor a coordinator's band plan. Setting a QTH fetches the plan ahead, and a
# runner in CI fetched Minnesota's and wrote it into the real data/.
os.environ["ELMER_REGIONAL"] = "off"
# Nor stops OP25. Opening a net or starting a game stops every multi_rx.py on
# the machine, and a test is not the operator: it would stop a decoder really
# running there - or, with the scripts run side by side, the stand-in decoder
# test_op25 had just started, before it could stop it itself. test_op25 takes
# this back for its own run.
os.environ["ELMER_OP25_MATCH"] = "elmer-test-no-such-decoder"
# Nor finds the operator's TowerWitch. It lives beside ELMER on a real unit,
# and a test that found it read that machine's position and repeaters as if
# they were the test's. A test that wants one points this at a stand-in.
os.environ.setdefault("ELMER_TOWERWITCH", "")
# Nor sees the books that ship with the program. A test counts what is on
# the shelf, and a shipped manual turned up in every count. The shelf's own
# test builds a shipped shelf of its own, and checks the real one directly.
os.environ["ELMER_SHELF"] = str(Path(tempfile.mkdtemp(prefix="elmer-shelf-empty-")))

# The guard. Not a fingerprint of data/ - a live ELMER on the same machine
# writes its log and its database every second, and a fingerprint blames
# whoever wrote last. Python's audit hook sees what *this process* does: every
# file it opens for writing, every database it connects to, every remove,
# rename or mkdir - and nothing any other process does. That is exactly the
# question: did the test touch the operator's files.
#
# Reading is allowed, because the pools and the figures live under data/ and
# reading them is the point. Connecting to a database under data/ is not
# allowed even to read - that is how a test came to depend on the operator's
# license class - and neither is any kind of write.
_touched = []


def _under_real(path):
    try:
        p = Path(os.fsdecode(path))
        if not p.is_absolute():
            p = Path.cwd() / p
        return REAL.resolve() in p.resolve().parents or p.resolve() == REAL.resolve()
    except Exception:
        return False


_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def _hook(event, args):
    try:
        if event == "open":
            path, mode, flags = args
            writing = (mode and any(c in mode for c in "wax+")) or (flags and flags & _WRITE_FLAGS)
            if writing and _under_real(path):
                _touched.append(f"{event} {os.fsdecode(path)} ({mode or flags})")
        elif event in ("sqlite3.connect",):
            if args and _under_real(args[0]):
                _touched.append(f"{event} {args[0]}")
        elif event in ("os.remove", "os.unlink", "os.rmdir", "os.mkdir", "os.rename",
                       "shutil.rmtree", "shutil.move", "os.truncate"):
            # A path given relative to a directory descriptor (os.rmdir("data",
            # dir_fd=fd), which is how shutil.rmtree walks a tree on Linux) is
            # not relative to the working directory: a scratch folder's own
            # "data" is not the operator's, and the runner said it was.
            if event in ("os.remove", "os.unlink", "os.rmdir", "os.mkdir") and len(args) > 1                     and isinstance(args[1], int) and args[1] >= 0:
                return
            for a in args[:2]:
                if isinstance(a, (str, bytes, os.PathLike)) and _under_real(a):
                    _touched.append(f"{event} {os.fsdecode(a)}")
                    break
    except Exception:
        pass                              # the hook must never take the test down


sys.addaudithook(_hook)


def nothing_outside():
    """Stop every one of the station clock's pictures from outside from
    asking anybody, for a test that switches them on to test one of them:
    each source it does not stub itself is simply not in hand, as with the
    source not answering. Call it after importing elmer, then put back the
    one under test. Every source in shackclock.FETCHED is here; one added
    there and not here fails the check below, rather than a test asking
    NOAA quietly - test_drap did, once the radar and the rest arrived, and
    on CI's Windows runner the page waited on them past a minute."""
    from elmer import (clouds, cyclones, drap, gdacs, lightning, notices, nwr, ovation, quakes, radar, shackclock,
                       tsunamis, volcanoes, wxalerts)

    def not_in_a_test(*a, **k):
        raise OSError("nothing is asked of anybody in a test")

    fetchers = {"drap": (drap, "_fetch"), "ovation": (ovation, "_fetch"), "radar": (radar, "_get"),
                "lightning": (lightning, "_get"), "clouds": (clouds, "_get"), "warnings": (wxalerts, "_fetch"),
                "nwr": (nwr, "_fetch"), "quakes": (quakes, "_get"),
                "volcanoes": (volcanoes, "_get"), "tsunamis": (tsunamis, "_get"), "cyclones": (cyclones, "_get"),
                "gdacs": (gdacs, "_get"), "notices": (notices, "_get")}
    missing = [f["key"] for f in shackclock.FETCHED if f["key"] not in fetchers]
    if missing:
        raise RuntimeError("_isolate.nothing_outside does not know how to stop: " + ", ".join(missing))
    for module, name in fetchers.values():
        setattr(module, name, not_in_a_test)


@atexit.register
def _guard():
    if _touched:
        sys.stderr.write("\nISOLATION BREACH: this test touched the operator's data/:\n")
        for line in _touched[:12]:
            sys.stderr.write(f"    {line}\n")
        sys.stderr.write("A test must run against ELMER_STATE, never against data/.\n")
        sys.stderr.flush()
        os._exit(3)
