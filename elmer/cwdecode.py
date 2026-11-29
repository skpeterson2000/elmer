"""ELMER's own CW decoder. For now, only its baseline.

docs/plans/cw-decoder.md builds the decoder in phases, each measured on the
bench (tools/cwbench.py) before the next is kept. This is step 3 of that
plan's order of work: the simplest decoder that works, so the bench has
something of ELMER's to measure from the first day, and so the bench's own
proving trial - a clean keyer at +20 dB, perfect copy - has a decoder to
prove itself on. It is meant to be beaten. Every choice in it is the
obvious one, and each is where a later phase will do better:

1. **One signal.** The strongest steady tone in the passband, found once
   for the whole recording from its spectrum. Nothing follows a drift, and
   nothing else on the frequency is decoded.
2. **A fixed filter.** The tone mixed down to zero and averaged over 10 ms,
   which is about a 100 Hz filter - wide enough for 40 WPM, and so wider than
   a slow signal needs, letting in noise it could have kept out.
3. **One threshold**, halfway between the quiet level and the keyed level of
   the whole recording, and a hard yes-or-no for every sample. A fade below
   it is a gap; a noise burst above it is a mark. The one concession: a
   flicker shorter than half the filter (5 ms) is absorbed, because the
   envelope crossing the threshold chatters, and without this a single
   sample's mark set the dot length and read 35 WPM as a string of Ts.
4. **Fixed timing.** One dot length for the whole recording, from the
   marks themselves (or from a speed given): a mark under two dots is a dot,
   a gap under two dots is inside a character, under five is between
   characters, longer is between words. A hand that wanders, or a speed
   that changes, is read against the wrong ruler.

It prints a character when a live decoder could first know it - two dots of
silence after its last element - and a word space at five, so the bench's
delay and lock measures mean the same thing for it as for any decoder fed
in real time.

numpy only, and nothing here touches a sound card.
"""
import numpy as np

from . import cw

FILTER_MS = 10.0
LOW_HZ, HIGH_HZ = 200.0, 1500.0       # where a CW tone sits in a receiver's audio

# A code that is both a prosign and a punctuation mark is read as the
# prosign, which on the amateur bands it almost always is: .-.-. is AR far
# more often than "+", -...- is BT, -.--. is KN.
_PROSIGN_CODES = {code: f"<{name}>" for name, (code, _meaning) in cw.PROSIGNS.items()}


def read_code(code):
    """A dot-dash string as text: a prosign bracketed, a character, or None."""
    if code in _PROSIGN_CODES:
        return _PROSIGN_CODES[code]
    return cw.REVERSE.get(code)


def find_pitch(samples, rate):
    """The strongest tone between LOW_HZ and HIGH_HZ, from the whole
    recording's spectrum."""
    spec = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
    f = np.fft.rfftfreq(len(samples), 1.0 / rate)
    band = (f >= LOW_HZ) & (f <= HIGH_HZ)
    return float(f[band][np.argmax(spec[band])])


def envelope(samples, rate, pitch, filter_ms=FILTER_MS):
    """The tone's strength, sample by sample: mixed down to zero and
    averaged over `filter_ms`."""
    t = np.arange(len(samples)) / rate
    base = samples * np.exp(-2j * np.pi * pitch * t)
    width = max(1, int(round(filter_ms * rate / 1000.0)))
    kernel = np.ones(width) / width
    return np.abs(np.convolve(base, kernel, mode="same"))


def _grow(keyed, width):
    """On wherever anything within `width` is on (a dilation)."""
    return np.convolve(keyed.astype(np.int32), np.ones(width, np.int32), mode="same") > 0


def _shrink(keyed, width):
    """On only where everything within `width` is on (an erosion)."""
    return np.convolve(keyed.astype(np.int32), np.ones(width, np.int32), mode="same") >= width


def steady(keyed, width):
    """The flicker taken out: a mark shorter than `width` samples removed and
    then a gap shorter than it filled (an opening, then a closing - the
    standard way to clean a yes-or-no signal, in two passes of numpy). A run
    longer than `width` keeps its length."""
    if width < 2:
        return keyed
    width |= 1                                          # odd, so it centres
    opened = _grow(_shrink(keyed, width), width)
    return _shrink(_grow(opened, width), width)


def runs(keyed):
    """A yes-or-no array as runs: [(on, start, end), ...]."""
    edges = np.flatnonzero(np.diff(keyed.astype(np.int8))) + 1
    bounds = np.concatenate([[0], edges, [len(keyed)]])
    return [(bool(keyed[a]), int(a), int(b)) for a, b in zip(bounds[:-1], bounds[1:])]


def dot_length(marks):
    """One dot length, in samples, from the marks' lengths: the marks split
    into short and long where the gap between the two groups is widest (on
    a log scale, as a dash is about three dots), and the short ones'
    median taken. All one length is taken as all dots."""
    lengths = np.sort(np.asarray(marks, dtype=float))
    if len(lengths) == 0:
        return None
    if len(lengths) == 1:
        return float(lengths[0])
    logs = np.log(lengths)
    k = int(np.argmax(np.diff(logs)))
    if logs[k + 1] - logs[k] < np.log(1.8):           # no clear second group
        return float(np.median(lengths))
    return float(np.median(lengths[:k + 1]))


def baseline(samples, rate=8000, pitch=None, wpm=None):
    """Decode a recording. Returns [(seconds, text), ...] in the order a
    live decoder would print them; "".join of the texts is the copy."""
    samples = np.asarray(samples, dtype=float)
    if len(samples) < rate // 10:
        return []
    pitch = pitch or find_pitch(samples, rate)
    env = envelope(samples, rate, pitch)
    quiet, loud = np.percentile(env, 10), np.percentile(env, 99)
    keyed = env > (quiet + loud) / 2.0
    pieces = runs(steady(keyed, int(FILTER_MS / 2 * rate / 1000)))
    marks = [b - a for on, a, b in pieces if on]
    if not marks:
        return []
    dot = rate * 1.2 / wpm if wpm else dot_length(marks)
    out, code, last_end = [], "", None
    for on, a, b in pieces:
        if on:
            code += "." if (b - a) < 2 * dot else "-"
            last_end = b
            continue
        if not code:
            continue                                   # the quiet before the first mark
        gap = b - a
        if gap >= 2 * dot:
            text = read_code(code)
            if text:
                out.append(((last_end + 2 * dot) / rate, text))
            code = ""
            if gap >= 5 * dot:
                out.append(((last_end + 5 * dot) / rate, " "))
    if code:
        text = read_code(code)
        if text:
            out.append((len(samples) / rate, text))
    return out
