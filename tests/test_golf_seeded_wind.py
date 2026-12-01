#!/usr/bin/env python3
"""A seeded round of golf feels the same wind every time it is run.

    python3 tests/test_golf_seeded_wind.py

The wind's direction is drawn from a generator of its own, seeded from the
round's. It was seeded with hash() of the round generator's state, which
ends in None - and up to Python 3.11, Raspberry Pi OS bookworm's and CI's
Linux runner's, hash(None) is where None sits in memory, different in every
process. So a round with a seed drew a different wind each run there, and
test_golf_card's "a good drive finds the fairway" passed or failed by the
run. This plays the same seeds in two separate Python processes and asks
for the same wind in both, and for the seeds to give different winds from
each other, as they should.

Nothing here touches the network.
"""
import json
import os
import subprocess
import sys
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


WINDS = (
    "import sys, json; sys.path.insert(0, %r)\n"
    "from elmer import golf\n"
    "pb = golf.course('pebble-beach')\n"
    "print(json.dumps([round(golf.Golf(['a'], pb, holes=[1], seed=s).day.wind_deg, 6) for s in range(12)]))\n"
    % str(ROOT))


def winds():
    out = subprocess.run([sys.executable, "-c", WINDS], capture_output=True, text=True, env=dict(os.environ),
                         check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def main():
    print("\n-- the same seeds, in two processes --")
    first, second = winds(), winds()
    check("twelve seeded rounds feel the same wind in both", first, second)
    check("  and the seeds are not all one wind", len(set(first)) > 6, True)
    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
