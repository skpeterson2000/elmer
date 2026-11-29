#!/usr/bin/env python3
"""Repair sets edits aside; it does not throw them away.

    python3 tests/test_repair_stash.py

install.sh's repair used to put drifted tracked files back with
`git checkout -- .`, which an operator confirmed believing it was fetching
updates - and a morning's uncommitted work went with it. It now uses `git
stash`, which leaves the files exactly as clean and keeps the edits, and
`git stash pop` brings them back.

The function is lifted out of install.sh as it stands and run in a small
throwaway repository, with the installer's printing and its yes/no question
stood in for, so the test proves the shipped code rather than a copy of it.
The repository has no git identity, as a unit that only ever pulls has
none, because stash records one.

install.sh is the Linux and Pi installer; Windows has install.ps1, which has
no repair. Where there is no bash the test says so and passes.
"""
import os
import re
import shutil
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
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


# No identity anywhere: neither the user's nor the system's git config.
ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
           GIT_CONFIG_NOSYSTEM="1", HOME=tempfile.mkdtemp(prefix="elmer-home-"))
for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "EMAIL"):
    ENV.pop(name, None)


def git(where, *args, env=None):
    done = subprocess.run(("git",) + args, cwd=where, env=env or ENV, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout.strip()


def main():
    bash = shutil.which("bash")
    if not bash or sys.platform == "win32":
        print("  install.sh is the Linux installer and there is no bash here; nothing to test")
        print("\nALL PASS")
        return 0
    text = (ROOT / "install.sh").read_text(encoding="utf-8")
    match = re.search(r"^repair_tracked_files\(\) \{\n.*?^\}\n", text, re.S | re.M)
    check("the repair function is in install.sh", bool(match), True)
    if not match:
        print(f"\nFAILURES: {FAILS}")
        return 1

    work = Path(tempfile.mkdtemp(prefix="elmer-repair-"))
    who = dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@x", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@x")
    git(work, "init", "-q", "-b", "main")
    (work / "a.txt").write_text("as shipped\n")
    (work / "mine.txt").write_text("somebody's own file\n")
    git(work, "add", "a.txt", env=who)
    git(work, "commit", "-q", "-m", "ship", env=who)
    (work / "a.txt").write_text("a morning's work\n")

    script = ("set -euo pipefail\n"
              "AMBER= OFF= BOLD= DIM=\n"
              "ok() { echo \"OK $*\"; }\nbad() { echo \"BAD $*\"; }\nwarn() { echo \"WARN $*\"; }\n"
              "head2() { :; }\nis_checkout() { return 0; }\nconfirm_destructive() { return 0; }\n"
              + match.group(0) + "repair_tracked_files\n")
    done = subprocess.run([bash, "-c", script], cwd=work, env=ENV, capture_output=True, text=True)
    said = done.stdout + done.stderr

    print("\n-- a drifted file, put back and kept --")
    check("the repair ran", done.returncode, 0)
    check("  it said the edits were set aside", "edits set aside as" in said, True)
    check("  and how to have them back", "git stash pop" in said, True)
    check("the file is as the repository has it", (work / "a.txt").read_text(), "as shipped\n")
    check("  the tree is clean, so an update can run",
          git(work, "status", "--porcelain", "--untracked-files=no"), "")
    check("an untracked file is left alone", (work / "mine.txt").read_text(), "somebody's own file\n")
    stashes = git(work, "stash", "list")
    check("the edits are in the stash, named for the repair", "ELMER repair" in stashes, True)
    git(work, "stash", "pop", "-q", env=who)
    check("git stash pop brings the morning's work back", (work / "a.txt").read_text(), "a morning's work\n")

    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
