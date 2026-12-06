# The alerts panel: who may need a radio amateur now

A plan for review, written 2026-12-06, before any code. It is here rather
than in DESIGN.md because DESIGN.md describes what ELMER *is*; this
describes what the station clock would become. Each phase folds into
DESIGN.md as it lands, and this file shrinks as that happens.

Every number below says where it came from:

- **Source**: read from the source's own feed or page on 2026-12-06, with
  the address.
- **ELMER today**: what the current code does.
- **Chosen**: a threshold or a budget picked for this plan, said as a
  choice, with the reason.

## Why (Scott, 2026-12-06)

The station clock's empty corner, where the log panel goes when there is
a contact today, would serve better as an emergency and alert monitor:

1. **From across the room**: something that tells a radio amateur that
   someone may need what they can do.
2. **At the screen**: something that helps the operator see quickly what
   comes first, and what to send where.

And, with an SDR dongle given over to it, ELMER should use what is
available: TowerWitch's knowledge of the local resources, and what the
dongle hears, to point at the right ones.

**The line, in this plan:** ELMER finds out, ranks and advises. It never
transmits and never contacts anyone on its own. Part 97's rules on
emergencies (§97.401 to §97.407, quoted from the copy ELMER ships when the
teaching is written) are rules about what a station and its control
operator may do; a program keying a radio or calling an emergency
operations center without a person deciding is outside them, and a false
alarm sent to the authorities does more harm than a missed one. It is also
ELMER's own rule: nothing is sent from a unit unless the operator pressed
for it. So the most the panel does is make the operator's next step one
press, with everything already filled in.

## 1. What it shows

**One ranked list**, each item a line:

> **Tsunami WARNING**, PTWC: M8.1 Kuril Islands, 3,900 mi NW, 12 minutes ago.
> 20 m reaches it now; listen on 14.300.

> **Hurricane Erin**, Cat 3, NHC: watches and warnings out, 1,450 mi SE.
> Hurricane Watch Net: 14.325 by day, 7.268 by night; 40 m reaches it now.

> **Flood, Pakistan**, GDACS red: 1.2 million displaced.
> IARU Region 3 emergency center of activity: 14.300; 20 m from about 19:00.

What each line carries:

- **What and where**, in the source's own words, credited.
- **Its level**, in the source's own words.
- **How far** and which way.
- **The bands that reach it now**, best chance first, in words (as
  built: the reach map's score at the place for the station antenna,
  `quakes.far_reach`, after `path_bands`' rating over the QTH named the
  wrong band; Scott, 2026-12-06), or when one opens (the outlook).
- **Where to listen**: the IARU emergency center of activity for that
  region (section 3), or the net that has said it is up.

A tap on a line opens a card with the rest:

- the source's bulletin, linked;
- the path through the day;
- the frequencies, with the IARU's caution that they are centers of
  activity, not channels.

**What comes first.** Three tiers, chosen:

1. **Here**: a warning the QTH's NOAA Weather Radio would sound, over the
   QTH (ELMER today); a quake shaking the QTH (ELMER today); a tsunami
   warning or advisory from the center whose area includes the QTH's
   coast. This is the operator's own station and family first, which is
   where every emergency plan starts.
2. **Someone may need a station now**:
   - GDACS red;
   - a quake PAGER rates orange or red;
   - a tsunami warning anywhere;
   - a hurricane with watches or warnings out;
   - a volcano at WARNING or RED;
   - an amateur net or society saying it is active or asking for its
     frequencies to be kept clear.
3. **Worth watching**:
   - GDACS orange;
   - a quake PAGER rates yellow;
   - a tsunami watch;
   - a named storm without warnings;
   - a volcano at WATCH or ORANGE.

Within a tier: the ones a band reaches now first, then the source's own
severity, then the nearest. The tiers are printed on the guide page, and
nothing moves between them by a rule that is not printed (*No hidden
schedules*).

**From across the room**: the panel's edge and its first line take the
tier's color - red for *here*, amber for *someone may need a station* -
and the panel moves to the top of the column beside the map, above the
bands. Tier 3 alone leaves it where it sits. A tone, for tiers 1 and 2,
only when the operator switches it on (*Sound is off until the operator
turns it on*), and a neutral one.

**With nothing out**: one line, saying what is being watched and how old
each source's reading is - "Nothing out: USGS 3 min, NHC 4 min, tsunami
centers 1 min, GDACS 18 min." A quiet panel must not be mistaken for a
dead feed, as the radar's *radar clear* is not.

**The sky panel** gives up the quake, volcano and warning lines it carries
today (ELMER today); they move here, so there is one place to look.

## 2. Sources, and what leaves a unit

All are asked only with the pictures from outside on, only while the
clock is showing, whole-world or whole-basin, never anything about the
unit. Each is a new entry under *What leaves a unit* in DESIGN.md and in
`shackclock.FETCHED`, in the same commit as the code that asks it. A
failure keeps what is held, with its age, and leaves a line in the log.

