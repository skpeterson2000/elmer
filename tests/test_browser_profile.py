#!/usr/bin/env python3
"""The test browser's throwaway profile is thrown away, wherever the browser
comes from.

    python3 tests/test_browser_profile.py

What is being proved, and why:

- A browser that is a snap - Ubuntu's chromium, /snap/bin/chromium - has a
  /tmp of its own, private to it. A profile made in our /tmp was written
  into the snap's instead: ours stayed empty, our rmtree removed the empty
  folder, and the profile's 280 files stayed behind until a reboot. A suite
  run left some 20,000 there, and a few weeks of runs used up all of /tmp's
  million inodes on 2026-12-02, so nothing could be made in /tmp at all.
  For a snap the profile goes in ~/snap/<name>/common, which the snap and
  we can both see; for any other browser, the system's temporary folder,
  as before.
- With the browser on this machine, whatever it is: its profile has files
  in it, seen from here, while it runs, and is gone when it is closed. On a
  snap that is the leak closed; on CI's Chrome and a Pi's chromium it is
  how it always was. On Windows it caught the same leak another way: the
  browser's children still hold the profile's files a moment after it
  closes, and one try at removing it left it in %TEMP%.

Nothing here touches the network.
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer
import _browser  # noqa: E402

FAILS = []


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


def where():
    print("\n-- where the profile goes --")
    home = tempfile.mkdtemp(prefix="elmer-home-")
    saved = {k: os.environ.get(k) for k in ("HOME", "USERPROFILE")}
    os.environ["HOME"] = os.environ["USERPROFILE"] = home
    try:
        if os.name != "nt":
            got = _browser._profile_base("/snap/bin/chromium")
            check("a snap's: in ~/snap/chromium/common, made if need be",
                  (got, os.path.isdir(got or "")), (str(Path(home) / "snap" / "chromium" / "common"), True))
        check("any other browser's: the system's temporary folder",
              [_browser._profile_base(p) for p in ("/usr/bin/google-chrome-stable", "/usr/bin/chromium", None)],
              [None, None, None])
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(home, ignore_errors=True)


def thrown_away():
    print("\n-- the browser on this machine --")
    chromium = _browser.available()
    check("chromium is on this machine", bool(chromium), True)
    if not chromium:
        return
    b = _browser._Browser(chromium, _browser._free_port(), (), 800, 600)
    try:
        files = sum(len(f) for _, _, f in os.walk(b.profile))
        check("while it runs, its profile has files in it, seen from here (%s)" % ("a snap" if
              _browser._profile_base(chromium) else "not a snap"), files > 0, True)
    finally:
        b.close()
    check("  closed, the profile is gone", os.path.exists(b.profile), False)


def main():
    where()
    thrown_away()
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
