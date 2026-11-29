"""CW as the band delivers it, made to order with the right answer known.

The first piece of the CW decoder's bench (docs/plans/cw-decoder.md): text
turned into a fist's timings, the timings into a keyed tone, the tone
through an ionospheric channel, and the noise, the other signals and the
static of a real frequency added on top - every one of them seeded, so a
trial can be made again exactly, and every one of them recorded, so a
decoder's copy can be scored against what was sent.

**The text** is of three kinds, scored apart (see the plan): random five-
character groups, which have nothing for a decoder's knowledge to lean on;
whole contacts from cw.QSO_TEMPLATES; and the short, fast exchanges of a
park activation.

**The fist** is ELMER's own form, [["m", ms], ["s", ms], ...], the form
sked.keyed() writes and the CW page records from a real key, so anything
ELMER has ever timed can be played here too. A keyer is cw.timing() exactly.
A hand stretches each element and gap by its own random factor, draws its
dash-to-dot ratio between 2.5 and 4, lets its word gaps wander more than its
character gaps, and drifts in speed across an over. A bug - the semi-
automatic key - sends its dots machine-even and everything else by hand.

**The tone** is a sine at the pitch asked (600 Hz unless told), keyed with
raised-cosine edges centred on each key transition, so a mark measured at
half height is as long as the fist made it. A hard-edged tone has clicks
that no transmitter with keying shaping sends, and a decoder could lean on
them.

**The channel** is the Watterson model as ITU-R F.1487-0 (05/2000) sets it
for testing HF modems: "two independently fading paths with equal mean
attenuation, equal frequency spreads and no frequency shifts" (Annex 3),
each path's tap a complex Gaussian process - Rayleigh fading - with a
Gaussian Doppler spectrum whose 2-sigma width is the frequency spread. The
named conditions are the recommendation's Annex 3, sections 2 to 4, copied
from the document itself (CHANNELS, below). "Flat" is the tone as sent.
A pitch that drifts, as an unstable rig's does, is separate from both.

**The noise** is white Gaussian, and the signal-to-noise ratio is stated as
WSJT-X states it: the key-down signal's power against the noise in 2500 Hz.
A decoder listening through a narrower filter hears a better ratio than
that, and snr_in() gives it, so a filter's advantage is never mistaken for
a decoder's. Then what else is on a real frequency: other CW signals at
their own offsets, speeds and strengths (QRM); static crashes, short bursts
at random (QRN); and somebody's steady carrier near the signal.

Everything is numpy, at 8000 samples a second, mono - the rate both
decoders the bench compares can take. Nothing here touches a sound card;
write_wav() makes a file of a trial for anything that wants one.
"""
import math
import random
import wave

import numpy as np

from . import cw

RATE = 8000
PITCH = 600.0
EDGE_MS = 5.0
NOISE_BW = 2500.0           # the bandwidth a stated SNR is measured in, as WSJT-X does
LEAD_S = 1.0                # quiet before the first mark and after the last

# ITU-R F.1487-0 (05/2000), Annex 3, "Representative channel parameter
# combinations": the differential time delay between the two paths in ms,
# and the frequency spread in Hz, "the 2-sigma value as used in equation (2)
# of Annex 1". Read from the recommendation's own text on 2026-11-28.
CHANNELS = {
    "flat": None,
    "low-quiet": (0.5, 0.5),            # 2.1
    "low-moderate": (2.0, 1.5),         # 2.2, F.520's "poor" channel
    "low-disturbed": (6.0, 10.0),       # 2.3
    "mid-quiet": (0.5, 0.1),            # 3.1, F.520's "good" channel
    "mid-moderate": (1.0, 0.5),         # 3.2, F.520's "moderate" channel
    "mid-disturbed": (2.0, 1.0),        # 3.3
    "mid-nvis": (7.0, 1.0),             # 3.4, disturbed, near vertical incidence
    "high-quiet": (1.0, 0.5),           # 4.1
    "high-moderate": (3.0, 10.0),       # 4.2
    "high-disturbed": (7.0, 30.0),      # 4.3
}

# The characters a letter group is drawn from: the alphabet, the figures,
# the punctuation an operator actually sends, and the common prosigns.
GROUP_CHARS = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/?.,")
GROUP_PROSIGNS = ["<AR>", "<SK>", "<BT>", "<KN>"]