| What | Address | Size (source, 2026-12-06) | How often (chosen) |
|---|---|---|---|
| Tsunami bulletins, PTWC | `www.tsunami.gov/events/xml/PHEBAtom.xml` | 0.9 KB gzipped; If-Modified-Since answers 304 | every 2 minutes |
| Tsunami bulletins, NTWC | `www.tsunami.gov/events/xml/PAAQAtom.xml` | the same | every 2 minutes |
| Tropical cyclones, Atlantic and Pacific | `www.nhc.noaa.gov/CurrentStorms.json` | 24 bytes today, up to 19 KB with four storms; ETag answers 304 | every 5 minutes (its own max-age) |
| Tropical cyclones, every other basin | `severeweather.wmo.int/json/tc_inforce.json` | 277 bytes; Last-Modified answers 304 | every 30 minutes |
| Disasters worldwide, orange and red | GDACS `gdacsapi/api/events/geteventlist/SEARCH`, every hazard, orange and red, the last 7 days | 1 to 3 KB gzipped; no validators | every 30 minutes |
| Amateur emergency notices | IARU Region 1, `www.iaru-r1.org/category/emergency-comms/feed/` | 27 KB; ETag answers 304 | every 3 hours |

The quakes, the volcanoes and the weather warnings are ELMER today.

**The sources, and what they are:**

- **The tsunami centers** (NOAA's Pacific and National Tsunami Warning
  Centers) are the official US warning centers. Each feed holds the
  latest bulletin. Only CAP status *Actual* counts, and an *Information
  statement* is not an alert: the centers send one "to indicate there is
  no threat of a destructive basin-wide tsunami and to prevent
  unnecessary evacuations" (tsunami.gov, message definitions).
- **NHC** is the WMO's center for the Atlantic, East and Central Pacific.
  Its file says whether watches or warnings are out, not for which coast;
  the line says "watches and warnings out" and links the advisory.
- **WMO's Severe Weather Information Centre** lists the storms the
  official centers of every other basin have named. Its terms: "free for
  re-use by media or other websites", with the issuing center credited.
