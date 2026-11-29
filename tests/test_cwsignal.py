#!/usr/bin/env python3
"""The CW bench's synthesizer makes what it says it makes.

    python3 tests/test_cwsignal.py

Everything the bench will say about a decoder rests on this module, so its
own numbers are measured back from the samples rather than trusted:

- a keyer is PARIS timing exactly, Farnsworth too; a hand strays and its
  dash ratio moves; a bug's dots stay machine-even through the drift;
- the key-down tone has the power and the pitch asked for, and its edges
  are raised cosines of the width asked for, centred so a mark is as long
  at half height as the fist made it;
- the signal-to-noise ratio, measured from the samples in 2500 Hz, is the
  ratio asked for within 0.2 dB;
- a fading path's Doppler spread, measured from a long run, is the
  F.1487 figure (its 2-sigma width) within 5%, its envelope is Rayleigh,
  and the two-path channel keeps the mean power;
- the same seed gives the same samples, and another seed does not.
"""
import math
import random
import sys
import tempfile
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _isolate  # noqa: E402,F401  - before anything from elmer
import numpy as np  # noqa: E402
from elmer import cw, cwsignal  # noqa: E402

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


def near(label, got, want, within):
    ok = abs(got - want) <= within
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got:.4g} (want {want:.4g} ± {within:.3g})")
    if not ok:
        FAILS.append(label)


def band_power(x, rate, lo, hi):
    """The power of a real signal between lo and hi Hz, from its spectrum."""
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1.0 / rate)
    sel = (f >= lo) & (f < hi)
    # Parseval for a real signal: one-sided bins count twice
    return 2.0 * np.sum(np.abs(spec[sel]) ** 2) / len(x) ** 2


