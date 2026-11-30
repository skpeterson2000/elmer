# ELMER at rest: a screen saver that is a station clock - a plan

A plan for review, written 2026-11-29, before any code. It is here rather
than in DESIGN.md because DESIGN.md describes what ELMER *is*, and this
describes what it might become. Each step folds into DESIGN.md as it lands.

A unit with a monitor spends most of its day with nobody at it. Today it
sits on whatever page was last open. HamClock filled that kind of screen for
a great many shacks: clocks, the gray line, the sun, the bands, the spots.
HamClock reached its end of life with the death of its author, Elwood
Downey, WB0OEW, in January 2026; its program depended on his servers, and
its project said every copy would stop working in June 2026. A community
backend has carried it on since.

ELMER already holds most of what that screen showed, and holds it on the
unit: the space weather, its own band forecast, the reach map, the POTA
spots, the sun and the moon. So the screen saver is mostly assembly - one
page that gathers them, readable from across the room, that comes up when
the unit is idle and goes away at a touch. It is ELMER's own design, not a
copy of HamClock's layout, and it depends on nobody's server but the
sources ELMER already reads.

## 1. What it is for

- **The shack at a glance.** The time in UTC and locally, which bands are
  open from here now and in the next few hours, the sky, the sun's and the
  moon's day, who is on the air at a park. Read from across the room, in a
  few seconds, without touching anything.
- **A unit that looks alive.** A Pi on a shelf showing a study page from
  yesterday looks broken. One showing the clock looks like a station.
- **Nothing asked of the operator.** No study prompt, no streak, no count
  of anything to do. ELMER is an assistant, not a coach with a quota, and
  the screen saver is the place that is easiest to forget it.

## 2. What it shows

Each panel is a thing ELMER already has, or a new source with its own
switch. Every figure carries its age, and a measured one its sample size,
as everywhere else in ELMER.

**From what ELMER already has - no new fetch:**

1. **Clocks.** UTC and local time, large; the date in both; the end of the
   UTC day in local time, as the log already says it.
2. **The world, day and night.** The flat map the EME page and the reach
   map draw on (`static/maps/`: Natural Earth's land, coast and borders,
   and the relief), shaded by the sun's position (`celestial.sun_position`)
   with the gray line drawn, the QTH marked, and the sun's and the moon's
   subpoints. Redrawn once a minute, which is as fast as the line moves
   enough to see.
3. **The sun's and the moon's day.** Sunrise and sunset at the QTH
   (`celestial.rise_set`), the gray line as clock times (the Band Plan's
   own), the moon's phase and whether it is up (`celestial.moon_phase`,
   `moon_altitude_azimuth`), and the EME window when there is one
   (`/api/eme`). The meteor outlook (`celestial.meteor_outlook`) when a
   shower is near its peak.
4. **The sky.** The solar flux, sunspot number, K and A indices, X-ray
   background, solar wind and aurora from the snapshot the Propagation
   page caches (`propagation.snapshot`), each with its age, and the verdict
   ELMER already writes for it.
5. **The bands from here.** Every band the operator's class may use, as
   ELMER's own forecast rates it now and for the next six hours
   (`/api/propagation/outlook`, which fetches nothing), in meters, with the
   forecast's measured error and its sample size beside it, or "not yet
   enough to know".
6. **On the air at parks.** The live POTA spots the unit already samples
   (`spotlog`), the freshest first, each with the reach map's score for it
   from here - so the panel lists the activators this station can probably
   work, not only who is on.
7. **The NCDXF/IARU beacons.** Which beacon is on which band right now.
   The schedule is fixed - eighteen beacons, five bands, ten seconds each,
   a three-minute cycle - so it is a clock and a table, and fetches
   nothing.
8. **The station's own log.** The last contact, and how many in this UTC
   day, from the logged-in account's log - a fact, not a target.

**New sources, each switched on by the operator and listed under *What
leaves a unit* in the same commit that adds it:**