STATES = ["MN", "WI", "IA", "ND", "SD", "OH", "TX", "CA", "NY", "FL", "WA", "CO", "ME", "AZ", "GA"]


# --------------------------------------------------------------------------
# the text
# --------------------------------------------------------------------------

def groups(rng, count=10, size=5):
    """Random groups of `size` characters, a prosign now and then counted as
    one character - the signal stage alone, with nothing to guess from."""
    out = []
    for _ in range(count):
        chars = []
        for _ in range(size):
            chars.append(rng.choice(GROUP_PROSIGNS) if rng.random() < 0.04 else rng.choice(GROUP_CHARS))
        out.append("".join(chars))
    return " ".join(out)


def contact(rng):
    """One over of an ordinary contact, from the CW page's own templates."""
    template = rng.choice(cw.QSO_TEMPLATES)
    return template.format(me=cw._callsign(rng, dx=rng.random() < 0.2), you=cw._callsign(rng),
                           rst=rng.choice(["599", "579", "559", "449", "5NN"]), qth=rng.choice(cw.QTHS),
                           name=rng.choice(cw.NAMES), wx=rng.choice(cw.WX), watts=rng.choice([5, 10, 50, 100]))


def park(rng):
    """The short, fast traffic of a park activation, as a hunter copies it."""
    me, you = cw._callsign(rng), cw._callsign(rng)
    ref = "US-%04d" % rng.randint(1, 9999)
    return rng.choice([
        f"CQ POTA CQ POTA DE {me} {me} K",
        f"{you} 5NN {rng.choice(STATES)} {rng.choice(STATES)} BK",
        f"BK TU 5NN {rng.choice(STATES)} 73 EE",
        f"{you} TU 73 QRZ POTA DE {me}",
        f"P2P {ref} {ref} BK",
    ])


TEXTS = {"groups": groups, "contact": contact, "park": park}


def truth(text):
    """What a perfect decoder prints for this text: upper case, single
    spaces, a prosign as its letters."""
    return " ".join(cw.plain(text).split())


# --------------------------------------------------------------------------
# the fist
# --------------------------------------------------------------------------

def elements(text, wpm=20.0, fist="keyer", rng=None, effective_wpm=None, spread=0.12, drift=0.08):
    """Timings for `text` as [["m", ms], ["s", ms], ...], the first element a
    mark. `fist` is "keyer", "hand" or "bug"; `spread` is how far a hand
    strays element to element (the sigma of a log-normal factor) and `drift`
    how far its speed wanders across the over (a fraction)."""
    t = cw.timing(wpm, effective_wpm)
    rng = rng or random.Random(0)
    if fist == "keyer":
        def stretch(_kind):
            return 1.0
        dah = t["dah"]
    else:
        def stretch(kind):
            # word gaps wander more than anything else in a hand's sending
            sigma = spread * (2.0 if kind == "word" else 1.0)
            return math.exp(rng.gauss(0.0, sigma))
        dah = t["dit"] * rng.uniform(2.5, 4.0)
    out, machine = [], []          # machine: a bug's dots and the gaps between them

    def put(kind, ms, fixed=False):
        out.append([kind, ms])
        machine.append(fixed)

    for w, word in enumerate(cw.encode(text)):
        if w:
            put("s", t["word_gap"] * stretch("word"))
        for i, sym in enumerate(word):
            if i:
                put("s", t["char_gap"] * stretch("char"))
            for j, el in enumerate(sym["code"]):
                if j:
                    pendulum = fist == "bug" and el == "." and sym["code"][j - 1] == "."
                    put("s", t["symbol_gap"] * (1.0 if pendulum else stretch("gap")), pendulum)
                if el == ".":
                    put("m", t["dit"] * (1.0 if fist == "bug" else stretch("dit")), fist == "bug")
                else:
                    put("m", dah * stretch("dah"))
    if fist != "keyer" and out:
        # the hand's speed walks from one end of the over to the other; a
        # bug's pendulum does not walk with it
        end = 1.0 + rng.uniform(-drift, drift)
        total = sum(ms for _, ms in out)
        at = 0.0
        for el, fixed in zip(out, machine):
            at += el[1]
            if not fixed:
                el[1] *= 1.0 + (end - 1.0) * (at / total)
    return out


# --------------------------------------------------------------------------
# the tone
# --------------------------------------------------------------------------

