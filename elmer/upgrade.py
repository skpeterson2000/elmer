"""Applying an update from the unit's own screen, one step at a time, and
saying honestly how far along it is.

An update used to be one press and one wait: the fast-forward, a restart,
and a reload. That was enough while an update only ever changed ELMER's own
files. It stops being enough the day a version needs something new under
it - sounddevice, for the CW decoder, was the first - because a fast-forward
does not install packages. The update said "run ./install.sh" in a box the
automatic reload wiped a second later, and on a kiosk there is no terminal
to run it in anyway.

So an update is now a short job with named steps:

1. **Fetching** the new version (the same anonymous fetch the check does).
2. **Putting it in place**: the fast-forward, by update.apply's own rules -
   never over local edits, never a merge.
3. **Checking what it needs**: every package the new requirements.txt names,
   tried in a separate Python - the unit's own - so the answer is what the
   restarted ELMER will find.
4. **Installing what it needs.** Where ELMER runs from its own virtual
   environment (the Windows install, and Linux wherever install.sh made a
   .venv), ELMER puts the missing packages there itself, as install.sh would.
   Where its packages come from apt (Raspberry Pi OS), installing needs sudo,
   which a web page must not hold; the step says exactly what to run, and the
   panel keeps saying it until the package is there.
5. **Starting again on it**, done only when the restarted server answers on
   the new commit.

**The bar counts steps, never seconds.** Each finished step is a fifth of
it, and the install step fills by packages done. Nothing inside a step is
estimated - pip gives no honest percentage, and a timer that guesses is a
timer that lies - so a step in progress says what it is doing and the bar
waits for it. The total is fixed when the job starts, so the bar never moves
backward.

The job's state is kept in STATE as well as in memory, because step 5 ends
in a different process from the one that began it.

A new version must still start without its new packages: they are imported
inside the function that uses them, never at the top of a module (CLAUDE.md
says so for scipy, and sounddevice follows it). So a unit whose package is
still waiting on somebody's password runs, and the one feature says what it
is waiting for.
"""
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

from . import host, paths, update

log = logging.getLogger("elmer")

RUN = paths.STATE / "update-run.json"

# Each requirement under the three names it goes by: what pip calls it, what
# Python imports, and the package apt installs it with. A requirement not in
# the table imports under its own name and is python3-<name> to apt, which is
# Debian's rule for nearly everything.
KNOWN = {
    "flask": ("flask", "python3-flask"),
    "pillow": ("PIL", "python3-pil"),
    "reportlab": ("reportlab", "python3-reportlab"),
    "numpy": ("numpy", "python3-numpy"),
    "scipy": ("scipy", "python3-scipy"),
    "pyserial": ("serial", "python3-serial"),
    # No python3-sounddevice on Raspberry Pi OS or Debian stable: ELMER ships
    # its own copy (elmer/vendor), which needs these two from apt.
    "sounddevice": ("sounddevice", "python3-cffi libportaudio2"),
}

STEPS = (
    ("fetch", "Fetching the new version"),
    ("apply", "Putting it in place"),
    ("check", "Checking what it needs"),
    ("install", "Installing what it needs"),
    ("restart", "Starting again on it"),
)
# A step that is over, whichever way it went: the bar counts these.
OVER = ("done", "skipped", "you", "failed")

PIP_TIMEOUT = 20 * 60          # scipy from source on a slow machine, at worst
CHECK_TIMEOUT = 120
VERIFY_EVERY = 60              # how often a waiting package is looked for again

_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------
# what a version needs, and what is missing
# --------------------------------------------------------------------------

def requirements(path=None):
    """The packages requirements.txt names, each with its pip spec, the
    module Python imports, and the apt package."""
    path = path or update.ROOT / "requirements.txt"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        match = _NAME.match(line)
        if not match:
            continue
        pip = match.group(1)
        module, apt = KNOWN.get(pip.lower(), (pip.lower().replace("-", "_"), "python3-" + pip.lower()))
        out.append({"spec": line, "pip": pip, "module": module, "apt": apt})
    return out


_PROBE = """
import importlib, json, os, sys
out = {}
for name in sys.argv[1:]:
    try:
        try:
            importlib.import_module(name)
        except ImportError:
            # sounddevice: the copy ELMER ships, where none is installed.
            if name != "sounddevice" or not os.environ.get("ELMER_VENDOR"):
                raise
            sys.path.append(os.environ["ELMER_VENDOR"])
            importlib.import_module(name)
    except ImportError:
        out[name] = "not installed"
    except OSError as exc:
        out[name] = "the library under it is missing (%s)" % exc
    except Exception as exc:
        # sounddevice starts PortAudio on import, and with no sound server
        # (a Pi with no desktop) raises its own PortAudioError: installed,
        # with nothing to listen to yet - not missing.
        if type(exc).__name__ != "PortAudioError":
            out[name] = "it would not import (%s: %s)" % (type(exc).__name__, exc)
print(json.dumps(out))
"""


