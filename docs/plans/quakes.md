# Earthquakes and volcanoes on the station clock

A plan for review, written 2026-12-06, before any code; both phases landed the same day. It is here rather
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

## Phase 1, earthquakes: landed 2026-12-06

Earthquakes, far and near, with the teaching, are built, and DESIGN.md's
*Earthquakes* under *The station clock* describes them; that is now the
record, and the section here that planned them is gone. Two things moved
from the plan as it was written:

- **The grid and contours are asked for every quake whose details are,**
  not only when the QTH is inside its ShakeMap's box. Asking only then
  would have told the USGS which quakes' maps cover the unit, which is to
  say roughly where it is.
- **The grid is the lowest resolution** (`coverage_mmi_low_res.covjson`,
  70 KB for Ridgecrest's M7.1), not the medium, which is enough to read a
  QTH's shaking and the distance to where it falls below IV.

## Phase 2, volcanoes: landed 2026-12-06

Built as planned, and described in DESIGN.md's *Volcanoes*. The list
sends no Last-Modified, so it is asked plainly every thirty minutes, about
140 KB a day. Worldwide volcanoes still wait for a source as simple.

## Open questions

- The near thresholds, IV and VI, are chosen. They could be one level
  either way.
