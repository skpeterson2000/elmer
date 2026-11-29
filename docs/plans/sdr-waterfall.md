# A waterfall in ELMER: the radio's audio, then an SDR - a plan

A plan for review, written 2026-11-29, before any code. It is here rather
than in DESIGN.md because DESIGN.md describes what ELMER *is*, and this
describes what it might become. Each step folds into DESIGN.md as it lands.

A shack that wants to see the band today runs another program for it -
SDR software on another Pi, or beside ELMER on the same one, each with its
own idea of the screen, the dongle and the processor. The aim here is one
program: the waterfall inside ELMER, beside the band plan, the spots and
the log it already has, so seeing a band and knowing what is on it are the
same page.

Two sources, in this order:

1. **The radio's own audio**, through sounddevice, which ELMER already
   carries for the CW decoder. The waterfall of the passband the radio is
   hearing - about 3 kHz on SSB, less on CW. No new dependency, no new
   hardware.
2. **An RTL-SDR dongle through rtl_tcp**, for a wide view: hundreds of
   kilohertz to a couple of megahertz at once. Scott's dongles are Nooelec
   NESDR SMArts (an RTL2832U with an R820T2 or R860 tuner), the chipset
   rtl_tcp was written for.

## 1. What changes in ELMER's principles

DESIGN.md's *A Pi has one job* says a Pi decoding P25 or running TowerWitch
is not an ELMER host, and that ELMER reaches such a Pi over the network.
This plan changes that for one thing: **ELMER may own an SDR, on demand.**
A waterfall is not background work - it is the page in front of the
person - so it fits the principle's own test, provided:

- **it runs only while a page is showing it**, and stops within seconds of
  the last page closing, the dongle released for anything else;
- **a unit hosting a net or a tournament closes it and says why**, as
  `op25.py` quiets OP25 for a game;
- **nothing about it runs ahead or in the background** - no recording, no
  scanning while nobody looks.

OP25 and TowerWitch stay where they are; this is a waterfall, not a
decoder of trunked radio. DESIGN.md's wording changes in the commit that
lands step 2.

## 2. The front end is the CW decoder's

The CW decoder's plan (`docs/plans/cw-decoder.md`, section 5) begins with
a front end: the passband split into narrow channels by a short-time
Fourier transform, and the CW signals in it found as steady peaks, every
one of them decoded at once, as a skimmer does. That split is a waterfall.
So the two are one piece of code, `elmer/spectrum.py`, measured on the
CW bench as well as drawn on a page, and a trace on the waterfall is
something the decoder can be pointed at.

## 3. The radio's audio

- **What it shows:** the receiver's passband, from the radio's USB sound
  card or the line in, as a scrolling waterfall and a spectrum line above
  it, labeled in audio hertz and, when the dial frequency is known, in
  real frequency.