def envelope(els, rate=RATE, edge_ms=EDGE_MS, lead_s=LEAD_S):
    """The keying envelope, 0 to 1, with raised-cosine edges centred on each
    transition, and the marks as (start, end) sample indices at half height.
    Silence of `lead_s` either side."""
    lead = int(round(lead_s * rate))
    edge = max(2, int(round(edge_ms * rate / 1000.0)))
    total = lead * 2 + int(math.ceil(sum(ms for _, ms in els) * rate / 1000.0)) + edge
    env = np.zeros(total)
    up = 0.5 * (1.0 - np.cos(np.pi * (np.arange(edge) + 0.5) / edge))
    down = up[::-1]
    h = edge // 2
    marks, at = [], lead * 1000.0 / rate
    for kind, ms in els:
        if kind == "m":
            a, b = int(round(at * rate / 1000.0)), int(round((at + ms) * rate / 1000.0))
            marks.append((a, b))
            if b - a >= edge:
                # up, steady, down: the ramps straddle the transitions, so the
                # mark is b - a long at half height
                shaped = np.concatenate([up, np.ones(b - a - edge), down])
                lo = a - h
                env[lo:lo + len(shaped)] = np.maximum(env[lo:lo + len(shaped)], shaped)
            else:
                env[a:b] = 1.0
        at += ms
    return env, marks


def tone(n, pitch=PITCH, rate=RATE, drift_hz=0.0, rng=None):
    """The carrier as an analytic signal, exp(j phase), its pitch walking
    `drift_hz` in total over the length, smoothly, as an unstable rig's does."""
    t = np.arange(n) / rate
    if drift_hz:
        rng = rng or np.random.default_rng(0)
        # a smooth walk: a few random knots, joined by a cosine
        knots = np.cumsum(rng.normal(0.0, 1.0, 6))
        knots = (knots - knots[0]) / (np.max(np.abs(knots - knots[0])) or 1.0) * drift_hz
        freq = pitch + np.interp(t, np.linspace(0, t[-1] if n > 1 else 1, len(knots)), knots)
        phase = 2.0 * np.pi * np.cumsum(freq) / rate
    else:
        phase = 2.0 * np.pi * pitch * t
    return np.exp(1j * phase)


# --------------------------------------------------------------------------
# the channel
# --------------------------------------------------------------------------

def fading_tap(n, rate, spread_hz, rng):
    """One path's tap gain: complex Gaussian, mean power 1, its Doppler
    spectrum Gaussian with 2-sigma width `spread_hz` - white noise shaped in
    the frequency domain, normalized by the filter's own power so the
    randomness of the draw is left in."""
    sigma = spread_hz / 2.0
    w = rng.normal(size=n) + 1j * rng.normal(size=n)
    w /= math.sqrt(2.0)
    f = np.fft.fftfreq(n, 1.0 / rate)
    shape = np.exp(-(f ** 2) / (4.0 * sigma ** 2))          # sqrt of exp(-f^2 / 2 sigma^2)
    g = np.fft.ifft(np.fft.fft(w) * shape)
    return g / math.sqrt(np.mean(shape ** 2))


def channel(x, name, rate=RATE, rng=None):
    """An analytic signal through a named F.1487 channel: two paths of equal
    mean power, the second delayed, each faded by its own tap. Mean power is
    kept, so a stated SNR stays the SNR on average."""
    spec = CHANNELS[name]
    if spec is None:
        return x
    delay_ms, spread = spec
    rng = rng or np.random.default_rng(0)
    d = int(round(delay_ms * rate / 1000.0))
    late = np.concatenate([np.zeros(d, dtype=complex), x[:len(x) - d]])
    g1, g2 = fading_tap(len(x), rate, spread, rng), fading_tap(len(x), rate, spread, rng)
    return (g1 * x + g2 * late) / math.sqrt(2.0)


def snr_in(bw_hz, snr_db, ref_hz=NOISE_BW):
    """The same signal and noise as heard through a `bw_hz` filter: a narrow
    filter lets in less noise, so the ratio is better by the bandwidths'
    ratio. A decoder's own advantage is what is left after this."""
    return snr_db + 10.0 * math.log10(ref_hz / bw_hz)


def noise_sigma(signal_power, snr_db, rate=RATE, ref_hz=NOISE_BW):
    """The standard deviation of real white noise that puts `signal_power`
    `snr_db` above the noise in `ref_hz`. Real noise sampled at `rate`
    spreads its power evenly from 0 to rate/2."""
    in_band = signal_power / (10.0 ** (snr_db / 10.0))
    return math.sqrt(in_band * (rate / 2.0) / ref_hz)


