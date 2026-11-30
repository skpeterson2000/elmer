#!/usr/bin/env python3
"""ELMER can hear the radio on a Raspberry Pi, whose apt has no sounddevice.

    python3 tests/test_audio_in.py

What is being proved, and why:

- The copy of sounddevice ELMER ships (elmer/vendor) is the PyPI wheel's,
  byte for byte: held to the hashes its README records, so an edit there is
  a failure here rather than a quiet fork of somebody else's code.
- Where no sounddevice is installed - Raspberry Pi OS and Debian stable,
  which have no package for it and refuse pip - audio_in.sounddevice()
  loads the shipped copy. Proved in a separate Python with the installed
  one hidden, since this machine has one.
- Where one is installed it is used, and the shipped copy is not.
- install.sh no longer asks apt for python3-sounddevice, which apt there
  does not have: one unknown name made apt refuse the whole list, and the
  install stopped. It asks apt about each package first, and checks for
  arecord, how ELMER listens on Linux.
- The update's probe finds the shipped copy too, and asks apt for what it
  needs (python3-cffi, libportaudio2), not for a package that is not there.
- The self-check names arecord on Linux and not on Windows.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer

FAILS = []

SHIPPED = {
    "sounddevice.py": "d77bf40ba945491538dd6a93b5fb8f45d051c10689f0e10c0b928ef89f172891",
    "_sounddevice.py": "d9b58ccf74bdb1c2487eed3cdd47a367f252929cc5079090ebd343b779483531",
}


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


# A Python in which the installed sounddevice cannot be found: only a search
# of elmer/vendor may find it, which is what a Pi without one looks like.
HIDDEN = r"""
import importlib.machinery, json, sys, traceback
sys.path.insert(0, %r)
from elmer import audio_in
VENDOR = str(audio_in.VENDOR)

class OnlyShipped:
    def find_spec(self, name, path=None, target=None):
        if name != "sounddevice":
            return None
        if VENDOR not in sys.path:
            raise ModuleNotFoundError("No module named 'sounddevice'", name=name)
        return importlib.machinery.PathFinder.find_spec(name, [VENDOR])

sys.meta_path.insert(0, OnlyShipped())
try:
    sd = audio_in.sounddevice()
    print(json.dumps({"file": sd.__file__, "version": sd.__version__, "shipped": audio_in.shipped(sd)}))
except Exception as exc:
    # PortAudio may find no sound server on a CI runner; what matters is
    # that the shipped file is the one that got as far as PortAudio.
    files = [f.filename for f in traceback.extract_tb(exc.__traceback__)]
    print(json.dumps({"error": type(exc).__name__, "reached": any(f.startswith(VENDOR) for f in files)}))
"""


def main():
    from elmer import audio_in, diagnostics, host, upgrade

    print("\n-- the shipped copy is the wheel's, byte for byte --")
    for name, want in SHIPPED.items():
        got = hashlib.sha256((audio_in.VENDOR / name).read_bytes()).hexdigest()
        check(name, got, want)
    readme = (audio_in.VENDOR / "README.md").read_text(encoding="utf-8")
    check("  and the README records the same hashes", all(h in readme for h in SHIPPED.values()), True)
    check("  with its license beside it", "Matthias Geier" in (audio_in.VENDOR / "LICENSE.sounddevice")
          .read_text(encoding="utf-8"), True)

    print("\n-- where none is installed, the shipped copy is the one loaded --")
    done = subprocess.run([sys.executable, "-c", HIDDEN % str(ROOT)], capture_output=True, text=True, timeout=120)
    got = json.loads((done.stdout.strip().splitlines() or ["{}"])[-1])
    if "error" in got:
        check("the shipped copy got as far as PortAudio (" + got["error"] + ")",
              (got["error"] in ("PortAudioError", "OSError"), got["reached"]), (True, True))
    else:
        check("the shipped copy, version 0.5.6", (got.get("shipped"), got.get("version")), (True, "0.5.6"))

    print("\n-- where one is installed, it is the one used --")
    try:
        import sounddevice as installed   # noqa: F401
        have = True
    except Exception:  # noqa: BLE001 - absent, or PortAudio with nothing to hear
        have = False
    if have:
        check("the installed sounddevice, not the shipped copy", audio_in.shipped(audio_in.sounddevice()), False)
    else:
        print("  (no sounddevice installed on this machine; nothing to compare)")

    print("\n-- install.sh asks apt only for what apt has --")
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    check("it no longer asks for python3-sounddevice", "python3-sounddevice" in script, False)
    check("  it asks for cffi and the PortAudio library", "python3-cffi libportaudio2" in script, True)
    check("  it asks apt about each package before installing", "Candidate: [^(]" in script, True)
    check("  and it checks for arecord, from alsa-utils", "check_bin arecord alsa-utils" in script, True)

    print("\n-- the update asks apt for what the shipped copy needs --")
    reqs = upgrade.requirements()
    sd = [r for r in reqs if r["pip"] == "sounddevice"]
    check("sounddevice's apt names", sd[0]["apt"] if sd else None, "python3-cffi libportaudio2")

    print("\n-- the self-check names arecord on Linux only --")
    real = host.WINDOWS
    try:
        host.WINDOWS = False
        line = diagnostics.listening_line() or ""
        check("on Linux, an arecord line", line.split()[0] if line else None, "arecord")
        check("  saying present, or what puts it back", ("present" in line) or ("install.sh" in line), True)
        host.WINDOWS = True
        check("on Windows, none", diagnostics.listening_line(), None)
    finally:
        host.WINDOWS = real

    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