- **GDACS** (the UN and the European Commission's Joint Research Centre)
  covers floods, cyclones, quakes, volcanoes, wildfires and droughts.
  - Its alerts are automatic, and its terms say so: notifications "are
    automatic, produced by algorithms and not reviewed by human experts
    before being issued", and "not meant to substitute nor to override
    any official information or alert message from local or national
    disaster management authorities." The card says this.
  - CC BY 4.0: every line is credited "GDACS", and NOTICE gains it.
  - Its quakes duplicate the USGS's: a GDACS quake within 100 km and an
    hour of a USGS one (chosen) is the same quake, and its color is added
    to the USGS's line.
  - Its API was slow on the day (24 to 40 seconds twice), so it gets a
    60-second timeout and its own thread, and never holds up the page.
- **The IARU Region 1 notices** are posts like "Venezuela Earthquake -
  Frequency clearance requested". A post in the last 72 hours (chosen) is
  a tier 2 line with its title and a link. Region 2 and 3 have no
  equivalent feed that was found.

**Left out, and why:**

- *ReliefWeb*: its API needs an approved application name, and its terms
  forbid redistribution.
- *OpenFEMA*: declarations come weeks after the event.
- *JTWC*: HTML inside RSS; the WMO's list covers its basins officially.
- *NASA EONET* and *IFRC GO*: large, with no usable severity.
- *SATERN*'s site now serves spam, and is not to be linked.
- *The Hurricane Watch Net* has no feed. Its home page carries its status
  between two comments, and is read with care (Decisions, 4).

## 3. Where to listen

The IARU's emergency centers of activity, as the IARU publishes them
(iaru-r1.org, *Emergency Communications Frequencies*), shipped with the
program as data, with the source and the date:

> These frequencies have been adopted into the bandplans of each IARU
> region to be a focus for emergency communications in their areas. They
> are not 'absolute' frequencies but instead are 'centres of activity' and
> emergency communications may be found ±20kHz from these centres.

| Band | Region 1 | Region 2 | Region 3 |
|---|---|---|---|
| 80 m | 3760 | 3750 or 3985 | 3600 |
| 40 m | 7110 | 7060, 7240 or 7275 | 7110 |
| 20 m | 14300 | 14300 | 14300 |
| 17 m | 18160 | 18160 | 18160 |
| 15 m | 21360 | 21360 | 21360 |

These need checking against each region's own band plan before they ship.
The table above is Region 1's summary.

For an Atlantic hurricane, the Hurricane Watch Net's pair, 14.325 MHz by
day and 7.268 MHz at night, from its own activation policy. A line names
the band that reaches the place now and the frequency on it, so the two
answers - can I get there, and where do I listen - are one line.

## 4. Local resources: TowerWitch and an SDR

The last phase, and the one that works when the internet does not, which
in a real disaster is the case that matters.

**TowerWitch** knows, from its GPS, the nearest ARMER towers, SKYWARN
repeaters, NOAA Weather Radio transmitters and amateur repeaters (its
README). It already broadcasts the position, and `closest_armer_towers`,
over UDP, and ELMER already hears it (`towerwitch.py`). The packet would
carry the nearest SKYWARN repeater and weather radio transmitter as well,
a change in TowerWitch. A tier 1 weather line would then name them:
"Tornado Warning over the QTH: SKYWARN 147.xxx, NWR WXJ64 162.550."

**A dongle given over to it** confirms what is happening rather than what
is forecast. One RTL-SDR sees about 2.4 MHz at a time, so it does one
job, chosen by the operator:

- **NOAA Weather Radio**: all seven channels sit in 150 kHz
  (162.400-162.550 MHz), so one dongle hears every one at once, and its
  alert codes (SAME) can be decoded as they are sounded. This is the
  weather warning with no internet at all.
- **The local nets**: activity on the SKYWARN and ARES repeaters
  TowerWitch names. A net on the air is the clearest sign that operators
  are needed.
- **ARMER through OP25**: how busy the county's talkgroups are, not what
  is said on them. Passing on public-safety traffic has legal limits;
  ELMER's monitoring page already carries Minnesota's statute.

**Where it runs.** On the Pi that has the dongle, as TowerWitch and OP25
do today. Listening all day is background work, and *A Pi has one job*
keeps it off an ELMER host; docs/plans/sdr-waterfall.md lets ELMER own a
dongle only while a page is showing it. ELMER hears the results over the
network, as it hears TowerWitch's fix. That needs a small sender on the
SDR's Pi, with its own plan, and the OP25 Pi's address before any of it
is tried.

## 5. The teaching

A topic on the Station clock page, as the earthquakes have:

- why the panel is there (section *Why*);
- each source's levels in its own words, quoted above;
- the IARU's centers of activity and their caution;
- Part 97's emergency rules, §97.401 to §97.407, rendered from the copy
  ELMER ships;
- the line in this plan: what ELMER does, and what only the operator
  does.

None of it in `data/notes/`.

## 6. Tests

Real data, kept in `tests/data/`:

- the tsunami Atom and CAP files;
- an NHC file with storms (from its 2025 archive);
- the WMO list;
- a GDACS answer with orange and red events;
- the IARU feed.

What they prove:

- each read as the source writes it;
- a tsunami *Test* or *Information statement* raises nothing;
- a GDACS quake that is the USGS's is one line;
- the tiers order as printed;
- every address asked carries nothing of the QTH, keeps its floor, and
  on failure keeps what is held and logs a line;
- in a browser: tier 1 moves the panel to the top in red, the quiet line
  names each source's age, and the page asks nothing of anywhere but the
  unit.

## 7. Phases

1. **The panel**, from what ELMER already holds: the weather warnings,
   the quakes, the volcanoes. The tiers, the band and the frequency on
   each line, the IARU table, the move to the top, the optional tone; the
   sky panel's lines move here. No new fetch. *Landed 2026-12-06; DESIGN.md,
   "The alerts", has what was built.* One change from this plan: the panel
   gives up lines from its foot, down to the first, rather than being left
   out whole, because on a 1280 by 720 screen with the parks and the
   beacons on it was left out as the log had been.
2. **Tsunamis and tropical cyclones**: PTWC, NTWC, NHC and the WMO list.
   *Landed 2026-12-06; DESIGN.md, "The alerts", has what was built.* Two
   changes from this plan: the centers' Atom feeds hold only the latest
   message and could miss one, so tsunami.gov's list of recent messages is
   read instead, with each new message's CAP; and the WMO's list has no
   positions, so each storm's own track file is read when it changes.
3. **GDACS**, the IARU's notices, and the Hurricane Watch Net's page.
   *Landed 2026-12-06; DESIGN.md, "The alerts", has what was built.*
   Changes from this plan: GDACS's color is put on the line already there
   for a storm or a volcano of the same name as well as for a quake; the
   net's page is not a line when it says the net is not active, only when
   it is active or can no longer be read; and the net's frequencies are
   its own sentence, quoted, rather than a day and night pair shipped with
   the program. A line does not yet open a card with the bulletin linked;
   each item carries its link for when one does.
4. **TowerWitch's local resources** on the lines (a change in TowerWitch
   as well).
5. **An SDR's job**: weather radio's alert codes first, then the nets;
   its own plan.

Each its own commit.

## Decisions (Scott, 2026-12-06)

1. **The log moves**, for now: the alerts panel takes its place on the
   clock, and the log's line goes to the Station clock page. Where it
   comes back is open.
2. **The quiet line**: with nothing out, one line with each source's age.
3. **GDACS droughts are left out**: slow to come, and long past where a
   station helps.
4. **The Hurricane Watch Net is read**, knowing it may break: its home
   page (37 KB), only while the NHC lists an Atlantic storm, every thirty
   minutes at most (chosen). The net is said to be active only when the
   page says so in words this program recognizes. If the "not active"
   marker is gone and nothing recognized is in its place, the line says
   the page has changed and links it, and the log says so. It is never
   guessed active. Phase 3, with its own entry under *What leaves a
   unit*.
5. **The line holds**: ELMER finds out, ranks and advises; it never
   transmits and never contacts anyone itself.

## Open questions

- The tiers' edges are chosen: GDACS orange in tier 3 rather than 2, a
  hurricane's warnings rather than its category.
- Region 2 and 3 have no feed of amateur emergency notices that was
  found.
