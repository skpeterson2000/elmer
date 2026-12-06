# Earthquakes and volcanoes on the station clock

A plan for review, written 2026-12-06, before any code. It is here rather
than in DESIGN.md because DESIGN.md describes what ELMER *is*; this
describes what the station clock would become. Each phase folds into
DESIGN.md as it lands, and this file shrinks as that happens.

Every number below says where it came from:

- **USGS**: read from the USGS's own feeds on 2026-12-06, or from its
  published products for a named event.
- **ELMER today**: what the current code does.
- **Chosen**: a threshold or a budget picked for this plan, said as a
  choice, with the reason. Nothing chosen is presented as physics.

## Why (Scott, 2026-12-06)

Two reasons, and they are the two halves of the screen:

1. **The station that can be reached.** When a quake has taken down a
   place's phones and internet somewhere else, a station that is up and
   knows it can reach there is worth something: to relay, to listen, to
   carry a welfare message. The screen says where it struck and which band
   carries the path from here now.
2. **The way out.** When the QTH is in the shaken area, help is likely to
   come from outside it. The screen says where the shaking fades and which
   bands reach from here to there now.

And the teaching goes with it, so an operator learns why the data is on
the screen and what it means, not only that it is there.

Volcanoes for the same two reasons, more rarely: an eruption cuts off a
place (and grounds its aircraft) and puts ash where people live.

## Decisions (Scott, 2026-12-06)

- **Far quakes** take a turn on the clock when USGS's PAGER rates one
  yellow, orange or red, or it is M6.5 or more, or it carries the tsunami
  flag, anywhere in the world, for 24 hours. **Near quakes** - shaking at
  the QTH - always do.
- **Volcanoes**: the USGS's US volcanoes (Alaska, Hawaii, the Cascades,
  Yellowstone, the Marianas). Marked on the map at YELLOW and up; ORANGE
  or RED gets a sky-panel line and a turn.
- **The shaking at the QTH is not computed on the unit** (below, section
  2): it is read from the USGS's own ShakeMap.
- **The far screen is the band's reach map** - the clock's Reach screen,
  with the epicenter marked on it - rather than a world map with one path:
  it shows where the band lands, so whether the quake is inside it reads
  at a glance.

---

## 1. Sources, and what leaves a unit

All three are the US Geological Survey's, public domain. Each is a new
entry under *What leaves a unit* in DESIGN.md, in the same commit as the
code that asks it. Like the clock's other pictures from outside, they are
asked only with those switched on, only while the clock is showing, and a
failure keeps what is held, with its age, and leaves a line in the log.

| What | Address | Size (USGS, 2026-12-06) | How often (chosen) |
|---|---|---|---|
| Quakes, M2.5+, the whole world, the last day | `earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson` | 30 KB, 44 events; gzip and If-Modified-Since make most asks a few hundred bytes | every 5 minutes |
| One quake's products | the event's `detail` address from the feed | 36 KB for an M5.6 | once per version, for the events in section 2 |
| Its ShakeMap's intensity grid | `.../download/coverage_mmi_medium_res.covjson` | 42 KB for that M5.6 | only when the QTH is inside the ShakeMap's own box |
| Its ShakeMap's intensity contours | `.../download/cont_mmi.json` | 5 KB | for an event the clock shows |
| US volcanoes at elevated levels | `volcanoes.usgs.gov/vsc/api/volcanoApi/elevated` | a few KB | every 30 minutes |

**Nothing about where the unit is goes with any of them.** The feed is the
whole world's. Which quakes' details are asked is decided without the QTH:
every M4.5 and up inside the radar's regions widened by ten degrees (a US
unit, no nearer than that), and every far quake by the thresholds above,
anywhere. A weather radio's alerts are already asked by state; this says
less than that.

## 2. The shaking at the QTH: read, not estimated

The first draft of this plan estimated it on the unit, from magnitude and
distance, by an intensity prediction equation (Atkinson and Wald 2007, or
Atkinson, Worden and Wald 2014). It does not, for three reasons:

- The coefficients have to come from the papers, and neither is open
  access. The USGS's and OpenQuake's published code do not carry them
  either (searched 2026-12-06: OpenQuake's gsim package has no AW07 or
  AWW14; esi-shakelib 1.2.8 has none).
- The USGS already answers the question better. A ShakeMap is built from
  the seismometers that recorded the quake and the public's "Did You Feel
  It?" reports as well as a model, and is revised as they come in. For the
  M5.6 above it publishes an intensity grid (42 KB), contour lines (5 KB)
  and its own box (`minimum-latitude` ... `maximum-longitude`).
- An equation evaluated on a Pi would disagree with the USGS's map of the
  same quake, and the operator would rightly trust the USGS.

So, for each quake whose details are asked:

1. If it has a ShakeMap and the QTH is inside its box, the grid is read
   and the intensity at the QTH taken from it (bilinear between the four
   nearest cells).
2. If it has no ShakeMap yet, the screen says so - "the USGS has not
   mapped its shaking yet" - with the distance and bearing, and claims
   nothing about the shaking here. It is asked again at the next five
   minutes.

