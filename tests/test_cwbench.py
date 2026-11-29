#!/usr/bin/env python3
"""The CW bench scores a decode the way the plan says, on decodes made by
hand with their scores worked out first.

    python3 tests/test_cwbench.py

- The character error rate is the edit distance over the length sent:
  a dropped letter, a wrong letter and an extra letter each cost one, so
  printing more cannot buy a better score; spaces count.
- A callsign is right only whole; one printed that was never sent is
  counted as invented, apart from the rest; reports, 100W and P2P are not
  callsigns.
- Fields come back by kind: the report, the name, the QTH, the park.
- Text from nothing is characters a minute.
- A timed decode gives each character's delay from the end of its last
  element, and the lock time - worked out here on a real synthesized trial
  with a decode printed a known time after each character.
- Wilson's interval and the 10% crossing match figures worked by hand, and
  the bootstrap repeats exactly for a seed.
- FLDigi hears eight seconds of the trial's own noise before it, because
  from silence it prints junk while it settles, and what it prints in
  those seconds is not scored.
"""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import _isolate  # noqa: E402,F401  - before anything from elmer
import cwbench  # noqa: E402
from elmer import cwsignal  # noqa: E402

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


def near(label, got, want, within=1e-3):
    ok = got is not None and abs(got - want) <= within
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r} (want {want} ± {within})")
    if not ok:
        FAILS.append(label)


