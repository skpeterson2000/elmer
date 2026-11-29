#!/usr/bin/env python3
"""The CW decoder bench: how a decoder's copy is scored.

    python3 tools/cwbench.py                          # the baseline, flat channel
    python3 tools/cwbench.py --channel mid-moderate --snr -10:12:2 --trials 20
    python3 tools/cwbench.py --text contact --fist hand --wpm 18

This is step 2 of docs/plans/cw-decoder.md. elmer/cwsignal.py makes a trial
with the text that was sent recorded; this scores what a decoder printed
against it. Running the decoders - ELMER's directly, FLDigi through a
virtual audio cable - and writing the results file are step 4, and go in
this file beside the scoring.

What is scored, for each trial:

- **Character error rate**: the edit distance between what was sent and
  what was printed, over the length sent. A printed character that was
  never sent costs as much as one that was missed, so a decoder cannot
  buy accuracy by guessing. Spaces count: a missed word space runs two
  words together, and a callsign run into the next word is a callsign lost.
- **Callsigns right, whole**: of the calls sent, how many came back
  exactly. One letter wrong is a different station and counts as wrong;
  and a call printed that was never sent is counted on its own, as an
  invented callsign, because to somebody learning it is the worst thing a
  decoder can print.
- **Fields right**: the report, the name, the QTH, the park reference.
- **Text from nothing**: characters printed a minute, for trials that are
  noise alone or a signal below anything copyable.
- **Delay**: how long after a character's last element ended it was
  printed, for a decoder whose output is timed.
- **Speed lock**: how long after the first element before the decoder is
  reading correctly - the print time of the fifth character of its first
  run of five right.

Every rate is given with the number behind it and a 95% interval: Wilson's
for the proportions, and for the character error rate - errors over
characters, pooled across trials, which is not a proportion because
insertions can take it past 1 - a bootstrap over the trials, seeded. The
comparison is quoted by one number per decoder and channel: the
signal-to-noise ratio at which the error rate falls through 10%
(crossing()).

A decoder's output is either a string, or a list of (seconds, text) pieces
as it printed them, which is what delay and speed lock need.
"""
import math
import random
import re
from collections import Counter
from pathlib import Path

# A callsign, by the ITU's pattern: a prefix of one or two letters, a
# letter and a figure, or a figure and one or two letters (3DA0, Eswatini);
# then a figure; then one to four letters; then perhaps /P, /QRP, /7. 5NN,
# 599, 100W and the like fail it, as they should.
CALL = re.compile(r"^(?:[A-Z]{1,2}|[A-Z][0-9]|[0-9][A-Z]{1,2})[0-9][A-Z]{1,4}(?:/[A-Z0-9]{1,4})?$")
# Words that have a callsign's shape and are not one.
NOT_CALLS = {"P2P"}
REPORT = re.compile(r"^[1-5][1-9N][1-9N]$")
PARK = re.compile(r"^[A-Z0-9]{1,4}-[0-9]{4,5}$")

# How a decoder writes a prosign, mapped to its letters, which is how the
# bench's truth writes it (cwsignal.truth). ELMER's own form is the
# bracketed one. FLDigi prints prosigns as single characters that its CW
# configuration sets; the harness reads that configuration and passes the
# table, rather than this guessing it.
ELMER_PROSIGNS = {"<AR>": "AR", "<SK>": "SK", "<BT>": "BT", "<KN>": "KN", "<AS>": "AS", "<BK>": "BK",
                  "<VE>": "VE", "<HH>": "HH", "<KA>": "KA"}

RUN = 5                       # characters right in a row that count as reading it
LEVEL = 0.10                  # the error rate the comparison is quoted at


# --------------------------------------------------------------------------
# reading a decoder's output
# --------------------------------------------------------------------------

def normalize(text, prosigns=None):
    """Upper case, a prosign as its letters, single spaces, no ends."""
    text = str(text or "").upper()
    for written, letters in (prosigns or ELMER_PROSIGNS).items():
        # its letters where it stands, no spaces added: the truth writes a
        # prosign inside a group the same way (cwsignal.truth, cw.plain)
        text = text.replace(written.upper(), letters)
    return " ".join(text.split())


