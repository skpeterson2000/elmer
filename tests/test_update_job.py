#!/usr/bin/env python3
"""The screen's update job: its steps, the packages a new version needs, and
a bar that counts steps and never moves backward.

    python3 tests/test_update_job.py

Two small repositories stand in for GitHub and for a unit, as in
test_update_moved. The repository gains a commit whose requirements.txt
names a package this Python does not have, and the unit runs the job:

- where ELMER may install for itself (its own virtual environment), the
  package goes in and the job restarts, and the last step is ticked only when
  the "restarted" process finds itself on the new commit;
- where it may not (a Pi, whose packages come from apt and need sudo), the
  step says what to run, the job still restarts - a version must start
  without its new packages - and the words stay until the package is there;
- a tree with local edits is refused before anything starts.

pip is never run and nothing is installed: "installing" writes a module into
a temporary directory on this Python's path. The restart is a function that
writes down that it was called. Nothing here touches this checkout.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _isolate  # noqa: E402,F401  - before anything from elmer
from elmer import host, update, upgrade  # noqa: E402

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}"
          + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@x",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@x",
           GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)


def git(where, *args):
    done = subprocess.run(("git",) + args, cwd=where, env=ENV, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"git {' '.join(args)} in {where}: {done.stderr.strip()}")
    return done.stdout.strip()


def commit(where, name, text):
    (Path(where) / name).write_text(text)
    git(where, "add", name)
    git(where, "commit", "-q", "-m", f"change {name}")
    return git(where, "rev-parse", "--short", "HEAD")


def states(job):
    return {s["key"]: s["state"] for s in job["steps"]}


def words(job, key):
    return next(s["words"] for s in job["steps"] if s["key"] == key)


def run():
    work = Path(tempfile.mkdtemp(prefix="elmer-update-job-"))
    upstream, unit, shelf = work / "upstream", work / "unit", work / "site"
    upstream.mkdir()
    shelf.mkdir()
    # The temporary "site-packages": what the stub installer writes into,
    # and what the separate Python the job asks can see.
    os.environ["PYTHONPATH"] = str(shelf) + os.pathsep + os.environ.get("PYTHONPATH", "")
    git(upstream, "init", "-q", "-b", "main")
    commit(upstream, "requirements.txt", "Flask>=2.2\n")
    git(work, "clone", "-q", str(upstream), str(unit))

    print("\n-- requirements.txt read as pip, Python and apt name it --")
    (work / "req.txt").write_text("# a comment\nFlask>=2.2\npyserial>=3.4   # the VNA\n"
                                  "sounddevice>=0.4\nsome-thing[extra]>=1 ; python_version>'3'\n\n")
    reqs = upgrade.requirements(work / "req.txt")
    check("four packages, comments and blanks skipped", [r["pip"] for r in reqs],
          ["Flask", "pyserial", "sounddevice", "some-thing"])
    check("  pyserial imports as serial, from python3-serial", (reqs[1]["module"], reqs[1]["apt"]),
          ("serial", "python3-serial"))
    check("  an unknown one by Debian's rule", (reqs[3]["module"], reqs[3]["apt"]),
          ("some_thing", "python3-some-thing"))
    check("  the spec kept whole for pip", reqs[1]["spec"], "pyserial>=3.4")

    print("\n-- the bar counts steps, and the install step by packages --")
    job = upgrade._blank()
    check("nothing over, nothing filled", upgrade.fraction(job), 0.0)
    for s in job["steps"][:3]:
        s["state"] = "done"
    job["steps"][3]["state"] = "doing"
    job["packages"] = {"done": 1, "of": 2, "now": "x"}
    check("three steps and half the packages: 3.5 of 5", upgrade.fraction(job), 0.7)

    real = (update.ROOT, update.CACHE, upgrade.RUN, upgrade.can_install, upgrade.install, upgrade._save)
    update.ROOT, update.CACHE, upgrade.RUN = unit, work / "update.json", work / "update-run.json"
    seen = []
    keep = upgrade._save

    def watched(job):
        seen.append(upgrade.fraction(job))
        keep(job)
    upgrade._save = watched

    def installer(req, python=None):
        (shelf / f"{req['module']}.py").write_text("")
        return True, "installed"
    restarts = []
    try:
        print("\n-- a version that needs a package, where ELMER may install it --")
        update.check()
        tip = commit(upstream, "requirements.txt", "Flask>=2.2\nelmer-test-one>=1\n")
        upgrade.can_install = lambda python=None: True
        upgrade.install = installer
        upgrade._job = upgrade._blank()
        upgrade._run(lambda: restarts.append("restart"))
        job = upgrade.progress()
        check("every step but the last is over", states(job),
              {"fetch": "done", "apply": "done", "check": "done", "install": "done", "restart": "doing"})
        check("  the fetch counted the change", words(job, "fetch"), "1 change")
        check("  the check named what it needs", words(job, "check"), "needs elmer-test-one")
        check("  and it went in", (shelf / "elmer_test_one.py").exists(), True)
        check("  the restart was asked for", restarts, ["restart"])
        check("  the bar at four fifths, not full: the restart is not done until it answers",
              job["fraction"], 0.8)
        check("  and still running", job["running"], True)
        check("the bar never moved backward", seen == sorted(seen), True)

        print("\n-- the restarted process finds itself on the new commit --")
        upgrade._job = None                     # a new process: only the file is left
        job = upgrade.progress()
        check("the last step ticked", states(job)["restart"], "done")
        check("  the job over, and well", (job["running"], job["ok"]), (False, True))
        check("  the bar full", job["fraction"], 1.0)
        check("  on the commit it put in place", (job["to"], git(unit, "rev-parse", "--short", "HEAD")), (tip, tip))
        check("  nothing left to do", job["still_needed"], [])

        print("\n-- a version that needs a package, where only apt can install it --")
        seen.clear()
        commit(upstream, "requirements.txt", "Flask>=2.2\nelmer-test-one>=1\nelmer-test-two>=1\n")
        upgrade.can_install = lambda python=None: False
        upgrade._job = upgrade._blank()
        upgrade._run(lambda: restarts.append("restart"))
        job = upgrade.progress()
        check("the install step needs somebody", states(job)["install"], "you")
        check("  only the new one is asked for", [r["pip"] for r in job["still_needed"]], ["elmer-test-two"])
        check("  by its apt name", job["still_needed"][0]["apt"], "python3-elmer-test-two")
        check("  and what to run is said", job["by_hand"]["command"],
              "install.ps1" if host.WINDOWS else "./install.sh --update")
        check("  the restart still happens: a version starts without its new packages", restarts[-1:], ["restart"])
        check("the bar never moved backward", seen == sorted(seen), True)
        upgrade._job = None
        job = upgrade.progress()
        check("after the restart it is still said", [r["pip"] for r in job["still_needed"]], ["elmer-test-two"])
        (shelf / "elmer_test_two.py").write_text("")
        upgrade._verified["at"] = 0
        job = upgrade.progress()
        check("  and goes away once the package is there", (job["still_needed"], job["by_hand"]), ([], None))

        print("\n-- nothing new to fetch, nothing to install: nothing restarts --")
        n = len(restarts)
        upgrade._job = upgrade._blank()
        upgrade._run(lambda: restarts.append("restart"))
        job = upgrade.progress()
        check("steps", states(job), {"fetch": "done", "apply": "skipped", "check": "done",
                                     "install": "skipped", "restart": "skipped"})
        check("  said as the newest", words(job, "fetch"), "already the newest")
        check("  no restart", len(restarts), n)
        check("  over, well, and the bar full", (job["running"], job["ok"], job["fraction"]), (False, True, 1.0))

        print("\n-- local edits: refused before anything starts --")
        commit(upstream, "other.txt", "x")
        update.check()
        (unit / "requirements.txt").write_text("edited here\n")
        upgrade._job = None
        ok, why = upgrade.start(lambda: restarts.append("restart"))
        check("refused", ok, False)
        check("  for the edits", "local changes" in why, True)
        check("  and the edits still there", (unit / "requirements.txt").read_text(), "edited here\n")
    finally:
        (update.ROOT, update.CACHE, upgrade.RUN, upgrade.can_install, upgrade.install, upgrade._save) = real

    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(run())
