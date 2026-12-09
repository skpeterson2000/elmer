# ELMER

**A study program that knows what you do not and drills you on that.** Every
question you get wrong — in the drill, in a contest round, on a mock exam, or
at a table in a hall playing a hole of golf — goes on the review list and
comes back before you would have forgotten it. Nothing you answer anywhere is
wasted, and nothing you have already proved wastes your evening. A pool your
license already covers is kept rather than drilled: a question from each
group now and then, the way the exam samples it, and more only where one has
slipped.

A study assistant, progress tracker and game for the United States radio
operator examinations — the amateur pools (Technician, General, Extra) and
the commercial ones (MROP, GROL, Ship Radar), every question with an
explanation, mock exams built to the real blueprint, a live band-conditions
page with the moon and the local coordinator's plan on it, a lab of the
calculators the exams test and the bench of the instruments they don't, a
track from a silent radio to a first contact, the parks and summits within a
day's drive and what has worked for others there, and games — a tournament,
a shootout, CutThroat, a round of golf and an innings of CW Baseball, each
question a stroke or a pitch — that run on one Raspberry Pi for a table of
phones or across a hall of a hundred tables from one more. It runs on a
Raspberry Pi, a Linux box or a Windows laptop, and the browser on any phone
or laptop on the same network is the screen.

