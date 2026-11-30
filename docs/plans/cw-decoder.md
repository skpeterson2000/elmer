# ELMER's own CW decoder, and the bench that measures it: a plan

A plan for review, written 2026-11-28, before any code. It is here rather
than in DESIGN.md because DESIGN.md describes what ELMER *is*, and this
describes what it might become. Each phase folds into DESIGN.md as it lands.

The aim is a contact on the air in CW that somebody still learning can take
part in: the other station's code decoded and shown in a way they can
follow, as it happens. FLDigi decodes CW, and decodes everything else as
well; ELMER can try to be better at the one mode. Whether it is better is a
measurement, not a claim, so the first thing built is the bench that does
the measuring.

## Decisions (Scott, 2026-11-28)

- **ELMER decodes CW itself.** It does not drive FLDigi and does not need
  it. FLDigi stays the program for every other digital mode, and is one of
  the two decoders the bench compares.
- **sounddevice is a dependency** (added to requirements, both installers,
  the Windows zip and the self-check on the same day), for the receiver's
  audio. It sits on PortAudio and is imported only inside the function that
  listens. Raspberry Pi OS and Debian stable have no apt package for it, so
  ELMER ships the wheel's copy in elmer/vendor (2026-11-29).
- **On Linux, the decoder listens through arecord** (Scott, 2026-11-29):
  ALSA's recorder, from alsa-utils, run as a process of its own and read
  over a pipe, so capturing the audio costs ELMER's server nothing and the
  program keeps its room for the page somebody is using. sounddevice is the
  way in on Windows and wherever arecord is not. `elmer/audio_in.py` says
  which is there.
- **Radio control goes through flrig**, by its XML-RPC interface, when ELMER
  needs to read or set the frequency or to transmit. ELMER never opens the
  radio's serial port itself: one port has one owner, and flrig is it.
- **The bench comes first.** No decoder code is kept that the bench has not
  measured.
- **The four questions below, answered as suggested** (Scott, 2026-11-28):
  SNR in 2500 Hz with the decoder's own bandwidth beside it; FLDigi through a
  virtual audio cable at its defaults and its best; letter groups for the
  signal stage on its own; and the bar for going past phase 1 as written in
  question 4. The bench is the first tell: it decides whether to pursue the
  decoder at all, or to look for another way to the same end.
- **The language is a measurement too.** FLDigi is C++ already, so where it
  loses on a fading or hand-sent signal the loss is its method - a yes-or-no
  on every slice of audio, a fixed idea of timing - not its speed. The heavy
  arithmetic here (filters, transforms) runs in numpy's and scipy's compiled
  code, with Python steering. What a lower-level language could buy is
  speed on a Pi decoding a whole passband in real time, and the bench
  measures that on a Pi. If Python cannot keep up, the order is: more of the
  work batched into numpy, then one signal at a time, and a compiled part
  last, because it puts a compiler in every Pi's and Windows machine's
  install.

---

## 1. The question the bench answers

"Better than FLDigi" has three parts, and they are measured apart because
they have different causes and different fixes:

1. **The signal stage.** Given audio, how many characters does each decoder
   get right, against how strong the signal is, how it fades, and what else
   is on the frequency? This is filtering, detection and timing. Measured on
   text with no structure to lean on (random letter groups), so that knowing
   what is likely cannot hide a weak front end.
2. **What ELMER knows.** On real traffic, how often is the callsign right,
   whole? The report, the name, the park? Here ELMER can use what FLDigi
   cannot: the FCC's callsigns, the spots on this frequency, the log, and
   the order a contact goes in. Measured on realistic contacts.
3. **What it invents.** How much text each decoder prints when there is no
   signal at all, or when the signal is below anything copyable. A decoder
   that guesses confidently is worse than useless to somebody learning,
   because they believe it. Measured on noise alone and on signals too weak
   to copy.

The third is a requirement, not a statistic: ELMER's decoder must print
less from nothing than FLDigi does, whatever it gains elsewhere.

## 2. What the bench generates

Everything is synthesized, so the right answer is known exactly. A trial is
a text, a fist, a channel and a noise level; the bench writes the audio,
hands it to each decoder, and scores what comes back.

**The text.** Three kinds, each scored separately:

- *Letter groups*: five random characters from the full alphabet, figures
  and the common prosigns. The signal stage alone.
