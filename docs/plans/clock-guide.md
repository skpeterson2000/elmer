# The station clock, by topic - a plan

The station clock has grown a screen at a time - the map, the bands, the
sky, the moon, the night sky, HF absorption, radar and lightning, cloud,
the aurora, the parks, the beacons, the log - and its settings sit in the
gear's station settings as a list. Scott, 2026-12-02: a list is
overwhelming to somebody new to a complex hobby, and means little to many.
Nearly each part of the clock has a natural home with more detail, and a
place that lets an operator understand everything on the clock's screen,
organized by topic, with a small picture of each part so they can see what
they are changing, is the gateway to choosing it.

## Scott's decisions (2026-12-02)

- **One Station clock page**, organized by topic, rather than a card on
  each topic's own page or a list. Each topic: a small picture of its part
  of the clock, what it shows and why in plain words, its switches, and a
  link to the page in ELMER where the topic lives. Opened by the Station
  clock button, a tap on a panel opens its topic there.
- **The bands carry their own colors**, as everywhere else in ELMER (the
  palette in palette.py): the clock is a page of its own and never loaded
  them, so its band names were plain white.
- **Spots per band**, as an option: small boxes at the end of each band
  row, a count in each. One in the band's own color for what this
  station's receiver decodes - WSJT-X or JTDX on the unit, the last fifteen
  minutes, nothing fetched (wsjtx.py) - and, when the parks are shown, one
  more in a color of its own for the POTA activators on that band. ELMER
  has no SOTA spot feed today (it reads SOTA's summit records, not its
  spots); SOTA spots would be a new source, planned first.
- **The parks the panel lists are marked on the map**, each with its
  callsign, when the parks panel is shown - the listed ones only, so the
  map and the panel agree.
- **HF absorption gets its own switch, off as it comes**, and when on, its
  screen is drawn on a plain map: no night shading and no gray-line band,
  the day-night edge as one thin line, so the absorption is the only thing
  shaded. Useful for teaching; on all the time it crowded the gray line,
  and three kinds of "darker here" on one map confused what each meant.

## 1. The topics, and what each holds

| Topic | The picture | Its switches | Its home in ELMER |
|---|---|---|---|
| The clocks and the station | the clocks and the callsign | local time large; 24-hour (already a station setting) | Station settings |
| The map | the world, the gray line | - | Propagation |
| The bands from here | the bands panel | spots per band | Propagation, the Band Plan |
| The sky | the sky panel | - | Propagation |
| HF absorption | the D-RAP screen | on or off (off as it comes) | Propagation |
| The weather | the radar, the warnings line | the NOAA Weather Radio transmitter | - |
| Clouds | the cloud screen | on or off | - |
| The aurora | the map's oval | - (follows pictures from outside) | Propagation |
| The sun and the moon | the panel, the moon screen | the moon screen on or off | EME |
| The night sky | the sky screen | on or off | - |
| The moon for EME | the footprint, the panel | on or off, the sked partner | EME |
| Parks on the air | the parks panel, the pins | on or off | POTA / SOTA |
| The beacons | the beacons panel | on or off | Propagation (NCDXF) |
| The log | the log panel | on or off | the Log |
| Night vision, the quiet spell | the red clock | night vision; when it comes up | - |
| Pictures from outside | - | the one switch that lets the clock ask anybody anything, with its list | - |

Today's single "moon and night sky in turn" switch becomes two, one in each
topic. "Pictures from outside" stays one switch, the operator's consent to
everything fetched, with the list of who is asked, and the weather, cloud,
aurora and absorption topics say they need it.

The pictures are the guide's own figures, cropped to each part and taken
by tools/guideshots.py from the running program with seeded example data,
so they are real screens and stay current as the clock changes.

The gear's station settings keep the clock's quiet spell, because a unit's
screen is a station matter; the rest of the clock's settings move to the
page, and the gear says where they went.

## 2. Order of work, a commit each

1. **The band colors** on the clock - no switch: it is consistency. Built.
2. **HF absorption**: its switch, off as it comes, and the plain map. Built.
3. **Parks on the map**, the listed ones, with the parks panel. Built: as
   the reach map marks a park, a tree in its band's color, not a color of
   its own, which the reach map had already settled; the dedicated color
   is the POTA box's, in 4.
4. **Spots per band**: the boxes, WSJT-X's count in the band's color and
   POTA's in its own, behind their switch. Built. The POTA box follows the
   parks panel's switch, once 5 gives it one.
5. **The Station clock page**: the topics, the pictures, the switches
   moved there from the gear, the links home, and a tap on a panel by the
   button opening its topic. Built: `/clock/guide`, with **About** on the
   bar for the screen showing. The weather topic got a switch for the radar
   screen as well, so that the old single switch's work - every screen in
   turn - is still all switchable.

Until 5, a new switch lives in the gear's station settings with the
clock's others, and moves with them.

## 3. Settled

- The colors: WSJT-X's box is filled in the band's own color; the POTA box
  in `palette.PARK`, #3c9a3c, a forest green at least 32 CIELAB units from
  every band, mode and class color, 5.3:1 on the dark panel.