def main():
    print("\n-- the fist --")
    els = cwsignal.elements("PARIS", 20, "keyer")
    near("PARIS at 20 wpm is 43 dits of 60 ms, its word gap aside", sum(ms for _, ms in els), 43 * 60.0, 1e-9)
    check("  and starts with a mark", els[0][0], "m")
    far = cwsignal.elements("PARIS PARIS", 20, "keyer", effective_wpm=10)
    t = cw.timing(20, 10)
    check("Farnsworth keeps the characters at 20 wpm", [ms for k, ms in far if k == "m"][:2], [60.0, 180.0])
    near("  and stretches the gap between words", max(ms for k, ms in far if k == "s"), t["word_gap"], 1e-9)
    near("  and between letters", sorted({round(ms, 6) for k, ms in far if k == "s"})[-2], t["char_gap"], 1e-6)
    hand = cwsignal.elements("THE QUICK BROWN FOX 73", 20, "hand", random.Random(3))
    marks = sorted(ms for k, ms in hand if k == "m")
    dits, dahs = marks[:len(marks) // 3], marks[-len(marks) // 3:]
    ratio = np.median(dahs) / np.median(dits)
    check("a hand's dash ratio is its own, between 2.5 and 4 or near it", bool(2.2 < ratio < 4.5), True)
    check("  and no two of its dits alike", len(set(round(ms, 6) for ms in dits)) == len(dits), True)
    check("  the same seed, the same fist", hand == cwsignal.elements("THE QUICK BROWN FOX 73", 20, "hand",
                                                                       random.Random(3)), True)
    bug = cwsignal.elements("5NN 5NN HHH", 20, "bug", random.Random(4))
    bug_dits = {round(ms, 9) for k, ms in bug if k == "m" and ms < 100}
    check("a bug's dots are machine-even, through the drift", bug_dits, {60.0})
    check("  and its dashes are not", len({round(ms, 6) for k, ms in bug if k == "m" and ms > 100}) > 1, True)

    print("\n-- the tone --")
    rate, amp = cwsignal.RATE, 0.5
    env, mk = cwsignal.envelope([["m", 2000.0]], rate)
    x = np.real(amp * env * cwsignal.tone(len(env), 600.0, rate))
    a, b = mk[0]
    steady = x[a + 400:b - 400]
    near("key-down power is A^2/2", float(np.mean(steady ** 2)), amp ** 2 / 2, amp ** 2 / 2 * 0.005)
    spec = np.abs(np.fft.rfft(steady * np.hanning(len(steady)), 16 * len(steady)))
    f = np.fft.rfftfreq(16 * len(steady), 1.0 / rate)
    near("the pitch is 600 Hz", float(f[np.argmax(spec)]), 600.0, 0.5)
    rise = env[a - 40:a + 40]
    t10, t90 = np.argmax(rise >= 0.1), np.argmax(rise >= 0.9)
    near("the 10-90% rise is a 5 ms raised cosine's, 0.59 of it", (t90 - t10) / rate * 1000.0,
         0.59 * cwsignal.EDGE_MS, 0.3)
    half = np.where(env >= 0.5)[0]
    near("a mark is as long at half height as the fist made it, in samples", half[-1] - half[0] + 1, b - a, 1)
    check("  nothing jumps: the largest step between samples is small",
          float(np.max(np.abs(np.diff(env)))) < 0.2, True)

    print("\n-- the noise: the ratio asked for is the ratio measured --")
    for snr in (0.0, -10.0, 10.0):
        tr = cwsignal.trial(11, "groups", 20, "keyer", "flat", snr)
        noise = band_power(tr["noise"], rate, 300.0, 300.0 + cwsignal.NOISE_BW)
        measured = 10 * math.log10(tr["signal_power"] / noise)
        near(f"SNR {snr:+.0f} dB in 2500 Hz, measured from the samples", measured, snr, 0.2)
    near("a 500 Hz filter hears the same thing 7 dB better", cwsignal.snr_in(500, 0.0), 6.99, 0.01)

    print("\n-- the channel: F.1487's figures, measured back --")
    rng = np.random.default_rng(5)
    for spread, r in ((1.0, 200), (10.0, 1000), (30.0, 2000)):
        g = cwsignal.fading_tap(2 ** 19, r, spread, rng)
        p = np.abs(np.fft.fft(g)) ** 2
        f = np.fft.fftfreq(len(g), 1.0 / r)
        sigma = math.sqrt(np.sum(f ** 2 * p) / np.sum(p))
        near(f"{spread:g} Hz spread: the Doppler spectrum's 2-sigma width", 2 * sigma, spread, spread * 0.05)
        power = np.abs(g) ** 2
        near("  mean power 1", float(np.mean(power)), 1.0, 0.1)
        near("  Rayleigh: below a tenth of the mean about 9.5% of the time",
             float(np.mean(power < 0.1 * np.mean(power))), 1 - math.exp(-0.1), 0.015)
    check("every named condition is in the table, delay and spread",
          sorted(k for k, v in cwsignal.CHANNELS.items() if v), sorted(
              ["low-quiet", "low-moderate", "low-disturbed", "mid-quiet", "mid-moderate", "mid-disturbed",
               "mid-nvis", "high-quiet", "high-moderate", "high-disturbed"]))
    check("  as F.1487-0 Annex 3 gives them (high-disturbed)", cwsignal.CHANNELS["high-disturbed"], (7.0, 30.0))
    n = rate * 30
    x = 0.5 * cwsignal.tone(n, 600.0, rate)
    y = cwsignal.channel(x, "high-disturbed", rate, np.random.default_rng(8))
    near("two paths keep the mean power, over a long fading run", float(np.mean(np.abs(y) ** 2)),
         float(np.mean(np.abs(x) ** 2)), 0.25 * 0.12)

    print("\n-- the same seed, the same trial --")
    one = cwsignal.trial(21, "contact", 18, "hand", "mid-disturbed", -3, drift_hz=4, qrm=2, qrn_per_s=0.5,
                         carrier_db=-10)
    two = cwsignal.trial(21, "contact", 18, "hand", "mid-disturbed", -3, drift_hz=4, qrm=2, qrn_per_s=0.5,
                         carrier_db=-10)
    other = cwsignal.trial(22, "contact", 18, "hand", "mid-disturbed", -3, drift_hz=4, qrm=2, qrn_per_s=0.5,
                           carrier_db=-10)
    check("the same seed, the same samples", np.array_equal(one["samples"], two["samples"]), True)
    check("  and the same text", one["text"], two["text"])
    check("another seed, other samples", np.array_equal(one["samples"], other["samples"]), False)
    check("  the QRM is recorded", len(one["qrm"]), 2)

    print("\n-- the text, and what a perfect decoder prints --")
    check("a prosign is its letters", cwsignal.truth("TU 73 <SK>"), "TU 73 SK")
    g = cwsignal.groups(random.Random(2), count=50)
    check("groups are five characters each, a prosign counted as one",
          all(len(w.replace("<", "").replace(">", "")) in (5, 6, 7, 8) for w in g.split()), True)
    check("  drawn from the alphabet, figures and the common signs",
          set(cwsignal.truth(g).replace(" ", "")) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/?.,"), True)
    p = cwsignal.park(random.Random(9))
    check("a park exchange is keyable", bool(cw.encode(p)), True)

    print("\n-- a file of it --")
    path = Path(tempfile.mkdtemp(prefix="elmer-cw-")) / "trial.wav"
    cwsignal.write_wav(path, one["samples"])
    with wave.open(str(path)) as w:
        check("8000 Hz, mono, 16-bit, every sample", (w.getframerate(), w.getnchannels(), w.getsampwidth(),
                                                     w.getnframes()), (8000, 1, 2, len(one["samples"])))

    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