def qrn(n, rate, per_s, level, rng):
    """Static crashes: bursts arriving at random, `per_s` a second on
    average, each a few milliseconds of noise that dies away, at `level`
    times the noise's own standard deviation and more."""
    out = np.zeros(n)
    count = rng.poisson(per_s * n / rate)
    for at in rng.integers(0, n, size=count):
        length = int(rate * rng.uniform(0.002, 0.012))
        decay = np.exp(-np.arange(length) / (length / 4.0))
        burst = rng.normal(size=length) * decay * level * rng.uniform(1.0, 4.0)
        out[at:at + length] += burst[:max(0, min(length, n - at))]
    return out


# --------------------------------------------------------------------------
# a trial
# --------------------------------------------------------------------------

def trial(seed, text="groups", wpm=20.0, fist="keyer", chan="flat", snr_db=None, pitch=PITCH,
          drift_hz=0.0, qrm=0, qrn_per_s=0.0, carrier_db=None, effective_wpm=None, rate=RATE, amplitude=0.5):
    """One trial, entirely decided by its arguments and its seed.

    `text` is a kind ("groups", "contact", "park") or the text itself.
    `snr_db` is against the noise in 2500 Hz; None is no noise. `qrm` other
    CW signals, `qrn_per_s` static crashes a second, `carrier_db` a steady
    carrier that much above (or below) the signal, near it.

    Returns the samples (float, about -1 to 1) and everything needed to
    score a decode of them and to make them again."""
    rtext = random.Random(seed)
    rsig = np.random.default_rng(seed)
    sent = TEXTS[text](rtext) if text in TEXTS else str(text)
    els = elements(sent, wpm, fist, rtext, effective_wpm)
    env, marks = envelope(els, rate)
    n = len(env)
    x = amplitude * env * tone(n, pitch, rate, drift_hz, rsig)
    x = channel(x, chan, rate, rsig)
    y = np.real(x)
    signal_power = amplitude ** 2 / 2.0                        # key down, before the channel
    others = []
    for _ in range(qrm):
        offset = rsig.choice([-1, 1]) * rsig.uniform(50.0, 500.0)
        level = 10.0 ** (rsig.uniform(-10.0, 10.0) / 20.0)
        their_wpm = float(rtext.uniform(12.0, 32.0))
        their_text = groups(rtext, count=12)
        their_env, _ = envelope(elements(their_text, their_wpm, rtext.choice(["keyer", "hand"]), rtext), rate,
                                lead_s=rtext.uniform(0.0, 2.0))
        their_env = np.resize(their_env, n) if len(their_env) < n else their_env[:n]
        y = y + np.real(amplitude * level * their_env * tone(n, pitch + offset, rate))
        others.append({"offset_hz": round(float(offset), 1), "db": round(20 * math.log10(level), 1),
                       "wpm": round(their_wpm, 1)})
    if carrier_db is not None:
        offset = rsig.choice([-1, 1]) * rsig.uniform(30.0, 300.0)
        y = y + np.real(amplitude * 10.0 ** (carrier_db / 20.0) * tone(n, pitch + offset, rate))
    sigma = noise_sigma(signal_power, snr_db, rate) if snr_db is not None else 0.0
    noise = rsig.normal(0.0, sigma, n) if sigma else np.zeros(n)
    if qrn_per_s:
        noise = noise + qrn(n, rate, qrn_per_s, max(sigma, amplitude * 0.1) * 10.0, rsig)
    return {
        "samples": y + noise, "clean": y, "noise": noise,
        "text": sent, "truth": truth(sent), "elements": els, "marks": marks,
        "rate": rate, "seed": seed, "wpm": wpm, "fist": fist, "channel": chan, "snr_db": snr_db,
        "pitch": pitch, "drift_hz": drift_hz, "qrm": others, "qrn_per_s": qrn_per_s, "carrier_db": carrier_db,
        "signal_power": signal_power, "noise_sigma": sigma,
    }


def write_wav(path, samples, rate=RATE):
    """16-bit mono WAV, scaled so the loudest sample is just under full
    scale (clipping would be a distortion no band adds)."""
    peak = float(np.max(np.abs(samples))) or 1.0
    data = np.round(samples / peak * 32000.0).astype("<i2")
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(data.tobytes())