def main():
    print("\n-- reading what a decoder printed --")
    check("upper case, single spaces, a prosign as its letters", cwbench.normalize("  cq  de k1abc <ar> "),
          "CQ DE K1ABC AR")
    check("another decoder's prosign table", cwbench.normalize("TU 73 %", {"%": "SK"}), "TU 73 SK")
    text, times = cwbench.flatten([(1.0, "CQ "), (1.5, " DE"), (2.0, " K1ABC  ")])
    check("a timed decode joined, spacing normalized across the pieces", text, "CQ DE K1ABC")
    check("  each character keeps its time", (times[0], times[3], times[-1]), (1.0, 1.5, 2.0))

    print("\n-- the character error rate --")
    check("the same: no errors", cwbench.cer("PARIS", "PARIS"), 0.0)
    check("a letter dropped: one in five", cwbench.cer("PARIS", "PAIS"), 0.2)
    check("a letter wrong: one in five", cwbench.cer("PARIS", "PAXIS"), 0.2)
    check("a letter added costs the same: one in five", cwbench.cer("PARIS", "PARIXS"), 0.2)
    check("printing nothing: every character", cwbench.cer("PARIS", ""), 1.0)
    check("printing more than was sent goes past 1", cwbench.cer("EE", "EEEEEE"), 2.0)
    check("a word space missed is an error", cwbench.cer("CQ DE", "CQDE"), 0.2)
    check("nothing sent: no rate - that is text from nothing", cwbench.cer("", "EET"), None)
    ops = cwbench.align("KITTEN", "SITTING")
    check("the alignment is the natural one", "".join(op for op, _, _ in ops), "S===S=I")

    print("\n-- callsigns, whole --")
    check("reports, power and P2P are not callsigns",
          sorted(cwbench.calls("5NN 599 100W P2P AA0IHH W1AW/P 3DA0X VE3ABC UA4H")),
          sorted(["AA0IHH", "W1AW/P", "3DA0X", "VE3ABC", "UA4H"]))
    check("one letter wrong is a different station, and it was invented",
          cwbench.call_score("CQ DE AA0IHH AA0IHH K", "CQ DE AA0IHH AA0IHG K"), (1, 2, 1))
    check("a call sent twice and printed once is one of two",
          cwbench.call_score("K1ABC K1ABC", "K1ABC"), (1, 2, 0))
    check("a call run into the next word is lost - and what was printed is a call nobody sent",
          cwbench.call_score("DE K1ABC K", "DE K1ABCK"), (0, 1, 1))

    print("\n-- fields --")
    ref = "K1ABC DE W9XYZ UR RST 579 579 NAME LEE QTH OH K"
    check("by kind: the report twice, the name, the QTH missed",
          cwbench.field_score(ref, "K1ABC DE W9XYZ UR RST 579 579 NAME LEE QTH OK K"),
          {"report": (2, 2), "name": (1, 1), "qth": (0, 1)})
    check("a park reference", cwbench.field_score("P2P US-1207 US-1207 BK", "P2P US-1207 US-1201 BK"),
          {"park": (1, 2)})

    print("\n-- text from nothing --")
    check("six characters in thirty seconds: twelve a minute", cwbench.invented("EE T TE E", 30.0), 12.0)

    print("\n-- delay and lock, on a real trial --")
    trial = cwsignal.trial(3, "CQ POTA DE K1ABC K", 20, "keyer", "flat", None)
    ends = cwbench.char_ends(trial)
    check("a time for every character of the truth, none for a space",
          (len(ends), ends.count(None)), (len(trial["truth"]), trial["truth"].count(" ")))
    # A decoder that prints each character a quarter second after it ends,
    # and each space with the next word.
    pieces = []
    for ch, end in zip(trial["truth"], ends):
        pieces.append((end + 0.25, ch) if end is not None else (pieces[-1][0], " "))
    s = cwbench.score(trial, pieces)
    check("copied whole", (s["cer"], s["calls_right"], s["calls_sent"]), (0.0, 1, 1))
    near("every character printed a quarter second after it ends", s["delay_median"], 0.25, 1e-9)
    first = trial["marks"][0][0] / trial["rate"]
    fifth = [e for e in ends if e is not None][4] + 0.25   # C Q P O T: the fifth non-space character
    near("locked when the fifth character in a row is printed", s["lock"], fifth - first, 1e-9)
    late = [(t + (5.0 if i < 8 else 0.0), ch) for i, (t, ch) in enumerate(pieces)]
    wrong = [(t, "E" if i < 6 else ch) for i, (t, ch) in enumerate(pieces)]
    check("an untimed decode has no delay to give", "delay_median" in cwbench.score(trial, trial["truth"]), False)
    check("garbage at the start pushes the lock later",
          cwbench.score(trial, wrong)["lock"] > s["lock"], True)
    check("  and a late printer shows in the delay", cwbench.score(trial, late)["delay_90"] > 1.0, True)

    print("\n-- the intervals, and the number the comparison is quoted by --")
    lo, hi = cwbench.wilson(5, 10)
    near("Wilson, 5 in 10: lower", lo, 0.2366)
    near("  upper", hi, 0.7634)
    near("Wilson, 0 in 10: upper is not zero - nothing seen is not never", cwbench.wilson(0, 10)[1], 0.2775)
    check("  nothing tried: nothing known", cwbench.wilson(0, 0), (0.0, 1.0))
    cross = cwbench.crossing([(-10, 0.8), (-5, 0.3), (0, 0.05), (5, 0.01)])
    want = -5 + 5 * (math.log10(0.1) - math.log10(0.3)) / (math.log10(0.05) - math.log10(0.3))
    near("10% crossed between -5 and 0 dB, on the log of the rate", cross["snr"], want, 0.01)
    check("  already under it at the weakest tested: said so", cwbench.crossing([(-6, 0.05), (0, 0.0)]),
          {"below": -6})
    check("  still over it at the strongest: said so", cwbench.crossing([(-6, 0.9), (0, 0.4)]), {"above": 0})
    pairs = [(3, 50), (0, 40), (10, 60), (1, 45)]
    check("the bootstrap repeats for a seed", cwbench.bootstrap(pairs, 7), cwbench.bootstrap(pairs, 7))
    lo, hi = cwbench.bootstrap(pairs, 7)
    rate = cwbench.pooled_cer(pairs)
    check("  and its interval holds the pooled rate", lo <= rate <= hi, True)

    print("\n-- many trials, summarized with their counts --")
    scores = [cwbench.score({"truth": "CQ DE K1ABC K", "samples": [0] * 80000, "rate": 8000, "marks": []}, hyp)
              for hyp in ("CQ DE K1ABC K", "CQ DE K1ABD K", "CQ DE K1ABC K", "")]
    summ = cwbench.summarize(scores)
    check("four trials, the call right in two of them", (summ["trials"], summ["calls"]), (4, (2, 4)))
    near("  the pooled error rate", summ["cer"], (0 + 1 + 0 + 13) / 52)
    check("  an interval beside each rate", (len(summ["cer_95"]), len(summ["calls_95"])), (2, 2))
    check("  the invented call counted", summ["calls_invented"], 1)

    print("\n-- FLDigi's settings: the operator's copied, never touched --")
    import tempfile
    home = Path(tempfile.mkdtemp(prefix="elmer-home-"))
    (home / ".fldigi").mkdir()
    own = ("<FLDIGI_DEFS>\n<AUDIOIO>3</AUDIOIO>\n<CWBANDWIDTH>150</CWBANDWIDTH>\n<CWMFILT>0</CWMFILT>\n"
           "<CWSPEED>18</CWSPEED>\n</FLDIGI_DEFS>\n")
    (home / ".fldigi" / "fldigi_def.xml").write_text(own, encoding="utf-8")
    real_home = Path.home
    Path.home = classmethod(lambda cls: home)
    try:
        fl = cwbench.FLDigi(settings={"CWMFILT": 1, "CWUSESOMDECODING": 1}, workdir=home / "bench")
        fl._config()
    finally:
        Path.home = real_home
    made = (home / "bench" / "config" / "fldigi_def.xml").read_text(encoding="utf-8")
    check("the operator's own file is untouched", (home / ".fldigi" / "fldigi_def.xml").read_text(encoding="utf-8"),
          own)
    check("  the copy's audio points at the bench (PulseAudio)", "<AUDIOIO>2</AUDIOIO>" in made, True)
    check("  a setting asked for is laid over the operator's", "<CWMFILT>1</CWMFILT>" in made, True)
    check("  one the file did not have is added", "<CWUSESOMDECODING>1</CWUSESOMDECODING>" in made, True)
    check("  the rest is the operator's", "<CWBANDWIDTH>150</CWBANDWIDTH>" in made, True)
    check("  and every CW setting is recorded for the results file",
          (fl.cw_settings.get("CWSPEED"), fl.cw_settings.get("CWMFILT")), ("18", "1"))

    check("a copy on another port gets a sound card of its own, so several can run side by side",
          (cwbench.FLDigi(workdir=home / "a").SINK, cwbench.FLDigi(port=7412, workdir=home / "b").SINK),
          ("elmer-bench", "elmer-bench-7412"))

    print("\n-- FLDigi hears noise before a trial, as from a radio --")
    t = cwsignal.trial(7, snr_db=0.0, text="park")
    padded = cwbench.settled(t["samples"], t["rate"], 8.0)
    check("eight seconds go in front of the trial", len(padded) - len(t["samples"]), 8 * t["rate"])
    check("  and the trial follows them unchanged", bool((padded[8 * t["rate"]:] == t["samples"]).all()), True)
    first_mark = t["marks"][0][0]
    check("  the noise is the trial's own, from before its first mark",
          bool(set(padded[:8 * t["rate"]].tolist()) <= set(t["samples"][:first_mark].tolist())), True)
    check("  and as strong",
          round(float((padded[:8 * t["rate"]] ** 2).mean() / (t["samples"][:first_mark] ** 2).mean()), 1), 1.0)
    check("what is printed while FLDigi settles is not scored; the rest is timed from the trial's start",
          cwbench.after_settling([(1.2, "E"), (4.4, "E "), (9.5, "K"), (10.0, "E4I")], 8.0),
          [(1.5, "K"), (2.0, "E4I")])
    check("  FLDigi settles before every trial", cwbench.FLDigi.SETTLE_S, 8.0)

    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
