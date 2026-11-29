#!/usr/bin/env python3
"""ELMER's baseline CW decoder, and the bench's proving trial.

    python3 tests/test_cwdecode.py

The plan (docs/plans/cw-decoder.md) says the bench measures nothing until
it has proved itself: a clean keyer at +20 dB through a flat channel must
decode perfectly, or the bench is wrong, not the decoder. That is proved
here at 10, 20 and 35 WPM on all three kinds of text.

Then the baseline's own pieces: a prosign is read as a prosign; a flicker
shorter than 5 ms is taken out and a longer run keeps its length; a
character is printed two dots after its last element, as a live decoder
could first know it. And a small fixed bench, run here so its numbers are
pinned: where the baseline's error rate falls through 10% on a flat
channel, and that it does not on a fading one - the number every later
phase has to beat, and the weakness it has to fix.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import _isolate  # noqa: E402,F401  - before anything from elmer
import numpy as np  # noqa: E402
import cwbench  # noqa: E402
from elmer import cwdecode, cwsignal  # noqa: E402

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


def main():
    print("\n-- the proving trial: a clean keyer at +20 dB, copied perfectly --")
    imperfect = []
    for kind in ("groups", "contact", "park"):
        for wpm in (10, 20, 35):
            for seed in (1, 2):
                t = cwsignal.trial(seed, kind, wpm, "keyer", "flat", 20)
                s = cwbench.score(t, cwdecode.baseline(t["samples"], t["rate"]))
                if s["cer"]:
                    imperfect.append((kind, wpm, seed, s["printed"]))
    check("groups, contacts and park exchanges at 10, 20 and 35 WPM, every one perfect", imperfect, [])

    print("\n-- the baseline's pieces --")
    check("a code that is a prosign and a sign is read as the prosign",
          [cwdecode.read_code(c) for c in (".-.-.", "-...-", "-.--.", "...-.-", ".-.-.-", "-.-")],
          ["<AR>", "<BT>", "<KN>", "<SK>", ".", "K"])
    check("  a code nobody sends is nothing", cwdecode.read_code(".-.-.-.-.-"), None)
    k = np.array([0] * 10 + [1] + [0] * 10 + [1] * 20 + [0] * 2 + [1] * 20 + [0] * 10, bool)
    check("a flicker taken out, a short gap filled, the rest kept",
          cwdecode.runs(cwdecode.steady(k, 5)), [(False, 0, 21), (True, 21, 63), (False, 63, 73)])
    t = cwsignal.trial(4, "CQ POTA DE K1ABC K", 20, "keyer", "flat", 20)
    out = cwdecode.baseline(t["samples"], t["rate"])
    times = [at for at, _ in out]
    check("printed in time order", times == sorted(times), True)
    s = cwbench.score(t, out)
    check("  copied whole", (s["cer"], s["calls_right"]), (0.0, 1))
    check("  each character two dots (120 ms at 20 WPM) after it ends",
          round(s["delay_median"], 3), 0.12)
    check("the pitch found from the spectrum", round(cwdecode.find_pitch(t["samples"], t["rate"])), 600)
    check("a recording too short to hold anything gives nothing", cwdecode.baseline(np.zeros(100), 8000), [])

    print("\n-- a small fixed bench, pinned: the numbers to beat --")
    flat = cwbench.sweep(cwdecode.baseline, [-4, -2, 0, 2, 4, 6], trials=6, seed=1, text="groups", wpm=20,
                         fist="keyer", chan="flat")
    cross = flat["crossing"]
    print(f"        flat channel: 10% crossed at {cross}")
    check("flat: the baseline reaches 10% errors between 0 and +5 dB in 2500 Hz",
          "snr" in cross and 0.0 <= cross["snr"] <= 5.0, True)
    fading = cwbench.sweep(cwdecode.baseline, [0, 6, 12], trials=4, seed=1, text="groups", wpm=20,
                           fist="keyer", chan="mid-moderate")
    print(f"        mid-latitude moderate fading: {[round(r['cer'], 2) for r in fading['rows']]}")
    check("fading: it never gets there by +12 dB - the fixed threshold loses every fade",
          "above" in fading["crossing"], True)
    junk = cwbench.nothing(cwdecode.baseline, seconds=30, trials=2)
    print(f"        from noise alone: {junk:.0f} characters a minute")
    check("from noise alone it prints, and the bench counts it", junk > 0, True)

    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