**Near** is intensity IV or more at the QTH (chosen: IV is "felt indoors by
many" on the Modified Mercalli scale, the level at which a station would
know without being told). **In the shaken area** is VI or more (chosen: VI
is "felt by all; some heavy furniture moved; a few instances of fallen
plaster", where damage begins and phones begin to fail). The levels'
words are the USGS's own (earthquake.usgs.gov, "The Modified Mercalli
Intensity Scale"), quoted, and printed beside the thresholds.

Small quakes close by, below M4.5, are a line in the sky panel when they
are within 100 miles (chosen), with no turn: "M3.1 earthquake 24 mi SW,
40 minutes ago". A fact about where, not a claim about shaking.

## 3. What the screen shows

**Far** (the station that can be reached): the reach map of the band that
carries the path best now - the clock's Reach screen, its own drawing -
with the quake marked at its epicenter and its ShakeMap's contours when
they are out. The words:

> M7.1 earthquake, 1,240 mi W (Ridgecrest, California), 34 minutes ago.
> USGS PAGER: orange.
> From here: 20 m carries the path now; 40 m from about 19:00.

Which bands carry it is `propagation.path_bands` (ELMER today: the clock
already rates parks' spots with it) at the epicenter's distance, now, and
its outlook's hours for when another band opens.

**Near** (the way out): the radar's regional map round the QTH, with the
ShakeMap's contours, the epicenter, and the ring where intensity falls
below IV - nearest the QTH first - drawn. The words:

> M6.4 earthquake 18 mi SE, 6 minutes ago. Shaking here: VI, strong.
> The shaking fades below "felt" about 140 mi out.
> To reach past it: 80 m and 40 m straight up and back out to about
> 300 mi now; 20 m from 500 mi.

The distance to the ring is measured on the ShakeMap's grid from the QTH;
which bands reach from there out to a few hundred miles past it is
`path_bands` at those distances. NVIS is the answer it usually gives, and
the teaching (section 5) says why.

**Sky panel**: a line for each, in amber, and the near one first.

## 4. Volcanoes

The USGS's elevated list carries each volcano's name, position, alert
level (NORMAL, ADVISORY, WATCH, WARNING), aviation color code (GREEN,
YELLOW, ORANGE, RED) and a synopsis (USGS, 2026-12-06: Great Sitkin
ORANGE/WATCH; Kilauea YELLOW/ADVISORY). YELLOW and up are marked on the
map; ORANGE and RED get a line in the sky panel with the distance and
bearing, and take a turn with the same "which band carries the path" as a
far quake. Within 100 miles (chosen) the line says so first. Worldwide
eruptions wait: there is no equally simple public feed (Decisions).

## 5. The teaching

A topic of its own on the clock's guide page (`/clock/guide`), the
screen's full words when it comes up (the clock's eight seconds), and the
User's Guide. In outline:

- **Magnitude and intensity are different numbers.** Magnitude is the
  quake; intensity is what it did here. Why an M6 under a city matters
  more than an M7 at sea, and why the screen speaks in intensity.
- **What PAGER is**, and what its colors mean, in the USGS's words.
- **The volcano levels and the aviation color codes**, in the USGS's
  words.
- **Why it is on a radio amateur's screen.** Part 97's own reason, quoted
  as published (§97.403, from the copy ELMER ships):

  > No provision of these rules prevents the use by an amateur station of
  > any means of radiocommunication at its disposal to provide essential
  > communication needs in connection with the immediate safety of human
  > life and immediate protection of property when normal communication
  > systems are not available.

  With a link to the Technician pool's T2C, *Public service: emergency
  and non-emergency operations*, and the other questions it touches.
- **Why NVIS is the way out**: the regional net, a few hundred miles with
  no skip zone, and why that is the distance help comes from.
- **The ionosphere hears it too.** A large quake or eruption moves the air
  above it, and the disturbance reaches the ionosphere: seen in GPS
  measurements after Tohoku (2011) and around the world after Hunga Tonga
  (2022). Sourced to papers before it is written, and said as what was
  measured, not as a forecast.

None of this goes in `data/notes/`, whose promise is for the pool's
explanations; it is the clock's own page, written for it.

## 6. Tests

Real data, kept in `tests/data/`, as the weather's are:

- A day's feed, a real quake's details and its ShakeMap grid and contours
  (a US quake with a ShakeMap and PAGER level, to be chosen), and the
  volcano list as taken on 2026-12-06.
- The intensity at a point read from the grid is the grid's, checked
  against the ShakeMap's own value at a station in its station list.
- Near and far chosen as the thresholds say, on a QTH inside and outside
  the shaken area; no ShakeMap yet says so and claims nothing.
- The addresses asked never carry the QTH; each keeps its floor; a failure
  keeps what is held and logs a line.
- In a browser: the far screen and the near screen take their turns, drawn
  and named, and the page asks nothing of anywhere but the unit.

## 7. Phases

1. **Quakes, far and near**, with the teaching. One commit.
2. **Volcanoes.** One commit.

## Open questions

- The near thresholds, IV and VI, are chosen. They could be one level
  either way.