9. **DX cluster spots.** Spots of DX stations on the bands, filtered to
   what the station can probably hear. Which source is a choice for Scott
   (question 3): a cluster node by telnet logs in with a callsign, so the
   call would go with every connection; a public web list may need no
   login. Each candidate is checked for published terms before it is used.
10. **Satellite passes.** The amateur satellites' next passes over the QTH,
    from orbital elements published by CelesTrak. Working out a pass from
    them needs SGP4, the standard orbit model, which is either written
    here and tested against its published test cases, or a new dependency
    (question 4).
11. **The contest calendar.** What is on this weekend.
12. **The sun's face.** The latest images from NASA's Solar Dynamics
    Observatory.
13. **The weather at the QTH.** From the National Weather Service, which
    ELMER already asks for a golf course or a day out's stops - but this
    would send the QTH's own coordinates, so it is switched on by the
    operator and says so.

## 3. It fits the screen it is on

ELMER's pages already lay themselves out for the screen they are on, and
the screen saver does the same: no chosen sizes, no fixed resolutions.
The same page fills a 7-inch Pi display at 800x480, a laptop, and a
television across the room at 3840x2160.

- **Panels are dropped whole, by rank.** The clocks and the map always
  show; then the bands, the sky, the sun and moon, the spots, and the rest
  in an order the operator can change. A panel that does not fit is left
  out entirely, as the hall board drops rows that do not fit, rather than
  shrunk until it cannot be read.
- **Type is sized from the screen.** The clock's figures are sized to be
  read from across a room on that screen, and everything else in
  proportion.
- **Measured, not assumed.** The page measures what it drew and takes out
  what overflows, so a long park name or a wide band list cannot push a
  panel off the bottom.

## 4. When it comes up, and when it must not

- **On a kiosk unit, after a stretch with no input on the page** - ten
  minutes, a setting. A touch, a key or the mouse brings back the page it
  left, as it was.
- **Never over a page where the stillness is the work.** A mock exam with
  someone thinking for ten minutes on one question, a net, a party table,
  a CW contact, the log during an activation: those pages never hand over
  to the screen saver, whatever the timer says. `activity.busy` is
  consulted as well, so a unit hosting a net that another table plays on
  stays put.
- **Any browser can open it as a page** - a TV in the shack can show it
  all day - but only the kiosk switches to it by itself. A phone on the
  network never does.
- **It is not activity.** Its polling is GETs, and GETs do not count, so
  the unit's background work - the FCC's files, the spot sampling, the
  Library's index - runs while the screen saver shows, which is when it
  should.

## 5. What it costs a Pi

A page that is up all day must cost almost nothing.

- The clock is text, updated once a second. The map is redrawn once a
  minute. Nothing animates.
- Every panel reads from a cache the unit already keeps, and shows the age
  of what it has. The sky is the snapshot every page reads, which renews
  itself behind a page when it is old, as it does for the dashboard - so the
  screen saver keeps it current, and starts no fetch of a kind ELMER did not
  already make.
- Measured on a Pi 4 and a Pi 5 before it is offered: Chromium's share of
  a core with the screen saver up for an hour, against the same browser on
  a still page. The target is that the difference cannot be seen in the
  dashboard's load figure.

## 6. Burn-in and night

- **The layout moves.** Every few minutes the whole page shifts by a few
  pixels, so nothing sits on the same pixels all day. Slow, small, and
  never mid-read.
- **It dims at night.** Between hours the operator sets, the page darkens
  - type dims and the map goes to its night colors. The page cannot turn
  a display's backlight down by itself; where a Pi's display can be
  dimmed by the system, that is a later step, measured on the hardware.
  The night colors are there already: **Protect night vision** in the
  station settings (2026-11-29) turns the whole page to shades of red. This
  step is switching it on and off by the hours.

## Scope

In: the page, its panels from what ELMER has, the layout that fits the
screen, the idle switch on a kiosk unit, burn-in and night, the new sources
one at a time.

Not in this plan: sound of any kind (sound is off until the operator turns
it on, and a screen saver has no reason to make any), alerts that interrupt
it, and anything that writes to the operator's records.

## Risks