def flatten(decoded, prosigns=None):
    """A decoder's output as one normalized string, and for each character
    of it the time it was printed (None for an untimed decode).

    A timed decode is [(seconds, text), ...]; each piece is normalized
    alone so its characters keep their times, then the pieces are joined
    with the spacing normalized across the joins."""
    if isinstance(decoded, str) or decoded is None:
        text = normalize(decoded, prosigns)
        return text, [None] * len(text)
    chars, times = [], []
    for at, piece in decoded:
        raw = str(piece or "").upper()
        for written, letters in (prosigns or ELMER_PROSIGNS).items():
            raw = raw.replace(written.upper(), letters)
        for ch in raw:
            if ch.isspace():
                ch = " "
                if not chars or chars[-1] == " ":
                    continue
            chars.append(ch)
            times.append(float(at))
    while chars and chars[-1] == " ":
        chars.pop()
        times.pop()
    return "".join(chars), times


# --------------------------------------------------------------------------
# the edit distance, and what it lines up
# --------------------------------------------------------------------------

def align(ref, hyp):
    """The cheapest way to turn `ref` into `hyp`, one character at a time:
    a list of (op, i, j) with op "=" (the same), "S" (substituted), "D"
    (sent, not printed) or "I" (printed, not sent), i and j the positions in
    each (None where there is none). Ties go to a match, then a
    substitution, so the alignment is the natural one."""
    n, m = len(ref), len(hyp)
    cost = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        cost[i][0] = i
    for j in range(1, m + 1):
        cost[0][j] = j
    for i in range(1, n + 1):
        row, up, r = cost[i], cost[i - 1], ref[i - 1]
        for j in range(1, m + 1):
            row[j] = min(up[j - 1] + (r != hyp[j - 1]), up[j] + 1, row[j - 1] + 1)
    ops, i, j = [], n, m
    while i or j:
        if i and j and cost[i][j] == cost[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            ops.append(("=" if ref[i - 1] == hyp[j - 1] else "S", i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i and cost[i][j] == cost[i - 1][j] + 1:
            ops.append(("D", i - 1, None))
            i -= 1
        else:
            ops.append(("I", None, j - 1))
            j -= 1
    ops.reverse()
    return ops


def errors(ref, hyp):
    """The edit distance."""
    return sum(1 for op, _, _ in align(ref, hyp) if op != "=")


def cer(ref, hyp):
    """Errors over characters sent; None when nothing was sent (that is
    text from nothing, scored by invented())."""
    return errors(ref, hyp) / len(ref) if ref else None


# --------------------------------------------------------------------------
# callsigns and fields
# --------------------------------------------------------------------------

def calls(text):
    """The callsigns in a normalized text, as a multiset."""
    return Counter(w for w in text.split() if CALL.match(w) and w not in NOT_CALLS)


def call_score(ref, hyp):
    """(right, sent, invented): calls that came back exactly, calls sent, and
    calls printed that were never sent - each counted as often as it
    appears."""
    sent, got = calls(ref), calls(hyp)
    right = sum(min(n, got[c]) for c, n in sent.items())
    invented = sum(n for c, n in got.items() if c not in sent)
    return right, sum(sent.values()), invented


def fields(text):
    """The fields a contact carries, as a multiset of (kind, value): the
    report, the name and QTH after their keywords, and park references."""
    words, out = text.split(), Counter()
    for k, w in enumerate(words):
        if REPORT.match(w):
            out[("report", w)] += 1
        elif PARK.match(w):
            out[("park", w)] += 1
        if k and words[k - 1] == "NAME":
            out[("name", w)] += 1
        if k and words[k - 1] == "QTH":
            out[("qth", w)] += 1
    return out


def field_score(ref, hyp):
    """{kind: (right, sent)} for the fields sent."""
    sent, got = fields(ref), fields(hyp)
    out = {}
    for (kind, value), n in sent.items():
        right, total = out.get(kind, (0, 0))
        out[kind] = (right + min(n, got[(kind, value)]), total + n)
    return out


# --------------------------------------------------------------------------
# text from nothing, delay, speed lock
# --------------------------------------------------------------------------

def invented(hyp, seconds):
    """Characters printed a minute, spaces aside - for a trial where
    nothing copyable was sent, every one of them made up."""
    return sum(1 for ch in hyp if not ch.isspace()) * 60.0 / seconds if seconds > 0 else 0.0


def char_ends(trial):
    """For each character of the trial's truth, when its last element ended,
    in seconds - None for a space. Worked out from the text and the marks
    the synthesizer recorded: a symbol is as many marks as its code is
    long, and a prosign is one symbol and two or three characters."""
    from elmer import cw
    rate, marks = trial["rate"], trial["marks"]
    ends, k = [], 0
    for w, word in enumerate(cw.encode(trial["text"])):
        if w:
            ends.append(None)
        for sym in word:
            k += len(sym["code"])
            end = marks[k - 1][1] / rate
            ends.extend([end] * len(sym["char"]))
    return ends


def delays(trial, hyp, times):
    """Seconds from each character's end to its printing, for the
    characters printed right."""
    ref, ends = trial["truth"], char_ends(trial)
    out = []
    for op, i, j in align(ref, hyp):
        if op == "=" and ends[i] is not None and times[j] is not None:
            out.append(times[j] - ends[i])
    return out


def lock(trial, hyp, times, run=RUN):
    """Seconds from the first element to the printing of the last character
    of the first run of `run` characters printed right - how long the
    decoder took to be reading the signal. None if it never was."""
    start = trial["marks"][0][0] / trial["rate"] if trial["marks"] else 0.0
    streak = 0
    for op, i, j in align(trial["truth"], hyp):
        if op == "=" and not hyp[j].isspace():
            streak += 1
            if streak >= run:
                return None if times[j] is None else times[j] - start
        elif op != "=":
            streak = 0
    return None


# --------------------------------------------------------------------------
# intervals, and the number the comparison is quoted by
# --------------------------------------------------------------------------

def wilson(k, n, z=1.96):
    """Wilson's 95% interval for k in n. (0, 1) when n is 0: nothing known."""
    if n <= 0:
        return 0.0, 1.0
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def pooled_cer(pairs):
    """Errors over characters, across trials: [(errors, sent), ...]."""
    sent = sum(n for _, n in pairs)
    return sum(e for e, _ in pairs) / sent if sent else None


def bootstrap(pairs, seed=0, draws=2000):
    """A 95% interval for the pooled error rate: the trials drawn again with
    replacement, `draws` times, seeded so a run repeats exactly."""
    if not pairs:
        return None, None
    rng = random.Random(seed)
    rates = []
    for _ in range(draws):
        pick = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        rate = pooled_cer(pick)
        if rate is not None:
            rates.append(rate)
    rates.sort()
    return rates[int(0.025 * (len(rates) - 1))], rates[int(math.ceil(0.975 * (len(rates) - 1)))]


def crossing(points, level=LEVEL):
    """The signal-to-noise ratio at which the error rate falls through
    `level`, from (snr, cer) points: between the last point above it and the
    first at or below, interpolated on the logarithm of the error rate,
    which is close to straight against decibels.

    {"snr": x} when it crosses inside the points; {"below": lowest} when
    even the weakest point tested is already under it; {"above": highest}
    when the strongest is still over it."""
    pts = sorted((s, c) for s, c in points if c is not None)
    if not pts:
        return None
    if pts[0][1] <= level:
        return {"below": pts[0][0]}
    for (s0, c0), (s1, c1) in zip(pts, pts[1:]):
        if c0 > level >= c1:
            lo, hi = math.log10(max(c0, 1e-6)), math.log10(max(c1, 1e-6))
            frac = (math.log10(level) - lo) / (hi - lo) if hi != lo else 0.0
            return {"snr": round(s0 + frac * (s1 - s0), 2), "between": (s0, s1)}
    return {"above": pts[-1][0]}


# --------------------------------------------------------------------------
# one trial, and many
# --------------------------------------------------------------------------

def score(trial, decoded, prosigns=None):
    """Everything about one decode of one trial."""
    ref = trial["truth"]
    hyp, times = flatten(decoded, prosigns)
    seconds = len(trial["samples"]) / trial["rate"] if "samples" in trial else trial.get("seconds", 0.0)
    out = {"sent": ref, "printed": hyp, "chars": len(ref), "errors": errors(ref, hyp), "cer": cer(ref, hyp),
           "seconds": seconds, "per_minute": invented(hyp, seconds)}
    out["calls_right"], out["calls_sent"], out["calls_invented"] = call_score(ref, hyp)
    out["fields"] = field_score(ref, hyp)
    if any(t is not None for t in times) and ref:
        d = sorted(delays(trial, hyp, times))
        out["delay_median"] = d[len(d) // 2] if d else None
        out["delay_90"] = d[int(0.9 * (len(d) - 1))] if d else None
        out["lock"] = lock(trial, hyp, times)
    return out


def summarize(scores, seed=0):
    """Many trials of one decoder under one condition, pooled, each figure
    with the count behind it and its interval."""
    pairs = [(s["errors"], s["chars"]) for s in scores if s["chars"]]
    lo, hi = bootstrap(pairs, seed)
    right = sum(s["calls_right"] for s in scores)
    sent = sum(s["calls_sent"] for s in scores)
    out = {"trials": len(scores), "chars": sum(n for _, n in pairs), "cer": pooled_cer(pairs), "cer_95": (lo, hi),
           "calls": (right, sent), "calls_95": wilson(right, sent),
           "calls_invented": sum(s["calls_invented"] for s in scores)}
    kinds = {}
    for s in scores:
        for kind, (r, n) in s["fields"].items():
            a, b = kinds.get(kind, (0, 0))
            kinds[kind] = (a + r, b + n)
    out["fields"] = {k: {"right": r, "sent": n, "95": wilson(r, n)} for k, (r, n) in kinds.items()}
    seconds = sum(s["seconds"] for s in scores)
    printed = sum(s["per_minute"] * s["seconds"] / 60.0 for s in scores)
    out["per_minute"] = printed * 60.0 / seconds if seconds else 0.0
    locks = sorted(s["lock"] for s in scores if s.get("lock") is not None)
    out["lock"] = {"median": locks[len(locks) // 2] if locks else None, "locked": len(locks),
                   "of": sum(1 for s in scores if "lock" in s)}
    return out


# --------------------------------------------------------------------------
# FLDigi, through a virtual audio cable
# --------------------------------------------------------------------------

class FLDigi:
    """A copy of FLDigi of its own, listening to a virtual sound card the
    bench plays each trial into, read over its XML-RPC interface.

    It is measured as it is used - from audio, in real time - so a trial
    takes as long to decode as it takes to play. Its settings are the
    operator's own (~/.fldigi/fldigi_def.xml) copied into a temporary folder,
    with the audio pointed at the bench and `settings` laid over them, so
    the operator's FLDigi is never touched and two settings can be compared.
    Linux with PipeWire: the sound card is a PipeWire null sink, played into
    with pw-play, and FLDigi hears its monitor through PulseAudio.

    Use it with `with FLDigi(...) as fl:` - the sound card and the copy are
    taken away at the end, whatever happened."""

    SINK = "elmer-bench"
    # A radio's noise never starts; a trial's does. Played in from silence,
    # FLDigi prints a run of E's for about four and a half seconds while it
    # settles, and that junk pulls its speed tracker off the over to come.
    # So each trial goes in after SETTLE_S seconds of its own noise, and
    # what FLDigi prints in those seconds is not scored.
    SETTLE_S = 8.0

    def __init__(self, settings=None, squelch=None, port=7399, pitch=600, workdir=None, squelch_level=None):
        import tempfile
        self.settings = dict(settings or {})
        self.squelch, self.level = squelch, squelch_level
        self.port, self.pitch = port, pitch
        # Several copies can run side by side, each on its own port with a
        # sound card of its own, because FLDigi decodes in real time and a
        # search of its settings one at a time takes all night.
        if port != 7399:
            self.SINK = f"{FLDigi.SINK}-{port}"
        self.dir = Path(workdir or tempfile.mkdtemp(prefix="elmer-fldigi-"))
        self.proc, self.sink_id, self.server = None, None, None

    # -- the sound card --------------------------------------------------
    def _sink(self):
        import subprocess
        out = subprocess.run(["pw-cli", "ls", "Node"], capture_output=True, text=True).stdout
        block = None
        for line in out.splitlines():
            if line.strip().startswith("id "):
                block = line.split()[1].rstrip(",")
            if f'node.name = "{self.SINK}"' in line:
                return block
        return None

    def _make_sink(self):
        import subprocess
        import time
        if self._sink():
            raise RuntimeError(f"a sound card named {self.SINK} is already there - another bench running?")
        subprocess.run(["pw-cli", "create-node", "adapter",
                        "{ factory.name=support.null-audio-sink node.name=%s node.description=\"ELMER CW bench\" "
                        "media.class=Audio/Sink object.linger=true audio.position=[MONO] }" % self.SINK],
                       capture_output=True, text=True, check=True)
        for _ in range(20):
            self.sink_id = self._sink()
            if self.sink_id:
                return
            time.sleep(0.1)
        raise RuntimeError("the bench's sound card did not appear")

    # -- the copy of FLDigi ---------------------------------------------
    def _config(self):
        import re
        cfg = self.dir / "config"
        cfg.mkdir(parents=True, exist_ok=True)
        (self.dir / "home").mkdir(exist_ok=True)
        text = (Path.home() / ".fldigi" / "fldigi_def.xml").read_text(encoding="utf-8", errors="replace")
        for tag, value in dict(self.settings, AUDIOIO=2).items():
            if re.search(f"<{tag}>", text):
                text = re.sub(f"<{tag}>[^<]*</{tag}>", f"<{tag}>{value}</{tag}>", text)
            else:
                text = text.replace("</FLDIGI_DEFS>", f"<{tag}>{value}</{tag}>\n</FLDIGI_DEFS>")
        (cfg / "fldigi_def.xml").write_text(text, encoding="utf-8")
        self.cw_settings = dict(re.findall(r"<(CW[A-Z_]*)>([^<]*)</\1>", text))

    def __enter__(self):
        import os
        import subprocess
        import time
        import xmlrpc.client
        self._config()
        self._make_sink()
        env = dict(os.environ, PULSE_SOURCE=f"{self.SINK}.monitor")
        self.proc = subprocess.Popen(
            ["fldigi", "--config-dir", f"{self.dir / 'config'}/", "--home-dir", f"{self.dir / 'home'}/",
             "--xmlrpc-server-port", str(self.port), "-iconic"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.server = xmlrpc.client.ServerProxy(f"http://127.0.0.1:{self.port}/")
        for _ in range(100):
            try:
                self.version = self.server.fldigi.version()
                break
            except OSError:
                time.sleep(0.2)
        else:
            self.__exit__(None, None, None)
            raise RuntimeError("FLDigi did not answer on its XML-RPC port")
        self.server.modem.set_by_name("CW")
        self.server.modem.set_carrier(int(self.pitch))
        if "CWBANDWIDTH" in self.settings:
            self.server.modem.set_bandwidth(int(self.settings["CWBANDWIDTH"]))
        if self.squelch is not None:
            # FLDigi applies a setting sent over XML-RPC a moment later, on its
            # own thread, and reading it straight back gives the old value: the
            # first comparison recorded "squelch on" for every run set off.
            # Wait until it reports what it was told, and refuse to measure if
            # it never does.
            self.server.main.set_squelch(bool(self.squelch))
            for _ in range(50):
                if bool(self.server.main.get_squelch()) == bool(self.squelch):
                    break
                time.sleep(0.1)
            else:
                self.__exit__(None, None, None)
                raise RuntimeError("FLDigi did not take the squelch setting")
        if self.level is not None:
            self.server.main.set_squelch_level(float(self.level))
            for _ in range(50):
                if abs(float(self.server.main.get_squelch_level()) - float(self.level)) < 0.01:
                    break
                time.sleep(0.1)
            else:
                self.__exit__(None, None, None)
                raise RuntimeError("FLDigi did not take the squelch level")
        self.squelch_on = bool(self.server.main.get_squelch())
        self.squelch_level = float(self.server.main.get_squelch_level())
        self.server.main.rx()
        time.sleep(1.0)
        return self

    def __exit__(self, *_exc):
        import subprocess
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.sink_id or self._sink():
            subprocess.run(["pw-cli", "destroy", str(self.sink_id or self._sink())], capture_output=True)
        return False

    def describe(self):
        """What was measured: the version and every CW setting, for the
        results file."""
        return {"version": getattr(self, "version", None), "cw": getattr(self, "cw_settings", {}),
                "squelch": getattr(self, "squelch_on", None), "squelch_level": getattr(self, "squelch_level", None),
                "carrier_hz": self.pitch}

    def _rx(self):
        got = self.server.text.get_rx(0, self.server.text.get_rx_length())
        data = got.data if hasattr(got, "data") else str(got).encode()
        return data.decode("utf-8", "replace")

    def decode(self, samples, rate, tail_s=2.0, poll_s=0.05):
        """Play a trial into FLDigi in real time and collect what it prints,
        with the time each piece appeared (seconds from the trial's start).
        The trial goes in after SETTLE_S seconds of its own noise."""
        out = self._play(settled(samples, rate, self.SETTLE_S), rate, tail_s, poll_s)
        return after_settling(out, self.SETTLE_S)

    def _play(self, samples, rate, tail_s, poll_s):
        import subprocess
        import time
        from elmer import cwsignal
        wav = self.dir / "trial.wav"
        cwsignal.write_wav(wav, samples, rate)
        self.server.text.clear_rx()
        seen, out = 0, []
        play = subprocess.Popen(["pw-play", "--target", self.SINK, str(wav)])
        t0 = time.monotonic()
        stop = None
        while True:
            time.sleep(poll_s)
            text = self._rx()
            if len(text) > seen:
                out.append((time.monotonic() - t0, text[seen:]))
                seen = len(text)
            if play.poll() is not None and stop is None:
                stop = time.monotonic() + tail_s
            if stop is not None and time.monotonic() >= stop:
                break
        return out


def settled(samples, rate, settle_s, quiet_s=0.9):
    """The trial with `settle_s` seconds of its own noise in front: its
    first `quiet_s` seconds, which come before its first mark (a trial has
    a second of quiet either side), repeated."""
    import numpy as np
    n = int(round(settle_s * rate))
    if n <= 0:
        return samples
    quiet = samples[:max(1, int(quiet_s * rate))]
    return np.concatenate([np.tile(quiet, n // len(quiet) + 1)[:n], samples])


def after_settling(pieces, settle_s):
    """A timed decode with the settling seconds taken away: what was printed
    in them dropped, and the rest timed from the trial's own start."""
    return [(at - settle_s, text) for at, text in pieces if at >= settle_s]


# --------------------------------------------------------------------------
# running a decoder across conditions
# --------------------------------------------------------------------------

def decoders():
    """The decoders the bench runs directly, by name: each takes the samples
    and the rate and returns a timed decode. FLDigi is not here: it needs
    a copy running (FLDigi, above) and main() starts one."""
    from elmer import cwdecode
    return {"baseline": lambda samples, rate: cwdecode.baseline(samples, rate)}


def compare(decs, snrs, trials=10, seed=1, say=print, **kw):
    """Several decoders on the very same trials: each trial made once and
    handed to every decoder. Returns {name: {"rows", "crossing"}}."""
    from elmer import cwsignal
    scores = {name: {snr: [] for snr in snrs} for name in decs}
    for snr in snrs:
        for k in range(trials):
            t = cwsignal.trial(seed * 100000 + k, snr_db=snr, **kw)
            for name, decode in decs.items():
                scores[name][snr].append(score(t, decode(t["samples"], t["rate"])))
        if say:
            say("  " + f"{snr:+.1f} dB: " + ", ".join(
                f"{name} {pooled_cer([(x['errors'], x['chars']) for x in scores[name][snr]]):.1%}" for name in decs))
    out = {}
    for name in decs:
        rows = [dict(summarize(scores[name][snr], seed), snr=snr) for snr in snrs]
        out[name] = {"rows": rows, "crossing": crossing([(r["snr"], r["cer"]) for r in rows])}
    return out


def sweep(decode, snrs, trials=10, seed=1, **kw):
    """One decoder across signal-to-noise ratios (compare() with one)."""
    return compare({"it": decode}, snrs, trials, seed, say=None, **kw)["it"]


def nothing(decode, seconds=60.0, trials=5, seed=1, rate=8000):
    """Characters a minute a decoder prints from noise alone."""
    import numpy as np
    printed = 0.0
    for k in range(trials):
        x = np.random.default_rng(seed * 100000 + k).normal(0.0, 0.1, int(seconds * rate))
        hyp, _ = flatten(decode(x, rate))
        printed += sum(1 for ch in hyp if not ch.isspace())
    return printed * 60.0 / (seconds * trials)


def _table(name, got):
    print(f"\n  {name}")
    print("   SNR dB   error rate (95%)              calls right (95%)")
    for r in got["rows"]:
        lo95, hi95 = r["cer_95"]
        right, sent = r["calls"]
        c95 = r["calls_95"]
        calls = f"{right:3d}/{sent:<3d} ({c95[0]:4.0%}-{c95[1]:4.0%})" if sent else ""
        print(f"  {r['snr']:+6.1f}   {r['cer']:7.1%} ({lo95:6.1%}-{hi95:6.1%})   {calls}")
    print(f"  10% errors crossed at: {got['crossing']}")


def main(argv=None):
    import argparse
    import json
    import time
    ap = argparse.ArgumentParser(description="Score CW decoders on synthesized trials.")
    ap.add_argument("--decoders", default="baseline", help="comma-separated: baseline, fldigi")
    ap.add_argument("--channel", default="flat", help="flat, or an ITU-R F.1487 condition: "
                    "low-quiet ... high-disturbed")
    ap.add_argument("--text", default="groups", choices=["groups", "contact", "park"])
    ap.add_argument("--fist", default="keyer", choices=["keyer", "hand", "bug"])
    ap.add_argument("--wpm", type=float, default=20.0)
    ap.add_argument("--snr", default="-16:8:2", help="from:to:step, in dB in 2500 Hz")
    ap.add_argument("--trials", type=int, default=10)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--noise-trials", type=int, default=2, help="minutes of noise alone, per decoder")
    ap.add_argument("--fldigi", default="", help="FLDigi settings over the operator's own: "
                    "CWBANDWIDTH=100,CWMFILT=1,...")
    ap.add_argument("--squelch", choices=["on", "off", "as-set"], default="as-set")
    ap.add_argument("--squelch-level", type=float, help="FLDigi's squelch level, 0 to 100")
    ap.add_argument("--port", type=int, default=7399, help="FLDigi's XML-RPC port; another port runs a copy "
                    "with a sound card of its own, beside any other")
    ap.add_argument("--out", help="write the whole result here, as JSON")
    args = ap.parse_args(argv)
    lo, hi, step = (float(v) for v in args.snr.split(":"))
    snrs = [round(lo + k * step, 2) for k in range(int(round((hi - lo) / step)) + 1)]
    names = [n.strip() for n in args.decoders.split(",") if n.strip()]
    decs = {n: d for n, d in decoders().items() if n in names}
    kw = dict(text=args.text, wpm=args.wpm, fist=args.fist, chan=args.channel)
    result = {"when": time.strftime("%Y-%m-%dT%H:%M:%S"), "seed": args.seed, "trials": args.trials, "snrs": snrs,
              "conditions": kw, "decoders": {}}
    fl = None
    if "fldigi" in names:
        settings = dict(kv.split("=", 1) for kv in args.fldigi.split(",") if "=" in kv)
        fl = FLDigi(settings=settings, squelch=None if args.squelch == "as-set" else args.squelch == "on",
                    pitch=600, port=args.port, squelch_level=args.squelch_level).__enter__()
        decs["fldigi"] = fl.decode
        result["fldigi"] = fl.describe()
        print(f"  FLDigi {fl.version}, squelch {'on' if fl.squelch_on else 'off'} at {fl.squelch_level:g}, "
              f"settings over the "
              f"operator's: {settings or 'none'}")
    try:
        print(f"\n  {', '.join(decs)}: {args.text}, {args.fist} at {args.wpm:g} WPM, channel {args.channel}, "
              f"{args.trials} trials a point, seed {args.seed}\n")
        got = compare(decs, snrs, args.trials, args.seed, **kw)
        for name in decs:
            _table(name, got[name])
            if args.noise_trials > 0:
                junk = nothing(decs[name], seconds=60.0, trials=args.noise_trials, seed=args.seed)
                got[name]["per_minute_from_noise"] = junk
                print(f"  from noise alone: {junk:.0f} characters a minute")
        result["decoders"] = got
    finally:
        if fl:
            fl.__exit__(None, None, None)
    if args.out:
        Path(args.out).write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
        print(f"\n  written to {args.out}")
    return 0


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.exit(main())