- *Contacts*: whole exchanges built from the QSO module's grammar
  (`qso.py`, `cw.QSO_TEMPLATES`): a CQ, an answer, reports, names, QTHs, 73.
  The calls are drawn the way `cw._callsign` draws them, and also from the
  FCC's own callsign list where a unit holds it, so a real call is a real
  call.
- *POTA exchanges*: "CQ POTA DE K1ABC K", "K1ABC 5NN MN", "TU 73 EE",
  park-to-park references. The short, fast, repetitive traffic a hunter
  actually copies.

**The fist.** Element timings in ELMER's own form, `[["m", ms], ["s",
ms], ...]`, which is what `sked.keyed()` writes and what the CW page records
from a real key, so anything ELMER has ever timed can be played to the
bench:

- *Keyer*: machine timing from `cw.timing()`, PARIS, with Farnsworth spacing
  where asked.
- *Hand*: each element and gap stretched by a random factor (log-normal,
  spread set per trial), the dash-to-dot ratio drawn between about 2.5 and
  4, word gaps that wander, and a slow drift in speed across an over.
- *Bug*: dots machine-even, dashes and gaps by hand - the semi-automatic
  key's signature.

Speeds from 10 to 35 WPM.

**The tone.** A sine at a chosen pitch (default 600 Hz), keyed with
raised-cosine edges of about 5 ms, as a transmitter's keying shaping does -
a hard-edged tone has clicks that no real signal has, and a decoder can
lean on them.

**The channel.**

- *Flat*: the tone as sent.
- *Fading*: the Watterson two-path model that ITU-R F.1487 standardizes for
  testing HF modems - two Rayleigh-faded paths with a delay between them and
  a Doppler spread on each. The bench uses that recommendation's named
  conditions (quiet, moderate and disturbed, at low, middle and high
  latitudes), with the delay and spread copied from the recommendation's
  own table, and the edition cited. Fading is where hard-decision decoders
  lose most, so it is where the comparison matters most.
- *Drift*: the tone's pitch walking a few hertz over a minute, as an
  unstable rig's does.

**What else is on the frequency.**

- *Noise*: white Gaussian noise. The signal-to-noise ratio is stated in a
  2500 Hz bandwidth, the convention WSJT-X uses, so ELMER's figures can be
  read beside the numbers operators already know. Each figure also gives
  the ratio in the decoder's own bandwidth, so nobody mistakes a
  bandwidth's advantage for a decoder's.
- *QRM*: one to three other CW signals at offsets of 50 to 500 Hz, at their
  own speeds and strengths, sending their own text.
- *QRN*: impulse noise, short bursts at random, as static crashes are.
- *A carrier*: somebody tuning up, a steady tone near the signal.

Audio is written at 8000 samples a second, the rate both decoders can take,
mono, 16-bit.

## 3. How each decoder is run

**ELMER's** takes the samples directly, as a numpy array. No audio device,
no sounddevice, no timing: the bench runs as fast as the machine allows,
and a test can run it.

**FLDigi's** is run the way an operator runs it, from audio, so it is
measured as it is used. On Linux the bench makes a virtual audio cable (a
PulseAudio or PipeWire null sink), points FLDigi's capture at the sink's
monitor, plays each trial into the sink with sounddevice, and reads what
FLDigi decoded over its XML-RPC interface (clearing the receive text before
each trial). The bench records FLDigi's version and its CW settings with
every result. FLDigi is measured twice, at its defaults and at the best
settings found for each condition, so that ELMER is never compared with a
handicapped FLDigi. If FLDigi is not installed the bench measures ELMER
alone and says so.

Before any of this, the bench measures nothing until it has proved itself:
a clean tone at +20 dB through a flat channel, keyer fist, 20 WPM, must
decode perfectly in both decoders. If it does not, the bench is wrong, not
the decoder.

## 4. What is scored

For each trial, against the text that was sent:

- **Character error rate**: edit distance between sent and decoded, over
  the length sent. Insertions count, so printing extra text costs as much as
  missing text.
- **Callsigns right, whole**: of the calls sent, how many came back exactly.
  A call with one letter wrong is a different station and counts as wrong.
- **Fields right**: the report, the name, the QTH, the park reference.
- **Text from nothing**: characters printed per minute on noise alone, and
  on signals below 0 dB in the decoder's bandwidth.
- **Delay**: how long after a character ends before it is printed. Somebody
  copying along needs it within a word, not a sentence.
- **Speed lock**: how long after a station starts, or changes speed, before
  the decoder is reading it correctly.

Every figure is reported with the number of trials behind it and a 95%
interval (Wilson's, for the rates), as everything measured in ELMER is. The
results are a table and a chart per channel: character error rate against
signal-to-noise ratio, one line per decoder, and the ratio at which each
crosses 10%. That crossing is the single number the comparison is quoted
by.

A run is seeded, so it can be repeated exactly, and its whole result is
written to a file with the seed, the bench's version, the decoder versions
and settings.

## 5. The decoder, in outline

Planned in detail once the bench exists and has measured FLDigi, because
FLDigi's weak points decide what to build first. In outline:

1. **Front end.** The passband split into narrow channels (a short-time
   Fourier transform, numpy), the CW signals in it found as steady peaks,
   each followed as its pitch drifts. Every signal in the passband decoded
   at once, as a skimmer does, rather than the one under the cursor.
2. **Detection.** For each signal, a filter matched to its keying speed,
   a noise floor that tracks, and, instead of a yes-or-no for "tone on", a
   probability that the tone is on, sample by sample.
3. **Timing.** The marks and spaces read as dots, dashes and gaps by a
   model that knows their usual proportions and lets them stretch, keeping
   the alternatives open until a whole character, and then a whole word, is
   in. The speed is estimated as it goes and allowed to wander.
4. **What ELMER knows.** The word-level alternatives rescored against
   what is likely: callsign structure, the FCC's callsigns, the calls
   spotted on this frequency, the log, the abbreviations, and where in a
   contact the exchange is. The page shows the best reading and marks every
   character that came from context rather than from the signal, and the
   log takes an inferred call only when the operator confirms it.

Phases 1 to 3 are the signal stage, part 1 of the question; phase 4 is
part 2. Each is measured on the bench before the next starts.

## 6. What it costs on a Raspberry Pi

Unknown until measured, and measured by the bench on a Pi before the
decoder is offered on one. The decoder runs only while the on-air page has
it running, never in the background, and while it runs the unit is busy in
the activity.py sense, so background fetches wait. The audio comes from the
machine the radio is plugged into; where that is not the machine ELMER runs
on, the design for carrying it across is a later question, to be settled
before the on-air page is built.

## 7. Spin-off for the learner

The bench's synthesizer is also practice material: copying through real
fading, a second station alongside, static crashes, at the speed and with
the fist of a real operator, with the right answer known. The CW page could
offer "copy it as the band has it" once the synthesizer exists. Not part of
this plan's work; noted because it falls out of it.

## Scope

In: the synthesizer, the channel and noise models, ELMER's decoder run
directly, FLDigi run through a virtual audio cable on Linux, the scoring,
the results file and its charts, a test that runs a small fixed bench and
pins its numbers.

Not in this plan: the on-air page, live capture from a radio, flrig,
transmitting, and Windows for the FLDigi comparison (the comparison is a
development tool; ELMER's own decoder must still run on Windows, and its
test does).

## Risks

- **The synthetic band is not the real one.** A decoder tuned to the
  bench can win there and lose on the air. Answer: real recordings, with
  their text copied by a person, are added to the bench as they are made,
  and scored the same way; and the fist models are checked against fists
  the CW page has actually recorded.
- **FLDigi measured unfairly.** Answer: its best settings as well as its
  defaults, its version recorded, and the method written down so anybody
  with FLDigi can repeat it.
- **Context that invents a callsign.** Answer: part 3 of the question is a
  requirement, every inferred character is marked, and the log never takes
  an inferred call by itself.
- **The Pi cannot keep up with a whole passband.** Answer: measured before
  it is offered; one signal at a time is the fallback.

## The questions

1. Signal-to-noise in a 2500 Hz bandwidth as the headline convention, with
   the decoder's own bandwidth beside it?
2. FLDigi in the comparison through a virtual audio cable, at its defaults
   and at its best settings?
3. Letter groups to measure the signal stage on its own, apart from
   contacts?
4. What makes the decoder worth building past phase 1? A suggestion: on the
   fading channels, ELMER's signal stage reaches 10% character error at
   least 2 dB below FLDigi's best settings, and prints less from nothing. If
   the bench shows FLDigi already at the limit, we stop and say so.

## Order of work, with the tests for each

1. **The synthesizer** (`elmer/cwsignal.py`) - **done 2026-11-28**,
   `tests/test_cwsignal.py`: text to timings to keyed tone,
   the fists, the channels, the noise, QRM and QRN. Test: a tone's measured
   power and pitch, its keying edges, the signal-to-noise ratio measured back
   from the samples within 0.2 dB, the fading paths' Doppler spread measured
   from a long run, and the same seed giving the same samples.
   The channel table is F.1487-0 (05/2000) Annex 3, sections 2 to 4, read
   from the recommendation's own text: two paths of equal mean attenuation,
   equal spreads, no frequency shifts; ten named conditions, the near-
   vertical one (7 ms, 1 Hz) included. As measured by the test: the SNR
   within 0.01 dB of the figure asked, each spread's 2-sigma width within
   1%, the envelope Rayleigh.
2. **The scoring** (`tools/cwbench.py`) - **done 2026-11-28**, `tests/test_cwbench.py`: edit distance, callsigns,
   fields, text from nothing, the intervals. Test: hand-made decodes with
   known scores.
   Settled while writing it: spaces count in the error rate, because a word
   space missed runs a callsign into the next word; a callsign printed that
   was never sent is counted apart, as invented, and a call run into the
   next word is one of those; the error rate's interval is a seeded
   bootstrap over trials, since insertions can take it past 1 and it is not
   a proportion; FLDigi's prosign characters are read from its own
   configuration by the harness, not assumed.
3. **A baseline decoder** (`elmer/cwdecode.py`) - **done 2026-11-28**, `tests/test_cwdecode.py`: the simplest thing that works - one channel,
   envelope, threshold, fixed timing - so the bench has something of
   ELMER's to measure from the first day, and the proving trial (clean tone,
   perfect copy) runs in a test.
   The proving trial passes: groups, contacts and park exchanges at 10, 20
   and 35 WPM, every one copied perfectly. Its first numbers, letter groups
   from a keyer at 20 WPM (`tools/cwbench.py`), are the ones to beat:
   - flat channel: 10% character errors at about +2.3 dB in 2500 Hz;
   - mid-latitude moderate fading: still over 70% errors at +12 dB, and
     high-latitude disturbed (30 Hz flutter) over 600% at +10 dB - the one
     fixed threshold loses every fade, and the flutter chops every dot;
   - from noise alone: about 520 characters a minute.
   Two things it needed that no plan said: a flicker shorter than 5 ms as
   the envelope crosses the threshold is taken out (an opening and a
   closing), or a single sample's mark sets the dot length; and a code that
   is both a prosign and a sign (.-.-. is AR or +) is read as the prosign.
4. **FLDigi through the virtual cable** (`tools/cwbench.py`, class FLDigi) - **harness built and first run 2026-11-28**: the bench's harness, its result
   file and charts. First run: FLDigi and the baseline across every
   condition, written up here as the measured starting point.
   How it is done: a copy of FLDigi of its own, its settings the
   operator's ~/.fldigi/fldigi_def.xml copied to a temporary folder with
   the audio pointed at the bench, so the operator's FLDigi is never
   touched; a PipeWire null sink as the cable, played into with pw-play
   (sounddevice cannot pick a PipeWire sink by name, and pw-play paces the
   trial in real time by itself); FLDigi hearing the sink's monitor through
   PulseAudio; its receive text polled every 50 ms over XML-RPC, so each
   piece has the time it appeared. FLDigi 4.2.06 writes prosigns as <AR>,
   ELMER's own form, so no table is needed for it.
   Two things the first trials showed. **Squelch** is on in the
   operator's settings, and at 0 dB it let nothing through at all; it is
   the same trade the bench's part 3 measures (less from noise, less from
   weak signals), so FLDigi is run with squelch both as set and off. And
   **the baseline sees the future**: it reads the whole recording before
   choosing its threshold and dot length, which no live decoder can, so
   its start-up numbers flatter it. FLDigi lost the first CQ CQ of a clean
   trial while it settled. ELMER's real decoder has to work live, as FLDigi
   does, and is measured that way.

   **The measured starting point (2026-11-28).** Five-character groups, a
   keyer at 20 WPM, four trials a point (246 characters), seed 1, -12 to
   +8 dB in 2500 Hz; FLDigi 4.2.06 on the operator's CW settings
   (CWBANDWIDTH 150, tracking on, matched filter and SOM decoding off,
   squelch level 30). The character error rate, where 0.10 is the 10% the
   comparison is quoted by and over 1.00 means more junk printed than text
   sent:

   | Channel | Decoder | -12 | -8 | -4 | 0 | +4 | +8 | Under 10% at | From noise |
   | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
   | flat | baseline | 10.17 | 7.40 | 3.60 | 3.42 | 0.00 | 0.00 | +0.9 dB | 502 a minute |
   | flat | FLDigi, squelch off | 0.87 | 0.87 | 0.17 | 0.03 | 0.02 | 0.03 | **-2.7 dB** | 68 a minute |
   | flat | FLDigi, squelch on | 0.99 | 0.99 | 1.00 | 0.97 | 0.93 | 0.27 | not by +8 | 1 a minute |
   | mid-moderate | baseline | 6.45 | 4.39 | 3.02 | 2.26 | 1.38 | 0.96 | not by +8 | 502 a minute |
   | mid-moderate | FLDigi, squelch off | 0.87 | 0.80 | 0.63 | 0.49 | 0.43 | 0.40 | not by +8 | 58 a minute |
   | mid-moderate | FLDigi, squelch on | 0.99 | 0.98 | 0.99 | 0.96 | 0.89 | 0.73 | not by +8 | 0 a minute |
   | high-disturbed | baseline | 9.00 | 7.52 | 7.07 | 6.70 | 6.50 | 6.46 | not by +8 | 502 a minute |
   | high-disturbed | FLDigi, squelch off | 0.87 | 0.92 | 1.00 | 0.70 | 0.53 | 0.41 | not by +8 | 58 a minute |
   | high-disturbed | FLDigi, squelch on | 1.00 | 0.99 | 0.98 | 0.98 | 0.96 | 0.85 | not by +8 | 1 a minute |

   What it says:
   - **On a flat channel FLDigi with squelch off is the number to beat**:
     10% about 3.6 dB weaker than the baseline, and a seventh of its text
     from noise. The baseline's failure is all insertions - noise read as
     marks - which is what its fixed threshold was expected to cost.
   - **The operator's squelch costs most of the copy.** Set at 30 it is
     still losing a quarter of the text at +8 dB on a flat channel, to buy
     an empty screen on noise. The trade is real; at this level it is a
     poor one, and a squelch that follows the signal is part of what the
     decoder has to do better.
   - **Fading beats both.** On moderate mid-latitude fading FLDigi is still
     at 40% at +8 dB, and on fast polar flutter at 41%. Nothing here
     reaches 10% on a fading channel within the range tried. That is the
     opening: the phases in section 5 that follow a fade (a threshold that
     moves, timing that holds through a dropout, what ELMER knows about
     calls and exchanges) are where a decoder of ELMER's own could do
     better than FLDigi, not only as well.
   - **Calls**: FLDigi with squelch off had all three of the trials'
     callsigns right from 0 dB on the flat channel, the baseline from +4.
     On the fading channels only one was ever right: FLDigi, squelch off,
     at +8 dB on moderate fading.

   **FLDigi at its best (2026-11-28).** Twenty-two settings, squelch off,
   several copies side by side (each on its own port and sound card), the
   same trials for every one: on the flat channel -8 to +4 dB, six trials
   a point; on the fading channels +0 to +8, and the floor at +8 and +30.

   | Setting (over the operator's) | Flat: under 10% at | From noise | Mid-moderate +8 | High-disturbed +8 |
   | --- | --- | --- | --- | --- |
   | none (150 Hz) | -2.8 dB | 35 a minute | 0.42 | 0.41 |
   | CWBANDWIDTH 50 | **-5.4 dB** | 71 a minute | 0.40 | 0.36 |
   | CWMFILT 1 (matched filter) | -5.0 dB | 62 a minute | 0.41 | 0.37 |
   | CWMFILT 1, SOM 1 | -4.8 dB | 54 a minute | 0.42 | 0.40 |
   | CWBANDWIDTH 100 (with or without SOM) | -4.4 dB | 44 a minute | 0.42 | 0.38-0.42 |
   | CWUSESOMDECODING 1 | -2.7 dB | 54 a minute | 0.43 | 0.44 |
   | CWBANDWIDTH 250 | -1.4 dB | 36 a minute | 0.44 | 0.45 |

   - **On a steady signal FLDigi's best is 50 Hz**: 10% at -5.4 dB, 2.6 dB
     better than the operator's 150, for twice the text from noise. The
     matched filter is within half a decibel of it. SOM decoding does
     nothing here. **-5.4 dB is the number ELMER's decoder has to beat on
     a flat channel.**
   - **On fading nothing FLDigi offers moves the floor.** At 50 Hz, its
     receive AGC's attack and decay (all nine), speed tracking off at the
     true 20 WPM, and its detection thresholds lower and higher left it at
     about 0.34 on mid-latitude moderate fading and 0.26 on high-latitude
     disturbed - at +30 dB, where noise is no part of it. The thresholds
     gave identical numbers whichever way they were set, which may mean
     FLDigi does not take them from its settings file; they are counted
     as not tested.
   - **The floor is the channel's, not the bench's.** The bench's faded
     signal was measured back: on mid-moderate a dah swings about 1.4 dB
     inside itself, and no clipping reaches FLDigi (each trial is scaled
     under full scale). On the gentle mid-quiet fading FLDigi copies 6 to
     15%. F.1487's moderate condition moves the level within about half a
     second, and a threshold that follows the strongest level of the last
     1.5 s - a quick test, given the speed - did worse than FLDigi, 0.61
     at +30 dB. So beating FLDigi on fading is the decoder's real work: a
     level estimate that follows each element, and soft decisions with
     what ELMER knows about calls and exchanges behind them. That is
     where a decoder of ELMER's own could be better than FLDigi, and not
     only as good.

   **The squelch level at 50 Hz (2026-11-29).** Seven levels, the same
   trials as the 50 Hz run with squelch off: the flat channel -8 to +12
   dB, six trials a point, and two minutes of noise alone for each; the
   fading channels at +8 and +30, four trials a point.

   | Squelch | Flat: under 10% at | From noise (characters in 2 minutes) | Mid-moderate +8 / +30 | High-disturbed +8 / +30 |
   | --- | --- | --- | --- | --- |
   | off | -5.4 dB | 71 a minute (one minute) | 0.40 / - | 0.36 / - |
   | 3 | -5.4 dB | 72.5 a minute (145) | 0.38 / 0.35 | 0.35 / 0.27 |
   | 6 | -5.4 dB | 72.5 a minute (145) | 0.39 / 0.35 | 0.35 / 0.27 |
   | 10 | -5.4 dB | 3 a minute (6) | 0.38 / 0.35 | 0.36 / 0.27 |
   | 15 | -5.1 dB | 1.5 a minute (3) | 0.39 / 0.35 | 0.35 / 0.27 |
   | 20 | -1.6 dB | 1 a minute (2) | 0.38 / 0.35 | 0.36 / 0.27 |
   | 30 | +2.6 dB | 1.5 a minute (3) | 0.43 / 0.35 | 0.37 / 0.27 |
   | 45 | above +12 dB | 1 a minute (2) | 0.92 / 0.39 | 0.95 / 0.30 |

   - **At 50 Hz the squelch has a knee between 6 and 10.** Up to 6 it
     lets all the noise through; at 10 it keeps nearly all of it off the
     screen (6 characters in two minutes against 145) and costs the copy
     nothing measurable. 15 costs about 0.3 dB, inside what six trials a
     point can tell apart. Past that the cost climbs fast: 20 gives up
     3.8 dB and the operator's 30 gives up 8 dB, for no less noise than
     10. **FLDigi at its best is 50 Hz with squelch at 10: 10% errors at
     -5.4 dB, about 3 characters a minute from noise.** That pair, and
     not either number alone, is what ELMER's decoder has to beat.
   - The crossing between 10 and 15 is drawn from points 4 dB apart, so
     the knee is located to a level or two, not exactly. The counts from
     noise at 10 and above are a handful of characters each, too few to
     rank those levels against each other, and they turned out to be
     mostly FLDigi starting up (below): on noise it has settled in, squelch
     at 10 printed one character in two minutes.
   - On fading the squelch up to 30 changes nothing: the floor is the
     same 0.35 and 0.27 at +30. Only 45 shuts a faded signal out at +8.
   - The noise is the bench's white noise. Static crashes and other
     stations would open a squelch more often than this; the bench can
     make both, but `tools/cwbench.py` does not run them yet.

   **FLDigi settles before every trial (2026-11-29).** Each trial began
   from silence, and FLDigi, played in from silence, prints a run of E's
   for about four and a half seconds while it settles - on a radio the
   noise never stops, so that was the bench's doing. The junk counted
   against it, and it pulled FLDigi's speed tracker off the over that
   followed. Each trial now goes in after eight seconds of its own noise,
   and what FLDigi prints in them is not scored. On groups at 50 Hz with
   squelch at 10 the crossing barely moved (-5.5 dB against -5.4), so the
   tables above stand; what moved is the count from noise, from 3 a
   minute to one character in two minutes, and the short overs below.

   **Contacts and park exchanges (2026-11-29).** The baseline against
   FLDigi at its best (50 Hz, squelch at 10), on the same eight trials a
   point, keyer at 20 WPM, and park exchanges at 26 too; the flat channel
   -8 to +8 dB, the fading channels 0 to +30.

   | Text | Baseline: under 10% at | FLDigi: under 10% at | Calls right at +8, baseline / FLDigi | Calls invented at +8 |
   | --- | --- | --- | --- | --- |
   | contact, 20 WPM | +0.6 dB | -4.8 dB | 16/16 / 14/16 | 0 / 1 |
   | park, 20 WPM | +0.9 dB | -2.9 dB | 13/13 / 11/13 | 0 / 3 |
   | park, 26 WPM | +0.8 dB | -2.2 dB | 13/13 / 12/13 | 0 / 2 |

   On fading neither gets under 10% by +30 dB. FLDigi's best is 0.12
   to 0.14 on high-latitude disturbed (contacts right 6 of 16 calls at
   +20, park 7 of 13) and about 0.24 on mid-latitude moderate (6 of 16,
   6 of 13). The baseline prints more junk than there was text on every
   fading channel.

   - **FLDigi loses the first letter of an over.** Settled, it copies
     every word after the first: AC9R comes out TC9R, AE7US as TE7US,
     P2P as G2P, CQ as ÖQ, and at 26 WPM "AD8ZW TU" as "M X". Its
     detector learns the signal's level and speed from the over itself,
     and the first element after a quiet spell goes by before it has.
     The first word of an over is usually a callsign - in a park
     exchange it is the hunter's own - so this is where FLDigi's missed
     calls on a steady signal come from.
   - **The baseline's clean first letter is hindsight.** It takes its
     threshold and its dot length from the whole recording, so it knows
     the level before the first element arrives; a decoder fed live
     cannot. Its 16 of 16 is not a win over FLDigi. It does say what a
     live decoder could do with a little patience: hold an over's first
     word until the level and speed are known, then print it, a second
     late and right. ELMER's decoder should do that.
   - On a steady signal FLDigi is 3 to 5.4 dB better than the baseline
     where copy is hard, and park exchanges cost it more than contacts
     (-2.9 against -4.8): an over is short, and the first word is a
     bigger share of it. At 26 WPM it loses 0.7 dB more.
   - The fields - report, name, QTH, park - come one or two to a point
     in eight trials, too few to say anything about one kind against
     another. They need runs of their own if the decision turns on them.

   **Hand and bug fists (2026-11-29).** The baseline against FLDigi at
   its best, settled, the same eight trials a point; the flat channel -8
   to +8 dB. The bench's hand strays about 12% element to element (24% on
   word gaps), drifts up to 8% in speed across the over, and sends dahs
   2.5 to 4 dots long, drawn once an over; its bug sends machine dots and
   hand dahs.

   | Fist, text, speed | Baseline: under 10% at | FLDigi: under 10% at | Errors at +8, baseline / FLDigi | Calls right at +8, baseline / FLDigi |
   | --- | --- | --- | --- | --- |
   | keyer, contacts, 20 (above) | +0.6 dB | -4.8 dB | 0.00 / 0.02 | 16/16 / 14/16 |
   | hand, groups, 20 | +3.0 dB | not by +8 | 0.05 / 0.13 | 4/6 / 3/6 |
   | hand, groups, 15 | not by +8 | +1.9 dB | 0.18 / 0.09 | 4/6 / 4/6 |
   | hand, contacts, 20 | +3.8 dB | not by +8 | 0.09 / 0.15 | 12/16 / 10/16 |
   | bug, groups, 20 | +1.0 dB | not by +8 | 0.01 / 0.11 | 6/6 / 4/6 |
   | bug, groups, 25 | +1.0 dB | not by +8 | 0.01 / 0.16 | 6/6 / 4/6 |
   | bug, contacts, 20 | +1.7 dB | not by +8 | 0.00 / 0.13 | 16/16 / 10/16 |

   On mid-latitude moderate fading, contacts at 20, FLDigi copies a hand
   at 0.36 to 0.39 and a bug at 0.30 to 0.35 from +10 to +30 dB, against
   about 0.24 for a keyer; the baseline prints junk.

   - **FLDigi has a floor of 11 to 16% on a hand or a bug, even on a
     steady signal at +8 dB.** Its errors are not misread letters but
     whole characters gone and words run together - FMUHC printed as
     AHC, 66JDB as 6M. The squelch is not the cause: off, the same
     trials fail at the same characters.
   - **It is the weight of the dahs.** Laid against each trial's own
     dah-to-dot ratio, the trials near 3 copy clean, at 3.3 they lose a
     few characters, and at 3.65 to 4 they lose many - for the hand and
     the bug alike. FLDigi appears to take its unit from its dots and
     dahs together as though a dah were three dots, so a heavy dah
     stretches its ruler and its character and word gaps are misread.
     The baseline measures the dot from the dots alone.
   - **So on a steady signal above about +2 dB the baseline copies a
     bug better than FLDigi**, and a hand at 20 WPM above about +4. The baseline's
     dot length is taken from the whole recording, as its threshold is,
     but nothing about learning dots and dahs apart needs hindsight: a
     live decoder can keep the two as separate measures from the first
     few elements. ELMER's should.
   - The baseline fails the slow hand (0.18 at +8, at 15 WPM) where
     FLDigi does not; that was not looked into, beyond noting that its
     one fixed ruler is the obvious suspect for a hand whose speed walks.
   - **How heavy real fists are is what the bench cannot say.** Its
     dahs are drawn evenly from 2.5 to 4 dots, and the finding rests on
     the heavy end. Recordings of real hand and bug sending, measured for
     their dah-to-dot ratio, should settle how much of the band sends
     like that before the decision leans on it.

   Not measured, and not needed for the decision: static crashes and a
   second station, real fists' dah-to-dot ratios, and the charts. The
   harness read squelch back before FLDigi had applied it and recorded
   "on" for the runs set off; it now waits for FLDigi to report what it
   was told, and the three result files were corrected by hand with a
   note saying so.
5. **The decision** on question 4 - **decided 2026-11-29: build it,
   scoped to where FLDigi is weak.** Step 4 was a gross comparison, to
   say whether a decoder of ELMER's own is worth the time, and it says
   yes, in three places, two of them cheap:
   - **The first word of an over.** FLDigi loses its first letter, and
     the first word is usually a callsign - in a park exchange, the
     hunter's own. Holding the first word until the level and speed are
     known gets it right a second late. Part of phase 3.
   - **Hand and bug fists.** FLDigi stays at 11 to 16% errors on a
     steady signal at +8 dB, and the baseline - one fixed ruler - already
     beats it on a bug above about +2 dB. Learning dots and dahs as
     separate lengths is the fix, and it is phase 3's job anyway. The
     finding rests on heavy dahs, 3.5 to 4 dots; if real fists are
     lighter, this win is smaller.
   - **Fading**, the hard one and the one question 4 named. No setting
     of FLDigi's gets it under about 0.34 errors on mid-latitude moderate
     or 0.26 on high-latitude disturbed, even at +30 dB, so it never
     reaches the 10% the bar was written around. The bar becomes the
     floor: past phase 1, ELMER's signal stage copies those two channels
     at +30 dB with fewer errors than FLDigi, by more than the 95%
     intervals overlap, and prints from noise no more than FLDigi at
     squelch 10. Nothing measured yet says it can; a quick threshold that
     followed the level did worse than FLDigi. This is research, and if
     phase 1 and 2 cannot move the floor, the decoder stops at the two
     cheap wins and says so.

   Where FLDigi wins - a weak, steady keyer, by 3 to 5 dB over the
   baseline at 50 Hz - ELMER's decoder has to come level with a narrow
   filter matched to the speed, phase 2's, before it is worth an
   operator's switching. The rest of step 4 is not run: none of it would
   change this.