def missing(reqs, python=None):
    """Which of these will not import in the unit's own Python: {module:
    why}. Tried in a separate process, because this one has already
    imported what it has and remembers what it could not. None if the
    probe itself could not run."""
    if not reqs:
        return {}
    try:
        env = dict(os.environ, ELMER_VENDOR=str(update.ROOT / "elmer" / "vendor"))
        done = subprocess.run([python or sys.executable, "-c", _PROBE] + [r["module"] for r in reqs],
                              capture_output=True, text=True, timeout=CHECK_TIMEOUT, env=env)
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError) as exc:
        log.warning("update: could not check the packages: %s", exc)
        return None


def can_install(python=None):
    """True when ELMER runs from a virtual environment with pip in it, where
    it may put a package itself exactly as install.sh does. A system Python
    is the operating system's: on Raspberry Pi OS pip refuses it (PEP 668)
    and apt needs sudo."""
    if sys.prefix == getattr(sys, "base_prefix", sys.prefix):
        return False
    try:
        return subprocess.run([python or sys.executable, "-m", "pip", "--version"],
                              capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def install(req, python=None):
    """Put one package into the unit's own virtual environment. (ok, words)."""
    try:
        done = subprocess.run([python or sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
                               "--no-input", req["spec"]], capture_output=True, text=True, timeout=PIP_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False, f"pip gave up after {PIP_TIMEOUT // 60} minutes"
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if done.returncode:
        tail = [line for line in (done.stderr or done.stdout or "").splitlines() if line.strip()]
        return False, tail[-1] if tail else f"pip stopped with code {done.returncode}"
    return True, "installed"


def by_hand(needed, venv=False):
    """What the operator runs to put these in, in words for the panel."""
    if venv:
        return {"command": "install.ps1" if host.WINDOWS else "./install.sh --update",
                "words": "ELMER tried and pip refused. Run %s in ELMER's folder: it tries again and shows "
                         "pip's own words." % ("install.ps1" if host.WINDOWS else "./install.sh --update")}
    if host.WINDOWS:
        return {"command": "install.ps1",
                "words": "Run install.ps1 again from ELMER's folder: it installs what is missing and changes "
                         "nothing else."}
    apt = " ".join(r["apt"] for r in needed)
    return {"command": "./install.sh --update",
            "words": f"Run ./install.sh --update in ELMER's folder. It installs {apt} with apt, which asks for "
                     f"the password of an account that may use sudo; a web page cannot, on purpose."}


# --------------------------------------------------------------------------
# the job
# --------------------------------------------------------------------------

_lock = threading.Lock()
_job = None
_verified = {"at": 0.0}


def _blank():
    return {"running": True, "started": _now(), "finished": None, "ok": None, "from": None, "to": None,
            "steps": [{"key": k, "label": label, "state": "todo", "words": ""} for k, label in STEPS],
            "packages": {"done": 0, "of": 0, "now": None}, "still_needed": [], "by_hand": None}


def _save(job):
    try:
        RUN.parent.mkdir(parents=True, exist_ok=True)
        tmp = RUN.with_suffix(".tmp")
        tmp.write_text(json.dumps(job), encoding="utf-8")
        tmp.replace(RUN)
    except OSError as exc:
        log.warning("update: could not keep the job's progress: %s", exc)


def _read():
    try:
        return json.loads(RUN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _set(key, state, words=None):
    with _lock:
        for step in _job["steps"]:
            if step["key"] == key:
                step["state"] = state
                if words is not None:
                    step["words"] = words
        _save(_job)


def _end(ok):
    with _lock:
        _job["running"] = False
        _job["ok"] = ok
        _job["finished"] = _now()
        for step in _job["steps"]:
            if step["state"] in ("todo", "doing"):
                step["state"] = "skipped"
        _save(_job)


def _fail(key, words):
    log.warning("update: stopped at %s - %s", key, words)
    _set(key, "failed", words)
    _end(False)


def fraction(job):
    """How much of the job is over, 0 to 1: a fifth a step, the install
    step filled by the packages done. Counts, never a guess at time."""
    if not job:
        return 0.0
    whole = 0.0
    for step in job["steps"]:
        if step["state"] in OVER:
            whole += 1
        elif step["key"] == "install" and step["state"] == "doing":
            got = job.get("packages") or {}
            if got.get("of"):
                whole += got["done"] / got["of"]
    return round(whole / len(job["steps"]), 4)


def start(restart):
    """Begin an update on a thread. `restart` is called last, once the
    new code and what it needs are in place. (ok, words)."""
    global _job
    with _lock:
        if _job and _job["running"]:
            return False, "an update is already running"
        why = update.blocked(update.cached() or {})
        if why:
            return False, why
        _job = _blank()
        _save(_job)
    threading.Thread(target=_run, args=(restart,), name="elmer-update", daemon=True).start()
    return True, "started"


def _run(restart, python=None):
    current = "fetch"
    try:
        _set("fetch", "doing")
        status = update.check()
        if status.get("error"):
            return _fail("fetch", status["error"])
        why = update.blocked(status)
        if why:
            return _fail("fetch", why)
        behind = status.get("behind") or 0
        _set("fetch", "done", f"{behind} change{'' if behind == 1 else 's'}" if behind else "already the newest")

        current = "apply"
        detail = {}
        if behind:
            _set("apply", "doing")
            ok, message, detail = update.apply(status)
            if not ok:
                return _fail("apply", message)
            with _lock:
                _job["from"], _job["to"] = detail.get("from"), detail.get("to")
            _set("apply", "done", f"now at {detail.get('to')}")
        else:
            _set("apply", "skipped", "nothing new to put in place")

        current = "check"
        _set("check", "doing")
        reqs = requirements()
        gone = missing(reqs, python)
        if gone is None:
            _set("check", "failed", "could not ask Python - the self-check will say what is missing")
            gone = {}
        else:
            need = [r for r in reqs if r["module"] in gone]
            _set("check", "done", "everything it needs is here" if not need else
                 "needs " + ", ".join(r["pip"] for r in need))
        need = [r for r in reqs if r["module"] in gone]

        current = "install"
        still, venv = [], False
        if not need:
            _set("install", "skipped", "nothing new to install")
        elif venv := can_install(python):
            with _lock:
                _job["packages"] = {"done": 0, "of": len(need), "now": None}
            _set("install", "doing")
            for req in need:
                with _lock:
                    _job["packages"]["now"] = req["pip"]
                _set("install", "doing", f"installing {req['pip']}")
                ok, words = install(req, python)
                if ok and missing([req], python):
                    ok, words = False, "installed, but it will not load: " + missing([req], python)[req["module"]]
                if not ok:
                    log.warning("update: %s did not install: %s", req["pip"], words)
                    still.append(req)
                with _lock:
                    _job["packages"]["done"] += 1
                    _job["packages"]["now"] = None
            _set("install", "done" if not still else "you",
                 f"installed {', '.join(r['pip'] for r in need)}" if not still else
                 "could not install " + ", ".join(r["pip"] for r in still))
        else:
            still = need
            _set("install", "you", "needs you: " + ", ".join(r["pip"] for r in need))
        if still:
            with _lock:
                _job["still_needed"] = [{"pip": r["pip"], "module": r["module"], "apt": r["apt"]} for r in still]
                _job["by_hand"] = by_hand(still, venv)

        current = "restart"
        if detail.get("to") or (need and len(still) < len(need)):
            _set("restart", "doing")
            log.info("update: restarting onto %s", detail.get("to") or "the packages just installed")
            restart()
            return None
        _set("restart", "skipped", "nothing changed that needs it")
        _end(True)
    except Exception as exc:       # noqa: BLE001 - the panel must hear of it, not a dead thread
        log.exception("update: the job failed")
        _fail(current, str(exc))
    return None


def progress(python=None):
    """The job as the panel draws it, or None if there has never been one.

    After the restart this is a new process: the job is read back from
    STATE, and the last step is done when the server running now is on the
    commit the job put in place. A package still waiting for somebody is
    looked for again, at most once a minute, so the panel stops asking for
    it as soon as it is there."""
    global _job
    with _lock:
        job = json.loads(json.dumps(_job)) if _job else None
    if job is None:
        job = _read()
        if not job:
            return None
        restart = next((s for s in job["steps"] if s["key"] == "restart"), {})
        if job.get("running") and restart.get("state") == "doing":
            head = update.state().get("head")
            arrived = not job.get("to") or head == job.get("to")
            restart["state"] = "done" if arrived else "failed"
            restart["words"] = f"running {head}" if arrived else f"came back on {head}, not {job.get('to')}"
            job["running"] = False
            job["ok"] = arrived
            job["finished"] = _now()
            _save(job)
        with _lock:
            _job = job
    if job.get("still_needed") and not job.get("running") and time.time() - _verified["at"] > VERIFY_EVERY:
        _verified["at"] = time.time()
        gone = missing([{"module": r["module"]} for r in job["still_needed"]], python)
        if gone is not None:
            left = [r for r in job["still_needed"] if r["module"] in gone]
            if len(left) != len(job["still_needed"]):
                job["still_needed"] = left
                if not left:
                    job["by_hand"] = None
                with _lock:
                    _job = job
                _save(job)
    job["fraction"] = fraction(job)
    job["step_of"] = [sum(1 for s in job["steps"] if s["state"] in OVER), len(job["steps"])]
    return job