- **It takes over a page where someone was thinking.** Answer: the pages
  where stillness is the work never hand over, and the test proves it for
  each one.
- **It costs a Pi more than it is worth.** Answer: measured on a Pi before
  it is offered, and nothing in it animates.
- **A source it depends on goes away, as HamClock's did.** Answer: every
  panel but the new sources is worked out on the unit or read from what
  the unit already caches, and a panel whose source has gone shows its
  last reading with its age, then says it has none.
- **The DX cluster sends the callsign.** Answer: question 3, and if the
  source needs a login, the operator is shown what goes before switching
  it on.

## The questions

1. **Its name.** "The shack clock" is a working name. Something else?
2. **On by default?** Suggested: on for a kiosk unit, after ten minutes,
   off for every other browser.
3. **The DX cluster.** Which source, and is a callsign login acceptable if
   that is what the good ones need?
4. **Satellites.** SGP4 written here, with its published test cases in a
   test, or the `sgp4` package as a new dependency? Written here keeps the
   dependency list as it is; it is a few hundred lines of well-documented
   arithmetic.
5. **Which of the new sources at all** - the DX cluster, satellites, the
   contest calendar, the sun's images, the QTH's weather?

## Order of work, with the tests for each

1. **The page, from what ELMER has** - **done 2026-11-29**, `/clock`,
   `elmer/shackclock.py`, `static/clock.js`, `tests/test_station_clock.py`;
   opened for now from the Propagation page. Settled while building it: the
   spots are rated by `propagation.path_bands` over each spot's distance,
   the reach map's model asked once rather than over a grid; 6 m is left to
   the band plan; the panels' order is fixed for now (bands, sky, sun and
   moon, spots, beacons, log), and a panel that does not fit beside the map
   moves under it before anything is left out. Panels 1 to 8 on one page
   that fits its screen. Test: the page in a headless browser at 800x480, 1280x720,
   1920x1080 and 3840x2160 - nothing overflows, the clocks and the map are
   always there, panels are dropped whole and in rank; every figure has an
   age; the bands panel shows the forecast's sample size; the page makes no
   request that is not to the unit itself.
2. **The idle switch** - **done 2026-11-29**, `tests/test_station_clock_rest.py`.
   Scott chose ten minutes, or opened by hand. Settled while building it:
   the clock is laid over the page in a frame rather than navigated to, so
   the page is exactly as it was; the pages it may cover are a list, and the
   test holds every page route to being in it or in the never-list; the
   clocks in the top bar open it by hand on any page (a phone keeps its tap
   for local time); the setting is per account, its choices 0, 5, 10, 15,
   30 and 60 minutes. The kiosk goes to the page after the set time and
   back on a touch. Test: it comes up on an idle page, and never on a mock
   exam, a net, a party table, the CW contact or the log, at any timer;
   the page it returns to is the one it left; its polling does not make
   the unit busy.
3. **Burn-in and night.** Test: the layout's offset changes over a
   simulated hour and stays inside the screen; the night colors come on and
   off at the set hours.
4. **The Pi measurement.** An hour on a Pi 4 and a Pi 5, written into
   DESIGN.md, by day and with night vision on (its red is a filter over the
   whole page, redrawn as the seconds tick). This was to come before the
   screen saver was on by default anywhere; Scott chose ten minutes by
   default at step 2, so it now checks a default already in place, and the
   default changes if it fails.
5. **The new sources**, one commit each, in the order Scott picks, each
   with its line under *What leaves a unit*, its switch, a test with the
   fetch stubbed, and a fetch that fails ending in the last reading and a
   line in the log.
6. **If it becomes the main screen** (Scott, 2026-11-29: it may be the one
   many use once licensed): a choice to start the kiosk on the clock rather
   than the dashboard, and the operator ordering its panels. Offered, not
   started.

Added along the way, at Scott's asking (2026-11-29), each a switch in the
station settings: local time as the large clock; protect night vision, the
page in shades of red; and the moon for EME, its footprint on the map, a
panel ranked third, and a sked partner's common window by grid square.