**Read first:** [the User's Guide](USER-GUIDE.md), and the quick start for
[a Raspberry Pi](docs/quickstart-pi.md), [Linux](docs/quickstart-linux.md) or
[Windows](docs/quickstart-windows.md).

**License:** [PolyForm Noncommercial 1.0.0](LICENSE) — free for personal
study, clubs, schools and other noncommercial use; not for commercial use;
deliberately not an OSI open-source license.

## What it looks like

| | |
|---|---|
| ![The dashboard: standing, band conditions, the class cards](docs/screenshots/dashboard.png) | ![A drill question answered, with the explanation and the concept beneath it](docs/screenshots/drill.png) |
| The dashboard — your standing by class, live band conditions, every pool a card. | A drill: the answer, the explanation, the concept it belongs to, and a note of your own. |
| ![The band plan on 20 m, colored by activity, hatched outside your privileges](docs/screenshots/bandplan.png) | ![Band conditions: the live figures and the wall chart, with the hour-by-hour verdict](docs/screenshots/propagation.png) |
| The band plan — what the band is doing now and through the next day, then privileges from 47 CFR and activity by color. | Band conditions — the live figures, and where this hour's measured sky disagrees with the wall chart, it says so. |
| ![The tournament board mid-evening: the question, the tables, the round's top five](docs/screenshots/board.png) | |
| The hall's big board, six tables in, round five. | |

## Install

On a Raspberry Pi or any Linux machine:

```
git clone https://github.com/skpeterson2000/elmer.git
cd elmer
./install.sh           # installs what is missing and nothing that is not
./elmer.py             # serve; open it from anywhere on the network
./elmer.py --kiosk     # serve, and open full screen on this machine
#   ELMER is on http://192.168.1.5:5000
```

On Windows: download `ELMER-windows-<build>.zip` from the
[latest release](https://github.com/skpeterson2000/elmer/releases/latest),
unzip it outside OneDrive, and double-click `elmer.cmd`. Unzip it near the
top of a drive, such as `C:\ELMER`: a folder buried deep can push a file's
full name past Windows' 260-character path limit, and the unzip fails. Nothing is
installed — Python is inside the zip — and ELMER opens in a window of its
own and puts itself on the Start Menu. Or clone as above and run
`.\install.ps1` for a copy that updates itself.

**Quick starts**, with what to expect on screen and where the rest is:
[Windows](docs/quickstart-windows.md) · [Raspberry Pi](docs/quickstart-pi.md)
· [Linux](docs/quickstart-linux.md).

The pools ship built: it runs straight from a clone, and nothing leaves the
unit unless you press for it.

## The pools

| Pool | Element | Questions | Exam | Pass | Release |
|---|---|---|---|---|---|
| Technician | 2 | 409 | 35 | 26 | 2026–2030 pool, current to the NCVEC's revision of 19 Feb 2026 |
| General | 3 | 423 | 35 | 26 | 2023–2027 pool, current to the NCVEC's 6th revision, 4 Feb 2026 |
| Amateur Extra | 4 | 599 | 50 | 37 | 2024–2028 pool, current to the NCVEC's 4th revision, 4 Feb 2026 |
| Marine Radio Operator Permit | 1 | 144 | 24 | 18 | FCC pool of 2009, the one in use |
| GROL — General Radiotelephone | 3 | 600 | 100 | 75 | FCC pool of 2009, the one in use |
| Ship Radar Endorsement | 8 | 300 | 50 | 38 | FCC pool of 2009, as revised 6 Mar 2024 |

2,475 questions. Every explanation is written by hand or quoted from 47 CFR;
none is machine-generated, and where none exists the program says so.

## Requirements

Python 3.11 or later with Flask, Pillow, reportlab, numpy, scipy, pyserial and
sounddevice (`requirements.txt`; ELMER ships its own copy of sounddevice for
Raspberry Pi OS, whose apt has none), and arecord on Linux;
`install.sh` fetches them with apt on Raspberry Pi OS and a virtual
environment elsewhere, `install.ps1` on Windows. Optional, and named by the
self-check when missing: poppler-utils to rebuild the pools or read PDFs on
the library shelf. Serving needs no network (a new supporter key is looked up once);
the band-conditions page, the callsign lookup, the gazetteer, the parks and
summits, the golf course's weather, the spot feed and the updater reach out,
and *What leaves a unit* under [Fidelity](DESIGN.md#fidelity) in DESIGN.md
lists exactly what leaves a unit and when. The moon, the meteor calendar and
the sun come from a clock and fetch nothing.

## Status

**Version.** [v1.0](https://github.com/skpeterson2000/elmer/releases/tag/v1.0),
14 September 2026 — the first release, with the Windows zip attached.
Between releases ELMER is versioned by build: the short commit id on the
dashboard and in every problem report; [CHANGELOG.md](CHANGELOG.md) is one
line a commit, by day. The dashboard's *Update now* brings a unit to the
current build, with a bar that counts its steps, and installs any new package
the build needs where ELMER may (on a Pi it says what to run:
`./install.sh --update`).

**Pre-release.** ELMER is in pre-release. Features will continue to appear
and to be refined while bugs are found and taken out, and what a feature
does today may not be precisely what the final version does, where that
latitude exists. The changelog says what changed and when; the dashboard
says which build a unit is running.

**Who runs it.** Three Raspberry Pis and a Windows laptop on the author's
bench, and the tests. No club has run an evening on it yet; the first that
does gets named here, with the date.

**The User's Guide.** ELMER's own manual is [USER-GUIDE.md](USER-GUIDE.md),
at the top of this folder beside this file, where a person who has just
unzipped it looks. The same text is on the Library shelf of every unit,
indexed and searched like any book and opened in the same reader, so a
kiosk with no file manager still has it: built from the file when ELMER
starts, and rebuilt when the text changes with an update. It is never
removed from the Library; it can go on the shelf like any book, and a copy
deleted from the folder by hand comes back when ELMER next starts. Every
[release](https://github.com/skpeterson2000/elmer/releases/latest) carries
the same book as `ELMER-Users-Guide.pdf`, to read or print before anything
is installed.

**What it fetches, and what it does not.** Space weather, the ionosonde
record, the coordinator's plan, the weather at the golf course, the POTA
spot feed, a picked park's record, and the FCC's own license files — one
zip per service, read into an index on the unit the first time a callsign
of that kind is saved, so every callsign after is answered with no network
— come over the network when there is one; the moon, the meteor calendar,
the sun, the reach map and every game work from a clock, a place and what is
already held. Where a service offers its users a key of their own
(RepeaterBook does), that is the route ELMER takes, with the operator's own
key, and a file import is the fallback. Nothing about you goes out with any
request, and nothing is sent from a unit that you have not pressed for — the
whole list is in [DESIGN.md](DESIGN.md#fidelity).

**Since v1.0** (on main, untagged): golf got a hand-written scorecard, a
map of each hole with the aim mark, real carry-and-roll physics and a day's
weather that moves — seeded from the National Weather Service's forecast at
the course when a unit has a network — and a narrator whose voice is being
recorded a hole at a time; CW Baseball joined the Gaming Center; an EME page
paints the moon's window on a world map; 11 m got a forecast beside its
neighbours; "no license" is a class the band plan can be asked for; Make
Contact gained a first-contact track; parks and summits have a card of what
has worked for others, with the National Park Service units bundled, and a
trip can be planned around a place typed rather than around home; the
Tools and Lab pages grew a bench of instruments and the safety the exam
asks, and a card on noise and the near field; the Lab, the VNA bench and the
reach map know a handheld's rubber duck, and its measured loss. The band plan draws where a
band reaches from your station right now — the path model asked for every
cell of a grid, a field with soft edges and isolines, one way or the round
trip, zoomable with borders that follow the zoom — and asks the same path
three ways on the path tool: with no license, as a Technician, as a
General, saying what the far end needs too. Licenses come from the FCC's
own files — amateur, GMRS and commercial alike, with the FRN's other
tickets — a GMRS license covers the family it covers, and the paper copy
and the certificates a person has earned live on their own account: the
papers on the Library page, the wall in the pro shop and the lounge.
Wherever a license's standing is shown it says where it came from - the
FCC's record, your own paper, both, or that the two differ - and a paper
alone confirms a license on a unit with no signal on its first day. CW
opens on the next session, where the record decides the lesson and one
press runs a pass of it: a day is five passes of three or four minutes
rather than one long sitting, a set of passes carries into the next
morning when an evening goes sideways, and a character is judged on the
first rep of a sitting and on whether it was still there after a night's
sleep. Somebody who already knows the code takes a qualifying run instead
— five minutes of traffic at a speed they name, one clean minute to pass,
and the lesson opens on what they actually copied. Golf lets the host say
how many companions. The unit keeps a
ledger of its own pace and names a creeper in the weekly report home. A
book on the shelf with no bookmarks gives up its printed chapter headings
where they run in order, or takes the chapters you list in a text file
beside it (`Book.pdf.toc.txt`); an outside link from the Windows window
opens as a popout of ELMER's that Exit closes too; on Windows the
installer builds an `ELMER.exe` with the icon on it, to double-click.
Golf grew a fringe that brakes a chipped ball, an approach view that
zooms to the green when it is the target, and holes and greens drawn as
grass rather than geometry - and the cards are measured now, from
GolfTraxx's hole maps (`tools/coursecard.py`): every bunker on its side
at its yards, the dogleg where the line turns, the green's depth, the
pins. The Lab gained two terminated antennas from the Marines' *Antenna
Handbook*, the end-fed vee (the "vertical half-rhombic") and the sloping
wire. Neither is cut to a band, each fires one way off its resistor, and
their patterns are worked out as the travelling waves they are; the reach
map draws that one-way lobe even before you say which way the wire runs,
laid toward north and marked as assumed until you do. In the Lab the
compass is the control: drag round it to turn the antenna, or tap a place
to aim at it. The reach map follows a signal the long way round the world
as well as the short, where the power will carry it, and has a great-circle
view centered on the station, the map a beam is aimed with. Background
work - the spot feed, the FCC's files, the update check, reading new books -
waits while a game, a net, an exam or a lesson has the unit. The
Library has a second shelf that ships with the program, for manuals their
publishers released to the public. Each one is checked against a manifest
of its release statement, its source and its SHA-256. The first book on it
is the Army's ATP 6-02.53, *Techniques for Tactical Radios and
Retransmission* (July 2025), and beside it CISA's NIFOG 2.02 (January 2025),
whose channel tables the band plan reads when a unit has not fetched a newer
edition, and the AUXFOG 1.1 (June 2016), the Auxiliary Communications Field
Operations Guide, whose table of bare and insulated dipole lengths sets how
much shorter the Lab cuts a jacketed wire. The Propagation page draws what calibration has done: the live forecast a
day ahead against the sondes, each run's year bare and calibrated beside
"same as yesterday", the table in force, and every run's error and bias. The
reach map is drawn over a raised-relief globe - green lowland, tan
plateau, mountain and snow - with the forecast as a cloud over it and
numbered isolines in the band's color, the way a weather map draws one; a
slider sets how thick the cloud is, and **plain** puts back the dim land
and sea. Every book in the Library is on the table,
open for use, or on the shelf: a book returned to the shelf is still indexed
and searched, its pages offered after the table's as *Also on the shelf*
with a button to bring it back, and the card catalogue lists every book,
table and shelf alike, by title and author. Any book can be shelved, the
operator's own included; a shipped one can be shelved but not deleted, and
stays where it was put through updates. A book released to the public is
free to take - save it, print it; one somebody added is read in the
Library by anybody but handed out as a file only to the person who added
it.
Two ELMERs on one network can play one round of golf together, and when a
host ends a game, the screens, phones and tables playing in it say so in
those words rather than reading like a lost connection.
The Band Plan prints a single band for one place - the QTH, or a town typed
for a trip - with that state's coordinator plan, the simplex and calling
frequencies, and the repeaters within fifty miles drawn on the band and listed
nearest first.
The Library's search finds ELMER's own history and quotation cards, by what
they say or who said it, and a printout can carry one in the space its last
page leaves over — ELMER's choice or the operator's picks, never at the cost
of a page.
ELMER keeps a log now, each account its own, for any contact: at home with
nothing to start, in a session away with no program (Field Day, the car),
with a Worked panel of the stations, states, grid squares, parks and
summits it holds, worked rather than confirmed; an activation is counted the
way POTA or SOTA will count it, in its UTC day, with duplicates struck
through and the day's end shown in your own clock, and it exports an ADIF
file per park as POTA names them and SOTA's CSV; WSJT-X's logged contacts
can come straight in. A day out plans the parks and summits being driven to,
with each stop's leg, its sunset, the bands from there at that hour, its
weather once packed, and a warning where it runs past 0000 UTC; it prints
for the vehicle, opens the log ready at each stop, and draws the reach map
from the park. An open POTA activation can spot itself, shown first and
sent on a second press. Hovering a park or a station on the reach map
gives the map's own score at that spot, for the switch and the panel as set.
An update shows its steps under a bar that counts them, and installs a
package the new version needs where ELMER may; Repair sets edits aside
rather than throwing them away. A station clock - the time, the gray
line, the sky, the bands from here, with spots per band if wanted, the parks on the air, marked on its map, and the NCDXF
beacons - fits whatever screen it is on, with UTC or local time as the
large clock, in shades of red to protect night vision, and with the moon's
footprint and a sked partner's window for EME; the aurora's edge for the K index
is on its map - NOAA's own OVATION forecast in its place with the pictures
from outside on - and the map gives way in turn to where the band last
pressed on the Band Plan, or tapped on the clock, reaches from here, to the moon as it looks from
here and, after sunset, to the night sky over the QTH, with the navigational stars, the
planets and, once the stars are out, three placed for a fix, and - with its pictures from
outside switched on - to NOAA's map of HF absorption, on a plain map and with a switch of its own, when the sun is
swallowing a band and to NOAA's radar round the QTH when there is rain or
snow or lightning on it, or a warning out, with the warnings its NOAA
Weather Radio would sound shaded on it where the NWS issued them, each saying what it is about in the NWS's own words, and the
lightning near in the sky panel, to the whole world's cloud
from NOAA's satellites - the radar playing its last three hours and the
cloud its last eight, to show which way the weather is moving - and to an earthquake from the USGS - one far off that a
station could help with, on the reach map of the band that carries the path
now, or one shaking the QTH, with the USGS's own map of the shaking and the
bands that reach past it - and to a US volcano at WARNING or RED, or raised to WATCH or ORANGE in the last three days, the same way, with a topic on the Station clock page that teaches
why it is there; in the corner where the log was, an alerts panel ranks the
warnings, the quakes, the volcanoes, the tsunami centers' messages, the
tropical cyclones, GDACS's orange and red disasters worldwide, IARU Region
1's emergency notices and the Hurricane Watch Net's status into who may
need a radio amateur
now - red or amber at the top of the column when it is here or urgent, and within each tier what is on the screen showing first - with
the band that reaches each and the IARU emergency center of activity to
listen on for its ITU Region, and it advises, never transmitting; it comes up over an idle kiosk after ten quiet minutes, never
over an exam, a net or CW, and the clocks in the top bar open it on any
page; opened by the Station clock button it is a page to look at, with a bar
on the map to step between its screens, hold one, make the map large across
the screen under the clocks with the panels set aside, and return, a tap on a
band shows where it reaches (laid over a page as well), and a tap on any other part of it opens the Station clock page, which explains the clock a
part at a time, with a picture of each and its switches beside it. Each of
the clock's world maps comes centered on the QTH, and can be dragged -
the right mouse button, or two fingers - to center it anywhere else, and
drawn up to eight times nearer by the wheel or a pinch, each screen
keeping its own for the account. Each alert line lists every band that
carries a contact with the place from here now, both ways, best chance
first, scored by the reach map's round trip at the place for the station
antenna, in words: good, fair,
worth trying. Against burn-in, the clock drifts a pixel or two a minute
and is mirrored every other hour, and its night vision can come on by
itself from sunset to sunrise or between hours chosen.
[CHANGELOG.md](CHANGELOG.md) has the day-by-day.

**What does not work yet.**

- A net puts one question to every table; a different game to each table
  at once is not built.
- Golf has no handicap switch in the hall (it has one at a table), and a
  tie for a block is decided by a draw, not a play-off. The narrator reads
  all eighteen holes of the Old Course and of Pebble Beach whole, with a
  line of color for each part of each hole, and the numbers; Augusta and
  the rest are read from pieces or shown in words. The course's real weather is
  US-only (the Weather Service's); St Andrews and Augusta play the card's
  typical wind.
- Sound effects for golf are on the bench, unwired.
- A player's record and awards do not yet travel between units.
- RepeaterBook's API route is built, and not the way in. The API still
  answers (September 2026), but only to programs RepeaterBook has approved,
  and ELMER is not one; RepeaterBook's own route to a radio is now its paid
  RepeaterBook Connect app and RepeaterBook Plus exports. Repeaters reach
  ELMER through TowerWitch, which holds the station's repeater data, or a
  CSV import. The FCC license files
  have been read on the laptop and not yet timed on a Pi.
- LoRa: not in ELMER. It is [ROXY](https://github.com/skpeterson2000/ROXY),
  a program of its own. ROXY is a work in progress, and it will be
  available soon, built to work with ELMER seamlessly: ELMER will read
  ROXY's API over the network.
- iOS cannot be a LoRa station (no Web Bluetooth in Safari); an iPhone plays
  through a table's wifi like any phone.
- The propagation forecast loses to persistence on the ledger it keeps
  about itself, and it says so on the page.
- The station clock cannot dim a display's backlight (its night vision by
  the hours turns it red, not darker), and the new sources in
  docs/plans/screen-saver.md are still to come, and so are the rest of its
  fetched screens (satellite passes, NOAA's measured aurora, the sun;
  docs/plans/clock-screens.md), and volcanoes outside the US. Its
  alerts panel does not yet know TowerWitch's local resources or listen
  with an SDR (docs/plans/alerts.md, phases 4 and 5), and found no feed of
  amateur emergency notices for IARU Regions 2 and 3. It has not yet been
  measured on a Pi.
- The log cannot say whether you are inside a park. POTA publishes one point
  per park, not its boundary, and the boundary data that exists is too big
  for a Pi, so a two-fer's overlap is for POTA's own map to show. Legs on a
  day out are straight lines; there is no road routing.
- SOTA spotting from ELMER is not possible: SOTA's API refuses write access
  to new programs. The log links to SOTAwatch to spot yourself there.
- A POTA spot is sent the way pota.app's own form sends it, without a login;
  it has been proved against a stand-in, not yet against POTA itself.

**The reasoning.** Everything about *why* it works the way it does — the
fidelity rules, the games, the propagation model and its ledger, the hall,
the tests that cannot reach your data, the Windows build — is in
[DESIGN.md](DESIGN.md). It is long on purpose; it is the notebook.

## Made with

Written by KC9SP with Claude Code; the credits and the provenance of the
artwork are in [NOTICE](NOTICE). ELMER is a gift to the amateur radio
community; the people who have thanked the developer with a cup of coffee
are named in [SUPPORTERS.md](SUPPORTERS.md) and on the dashboard's Software
panel of every unit, and [github.com/sponsors/skpeterson2000](https://github.com/sponsors/skpeterson2000)
is where to join them. Question pools are the current public
releases of the NCVEC and the FCC. Sources for everything else are listed at
the foot of [DESIGN.md](DESIGN.md#a-note-on-the-sources).