- **Where the dial frequency comes from:** typed by the operator until
  flrig is wired up (the CW decoder's decision: radio control goes through
  flrig, and ELMER never opens the radio's serial port itself). With flrig,
  read from it.
- **Windows** works the same, through the same sounddevice.

## 4. The dongle, through rtl_tcp

- **One owner.** rtl_tcp owns the dongle, as flrig owns the radio's port.
  ELMER talks to it over a plain socket: a short greeting naming the
  tuner, then unsigned 8-bit I and Q samples, and five-byte commands for
  the frequency, the sample rate, the gain, the frequency correction and
  direct sampling. That is the standard library and numpy - **no new
  Python package**.
- **Where rtl_tcp runs.** On the same unit, or on another box on the
  network when one Pi is not enough - a setting naming the host and port.
  Whether ELMER starts rtl_tcp itself on the same unit when a page asks,
  and stops it after, is question 2.
- **Installing it.** On Linux, apt's `rtl-sdr` package; on Windows,
  `rtl_tcp.exe` from the osmocom builds with the WinUSB driver Zadig
  installs. Optional, like poppler: the self-check names it when missing,
  and says when the kernel's TV driver is holding the dongle.
- **What the SMArt can reach.** A v5 tunes 25 MHz to 1.75 GHz, and HF from
  0.1 to 25 MHz by direct sampling on the chip's Q branch - which Nooelec
  itself calls poor, recommending its Ham It Up upconverter for serious HF.
  An older SMArt starts near 25 MHz. So a setting for the dongle's kind and
  an upconverter's offset, and ELMER saying plainly when a band asked for
  is outside what the dongle can do. The dongles may be at their best
  above 25 MHz: 10 m and 6 m openings, 2 m and 70 cm.
- **One dongle, one job.** A dongle running dump1090 for DarkStar cannot
  also feed this waterfall. A unit that does both needs two.

## 5. What the waterfall knows that other waterfalls do not

This is where being inside ELMER earns its place:

- **The band plan drawn over it.** Band edges, the activity segments
  (`bandplan.segment_at`), and the operator's own privileges for their
  class shaded - where they may transmit, and where they may not.
- **Spots at their frequencies.** The POTA spots the unit already samples,
  WSJT-X's decodes when its listener is on, and DX cluster spots if the
  screen-saver plan brings them in: a trace with a name on it.
- **A trace is something to act on.** Pointed at the CW decoder once it
  can follow one signal; tuned to through flrig once the cables are in.

## 6. Getting rows to the browser

ELMER's pages poll; nothing streams today. A waterfall row is about a
kilobyte (one byte a bin, a thousand bins), and ten rows a second is ten
kilobytes a second - small enough to fetch in batches, a few polls a
second, the rows since the last one. If polling stutters on a Pi, a
streaming response is the alternative, measured before it is chosen.

## 7. What it costs a Pi

Not promised until measured. The work is converting the samples, a
windowed FFT in batches, averaging and decimating to the screen's width:
numpy's compiled code, with Python steering, as the CW plan argues. At 1
million samples a second that is about a thousand 1024-point transforms a
second - small for numpy on a Pi 4, but the conversion and the copying are
not free. Step 5 measures a Pi 4 and a Pi 5 at 250 thousand, 1 million and
2.4 million samples a second, and the rates offered are the ones that
measure comfortably. The audio waterfall, at 48 thousand, is nothing.

## Scope

In: the spectrum front end shared with the CW decoder, the radio's audio
as a source, rtl_tcp as a source, the waterfall page with the band plan,
the privileges and the spots over it, the Pi measurement.

Not in this plan, each a later choice (question 3): listening to the
dongle (demodulating it and playing the audio), recording, scanning,
tuning the radio by a click (waits for flrig and the cables), and other
SDR servers - SpyServer, or a public KiwiSDR, which would be someone else's
receiver and a new line under *What leaves a unit*.

## What leaves a unit

Nothing to the internet. rtl_tcp is the operator's own server, on the unit
or on the local network, and ELMER connects to it as the reach map's
WSJT-X listener receives: a line beside that one in DESIGN.md's *What
leaves a unit*, saying ELMER connects to the rtl_tcp it was given and sends
it only tuning commands.

## Risks

- **The Pi cannot keep up at the wide rates.** Answer: measured first; the
  rates offered are the ones that measure, and 250 thousand a second is the
  fallback that still shows a band's busy part.
- **The dongle is already taken** - by dump1090, by another program, by
  the kernel's TV driver. Answer: the page says which, the self-check
  says how to free it, and nothing is taken by force.
- **rtl_tcp on the network is open to anyone on it**, since it has no
  password. Answer: ELMER opens nothing new; the guide says to run rtl_tcp
  bound to the unit itself unless another machine needs it.
- **HF on the dongle disappoints.** Answer: said in the page and the guide
  before anybody tries, with the radio's own audio as the HF waterfall.

## The questions

1. **The SMArts' version.** v4 or v5? It decides whether HF on the dongle
   is offered at all.
2. **Does ELMER start rtl_tcp itself** on the same unit when a page asks,
   and stop it after (so the dongle is free the rest of the time), or only
   connect to one the operator runs?
3. **Listening.** Is hearing the dongle - FM, AM, SSB, out through the
   unit's speakers - wanted, or is the waterfall enough? It is a step of
   its own, with the demodulators and a sound output.
4. **The principle.** Section 1's change to *A Pi has one job*, worded as
   it is there?

## Order of work, with the tests for each

1. **The spectrum front end** (`elmer/spectrum.py`): samples in, rows of
   bins out, from any source. Test: tones synthesized at known frequencies
   (`cwsignal` for the audio) land in the right bin; the noise floor reads
   back at the level put in; the same rows for the same samples.
2. **The radio's audio waterfall.** A page, on demand, from sounddevice.
   Test: a stand-in input stream feeding known tones; the page's rows
   arrive in order; the capture stops when the page stops asking. DESIGN.md's
   *A Pi has one job* changes here.
3. **rtl_tcp.** The client and the wide waterfall. Test: a stand-in
   rtl_tcp server in the test, sending its greeting and synthesized I and
   Q with tones at known offsets - each tone in the right bin and labeled
   at the right frequency; the commands sent are the bytes rtl_tcp
   expects; the connection is closed when the page stops asking; a server
   that goes away ends in a page that says so and a line in the log.
4. **The overlays.** The band plan, the privileges and the spots. Test: a
   segment's edges drawn at their frequencies, a privilege shaded for one
   class and not another, a spot labeled at its frequency.
5. **The Pi measurement.** A Pi 4 and a Pi 5 at each rate, written into
   DESIGN.md; the rates offered follow from it.
6. **Later, by question 3:** listening, tuning by a click, other servers.
