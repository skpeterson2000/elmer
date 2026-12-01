/* Lab: live calculators. Every formula here is one the pools ask about, so the
   wording of the outputs deliberately mirrors the exam vocabulary. */

/* ------------------------------------------------------------------ tabs */
/* Points of the compass. Declared here rather than beside the plan view that
   uses it: a const is hoisted but not initialised, and the antenna panel draws
   itself at page load - which put this in the temporal dead zone and threw. */
const COMPASS = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE',
                 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'];

/* The sweep off the instrument, shared by the two panes that care: the VNA
   takes it and the Smith chart draws it. Declared here for the same reason
   COMPASS is - the Smith chart paints itself during this file's own
   evaluation, and a `let` further down is hoisted without being initialised,
   so reading it from up here threw and the chart quietly did not appear until
   somebody moved a control. On the Lab it is filled from the server, since
   the instrument is on another page now. */
let vnMeasured = null;
function compass(deg) {
  return COMPASS[Math.round(((deg % 360) + 360) % 360 / 22.5) % 16];
}

/* Which bench this is. One script serves the Lab and Tools, and the tab each
   was left on is remembered separately: coming back to the Lab should reopen
   the Lab's tab, not whichever instrument was last looked at next door. */
const BENCH = 'tab.' + location.pathname;

function selectTab(name) {
  const btn = document.querySelector('#lab-tabs button[data-tab="' + name + '"]');
  if (!btn) return false;
  document.querySelectorAll('#lab-tabs button').forEach(b => {
    b.classList.toggle('primary', b === btn);
    b.classList.toggle('ghost', b !== btn);
  });
  document.querySelectorAll('.lab-pane').forEach(p => {
    p.hidden = p.id !== 'pane-' + name;
  });
  return true;
}

document.querySelectorAll('#lab-tabs button').forEach(btn => {
  btn.addEventListener('click', () => {
    selectTab(btn.dataset.tab);
    history.replaceState(null, '', '#' + btn.dataset.tab);
    remember(BENCH, btn.dataset.tab);
  });
});

/* A concept note links here as /lab#skip, so honor the fragment on arrival -
   and otherwise reopen whatever was last being used, because coming back from
   the propagation page to a Lab that has forgotten which tool you had open is
   the same small waste as the band plan forgetting your band. */
function openFromHash() {
  const name = (location.hash || '').replace('#', '');
  if (name) {
    if (selectTab(name)) remember(BENCH, name);
    return;
  }
  const last = recall(BENCH);
  if (last) selectTab(last);
}
window.addEventListener('hashchange', openFromHash);

const num = id => parseFloat(document.getElementById(id).value);
const out = (id, html) => { document.getElementById(id).innerHTML = html; };
const sig = (v, n) => Number(v).toPrecision(n || 4).replace(/\.?0+$/, '');

/* --------------------------------------------------- ionospheric hop sim */
const EARTH_R = 6371;

function mufFactor(elevDeg, h) {
  /* Angle of incidence at the layer, allowing for the curvature of the earth:
     sin(phi) = R*cos(elevation) / (R + h).  The flat-earth secant law blows up
     at low takeoff angles and would claim a MUF of 90 MHz; the real M-factor
     tops out near 3.4. */
  const sinPhi = Math.min(1, EARTH_R * Math.cos(elevDeg * Math.PI / 180) / (EARTH_R + h));
  const phi = Math.asin(sinPhi);
  return { factor: 1 / Math.cos(phi), phi: phi * 180 / Math.PI };
}

function hopKm(elevDeg, h) {
  const psi = 90 - elevDeg - mufFactor(elevDeg, h).phi;   // earth-central angle
  return 2 * EARTH_R * Math.max(0, psi) * Math.PI / 180;
}

function maxTakeoff(f, fof2, h) {
  /* Highest takeoff angle whose MUF still reaches f. Null means the band is
     closed on this path at every angle. */
  if (fof2 >= f) return 90;
  const sinPhi = Math.sqrt(1 - (fof2 / f) ** 2);
  const c = sinPhi * (EARTH_R + h) / EARTH_R;
  return c > 1 ? null : Math.acos(c) * 180 / Math.PI;
}

/* Where the sonde network was last read, and whether it was day where the
   operator is. Filled by the "use a real measurement" button; null until then,
   which is when the slider is a thought experiment rather than tonight. */
let skipWhen = null;

/* What a layer height means, which depends on the hour.
 *
 * The F2 layer sits around 270 km by day and 330 at night, so the same 245 km
 * is ordinary at noon and distinctly low at eleven in the evening. This used
 * to read the number alone and call anything under 250 "typical of a daytime
 * layer" whatever the clock said - which is how a real measurement taken at
 * half past ten at night came back labelled daytime.
 *
 * A measurement that disagrees with the hour is the interesting case rather
 * than an error, so it is named instead of smoothed over. */
function heightSays(h) {
  if (!skipWhen || skipWhen.day === null || skipWhen.day === undefined) {
    // No idea what time it is where they are: describe the height, and make
    // no claim about the hour.
    return h < 250 ? ' — low for an F2 layer'
         : h > 380 ? ' — high for an F2 layer' : '';
  }
  const typical = skipWhen.day ? (skipWhen.typicalDay || 270)
                               : (skipWhen.typicalNight || 330);
  const when = skipWhen.day ? 'by day' : 'after dark';
  const off = h - typical;
  if (Math.abs(off) <= 35) return ' — about usual ' + when;
  return (off < 0 ? ' — low for ' : ' — high for ') +
         (skipWhen.day ? 'a daytime layer' : 'a night layer') +
         ', which usually sits nearer ' + Math.round(typical) + ' km';
}

function drawSkip() {
  const f = num('s-f'), fof2 = num('s-fof2'), h = num('s-h');
  document.getElementById('s-f-v').textContent = f.toFixed(3) + ' MHz';
  document.getElementById('s-fof2-v').textContent = fof2.toFixed(1) + ' MHz';
  document.getElementById('s-h-v').textContent = h + ' km' + heightSays(h);

  const thetaMax = maxTakeoff(f, fof2, h);
  const nvis = thetaMax === 90;
  const closed = thetaMax === null;
  const skipKm = (nvis || closed) ? 0 : hopKm(thetaMax, h);
  const bestMuf = fof2 * mufFactor(0, h).factor;         // lowest angle, highest MUF

  const svg = document.getElementById('s-svg');
  const W = 640, ground = 250;
  const layerY = ground - Math.min(150, h * 0.42);
  const maxKm = 4200;
  const x = km => 40 + (km / maxKm) * (W - 70);

  const rayPaths = [5, 10, 20, 30, 45, 65, 88].map(angle => {
    const escapes = closed || (!nvis && angle > thetaMax);
    if (escapes) {
      const rise = ground - layerY;
      const ex = x(0) + (rise / Math.tan(angle * Math.PI / 180) / maxKm) * (W - 70);
      const cont = ex + ((layerY - 5) / Math.tan(angle * Math.PI / 180) / maxKm) * (W - 70);
      return '<path d="M' + x(0) + ',' + ground + ' L' + ex + ',' + layerY +
             ' L' + Math.min(W, cont) + ',6" stroke="#f85149" stroke-width="1.3" ' +
             'fill="none" stroke-dasharray="4 3" opacity=".8"/>';
    }
    const land = x(hopKm(angle, h));
    if (land > W - 12) return '';
    return '<path d="M' + x(0) + ',' + ground + ' Q' + ((x(0) + land) / 2) + ',' +
           (layerY - 12) + ' ' + land + ',' + ground +
           '" stroke="#3fb950" stroke-width="1.6" fill="none" opacity=".9"/>' +
           '<circle cx="' + land + '" cy="' + ground + '" r="3" fill="#3fb950"/>';
  }).join('');

  const skipMark = (!nvis && !closed && x(skipKm) < W - 12)
    ? '<line x1="' + x(0) + '" y1="' + (ground + 16) + '" x2="' + x(skipKm) + '" y2="' + (ground + 16) +
      '" stroke="#f85149" stroke-width="1.5"/>' +
      '<text x="' + ((x(0) + x(skipKm)) / 2) + '" y="' + (ground + 31) +
      '" fill="#f85149" font-size="11" text-anchor="middle" font-family="monospace">skip zone ' +
      awayText(skipKm) + '</text>'
    : '<text x="' + x(0) + '" y="' + (ground + 31) + '" font-size="11" font-family="monospace" fill="' +
      (closed ? '#f85149' : '#3fb950') + '">' +
      (closed ? 'above the MUF at every angle — nothing comes back'
              : 'below foF2 — NVIS, no skip zone') + '</text>';

  svg.innerHTML =
    '<defs><linearGradient id="ion" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0%" stop-color="#39d3d8" stop-opacity=".28"/>' +
      '<stop offset="100%" stop-color="#39d3d8" stop-opacity="0"/></linearGradient></defs>' +
    '<rect x="0" y="' + (layerY - 22) + '" width="' + W + '" height="44" fill="url(#ion)"/>' +
    '<line x1="0" y1="' + layerY + '" x2="' + W + '" y2="' + layerY +
      '" stroke="#39d3d8" stroke-width="1" stroke-dasharray="6 4" opacity=".7"/>' +
    '<text x="8" y="' + (layerY - 8) + '" fill="#39d3d8" font-size="11" font-family="monospace">' +
      'F2 layer — ' + h + ' km, foF2 ' + fof2.toFixed(1) + ' MHz</text>' +
    rayPaths +
    '<line x1="0" y1="' + ground + '" x2="' + W + '" y2="' + ground + '" stroke="#8b98a5" stroke-width="1.5"/>' +
    '<circle cx="' + x(0) + '" cy="' + ground + '" r="4" fill="#ffb454"/>' +
    '<text x="' + (x(0) - 6) + '" y="' + (ground - 8) + '" fill="#ffb454" font-size="11" font-family="monospace">TX</text>' +
    skipMark +
    /* The scale along the ground is a distance like any other, so it is
       ruled in whatever the operator reads. The ticks stay on round numbers
       of kilometers because that is where the hop geometry is computed; what
       changes is the number printed under them. */
    [1000, 2000, 3000, 4000].map(d =>
      '<text x="' + x(d) + '" y="' + (ground + 46) + '" fill="#626e7b" font-size="10" ' +
      'text-anchor="middle" font-family="monospace">' + awayText(d) + '</text>').join('');

  out('s-out',
    '<div class="row" style="gap:1.4rem">' +
      '<span>foF2 (straight up): <b>' + fof2.toFixed(1) + ' MHz</b></span>' +
      '<span>Best-case MUF: <b>' + bestMuf.toFixed(1) + ' MHz</b> at a grazing takeoff</span>' +
      '<span>Highest usable takeoff angle: <b>' +
        (nvis ? 'any, even vertical' : closed ? 'none' : thetaMax.toFixed(1) + '&deg;') + '</b></span>' +
    '</div>' +
    '<p class="small muted" style="margin-top:.6rem">' +
    (nvis
      ? sig(f) + ' MHz is at or below foF2, so signals return at every angle including straight up. ' +
        'That is near-vertical incidence skywave — solid regional coverage with no skip zone.'
      : closed
      ? sig(f) + ' MHz is above the MUF even at the lowest takeoff angle (' + bestMuf.toFixed(1) +
        ' MHz), so every ray passes through the layer and out into space. The band is closed on this path — ' +
        'this is exactly what "10 meters is dead" means at low solar flux.'
      : sig(f) + ' MHz is above foF2, so only rays leaving below <b>' + thetaMax.toFixed(1) +
        '&deg;</b> bend back. The shortest hop lands about <b>' + awayText(skipKm) +
        '</b> out; closer than that you are in the skip zone, reachable only by ground wave. ' +
        'Raise foF2 (more solar flux) or drop frequency and the skip zone shrinks.') +
    '</p>');
}
/* The height and critical frequency are measurements, not preferences: an
   ionosonde reports both. Offering the real numbers is more use than a slider
   the operator has no way to set honestly. */
const sondeBtn = document.getElementById('s-measure');
/* The sliders open on the real measurement, not on a textbook layer: the unit
   fetched the sky at start and the cache is read here without a network
   call. The button is for a long session - it asks the network again. */
async function loadSonde(refresh) {
  const note = document.getElementById('s-sonde');
  if (!sondeBtn || !note) return;
  sondeBtn.disabled = true;
  note.textContent = refresh ? 'asking the ionosonde network…' : 'reading the measurement…';
  let data;
  try {
    data = await api('/api/ionosonde' + (refresh ? '?refresh=1' : ''));
  } catch (e) {
    note.innerHTML = '<span style="color:var(--amber)">No ionosonde data reachable. ' +
      'The slider still works — 300 km by day, 350 at night are fair guesses.</span>';
    sondeBtn.disabled = false;
    return;
  }
  const near = data.nearest, sp = data.spread;
  if (!near) {
    note.innerHTML = 'Set a QTH on the propagation page and ELMER can pick the ' +
      'nearest station. Right now the network reports hmF2 between <b>' +
      sp.hmf2.low + '</b> and <b>' + sp.hmf2.high + ' km</b> (median ' +
      sp.hmf2.median + ').';
    sondeBtn.disabled = false;
    return;
  }
  // Keep what the reply says about the hour, so the height can be read
  // against what is usual now rather than against a fixed number.
  skipWhen = {day: data.day, sun: data.sun_deg,
              typicalDay: (data.typical_hmf2 || {}).day,
              typicalNight: (data.typical_hmf2 || {}).night};
  const height = Math.round(Math.max(150, Math.min(450, near.hmf2)));
  const critical = Math.max(2, Math.min(16, near.fof2));
  document.getElementById('s-h').value = height;
  document.getElementById('s-fof2').value = critical;
  drawSkip();

  /* This is one station's measurement of the sky above that station, and the
     sliders now hold it exactly. The propagation page shows a foF2 too, and it
     will not be quite this number: that one is the model corrected by every
     sonde in range and then evaluated at your own sun angle, which is the
     right number for your QTH. Saying so here is the difference between two
     figures that look like a bug and two that look like what they are. */
  const far = near.distance_km > 1500;
  note.innerHTML =
    '<b>' + escapeHTML(near.name) + '</b>, ' + near.distance_km + ' km away, ' +
    near.age_minutes + ' min old — hmF2 <b>' + near.hmf2 + ' km</b>, foF2 <b>' +
    near.fof2 + ' MHz</b>' +
    (near.m3000 ? ', M(3000)F2 <b>' + near.m3000.toFixed(2) + '</b>' : '') +
    (near.mufd ? ', so its own MUF(3000) is ' + near.mufd.toFixed(1) + ' MHz' : '') + '.' +
    (critical !== near.fof2
      ? '<br><span style="color:var(--amber)">The slider stops at ' + critical +
        ' MHz, so it is holding that rather than the ' + near.fof2 + ' measured.</span>'
      : '') +
    '<br>' + (far
      ? '<span style="color:var(--amber)">That is a long way off — it is the ionosphere ' +
        'over ' + escapeHTML(near.name.split(',')[0]) + ', not over you, and at this hour ' +
        'the sun is at a different angle there.</span> '
      : '') +
    'This is one station\'s measurement. The foF2 on the ' +
    '<a href="/propagation">band conditions page</a> is a different figure on purpose: ' +
    'the model corrected by every sonde in range, then read at <i>your</i> sun angle.' +
    '<br>Across the ' + sp.count + ' stations reporting now the peak sits between ' +
    sp.hmf2.low + ' and ' + sp.hmf2.high + ' km — that spread is mostly day against night' +
    (sp.m3000 ? ', and the median M(3000)F2 is ' + sp.m3000.toFixed(2) +
                ' — the factor that turns foF2 into MUF' : '') + '.';
  sondeBtn.disabled = false;
}
if (sondeBtn) {
  sondeBtn.addEventListener('click', () => loadSonde(true));
  // On arrival: the cached measurement, no network call - the unit fetched
  // the sky at start and refreshes it as the pages ask.
  if (document.getElementById('pane-skip')) loadSonde(false);
}

['s-f', 's-fof2', 's-h'].forEach(id => {
  const el = document.getElementById(id);
  if (el) el.addEventListener('input', drawSkip);
});

/* ------------------------------------------------- where in the bands */
/* The Lab has five places to type a frequency and until now no way of saying
   whether the number typed was in a band at all. The hop slider runs 1.8 to
   30 MHz and spends most of that travel between bands; it would model 12.0
   MHz as cheerfully as 14.074, and only one of those is a frequency anybody
   can use. So every frequency input gets a meter under it: which band it is
   in and what is at that spot, or - just as useful - that it is between bands
   and where the nearest edges are. In a band, the name is a link to the band
   plan opened on that band, so the two tools stop being strangers.

   Privileges are deliberately not here. Whether *you* may transmit there is
   the band plan's question and it answers it properly, with a class. */
let BANDS = [];
const bandMeters = [];

api('/api/bands').then(d => {
  BANDS = d.bands || [];
  repaintBandMeters();
  paintBandChips();
}).catch(() => {});

function bandAt(mhz) {
  return BANDS.find(b => mhz >= b.low && mhz <= b.high) || null;
}

/* The narrowest activity segment covering a frequency: the plan overlaps
   on purpose - a calling frequency sits inside a wider segment - and the
   narrow one is the more useful answer. Mirrors bandplan.segment_at. */
function segmentAt(mhz, band) {
  let best = null;
  (band ? band.activity : []).forEach(([lo, hi, kind, label]) => {
    if (mhz >= lo - 1e-6 && mhz <= hi + 1e-6) {
      const width = hi - lo;
      if (!best || width < best.width) best = {lo, hi, kind, label, width};
    }
  });
  return best;
}

function edgesAround(mhz) {
  let below = null, above = null;
  BANDS.forEach(b => {
    if (b.high < mhz && (!below || b.high > below.high)) below = b;
    if (b.low > mhz && (!above || b.low < above.low)) above = b;
  });
  return {below, above};
}

function bandMeterHTML(mhz) {
  if (!BANDS.length || !(mhz > 0)) return '';
  const band = bandAt(mhz);
  if (band) {
    const seg = segmentAt(mhz, band);
    /* the dot that says "in a band" is the band's own color, and so is the name */
    return '<i class="dot in" style="' + bandStyle(band.name) + '"></i><a class="band-tag" style="' + bandStyle(band.name) + '" href="/bandplan#' + band.key + '" ' +
      'title="open the band plan on ' + escapeHTML(band.name) + '">' +
      escapeHTML(band.name) + '</a>' +
      (seg ? ' &middot; ' + escapeHTML(seg.label) : '') +
      (band.channelised ? ' &middot; channels only' : '');
  }
  const {below, above} = edgesAround(mhz);
  const parts = [];
  if (below) parts.push(escapeHTML(below.name) + ' ends at ' + below.high.toFixed(3));
  if (above) parts.push(escapeHTML(above.name) + ' starts at ' + above.low.toFixed(3));
  return '<i class="dot out"></i>not an amateur band' +
    (parts.length ? ' &mdash; ' + parts.join(', ') : '');
}

/* Fit a meter under an input. `scale` turns what is typed into MHz: the
   reactance pane works in kHz, everything else in MHz. */
function attachBandMeter(id, scale) {
  const el = document.getElementById(id);
  if (!el) return;
  const meter = document.createElement('div');
  meter.className = 'bandmeter';
  const field = el.closest('.field') || el.parentElement;
  field.appendChild(meter);
  const paint = () => {
    const mhz = parseFloat(el.value) * (scale || 1);
    meter.innerHTML = bandMeterHTML(mhz);
  };
  el.addEventListener('input', paint);
  el.addEventListener('change', paint);
  bandMeters.push(paint);
  paint();
}

/* Repaint every band tag on the page.
 *
 * Typing in a frequency box fires `input` and the tag under it follows.
 * Assigning `.value` from code fires nothing at all, so the tag keeps
 * showing the band of whatever was there before - which is how 3.695 MHz
 * came to sit under a tag reading "20 m". Nothing was wrong with the
 * antenna: it was cut for 80 m, the elevation pattern was drawn for 80 m,
 * and only the label had been left behind. One number, two renderings,
 * disagreeing.
 *
 * Every place in this file that sets a frequency from code goes through
 * setFrequency() below, so a sixth one added later cannot reintroduce it. */
function repaintBandMeters() {
  bandMeters.forEach(m => m());
}

function setFrequency(el, value) {
  if (typeof el === 'string') el = document.getElementById(el);
  if (!el) return null;
  el.value = value;
  repaintBandMeters();
  return el;
}

attachBandMeter('s-f');
attachBandMeter('an-f');
attachBandMeter('sm-f');
attachBandMeter('p-f');
attachBandMeter('r-f', 0.001);          // kHz on that pane

/* ------------------------------------------------- the chips on the hop */
/* One chip per HF band. Pressing one puts the slider where that band opens:
   the last antenna you designed for it if there is one, because the point of
   the hand-off from the antenna page is to check *that* frequency against
   the sky, and otherwise the band's calling frequency, which is a place
   people actually are. The lit chip follows the slider, so dragging it
   through 12 MHz shows no chip lit - which is the meter saying the same thing
   a second way. */
function bandKeyOf(mhz) {
  const b = bandAt(mhz);
  return b ? b.key : null;
}

function paintBandChips() {
  const box = document.getElementById('s-bands');
  if (!box) return;
  const here = bandKeyOf(num('s-f'));
  box.innerHTML = BANDS.filter(b => b.group === 'HF').map(b =>
    '<button type="button" class="chip band-chip' + (b.key === here ? ' on' : '') +
    '" style="' + bandStyle(b.name) + '" data-band="' + b.key + '" title="' +
    (recall('lab.antenna.' + b.key) ? 'your last antenna for this band'
      : b.calling ? escapeHTML(b.calling_label || '') + ' - ' + b.calling.toFixed(3) : '') +
    '">' + escapeHTML(b.name) + '</button>').join('');
}

document.addEventListener('click', e => {
  const chip = e.target.closest('#s-bands [data-band]');
  if (!chip) return;
  const band = BANDS.find(b => b.key === chip.dataset.band);
  if (!band) return;
  const remembered = recall('lab.antenna.' + band.key);
  const to = (remembered && remembered >= band.low && remembered <= band.high)
    ? remembered : (band.calling || (band.low + band.high) / 2);
  const slider = document.getElementById('s-f');
  slider.value = Math.max(parseFloat(slider.min), Math.min(parseFloat(slider.max), to));
  slider.dispatchEvent(new Event('input', {bubbles: true}));
});

const hopSlider = document.getElementById('s-f');
if (hopSlider) hopSlider.addEventListener('input', paintBandChips);

/* Sending an antenna to the hop simulator.

   The antenna page offers this and the link used to be a bare fragment: it
   changed tab and carried nothing, so the simulator went on showing whichever
   frequency the slider was left at. Worse, the sentence offering it says to
   check the frequency against foF2 - and the foF2 slider would still be at its
   default, so there was nothing real on either axis. Both ends now come
   across: the antenna's own frequency, and the ionosphere that is actually up
   there tonight. */
document.addEventListener('click', e => {
  const link = e.target.closest('[data-skip-f]');
  if (!link) return;
  e.preventDefault();
  const freq = document.getElementById('s-f');
  const wanted = parseFloat(link.dataset.skipF);
  if (freq && isFinite(wanted)) {
    setFrequency(freq, Math.max(parseFloat(freq.min),
                                Math.min(parseFloat(freq.max), wanted)));
  }
  selectTab('skip');
  history.replaceState(null, '', location.pathname + '#skip');
  drawSkip();
  document.getElementById('pane-skip').scrollIntoView({block: 'start'});
  // Checking it against a default is not checking it against anything:
  // make sure the sliders hold the measurement before the band is read off.
  loadSonde(false);
});

/* --------------------------------------------------------- ohm and power */
function solveOhm() {
  const v = num('o-v'), i = num('o-i'), r = num('o-r'), p = num('o-p');
  const have = [['V', v], ['I', i], ['R', r], ['P', p]].filter(x => !isNaN(x[1]));
  if (have.length < 2) { out('o-out', 'Enter any two values.'); return; }
  let V = v, I = i, R = r, P = p;
  for (let pass = 0; pass < 3; pass++) {
    if (isNaN(V)) V = !isNaN(I) && !isNaN(R) ? I * R : !isNaN(P) && !isNaN(I) ? P / I
                    : !isNaN(P) && !isNaN(R) ? Math.sqrt(P * R) : NaN;
    if (isNaN(I)) I = !isNaN(V) && !isNaN(R) ? V / R : !isNaN(P) && !isNaN(V) ? P / V
                    : !isNaN(P) && !isNaN(R) ? Math.sqrt(P / R) : NaN;
    if (isNaN(R)) R = !isNaN(V) && !isNaN(I) ? V / I : !isNaN(V) && !isNaN(P) ? V * V / P
                    : !isNaN(P) && !isNaN(I) ? P / (I * I) : NaN;
    if (isNaN(P)) P = !isNaN(V) && !isNaN(I) ? V * I : !isNaN(V) && !isNaN(R) ? V * V / R
                    : !isNaN(I) && !isNaN(R) ? I * I * R : NaN;
  }
  out('o-out', '<b>E</b> = ' + sig(V) + ' V &nbsp; <b>I</b> = ' + sig(I) +
    ' A &nbsp; <b>R</b> = ' + sig(R) + ' &Omega; &nbsp; <b>P</b> = ' + sig(P) + ' W' +
    '<div class="small muted" style="margin-top:.4rem">E = I&times;R &middot; P = E&times;I &middot; P = I&sup2;R &middot; P = E&sup2;/R</div>');
}
const ohmGo = document.getElementById('o-go');
if (ohmGo) {
  ohmGo.addEventListener('click', solveOhm);
  document.getElementById('o-clear').addEventListener('click', () => {
    ['o-v', 'o-i', 'o-r', 'o-p'].forEach(id => document.getElementById(id).value = '');
    out('o-out', '');
  });
  ['o-v', 'o-i', 'o-r', 'o-p'].forEach(id =>
    document.getElementById(id).addEventListener('keydown', e => { if (e.key === 'Enter') solveOhm(); }));
}

/* ------------------------------------------------ reactance and resonance */
function drawReact() {
  const f = num('r-f') * 1e3, L = num('r-l') * 1e-6, C = num('r-c') * 1e-12;
  if (!(f > 0) || !(L > 0) || !(C > 0)) { out('r-out', 'Enter positive values.'); return; }
  const XL = 2 * Math.PI * f * L, XC = 1 / (2 * Math.PI * f * C);
  const fRes = 1 / (2 * Math.PI * Math.sqrt(L * C));
  const Q = XL / 5;    /* illustrative: assumes 5 ohm series loss */
  out('r-out',
    '<b>X<sub>L</sub></b> = ' + sig(XL) + ' &Omega; &nbsp; <b>X<sub>C</sub></b> = ' + sig(XC) +
    ' &Omega; &nbsp; <b>net</b> = ' + sig(XL - XC) + ' &Omega; ' +
    (XL > XC ? '(inductive)' : XL < XC ? '(capacitive)' : '(resonant)') +
    '<div class="small muted" style="margin-top:.4rem">Resonance at <b>' +
    (fRes / 1e3).toFixed(1) + ' kHz</b> — where X<sub>L</sub> and X<sub>C</sub> cancel and the ' +
    'circuit looks purely resistive.</div>');

  const svg = document.getElementById('r-svg');
  const W = 640, H = 220, base = 190;
  const fLo = fRes * 0.25, fHi = fRes * 2.5;
  const xOf = fr => 40 + ((fr - fLo) / (fHi - fLo)) * (W - 60);
  const clamp = y => Math.max(10, Math.min(base, y));
  const scale = 1 / (2 * Math.PI * fRes * C) * 2.2;
  let lp = '', cp = '';
  for (let n = 0; n <= 120; n++) {
    const fr = fLo + (fHi - fLo) * n / 120;
    const xl = 2 * Math.PI * fr * L, xc = 1 / (2 * Math.PI * fr * C);
    lp += (n ? 'L' : 'M') + xOf(fr) + ',' + clamp(base - (xl / scale) * base);
    cp += (n ? 'L' : 'M') + xOf(fr) + ',' + clamp(base - (xc / scale) * base);
  }
  svg.innerHTML =
    '<line x1="40" y1="' + base + '" x2="' + (W - 15) + '" y2="' + base + '" stroke="#8b98a5"/>' +
    '<path d="' + lp + '" stroke="#58a6ff" fill="none" stroke-width="1.8"/>' +
    '<path d="' + cp + '" stroke="#bc8cff" fill="none" stroke-width="1.8"/>' +
    '<line x1="' + xOf(fRes) + '" y1="10" x2="' + xOf(fRes) + '" y2="' + base +
      '" stroke="#ffb454" stroke-dasharray="4 3"/>' +
    '<text x="' + (xOf(fRes) + 6) + '" y="24" fill="#ffb454" font-size="11" font-family="monospace">resonance ' +
      (fRes / 1e3).toFixed(0) + ' kHz</text>' +
    '<text x="46" y="24" fill="#58a6ff" font-size="11" font-family="monospace">X_L rises with frequency</text>' +
    '<text x="46" y="40" fill="#bc8cff" font-size="11" font-family="monospace">X_C falls with frequency</text>' +
    '<circle cx="' + xOf(f) + '" cy="' + clamp(base - (XL / scale) * base) + '" r="4" fill="#58a6ff"/>' +
    '<circle cx="' + xOf(f) + '" cy="' + clamp(base - (XC / scale) * base) + '" r="4" fill="#bc8cff"/>' +
    '<text x="' + (W - 15) + '" y="' + (base + 16) + '" fill="#626e7b" font-size="10" ' +
      'text-anchor="end" font-family="monospace">frequency →</text>';
}
['r-f', 'r-l', 'r-c'].forEach(id => {
  const el = document.getElementById(id);
  if (el) el.addEventListener('input', drawReact);
});

/* ------------------------------------------------------------------- SWR */
function calcSWR() {
  const z0 = num('w-z0'), zl = num('w-zl'), pw = num('w-p');
  if (!(z0 > 0) || !(zl >= 0)) { out('w-out', 'Enter positive impedances.'); return; }
  const gamma = Math.abs((zl - z0) / (zl + z0));
  const swr = gamma >= 1 ? Infinity : (1 + gamma) / (1 - gamma);
  const returnLoss = gamma > 0 ? -20 * Math.log10(gamma) : Infinity;
  const reflectedPct = gamma * gamma * 100;
  const mismatchLoss = -10 * Math.log10(1 - gamma * gamma);
  const fwd = isNaN(pw) ? null : pw;
  out('w-out',
    '<b>SWR</b> = ' + (isFinite(swr) ? swr.toFixed(2) + ':1' : '∞ (total reflection)') +
    ' &nbsp; <b>|&Gamma;|</b> = ' + gamma.toFixed(3) +
    ' &nbsp; <b>return loss</b> = ' + (isFinite(returnLoss) ? returnLoss.toFixed(1) + ' dB' : '∞') +
    '<div class="small muted" style="margin-top:.4rem">' +
      reflectedPct.toFixed(1) + '% of the forward power is reflected back to the transmitter' +
      (fwd ? ' — ' + (fwd * gamma * gamma).toFixed(1) + ' W of ' + fwd + ' W' : '') +
      '. Mismatch loss ' + mismatchLoss.toFixed(2) + ' dB' +
      (swr < 1.5 ? '. That is a good match; the loss is negligible.'
        : swr < 3 ? '. Most solid-state finals still run happily here.'
        : '. Expect the transmitter to fold back power to protect itself.') +
    '</div>' +
    /* What a tuner does about this, and - more usefully - what it does not.
       Three to one is the number worth knowing: it is where a rig's own
       ALC starts pulling power back, and it is the reach of most tuners
       built into a radio. The wider boxes are outboard ones. */
    '<div class="small muted" style="margin-top:.5rem">' +
      (!isFinite(swr)
        ? '<b>No tuner matches an open or a short.</b> Find the fault first.'
        : swr <= 3
          ? '<b>A tuner will take this.</b> Three to one is about the reach of the tuner '
            + 'built into a radio; an outboard automatic one usually goes to ten.'
          : '<b>Past most built-in tuners.</b> The one in a radio typically stops near 3:1, '
            + 'and some are narrower than that; an outboard automatic tuner usually reaches '
            + 'about 10:1, and a manual one further still.') +
      ' What it buys is that the rig sees 50 ohms and stops folding back, so it delivers its '
      + 'full output again - which often puts <i>more</i> power into the antenna than running '
      + 'untuned did, not because the antenna improved but because the radio stopped '
      + 'protecting itself. What it does not do is change the standing wave between the tuner '
      + 'and the antenna: that part of the line still carries it, and still pays the extra '
      + 'loss above. The tuner has a little loss of its own as well. A match at the rig is '
      + 'not an efficient antenna - a perfect 50 ohms can be a tuner matching into a coil '
      + 'that is mostly heater.' +
    '</div>');
}
['w-z0', 'w-zl', 'w-p'].forEach(id => {
  const el = document.getElementById(id);
  if (el) el.addEventListener('input', calcSWR);
});

/* --------------------------------------------------------- the arithmetic */
/* Where the dimensions come from, worked in front of the operator.

   A calculator that only prints 32.96 ft has taught nothing: the next time
   somebody is up a hill with a tape measure and no Pi, they have no antenna.
   The same three steps produce every wire length in amateur radio, and once
   they are seen a couple of times they are owned - so ELMER stops being the
   thing that knows and becomes the thing that showed you.

   There are plenty of antenna plans in the world. What is scarce is the
   habit of deriving one. */

function derivation(type, f, k, rows) {
  if (!(f > 0)) return '';
  const lam = LAMBDA_FT(f);
  const step = (sum, result, why) =>
    '<tr><td class="mono">' + sum + '</td><td class="mono">' + result +
    '</td><td class="tiny muted">' + why + '</td></tr>';

  /* Show the constant actually used, not the one usually quoted. Printing
     "984" beside a result computed from 983.571 means anybody who checks the
     line on a calculator gets a different answer - which is precisely the
     person this table exists for. */
  /* The chain is shown in whatever the operator reads, constants and all.
     Handing a metric reader "983.6 / 14.200 MHz" and a result in metres would
     leave the arithmetic not checking out on a calculator, which is the one
     thing this table promises - see the note above about printing 983.6
     rather than 984. So the constants travel with the units: 299.79 metres
     per microsecond against 983.6 feet, and 142.5 as the book constant
     against 468. They are the same two numbers in different clothes. */
  const inMetres = (typeof highUnit === 'function' ? highUnit() : 'ft') === 'm';
  const asLen = ft => inMetres ? ft * 0.3048 : ft;
  const LEN_U = inMetres ? ' m' : ' ft';
  const C_LEN = inMetres ? '299.79' : '983.6';
  const BOOK = inMetres ? '142.5' : '468';

  let steps = step(C_LEN + ' &divide; ' + f.toFixed(3) + ' MHz',
    asLen(lam).toFixed(2) + LEN_U,
    'One whole wavelength in free space. ' + C_LEN + ' is the speed of light in ' +
    (inMetres ? 'metres' : 'feet') + ' per microsecond, and frequency in MHz is ' +
    'cycles per microsecond, so the division is just distance = speed &times; time. ' +
    (inMetres
      ? 'Most books round it to 300, which is close enough to build from and a ' +
        'centimetre different at 14 MHz.'
      : 'Most books round it to 984, which is close enough to build from and half ' +
        'an inch different at 14 MHz.'));

  const kind = {
    dipole: ['&divide; 2', 2, 'A dipole is half a wave: two quarter-wave legs, fed in the middle.'],
    invertedv: ['&divide; 2', 2, 'Same half wave as a dipole to start with. The droop changes the pattern and the feedpoint - and the length, a little: see the last line.'],
    efhw: ['&divide; 2', 2, 'An end-fed half wave is the same half wavelength of wire, fed at the end instead of the middle.'],
    bowtie: ['&divide; 2', 2, 'Still a half wave overall. The width is what buys the bandwidth; it does not change the resonant length much.'],
    quarter: ['&divide; 4', 4, 'A quarter-wave vertical is half an antenna - the ground plane is the other half, which is why the radials matter.'],
    groundplane: ['&divide; 4', 4, 'A quarter wave against its radials. Each radial is a quarter wave too.'],
    jpole: ['&divide; 2', 2, 'The radiator is an end-fed half wave; the stub below it is a quarter-wave matching section.'],
    fiveeighth: ['&times; 0.625', 1 / 0.625, 'Five eighths of a wave - not resonant, which is why it needs a base coil, and lower-angle in exchange.'],
    loop: ['&times; 1', 1, 'A full-wave loop is one whole wavelength of wire in the perimeter.'],
    yagi: ['&divide; 2', 2, 'Every element is about a half wave - the reflector a little longer, the directors a little shorter.'],
  }[type];

  if (kind) {
    steps += step(asLen(lam).toFixed(2) + ' ' + kind[0],
      asLen(lam / kind[1]).toFixed(2) + LEN_U, kind[2]);
    const vf = (lam / kind[1]) * k;
    steps += step('&times; ' + k.toFixed(4), asLen(vf).toFixed(2) + LEN_U,
      'The velocity factor. A wire is not free space: the ends couple to ' +
      'everything around them, so it behaves electrically longer than it ' +
      'measures and has to be cut short. About 0.95 for ordinary wire, less ' +
      'for anything fatter - which is why <b>' + BOOK + ' &divide; f</b> is the ' +
      'number everybody memorises for a dipole, and where it comes from.');
  }

  /* Reconcile with the constant everybody memorises, rather than leaving the
     working half an inch away from the table above it and hoping nobody
     checks. 984/2 x 0.95 is 467.4; the books say 468. That gap is the whole
     character of the number - it is a practical constant somebody rounded,
     not a derivation - and saying so is worth more than hiding it. */
  /* Account for the table above, or the reader is left with two numbers and
     no idea which to cut. ELMER prints the book constant - 468/f, scaled for
     this conductor - because that is what the craft uses and what the pools
     teach. The first-principles chain lands a fraction under it, and the size
     of that fraction is the lesson: these constants disagree at the half-inch
     level and it has never mattered. */
  if (kind && Math.abs(kind[1] - 2) < 0.01) {
    const derived = lam / 2 * k, printed = (468 / f) * (k / 0.95);
    // The gap between the two constants, in whatever small unit the operator
    // measures with: inches on a tape, centimetres on a rule.
    const gapSmall = Math.abs(printed - derived) * (inMetres ? 30.48 : 12);
    const gapUnit = inMetres ? ' cm' : ' in';
    // Four places, not three: three reproduced the figure beside it only to
    // within a hundredth, and this fold's whole promise is that it reproduces.
    steps += step(BOOK + ' &divide; ' + f.toFixed(3) + ' &times; ' +
        (k / 0.95).toFixed(4),
      asLen(printed).toFixed(2) + LEN_U,
      'What the table above prints. ' + BOOK + ' is the constant the books and the ' +
      'question pools use, and it is ' + C_LEN + ' &divide; 2 &times; 0.95 = ' +
      (inMetres ? '142.4' : '467.2') + ' ' +
      'rounded up. So it lands ' + gapSmall.toFixed(1) + gapUnit + ' away from the ' +
      'line above - inside the error of your tape and far inside what a ' +
      'gutter or a wet tree will shift it. Cut to either and trim on the ' +
      'analyser; that is what the trimming is for.');
    if (type === 'invertedv') {
      steps += step(V_CUT + ' &divide; ' + f.toFixed(3) + ' &times; ' + (k / 0.95).toFixed(4),
        asLen((V_CUT / f) * (k / 0.95)).toFixed(2) + LEN_U,
        'What the table prints for a V: about 5% shorter than the flat dipole. ' +
        'Legs that droop toward each other and toward the ground load the ' +
        'wire, and it resonates short - so the usual practice is ' + V_CUT +
        ' &divide; f, cut a little long anyway, and trimmed on the analyser ' +
        'once it is up at the angle it will live at.');
    }
  }

  return '<details class="derivation"><summary class="tiny">' +
    'Where these numbers come from &mdash; so you can do it without ELMER' +
    '</summary><table class="data tiny" style="max-width:640px"><tbody>' +
    steps + '</tbody></table>' +
    '<p class="tiny muted">Three steps, and they are the same three for every ' +
    'wire antenna on any band: a wavelength, the fraction of it this antenna ' +
    'uses, and the shortening the real world asks for. Learn them and the ' +
    'plan comes from you - which is the point of the lab, and the reason it ' +
    'does not ship cut-and-assemble instructions.</p></details>';
}

/* -------------------------------------------------------------- antennas */

/* An inverted-V's overall length, feet x MHz: the flat dipole's 468 cut
   about 5% short, because the drooping legs load it. One constant, so the
   table, the derivation and the ends-and-droop geometry cut the same wire. */
const V_CUT = 445;
/* Lengths use the practical constants the pools teach (468/f and friends),
   which already allow for end effect on real wire. Gain figures are honest
   estimates for a competent build, not manufacturer claims. */

const LAMBDA_FT = f => 983.571 / f;          // free space wavelength, feet
const FT_M = 0.3048;

/* ---------------------------------------------------------------- Yagi gain

   What a Yagi does is set by how long the boom is, not by how many elements
   are bolted to it: elements are how the aperture gets filled, and past a
   point another one on the same boom buys almost nothing. So gain is taken
   from the boom length, and then charged for spacing that no good design
   would use.

   The anchors are free-space gains of optimised monoband designs against
   boom length in wavelengths. They are deliberately at the conservative end
   of what is published - a real antenna's figure depends on its own design,
   and every one of these is worth about +/-1 dB. Nothing here is measured;
   it is an estimate, and the panel says so.

   Beyond the last anchor the curve continues at about 2.2 dB per doubling of
   boom, which is what the anchors themselves work out at. It is emphatically
   not the 6 dB per doubling that gets repeated on the bands - ground
   reflection is capped at 6 dB in total, so it cannot be paid out again at
   every doubling. */
const BOOM_GAIN = [          // [boom length in wavelengths, free-space dBi]
  [0.00,  5.2], [0.15,  6.0], [0.35,  7.8], [0.60,  8.8], [0.90,  9.8],
  [1.30, 10.6], [2.00, 11.8], [3.00, 13.0], [4.50, 14.2], [6.00, 15.0],
  [8.00, 15.9],
];
const BOOM_PER_DOUBLING = 2.2;      // dB, past the last anchor

/* Directors in a good design sit between about 0.15 and 0.30 wavelengths
   apart. Crammed closer, the elements shadow each other and the gain is not
   there however many are added; stretched further, the aperture is left with
   holes in it and the sidelobes grow. Either way it costs, and the cost is
   capped because a badly spaced Yagi is still a Yagi. */
const SPACING_GOOD = [0.15, 0.30];

function boomGain(boomLam) {
  const last = BOOM_GAIN[BOOM_GAIN.length - 1];
  if (boomLam >= last[0]) {
    return last[1] + BOOM_PER_DOUBLING * Math.log2(boomLam / last[0]);
  }
  for (let i = 0; i < BOOM_GAIN.length - 1; i++) {
    const [l0, g0] = BOOM_GAIN[i], [l1, g1] = BOOM_GAIN[i + 1];
    if (boomLam <= l1) {
      return g0 + (g1 - g0) * ((boomLam - l0) / (l1 - l0));
    }
  }
  return last[1];
}

function spacingPenalty(spacing) {
  if (spacing >= SPACING_GOOD[0] && spacing <= SPACING_GOOD[1]) return 0;
  const edge = spacing < SPACING_GOOD[0] ? SPACING_GOOD[0] : SPACING_GOOD[1];
  const off = Math.abs(Math.log10(spacing / edge));
  return Math.min(3.0, 26 * off * off);
}

/* G3TXQ's broadband hexbeam, band by band, in inches for bare #14 or #16
   copper: the driver's half length, the reflector end to end, the gap
   between the tips; and his peak gain (dBd) and front-to-back (dB). The
   design covers 20 to 10 m, so the nearest of its bands is the one built. */
const HEX_BANDS = [
  {band: '20 m', mhz: 14.175, driver: 218, reflector: 412, tips: 24, dbd: 3.8, fb: 22},
  {band: '17 m', mhz: 18.118, driver: 169.5, reflector: 321, tips: 18.5, dbd: 3.2, fb: 19},
  {band: '15 m', mhz: 21.225, driver: 144.5, reflector: 274.4, tips: 16, dbd: 3.5, fb: 16},
  {band: '12 m', mhz: 24.94, driver: 121.7, reflector: 232, tips: 13.5, dbd: 3.0, fb: 13},
  {band: '10 m', mhz: 28.5, driver: 106.8, reflector: 204.4, tips: 12, dbd: 3.6, fb: 16},
];
/* What the Lab says beside a beam's dimensions: where its figures are
   from, and what the published design is for. */
/* The handheld's own antenna. Its numbers are G4ILO's measurement at 145 MHz
   (antenna_advice.TYPES.duck); what changes with the band is only how far
   a duck is from anything it is meant for. */
function duckNotes(f, notes) {
  if (f < 28) {
    notes.push('<b>A rubber duck is made for VHF and UHF.</b> At ' + f.toFixed(3) + '&nbsp;MHz ' +
      'a quarter wave is ' + (234 / f).toFixed(0) + '&nbsp;ft, and a radio case is far too ' +
      'small to be the other half of anything that size. On HF this is a loaded whip&rsquo;s job.');
    return;
  }
  notes.push('<b>Half an antenna.</b> A quarter wave of wire wound into a spring, worked against ' +
    'the radio&rsquo;s case and the hand holding it. The lengths above are what a duck is, not ' +
    'what to cut: it is bought, made for a band.');
  notes.push('<b>About 3&nbsp;dB under a quarter-wave whip for a good full-size duck, about ' +
    '8 for a stubby</b>, measured by G4ILO on 2&nbsp;m from the same radio. Five watts into the ' +
    'stubby did what less than one did into the whip. The ' + (234 / f * 12).toFixed(0) +
    '&nbsp;inch whip on the same connector is the cheapest improvement there is.');
  notes.push('<b>A good SWR is not a good antenna.</b> The coil&rsquo;s loss sits inside the ' +
    'match, so a duck can read 1.2:1 and still be the weakest antenna in the drawer. Sweep one ' +
    'on the VNA bench for where it is resonant, and expect your hand to move it.');
}

function beamNotes(type, f, notes) {
  if (type === 'moxon') {
    notes.push('<b>About 5.8&nbsp;dBi in free space and over 30&nbsp;dB front to back</b> in #14 wire, ' +
      'from L.&nbsp;B. Cebik\'s models: a two-element beam\'s gain with a better back than many ' +
      'three-element Yagis, because of the coupling across the gap C. The gap is the design &mdash; ' +
      'build to these figures and set it last. About 56&nbsp;&Omega;: coax straight on, through a choke.');
  } else if (type === 'hexbeam') {
    const b = hexBand(f);
    notes.push('<b>G3TXQ\'s broadband hexbeam, ' + b.band + ' wires</b>' +
      (Math.abs(b.mhz - f) > 1.5 ? ' &mdash; the nearest band the design covers; it is built for 20 to 10&nbsp;m only' : '') +
      '. His peak figures on this band: <b>' + b.dbd.toFixed(1) + '&nbsp;dBd, ' + b.fb + '&nbsp;dB front to back</b>, ' +
      'falling toward the band edges. All five bands share six spreaders and one 50&nbsp;&Omega; feed at the post; ' +
      'tune each by its reflector.');
  } else if (type === 'quad') {
    notes.push('<b>About 7.1&nbsp;dBi in free space, about 24&nbsp;dB front to back</b>, at an eighth of a ' +
      'wavelength between the loops, from L.&nbsp;B. Cebik\'s models: two loops for a three-element Yagi\'s ' +
      'gain. About 100&nbsp;&Omega; at the feed: a quarter wave of 75&nbsp;&Omega; coax brings it to 50. ' +
      'Fed at the bottom of the loop it is horizontally polarised.');
  }
}
function hexBand(f) {
  return HEX_BANDS.reduce((a, b) => Math.abs(b.mhz - f) < Math.abs(a.mhz - f) ? b : a);
}
const BEAM_KINDS = ['yagi', 'moxon', 'hexbeam', 'quad', 'phased2', 'foursquare'];
/* Aimed by phasing rather than turned: they fire down the heading but have no boom. */
function isPhased(type) { return type === 'phased2' || type === 'foursquare'; }
function isBeam(type) { return BEAM_KINDS.includes(type); }

/* Free-space gain in dBd for `n` elements at `spacing` wavelengths apart. */
function yagiGain(n, spacing) {
  if (!(n >= 2)) return 0;                  // a driven element on its own
  const boom = (n - 1) * spacing;
  const dbi = Math.max(5.2, boomGain(boom) - spacingPenalty(spacing));
  return dbi - 2.15;
}

/* Every gain here is against a half-wave dipole, and every one needs to say
   what it was measured against and where - a gain figure without those is
   the thing antenna advertising is made of.

   `ref` is that condition. Horizontal wires are quoted in free space, which
   is the honest reference but is not where anybody's antenna is: over real
   ground a horizontal antenna picks up as much as 6 dB more at the peak of
   its lobe, most of it once it is about half a wavelength up. Verticals are
   quoted over an average ground plane instead, because a vertical without
   ground is not an antenna at all, and theirs is the number that a real
   installation most easily fails to reach. */
const FREE_SPACE = 'free space';
const OVER_GROUND = 'over an average ground plane';

const ANTENNAS = {
  /* Verticals with a direction, and the all-round one with gain (sources in
     antenna_advice.TYPES). Gains over a single vertical on the same ground. */
  phased2: {shape: 'varray', label: 'Two phased verticals', gain: 2.9, z: 50, ref: OVER_GROUND,
    build: f => ({'Each vertical': 234 / f, 'Spacing, a quarter wave': 246 / f,
                  'Each radial (16+ under each)': 234 / f})},
  foursquare: {shape: 'varray', label: '4-square', gain: 4.0, z: 50, ref: OVER_GROUND,
    build: f => ({'Each of the four verticals': 234 / f, 'Side of the square': 246 / f,
                  'Diagonal, the way it fires': 1.414 * 246 / f, 'Each radial (16+ under each)': 234 / f})},
  deltaloop: {shape: 'varray', label: 'Delta loop, vertically polarised', gain: 1.1, z: 115, ref: FREE_SPACE,
    build: f => ({'Loop, all the way round': 1038 / f, 'Each side (equilateral)': 1038 / 3 / f,
                  'Feed, down one side from the apex': 1038 / 4 / f})},
  collinear: {shape: 'vert', label: 'Collinear vertical', gain: 3.0, z: 50, ref: OVER_GROUND,
    build: f => ({'Upper section, five-eighths wave': 584 / f, 'Lower section, quarter wave': 234 / f,
                  'Each of 4 radials': 246 / f})},
  /* The handheld's own antenna, bought rather than cut. Its figure is not a
     model's: G4ILO measured it against a quarter-wave whip on the same radio
     at 145 MHz (antenna_advice.TYPES.duck), so it is shown against that and
     not as dBd. The lengths are what a duck is, not what to cut. */
  duck: {shape: 'vert', label: 'Rubber duck', gain: -3.0, z: 50,
    ref: 'against a quarter-wave whip on the same handheld, measured',
    build: f => ({'A full-size duck, about 15% of a wave': 0.15 * 983.571 / f,
                  'A stubby, about 4%': 0.04 * 983.571 / f,
                  'The quarter-wave whip it is measured against': 234 / f})},
  /* The beams beside the Yagi. Dimensions and figures are their designers'
     published ones (antenna_advice.TYPES gives the sources): the Moxon's
     from Cebik's #14 wire table, worked back to feet over f; the hexbeam's
     G3TXQ's own, by band; the quad's from Cebik's 0.125 wavelength design.
     Gains are free space, against a dipole. */
  moxon: {shape: 'beam', label: 'Moxon rectangle', gain: 3.6, z: 56, ref: FREE_SPACE,
    build: f => ({'A - each element, tip to tip': 354 / f, 'B - driver tail': 56 / f,
                  'C - gap between the tails': 10 / f, 'D - reflector tail': 68.8 / f,
                  'E - front to back': 135.6 / f})},
  hexbeam: {shape: 'beam', label: 'Hexbeam (broadband)', gain: 3.5, z: 50, ref: FREE_SPACE,
    build: f => {
      const b = hexBand(f);
      return {'Driver, each half': b.driver / 12, 'Reflector, end to end': b.reflector / 12,
              'Gap between the tips': b.tips / 12, 'Spreader, post to wire': 130 / 12};
    }},
  quad: {shape: 'beam', label: 'Two-element quad', gain: 5.0, z: 102, ref: FREE_SPACE,
    build: f => ({'Driven loop, all the way round': 987 / f, 'Each side of the driven loop': 987 / 4 / f,
                  'Reflector loop, all the way round': 1040 / f, 'Each side of the reflector': 1040 / 4 / f,
                  'Spacing, driven to reflector': 123 / f})},
  dipole: {shape: 'wire', label: 'Half-wave dipole', gain: 0, z: 73, ref: FREE_SPACE,
    build: f => ({'Overall length': 468 / f, 'Each leg': 234 / f})},
  // Its legs hang below the apex, so its average height is lower than a flat
  // dipole strung at the same point, and the pattern is rounder. Modelled at
  // the same average height it gives up about a dB; the much larger figures
  // quoted for this comparison are usually against a *rotatable* dipole,
  // which is a comparison of pointability rather than of gain.
  invertedv: {shape: 'wire', label: 'Inverted-V dipole', gain: -1.0, z: 50,
    ref: FREE_SPACE,
    build: f => ({'Overall length': V_CUT / f, 'Each leg': V_CUT / 2 / f})},
  efhw: {shape: 'wire', label: 'End-fed half wave', gain: 0, z: 2400,
    ref: FREE_SPACE,
    build: f => ({'Wire length': 468 / f})},
  // Two triangles instead of two wires. Same gain as a dipole to within a
  // rounding error - the whole point of it is the bandwidth, because a fat
  // element is a low-Q element and a low-Q element holds its SWR across a
  // band a thin wire cannot.
  bowtie: {shape: 'bowtie', label: 'Bowtie dipole', gain: 0.1, z: 60, ref: FREE_SPACE,
    build: f => ({'Overall span': 446 / f, 'Each element, feed to tip': 223 / f,
                  'Width across each tip': 257 / f,
                  'Feed gap between apexes': 0.5})},
  loop: {shape: 'wire', label: 'Full-wave loop', gain: 1.2, z: 115, ref: FREE_SPACE,
    build: f => ({'Total perimeter': 1005 / f, 'Each side (square)': 251.25 / f})},
  quarter: {shape: 'vert', label: 'Quarter-wave vertical', gain: 0, z: 36,
    ref: OVER_GROUND,
    build: f => ({'Radiator': 234 / f, 'Each radial (16+)': 234 / f})},
  fiveeighth: {shape: 'vert', label: '5/8-wave vertical', gain: 2.0, z: null,
    ref: OVER_GROUND,
    build: f => ({'Radiator': 585 / f, 'Each radial': 234 / f})},
  // A J-pole is an end-fed half wave with a matching stub, and radiates like
  // one. The 3 dBd on the box is where the stub's own radiation went in the
  // advertising rather than in the pattern.
  jpole: {shape: 'vert', label: 'J-pole', gain: 0, z: 50, ref: OVER_GROUND,
    build: f => ({'Long element': 702 / f, 'Matching stub': 234 / f,
                  'Feed tap above base': 234 / f * 0.12})},
  groundplane: {shape: 'vert', label: 'Ground plane, drooping radials', gain: 0, z: 50,
    ref: OVER_GROUND,
    build: f => ({'Radiator': 234 / f, 'Each of 4 radials': 246 / f})},
  // Two mobile whips back to back: a dipole with no ground in the circuit.
  // Nothing here is cut to length - the whips are bought by band - so the
  // branch in calcAnt works its efficiency out instead of a build table.
  whipdipole: {shape: 'wire', label: 'Two loaded whips as a dipole', gain: null, z: 50,
    ref: FREE_SPACE},
  // Terminated antennas, from the Marines' Antenna Handbook (MCRP 3-40.3C,
  // 1999). Not cut to a band, so no build formula in the frequency: the
  // branch in calcAnt lays out the wire the operator has, and the gain
  // comes back with the pattern, because on these it depends on how many
  // wavelengths long the wire is on this band.
  tefv: {shape: 'tw', label: 'Terminated end-fed vee (vertical half-rhombic)', gain: null,
    z: 600, ref: OVER_GROUND},
  termsloper: {shape: 'tw', label: 'Terminated sloping wire', gain: null,
    z: 600, ref: OVER_GROUND},
  // The long horizontal wires, worked out leg by leg on the server like the
  // terminated ones (patterns.py). The length asked is one leg's.
  vbeam: {shape: 'lw', label: 'V-beam', gain: null, z: 600, ref: OVER_GROUND},
  rhombic: {shape: 'lw', label: 'Rhombic', gain: null, z: 600, ref: OVER_GROUND},
};

/* A resistor at the far end, a wave that runs one way and does not come
   back. Length and mast are the operator's; the handbook's sizes are where
   the fields start. The V and the rhombic come along: their legs are the
   operator's too, and their pattern is worked out the same way - `len` is
   one leg for them, and `mast` the height the wires are strung at. */
const TW_DEFAULTS = {tefv: {len: 500, mast: 50}, termsloper: {len: 250, mast: 40},
                     vbeam: {len: 140, mast: 40}, rhombic: {len: 210, mast: 50}};
function isTw(type) { return !!TW_DEFAULTS[type]; }
function isLongWire(type) { return type === 'vbeam' || type === 'rhombic'; }
/* The V's apex angle for legs this many wavelengths long: ATP 6-02.53's
   Table E-3, handed over with the page, straight between its rows (a wire
   has to be laid at some angle) and its end rows beyond them. The same
   arithmetic as patterns.vbeam_apex_deg, so the drawing and the pattern
   agree. */
function vApexDeg(legWl) {
  const t = ((window.MANUAL_TABLES || {}).v_apex || {}).rows || [[1, 90], [2, 70], [3, 58], [4, 50], [6, 40], [8, 35], [10, 33]];
  const x = Math.max(t[0][0], Math.min(t[t.length - 1][0], legWl));
  for (let i = 1; i < t.length; i++) {
    if (x <= t[i][0]) return t[i - 1][1] + (t[i][1] - t[i - 1][1]) * (x - t[i - 1][0]) / (t[i][0] - t[i - 1][0]);
  }
  return t[t.length - 1][1];
}
/* Each leg of a rhombic off its long axis: the travelling-wave wire's lobe
   angle, 1 - 0.371/L, tipped for a 15 degree wave angle (patterns.py). */
function rhombicHalfDeg(legWl) {
  const lobe = Math.max(-1, Math.min(1, 1 - 0.371 / Math.max(0.4, legWl)));
  return Math.acos(Math.max(-1, Math.min(1, lobe / Math.cos(15 * Math.PI / 180)))) * 180 / Math.PI;
}
const TW_END_FT = 6;          // the insulator posts at the ends, figure 4-30

/* Feedpoint resistance of a quarter wave against its radials, as they are
   drooped. Flat radials give about 36 ohms; at 45 degrees it is near 50, which
   is the whole reason anybody droops them; carried all the way to 90 it is a
   vertical dipole at about 72. This is a smooth curve through those three
   textbook figures, not a modelled result - it is here so the slider shows
   the effect the note claims, rather than asserting it at a drawing that
   contradicts it. */
function radialZ(deg) {
  const x = Math.max(0, Math.min(90, deg)) / 90;
  return Math.round(36 + 20 * x + 16 * x * x);
}


/* What the element is made of, refreshed whenever the frequency moves: the
   same pipe is a different antenna at 14 MHz and at 146. */
let COND = {key: 'wire14', k: 0.95, q_scale: 1, band_scale: 1, label: ''};
let CONDUCTORS = [];

async function loadConductors(mhz, kind) {
  /* Narrowed to what this antenna is plausibly made of. Offering a coat hanger
     as the element of a commercial mobile whip is a question nobody is asking;
     what they want to know is what the thing in their hand is made of and what
     that costs them, which is a better question and has an answer. */
  try {
    const d = await api('/api/conductors?' + new URLSearchParams(
      kind ? {mhz: mhz, kind: kind} : {mhz: mhz}));
    CONDUCTORS = d.conductors;
  } catch (e) { return; }
  const sel = document.getElementById('an-cond');
  if (!sel) return;
  let chosen = sel.value || COND.key || 'wire14';
  if (!CONDUCTORS.some(c => c.key === chosen)) chosen = CONDUCTORS[0].key;
  sel.innerHTML = CONDUCTORS.map(c =>
    '<option value="' + c.key + '"' + (c.key === chosen ? ' selected' : '') +
    '>' + escapeHTML(c.label) + '</option>').join('');
  COND = CONDUCTORS.find(c => c.key === chosen) || CONDUCTORS[0];
  showConductor();
}

function showConductor() {
  const out = document.getElementById('an-cond-v');
  if (!out || !COND) return;
  const wider = COND.band_scale;
  out.innerHTML = COND.od_mm + ' mm across &mdash; ' +
    (Math.abs(wider - 1) < 0.03
      ? 'the reference'
      : wider > 1
        ? '<b>' + wider.toFixed(2) + '&times; the bandwidth</b> of #14 wire'
        : '<b>' + (1 / wider).toFixed(2) + '&times; narrower</b> than #14 wire');
}

const NVIS_TYPES = ['dipole', 'invertedv', 'loop', 'efhw', 'bowtie', 'whipdipole'];

/* Which antennas are balanced, because that and nothing else decides what goes
   at the feedpoint. A balun crosses between balanced and unbalanced; an unun
   stays on the unbalanced side; and a choke stops common-mode current whatever
   else is fitted. The three get used as though they were interchangeable. */
const BALANCED = ['dipole', 'invertedv', 'bowtie', 'loop', 'yagi', 'whipdipole', 'moxon', 'hexbeam', 'quad'];

function feedNote(type, slopeDeg) {
  if (type === 'efhw') return '';           /* it has its own, longer, note */
  const balanced = BALANCED.indexOf(type) >= 0;
  if (!balanced) {
    return '<b>Feeding it.</b> This is an unbalanced antenna, so coax suits it ' +
      'directly &mdash; no balun is called for. Put a choke on the feedline ' +
      'anyway: it stops the braid carrying current back into the shack and ' +
      'joining in with the pattern.';
  }
  let html = '<b>Feeding it.</b> This is a <b>balanced</b> antenna. On coax, ' +
    'which is not, put a <b>1:1 current balun</b> &mdash; a choke &mdash; at the ' +
    'feedpoint: that is exactly the balanced-to-unbalanced crossing a balun is ' +
    'for. On <b>ladder line</b> you need nothing at the antenna at all, because ' +
    'balanced line into a balanced antenna crosses nothing; the balun belongs at ' +
    'the far end, where the line meets an unbalanced rig or tuner. A ' +
    'link-coupled or genuinely balanced tuner needs none even there.';
  if (type === 'dipole' || type === 'bowtie' || type === 'loop') {
    html += ' The 4:1 balun that usually gets fitted at the shack end of ladder ' +
      'line is a habit rather than a calculation &mdash; the impedance up there ' +
      'swings enormously band to band, and a 1:1 current balun ahead of a ' +
      'wide-range tuner handles that better than a fixed 4:1 does.';
  }
  if (slopeDeg) {
    html += ' <b>And note what the slope does to that:</b> a sloping dipole is a ' +
      'balanced antenna in an unbalanced position. One half is higher than the ' +
      'other, so the two halves see different ground, and the currents will not ' +
      'match perfectly however carefully you feed it. The choke matters more ' +
      'here than on a flat dipole, not less.';
  }
  return html;
}

/* A screwdriver is a loaded whip whose coil moves: the same short radiator,
   the same radiation resistance, the same maths. It has its own entry in the
   selector and in the advice, and used to fall through to the wire table -
   which has no such row - and die reading .shape of undefined. */
function isWhip(type) { return type === 'whip' || type === 'screwdriver'; }
const WHIP_LOSS_DEFAULT = 12;    // ground path and coil, one whip on a vehicle
const PAIR_LOSS_DEFAULT = 24;    // two coils, no ground - what -10 dB on 40 m implies

/* Where to tie the far end, for the slope you want.

   A tree is not one height. It starts at the ground and every point up it
   is an anchor - a throw line over a branch, an arborist's strap round the
   trunk - so the attachment height is chosen, not suffered. That makes
   this the useful direction: not "what angle does a 70 ft tree force on a
   66 ft wire" (83 degrees, and the answer is nobody would do that), but
   "tie it at 38 ft and you have 30". The feed end is waist to shoulder
   because that is where the operator stands. */
function farEndFor(wireFt, feedFt, slopeDeg) {
  return feedFt + wireFt * Math.sin(slopeDeg * Math.PI / 180);
}


/* And the other way, for when the anchor really is fixed - a mast, a gable,
   the one branch that will take a line. Whole degrees, 0 when it cannot. */
function feedAngle(farFt, wireFt, feedFt) {
  if (!(wireFt > 0)) return 0;
  const rise = Math.max(0, Math.min(wireFt, farFt - feedFt));
  return Math.round(Math.asin(rise / wireFt) * 180 / Math.PI);
}


/* One slider, three jobs, and the antenna type is the selector.
   A dipole and an end-fed slope; a V droops its legs; a ground plane
   droops its radials. All three are the same gesture - how far from
   horizontal - and they were three sliders with three ids, three defaults
   and three chances to forget one. That had already happened: an-slope was
   missing from the input list and the slider did nothing.

   The range and the starting angle still change with the antenna, because
   they are teaching something. A V at nought degrees is not a V, and 45 is
   where a ground plane's radials come out at 50 ohms. */
const ANGLE_FOR = {
  dipole: {label: 'Slope from horizontal (°)', max: 70, start: 0,
           says: d => d ? d + '° — a sloper' : '0° — flat'},
  efhw: {label: 'Slope from horizontal (°)', max: 70, start: 0,
         says: d => d ? d + '° — a sloper' : '0° — flat'},
  invertedv: {label: 'Leg droop from horizontal (°)', max: 60, start: 35,
              says: d => d + '° — legs down from the apex'},
  groundplane: {label: 'Radial droop from horizontal (°)', max: 60, start: 45,
                says: d => d + '° down — about ' + radialZ(d) + ' Ω'},
};

/* What the slider is set to, or 0 for an antenna that has no angle. Every
   caller still asks its own type question first - a droop is not a slope -
   so this only ever answers "how far from horizontal". */
function antAngle() {
  return num('an-angle') || 0;
}

/* Set per antenna and kept per antenna: somebody who droops their V to 45,
   looks at a dipole to compare and comes back should find 45 still there. */
const angleMemory = {};

/* Where the ends are tied off, for the antennas whose ends hang somewhere:
   what the box is called for each. A V's two ends, a sloper's low one, a
   terminated wire's feed and resistor. */
const ENDS_FOR = {
  invertedv: 'Ends tied off at (ft)',
  dipole: 'Low end tied off at (ft)',
  efhw: 'Low end tied off at (ft)',
  tefv: 'Ends tied off at (ft) \u2014 the feed and the resistor',
  termsloper: 'Low end tied off at (ft) \u2014 the resistor',
};
/* Once the ends are typed they hold: raise the apex and the droop follows,
   the way it does when the rope is already tied to the fence. Move the
   slider and the ends follow it instead. */
let endsHeld = false;

/* The wire the angle is taken along: a V's leg, a sloping dipole's or an
   end-fed's whole length, cut for the conductor on screen. */
function endsWire(type, f) {
  const k = (COND && COND.k) || 0.95;
  /* A V's leg is the table's: 445/f overall, cut about 5% short of a flat
     dipole. This took 468/f, so the ends and the droop were worked from a
     leg a foot and a half longer on 40 m than the one the table said to cut. */
  if (type === 'invertedv') return V_CUT / f / 2 * k / 0.95;
  return 468 / f * k / 0.95;
}

/* A terminated wire's end height: the box, or the handbook's posts. */
function twEnds() {
  const box = document.getElementById('an-ends');
  const v = box ? parseFloat(box.value) : NaN;
  return box && box.value.trim() !== '' && v >= 0 ? v : TW_END_FT;
}

/* The box and the slider kept as one value. `from` is what just changed. */
function syncEnds(from) {
  const type = (document.getElementById('an-type') || {}).value;
  const box = document.getElementById('an-ends');
  if (from === 'an-type') { endsHeld = false; if (box) box.value = ''; }
  if (!box || !ENDS_FOR[type] || isTw(type)) return;
  const f = num('an-f'), h = num('an-h'), wire = endsWire(type, f);
  if (!(f > 0) || !(h > 0) || !(wire > 0)) return;
  const slider = document.getElementById('an-angle');
  if (from === 'an-ends') endsHeld = box.value.trim() !== '';
  if (from === 'an-angle') endsHeld = false;
  if (endsHeld) {
    const ends = Math.max(0, parseFloat(box.value) || 0);
    const deg = Math.round(Math.asin(Math.min(1, Math.max(0, (h - ends) / wire))) * 180 / Math.PI);
    slider.value = String(Math.min(+slider.max, deg));
    const mirror = document.getElementById('an-angle-2');
    if (mirror) mirror.value = slider.value;
  } else {
    const ends = h - wire * Math.sin(antAngle() * Math.PI / 180);
    box.value = String(Math.max(0, Math.round(ends * 10) / 10));
  }
}

/* The station's antenna (elmer.js), both ways. What a person sets here -
   the kind, its height, which way it is laid, a terminated wire's length
   and ends - is written for the Band Plan and the analyzer; what the Lab
   sets on its own, a suggested antenna, is not somebody's choice and is
   not written. */
/* Where the operator is trying to reach: a new place re-reads the path, if
   the advice is up. */
(function reachBox() {
  const el = document.getElementById('an-to');
  if (!el) return;
  document.getElementById('an-to').addEventListener('change', () => {
    const box = document.getElementById('an-advice');
    if (box && !box.hidden) document.getElementById('an-advise').click();
  });
})();

/* The kinds adapt.py knows how to put on another band. */
const ADAPTABLE = ['dipole', 'invertedv', 'efhw', 'bowtie', 'quarter', 'groundplane'];

function labToStation() {
  const type = (document.getElementById('an-type') || {}).value;
  if (!type) return;
  const head = num('an-head');
  const box = document.getElementById('an-ends');
  const cut = document.getElementById('an-cut');
  setStationAntenna({
    kind: type,
    cut_mhz: cut && cut.value && ADAPTABLE.includes(type) ? +cut.value : undefined,
    height_ft: num('an-h') > 0 ? num('an-h') : undefined,
    heading_deg: Number.isFinite(head) ? wrapHead(head, type) : undefined,
    length_ft: isTw(type) ? Math.max(20, num('an-len') || TW_DEFAULTS[type].len) : undefined,
    ends_ft: isTw(type) && box && box.value.trim() !== '' ? twEnds() : undefined,
  }, 'lab');
}
/* Set the form to the station's antenna, as a choice - so the Lab
   evaluates it rather than suggesting something else in its place. */
function labApplyStation(st) {
  st = st || stationAntenna();
  const sel = document.getElementById('an-type');
  if (!st || !sel || ![...sel.options].some(o => o.value === st.kind)) return false;
  sel.value = st.kind;
  anTypeByHand = true;
  antennaFields(st.kind);
  /* The height after the fields, not before: a terminated wire's fields set
     the handbook's mast the first time one is chosen, and that put 50 ft
     over the 40 chosen on the Band Plan. */
  if (st.height_ft > 0) { document.getElementById('an-h').value = Math.round(st.height_ft); anHeightSuggested = false; }
  if (isTw(st.kind)) {
    if (st.length_ft > 0) document.getElementById('an-len').value = Math.round(st.length_ft);
    const box = document.getElementById('an-ends');
    if (box) box.value = st.ends_ft >= 0 ? String(st.ends_ft) : '';
  } else {
    syncEnds(null);
  }
  if (st.heading_deg >= 0) setHead(st.heading_deg, false);
  const cut = document.getElementById('an-cut');
  if (cut) {
    const want = st.cut_mhz > 0 ? [...cut.options].find(o => o.value && Math.abs(+o.value - st.cut_mhz) < 0.01) : null;
    cut.value = want ? want.value : '';
  }
  return true;
}
/* Changed on the Band Plan in another window of this browser: follow it. */
document.addEventListener('station-antenna', e => {
  if (labApplyStation(e.detail)) calcAnt();
});

function applyAngle(type) {
  const spec = ANGLE_FOR[type];
  const el = document.getElementById('an-angle');
  if (!el) return;
  if (el.dataset.forType && el.dataset.forType !== type) {
    angleMemory[el.dataset.forType] = el.value;
  }
  if (!spec) { el.dataset.forType = ''; return; }
  if (el.dataset.forType !== type) {
    el.max = String(spec.max);
    el.value = angleMemory[type] !== undefined ? angleMemory[type] : String(spec.start);
    el.dataset.forType = type;
  }
  ['an-angle-label', 'an-angle-2-label'].forEach(id => {
    const lab = document.getElementById(id);
    if (lab) lab.textContent = spec.label;
  });
  const m = document.getElementById('an-angle-2');
  if (m) { m.max = el.max; m.value = el.value; }
}


function antennaFields(type) {
  const show = (cls, on) => document.querySelectorAll(cls)
    .forEach(el => { el.style.display = on ? '' : 'none'; });
  show('.an-when-yagi', type === 'yagi');
  /* A vertical is the same in every direction, so asking which way it is laid
     would be a question with no answer - which is exactly why we call it
     omnidirectional. */
  show('.an-when-heading', (ANTENNAS[type] || {}).shape !== 'vert' && !isWhip(type));
  /* A straight wire on one support can be slung at an angle; a V already has
     its own droop and a beam has a boom. */
  show('.an-when-angle', !!ANGLE_FOR[type]);
  applyAngle(type);
  /* The pair asks the whip's questions - how long, how lossy a coil - and
     the wire's: how high it hangs. */
  show('.an-when-whip', isWhip(type) || type === 'whipdipole');
  show('.an-when-height', !isWhip(type));
  /* A terminated wire has a length of its own, set by the room and not by
     the band, and it fires one way - so its heading runs round the whole
     compass where a wire's only needs half. The mast starts at the
     handbook's height the first time one is chosen. */
  show('.an-when-tw', isTw(type));
  show('.an-when-cut', ADAPTABLE.includes(type));
  show('.an-when-ends', !!ENDS_FOR[type]);
  const endsLabel = document.getElementById('an-ends-label');
  if (endsLabel && ENDS_FOR[type]) endsLabel.textContent = ENDS_FOR[type];
  ['an-head', 'an-head-2'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.value = wrapHead(parseFloat(el.value) || 0, type);
  });
  const lenLabel = document.getElementById('an-len-label');
  if (lenLabel) lenLabel.textContent = isLongWire(type) ? 'Each leg (ft)' : 'Wire length, end to end (ft)';
  const lenEl = document.getElementById('an-len');
  if (isTw(type) && lenEl && lenEl.dataset.forType !== type) {
    lenEl.value = TW_DEFAULTS[type].len;
    lenEl.dataset.forType = type;
    const hEl = document.getElementById('an-h');
    if (hEl) hEl.value = TW_DEFAULTS[type].mast;
  }
  /* Which height, for an antenna that has two. A flat dipole has one and
     the question does not arise; an inverted V is hung by its apex; an
     end-fed goes up into the tree by its far end and is fed at the low
     one, at about waist height, which is where the operator stands. The
     field was labelled "Height above ground" for all three, and for the
     two that slope that names nothing in particular. */
  const hLabel = document.getElementById('an-h-label');
  if (hLabel) {
    hLabel.textContent =
      type === 'efhw' ? 'Height of the far (high) end (ft)'
      : type === 'invertedv' ? 'Height of the apex (ft)'
      : type === 'tefv' ? 'Height of the mast top (ft)'
      : type === 'termsloper' ? 'Height of the support, the feed end (ft)'
      : isLongWire(type) ? 'Height the wires are strung at (ft)'
      : type === 'dipole' ? 'Height of the support (ft)'
      : 'Height above ground (ft)';
  }
  const pair = type === 'whipdipole';
  const whLabel = document.getElementById('an-wh-label');
  if (whLabel) whLabel.textContent = pair ? 'Length of one whip (ft)' : 'Physical whip height (ft)';
  const lossLabel = document.getElementById('an-loss-label');
  if (lossLabel) lossLabel.textContent = pair ? 'Coil loss, both whips together (\u03a9)'
                                              : 'Ground + coil loss resistance (\u03a9)';
  /* The defaults are different animals: 12 ohms is a mobile whip's ground
     path and coil together; two commercial whips end to end measure about
     10 dB down on 40 m, which works back to some 24 ohms in the pair. Only
     the untouched default is swapped - a typed figure is a measurement. */
  const lossEl = document.getElementById('an-loss');
  if (lossEl) {
    if (pair && lossEl.value === String(WHIP_LOSS_DEFAULT)) lossEl.value = PAIR_LOSS_DEFAULT;
    if (!pair && lossEl.value === String(PAIR_LOSS_DEFAULT)) lossEl.value = WHIP_LOSS_DEFAULT;
  }
  /* .an-when-v and .an-when-radials marked the two angle sliders that are
     now the one an-when-angle above, and nothing else wore them. */
  show('.an-when-nvis', NVIS_TYPES.indexOf(type) >= 0);
}

/* NVIS wants the first lobe pushed straight up, which happens when a
   horizontal wire sits low over ground. Below about 0.15 lambda ground loss
   starts eating the gain; above 0.25 lambda the lobe splits and comes down.
   For an inverted-V the pattern follows the current-weighted mean height, not
   the apex: current is greatest at the center, and the weighted mean sits
   (pi-2)/pi = 0.3634 of the way out along each leg. */
const NVIS_LOW = 0.15, NVIS_HIGH = 0.25, V_CENTROID = (Math.PI - 2) / Math.PI;

function nvisBlock(type, f, lamFt, heightFt, legFt) {
  const droop = type === 'invertedv' ? antAngle() : 0;
  const sinD = Math.sin(droop * Math.PI / 180);
  const effective = type === 'invertedv'
    ? heightFt - V_CENTROID * legFt * sinD
    : heightFt;
  const endFt = heightFt - legFt * sinD;
  const spanFt = 2 * legFt * Math.cos(droop * Math.PI / 180);
  const lam = effective / lamFt;
  const takeoff = Math.min(90, Math.asin(Math.min(1, 1 / (4 * lam))) * 180 / Math.PI);

  const lo = NVIS_LOW * lamFt, mid = 0.20 * lamFt, hi = NVIS_HIGH * lamFt;
  const inBand = lam >= NVIS_LOW && lam <= NVIS_HIGH;
  const verdict = inBand
    ? '<span class="pill good">in the NVIS window</span>'
    : lam < NVIS_LOW
      ? '<span class="pill warn">lower than ideal &mdash; ground loss</span>'
      : '<span class="pill warn">too high &mdash; the lobe is coming down</span>';

  /* NVIS only works below the critical frequency; above roughly 10 MHz the
     ionosphere usually will not return a vertical signal. */
  const freqNote = f > 10.5
    ? '<p class="watchout">At ' + f.toFixed(3) + ' MHz NVIS will usually fail: a ' +
      'near-vertical signal only comes back below foF2, which is rarely above ' +
      '8&nbsp;MHz. NVIS is an 80, 60 and 40 meter technique. ' +
      '<a href="#skip" data-skip-f="' + f + '">Check it against foF2 in ' +
      'the hop simulator &rarr;</a></p>'
    : '';

  const apexRow = type === 'invertedv'
    ? '<tr><td>Apex height</td><td class="mono">' + heightFt.toFixed(1) + ' ft</td>' +
      '<td class="mono">' + (heightFt * FT_M).toFixed(2) + ' m</td></tr>' +
      '<tr><td>End height, each leg</td><td class="mono">' +
        (endFt > 0 ? endFt.toFixed(1) + ' ft' : 'on the ground') + '</td>' +
      '<td class="mono">' + (endFt > 0 ? (endFt * FT_M).toFixed(2) + ' m' : '—') + '</td></tr>' +
      '<tr><td>Span between ends</td><td class="mono">' + spanFt.toFixed(1) + ' ft</td>' +
      '<td class="mono">' + (spanFt * FT_M).toFixed(2) + ' m</td></tr>' +
      '<tr><td>Effective height (current-weighted)</td><td class="mono">' +
        effective.toFixed(1) + ' ft</td><td class="mono">' +
        (effective * FT_M).toFixed(2) + ' m</td></tr>'
    : '<tr><td>Height above ground</td><td class="mono">' + heightFt.toFixed(1) +
      ' ft</td><td class="mono">' + (heightFt * FT_M).toFixed(2) + ' m</td></tr>';

  return '<div class="nvis">' +
    '<div class="spread"><div class="explain-head" style="margin:0">NVIS setup</div>' +
      verdict + '</div>' +
    '<table class="data" style="max-width:520px"><tbody>' + apexRow +
      '<tr><td>Effective height in wavelengths</td><td class="mono" colspan="2">' +
        lam.toFixed(3) + ' &lambda;</td></tr>' +
      '<tr><td>Main lobe elevation</td><td class="mono" colspan="2">' +
        (takeoff >= 89.5 ? 'straight up' : takeoff.toFixed(0) + '&deg;') + '</td></tr>' +
    '</tbody></table>' +
    '<p class="small muted" style="margin-top:.5rem">Aim for <b>' + lo.toFixed(1) +
      '&ndash;' + hi.toFixed(1) + ' ft</b> of effective height at ' + f.toFixed(3) +
      '&nbsp;MHz (' + NVIS_LOW + '&ndash;' + NVIS_HIGH + '&nbsp;&lambda;), with <b>' +
      mid.toFixed(1) + ' ft</b> a good middle. ' +
      (type === 'invertedv'
        ? 'The droop matters: the pattern follows the current-weighted mean height, ' +
          'which sits about a third of the way out along each leg, so an inverted-V ' +
          'behaves lower than its apex suggests.'
        : 'A flat dipole radiates from its whole length at the same height, so the ' +
          'number above is the one that counts.') +
    '</p>' +
    '<p class="small muted">A reflector wire on the ground beneath the antenna, about ' +
      '5% longer than the radiator, is worth a couple of dB and steadies the pattern ' +
      'over poor soil &mdash; the cheapest improvement an NVIS wire can have.</p>' +
    freqNote + '</div>';
}

/* Where a wave leaving at this angle comes down, from the Army's own table -
   ATP 6-02.53, Table E-1 - by day and by night off the F2 layer. The row
   itself where the angle is one the table prints, else the rows either side;
   nothing is drawn between them, because the table is the Army's and what
   lies between its rows is not. Miles as the table prints them for an
   operator in miles; kilometers otherwise. The table is handed over with
   the page (manuals.py), so this follows the height as it is typed. */
function takeoffTableNote(deg) {
  const t = (window.MANUAL_TABLES || {}).takeoff_distance;
  if (!t || !(deg >= 0 && deg <= 90)) return '';
  const near = Math.round(deg);
  const exact = t.rows.find(r => r.deg === near);
  const below = t.rows.filter(r => r.deg <= deg).pop();
  const above = t.rows.find(r => r.deg >= deg);
  const rows = exact ? [exact] : (below === above ? [below] : [below, above]);
  const mi = unitSystem().short === 'mi';
  const far = (km, miles) => mi ? miles.toLocaleString() + ' mi' : km.toLocaleString() + ' km';
  const say = r => 'at ' + r.deg + '&deg; about <b>' + far(r.day_km, r.day_mi) + '</b> by day and <b>' +
    far(r.night_km, r.night_mi) + '</b> by night';
  const c = t.cite;
  const where = escapeHTML(c.book + ', ' + c.table.split('.')[0] + ', p. ' + c.page);
  return " <span class='manual-note'>The Army's table of where a wave comes down off the F2 layer puts it " +
    (rows.length === 1 ? say(rows[0]) : say(rows[0]) + ', and ' + say(rows[1])) +
    ' (' + (c.link ? '<a href="' + escapeHTML(c.link) + '">' + where + '</a>' : where) + ').</span>';
}

/* The manuals' plans for this antenna (manuals.py): each folded shut under
   its title so the advice stays readable, and open, the manual's figure, its
   own words quoted, any slip in them said beside them, and the page - which
   opens the book there when it is on this unit's shelf. */
function plansHTML(plans) {
  if (!plans || !plans.length) return '';
  const cite = (book, page, link) => {
    const words = escapeHTML(book + ', p. ' + page);
    return link ? '<a href="' + escapeHTML(link) + '">' + words + '</a>' : words;
  };
  return '<div class="panel-title mt">From the manuals on the shelf</div>' +
    plans.map(p =>
      '<details class="manual-plan"><summary><b>' + escapeHTML(p.title) + '</b> ' +
        '<span class="tiny muted">' + escapeHTML(p.book) + ', p. ' + escapeHTML(String(p.page)) + '</span></summary>' +
        (p.figures || []).map(f =>
          '<figure class="manual-fig"><img src="' + escapeHTML(f.src) + '" alt="' + escapeHTML(f.name) + '" loading="lazy">' +
          '<figcaption class="tiny muted">' + escapeHTML(f.name) + ' &middot; ' + cite(p.book, f.page, f.link) + '</figcaption></figure>').join('') +
        (p.words || []).map(w => '<blockquote class="small">' + escapeHTML(w) + '</blockquote>').join('') +
        (p.table
          ? '<table class="manual-table small"><caption class="tiny muted">' + escapeHTML(p.table.name) + ' &middot; ' +
              cite(p.book, p.table.page, p.table.link) + '</caption><tr>' +
              p.table.columns.map(c => '<th>' + escapeHTML(c) + '</th>').join('') + '</tr>' +
              p.table.rows.map(r => '<tr>' + r.map(c => '<td class="mono">' + escapeHTML(c) + '</td>').join('') + '</tr>').join('') +
              '</table>' + (p.table.footnote ? '<p class="tiny muted">' + escapeHTML(p.table.footnote) + '</p>' : '')
          : '') +
        (p.aside
          ? '<blockquote class="small">' + escapeHTML(p.aside.words) + ' <span class="tiny muted">(' +
              cite(p.book, p.aside.page, p.aside.link) + ')</span></blockquote>'
          : '') +
        (p.slips || []).map(s => '<p class="small"><b>As printed:</b> ' + escapeHTML(s) + '</p>').join('') +
        (p.elsewhere
          ? '<p class="tiny muted">' + escapeHTML(p.elsewhere) +
              (p.elsewhere_link ? ' <a href="' + escapeHTML(p.elsewhere_link) + '">Open the page</a>' : '') + '</p>'
          : '') +
        '<p class="tiny muted">Quoted from ' + escapeHTML(p.book_title) + ', ' + escapeHTML(p.edition) + ' &middot; ' +
          cite(p.book, p.page, p.link) + '</p>' +
      '</details>').join('');
}

/* Whether the antenna in the selector was ELMER's suggestion or somebody's
   own choice. A suggestion follows the questions above it - change what you
   have to work with and the suggestion changes; a choice is a fact about
   somebody's plans and is left alone, the way a typed height is. */
let anTypeByHand = false;

function anSiteValue() {
  const v = (document.getElementById('an-site') || {}).value || '';
  return v === 'textbook' ? '' : v;      // "nothing in particular" imposes nothing
}
/* Which floor a flat's balcony is on, or how many floors a roof is on top
   of - asked only for those two, sent only then. */
function anFloorValue() {
  if (anSiteValue() !== 'apartment' && anSiteValue() !== 'rooftop') return '';
  const n = parseInt((document.getElementById('an-floor') || {}).value, 10);
  return n > 0 ? String(n) : '';
}
function paintFloorField() {
  const f = document.getElementById('an-floor-field');
  const site = anSiteValue();
  if (f) f.hidden = site !== 'apartment' && site !== 'rooftop';
  const label = document.getElementById('an-floor-label');
  if (label) label.textContent = site === 'rooftop' ? 'How many floors is the building?' : 'Which floor is the balcony on?';
}

/* The questions have been answered enough to suggest from: what you have to
   work with is the one that matters, because it is the one that rules
   antennas out. "Nothing in particular" is an answer too. */
function anReadyToSuggest() {
  return !!(document.getElementById('an-site') || {}).value;
}

function suggestIfWanted() {
  if (anTypeByHand || !anReadyToSuggest()) return;
  antennaAdvice(num('an-f'), document.getElementById('an-use').value, '');
  const note = document.getElementById('an-type-note');
  if (note) {
    note.hidden = false;
    note.textContent = 'ELMER\u2019s suggestion for what you told it. Change it if you have something else in mind.';
  }
}

function calcAnt() {
  const type = document.getElementById('an-type').value;
  const f = num('an-f');
  if (!type) {
    // Nothing chosen and nothing suggested yet: say what to do, rather than
    // computing a dipole nobody asked about.
    out('an-out', anReadyToSuggest()
      ? 'Working out what suits that\u2026'
      : 'Start with what you have to work with. ELMER will suggest an antenna from that, and the numbers follow. Or pick one from the list.');
    ['an-pattern', 'an-pattern-words', 'an-plan', 'an-reach'].forEach(id => {
      const el = document.getElementById(id); if (el) el.innerHTML = '';
    });
    return;
  }
  // Remembered per band, so the hop simulator's chip for this band opens
  // on the frequency you actually built for rather than a calling frequency.
  if (f > 0 && typeof bandKeyOf === 'function') {
    const key = bandKeyOf(f);
    if (key) remember('lab.antenna.' + key, f);
  }
  /* The velocity factor is now mostly the conductor's business: a fat element
     resonates shorter than a thin one. The manual picker stays for anybody
     who has measured their own, and whichever moved last wins. */
  const k = COND.k || num('an-k');
  if (!(f > 0)) { out('an-out', 'Enter a frequency.'); return; }
  const lamFt = LAMBDA_FT(f);
  let rows = {}, gain = 0, z = null, notes = [], shape = 'wire';
  let gainRef = FREE_SPACE;

  if (type === 'yagi') {
    shape = 'yagi';
    const n = Math.round(num('an-el')), sp = num('an-sp');
    document.getElementById('an-el-v').textContent = n + ' elements';
    document.getElementById('an-sp-v').textContent = sp.toFixed(2) + ' wavelengths';
    rows['Reflector'] = 0.495 * lamFt * k / 0.95;
    rows['Driven element'] = 0.473 * lamFt * k / 0.95;
    for (let d = 1; d <= n - 2; d++) {
      rows['Director ' + d] = (0.44 - 0.008 * (d - 1)) * lamFt * k / 0.95;
    }
    rows['Element spacing'] = sp * lamFt;
    rows['Boom length'] = (n - 1) * sp * lamFt;
    gain = yagiGain(n, sp);
    z = 22;
    const boomLam = (n - 1) * sp;
    const gLin = Math.pow(10, (gain + 2.15) / 10);
    notes.push('Estimated gain <b>' + gain.toFixed(1) + ' dBd</b> (' +
      (gain + 2.15).toFixed(1) + ' dBi) in <b>free space</b>, beamwidth roughly <b>' +
      Math.round(Math.sqrt(41253 / (1.1 * gLin))) + '&deg;</b>. ' +
      'Worth about &plusmn;1&nbsp;dB: a real antenna depends on its own design.');
    notes.push('That comes from the <b>' + boomLam.toFixed(2) +
      '&nbsp;wavelength boom</b>, not the element count. Boom length is what ' +
      'sets a Yagi\'s gain &mdash; doubling it is worth roughly 2.2&nbsp;dB, ' +
      'while another element on the same boom is worth very little.');
    const penalty = spacingPenalty(sp);
    if (penalty > 0.15) {
      notes.push('At ' + sp.toFixed(2) + '&nbsp;wavelength spacing this design is ' +
        'charged <b>' + penalty.toFixed(1) + '&nbsp;dB</b> against an optimised one. ' +
        (sp < SPACING_GOOD[0]
          ? 'Elements this close shadow each other, and adding more does not help.'
          : 'Spread this far the aperture has holes in it and the sidelobes grow.') +
        ' Good designs sit between ' + SPACING_GOOD[0] + ' and ' + SPACING_GOOD[1] +
        '&nbsp;wavelengths.');
    }
    notes.push('A Yagi pulls the driven element impedance down to around ' + z +
      '&nbsp;&Omega;, so it needs a gamma, hairpin or beta match to reach 50&nbsp;&Omega;.');
    notes.push(feedNote('yagi', 0));
  } else if (isWhip(type)) {
    shape = 'vert';
    gainRef = 'over the vehicle body';
    const hFt = num('an-wh'), loss = num('an-loss'), hat = num('an-hat');
    if (!(hFt > 0)) { out('an-out', 'Enter a whip height.'); return; }
    const ratio = (hFt * hat) / lamFt;                 // effective electrical height
    const Rr = 395 * ratio * ratio;                    // short monopole
    const eff = Rr / (Rr + loss);
    const lossDb = 10 * Math.log10(eff);
    const Za = 300;                                    // typical thin whip
    const theta = 2 * Math.PI * (hFt / lamFt);
    const Xc = Za / Math.tan(Math.min(theta, Math.PI / 2 - 1e-3));
    const L = Xc / (2 * Math.PI * f * 1e6) * 1e6;      // microhenries
    rows['Physical height'] = hFt;
    rows['Height in wavelengths'] = null;
    gain = lossDb;
    notes.push('Radiation resistance <b>' + Rr.toFixed(1) + '&nbsp;&Omega;</b> against ' +
      loss + '&nbsp;&Omega; of ground and coil loss, so efficiency is <b>' +
      (eff * 100).toFixed(1) + '%</b> &mdash; a loss of <b>' + Math.abs(lossDb).toFixed(1) +
      '&nbsp;dB</b> before the signal ever leaves.');
    notes.push('Resonating it needs roughly <b>' + L.toFixed(1) + '&nbsp;&micro;H</b> of ' +
      'loading. A coil at the center or top of the whip works better than one at the ' +
      'base, because it sits where the current still is.' +
      (type === 'screwdriver'
        ? ' On a screwdriver that is the coil the motor winds in and out: it finds this ' +
          'value for you on every band, and the efficiency above is what it finds it at.'
        : ''));
    if (hat > 1) notes.push('The capacitance hat raises the effective height, which is why ' +
      'it buys efficiency for no extra length &mdash; it is the cheapest improvement here.');
    notes.push('This is why mobile HF is hard: at ' + f.toFixed(3) + '&nbsp;MHz the whip is only ' +
      (ratio * 100).toFixed(1) + '% of a wavelength tall.');
  } else if (type === 'whipdipole') {
    /* Two loaded whips end to end. Each is the short monopole above; the
       pair is a short dipole, so its radiation resistance is twice one
       whip's - and the ground path that eats a mobile whip's power is not
       in this circuit at all. What is left in series with it is the two
       coils, which is what the loss figure is read as here. */
    shape = 'wire';
    gainRef = 'against a half-wave dipole at the same height';
    const wFt = num('an-wh'), loss = num('an-loss'), hat = num('an-hat');
    if (!(wFt > 0)) { out('an-out', 'Enter the length of one whip.'); return; }
    const ratio = (wFt * hat) / lamFt;
    const Rr = 2 * 395 * ratio * ratio;               // short dipole = 2 x monopole
    const eff = Rr / (Rr + loss);
    const lossDb = 10 * Math.log10(eff);
    const Za = 300;
    const theta = 2 * Math.PI * (wFt / lamFt);
    const Xc = Za / Math.tan(Math.min(theta, Math.PI / 2 - 1e-3));
    const L = Xc / (2 * Math.PI * f * 1e6) * 1e6;      // microhenries, per whip
    rows['Each whip'] = wFt;
    rows['Tip to tip, mount included'] = 2 * wFt + 0.5;
    gain = lossDb;
    z = Math.round(Rr + loss);
    notes.push('Radiation resistance <b>' + Rr.toFixed(1) + '&nbsp;&Omega;</b> for the pair, ' +
      'against ' + loss + '&nbsp;&Omega; of coil loss in the two whips together and <b>no ' +
      'ground loss at all</b> &mdash; that is what the second whip buys. Efficiency <b>' +
      (eff * 100).toFixed(0) + '%</b>, a loss of <b>' + Math.abs(lossDb).toFixed(1) +
      '&nbsp;dB</b> against a full-size dipole hung at the same height. Each whip carries ' +
      'about <b>' + L.toFixed(1) + '&nbsp;&micro;H</b> of loading, which is why one is ' +
      'bought per band rather than cut.');
    /* The uncomfortable arithmetic, said plainly: the feedpoint is the
       radiation resistance plus the loss, so the closer the pair comes to
       50 ohms without a transformer, the more of that 50 is heater. */
    notes.push('<b>Why it matches so easily.</b> The feedpoint is ' + Rr.toFixed(1) + ' + ' +
      loss + ' = <b>' + z + '&nbsp;&Omega;</b>, and every ohm of that above ' + Rr.toFixed(1) +
      ' is loss. A pair that sits near 1:1 on 50&nbsp;&Omega; coax with no matching is ' +
      'telling you the loss is most of the feedpoint; a low SWR here is a symptom, not a ' +
      'result. Lossier coils match better and radiate less, which is the same lesson the ' +
      'single whip teaches.');
    /* Measured, not modelled: the figures the formula above should be read
       beside. A model that omits the ground under a low horizontal antenna
       comes out kinder than the air did. */
    notes.push('<b>Measured.</b> Virginia RACES (Cuccio NB3O and Harris KE4SKY, 2001-02) ' +
      'put a pair at 20&nbsp;ft beside full-size dipoles: on 40&nbsp;m about ' +
      '<b>10&nbsp;dB</b> down, on 75&nbsp;m about <b>18&nbsp;dB</b>, and on 20&nbsp;m only ' +
      'about <b>6&nbsp;dB</b> below a G5RV &mdash; and worked European Russia from a condo ' +
      'and Puerto Rico from a car park with it. Where the figure above is kinder than ' +
      'theirs, the difference is the ground under a low wire, which the formula leaves out. ' +
      'Their 2:1 SWR bandwidths: about <b>100&nbsp;kHz on 20&nbsp;m, 40 on 40&nbsp;m, 20 on ' +
      '75&nbsp;m</b>; a tuner in the rig roughly doubles each without much loss.');
    if (f < 10) notes.push('Horizontal and this low on ' + (f < 5 ? '75' : '40') + '&nbsp;m ' +
      'it fires nearly straight up: an NVIS antenna for your own region, which is the ' +
      'shape emergency traffic usually wants. Height above 20&nbsp;ft is where the low ' +
      'bands improve most.');
    notes.push('<b>Keep the mast out of it.</b> RF flows down a metal mast through the ' +
      'grounded side of the mount and unbalances the pair &mdash; more on 20&nbsp;m and up ' +
      'than on 40 and 75, where a 10-20&nbsp;ft mast is a short capacitive stub. A ' +
      'fibreglass or PVC top section and a 1:1 current balun cure it. Choke the coax as ' +
      'well: half a dozen turns a foot across at the mount, or four or five Fair-Rite ' +
      '2643102002 cores over it (about 350&nbsp;&Omega; on 75&nbsp;m) &mdash; without that ' +
      'the feedline joins the antenna, the tuning moves with its length, and RF in the mic ' +
      'preamp shows up as distorted audio.');
    notes.push('Band changes are a whip swap: 3/8-24 quick-disconnects, whips color-coded by ' +
      'band. Two bands on one coax: bolt two dipole mounts together, link the center posts ' +
      'with #12 wire, feed the lower-band mount. The stinger tips are the high-voltage ends ' +
      'and at tripod height they are where people walk &mdash; keep bystanders off them.');
    /* The fan-dipole step, and the reason the heading slider matters more
       here than it looks: four pairs at 45 degrees each point their own way,
       and the one set here is the pair for this band. */
    notes.push('<b>Four pairs on one hub.</b> The Octopus (N1GY, QST December 2007; built and ' +
      'documented by KE0CP) is a pair each for 40, 20, 15 and 10&nbsp;m at 45&deg; round a ' +
      'stacked pair of outdoor junction boxes, one coax &mdash; center to the four adjacent ' +
      'hot elements, shield to the four grounded ones. No switching: only the resonant pair ' +
      'radiates and the others sit in its near field doing little. Fifteen feet across, one ' +
      'or two S-units of directivity, turned by a TV rotator; 49 countries from 18-20&nbsp;ft. ' +
      'The heading set here is <b>this band\'s pair</b>; the other three lie 45&deg;, 90&deg; ' +
      'and 135&deg; round from it, so mark one whip as the pointer and color the rotator dial ' +
      'by band.');
  } else if (isLongWire(type)) {
    /* The V and the rhombic: legs of the operator's length at the height
       they are strung, laid at the angle the legs' length in wavelengths
       on this band wants. The pattern and the gain come back from the
       server, worked out leg by leg (patterns.py). */
    shape = 'lw';
    const legFt = Math.max(20, num('an-len') || TW_DEFAULTS[type].len);
    const hFt = Math.max(1, num('an-h') || TW_DEFAULTS[type].mast);
    const legWl = legFt / lamFt;
    const half = type === 'vbeam' ? vApexDeg(legWl) / 2 : rhombicHalfDeg(legWl);
    const rad = half * Math.PI / 180;
    const legs = type === 'vbeam' ? 2 : 4;
    rows['Each leg'] = legFt;
    rows['Wire in all'] = legFt * legs;
    rows[type === 'vbeam' ? 'Apex to the open end' : 'Feed corner to resistor'] =
      legFt * Math.cos(rad) * (type === 'vbeam' ? 1 : 2);
    rows['Across, at the widest'] = 2 * legFt * Math.sin(rad);
    rows['Height of the wires'] = hFt;
    gain = null;
    z = 600;
    gainRef = OVER_GROUND;
    const t = (window.MANUAL_TABLES || {}).v_apex;
    if (type === 'vbeam') {
      const where = t ? escapeHTML(t.cite.book + ', ' + t.cite.table.split('.')[0] + ', p. ' + t.cite.page) : 'ATP 6-02.53, Table E-3, p. 91';
      notes.push('<b>The angle.</b> ' + legFt.toFixed(0) + '&nbsp;ft is <b>' + legWl.toFixed(1) +
        ' wavelengths</b> of leg here, and the Army\'s table of the V\'s angle by leg length gives ' +
        '<b>' + (2 * half).toFixed(0) + '&deg;</b> between the legs' +
        ((t ? t.rows.map(r => r[0]) : [1, 2, 3, 4, 6, 8, 10]).some(r => Math.abs(legWl - r) < 0.05)
          ? '' : ' &mdash; taken in a straight line between its rows') + ' (' +
        (t && t.cite.link ? '<a href="' + escapeHTML(t.cite.link) + '">' + where + '</a>' : where) + '). ' +
        'On another band the legs are a different number of wavelengths and the best angle moves; ' +
        'for several bands the ATP says to lay it midway between the extremes.');
      notes.push('<b>Which way.</b> It fires both ways along the line that halves the V, out past the ' +
        'open end and back past the apex, and is weakest across it. 300&nbsp;&Omega; resistors from the far ' +
        'end of each leg make it one way, away from the apex (ATP 6-02.53, E-33), for about half the power.');
      notes.push('<b>Feeding it.</b> Not resonant, and several hundred ohms at the apex: open-wire or ' +
        'ladder line to a tuner. Coax straight to the apex would radiate from its outside.');
    } else {
      notes.push('<b>The angle.</b> ' + legFt.toFixed(0) + '&nbsp;ft is <b>' + legWl.toFixed(1) +
        ' wavelengths</b> of leg here, so each leg is laid <b>' + half.toFixed(0) + '&deg;</b> off the long ' +
        'axis &mdash; ' + (2 * half).toFixed(0) + '&deg; between the legs at the feed and resistor corners &mdash; ' +
        'where each leg\'s own lobe points down the axis at a 15&deg; wave angle. A travelling wave on a wire ' +
        'L wavelengths long throws its lobe at the angle whose cosine is 1&nbsp;&minus;&nbsp;0.371/L.');
      notes.push('<b>Which way.</b> It fires one way along its long axis, toward the resistor, with very ' +
        'little behind it. At the far corner a non-inductive resistor matched to the antenna &mdash; ' +
        'several hundred ohms &mdash; takes about half the power, and in return it has no resonance and ' +
        'one feedline covers every band it is long enough for.');
    }
    notes.push('<span class="tiny">The pattern is worked out as currents on straight wires over average ground ' +
      (type === 'vbeam' ? '&mdash; the standing wave on each open leg as its outgoing wave and the wave ' +
        'reflected from its end' : 'with half the power left in the resistor') +
      ': the shape and the trend, not a measurement.</span>');
  } else if (isTw(type)) {
    shape = 'tw';
    const lenFt = Math.max(20, num('an-len') || TW_DEFAULTS[type].len);
    const endsFt = twEnds();
    const mastFt = Math.max(endsFt + 1, num('an-h') || TW_DEFAULTS[type].mast);
    const legs = type === 'tefv' ? 2 : 1;
    const legFt = lenFt / legs;
    const rise = Math.min(mastFt - endsFt, legFt * 0.999);
    const run = Math.sqrt(Math.max(0, legFt * legFt - rise * rise));
    if (legs === 2) rows['Each leg, post to mast top'] = legFt;
    rows['Wire, end to end'] = lenFt;
    rows['Ground covered, feed to resistor'] = run * legs;
    rows[legs === 2 ? 'Mast' : 'Support'] = mastFt;
    rows[legs === 2 ? 'Ends tied off at' : 'Low end tied off at'] = endsFt;
    gain = null;
    z = 600;
    gainRef = OVER_GROUND;
    const wl = lenFt / lamFt;
    notes.push('<b>Not cut to the band.</b> A resistor at the far end takes ' +
      'whatever the wire has not radiated, so nothing comes back, there is no ' +
      'resonance and no length to trim: ' + lenFt.toFixed(0) + '&nbsp;ft is <b>' +
      wl.toFixed(1) + ' wavelengths</b> here, and the same wire is ' +
      (lenFt / LAMBDA_FT(3.6)).toFixed(1) + ' on 80&nbsp;m and ' +
      (lenFt / LAMBDA_FT(28.4)).toFixed(1) + ' on 10&nbsp;m. The more ' +
      'wavelengths, the lower and narrower the lobe it fires off the ' +
      'resistor end.' + (wl < 1
        ? ' <span style="color:var(--red)"><b>Under a wavelength here</b></span> ' +
          '&mdash; the handbook\'s least; below it the lobe stands up and the ' +
          'back fills in.'
        : ''));
    notes.push('<b>Feeding it.</b> The wire looks like about 600&nbsp;&Omega; ' +
      'at the feed on every band. Take it to coax through a <b>12:1 balun</b>, ' +
      'or straight to the radio\'s coupler: one terminal to the wire, the other ' +
      'to ground. At the far end a <b>600&nbsp;&Omega; non-inductive resistor</b> ' +
      'from the wire to ground, rated for <b>half the transmitter\'s power</b> ' +
      '&mdash; the handbook sizes it that way because half is about what ' +
      'reaches it. That half is heat, and it is the price of the flat match ' +
      'and a pattern with no back. Both ends want a real ground: rods or a ' +
      'counterpoise.');
    notes.push('<b>Which way.</b> It fires toward the resistor, so the heading ' +
      'is the way from the feed to the resistor. ' + (type === 'tefv'
        ? 'Below 12&nbsp;MHz point it straight at the station; above, the ' +
          'handbook says to aim it "10 feet to either side", which can only ' +
          'mean degrees &mdash; a long wire\'s lobe splits either side of its ' +
          'axis as the band goes up, and the plan view below shows the split.'
        : 'The handbook puts the low end toward the station. Its sentence on ' +
          'the feed says "low end" for both the terminated and the plain wire; ' +
          'a terminated wire fires toward its resistor, so the resistor is at ' +
          'the low end and the feed at the top of the support, and that is ' +
          'what is drawn and modeled here.'));
    notes.push('<span class="tiny">From USMC MCRP 3-40.3C, <i>Antenna ' +
      'Handbook</i> (1999), ' + (type === 'tefv' ? 'pp. 4-37 to 4-39 and 6-14' :
      'pp. 4-33 to 4-36') + '. The pattern is worked out as a travelling ' +
      'wave on straight wires over average ground, with half the power ' +
      'left in the resistor: the shape and the trend, not a measurement.</span>');
  } else {
    const spec = ANTENNAS[type];
    shape = spec.shape;
    rows = spec.build(f);
    /* The build formulas embed 0.95 - the wire case. Anything fatter comes
       out shorter, and by enough to matter at VHF: a 2 m dipole in half-inch
       copper is the better part of an inch short of the wire figure. */
    /* A beam's dimensions are its designer's, published for the wire they
       name; they are shown as published, not rescaled. */
    /* A duck's lengths are what one is, not what to cut, and are not either. */
    if (!isBeam(type) && Math.abs(k - 0.95) > 0.0005) {
      Object.keys(rows).forEach(key => {
        if (type !== 'duck' && !/gap|Feed tap/i.test(key)) rows[key] = rows[key] * k / 0.95;
      });
    }
    gain = spec.gain;
    z = spec.z;
    if (type === 'hexbeam') gain = hexBand(f).dbd;
    if (isBeam(type)) beamNotes(type, f, notes);
    if (type === 'phased2') notes.push('<b>Just under 3&nbsp;dB over one vertical</b> (DF6QV), a cardioid aimed by which element is delayed 90&deg;. Equal currents in the two are the design: W7EL\'s current-forcing quarter-wave lines, not equal lengths of coax.');
    if (type === 'foursquare') notes.push('<b>About 4&nbsp;dB over one vertical</b>, a lobe about 92&deg; wide and more than 20&nbsp;dB front to back over 120&deg; (Comtek\'s ACB-4 manual), switched to four headings across the diagonals.');
    if (type === 'deltaloop') notes.push('<b>About 3.3&nbsp;dBi in free space</b> (Cebik, 40&nbsp;m), fed a quarter of the way round from the apex for vertical polarisation; about 115&nbsp;&Omega; there, so a quarter wave of 75&nbsp;&Omega; coax to bring it near 50. It fires through the triangle, both ways.');
    if (type === 'collinear') notes.push('<b>About 3&nbsp;dB over a quarter-wave ground plane</b> (Cebik: 3.25&nbsp;dB on 6&nbsp;m, 2.6 to 2.9 on 70&nbsp;cm), all round: the gain is the pattern flattened toward the horizon, not aimed.');
    if (type === 'groundplane') z = radialZ(antAngle());
    if (type === 'duck') duckNotes(f, notes);
    gainRef = spec.ref || FREE_SPACE;
    if (type === 'efhw') {
      notes.push('The end of a half wave is a high-voltage, high-impedance ' +
        'point &mdash; around ' + z + '&nbsp;&Omega; &mdash; so it needs a 49:1 ' +
        'transformer, not a direct coax feed.');
      /* Two different jobs, two different words, and they are not
         interchangeable however often the catalogue treats them as though
         they were. */
      notes.push('<b>Unun, not balun.</b> A <b>bal</b>un converts <b>bal</b>anced ' +
        'to <b>un</b>balanced &mdash; a dipole is balanced, coax is not, so a ' +
        'dipole wants one. An end-fed is a single wire worked against a ' +
        'counterpoise: unbalanced on both sides, so what transforms the ' +
        'impedance is an <b>un</b>balanced-to-<b>un</b>balanced transformer, an ' +
        '<b>unun</b>. It is wound as an autotransformer &mdash; one winding with ' +
        'a tap, the coax braid and the counterpoise sharing the common end &mdash; ' +
        'which is what an unun is. Plenty of them are sold as "49:1 balun"; the ' +
        'part is fine, the label is wrong.');
      notes.push('<b>On ladder line it is a different animal.</b> Balanced line ' +
        'into an unbalanced antenna is a crossing, and a crossing is what a ' +
        'balun is for &mdash; so yes, in principle. But what you have actually ' +
        'built is the <b>end-fed Zepp</b>: a half wave fed at the end through a ' +
        'quarter wave of open-wire line, which transforms that high impedance ' +
        'down for the tuner. It is a genuine antenna with a century of use ' +
        'behind it, and a known flaw. Only one conductor of the feeder attaches ' +
        'to the wire and the other attaches to nothing, so the two currents can ' +
        'never balance and the feeder radiates &mdash; which is the Zepp\'s ' +
        'reputation and is inherent to the topology rather than something a ' +
        'balun at the antenna end cures. Feed it with a balanced tuner, keep the ' +
        'feeder length deliberate, and expect some feeder radiation. If you want ' +
        'the wire on ladder line without that, feed it in the middle and build a ' +
        'doublet instead.');
      notes.push('That is not the end of it, and this is where end-feds get a ' +
        'bad name. The unun matches the impedance but does nothing about ' +
        'common-mode current, so give it a counterpoise and put a <b>choke</b> ' +
        '&mdash; a 1:1 current balun, which really is a balun &mdash; on the coax ' +
        'below it. Without one the braid becomes the counterpoise: the feedline ' +
        'radiates, the pattern goes where it likes, the SWR moves when you touch ' +
        'the rig, and the noise floor comes up. Most end-fed disappointment is ' +
        'this and not the antenna.');
        /* The commonest real deployment of this antenna, and the one the Lab
           said nothing about: the slope slider is on screen for an end-fed and
           its value went nowhere.

           A sloping dipole's problem is balance. An end-fed has no balance to
           lose - it is unbalanced on both sides by construction - so what the
           slope changes is where the return current has to live, and the
           answer is: on the ground, right under the transformer. */
        if (antAngle() > 0) {
          notes.push('<b>Sloping it is the normal arrangement, not a ' +
            'compromise.</b> Transformer low, wire rising to a branch or a mast. ' +
            'Three things follow and all three are wanted. The high-voltage end ' +
            'finishes at the top, which is where it belongs and out of reach. The ' +
            'slope fills in the low angles a flat wire at this height throws ' +
            'away, which is how the same piece of wire stops being a regional ' +
            'antenna and starts being a DX one. And the feedpoint is now down on ' +
            'the ground &mdash; which is exactly where the return current is, so ' +
            'the counterpoise and the choke buy more here than another ten feet ' +
            'of height would. Tune it against the ground rather than trying to ' +
            'get clear of it: you are working against it either way, and the ' +
            'only question is whether you meant to.');
        }
    }
    // feedNote returns nothing for an end-fed - it has the longer
    // note above, and the slope paragraph now sits in there with it.
    const feeding = feedNote(type, (type === 'dipole') ? antAngle() : 0);
    if (feeding) notes.push(feeding);
    if (COND && COND.note) {
      notes.push('<b>' + escapeHTML(COND.label) + '.</b> ' +
        escapeHTML(COND.note) +
        (Math.abs(COND.band_scale - 1) > 0.03
          ? ' At this frequency that is <b>' + COND.band_scale.toFixed(2) +
            '&times;</b> the 2:1 bandwidth of #14 wire, and the element wants ' +
            'cutting to <b>' + COND.k.toFixed(3) + '</b> of a half wavelength ' +
            'rather than 0.95 &mdash; fatter resonates shorter.'
          : '') +
        /* A jacket loads the wire, and the cut follows the AUXFOG's table
           of bare and insulated #14 - said, so a shorter length is not a
           surprise against a book's 468/f. */
        (COND.insulated
          ? ' Its jacket loads it, so the Lab cuts it to <b>' + COND.k.toFixed(3) +
            '</b> of a half wavelength rather than bare wire&rsquo;s 0.95.'
          : ''));
      if (COND.caution) {
        notes.push('<b>Watch out:</b> ' + escapeHTML(COND.caution));
      }
      /* How to cut it, join it and connect to it. Most of what a new
         operator learns about a material the hard way is here - the enamel
         that has to come off, the aluminium that will not solder - and it
         used to reach only the Make Contact page. */
      if (COND.work) {
        notes.push('<b>Working it:</b> ' + escapeHTML(COND.work));
      }
      /* The Library's word on it: the book, the page, and the words - a
         quotation in quotation marks, a table's rows as its rows - opened
         at the page where this unit has the book. */
      if ((COND.sources || []).length) {
        notes.push('<b>From the Library:</b> ' + COND.sources.map(s =>
          (s.kind === 'quote' ? '\u201c' + escapeHTML(s.says) + '\u201d' : escapeHTML(s.says)) +
          ' <span class="muted">&mdash; <i>' + escapeHTML(s.title) + '</i>, ' + escapeHTML(s.where) +
          (s.have ? ' &middot; <a href="/library/read/' + encodeURIComponent(s.file) + '?page=' + s.page +
                    '&back=' + encodeURIComponent('/lab#ant') + '">read it</a>' : '') + '</span>').join(' '));
      }
    }
    if (type === 'quarter' || type === 'groundplane') notes.push(
      'A quarter-wave vertical is half an antenna: the ground plane is the other half. ' +
      'Radial count matters more than radial length &mdash; 16 or more on the ground, or ' +
      'four elevated.');
    if (type === 'groundplane') {
      const dr = antAngle();
      notes.push('Radials at <b>' + dr.toFixed(0) + '&deg;</b> put the feed point near <b>' +
        radialZ(dr) + '&nbsp;&Omega;</b>. Flat radials give roughly 36&nbsp;&Omega; ' +
        '&mdash; a 1.4:1 mismatch you can live with but need not &mdash; and about ' +
        '45&deg; brings it to 50, which is the whole point of the droop. Past that ' +
        'it climbs on towards the 72&nbsp;&Omega; of a vertical dipole.' +
        (dr < 20 ? ' <b>At this angle they are barely drooped:</b> move the slider ' +
                   'and watch the figure, and the drawing, follow.' : ''));
    }
    if (type === 'fiveeighth') notes.push('A 5/8-wave radiator is not resonant, so it needs ' +
      'a base matching coil. In exchange it pushes the lobe down and gains about ' +
      '2&nbsp;dB over a quarter wave on flat ground.');
    if (type === 'loop') notes.push('A full-wave loop runs about 1&nbsp;dB ahead of a dipole ' +
      'and is quieter on receive, because it responds to the magnetic rather than the ' +
      'electric component of local noise.');
    if (type === 'invertedv') notes.push('The sloping legs shorten it by about 5% and pull ' +
      'the feed impedance down near 50&nbsp;&Omega;, which is why an inverted-V often matches ' +
      'better than a flat dipole at the same height.');
  }

  /* One readout, in one idiom: the angle, a dash, and what it buys on
     this antenna. It used to be three - "35° from horizontal", "45° down
     — about 50 Ω", "flat" - the same gesture said three ways, which is a
     learning curve for nothing. The tail belongs to the token; the shape
     is shared. */
  const angleSpec = ANGLE_FOR[type];
  const angleSaid = angleSpec ? angleSpec.says(Math.round(antAngle())) : '';
  ['an-angle-v', 'an-angle-2-v'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.textContent = angleSaid;
  });

  /* Height above ground sets the takeoff angle for anything horizontal. */
  let takeoff = null;
  if (!isWhip(type)) {
    const hFt = num('an-h');
    if (hFt > 0 && shape === 'wire') {
      // An inverted-V radiates from a current-weighted mean height below its
      // apex, so quoting the apex here would contradict the NVIS panel.
      const legFt = rows['Each leg'] || (rows['Overall length'] || lamFt / 2) / 2;
      const effFt = type === 'invertedv'
        ? hFt - V_CENTROID * legFt * Math.sin(antAngle() * Math.PI / 180)
        : hFt;
      const slopeDeg = (type === 'efhw' || type === 'dipole') ? antAngle() : 0;
      if (slopeDeg) {
        /* A sloping wire radiates from the height of its middle, not the top
           of the mast - which is the figure people quote, and the reason a
           sloper disappoints against the dipole they had imagined. */
        const wireFt = rows['Wire length'] || rows['Overall length'] || lamFt / 2;
        const drop = wireFt * Math.sin(slopeDeg * Math.PI / 180) /
                     (type === 'dipole' ? 2 : 1);
        const lowEnd = hFt - drop, midFt = hFt - drop / 2;
        /* Geometry before physics: a long wire at a steep angle from a short
           support puts its far end underground, and printing a negative height
           as though it were a result would be worse than useless. */
        const maxDeg = Math.round(Math.asin(
          Math.max(0, Math.min(1, (hFt - 8) / (wireFt / (type === 'dipole' ? 2 : 1))))
        ) * 180 / Math.PI);
        if (lowEnd < 8) {
          notes.push('<b>Set it to ' + maxDeg + '&deg; or less.</b> ' +
            'A ' + wireFt.toFixed(0) + '&nbsp;ft wire at ' + slopeDeg +
            '&deg; drops ' + drop.toFixed(0) + '&nbsp;ft, so from a ' +
            hFt.toFixed(0) + '&nbsp;ft support the far end lands at ' +
            lowEnd.toFixed(0) + '&nbsp;ft &mdash; ' +
            (lowEnd < 0 ? 'below the ground.' : 'inside head height.') +
            ' From this support the wire will take about <b>' + maxDeg +
            '&deg;</b> before the end is too low' +
            (type === 'efhw'
              ? ', and on an end-fed the low end is where you feed it and stand. ' +
                'Both ends of a half wave are voltage maxima - that is why it ' +
                'wants a 49:1 and not a coax tail - so the reachable one is a ' +
                'few hundred volts at 100 W.'
              : '.') +
            ' Raise the support, shorten the angle, or run it flatter.');
        } else {
          notes.push('<b>Slung at ' + slopeDeg + '&deg;</b> the support end is ' +
            'at ' + hFt.toFixed(0) + '&nbsp;ft and the low end at <b>' +
            lowEnd.toFixed(0) + '&nbsp;ft</b>, so it radiates from about <b>' +
            midFt.toFixed(0) + '&nbsp;ft</b> &mdash; the height of its middle, ' +
            'not of the mast. That is the figure people quote when a sloper ' +
            'disappoints against the dipole they had imagined.' +
            (type === 'efhw'
              ? ' The low end is the feed, where you are standing - waist to ' +
                'shoulder, call it 4&nbsp;ft 6. A tree is not one height, so the ' +
                'far end goes wherever you can get a line over: <b>' +
                farEndFor(wireFt, 4.5, 20).toFixed(0) + '&nbsp;ft</b> for 20&deg;, <b>' +
                farEndFor(wireFt, 4.5, 30).toFixed(0) + '&nbsp;ft</b> for 30&deg;, <b>' +
                farEndFor(wireFt, 4.5, 45).toFixed(0) + '&nbsp;ft</b> for 45&deg;. ' +
                'Both ends of a half wave are voltage maxima, so the one at your ' +
                'shoulder is live: keep it behind the operator, not across a path.'
              : ''));
        }
        notes.push('Tilting mixes vertical polarisation into what was a ' +
          'horizontal antenna, and the vertical part does not null along the ' +
          'horizon the way the horizontal part does. That is where the ' +
          'low-angle radiation below comes from, and it is the whole of the ' +
          'sloper\'s case. <b>Believe about half of it:</b> the plot assumes ' +
          'perfect ground, and over ordinary soil the vertical component gives ' +
          'up several decibels at exactly the low angles it is being credited ' +
          'with. Over salt water it delivers what the drawing shows; over dry ' +
          'sand it does not.');
        notes.push('It also favors the downhill direction by a few decibels, ' +
          'which is real but small &mdash; and it is not drawn below, because ' +
          'putting a number on it needs the wire modelled over your actual ' +
          'soil rather than a rule of thumb.');
      }
      const hLam = effFt / lamFt;
      takeoff = Math.min(90, Math.asin(Math.min(1, 1 / (4 * hLam))) * 180 / Math.PI);
      if (!slopeDeg) notes.push('At <b>' + hFt.toFixed(0) + '&nbsp;ft</b>' +
        (type === 'invertedv'
          ? ' at the apex &mdash; an effective <b>' + effFt.toFixed(1) + '&nbsp;ft</b> &mdash;'
          : '') +
        ' that is <b>' + hLam.toFixed(2) +
        ' wavelengths</b> up, putting the main lobe near <b>' + takeoff.toFixed(0) +
        '&deg;</b> elevation. ' + (takeoff > 45
          ? 'That is high-angle NVIS coverage — good for regional work, poor for DX.'
          : takeoff > 25 ? 'Reasonable for medium haul; get it higher for DX.'
          : 'A useful low angle for DX.') + takeoffTableNote(takeoff));
    }
  }

  const dims = Object.entries(rows).filter(([, v]) => v !== null).map(([label, ft]) =>
    '<tr><td>' + label + '</td><td class="mono">' + ft.toFixed(2) + ' ft</td>' +
    '<td class="mono">' + (ft * FT_M).toFixed(3) + ' m</td>' +
    '<td class="mono muted">' + (ft * 12).toFixed(1) + ' in</td></tr>').join('');

  const wantNvis = document.getElementById('an-nvis');
  const nvis = (wantNvis && wantNvis.checked && NVIS_TYPES.indexOf(type) >= 0)
    ? nvisBlock(type, f, lamFt, num('an-h'),
                (rows['Each leg'] || rows['Overall length'] / 2 ||
                 rows['Wire length'] / 2 || lamFt / 4))
    : '';

  out('an-out', nvis +
    '<table class="data" style="max-width:520px"><thead><tr><th>Dimension</th>' +
      '<th>feet</th><th>meters</th><th>inches</th></tr></thead><tbody>' + dims +
    '</tbody></table>' +
    derivation(type, f, k, rows) +
    '<div class="row mt" style="gap:1rem">' +
      '<span>Wavelength <b>' + lamFt.toFixed(2) + ' ft</b></span>' +
      (z ? '<span>Feed impedance &asymp; <b>' + z + ' &Omega;</b></span>' : '') +
      (type === 'duck'
        ? '<span>Gain <b>about &minus;3&nbsp;dB</b> <span class="tiny muted">(a stubby about ' +
          '&minus;8, ' + escapeHTML(gainRef) + ')</span></span>'
        : gain === null || gain === undefined
        ? '<span>Gain <b id="an-tw-gain">with the pattern below</b></span>'
        : '<span>Gain <b>' + (gain >= 0 ? '+' : '') + gain.toFixed(1) + ' dBd</b> ' +
          '<span class="tiny muted">(' + (gain + 2.15).toFixed(1) + ' dBi, ' +
          escapeHTML(gainRef) + ')</span></span>') +
    '</div>' +
    '<div class="small muted" style="margin-top:.6rem">' +
      notes.map(n => '<p>' + n + '</p>').join('') +
      (type === 'duck'
        ? '<p><b>What this figure is.</b> A measurement, not a model: Julian Moss G4ILO\'s, at ' +
          '145&nbsp;MHz, of the power each antenna put out from the same radio, read on a ' +
          'meter a couple of meters away (&ldquo;2m HT antenna shootout&rdquo;, 2011). One radio and one meter: the size of the gap is the finding, ' +
          'not the tenth of a decibel, and how the radio is held moves it too.</p>'
        : '<p><b>What this figure is.</b> An estimate against a half-wave dipole, ' +
      escapeHTML(gainRef) + ' &mdash; not a measurement, and worth about ' +
      '&plusmn;1&nbsp;dB. Your own installation decides the rest: over real ' +
      'ground a horizontal antenna gains as much as 6&nbsp;dB at the peak of ' +
      'its lobe, most of it once it is half a wavelength up, and height ' +
      'lowers the takeoff angle, which usually matters more for distance than ' +
      'the peak figure does. A gain number quoted without saying what it was ' +
      'measured against, and where, is worth nothing at all.</p>') +
      '</div>');

  const heightFt = isWhip(type) ? null : num('an-h');
  const legFt = rows['Each leg'] || (rows['Overall length'] || 0) / 2 ||
                rows['Radiator'] || 0;
  const slope = (type === 'efhw' || type === 'dipole') ? antAngle() : 0;
  const slopeWire = rows['Wire length'] || rows['Overall length'] || 0;
  const slopeDrop = slopeWire * Math.sin(slope * Math.PI / 180) /
                    (type === 'dipole' ? 2 : 1);
  /* An inverted-V does not radiate from its apex, and the ground reflection
     that sets the takeoff angle is interfering with a wire whose current is
     spread down two sloping legs. The pattern follows the current-weighted
     mean height, which is V_CENTROID of the way out along each leg - the
     same number the NVIS panel below has always shown and the same one
     antenna_advice.py picks an NVIS apex with.

     The pattern plot used to be handed the apex, so an inverted-V drew the
     identical elevation lobe to a flat dipole at the same height, and the
     droop slider moved the drawing of the antenna and the NVIS figures
     while the radiation pattern sat still. At a thirty-five degree droop
     that flattered the antenna by about seven degrees of takeoff angle on
     the heights people actually hang wire at, always in the direction of
     making it look better for distance than it is. */
  const vDrop = type === 'invertedv'
    ? V_CENTROID * legFt * Math.sin(antAngle() * Math.PI / 180) : 0;
  /* The current-weighted height of a sloping wire is its middle. A dipole
     hangs from its high end, so its middle is slopeDrop below the support
     (slopeDrop is half its drop, above); an end-fed's is half its drop
     below. The dipole's was taken as a quarter of its drop - eight feet
     too high for a 40 m dipole at thirty degrees. */
  const effHeight = slope ? Math.max(1, heightFt - (type === 'dipole' ? slopeDrop : slopeDrop / 2))
    : vDrop ? Math.max(1, heightFt - vDrop)
      : heightFt;
  const heading = num('an-head');
  sayHead(type, heading);
  drawPattern(type, f, heightFt, heading, slope, effHeight);

  window.LAB_ANTENNA = {
    type: type,
    z: z,                       /* so the Smith chart can start from it */
    label: (ANTENNAS[type] || {}).label || (type === 'yagi' ? 'Yagi' : 'Loaded whip'),
    gain: gain, f: f, heightFt: heightFt > 0 ? heightFt : null,
    legFt: legFt, droop: type === 'invertedv' ? antAngle() : 0,
    whipFt: (isWhip(type) || type === 'whipdipole') ? num('an-wh') : null,
    lengthFt: isTw(type) ? (num('an-len') || TW_DEFAULTS[type].len) : null,
    description: ((ANTENNAS[type] || {}).label ||
                  (type === 'yagi' ? Math.round(num('an-el')) + '-element Yagi'
                                   : 'loaded mobile whip')) +
                 (isWhip(type) ? ' on a vehicle'
                  : heightFt > 0 ? ' at ' + highFtText(heightFt) : ''),
  };
  drawAntenna(shape, rows, type);
}

function drawAntenna(shape, rows, type) {
  const svg = document.getElementById('an-svg');
  if (!svg) return;
  const W = 620, H = 250, g = 210;
  const lbl = (x, y, t, anchor) => '<text x="' + x + '" y="' + y + '" fill="#8b98a5" ' +
    'font-size="11" font-family="monospace" text-anchor="' + (anchor || 'middle') + '">' + t + '</text>';
  const ground = '<line x1="0" y1="' + g + '" x2="' + W + '" y2="' + g +
    '" stroke="#8b98a5" stroke-width="1.5"/>' +
    Array.from({length: 26}, (_, i) =>
      '<line x1="' + (i * 24) + '" y1="' + g + '" x2="' + (i * 24 - 8) + '" y2="' + (g + 8) +
      '" stroke="#2a3441"/>').join('');
  let body = '';

  if (shape === 'bowtie') {
    /* Two triangles nose to nose: the picture is the explanation, because the
       width of the element is what buys the bandwidth. */
    /* Drawn from the dimensions, not from a guess. A real bowtie is nearly as
       wide across the tips as each half is long - the apex angle is about 70
       degrees - and it was being drawn as a slender dart at a fifth of that,
       which made the picture argue against the number beside it and against
       the whole reason for building one. */
    const edge = rows['Each element, feed to tip'] || 1;
    const tipW = rows['Width across each tip'] || edge;
    const axial = Math.sqrt(Math.max(0.0001, edge * edge - (tipW / 2) * (tipW / 2)));
    const cy = 96, halfSpan = 200, gap = 9;
    const halfW = Math.min(78, halfSpan * (tipW / 2) / Math.max(0.0001, axial));
    body =
      '<polygon points="' + (W / 2 - gap) + ',' + cy + ' ' +
        (W / 2 - halfSpan) + ',' + (cy - halfW) + ' ' +
        (W / 2 - halfSpan) + ',' + (cy + halfW) +
        '" fill="rgba(255,180,84,.20)" stroke="#ffb454" stroke-width="2"/>' +
      '<polygon points="' + (W / 2 + gap) + ',' + cy + ' ' +
        (W / 2 + halfSpan) + ',' + (cy - halfW) + ' ' +
        (W / 2 + halfSpan) + ',' + (cy + halfW) +
        '" fill="rgba(255,180,84,.20)" stroke="#ffb454" stroke-width="2"/>' +
      '<line x1="' + (W / 2) + '" y1="' + cy + '" x2="' + (W / 2) + '" y2="' + g +
        '" stroke="#58a6ff" stroke-width="1.4" stroke-dasharray="4 3"/>' +
      lbl(W / 2, cy - 60, 'feed at the apexes') +
      lbl(W / 2, cy + halfW + 22, 'wide element = low Q = wide band') +
      lbl(W / 2 + 40, (cy + g) / 2, 'height', 'start');
  } else if (shape === 'tw') {
    /* To scale, both ways. It used to stretch the height to fill the box -
       six times, for an 18 ft mast over 249 ft of wire - and say so in the
       caption: a steep triangle nobody builds, apologised for underneath.
       The picture is what a newcomer believes, and the truth is the lesson:
       a wire that low is nearly along the grass for most of its run, which
       is why it fires high. So one scale, the smaller of what the run and
       the height allow, the run centred. Feed on the left, resistor on the
       right, which is also the way it fires. */
    const mast = rows['Mast'] || rows['Support'] || 40;
    const covered = rows['Ground covered, feed to resistor'] || 1;
    const room = 480, headroom = g - 45;
    const sc = Math.min(room / Math.max(1, covered), headroom / Math.max(1, mast));
    const run = covered * sc;
    const xa = W / 2 - run / 2, xb = W / 2 + run / 2;
    const yTop = g - mast * sc, post = g - twEnds() * sc;
    const res = (x, y) => '<rect x="' + (x - 5) + '" y="' + Math.min(y, g - 8) + '" width="10" height="' +
      Math.max(8, g - y) + '" fill="none" stroke="#f47067" stroke-width="2"/>';
    if (type === 'tefv') {
      const xm = (xa + xb) / 2;
      body =
        '<line x1="' + xm + '" y1="' + yTop + '" x2="' + xm + '" y2="' + g +
          '" stroke="#2a3441" stroke-width="3"/>' +
        '<polyline data-tw="1" points="' + xa + ',' + post + ' ' + xm + ',' + yTop + ' ' + xb + ',' + post +
          '" fill="none" stroke="#ffb454" stroke-width="2.5"/>' +
        '<circle cx="' + xa + '" cy="' + post + '" r="5" fill="#58a6ff"/>' + res(xb, post) +
        /* Under the ground line, level with the resistor's label: above the
           feed, the rising leg ran through it. */
        lbl(xa - 6, g + 16, '12:1, fed here', 'start') +
        lbl(xb + 6, g + 16, '600 Ω to ground', 'end') +
        lbl(xm, yTop - 8, mast.toFixed(0) + ' ft mast', 'middle');
    } else {
      body =
        '<line x1="' + xa + '" y1="' + yTop + '" x2="' + xa + '" y2="' + g +
          '" stroke="#2a3441" stroke-width="3"/>' +
        '<line data-tw="1" x1="' + xa + '" y1="' + yTop + '" x2="' + xb + '" y2="' + post +
          '" stroke="#ffb454" stroke-width="2.5"/>' +
        '<circle cx="' + xa + '" cy="' + yTop + '" r="5" fill="#58a6ff"/>' + res(xb, post) +
        lbl(xa + 10, yTop - 8, '12:1, fed at the top of ' + mast.toFixed(0) + ' ft', 'start') +
        lbl(xb + 6, g + 16, '600 Ω to ground', 'end');
    }
    body += lbl(W / 2, g + 32, 'fires this way →   ' + covered.toFixed(0) +
      ' ft of ground, feed to resistor · drawn to scale');
  } else if (shape === 'varray') {
    const cx = W / 2, cy = 110;
    if (type === 'deltaloop') {
      /* From the side: the triangle on its support, apex up. */
      const side = rows['Each side (equilateral)'] || 48, sc = Math.min(150 / (side * 0.866), 300 / side);
      const top = g - 20 - side * 0.866 * sc, hw = side * sc / 2;
      body = '<line x1="' + cx + '" y1="' + (top - 6) + '" x2="' + cx + '" y2="' + g + '" stroke="#2a3441" stroke-width="3"/>' +
        '<polygon points="' + cx + ',' + top + ' ' + (cx - hw) + ',' + (g - 20) + ' ' + (cx + hw) + ',' + (g - 20) + '" fill="none" stroke="#ffb454" stroke-width="2.5"/>' +
        '<circle cx="' + (cx + hw / 2) + '" cy="' + ((top + g - 20) / 2) + '" r="5" fill="#58a6ff"/>' +
        lbl(cx + hw / 2 + 10, (top + g - 20) / 2, 'fed a quarter of the way round', 'start') +
        lbl(cx, g + 16, 'seen from the side: it fires toward you and away from you');
    } else {
      /* From above: the verticals as dots, the one firing direction marked. */
      const s = 110;
      const dots = type === 'phased2'
        ? [[cx, cy + s / 2, 'rear, delayed 90\u00b0'], [cx, cy - s / 2, 'front']]
        : [[cx - s / 2, cy - s / 2, ''], [cx + s / 2, cy - s / 2, ''], [cx - s / 2, cy + s / 2, ''], [cx + s / 2, cy + s / 2, '']];
      body = dots.map(d => '<circle cx="' + d[0] + '" cy="' + d[1] + '" r="7" fill="#ffb454"/>' + (d[2] ? lbl(d[0] + 14, d[1] + 4, d[2], 'start') : '')).join('') +
        lbl(cx, g + 16, (type === 'phased2' ? 'fires toward the front element \u2191' : 'fires across a diagonal, switched to any of four') + '   seen from above');
    }
  } else if (shape === 'beam') {
    /* From above, as the beam is seen on its mast: the reflector at the back,
       the driven element in front, firing up the page. */
    const cx = W / 2, cy = 110;
    if (type === 'moxon') {
      const A = rows['A - each element, tip to tip'] || 25, E = rows['E - front to back'] || 9.6;
      const B = rows['B - driver tail'] || 4, D = rows['D - reflector tail'] || 4.9;
      const sc = Math.min(420 / A, 150 / E), hw = A * sc / 2, top = cy - E * sc / 2, bot = cy + E * sc / 2;
      body = '<polyline points="' + (cx - hw) + ',' + (top + B * sc) + ' ' + (cx - hw) + ',' + top + ' ' + (cx + hw) + ',' + top + ' ' + (cx + hw) + ',' + (top + B * sc) +
          '" fill="none" stroke="#ffb454" stroke-width="2.5"/>' +
        '<polyline points="' + (cx - hw) + ',' + (bot - D * sc) + ' ' + (cx - hw) + ',' + bot + ' ' + (cx + hw) + ',' + bot + ' ' + (cx + hw) + ',' + (bot - D * sc) +
          '" fill="none" stroke="#8b98a5" stroke-width="2.5"/>' +
        '<circle cx="' + cx + '" cy="' + top + '" r="5" fill="#58a6ff"/>' +
        lbl(cx, top - 10, 'driven element, fed here') + lbl(cx, bot + 18, 'reflector') +
        lbl(cx + hw + 8, cy + 4, 'gap C', 'start');
    } else if (type === 'hexbeam') {
      const r = 80;
      const pt = i => [cx + r * Math.cos((i * 60 - 90) * Math.PI / 180), cy + r * Math.sin((i * 60 - 90) * Math.PI / 180)];
      const spokes = [0, 1, 2, 3, 4, 5].map(i => { const [x, y] = pt(i); return '<line x1="' + cx + '" y1="' + cy + '" x2="' + x + '" y2="' + y + '" stroke="#2a3441" stroke-width="2"/>'; }).join('');
      const w = idx => idx.map(i => pt(i).join(',')).join(' ');
      body = spokes +
        '<polyline points="' + w([5, 0, 1]) + '" fill="none" stroke="#ffb454" stroke-width="2.5"/>' +
        '<polyline points="' + w([4, 3, 2]) + '" fill="none" stroke="#8b98a5" stroke-width="2.5"/>' +
        '<circle cx="' + cx + '" cy="' + cy + '" r="5" fill="#58a6ff"/>' +
        lbl(cx, cy - r - 10, 'driven W, fed at the post') + lbl(cx, cy + r + 18, 'reflector W') +
        lbl(cx + r + 10, cy + 4, 'one band of five', 'start');
    } else {
      const side = 70, gap = 46;
      body = '<rect x="' + (cx - side) + '" y="' + (cy - gap / 2 - 10) + '" width="' + (2 * side) + '" height="8" fill="none" stroke="#ffb454" stroke-width="2.5"/>' +
        '<rect x="' + (cx - side - 4) + '" y="' + (cy + gap / 2) + '" width="' + (2 * side + 8) + '" height="8" fill="none" stroke="#8b98a5" stroke-width="2.5"/>' +
        '<line x1="' + cx + '" y1="' + (cy - gap) + '" x2="' + cx + '" y2="' + (cy + gap) + '" stroke="#2a3441" stroke-width="3"/>' +
        '<circle cx="' + cx + '" cy="' + (cy - gap / 2 - 6) + '" r="5" fill="#58a6ff"/>' +
        lbl(cx, cy - gap / 2 - 22, 'driven loop, seen edge-on from above') + lbl(cx, cy + gap / 2 + 28, 'reflector loop, a little larger');
    }
    body += lbl(W / 2, g + 16, 'fires up the page \u2191   seen from above');
  } else if (shape === 'lw') {
    /* From above, to scale: the only view that shows what a V or a rhombic
       is, since every wire is at the same height. Feed on the left, the way
       it fires to the right. */
    const legFt = rows['Each leg'] || 100;
    const depth = rows['Apex to the open end'] || rows['Feed corner to resistor'] || 1;
    const across = rows['Across, at the widest'] || 1;
    const sc = Math.min(470 / Math.max(1, depth), 170 / Math.max(1, across));
    const x0 = W / 2 - depth * sc / 2, yc = 115;
    const hw = across * sc / 2;
    if (type === 'vbeam') {
      const x1 = x0 + depth * sc;
      body =
        '<polyline data-tw="1" points="' + x1 + ',' + (yc - hw) + ' ' + x0 + ',' + yc + ' ' + x1 + ',' + (yc + hw) +
          '" fill="none" stroke="#ffb454" stroke-width="2.5"/>' +
        '<circle cx="' + x0 + '" cy="' + yc + '" r="5" fill="#58a6ff"/>' +
        '<line x1="' + x0 + '" y1="' + yc + '" x2="' + x1 + '" y2="' + yc +
          '" stroke="#58a6ff" stroke-width="1" stroke-dasharray="4 4"/>' +
        lbl(x0 - 8, yc + 4, 'fed here', 'end') +
        lbl((x0 + x1) / 2, yc - hw / 2 - 10, legFt.toFixed(0) + ' ft each leg', 'middle') +
        lbl(W / 2, g + 16, '\u2190 fires both ways along the dashed line →   seen from above, to scale');
    } else {
      const xm = x0 + depth * sc / 2, x1 = x0 + depth * sc;
      body =
        '<polygon data-tw="1" points="' + x0 + ',' + yc + ' ' + xm + ',' + (yc - hw) + ' ' + x1 + ',' + yc + ' ' +
          xm + ',' + (yc + hw) + '" fill="none" stroke="#ffb454" stroke-width="2.5"/>' +
        '<circle cx="' + x0 + '" cy="' + yc + '" r="5" fill="#58a6ff"/>' +
        '<rect x="' + (x1 - 5) + '" y="' + (yc - 5) + '" width="10" height="10" fill="none" stroke="#f47067" stroke-width="2"/>' +
        lbl(x0 - 8, yc + 4, 'fed here', 'end') +
        lbl(x1 + 8, yc + 4, 'resistor', 'start') +
        lbl((x0 + xm) / 2, yc - hw / 2 - 10, legFt.toFixed(0) + ' ft each leg', 'middle') +
        lbl(W / 2, g + 16, 'fires this way →   seen from above, to scale');
    }
  } else if (shape === 'wire') {
    const y = 90;
    /* The angle on the screen is the angle you set. Both of these used to be
       drawn at a fixed shape whatever the slider said, which made the picture
       a decoration rather than a readout - and on a sloper the angle is the
       entire subject. The horizontal span shrinks as the angle steepens so the
       drop always fits between the wire and the ground, which keeps the drawn
       angle true rather than flattening it to fit. */
    const tilt = (deg, room) => {
      const rad = Math.abs(deg) * Math.PI / 180;
      const span = Math.min(200, rad > 0.01 ? room / Math.tan(rad) : 200);
      return {span: span, drop: span * Math.tan(rad)};
    };
    if (type === 'loop') {
      body = '<rect x="215" y="45" width="190" height="120" fill="none" stroke="#ffb454" stroke-width="2.5"/>' +
        '<line x1="310" y1="165" x2="310" y2="' + g + '" stroke="#58a6ff" stroke-width="1.5" stroke-dasharray="4 3"/>' +
        lbl(310, 38, 'one full wavelength of wire') + lbl(310, 200, 'feed', 'middle');
    } else if (type === 'efhw') {
      const slope = antAngle() || 0;
      if (slope > 0) {
        /* Fed at the low end, rising to the support: that puts the far end -
           which on an end-fed is the high-voltage one - at the top, where it
           belongs and where it is out of reach. */
        const t = tilt(slope, 62);
        const top = 50, x1 = 310 - t.span, x2 = 310 + t.span;
        const yLow = top + 2 * t.drop;
        body =
          '<line x1="' + x2 + '" y1="' + top + '" x2="' + x2 + '" y2="' + g +
            '" stroke="#2a3441" stroke-width="3"/>' +
          '<line x1="' + x1 + '" y1="' + yLow + '" x2="' + x2 + '" y2="' + top +
            '" stroke="#ffb454" stroke-width="2.5"/>' +
          '<circle cx="' + x1 + '" cy="' + yLow + '" r="5" fill="#58a6ff"/>' +
          '<line x1="' + x1 + '" y1="' + yLow + '" x2="' + x1 + '" y2="' + g +
            '" stroke="#58a6ff" stroke-width="1.5" stroke-dasharray="4 3"/>' +
          lbl(x1, yLow + 22, '49:1 unun, fed low') +
          lbl(x2, top - 10, 'far end, high voltage') +
          lbl((x1 + x2) / 2, (top + yLow) / 2 - 12, slope + '\u00b0');
      } else {
        body = '<line x1="120" y1="' + y + '" x2="520" y2="' + y + '" stroke="#ffb454" stroke-width="2.5"/>' +
          '<circle cx="120" cy="' + y + '" r="5" fill="#58a6ff"/>' +
          '<line x1="120" y1="' + y + '" x2="120" y2="' + g + '" stroke="#58a6ff" stroke-width="1.5" stroke-dasharray="4 3"/>' +
          lbl(320, y - 12, 'half wavelength of wire') + lbl(120, y - 16, '49:1 unun');
      }
    } else if (type === 'dipole' && antAngle() > 0) {
      const slope = antAngle();
      const t = tilt(slope, 62);
      const top = 50, x1 = 310 - t.span, x2 = 310 + t.span;
      const yLow = top + 2 * t.drop, yMid = top + t.drop;
      body =
        '<line x1="' + x2 + '" y1="' + top + '" x2="' + x2 + '" y2="' + g +
          '" stroke="#2a3441" stroke-width="3"/>' +
        '<line x1="' + x1 + '" y1="' + yLow + '" x2="' + x2 + '" y2="' + top +
          '" stroke="#ffb454" stroke-width="2.5"/>' +
        '<circle cx="310" cy="' + yMid + '" r="5" fill="#58a6ff"/>' +
        '<line x1="310" y1="' + yMid + '" x2="310" y2="' + g +
          '" stroke="#58a6ff" stroke-width="1.5" stroke-dasharray="4 3"/>' +
        lbl(310, yMid + 24, 'feed at the middle') +
        lbl(x2, top - 10, 'high end') + lbl(x1, yLow + 16, 'low end') +
        lbl((310 + x2) / 2, (top + yMid) / 2 - 10, slope + '\u00b0');
    } else if (type === 'invertedv') {
      /* To scale: the apex at its height, each leg its real length at the
         droop set, one scale for both directions. It used to hang every V
         from the same point with a fixed drop, so a steeper droop drew
         shorter legs - the same wire, half as long at 60 degrees as at 10 -
         and the ends sat by the grass whatever the apex was. Now the picture
         is the numbers in the table: raise the apex and the ends come up
         with it; droop it past where the ends meet the ground and the rest
         of each leg is drawn lying on the grass, which is what it would do. */
      const leg = rows['Each leg'] || 1;
      const apex = Math.max(1, num('an-h') || 0);
      const rad = antAngle() * Math.PI / 180;
      const endsFt = apex - leg * Math.sin(rad);
      const grounded = endsFt < 0;
      const air = grounded ? apex / Math.sin(rad) : leg;          // leg length in the air
      const out1 = air * Math.cos(rad);                           // across, to where it leaves the air
      const across = out1 + (grounded ? leg - air : 0);           // and any of it on the grass
      const sc = Math.min(250 / Math.max(1, across), (g - 45) / apex);
      const yA = g - apex * sc;
      const yE = grounded ? g : g - endsFt * sc;
      const side = s => {
        const x1 = 310 + s * out1 * sc, x2 = 310 + s * across * sc;
        return x1 + ',' + yE + (grounded ? ' ' + x2 + ',' + g : '');
      };
      body =
        '<line x1="310" y1="' + yA + '" x2="310" y2="' + g + '" stroke="#2a3441" stroke-width="3"/>' +
        '<polyline data-vee="1" points="' + side(-1).split(' ').reverse().join(' ') + ' 310,' + yA + ' ' +
          side(1) + '" fill="none" stroke="#ffb454" stroke-width="2.5"/>' +
        '<circle cx="310" cy="' + yA + '" r="5" fill="#58a6ff"/>' +
        lbl(310, yA - 10, 'feed at the apex, ' + apex.toFixed(0) + ' ft') +
        lbl(310 + out1 * sc / 2 + 8, (yA + yE) / 2 - 6, 'leg ' + leg.toFixed(1) + ' ft', 'start') +
        lbl(310 - out1 * sc / 2 - 8, (yA + yE) / 2 - 6, Math.round(antAngle()) + '\u00b0 droop', 'end') +
        (grounded ? lbl(310 + across * sc, g - 8, 'ends on the ground', 'end')
                  : lbl(310 + out1 * sc, Math.min(g - 6, yE + 18), 'ends ' + endsFt.toFixed(1) + ' ft')) +
        lbl(W / 2, g + 32, (2 * across).toFixed(0) + ' ft end to end \u00b7 drawn to scale');
    } else {
      /* The droop follows the slider now, rather than a fixed 55 pixels that
         made the V look the same at 5 degrees as at 60. */
      const t = {span: 200, drop: 0};
      const x1 = 310 - t.span, x2 = 310 + t.span;
      body = '<line x1="' + x1 + '" y1="' + (y + t.drop) + '" x2="310" y2="' + y + '" stroke="#ffb454" stroke-width="2.5"/>' +
        '<line x1="310" y1="' + y + '" x2="' + x2 + '" y2="' + (y + t.drop) + '" stroke="#ffb454" stroke-width="2.5"/>' +
        '<line x1="310" y1="' + y + '" x2="310" y2="' + g + '" stroke="#58a6ff" stroke-width="1.5" stroke-dasharray="4 3"/>' +
        lbl((x1 + 310) / 2, y + t.drop / 2 - 10, 'leg') +
        lbl((310 + x2) / 2, y + t.drop / 2 - 10, 'leg') +
        lbl(310, y - 12, 'feed point') + lbl(350, (y + g) / 2, 'height', 'start');
    }
  } else if (type === 'duck') {
    /* The radio and its spring, and beside it the quarter-wave whip it is
       measured against, to one scale: the duck a full-size one, 15% of a
       wave, against the whip's 25%. The case is the other half. */
    let coil = '';
    for (let i = 0; i <= 16; i++) coil += (i % 2 ? 318 : 302) + ',' + (150 - i * 60 / 16).toFixed(1) + ' ';
    body = '<rect x="290" y="150" width="40" height="60" rx="5" fill="none" stroke="#8b98a5" stroke-width="2"/>' +
      '<polyline points="' + coil.trim() + '" fill="none" stroke="#ffb454" stroke-width="2.5"/>' +
      lbl(280, 112, 'the duck:', 'end') + lbl(280, 126, 'a spring of wire', 'end') +
      lbl(280, 182, 'the radio and your hand', 'end') + lbl(280, 196, 'are the other half', 'end') +
      '<rect x="440" y="150" width="40" height="60" rx="5" fill="none" stroke="#8b98a5" stroke-width="1.5" opacity="0.6"/>' +
      '<line x1="460" y1="150" x2="460" y2="50" stroke="#8b98a5" stroke-width="2" stroke-dasharray="4 3"/>' +
      lbl(470, 90, 'quarter-wave whip', 'start') + lbl(470, 104, 'about 3 dB better', 'start');
  } else if (shape === 'vert') {
    /* A ground plane is an elevated antenna - that is what lets the radials
       droop at all - so it is drawn up a mast, with the radials above the
       ground rather than driven through it. */
    const elevated = type === 'groundplane';
    const base = elevated ? 120 : g;
    const top = elevated ? 40 : (type === 'fiveeighth' ? 40 : 70);
    body = '<line x1="310" y1="' + top + '" x2="310" y2="' + base + '" stroke="#ffb454" stroke-width="3"/>' +
      lbl(330, (top + base) / 2, 'radiator', 'start');
    if (elevated) {
      body += '<line x1="310" y1="' + base + '" x2="310" y2="' + g +
        '" stroke="#8b98a5" stroke-width="1.5" stroke-dasharray="4 3"/>' +
        lbl(322, (base + g) / 2 + 26, 'mast', 'start');
    }
    if (type === 'jpole') {
      body += '<line x1="270" y1="140" x2="270" y2="' + g + '" stroke="#ffb454" stroke-width="3"/>' +
        '<line x1="270" y1="' + g + '" x2="310" y2="' + g + '" stroke="#ffb454" stroke-width="3"/>' +
        lbl(250, 135, 'stub', 'end') + '<circle cx="270" cy="' + (g - 18) + '" r="4" fill="#58a6ff"/>' +
        lbl(240, g - 18, 'feed', 'end');
    } else if (type === 'groundplane') {
      /* Drawn at the angle that is set, because the note next to it is about
         that angle. A flat line here while the text explains why you droop
         them is the program disagreeing with itself in front of a beginner. */
      /* 90 px of radial keeps the steepest droop clear of the ground line
         while staying about as long as the radiator, which is what a quarter
         wave against a quarter wave should look like. */
      const dr = antAngle(), r = 90;
      const dx = r * Math.cos(dr * Math.PI / 180), dy = r * Math.sin(dr * Math.PI / 180);
      body += '<line x1="310" y1="' + base + '" x2="' + (310 - dx).toFixed(1) +
        '" y2="' + (base + dy).toFixed(1) + '" stroke="#39d3d8" stroke-width="2"/>' +
        '<line x1="310" y1="' + base + '" x2="' + (310 + dx).toFixed(1) +
        '" y2="' + (base + dy).toFixed(1) + '" stroke="#39d3d8" stroke-width="2"/>' +
        /* the other two of the four, foreshortened, so it reads as a cone */
        '<line x1="310" y1="' + base + '" x2="' + (310 - dx * 0.45).toFixed(1) +
        '" y2="' + (base + dy * 0.72).toFixed(1) +
        '" stroke="#39d3d8" stroke-width="1.2" opacity="0.65"/>' +
        '<line x1="310" y1="' + base + '" x2="' + (310 + dx * 0.45).toFixed(1) +
        '" y2="' + (base + dy * 0.72).toFixed(1) +
        '" stroke="#39d3d8" stroke-width="1.2" opacity="0.65"/>' +
        '<circle cx="310" cy="' + base + '" r="4" fill="#58a6ff"/>' +
        lbl(300, base - 8, 'feed', 'end') +
        lbl(310 + dx + 12, base + dy, dr.toFixed(0) + '\u00b0 radials', 'start');
    } else if (!isWhip(type)) {
      body += '<line x1="180" y1="' + (g + 4) + '" x2="440" y2="' + (g + 4) +
        '" stroke="#39d3d8" stroke-width="2"/>' + lbl(460, g + 8, 'radials', 'start');
    } else {
      body += '<rect x="296" y="130" width="28" height="26" rx="4" fill="none" stroke="#39d3d8" stroke-width="2"/>' +
        lbl(340, 146, 'loading coil', 'start');
    }
  } else {
    const n = Object.keys(rows).filter(k => /Reflector|Driven|Director/.test(k)).length;
    const boomY = 130, x0 = 90, x1 = 530;
    body = '<line x1="' + x0 + '" y1="' + boomY + '" x2="' + x1 + '" y2="' + boomY +
      '" stroke="#8b98a5" stroke-width="3"/>';
    for (let i = 0; i < n; i++) {
      const x = x0 + (x1 - x0) * (n === 1 ? 0 : i / (n - 1));
      const half = i === 0 ? 58 : (i === 1 ? 55 : 50 - i);
      const col = i === 0 ? '#f85149' : (i === 1 ? '#ffb454' : '#39d3d8');
      body += '<line x1="' + x + '" y1="' + (boomY - half) + '" x2="' + x + '" y2="' +
        (boomY + half) + '" stroke="' + col + '" stroke-width="2.5"/>';
    }
    body += lbl(x0, boomY + 78, 'reflector') + lbl(x0 + (x1 - x0) / (n - 1), boomY + 78, 'driven') +
      lbl(x1, boomY + 78, 'directors →', 'end') + lbl((x0 + x1) / 2, boomY - 78, 'boom');
    return void (svg.innerHTML = body);
  }
  svg.innerHTML = ground + body;
}

/* an-slope was missing from this list, so the slope slider was inert: it
   showed for an end-fed and a dipole, its value was read in four places, and
   nothing ever re-ran to use it. A control that does nothing is worse than no
   control - it tells somebody the program has considered their arrangement
   when it has not. */
/* Which way it is laid. This was two sliders, 0 to 179, and the one beside
   the figure stayed at 179 even for a Yagi or a terminated wire - antennas
   that fire one way and need the whole compass - so half of it could not be
   reached from where the pattern is. A slider has ends and a compass has
   none. So the compass is the control: drag round it and the antenna points
   where the pointer is, tap a place on its rim and it is aimed at that
   place, and the degree boxes take a number, turn a degree with the arrow
   keys and fifteen with Shift, and go on round past 359. A wire fires
   broadside both ways, so 30 and 210 are the same wire and its heading
   stays within half the circle; everything with a front gets all of it. */
const oneWay = type => isBeam(type) || (isTw(type) && type !== 'vbeam');
function wrapHead(v, type) {
  const span = oneWay(type) ? 360 : 180;
  return ((Math.round(v) % span) + span) % span;
}
function headWordsFor(type, heading) {
  return isPhased(type)
    ? 'fires ' + heading + '° ' + compass(heading) + ', switched by the feed'
    : type === 'deltaloop'
    ? 'triangle\'s face toward ' + ((heading + 90) % 360) + '° and ' + ((heading + 270) % 360) + '°'
    : isBeam(type)
    ? 'boom points ' + heading + '° ' + compass(heading)
    : type === 'vbeam'
    ? 'fires ' + heading + '° ' + compass(heading) + ' past the open end, and ' +
      ((heading + 180) % 360) + '° ' + compass((heading + 180) % 360) + ' back past the apex'
    : type === 'rhombic'
    ? 'fires ' + heading + '° ' + compass(heading) + ', feed corner to resistor'
    : isTw(type)
    ? 'fires ' + heading + '° ' + compass(heading) + ', feed to resistor'
    : 'wire runs ' + heading + '° ' + compass(heading) + ' to ' +
      ((heading + 180) % 360) + '° ' + compass((heading + 180) % 360);
}
function sayHead(type, heading) {
  const words = headWordsFor(type, heading);
  ['an-head-v', 'an-head-2-v'].forEach(id => { const el = document.getElementById(id); if (el) el.textContent = words; });
}
/* Kept with the antenna and with which antenna it belongs to, so the band
   plan's reach map opens laid the same way the Lab has it - the two must
   never disagree about where a beam points. */
function keepHead(type, heading) {
  remember('lab.antenna', Object.assign(recall('lab.antenna', null) || {}, {heading_deg: heading, heading_kind: type}));
}
/* Set it from anywhere - a box, the compass, a place - and, unless the
   pointer is still moving, work the pattern out again. */
function setHead(heading, redraw) {
  const type = document.getElementById('an-type').value;
  const h = wrapHead(heading, type);
  ['an-head', 'an-head-2'].forEach(id => { const el = document.getElementById(id); if (el) el.value = h; });
  sayHead(type, h);
  if (redraw) {
    keepHead(type, h);
    document.getElementById('an-head').dispatchEvent(new Event('input'));
  }
  return h;
}
['an-head', 'an-head-2'].forEach(id => {
  const el = document.getElementById(id);
  if (!el) return;
  /* Wrapped before anything else reads it: 360 is 0, and one below 0 is 359. */
  el.addEventListener('input', () => {
    const v = parseFloat(el.value);
    if (!Number.isFinite(v)) return;              // half-typed: leave it be
    const type = document.getElementById('an-type').value;
    const h = wrapHead(v, type);
    if (String(h) !== el.value) el.value = h;
    keepHead(type, h);
  });
  el.addEventListener('keydown', e => {
    if (!e.shiftKey || (e.key !== 'ArrowUp' && e.key !== 'ArrowDown')) return;
    e.preventDefault();
    setHead((parseFloat(el.value) || 0) + (e.key === 'ArrowUp' ? 15 : -15), true);
  });
});
(function () {
  const kept = recall('lab.antenna', null);    // recallAntenna is declared further down
  if (kept && Number.isFinite(kept.heading_deg)) {
    ['an-head', 'an-head-2'].forEach(id => { const el = document.getElementById(id); if (el) el.value = Math.round(kept.heading_deg); });
  }
})();
/* The plan view as a dial. The bearing under the pointer is read off the
   compass's own center, so the antenna turns exactly as far as the hand;
   while it moves only the needle and the words follow, and the pattern is
   worked out again when it is let go - a Pi asked for a pattern at every
   pixel of a drag would still be answering after the hand had stopped. */
function wirePlanTurn(box, d) {
  const svg = box && box.querySelector('svg[data-plan]');
  if (!svg || d.shape === 'vertical') return;
  const cx = +svg.dataset.cx, cy = +svg.dataset.cy, R = +svg.dataset.r;
  const bearingAt = e => {
    const pt = svg.createSVGPoint();
    pt.x = e.clientX; pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM().inverse());
    return (Math.atan2(p.x - cx, cy - p.y) * 180 / Math.PI + 360) % 360;
  };
  const ns = 'http://www.w3.org/2000/svg';
  const needle = document.createElementNS(ns, 'line');
  needle.setAttribute('stroke', '#ffb454');
  needle.setAttribute('stroke-width', '2');
  needle.setAttribute('stroke-dasharray', '5 3');
  needle.style.display = 'none';
  svg.appendChild(needle);
  const point = h => {
    const r = h * Math.PI / 180, back = oneWay(d.type) ? 0 : R;
    needle.setAttribute('x1', (cx - back * Math.sin(r)).toFixed(1));
    needle.setAttribute('y1', (cy + back * Math.cos(r)).toFixed(1));
    needle.setAttribute('x2', (cx + R * Math.sin(r)).toFixed(1));
    needle.setAttribute('y2', (cy - R * Math.cos(r)).toFixed(1));
    needle.style.display = '';
  };
  let dragging = false;
  svg.addEventListener('pointerdown', e => {
    const place = e.target.closest('[data-bearing]');
    if (place) {
      /* Aimed at a place: a beam or a terminated wire points at it; a
         plain wire is laid across the line to it, so it fires broadside
         that way. */
      const b = parseFloat(place.dataset.bearing);
      setHead(oneWay(d.type) ? b : b + 90, true);
      return;
    }
    dragging = true;
    // Keeps the drag when the pointer leaves the compass; a browser that
    // will not capture this pointer still turns it while it is over it.
    try { svg.setPointerCapture(e.pointerId); } catch (err) { /* see above */ }
    svg.style.cursor = 'grabbing';
    point(setHead(bearingAt(e), false));
  });
  svg.addEventListener('pointermove', e => {
    if (dragging) point(setHead(bearingAt(e), false));
  });
  const letGo = e => {
    if (!dragging) return;
    dragging = false;
    svg.style.cursor = 'grab';
    setHead(bearingAt(e), true);
  };
  svg.addEventListener('pointerup', letGo);
  svg.addEventListener('pointercancel', letGo);
}

/* The copies on the figure: one value, two boxes. Changing either changes
   the other and the figure. */
[['an-head-2', 'an-head'], ['an-angle-2', 'an-angle']].forEach(([mirror, real]) => {
  const m = document.getElementById(mirror), r = document.getElementById(real);
  if (!m || !r) return;
  m.value = r.value;
  m.addEventListener('input', () => { r.value = m.value; r.dispatchEvent(new Event('input')); });
  r.addEventListener('input', () => { if (m.value !== r.value) m.value = r.value; });
});

['an-type', 'an-f', 'an-h', 'an-len', 'an-el', 'an-sp', 'an-wh', 'an-loss', 'an-hat',
 'an-k', 'an-cond', 'an-angle', 'an-nvis', 'an-head', 'an-site', 'an-floor',
 'an-use', 'an-pw', 'an-ends', 'an-cut']
  .forEach(id => {
    const el = document.getElementById(id);
    if (el) el.addEventListener(el.type === 'checkbox' ? 'change' : 'input', () => {
      if (id === 'an-cond') {
        COND = CONDUCTORS.find(c => c.key === el.value) || COND;
        showConductor();
      }
      // Typed here, so it is a measurement from now on and follows nothing.
      if (id === 'an-h') anHeightSuggested = false;
      antennaFields(document.getElementById('an-type').value);
      syncEnds(id);
      if (['an-type', 'an-h', 'an-head', 'an-len', 'an-ends', 'an-cut'].includes(id)) labToStation();
      /* A terminated wire's length, for the band plan's reach map, which has
         no box for it. The Lab's full record is kept only when advice is
         asked for, so 50 ft typed here reached the map as the handbook's
         500 - a different antenna, low and one way where this one is steep
         and nearly all round. This is kept on every change, and nothing
         else in the Lab reads it. */
      if (id === 'an-type' || id === 'an-len' || id === 'an-ends') {
        const type = document.getElementById('an-type').value;
        if (isTw(type)) remember('lab.antenna.wire', {kind: type, length_ft: Math.max(20, num('an-len') || TW_DEFAULTS[type].len),
                                                     ends_ft: twEnds()});
      }
      /* The advice panel sits above all this and only refreshed when the
         button was pressed, so changing the antenna underneath it left it
         describing whichever one you last asked about. That was harmless
         while the advice was generic and is wrong now that it follows the
         type. It refreshes itself, and deliberately does not touch the
         numbers you have typed - see antennaAdvice's `quiet`. */
      if (id === 'an-type') {
        // A hand on the selector makes it a choice. Back to "let ELMER
        // suggest one" hands it back.
        anTypeByHand = !!el.value;
        const note = document.getElementById('an-type-note');
        if (note && anTypeByHand) note.hidden = true;
        refreshAdvice();
        if (el.value) loadConductors(num('an-f'), el.value);
      }
      if (id === 'an-site') {
        // What you have to work with is a fact about you, not about this
        // visit: it is kept, and put back before any frequency handed in
        // from elsewhere is answered - or the band plan's "set up an antenna
        // for this" on 160 m was answered for nobody's garden at all.
        remember('lab.antenna.site', el.value);
        paintFloorField();
      }
      if (id === 'an-floor') {
        remember('lab.antenna.floor', el.value);
        refreshAdvice();
        return;
      }
      if (id === 'an-pw') { refreshAdvice(); calcAnt(); return; }
      /* The droop is part of the antenna, not a drawing option. It lowers
         the V's free-space resistance and hangs the wire below its apex,
         so the heights table and the curve are different lists at 20
         degrees and at 45 - which is the whole use of setting the angle on
         the ground before going out with it. The panel follows the slider
         rather than describing the angle it was last asked about. */
      if (id === 'an-angle' || id === 'an-ends') { refreshAdvice(); calcAnt(); return; }
      if (id === 'an-site' || id === 'an-use') {
        // The questions changed. A suggested antenna follows them; a chosen
        // one stays, and only the advice about it is refreshed.
        if (!anTypeByHand && anReadyToSuggest()) { suggestIfWanted(); return; }
        refreshAdvice();
      }
      calcAnt();
    });
  });

/* The same pipe is a different antenna at 14 MHz and at 146, so the list is
   re-costed whenever the frequency moves. */
(function () {
  const freq = document.getElementById('an-f');
  if (!freq) return;
  let pending = null;
  const refresh = () => {
    clearTimeout(pending);
    pending = setTimeout(() => {
      loadConductors(num('an-f'),
                     (document.getElementById('an-type') || {}).value)
        .then(calcAnt);
      // The panel refreshed for the type and the site and not for the band,
      // so changing bands left it describing the last one while every figure
      // underneath described the new one.
      refreshAdvice();
    }, 250);
  };
  freq.addEventListener('input', refresh);
  loadConductors(num('an-f'), (document.getElementById('an-type') || {}).value).then(calcAnt);
})();

/* How close a person can actually get differs completely by antenna type, and
   it is not the antenna's height. A horizontal wire is nearest directly
   beneath it; an inverted-V is nearest at its drooping ends, which are also
   its high-voltage points; a ground-mounted vertical can be walked up to and
   touched; and a mobile whip sits a couple of feet from the people in the car.
   Guessing one number for all of them understates the case that matters. */
function exposurePrefill(a) {
  const horizontalWire = ['dipole', 'loop', 'efhw'];
  const vertical = ['quarter', 'fiveeighth', 'jpole', 'groundplane'];

  if (a.type === 'duck') {
    return {controlled: 1, uncontrolled: 1,
            why: 'a handheld is held at the face, inches away - closer than anything the ' +
                 'distance arithmetic here is meant for',
            warn: 'Within 20 cm of the body the FCC sets its limits as SAR, the power the ' +
                  'tissue absorbs, not as a field at a distance (47 CFR 1.1310 and 2.1093), so ' +
                  'the figures below do not describe a radio at your face. Less power, and the ' +
                  'antenna held clear of the face, are the two things in your hands.'};
  }
  if (isWhip(a.type)) {
    return {controlled: 3, uncontrolled: 6,
            why: 'a vehicle whip sits within a few feet of the people in the car, ' +
                 'so the distances start at 3 ft for occupants and 6 ft for someone ' +
                 'outside it — measure yours',
            warn: 'A mobile whip is the case where exposure limits most often bite: ' +
                  'high power, a short antenna and people very close to it.'};
  }
  if (a.type === 'invertedv') {
    const ends = Math.max(0, (a.heightFt || 0) -
                          a.legFt * Math.sin((a.droop || 0) * Math.PI / 180));
    const d = Math.max(2, Math.round(ends));
    return {controlled: d, uncontrolled: d,
            why: 'the drooping ends are the closest point, at ' + ends.toFixed(1) +
                 ' ft, not the ' + (a.heightFt || 0).toFixed(0) + ' ft apex',
            warn: 'The ends of a dipole are its high-voltage points. Keep them out ' +
                  'of reach: an RF burn there does not need the field to exceed any limit.'};
  }
  if (vertical.indexOf(a.type) >= 0) {
    const base = a.heightFt || 0;
    const d = base > 8 ? Math.round(base) : 6;
    return {controlled: d, uncontrolled: d,
            why: base > 8
              ? 'elevated at ' + base.toFixed(0) + ' ft, so directly beneath is the closest point'
              : 'a ground-mounted vertical can be walked up to, so this starts at 6 ft — ' +
                'set the real distance to a path, fence or seating area',
            warn: base > 8 ? null
              : 'The base of a ground-mounted vertical is a high-current point at ' +
                'touchable height. A fence around it is the usual answer.'};
  }
  if (horizontalWire.indexOf(a.type) >= 0 || isBeam(a.type)) {
    const d = Math.max(2, Math.round(a.heightFt || 0));
    const endNote = a.type === 'efhw'
      ? ' The far end of an end-fed half wave is a very high-voltage point — keep it high and out of reach.'
      : '';
    return {controlled: d, uncontrolled: d,
            why: 'directly beneath is the closest anyone on the ground can get',
            warn: endNote || null};
  }
  return {controlled: null, uncontrolled: null,
          why: 'set the distances to where people actually are', warn: null};
}

const toRf = document.getElementById('an-torf');
function sendToRf() {
  const a = window.LAB_ANTENNA;
  if (!a) return;
  const near = exposurePrefill(a);
  const row = rfDefaultRow();
  row.frequency_mhz = a.f;
  // The watts typed on this page go with it. The exposure evaluation used to
  // open at its own default of 100 W whatever had been said here.
  if (num('an-pw') > 0) row.pep_watts = num('an-pw');
  /* Rounded up, not to nearest. Gain is the largest single lever on an
     exposure result, and the estimate carries about a dB either way - so the
     half dB goes to the side that puts the person further from the antenna,
     never the side that brings them closer. */
  row.gain_dbd = Math.ceil(a.gain * 2) / 2;
  /* A duck's -3 is against a quarter-wave whip, not a dipole, and a measured
     gap is no figure to shave an exposure margin with: it goes as 0 dBd. */
  if (a.type === 'duck') row.gain_dbd = 0;
  row.antenna = a.description;
  row.gain_source = 'modelled';        // computed here, not typed by hand
  if (near.controlled) row.distance_controlled_ft = near.controlled;
  if (near.uncontrolled) row.distance_uncontrolled_ft = near.uncontrolled;
  /* Replace an untouched default row rather than stacking one on it. */
  const blank = rfDefaultRow();
  if (rfRows.length === 1 &&
      JSON.stringify(rfRows[0]) === JSON.stringify(blank)) rfRows = [];
  rfRows.push(row);

  /* The evaluation lives on Tools and the antennas live here, so the antenna
     has to survive a page load to reach it. Put down where the other bench
     will look, and picked up there once - a row left lying about would
     reappear in every evaluation somebody opened afterwards. */
  if (!document.getElementById('pane-rf')) {
    remember('rf.handoff', {row: row, said: {
      title: 'Sent from the Antennas tab',
      text: a.description + ' at ' + a.f + ' MHz — ' + near.why + '.',
      warn: near.warn}});
    location.href = '/tools#rf';
    return;
  }

  renderRfRows();
  selectTab('rf');
  history.replaceState(null, '', '#rf');
  rfEvaluate();
  toast('Sent to RF exposure',
        a.description + ' at ' + a.f + ' MHz — ' + near.why + '.');
  if (near.warn) setTimeout(() => toast('Worth knowing', near.warn, 9000), 600);
}
if (toRf) toRf.addEventListener('click', sendToRf);
document.addEventListener('click', e => {
  const link = e.target.closest('[data-rf-handoff]');
  if (!link) return;
  e.preventDefault();
  sendToRf();
});

const toPath = document.getElementById('an-topath');
if (toPath) toPath.addEventListener('click', () => {
  const a = window.LAB_ANTENNA;
  if (!a) return;
  document.getElementById('p-ag').value = a.gain.toFixed(1);
  setFrequency('p-f', a.f);
  selectTab('path');
  history.replaceState(null, '', '#path');
  toast('Carried over', a.label + ' at ' + a.gain.toFixed(1) + ' dBd on ' + a.f + ' MHz');
  calcPath();
});

/* -------------------------------------------------------------- decibels */
function calcDb() {
  const p1 = num('d-p1'), p2 = num('d-p2'), dbIn = num('d-db');
  if (!isNaN(dbIn) && !isNaN(p1)) {
    const result = p1 * Math.pow(10, dbIn / 10);
    out('d-out', '<b>' + sig(p1) + ' W</b> changed by <b>' + dbIn + ' dB</b> = <b>' + sig(result) + ' W</b>' +
      '<div class="small muted" style="margin-top:.4rem">Power ratio ' + sig(Math.pow(10, dbIn / 10)) +
      '× — every 3 dB doubles power, every 10 dB is ten times.</div>');
    return;
  }
  if (!(p1 > 0) || !(p2 > 0)) { out('d-out', 'Enter two positive powers, or a power and a dB figure.'); return; }
  const db = 10 * Math.log10(p2 / p1);
  out('d-out', '<b>' + sig(p1) + ' W → ' + sig(p2) + ' W</b> is <b>' + db.toFixed(2) + ' dB</b>' +
    '<div class="small muted" style="margin-top:.4rem">Ratio ' + sig(p2 / p1) + '×. ' +
    'In dBm: ' + (10 * Math.log10(p1 * 1000)).toFixed(1) + ' dBm → ' +
    (10 * Math.log10(p2 * 1000)).toFixed(1) + ' dBm. ' +
    'Voltage into the same impedance would be 20&middot;log&#8321;&#8320; instead of 10&middot;log&#8321;&#8320;.</div>');
}
['d-p1', 'd-p2', 'd-db'].forEach(id => {
  const el = document.getElementById(id);
  if (el) el.addEventListener('input', calcDb);
});

/* --------------------------------------------------- path and line of sight */
/* Radio horizon uses the 4/3 earth radius, which is what makes it reach about
   15% further than the visual horizon. Terrain, when reachable, is checked
   against 60% of the first Fresnel zone - the usual working rule for a link
   that behaves like free space. */

const M_FT = 3.280839895;

/* Both ends accept a grid, coordinates or a place name; the shared picker in
   elmer.js does the resolving, so the path tool only ever sees coordinates. */
let placeA = null, placeB = null;

function initPathPlaces() {
  placeA = initPlace('p-a', {onPick: () => { if (window.PATH_READY) calcPath(); }});
  placeB = initPlace('p-b', {onPick: () => { if (window.PATH_READY) calcPath(); }});
  if (!placeA) return;

  /* Default your end to the saved QTH, so the tool opens where you are. */
  const qth = window.QTH || {};
  if (qth.lat !== undefined && qth.lon !== undefined) {
    placeA.set({name: qth.name || qth.grid, short: qth.short || qth.grid || 'my QTH',
                kind: qth.kind || 'grid', lat: qth.lat, lon: qth.lon,
                grid: qth.grid || latLonToGrid(qth.lat, qth.lon)}, true);
  }

  const useBtn = document.getElementById('p-use-qth');
  if (useBtn) useBtn.addEventListener('click', () => {
    const q = window.QTH || {};
    if (q.lat === undefined) { toast('No QTH saved', 'Type where you are, then "save as my QTH"'); return; }
    document.getElementById('p-a').value = q.short || q.grid;
    placeA.set({name: q.name || q.grid, short: q.short || q.grid, kind: q.kind || 'grid',
                lat: q.lat, lon: q.lon, grid: q.grid || latLonToGrid(q.lat, q.lon)});
  });

  const saveBtn = document.getElementById('p-save-qth');
  if (saveBtn) saveBtn.addEventListener('click', async () => {
    const place = placeA.get();
    if (!place) { toast('Nothing to save', 'Enter a location at your end first'); return; }
    await saveQTH(place);
    window.QTH = place;
    toast('QTH saved', place.short + ' · ' + place.grid +
          ' — the propagation page uses this too');
  });

  const locBtn = document.getElementById('p-locate');
  if (locBtn) {
    locationAvailable().then(ok => { if (ok) locBtn.hidden = false; });
    locBtn.addEventListener('click', async () => {
      locBtn.textContent = 'locating…';
      try {
        const place = await locateMe();
        document.getElementById('p-a').value = place.short;
        placeA.set(place);
        await saveQTH(place);
        window.QTH = place;
        toast('Located', place.short + ' · ' + place.grid + ' — saved as your QTH');
      } catch (e) {
        toast('Could not locate you',
              (e && e.message ? e.message + '. ' : '') +
              'Type a place name or grid square instead.');
      }
      locBtn.textContent = 'locate me';
    });
  }
}

function radioHorizonKm(hMeters) {
  return 4.12 * Math.sqrt(Math.max(0, hMeters));      // 4/3 earth radius
}

function fresnel1(d1km, d2km, dkm, fMHz) {
  if (dkm <= 0 || fMHz <= 0) return 0;
  return 17.32 * Math.sqrt((d1km * d2km) / ((fMHz / 1000) * dkm));   // meters
}

function earthBulge(d1km, d2km) {
  return (d1km * d2km) / 17.0;                        // meters, k = 4/3
}

/* Single knife-edge diffraction loss, ITU-R P.526. `h` is how far the
   obstruction rises above the straight line between the antennas, in meters;
   negative means the path is clear over it. Without this the tool would quote
   a free-space budget over a blocked path and call it comfortable. */
function knifeEdgeLoss(hM, d1km, d2km, fMHz) {
  if (d1km <= 0 || d2km <= 0 || fMHz <= 0) return 0;
  const lambda = 299.792458 / fMHz;                   // meters
  const d1 = d1km * 1000, d2 = d2km * 1000;
  const v = hM * Math.sqrt((2 / lambda) * (1 / d1 + 1 / d2));
  if (v <= -0.78) return 0;
  return 6.9 + 20 * Math.log10(Math.sqrt((v - 0.1) ** 2 + 1) + v - 0.1);
}

async function calcPath() {
  if (!placeA || !placeB) return;
  /* Resolve anything typed but not yet committed, so pressing Analyse works
     without having to press Enter in the box first. */
  if (!placeA.get() && document.getElementById('p-a').value.trim()) await placeA.lookup();
  if (!placeB.get() && document.getElementById('p-b').value.trim()) await placeB.lookup();
  const A = placeA.get(), B = placeB.get();
  if (!A || !B) {
    document.getElementById('p-summary').innerHTML =
      '<span class="muted">Both ends need a location — a grid square (FN31pr), ' +
      'coordinates (41.71, -72.73), or a place name such as "Newington, CT".</span>';
    return;
  }
  window.PATH_READY = true;
  const f = num('p-f'), pw = num('p-pw'), sens = num('p-sens');
  const ahFt = num('p-ah'), bhFt = num('p-bh');
  const ag = num('p-ag'), bg = num('p-bg'), al = num('p-al'), bl = num('p-bl');
  const ahM = ahFt / M_FT, bhM = bhFt / M_FT;

  const toRad = d => d * Math.PI / 180;
  const dLat = toRad(B.lat - A.lat), dLon = toRad(B.lon - A.lon);
  const la1 = toRad(A.lat), la2 = toRad(B.lat);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(la1) * Math.cos(la2) * Math.sin(dLon / 2) ** 2;
  const dKm = 2 * EARTH_R * Math.asin(Math.min(1, Math.sqrt(h)));
  const y = Math.sin(dLon) * Math.cos(la2);
  const x = Math.cos(la1) * Math.sin(la2) - Math.sin(la1) * Math.cos(la2) * Math.cos(dLon);
  const bearing = (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;

  const horA = radioHorizonKm(ahM), horB = radioHorizonKm(bhM);
  const combined = horA + horB;

  const fspl = 32.44 + 20 * Math.log10(Math.max(f, 0.001)) + 20 * Math.log10(Math.max(dKm, 0.001));
  const ptxDbm = 10 * Math.log10(Math.max(pw, 0.0001) * 1000);
  const prx = ptxDbm + (ag + 2.15) + (bg + 2.15) - al - bl - fspl;
  const margin = prx - sens;

  const midF1 = fresnel1(dKm / 2, dKm / 2, dKm, f);
  const midBulge = earthBulge(dKm / 2, dKm / 2);

  const verdict = (ok, text, cls) =>
    '<span class="pill ' + cls + '">' + text + '</span>';
  const geoOk = dKm <= combined;

  document.getElementById('p-summary').innerHTML =
    '<div class="row" style="gap:1.4rem">' +
      '<span>Path <b>' + awayText(dKm, 1) + '</b></span>' +
      '<span>Bearing <b>' + bearing.toFixed(0) + '&deg;</b> out, ' +
        ((bearing + 180) % 360).toFixed(0) + '&deg; back</span>' +
      '<span>Smooth-earth horizon <b>' + combined.toFixed(1) + ' km</b> ' +
        '(' + horA.toFixed(1) + ' + ' + horB.toFixed(1) + ')</span>' +
      verdict(geoOk, geoOk ? 'inside the horizon' : 'past the horizon',
              geoOk ? 'good' : 'warn') +
    '</div>' +
    '<div class="row mt" style="gap:1.4rem" id="p-budget">' +
      '<span>Free-space loss <b>' + fspl.toFixed(1) + ' dB</b></span>' +
      '<span>Received <b>' + prx.toFixed(1) + ' dBm</b></span>' +
      '<span>Margin <b>' + margin.toFixed(1) + ' dB</b> ' +
        '<span class="muted tiny">if unobstructed</span></span>' +
    '</div>' +
    '<div class="small muted mt">First Fresnel zone is <b>' + midF1.toFixed(0) +
      ' m</b> across at the midpoint, and the earth itself bulges <b>' +
      midBulge.toFixed(1) + ' m</b> up there. Clearing 60% of that zone &mdash; ' +
      (0.6 * midF1).toFixed(0) + ' m &mdash; is what keeps a path behaving like free space.</div>';

  drawPath({dKm: dKm, f: f, ahM: ahM, bhM: bhM, terrain: null, loading: true});
  document.getElementById('p-notes').innerHTML =
    '<span class="muted">Fetching terrain…</span>';

  let profile = null;
  try {
    profile = await api('/api/terrain?' + new URLSearchParams({
      lat1: A.lat, lon1: A.lon, lat2: B.lat, lon2: B.lon, samples: 90}));
  } catch (e) { profile = null; }

  if (!profile || !profile.ok) {
    document.getElementById('p-notes').innerHTML =
      '<span class="muted">Terrain data is unavailable, so the figures above assume a ' +
      'smooth earth. A ridge in the way would not show here.</span>';
    drawPath({dKm: dKm, f: f, ahM: ahM, bhM: bhM, terrain: null});
    return;
  }

  /* Worst clearance against 60% of the first Fresnel zone. */
  const pts = profile.points;
  const tA = pts[0].elevation + ahM, tB = pts[pts.length - 1].elevation + bhM;
  let worst = null;
  pts.forEach(pt => {
    const d1 = pt.km, d2 = dKm - pt.km;
    if (d1 <= 0 || d2 <= 0) return;
    const los = tA + (tB - tA) * (d1 / dKm);
    const ground = pt.elevation + earthBulge(d1, d2);
    const f1 = fresnel1(d1, d2, dKm, f);
    const ratio = f1 > 0 ? (los - ground) / f1 : 99;
    if (worst === null || ratio < worst.ratio) {
      worst = {ratio: ratio, km: d1, ground: ground, los: los, f1: f1,
               elevation: pt.elevation};
    }
  });

  /* Free-space loss alone would call a blocked path comfortable, so the
     obstruction has to be costed and taken off the budget. */
  const obstruction = worst.ground - worst.los;
  const diffraction = knifeEdgeLoss(obstruction, worst.km, dKm - worst.km, f);
  const realPrx = prx - diffraction;
  const realMargin = realPrx - sens;

  const state = worst.ratio >= 0.6 ? ['line of sight clear', 'good']
    : worst.ratio > 0 ? ['grazing — obstruction inside the Fresnel zone', 'warn']
    : ['no line of sight — terrain in the way', 'bad'];
  const quality = realMargin >= 20 ? ['comfortable', 'good']
    : realMargin >= 10 ? ['workable', 'good']
    : realMargin > 0 ? ['marginal', 'warn'] : ['will not close', 'bad'];

  const budgetRow = document.getElementById('p-budget');
  if (budgetRow) budgetRow.innerHTML +=
    '<span>Diffraction <b>' + diffraction.toFixed(1) + ' dB</b></span>' +
    '<span>Actual margin <b>' + realMargin.toFixed(1) + ' dB</b></span>' +
    '<span class="pill ' + quality[1] + '">' + quality[0] + '</span>';

  document.getElementById('p-notes').innerHTML =
    '<div class="row" style="gap:1rem"><span class="pill ' + state[1] + '">' + state[0] + '</span>' +
    '<span class="small">Tightest point is <b>' + worst.km.toFixed(1) + ' km</b> along, ground at <b>' +
    worst.elevation.toFixed(0) + ' m</b>, clearing <b>' + (worst.ratio * 100).toFixed(0) +
    '%</b> of the first Fresnel zone.</span></div>' +
    '<div class="small muted mt">' +
    (worst.ratio >= 0.6
      ? 'Above 60% clearance the path behaves essentially as free space, so the margin above is the number that matters.'
      : worst.ratio > 0
        ? 'The straight line is clear but the ground intrudes into the Fresnel zone, costing <b>' +
          diffraction.toFixed(1) + ' dB</b> beyond free space. Raising either antenna is the usual fix.'
        : 'The ground stands <b>' + obstruction.toFixed(0) + ' m</b> above the straight line between ' +
          'the antennas, so nothing travels directly between them. What gets through is diffracted ' +
          'over the ridge, and that costs <b>' + diffraction.toFixed(1) + ' dB</b>' +
          (realMargin > 0
            ? ' — which this link can still afford, leaving ' + realMargin.toFixed(1) + ' dB in hand.'
            : ' — more than this link has to give. You would need about ' +
              Math.ceil(obstruction) + ' m more antenna height, a repeater, or more power.')) +
    ' Diffraction is a single knife-edge estimate (ITU-R P.526); real ridges are kinder or crueller ' +
    'depending on their shape. Terrain from ' + escapeHTML(profile.source) + '.</div>';

  drawPath({dKm: dKm, f: f, ahM: ahM, bhM: bhM, terrain: pts, worst: worst,
            tA: tA, tB: tB});
}

function drawPath(o) {
  const svg = document.getElementById('p-svg');
  if (!svg) return;
  const W = 900, H = 300, L = 52, R = 14, T = 18, B = 42;
  const px = km => L + (km / o.dKm) * (W - L - R);

  if (o.loading || !o.terrain) {
    const mid = (W + L) / 2;
    svg.innerHTML =
      '<line x1="' + L + '" y1="' + (H - B) + '" x2="' + (W - R) + '" y2="' + (H - B) +
        '" stroke="#8b98a5" stroke-width="1.5"/>' +
      '<line x1="' + L + '" y1="' + (H - B - 60) + '" x2="' + (W - R) + '" y2="' + (H - B - 40) +
        '" stroke="#ffb454" stroke-width="2" stroke-dasharray="6 4"/>' +
      '<text x="' + mid + '" y="' + (H / 2) + '" fill="#626e7b" font-size="12" ' +
        'text-anchor="middle" font-family="monospace">' +
        (o.loading ? 'fetching terrain…' : 'smooth earth — no terrain data') + '</text>';
    return;
  }

  const grounds = o.terrain.map((p, i) => {
    const d1 = p.km, d2 = o.dKm - p.km;
    return p.elevation + (d1 > 0 && d2 > 0 ? earthBulge(d1, d2) : 0);
  });
  const tops = o.terrain.map((p, i) => {
    const d1 = p.km, d2 = o.dKm - p.km;
    const los = o.tA + (o.tB - o.tA) * (d1 / o.dKm);
    return los + (d1 > 0 && d2 > 0 ? fresnel1(d1, d2, o.dKm, o.f) : 0);
  });
  const lo = Math.min(...grounds) - 15;
  const hi = Math.max(Math.max(...tops), o.tA, o.tB) + 15;
  const py = m => (H - B) - ((m - lo) / Math.max(1, hi - lo)) * (H - B - T);

  const groundPath = o.terrain.map((p, i) =>
    (i ? 'L' : 'M') + px(p.km).toFixed(1) + ',' + py(grounds[i]).toFixed(1)).join('');
  const fill = groundPath + 'L' + px(o.dKm) + ',' + (H - B) + 'L' + px(0) + ',' + (H - B) + 'Z';

  const upper = o.terrain.map((p, i) => {
    const d1 = p.km, d2 = o.dKm - p.km;
    const los = o.tA + (o.tB - o.tA) * (d1 / o.dKm);
    const r = d1 > 0 && d2 > 0 ? fresnel1(d1, d2, o.dKm, o.f) : 0;
    return (i ? 'L' : 'M') + px(p.km).toFixed(1) + ',' + py(los + r).toFixed(1);
  }).join('');
  const lower = o.terrain.slice().reverse().map((p, i) => {
    const d1 = p.km, d2 = o.dKm - p.km;
    const los = o.tA + (o.tB - o.tA) * (d1 / o.dKm);
    const r = d1 > 0 && d2 > 0 ? fresnel1(d1, d2, o.dKm, o.f) : 0;
    return 'L' + px(p.km).toFixed(1) + ',' + py(los - r).toFixed(1);
  }).join('');

  const worstX = px(o.worst.km);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map(fr =>
    '<text x="' + px(o.dKm * fr) + '" y="' + (H - B + 16) + '" fill="#626e7b" font-size="10" ' +
    'text-anchor="middle" font-family="monospace">' + (o.dKm * fr).toFixed(1) + ' km</text>').join('');
  const yLabels = [lo, (lo + hi) / 2, hi].map(m =>
    '<text x="' + (L - 6) + '" y="' + (py(m) + 4) + '" fill="#626e7b" font-size="10" ' +
    'text-anchor="end" font-family="monospace">' + m.toFixed(0) + '</text>').join('');

  svg.innerHTML =
    '<defs><clipPath id="plotclip"><rect x="' + L + '" y="' + T + '" width="' +
      (W - L - R) + '" height="' + (H - B - T) + '"/></clipPath></defs>' +
    '<g clip-path="url(#plotclip)">' +
    '<path d="' + upper + lower + 'Z" fill="rgba(57,211,216,.10)" stroke="#39d3d8" ' +
      'stroke-width="1" stroke-dasharray="4 4"/>' +
    '<path d="' + fill + '" fill="rgba(139,152,165,.18)" stroke="#8b98a5" stroke-width="1.5"/>' +
    '<line x1="' + px(0) + '" y1="' + py(o.tA) + '" x2="' + px(o.dKm) + '" y2="' + py(o.tB) +
      '" stroke="#ffb454" stroke-width="2"/>' +
    '<line x1="' + px(0) + '" y1="' + py(o.terrain[0].elevation) + '" x2="' + px(0) + '" y2="' +
      py(o.tA) + '" stroke="#58a6ff" stroke-width="2"/>' +
    '<line x1="' + px(o.dKm) + '" y1="' + py(o.terrain[o.terrain.length - 1].elevation) +
      '" x2="' + px(o.dKm) + '" y2="' + py(o.tB) + '" stroke="#58a6ff" stroke-width="2"/>' +
    '</g>' +
    '<line x1="' + worstX + '" y1="' + T + '" x2="' + worstX + '" y2="' + (H - B) +
      '" stroke="' + (o.worst.ratio >= 0.6 ? '#3fb950' : '#f85149') + '" stroke-dasharray="3 3"/>' +
    '<text x="' + worstX + '" y="' + (T + 12) + '" fill="' +
      (o.worst.ratio >= 0.6 ? '#3fb950' : '#f85149') + '" font-size="11" ' +
      'text-anchor="middle" font-family="monospace">' + (o.worst.ratio * 100).toFixed(0) + '% F1</text>' +
    '<line x1="' + L + '" y1="' + (H - B) + '" x2="' + (W - R) + '" y2="' + (H - B) +
      '" stroke="#2a3441"/>' + ticks + yLabels +
    '<text x="' + (L - 6) + '" y="' + (T + 4) + '" fill="#626e7b" font-size="10" ' +
      'text-anchor="end" font-family="monospace">m</text>' +
    '<text x="' + (L + 6) + '" y="' + (T + 12) + '" fill="#ffb454" font-size="11" ' +
      'font-family="monospace">line of sight</text>' +
    '<text x="' + (L + 6) + '" y="' + (T + 26) + '" fill="#39d3d8" font-size="11" ' +
      'font-family="monospace">first Fresnel zone</text>';
}

const pathGo = document.getElementById('p-go');
if (pathGo) {
  pathGo.addEventListener('click', calcPath);
  ['p-a', 'p-b', 'p-ah', 'p-bh', 'p-f'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.addEventListener('keydown', e => { if (e.key === 'Enter') calcPath(); });
  });
  ['p-pw', 'p-sens', 'p-ag', 'p-bg', 'p-al', 'p-bl'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.addEventListener(el.type === 'checkbox' ? 'change' : 'input', () => {
      if (window.PATH_READY) calcPath();
    });
  });
}

/* first paint. Every one of these is guarded on something it needs, because
   this script serves two benches now and the panes are split between them:
   an initialiser that assumes its own pane is present throws on the page it
   is not, and a throw at the top level takes every pane after it down with
   it - which is how the analyser stopped drawing when the sextant moved. */
if (document.getElementById('pane-path')) initPathPlaces();
openFromHash();
if (document.getElementById('s-svg')) drawSkip();
if (document.getElementById('r-svg')) drawReact();
if (document.getElementById('an-type')) {
  antennaFields(document.getElementById('an-type').value);
  calcAnt();
}
if (document.getElementById('pane-swr')) calcSWR();
if (document.getElementById('pane-db')) calcDb();

/* ------------------------------------------------------- RF exposure ----- */
/* The evaluation every station is required to have done. Numbers come from
   the server so the screen and the printed record can never disagree. */

const RF_MODES = [
  ['ssb', 'SSB voice, no processing'], ['ssb_proc', 'SSB voice, heavy processing'],
  ['am', 'AM voice'], ['fm', 'FM voice'], ['cw', 'CW'],
  ['rtty', 'RTTY / FSK'], ['digital', 'FT8, PSK, other digital'],
  ['carrier', 'Continuous carrier / tune'],
];

let rfRows = [];

function rfDefaultRow() {
  return {frequency_mhz: 14.200, pep_watts: 100, mode: 'ssb',
          transmit_fraction: 0.5, gain_dbd: 2.1, antenna: 'dipole at 35 ft',
          gain_source: 'entered',
          distance_uncontrolled_ft: 25, distance_controlled_ft: 10};
}

function renderRfRows() {
  const box = document.getElementById('rf-rows');
  if (!box) return;
  box.innerHTML = rfRows.map((r, i) =>
    '<div class="rf-row" data-i="' + i + '">' +
      '<div class="field"><label>MHz</label><input data-k="frequency_mhz" value="' + r.frequency_mhz + '"></div>' +
      '<div class="field"><label>PEP (W)</label><input data-k="pep_watts" value="' + r.pep_watts + '"></div>' +
      '<div class="field"><label>Mode</label><select data-k="mode">' +
        RF_MODES.map(([v, l]) => '<option value="' + v + '"' +
          (v === r.mode ? ' selected' : '') + '>' + l + '</option>').join('') +
      '</select></div>' +
      '<div class="field"><label>TX time %</label><input data-k="transmit_fraction_pct" value="' +
        Math.round(r.transmit_fraction * 100) + '"></div>' +
      '<div class="field"><label>Gain (dBd)</label><input data-k="gain_dbd" value="' + r.gain_dbd + '"></div>' +
      '<div class="field wide"><label>Antenna</label><input data-k="antenna" value="' +
        escapeHTML(r.antenna) + '"></div>' +
      '<div class="field"><label>Public (ft)</label><input data-k="distance_uncontrolled_ft" value="' +
        r.distance_uncontrolled_ft + '"></div>' +
      '<div class="field"><label>You (ft)</label><input data-k="distance_controlled_ft" value="' +
        r.distance_controlled_ft + '"></div>' +
      '<button class="btn sm ghost rf-del" title="remove this band">&times;</button>' +
      '<div class="rf-priv" data-priv="' + i + '"></div>' +
    '</div>').join('');

  box.querySelectorAll('.rf-row').forEach(row => {
    const i = +row.dataset.i;
    row.querySelectorAll('[data-k]').forEach(el => {
      const handler = () => {
        const k = el.dataset.k;
        if (k === 'gain_dbd') rfRows[i].gain_source = 'entered';
        if (k === 'antenna' || k === 'mode') rfRows[i][k] = el.value;
        else if (k === 'transmit_fraction_pct') rfRows[i].transmit_fraction = (+el.value || 0) / 100;
        else rfRows[i][k] = +el.value;
        /* The frequency decides what may be sent, and the mode decides
           whether what is selected is one of those things. Either one moving
           means the answer under the row is now out of date. */
        if (k === 'frequency_mhz' || k === 'mode' || k === 'pep_watts') showPrivilege(i);
      };
      el.addEventListener('input', handler);
      el.addEventListener('change', handler);
    });
    row.querySelector('.rf-del').addEventListener('click', () => {
      if (rfRows.length > 1) { rfRows.splice(i, 1); renderRfRows(); rfEvaluate(); }
    });
    showPrivilege(i);
  });
}

/* ---------- what may actually be sent here ----------

   ELMER holds 47 CFR 97.301 and 97.305 in full, so a mode list that offers
   every mode on every frequency is not neutral - it quietly suggests the
   operation is fine. Each option now says whether it is permitted where the
   row is tuned, for the license class on the profile.

   Nothing is disabled. A licensee may legitimately evaluate a station they
   cannot yet operate - a General planning an Extra segment, somebody working
   out what a club station needs - and blocking that would be wrong. But the
   record says so, on screen and on the printed sheet. */
const privCache = {};

async function showPrivilege(i) {
  const row = document.querySelector('.rf-row[data-i="' + i + '"]');
  if (!row) return;
  const note = row.querySelector('.rf-priv');
  const select = row.querySelector('select[data-k="mode"]');
  const mhz = +rfRows[i].frequency_mhz;
  if (!(mhz > 0)) { note.innerHTML = ''; return; }

  let d = privCache[mhz];
  if (!d) {
    try {
      d = await api('/api/privileges?mhz=' + encodeURIComponent(mhz));
    } catch (e) { return; }
    privCache[mhz] = d;
  }
  const byMode = {};
  d.modes.forEach(m => { byMode[m.key] = m; });

  /* The list itself carries the answer, so it is visible before a mode is
     chosen rather than only after. */
  select.querySelectorAll('option').forEach(opt => {
    const m = byMode[opt.value];
    const base = (RF_MODES.find(([v]) => v === opt.value) || [null, opt.value])[1];
    opt.textContent = base + (m && m.permitted === false ? '  \u2014 not permitted here' : '');
    opt.classList.toggle('not-permitted', !!(m && m.permitted === false));
  });

  const chosen = byMode[rfRows[i].mode];
  let html = '';
  if (!d.in_band) {
    html = '<span class="warntext">' + mhz + ' MHz is not in a US amateur band.</span> ' +
           (d.service
             ? 'It is <b>' + escapeHTML(d.service.label) + '</b> &mdash; ' +
               escapeHTML(d.service.who) + ' (' + escapeHTML(d.service.cite) +
               '). An amateur transmitter is not certified for it (47 CFR 95.335). '
             : '') +
           'The exposure limits still apply, and are still evaluated.';
  } else if (!d.known_class) {
    html = '<b>' + escapeHTML(d.band) + '</b> &mdash; add your callsign on the ' +
           'band plan page and ELMER can also say what your class may send here.';
  } else if (!d.allowed) {
    html = '<span class="warntext"><b>' + escapeHTML(d.band) + ':</b> a ' +
      escapeHTML(d.license_class) + ' licensee may not transmit on ' + mhz +
      ' MHz.</span> 47 CFR 97.301.';
  } else {
    html = '<b>' + escapeHTML(d.band) + '</b>, ' + escapeHTML(d.license_class) +
      ': ' + escapeHTML(d.terms) + '.';
    if (chosen && chosen.permitted === false) {
      html += ' <span class="warntext">' + escapeHTML(chosen.label) +
        ' is not one of them.</span>';
    }
    const pep = +rfRows[i].pep_watts;
    if (d.max_pep && pep > d.max_pep) {
      html += ' <span class="warntext">' + pep + ' W is over the ' + d.max_pep +
        ' W PEP limit here.</span>';
    }
    if (d.max_erp && pep > d.max_erp) {
      html += ' <span class="warntext">This segment is limited to ' + d.max_erp +
        ' W ERP.</span>';
    }
    if (d.channelised && !d.channel) {
      html += ' <span class="warntext">Not one of the five 60 m channels.</span>';
    } else if (d.channel) {
      html += ' ' + escapeHTML(d.channel.name) + '.';
    }
  }
  if (chosen && chosen.caution) {
    html += ' <span class="muted">' + escapeHTML(chosen.caution) + '.</span>';
  }
  note.innerHTML = html;
}

function rfStation() {
  return {callsign: (document.getElementById('rf-call') || {}).value || '',
          location: (document.getElementById('rf-loc') || {}).value || '',
          grid: (document.getElementById('rf-grid') || {}).value || ''};
}

async function rfEvaluate() {
  const out = document.getElementById('rf-out');
  if (!out) return;
  let data;
  try {
    const res = await fetch('/api/rf-exposure', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({station: rfStation(), cases: rfRows})});
    data = await res.json();
    if (!res.ok) {
      out.innerHTML = '<div class="notice" style="border-left-color:var(--red)">' +
        '<b>That is not a station ELMER will sign off.</b> ' +
        escapeHTML(data.error || 'Check the numbers entered.') + '</div>';
      return;
    }
  } catch (e) {
    out.innerHTML = '<span class="muted">Check the numbers entered.</span>'; return;
  }

  /* The owl, where it is earned. This is a limit somebody can exceed with a
     person standing in the field, and a license somebody can exceed with a
     transmitter - the two cases in this tool where a raised eyebrow is the
     correct response rather than a decoration. It is deliberately not on
     anything else here. */
  const stern = (!data.compliant || (data.privilege_warnings || []).length)
    ? '<img src="/static/owl-mind.png" alt="" class="stern-owl" ' +
      'title="worth stopping on">' : '';

  const overall = stern + (data.compliant
    ? '<span class="pill good">compliant at the distances entered</span>'
    : '<span class="pill bad">one or more positions exceed the limit</span>') +
    /* A green pill next to an operation the license does not allow would read
       as approval of the whole thing. It is not: this evaluates exposure. */
    ((data.privilege_warnings || []).length
      ? '<span class="pill bad">not permitted by this license</span>' : '');

  const seen = [];
  (data.warnings || []).forEach(w => { if (seen.indexOf(w) < 0) seen.push(w); });
  const warnBlock = seen.length
    ? '<div class="notice mt" style="border-left-color:var(--amber)">' +
      '<b>Check these before relying on it</b><ul style="margin:.35rem 0 0 1rem">' +
      seen.map(w => '<li>' + escapeHTML(w) + '</li>').join('') + '</ul></div>'
    : '';
  const gainNote = data.asserted_gain
    ? '<div class="tiny muted mt">Gain figures marked <b>as entered</b> have not ' +
      'been checked against any antenna. Design one in the Antennas tab and send ' +
      'it here to have the gain modelled instead.</div>'
    : '';

  out.innerHTML = '<div class="row" style="gap:1rem">' + overall +
    '<span class="small muted">' + escapeHTML(data.method.equation) +
    ' &middot; limits per 47 CFR 1.1310</span></div>' + warnBlock + gainNote +
    data.cases.map(c =>
      '<div class="panel tight mt">' +
        '<div class="spread"><b>' + escapeHTML(c.band) + ' &mdash; ' +
          c.frequency_mhz + ' MHz</b>' +
          '<span class="tiny mono muted">' + escapeHTML(c.antenna || '') + '</span></div>' +
        '<div class="tiny muted" style="margin:.25rem 0 .4rem">' +
          escapeHTML(c.mode_label) + ' &middot; duty ' + (c.duty_cycle * 100).toFixed(1) +
          '% &middot; average <b>' + c.average_watts + ' W</b> &middot; ' +
          c.gain_dbi.toFixed(2) + ' dBi <span class="pill ' +
          (c.gain_source === 'modelled' ? 'good' : '') + '">gain ' +
          (c.gain_source === 'modelled' ? 'modelled' : 'as entered') + '</span></div>' +
        '<table class="data"><thead><tr><th>Environment</th><th>Avg</th>' +
          '<th>Limit</th><th>At</th><th>Estimated</th><th>% of limit</th>' +
          '<th>Safe beyond</th><th></th></tr></thead><tbody>' +
        c.results.map(r =>
          '<tr><td class="small">' + escapeHTML(r.environment) + '</td>' +
          '<td class="mono tiny">' + r.averaging_minutes + ' min</td>' +
          '<td class="mono tiny">' + r.limit.toFixed(3) + '</td>' +
          '<td class="mono tiny">' + highFtText(r.distance_ft, 1) +
            (r.near_field ? '<span style="color:var(--amber)" title="inside the near field">&dagger;</span>' : '') + '</td>' +
          '<td class="mono tiny">' + (r.density === null ? '—' : r.density.toFixed(4)) + '</td>' +
          '<td class="mono tiny">' + (r.margin_ratio === null ? '—'
            : (r.margin_ratio * 100).toFixed(1) + '%') + '</td>' +
          '<td class="mono tiny">' + (r.compliance_distance_ft === null ? '—'
            : highFtText(r.compliance_distance_ft, 1)) + '</td>' +
          '<td><span class="pill ' + (r.compliant ? 'good' : 'bad') + '">' +
            (r.compliant ? 'pass' : 'exceeds') + '</span></td></tr>').join('') +
        '</tbody></table>' +
        (c.results.some(r => r.near_field)
          ? '<div class="tiny muted" style="margin-top:.4rem">&dagger; inside the near ' +
            'field at this frequency &mdash; the estimate is indicative, keep people further back.</div>'
          : '') +
      '</div>').join('') +
    /* The same words that go on the printed sheet. Somebody comparing this
       against a figure from elsewhere should be able to see which way it was
       built to err, and that a different method is not the same as this one
       being wrong. */
    '<div class="panel tight mt"><div class="panel-title">Where this ' +
      'evaluation errs</div><p class="small muted" style="margin:0">' +
      escapeHTML(data.method.conservatism || '') + '</p></div>';
}

async function rfDownload() {
  const btn = document.getElementById('rf-pdf');
  btn.disabled = true; btn.textContent = 'Building…';
  try {
    const res = await fetch('/api/rf-exposure/pdf', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({station: rfStation(), cases: rfRows})});
    if (!res.ok) throw new Error('status ' + res.status);
    /* Straight to the record, in the page. It is a document to sign and post
       in the shack, and finding it in a downloads folder was a trip out of
       ELMER on a machine that may have no way out of it. */
    location.href = (await res.json()).view;
  } catch (e) {
    toast('Could not build the PDF', 'See data/elmer.log');
  }
  btn.disabled = false; btn.textContent = 'Station record (PDF)';
}

function initRf() {
  if (!document.getElementById('rf-rows')) return;

  const qth = window.QTH || {};
  const loc = document.getElementById('rf-loc'), grid = document.getElementById('rf-grid');
  if (loc && !loc.value) loc.value = qth.short || qth.name || '';
  if (grid && !grid.value) grid.value = qth.grid || '';
  const call = document.getElementById('rf-call');
  if (call && window.CALLSIGN) call.value = window.CALLSIGN;
  rfRows = [rfDefaultRow()];
  renderRfRows();
  document.getElementById('rf-add').addEventListener('click', () => {
    rfRows.push(rfDefaultRow()); renderRfRows();
  });
  document.getElementById('rf-eval').addEventListener('click', rfEvaluate);
  document.getElementById('rf-pdf').addEventListener('click', rfDownload);
  if (call) call.addEventListener('change', () =>
    postJSON('/api/settings', {callsign: call.value}).catch(() => {}));

  /* An antenna handed over from the Lab's Antennas tab, which is on the other
     bench now. Applied after the pane is wired rather than instead of wiring
     it, and taken once: a row left lying about would turn up again in the
     next evaluation somebody opened, days later, as though they had entered
     it. */
  const handed = recall('rf.handoff', null);
  if (handed && handed.row) {
    remember('rf.handoff', null);
    rfRows = [handed.row];
    renderRfRows();
    selectTab('rf');
    history.replaceState(null, '', '#rf');
    const said = handed.said || {};
    toast(said.title || 'Sent to RF exposure', said.text || '');
    if (said.warn) setTimeout(() => toast('Worth knowing', said.warn, 9000), 600);
  }
  rfEvaluate();
}
if (document.getElementById('pane-rf')) initRf();

/* ---------- what to put up, and how ----------

   The calculator answers "how long is a dipole for 14.2 MHz", which is the
   easy half of the question a new licensee is actually asking. This asks the
   other half - what should I put up, how high, which way round - and then sets
   the calculator to that answer so the dimensions come out of it.

   Reached from the band plan: clicking a segment there arrives here with the
   frequency and the intended use already in the address. */

/* Re-ask about the antenna now selected, but only if advice is already on
   screen: somebody who has not asked for it should not have it appear because
   they browsed the list. */
/* Where the feed matches, by height. A dipole is 73 ohms in free space and
   something else at every height over the ground - 22 ohms at a tenth of a
   wave, 50 near 0.16, a 98 ohm high point at 0.35, back through 73 at half a
   wave. The ideal height is worth knowing; so are the heights the garden can
   actually reach where the match happens to be good, which is what this
   lists. Perfect-ground figures: real ground damps the swings. */
/* Where else the wire is resonant. This is the whole case for an end-fed -
   a 40 m one is a four-band antenna and a 30 m one is not, and it is the
   same wire cut differently - and the usual surprise for a dipole, which
   gives 15 m from 40 and not 20. The page had neither.

   The multiples that land between bands are shown as well as the ones that
   land in them, because "nothing until 6 m" is the answer somebody needs
   before they cut, not after. */
/* The antenna that is up, on the band asked about (adapt.py): the ways to
   get it there with what each gives up, the modes that then close the path
   now and after dark, and the other bands where it already works. A dead
   end is never the answer - there is always a way, a mode or a band. */
const VERDICT_PILL = {solid: 'good', workable: 'good', marginal: 'warn', short: 'bad', closed: 'bad'};
function adaptHTML(a) {
  if (!a || !a.ways || !a.ways.length) return '';
  const cost = db => db >= -0.5 ? 'nothing to speak of' : 'about ' + Math.abs(db).toFixed(0) + ' dB';
  const where = a.target
    ? (a.target.said ? escapeHTML(a.target.said) + ', about ' : 'about ') +
      awayText(a.target.km) + (a.target.said ? '' : ' (from what you want to do - type a place above to be exact)')
    : '';
  const modes = (a.modes || []).map(m =>
    '<tr><td>' + escapeHTML(m.label) + '</td>' +
    '<td><span class="pill ' + (VERDICT_PILL[m.now] || '') + '">' + m.now + '</span></td>' +
    '<td><span class="pill ' + (VERDICT_PILL[m.night] || '') + '">' + m.night + '</span></td></tr>').join('');
  const bands = (a.bands || []).map(b =>
    '<li><b>' + escapeHTML(b.band.replace(/(\d)m$/, '$1 m')) + '</b> ' +
    (b.as_is ? 'as it is' : 'adapted, ' + cost(b.cost_db) + ' down') + ' &mdash; ' +
    b.modes.map(m => escapeHTML(m.mode) + ' ' + m.verdict).join(', ') + ', now.</li>').join('');
  const want = escapeHTML(a.want.band.replace(/(\d)m$/, '$1 m'));
  const cut = escapeHTML(a.cut.band.replace(/(\d)m$/, '$1 m'));
  return '<div class="nvis mt" id="an-adapt"><div class="panel-title" style="margin:0 0 .3rem">' +
      'Your ' + cut + ' antenna on ' + want + '</div>' +
    '<ul class="facts small">' + a.ways.map(w =>
      '<li><b>' + escapeHTML(w.lead) + '</b> ' + escapeHTML(w.text) +
      ' <span class="muted">Gives up ' + cost(w.loss_db) + '.</span></li>').join('') + '</ul>' +
    (modes
      ? '<div class="small" style="margin-top:.5rem">To ' + where + ', with the best of these (' +
        cost(a.best_loss_db) + ' down), in the modes your license allows on ' + want + ':</div>' +
        '<table class="facts small"><thead><tr><th></th><th>now</th><th>after dark</th></tr></thead><tbody>' +
        modes + '</tbody></table>' +
        '<div class="tiny muted">A compromise antenna costs decibels, and the modes that need fewer ' +
        'make up for it: CW wants about 7 dB less than SSB, FT8 about 28.</div>'
      : '') +
    (bands
      ? '<div class="small" style="margin-top:.5rem">Or, to the same place, where your antenna works ' +
        'now:</div><ul class="facts small">' + bands + '</ul>'
      : '') +
    '<div class="tiny muted" style="margin-top:.4rem">The figures are starting points from standard ' +
      'approximations - a short antenna\u2019s radiation resistance against a coil of Q 200 and a ' +
      'handful of radials - to wind and trim from, not measurements. The dimensions below are a ' +
      'full-size ' + want + ' antenna, for building one.</div></div>';
}

function harmonicsHTML(d) {
  const rows = d.harmonics || [];
  if (!rows.length) return '';
  const line = r =>
    '<tr' + (r.band ? '' : ' class="muted"') + '>' +
      '<td class="mono">&times;' + r.n + '</td>' +
      '<td class="mono">' + r.mhz.toFixed(3) + ' MHz</td>' +
      '<td>' + (r.band
        ? '<b>' + escapeHTML(r.band) + '</b>' +
          (r.near_edge ? ' <span class="pill warn tiny">high in the band</span>' : '')
        : 'between bands') + '</td>' +
    '</tr>';
  const edgy = rows.some(r => r.band && r.near_edge);
  return '<div class="panel-title" style="margin-top:.6rem">Where else it is resonant</div>' +
    '<table class="facts small">' + rows.map(line).join('') + '</table>' +
    (d.harmonic_words ? '<p class="small">' + escapeHTML(d.harmonic_words) + '</p>' : '') +
    '<p class="tiny muted">A real wire’s harmonics sit near the multiples rather than ' +
    'on them: the end effect that shortens the fundamental counts for less as the wire ' +
    'gets electrically longer, so the higher ones creep up. Cut at the bottom of the band ' +
    'and they land inside the higher ones; cut at the top and they can fall off the end.' +
    (edgy ? ' <b>One of these already sits in the top half of its band</b> — that is ' +
      'the one the creep carries out, so cut the wire a little long and check it with an ' +
      'analyser before trusting it.' : '') + '</p>';
}


function matchingHeightsHTML(d) {
  const rows = d.heights || [];
  if (!rows.length) return '';
  const WORD = {match: '50 \u03a9 match', natural: 'natural 73 \u03a9',
                peak: 'high point', dip: 'dip'};
  const near = rows.filter(r => r.reachable), far = rows.filter(r => !r.reachable);
  const line = r => '<tr class="' + (r.reachable ? '' : 'far') + '">' +
    '<td class="mono">' + r.ft + ' ft</td><td class="mono">' + r.wavelengths.toFixed(2) + ' \u03bb</td>' +
    '<td class="mono">' + r.ohms + ' \u03a9</td><td class="mono">SWR ' + r.swr.toFixed(1) + '</td>' +
    '<td>' + WORD[r.what] + (r.what === 'match' ? ' \u2014 coax matches it with nothing in between' : '') + '</td></tr>';
  /* A V droops its way to 50 ohms on its own: at about 45 degrees the
     free-space figure is 50 already, the ground moves it a few either way,
     and there is no height where the match is worth choosing. An empty
     landmark table would read as a gap, so it says so instead. */
  const anywhere = d.match_anywhere
    ? '<p class="tiny muted">At this droop the V is about ' + d.free_space_ohms +
      '&nbsp;&Omega; in free space, so the coax matches it at <b>any</b> height ' +
      '&mdash; which is why 45&deg; is the angle people tie. There is no match ' +
      'height to pick; hang it for the angle you want and let the SWR be.</p>'
    : '';
  return '<div class="panel-title" style="margin-top:.9rem">The feed and the angle, against height</div>' +
    heightGraphSVG(d) +
    '<div class="panel-title" style="margin-top:.6rem">Heights where the feed does something</div>' +
    '<table class="facts small heights">' + near.map(line).join('') +
    (far.length && near.length
      ? '<tr class="far sep"><td colspan="5">'
        + (d.reach_assumed
           /* Nothing was said about the site, so this is not the site's
              ruling - it is the plain fact that most gardens stop around
              the top of a tall tree. The heights above it are real and
              somebody has them; they are a tower, a silo, a rooftop, and
              they are not a choice this reader has unless they say so. */
           ? 'above ' + Math.round(d.reach_ft) + ' ft - a tower, a silo or a rooftop, '
             + 'and not what most people can hang. Say where the wire is going and '
             + 'the table follows it.'
           : 'beyond what the site allows')
        + '</td></tr>'
      : '') +
    far.slice(0, 3).map(line).join('') + '</table>' + anywhere +
    '<p class="tiny muted">The feedpoint swings with height because the wire sees its own ' +
    'reflection in the ground; the period is half a wavelength. These heights are the textbook\'s, over ' +
    'perfect ground; the curve above is drawn over average ground, where the swings are smaller and the ' +
    'resistance does not fall toward nothing near the ground - a real yard reflects only part of the wave ' +
    'and absorbs some, and near the ground its loss adds more resistance still. None of these is a height to stop at: ' +
    'the worst of them costs half a decibel of match, and the angle the wire fires at is worth ' +
    'far more than that, sending and receiving alike. The pattern at your height is drawn below.</p>';
}

/* The graph: feedpoint resistance over average ground (solid, left axis),
   the perfect-ground textbook beside it (dotted) - which falls toward nothing
   near the ground, as no real yard does - and takeoff angle (dashed, right
   axis) against height in feet, the 50 ohm line, the height
   to aim for, and the ground the site cannot reach shaded. The point of it
   is the shape - the resistance wobbles within a decibel of 50 while the
   angle falls from the zenith to where DX is - so the reader sees why the
   advice takes the height and lets the SWR be. */
function heightGraphSVG(d) {
  const pts = d.height_curve || [];
  if (pts.length < 4) return '';
  const W = 520, H = 200, L = 40, R = 40, T = 12, B = 26;
  const x0 = pts[0].ft, x1 = pts[pts.length - 1].ft;
  const X = ft => L + (ft - x0) / (x1 - x0) * (W - L - R);
  const ohmsMax = 110, Y = o => T + (1 - o / ohmsMax) * (H - T - B);
  const Ya = a => T + (1 - a / 90) * (H - T - B);
  const rLine = pts.map((p, i) => (i ? 'L' : 'M') + X(p.ft).toFixed(1) + ',' + Y(p.ohms).toFixed(1)).join(' ');
  const tLine = pts[0].ohms_perfect != null
    ? pts.map((p, i) => (i ? 'L' : 'M') + X(p.ft).toFixed(1) + ',' + Y(p.ohms_perfect).toFixed(1)).join(' ')
    : '';
  /* Where the real-ground curve crosses 50 ohms, found on the curve drawn,
     so the mark sits on the line it names. */
  const matches = [];
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 1], b = pts[i];
    if ((a.ohms - 50) * (b.ohms - 50) <= 0 && a.ohms !== b.ohms) {
      const t = (50 - a.ohms) / (b.ohms - a.ohms);
      matches.push({ft: Math.round(a.ft + t * (b.ft - a.ft)), takeoff: Math.round(a.takeoff + t * (b.takeoff - a.takeoff))});
    }
  }
  const aLine = pts.map((p, i) => (i ? 'L' : 'M') + X(p.ft).toFixed(1) + ',' + Ya(p.takeoff).toFixed(1)).join(' ');
  const aim = d.height_ft && d.height_ft >= x0 && d.height_ft <= x1 ? X(d.height_ft) : null;
  const reach = d.reach_ft && d.reach_ft < x1 ? X(Math.max(d.reach_ft, x0)) : null;
  const ticks = [];
  const stepFt = x1 - x0 > 200 ? 50 : x1 - x0 > 80 ? 20 : x1 - x0 > 30 ? 10 : 5;
  for (let f = Math.ceil(x0 / stepFt) * stepFt; f <= x1; f += stepFt) ticks.push(f);
  return '<svg class="heightgraph" viewBox="0 0 ' + W + ' ' + H + '" role="img" ' +
      'aria-label="feedpoint resistance and takeoff angle against height">' +
    (reach !== null ? '<rect x="' + reach.toFixed(1) + '" y="' + T + '" width="' + (W - R - reach).toFixed(1) +
      '" height="' + (H - T - B) + '" class="unreach"/>' : '') +
    '<line x1="' + L + '" y1="' + Y(50).toFixed(1) + '" x2="' + (W - R) + '" y2="' + Y(50).toFixed(1) + '" class="fifty"/>' +
    '<text x="' + (L + 3) + '" y="' + (Y(50) - 3).toFixed(1) + '" class="lbl">50 \u03a9</text>' +
    (tLine ? '<path d="' + tLine + '" class="ohms" style="stroke-dasharray:1.5 3;opacity:.55"/>' : '') +
    '<path d="' + rLine + '" class="ohms"/>' +
    '<path d="' + aLine + '" class="angle"/>' +
    (aim !== null ? '<line x1="' + aim.toFixed(1) + '" y1="' + T + '" x2="' + aim.toFixed(1) + '" y2="' + (H - B) + '" class="aim"/>' +
      '<text x="' + (aim + 4).toFixed(1) + '" y="' + (T + 10) + '" class="lbl aimlbl">aim: ' + d.height_ft + ' ft</text>' : '') +
    matches.slice(0, 2).map(r =>
      '<circle cx="' + X(r.ft).toFixed(1) + '" cy="' + Y(50).toFixed(1) + '" r="3.5" class="mark"/>' +
      '<text x="' + (X(r.ft) + 5).toFixed(1) + '" y="' + (Y(50) + 12).toFixed(1) + '" class="lbl">match ' + r.ft + ' ft, ' + r.takeoff + '\u00b0 up</text>').join('') +
    (tLine ? '<text x="' + (L + 3) + '" y="' + (H - B - 4) + '" class="lbl">solid: average ground \u00b7 dotted: perfect ground, the textbook</text>' : '') +
    ticks.map(f => '<text x="' + X(f).toFixed(1) + '" y="' + (H - 8) + '" class="tick">' + f + '</text>').join('') +
    '<text x="' + (W / 2) + '" y="' + (H - 0) + '" class="tick" style="font-weight:700">height, ft</text>' +
    '<text x="2" y="' + (Y(100) + 4).toFixed(1) + '" class="tick ohmlbl">100 \u03a9</text>' +
    '<text x="2" y="' + (Y(0) + 4).toFixed(1) + '" class="tick ohmlbl">0 \u03a9</text>' +
    '<text x="' + (W - R + 4) + '" y="' + (Ya(90) + 4).toFixed(1) + '" class="tick angle">90\u00b0</text>' +
    '<text x="' + (W - R + 4) + '" y="' + (Ya(0) + 4).toFixed(1) + '" class="tick angle">0\u00b0</text>' +
    '<text x="' + (W - R + 4) + '" y="' + (Ya(45) + 4).toFixed(1) + '" class="tick angle">lobe</text>' +
    '</svg>';
}

/* What the power asks of the parts. Led with the thing people get wrong,
   because they do: a thicker element does not need more power. */
/* A bought whip has no length to cut, but it has a stinger to slide, and the
   maker printed a chart. Shown for the single whip and for the pair - the
   whip is the same either side of the mount. */
function tuningHTML(d) {
  const t = d.tuning;
  if (!t) return '';
  return '<div class="panel-title" style="margin-top:.9rem">Where to start the whip</div>' +
    '<p class="small">Lakeview\'s chart for the <b>' + escapeHTML(t.model) + '</b> (' +
    escapeHTML(t.band) + ' Hamstick) puts the exposed stainless whip at about <b>' +
    t.inches.toFixed(1) + '&nbsp;in</b> for ' + d.mhz + '&nbsp;MHz, moving about ' +
    Math.abs(t.per_100khz).toFixed(1) + '&nbsp;in per 100&nbsp;kHz &mdash; shorter for higher' +
    (t.pair ? ', on both whips alike' : '') + '. The chart runs ' + t.chart_low + '&ndash;' +
    t.chart_high + '&nbsp;MHz and ELMER does not read past its edge.</p>' +
    '<p class="small muted">' + escapeHTML(t.note) + '</p>' +
    (!t.pair && t.match_pf
      ? '<p class="small muted">Will not come under 1.5:1 on the vehicle? The same sheet\'s ' +
        'answer is a 1000&nbsp;V capacitor from feedpoint to ground, about <b>' +
        t.match_pf[0] + '&ndash;' + t.match_pf[1] + '&nbsp;pF</b> on ' + escapeHTML(t.band) +
        ', measured on a center-loaded whip clear of surroundings; recheck resonance after, ' +
        'because the match moves it.</p>'
      : '');
}

function powerHTML(d) {
  const p = d.power;
  if (!p || !p.items || !p.items.length) return '';
  return '<div class="panel-title" style="margin-top:.9rem">What ' + p.watts + ' W asks of it</div>' +
    '<ul class="facts small">' + p.items.map(t => '<li>' + escapeHTML(t) + '</li>').join('') +
    '<li>The people nearby: <a href="#" data-rf-handoff>check the RF exposure at ' + p.watts + ' W</a>.</li></ul>';
}

function refreshAdvice() {
  const box = document.getElementById('an-advice');
  if (!box || box.hidden) return;
  /* Still an evaluation of the antenna on screen, when it is somebody's:
     chosen by hand, or at a height they typed. A slider moved on a V from
     the Band Plan re-asked as a suggestion, which sends no height - so the
     answer fell back on the small lot's usual 22 ft and told somebody with
     a 40 ft support "what fits here is 22 ft", beside their own 45. */
  const theirs = anTypeByHand || !anHeightSuggested;
  antennaAdvice(num('an-f'), document.getElementById('an-use').value,
                document.getElementById('an-type').value, theirs ? 'evaluate' : true);
}

/* Whether the operator may key up where this antenna is being cut for.
   ELMER holds 97.301 in full and the RF exposure tab already refuses a
   frequency this license has no business on - and the antenna calculator, the
   one place that hands over a length somebody cuts wire to, never asked. A
   dipole for 3.885 is eleven feet shorter than one for the only part of 80 m
   a Technician may use, so the silence did not merely fail to warn: it gave
   out the wrong number with confidence.

   The class comes from the profile, and a profile is a setting, and settings
   drift. Somebody who upgraded and never went back to change it is at least
   as likely as somebody who has forgotten the rules, and a program that
   assumes the second is wrong about half the people it corrects. So the
   notice names the class it is judging by, and offers to judge by another -
   which changes this evaluation and not the profile, because guessing at
   somebody's license and then writing it down would be worse than either. */
/* Whether the number in the height box is ELMER's suggestion or a height
   somebody measured. It matters because a height only means anything as a
   fraction of a wavelength: 35 ft is half a wave on 20 m and a seventh of one
   on 80. A suggestion made for one band is meaningless on another and has to
   follow the frequency; a measured height is a fact about somebody's garden
   and must not be touched. Guiding a build on a height that belongs to a band
   nobody is on is how the tool ends up describing an antenna that does not
   exist. */
let anHeightSuggested = false;

let anAsClass = null;             // null means "whatever the profile says"
let anClassFrom = '';             // and where that came from, for the notice

async function antennaPrivilege(mhz) {
  const box = document.getElementById('an-advice');
  if (!box || box.hidden) return;
  const gone = document.getElementById('an-priv');
  if (gone) gone.remove();
  let d;
  try {
    d = await api('/api/privileges?mhz=' + encodeURIComponent(mhz) +
                  (anAsClass ? '&class=' + encodeURIComponent(anAsClass) : ''));
  } catch (err) { return; }
  // Nothing to say when the license is unknown, the frequency is outside the
  // amateur bands entirely, or the answer is simply yes.
  if (!d.license_class || !d.in_band || d.allowed) return;

  /* Where the class being judged by came from. Getting this wrong is how a
     warning loses its authority: told "as a Technician" by a page they
     reached while reading the Extra plan, an operator learns that the
     program is guessing. */
  const where = got => {
    if (anClassFrom === 'bandplan') {
      return 'Carried over from the band plan, which you were reading as ' +
             escapeHTML(got.license_class) + '.';
    }
    if (anClassFrom === 'here') {
      return 'You picked this here' +
             (got.profile_class && got.profile_class !== got.license_class
               ? '; your profile says ' + escapeHTML(got.profile_class) : '') +
             '.';
    }
    return 'Taken from your profile.';
  };

  const segs = (d.band_segments || []).map(seg =>
    '<b>' + seg.low.toFixed(3) + '&ndash;' + seg.high.toFixed(3) + '</b>' +
    (seg.terms ? ' (' + escapeHTML(seg.terms) + ')' : '')).join(', ');
  const options = (d.classes || []).map(c =>
    '<option value="' + escapeHTML(c) + '"' +
    (c === d.license_class ? ' selected' : '') + '>' + escapeHTML(c) +
    '</option>').join('');

  box.insertAdjacentHTML('afterbegin',
    '<div id="an-priv" class="notice" style="margin-bottom:.7rem">' +
      '<b>' + mhz + ' MHz is not yours to transmit on as a ' +
      escapeHTML(d.license_class) + '.</b> ' +
      (segs ? 'On ' + escapeHTML(d.band) + ' that class has ' + segs + '. '
            : 'That class has nothing on ' + escapeHTML(d.band) + '. ') +
      (d.suggest_mhz
        ? '<button class="btn sm" id="an-priv-go">Work it out for ' +
          d.suggest_mhz + ' instead</button> '
        : '') +
      '<label class="tiny" style="margin-left:.4rem">judging as ' +
        '<select id="an-priv-class" class="mono">' + options + '</select>' +
      '</label>' +
      '<div class="tiny muted" style="margin-top:.35rem">' + where(d) +
        ' Changing it here changes this evaluation and not the profile.</div>' +
    '</div>');

  const pick = document.getElementById('an-priv-class');
  if (pick) pick.addEventListener('change', () => {
    anAsClass = pick.value;
    anClassFrom = 'here';
    antennaPrivilege(mhz);
  });
  const go = document.getElementById('an-priv-go');
  if (go) go.addEventListener('click', () => {
    const f = setFrequency('an-f', d.suggest_mhz);
    f.dispatchEvent(new Event('change', {bubbles: true}));
    antennaAdvice(d.suggest_mhz, document.getElementById('an-use').value,
                  document.getElementById('an-type').value, true);
  });
}

async function antennaAdvice(mhz, use, kind, quiet) {
  const box = document.getElementById('an-advice');
  if (!box) return;
  let d;
  try {
    d = await api('/api/antenna-advice?' + new URLSearchParams(
      Object.entries({mhz: mhz, use: use || '', kind: kind || '',
                      site: anSiteValue(), floor: anFloorValue(),
                      /* The droop the slider is actually set to. A V's legs
                         lower its free-space resistance and hang the wire
                         below its apex, so the heights table is its own and
                         not a flat dipole's - and it follows the angle
                         somebody is going to tie, so they can set it on the
                         ground and deploy knowing what to expect. */
                      droop: kind === 'invertedv' ? antAngle() : '',
                      /* A terminated wire's length, which is the operator's
                         to choose - so whether it fits the lot is theirs to
                         know. Other wires are cut to the band. */
                      length: isTw(kind) ? Math.max(20, num('an-len') || TW_DEFAULTS[kind].len) : '',
                      ends: isTw(kind) ? twEnds() : '',
                      watts: num('an-pw') > 0 ? num('an-pw') : '',
                      /* Evaluate sends the height on screen, to be judged
                         beside ELMER's - never replaced by it. */
                      height: quiet === 'evaluate' && num('an-h') > 0 ? num('an-h') : '',
                      /* The antenna that is up, if it is cut for another band,
                         and where the operator is trying to reach. */
                      cut: ADAPTABLE.includes(kind) ? ((document.getElementById('an-cut') || {}).value || '') : '',
                      to: ((document.getElementById('an-to') || {}).value || '').trim(),
                      class: anAsClass || '',
                      conductor: (document.getElementById('an-cond') || {}).value || ''})
        .filter(([, v]) => v !== '')));
  } catch (e) { return; }

  /* Set the calculator to the recommendation, so the dimensions below are the
     dimensions of the thing being recommended rather than of whatever was
     there before - unless the antenna was the question. Somebody who picked a
     full-wave loop and asked about it should not find the selector quietly
     changed to "dipole" underneath them. */
  if (!quiet) {
    document.getElementById('an-type').value = d.type;
    setFrequency('an-f', d.mhz);
    const h = document.getElementById('an-h');
    if (h) { h.value = d.height_ft; anHeightSuggested = true; }
    const nvis = document.getElementById('an-nvis');
    if (nvis) nvis.checked = !!d.nvis;
    const useSel = document.getElementById('an-use');
    if (useSel) useSel.value = d.use;
    antennaFields(d.type);
    calcAnt();
  } else if (d.mhz && Math.abs(num('an-f') - d.mhz) > 1e-6) {
    /* Whatever else is left alone, the frequency is the question. Evaluating
       the Band Plan's antenna kept everything on the form, the frequency
       included - so the advice spoke of 160 m while the dimensions, the
       drawing and the pattern were a 20 m wire at the Lab's default 14.200. */
    setFrequency('an-f', d.mhz);
    if (quiet !== 'evaluate' && anHeightSuggested && d.height_ft) {
      const h = document.getElementById('an-h');
      if (h) h.value = d.height_ft;
    }
    calcAnt();
  } else if (quiet !== 'evaluate' && anHeightSuggested && d.height_ft) {
    /* Quiet means "leave the operator's numbers alone", and this one is not
       theirs - ELMER put it there for a different band. Leaving it would have
       the reach, the pattern and the takeoff angle all answering about an
       antenna nobody has. */
    const h = document.getElementById('an-h');
    if (h && String(h.value) !== String(d.height_ft)) {
      h.value = d.height_ft;
      calcAnt();
    }
  }

  box.hidden = false;
  /* Say what the frequency is before saying what to build for it. Guessing
     from the band alone once produced "146.52, so you must want repeaters",
     which is wrong twice over: it is the national simplex calling channel, and
     a repeater there would be a faux pas. */
  const ctx = d.context;
  const said = ctx
    ? '<div class="advice-ctx"><b>' + d.mhz + ' MHz</b> is ' +
      (ctx.point ? '' : 'in ') + escapeHTML(ctx.label) + ' on ' +
      escapeHTML(ctx.band) + '. Taking it that you want <b>' +
      escapeHTML(d.use_label.toLowerCase()) + '</b> &mdash; change that below ' +
      'if not.</div>'
    : '<div class="advice-ctx">' + d.mhz + ' MHz is not in a US amateur band, ' +
      'so this assumes <b>' + escapeHTML(d.use_label.toLowerCase()) + '</b>.</div>';

  antennaPrivilege(d.mhz);
  /* Evaluating a setup: the operator's height said plainly beside ELMER's,
     with the reason, and ELMER's offered rather than imposed. The height in
     the box may be the most anybody can get up there; a suggestion that
     overwrote it answered a question nobody asked. */
  const yours = d.yours
    ? '<div class="nvis mt" id="an-yours"><b>Your setup.</b> ' + escapeHTML(d.yours.words) +
      (!d.yours.close && d.yours.suggested_ft
        ? ' <button class="btn sm ghost" type="button" data-use-height="' + d.yours.suggested_ft + '">Use ' +
          d.yours.suggested_ft + ' ft instead</button>'
        : '') + '</div>'
    : '';
  box.innerHTML =
    '<div class="advice-head">' +
      '<b>' + escapeHTML(d.title) + '</b>' +
      '<span class="tiny muted">' + d.mhz + ' MHz &middot; ' +
        escapeHTML(d.use_label) + ' &middot; wavelength ' + d.wavelength_ft +
        ' ft</span>' +
    '</div>' + said + adaptHTML(d.adapt) + yours +
    '<div class="grid cols-2" style="gap:.9rem;margin-top:.5rem">' +
      '<div>' + d.why.map(w => '<p class="small">' + escapeHTML(w) + '</p>').join('') +
        /* A flat has no height to aim for - the wire starts at the window and
           slopes down - and "0 ft" there is a number standing where a sentence
           belongs. A vehicle likewise: the roof is the height. */
        '<p class="small"><b>' + (d.reality && d.reality.floor
            ? 'Height: the rail on the ' + d.reality.floor + (['th', 'st', 'nd', 'rd'][(d.reality.floor % 100 >> 3 ^ 1) && d.reality.floor % 10] || 'th') +
              ' floor, about ' + d.reality.floor_ft + ' ft above the street.'
            : d.reality && d.reality.max_ft === 0
            ? 'Height: the window or rail you start from, and the slope down from it does the rest.'
            : d.reality && d.reality.site === 'mobile'
              ? 'Height: the roof of the vehicle.'
            : d.reality && d.reality.site === 'aircraft'
              ? "Height: the aircraft's - what it buys is the horizon."
            : d.reality && d.reality.site === 'boat'
              ? 'Height: the stay or the whip, standing on the sea.'
            : d.reality && d.reality.floors
              ? 'Height: the roof of ' + d.reality.floors + ' floor' + (d.reality.floors === 1 ? '' : 's') +
                ' and a short mast, about ' + d.reality.max_ft + ' ft.'
              : 'Height to aim for: ' + d.height_ft + ' ft.') + '</b> ' +
        escapeHTML(d.feedline) + '</p>' +
        matchingHeightsHTML(d) + harmonicsHTML(d) + tuningHTML(d) + powerHTML(d) + '</div>' +
      '<div><div class="panel-title">What usually goes wrong</div>' +
        '<ul class="facts small">' +
        d.watch.map(w => '<li>' + escapeHTML(w) + '</li>').join('') + '</ul>' +
        /* "Instead:" told the reader to do the other thing. It is not an
           instead, it is the runner-up and the conditions under which it
           wins - and labelling it as a replacement made the page look like
           it was recommending two antennas at once. */
        (d.alternative ? '<p class="small muted"><b>Second choice:</b> ' +
          escapeHTML(d.alternative) + '</p>' : '') +
      '</div>' +
    '</div>' +
    /* Whether the antenna somebody chose suits what they said they are doing.
       Not to overrule them - one mast and one wire is a real constraint - but
       the mismatch is the thing worth knowing, and it is nearly always
       polarisation or takeoff angle rather than anything exotic. */
    (d.fit && d.fit.note
      ? '<div class="' + (d.fit.verdict === 'wrong shape' ? 'watchout' : 'nvis') +
        '" style="margin-top:.7rem"><b>' + escapeHTML(d.fit.verdict) +
        ' for ' + escapeHTML(d.use_label.toLowerCase()) + '.</b> ' +
        escapeHTML(d.fit.note) + '</div>'
      : '') +
    /* The point of the page is not a set of plans. It is a baseline honest
       enough to depart from, so it says which way to depart. */
    /* What is actually possible where somebody lives. "Half a wavelength up"
       is 69 ft on 40m: a mast on a farm and a daydream in a flat, and printing
       it at somebody in a flat is not advice, it is a door closing. */
    /* Whether it fits lengthwise. The site's heights were always here; its
       length was not, and 250 ft of wire went onto a small lot unremarked. */
    /* A short lot is a problem to solve, not a verdict: the heading says
       what the box is for, and each way leads with what to do, in bold. */
    (d.fit && !d.fit.fits && !d.adapt
      ? '<div class="nvis mt"><b>Making it fit.</b> ' + escapeHTML(d.fit.words) +
        '<ul class="facts small">' +
        (d.fit.instead || []).map(w => {
          const cut = w.indexOf('. ');
          return '<li>' + (cut > 0 ? '<b>' + escapeHTML(w.slice(0, cut + 1)) + '</b>' +
                                     escapeHTML(w.slice(cut + 1)) : escapeHTML(w)) + '</li>';
        }).join('') + '</ul></div>'
      : '') +
    (d.reality
      ? '<div class="nvis mt"><b>' + escapeHTML(d.reality.label) + '.</b> ' +
        (d.reality.capped
          ? 'The textbook answer is <b>' + d.reality.wanted_ft + ' ft</b>, ' +
            (d.reality.height_ft > 0
              ? 'and what fits here is <b>' + d.reality.height_ft + ' ft</b>. '
              : 'and there is no height to be had here at all. That rules out ' +
                'the low bands for distance and rules almost nothing else out. ') +
            escapeHTML(d.reality.means || '')
          : d.reality.means
            ? escapeHTML(d.reality.means)          // a flat on a floor: what the floor is worth
            : 'The textbook height fits here.') +
        '<div class="mt"><b>What works:</b><ul class="facts small">' +
        d.reality.works.map(w => '<li>' + escapeHTML(w) + '</li>').join('') +
        '</ul></div>' +
        (d.reality.costs.length
          ? '<div><b>What it costs:</b><ul class="facts small">' +
            d.reality.costs.map(w => '<li>' + escapeHTML(w) + '</li>').join('') +
            '</ul></div>'
          : '') +
        /* The rule a site is under, word for word from Part 97 - a boat's
           or an aircraft's station is the master's or the pilot's to approve. */
        ((d.reality.rules || []).length
          ? '<div><b>The rule:</b>' + d.reality.rules.map(r =>
              '<blockquote class="small" style="margin:.3rem 0 0 0">' + escapeHTML(r.quote) +
              ' <a href="' + escapeHTML(r.url) + '" class="tiny muted">' + escapeHTML(r.citation) + '</a></blockquote>').join('') +
            '</div>'
          : '') +
        '<div class="small" style="margin-top:.4rem">And what it is <b>good at</b>: ' +
        escapeHTML(d.reality.good_at) + '.</div></div>'
      : '') +
    (d.better && d.better.length
      ? '<div class="panel-title mt">Where to go from here</div>' +
        '<ul class="facts small">' +
        d.better.map(b => '<li>' + escapeHTML(b) + '</li>').join('') + '</ul>'
      : '') +
    plansHTML(d.plans) +
    '<p class="tiny muted" style="margin:.5rem 0 0">' +
      (d.chosen
        ? 'How to get the best out of the antenna you picked, at this ' +
          'frequency. Change the type above and this changes with it; clear ' +
          'it and ELMER will suggest one instead.'
        : 'A starting point, not a rule &mdash; good enough to make contacts ' +
          'with, which is what you need before you have the experience to ' +
          'disagree with it.') +
      ' The dimensions below are now set to it.</p>' +
    '<div id="an-library" hidden></div>';
  libraryPointers('antennas', document.getElementById('an-library'));
}

/* Where this is in the operator's own books, if any are on the shelf. Matched
   from the publisher's bookmarks, so it is the chapter's own title and page,
   not a reading of it - and nothing at all when the shelf is empty, because
   an empty line is a nag. */
let libPointerCache = {};
async function libraryPointers(topic, box) {
  if (!box) return;
  try {
    if (!libPointerCache[topic]) libPointerCache[topic] = await api('/api/library/pointers?topic=' + topic);
  } catch (e) { return; }
  const d = libPointerCache[topic];
  if (!d || !d.pointers || !d.pointers.length) return;
  const seen = new Set();
  /* The chapters when there are many, else all of them - and when a book
     marks none as a chapter, its shallowest entries, rather than nothing:
     that printed "In your library: . Search it." with no book in it. */
  const top = Math.min(...d.pointers.map(p => p.level || 0));
  const rows = d.pointers.filter(p => (p.level || 0) === top || d.pointers.length < 8)
    .filter(p => { const k = p.book + p.page; if (seen.has(k)) return false; seen.add(k); return true; })
    .slice(0, 8);
  if (!rows.length) return;
  box.hidden = false;
  box.innerHTML = '<p class="tiny muted" style="margin:.5rem 0 0"><b>In your library:</b> ' +
    rows.map(p => escapeHTML(p.book_title) + ', <a href="/library/read/' + encodeURIComponent(p.book) +
      '?page=' + p.page + '&back=%2Flab">' + escapeHTML(p.title) + '</a> (p. ' + p.page + ')').join(' &middot; ') +
    '. <a href="/library">Search it</a>.</p>';
}

/* Two different questions, and they had been sharing one button. "Evaluate
   this setup" asks about the antenna on screen; "suggest one" is for somebody
   who does not yet know what to put up, which was the button's original job
   and became unreachable when the advice started following the selector. */
const suggestBtn = document.getElementById('an-suggest');
if (suggestBtn) suggestBtn.addEventListener('click', () => {
  anTypeByHand = false;
  const note = document.getElementById('an-type-note');
  if (note) { note.hidden = false; note.textContent = 'ELMER\u2019s suggestion. Change it if you have something else in mind.'; }
  const use = document.getElementById('an-use').value;
  rememberAntenna({mhz: num('an-f'), use: use, kind: ''});
  antennaAdvice(num('an-f'), use);        // no kind: let it choose, and set up for it
});

const adviseBtn = document.getElementById('an-advise');
if (adviseBtn) adviseBtn.addEventListener('click', () => {
  /* Ask about the antenna on screen. The button used to send no type at all,
     so however carefully somebody had chosen one, the answer came back about
     a dipole. */
  const ctx = {mhz: num('an-f'),
               use: document.getElementById('an-use').value,
               kind: document.getElementById('an-type').value};
  rememberAntenna(ctx);
  /* Evaluate what is on screen and leave it on screen. With no antenna
     chosen yet there is nothing to evaluate, and it is a suggestion. */
  antennaAdvice(ctx.mhz, ctx.use, ctx.kind, ctx.kind ? 'evaluate' : false);
});
/* ELMER's height, taken only when it is asked for. */
document.addEventListener('click', e => {
  const btn = e.target.closest('[data-use-height]');
  if (!btn) return;
  const h = document.getElementById('an-h');
  if (!h) return;
  h.value = btn.dataset.useHeight;
  anHeightSuggested = false;          // chosen now, by a person, so it is theirs
  h.dispatchEvent(new Event('input'));
  const yoursBox = document.getElementById('an-yours');
  if (yoursBox) yoursBox.innerHTML = '<b>Your setup.</b> Set to ' + escapeHTML(btn.dataset.useHeight) + ' ft, ELMER’s height. Evaluate it again to hear what it does.';
});

/* The sheet. Everything worked out on this page is worked out indoors, and
   the tape measure is not - so the same answers go on a piece of paper that
   can be carried to the far end of the garden with a pencil.

   Only the choices are sent. The PDF recomputes every figure from the same
   modules that drew the screen, so a sheet found in a toolbox next year cannot
   quietly disagree with the program that made it. */
const printBtn = document.getElementById('an-print');
if (printBtn) printBtn.addEventListener('click', async () => {
  const was = printBtn.textContent;
  printBtn.disabled = true; printBtn.textContent = 'Building\u2026';
  try {
    const body = {
      kind: document.getElementById('an-type').value || 'dipole',
      mhz: num('an-f'),
      height: num('an-h'),
      use: document.getElementById('an-use').value,
      site: anSiteValue(),
      conductor: (document.getElementById('an-cond') || {}).value || ''
    };
    const res = await fetch('/api/antenna/pdf', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body)});
    if (!res.ok) throw new Error(res.status);
    // Straight to it, the way the band charts go: a file in a downloads
    // folder is out of reach on a unit running full screen.
    location.href = (await res.json()).view;
  } catch (e) { toast('Could not build the sheet', 'See data/elmer.log'); }
  printBtn.disabled = false; printBtn.textContent = was;
});

/* Arriving from the band plan with a frequency in hand - and still having it
   on the way back.

   The handoff used to be one-shot: the frequency came in on the query string,
   the URL was tidied a line later, and that was the only record of it. Leave
   the page to look up the MUF and come back and there was nothing to come back
   to - the tool had been set up for a band it no longer knew about. So the
   context is kept, and restored whenever the page loads without one. */
/* The height and the power ride along, so the band plan's reach map can
   open on the antenna designed here without asking again. */
const rememberAntenna = ctx => remember('lab.antenna', Object.assign(
  {height_ft: num('an-h') || 0, watts: num('an-pw') || 0, heading_deg: num('an-head'),
   length_ft: num('an-len') || 0}, ctx));
const recallAntenna = () => recall('lab.antenna', null);

(function () {
  /* Whatever was last said about what you have to work with, before anything
     is answered. A recommendation made for nobody's site is the textbook
     one, and the textbook wants a wire half a wavelength up. */
  const siteSel = document.getElementById('an-site');
  const knownSite = recall('lab.antenna.site', '');
  if (siteSel && knownSite && [...siteSel.options].some(o => o.value === knownSite)) {
    siteSel.value = knownSite;
  }
  // And which floor, for a flat - kept the same way, shown only for a flat.
  const floorEl = document.getElementById('an-floor');
  const knownFloor = parseInt(recall('lab.antenna.floor', ''), 10);
  if (floorEl && knownFloor > 0) floorEl.value = knownFloor;
  paintFloorField();

  const q = new URLSearchParams(location.search);
  const f = q.get('f');
  if (f) {
    /* Arriving from the band plan with the class that page was being read
       as. Without it the answer here would be against the profile, which is
       a different question from the one on the screen they left. */
    const asClass = q.get('class');
    if (asClass) { anAsClass = asClass; anClassFrom = 'bandplan'; }
    /* Only an antenna is a kind. An older link, or a bookmark of one,
       sends the band segment's activity - phone, cw - which is not, and
       taken for one it outranked the antenna chosen on the Band Plan. */
    const askedKind = q.get('kind') || '';
    const ctx = {mhz: f, use: q.get('use') || '',
                 kind: ANTENNA_KINDS.includes(askedKind) ? askedKind : '',
                 asClass: asClass || ''};
    // The station's antenna, when it is the one asked about (or none was):
    // evaluated as it stands rather than suggested over. The Band Plan's
    // button writes it just before it comes here, and sends the kind and
    // height on the link too, which are used when nothing was kept.
    const st = stationAntenna();
    let mine = st && (!ctx.kind || ctx.kind === st.kind) && labApplyStation(st);
    if (!mine && ctx.kind) {
      const h = parseFloat(q.get('h'));
      mine = labApplyStation({kind: ctx.kind, height_ft: h > 0 ? h : undefined});
    }
    if (mine) ctx.kind = ctx.kind || st.kind;
    // And the power it was being run at there.
    const pw = parseFloat(q.get('pw'));
    const pwBox = document.getElementById('an-pw');
    if (pwBox && pw > 0 && pw <= 1500) pwBox.value = String(Math.round(pw));
    // The frequency asked about is the form's, whatever else is kept.
    setFrequency('an-f', ctx.mhz);
    rememberAntenna(ctx);
    selectTab('ant');
    history.replaceState(null, '', location.pathname + '#ant');
    antennaAdvice(ctx.mhz, ctx.use, ctx.kind, mine ? 'evaluate' : undefined);
    return;
  }
  /* No frequency on the URL: either a plain visit or a return trip. Restore
     what was last set up, without stealing the tab - somebody arriving at
     #smith wanted the Smith chart. */
  const ctx = recallAntenna();
  // A kind remembered from one of those links was an activity, not an antenna.
  if (ctx && ctx.kind && !ANTENNA_KINDS.includes(ctx.kind)) ctx.kind = '';
  // The antenna chosen last, wherever it was chosen - the Band Plan, the
  // analyzer or here - is the one on the form.
  const mine = labApplyStation();
  if (ctx && ctx.mhz) {
    if (ctx.asClass) { anAsClass = ctx.asClass; anClassFrom = 'bandplan'; }
    antennaAdvice(ctx.mhz, ctx.use, mine ? stationAntenna().kind : ctx.kind, mine ? 'evaluate' : undefined);
  } else if (mine) {
    calcAnt();
  }
})();

/* ---------------------------------------------------------- Smith chart ---
   Drawn rather than described, because the chart is a transformation and the
   only thing that teaches a transformation is watching it happen. The grid is
   geometry: a constant-resistance circle of r sits at x = r/(1+r) with radius
   1/(1+r), and a constant-reactance arc of x is centerd a unit to the right of
   the rim at height 1/x with radius 1/|x|, trimmed to the unit circle. */

const SM_R = 250, SM_CX = 285, SM_CY = 275;      // chart radius and center, px
const SM_RES = [0.2, 0.5, 1, 2, 5];
const SM_REACT = [0.2, 0.5, 1, 2, 5];

function smXY(x, y) {          // reflection coefficient -> pixels
  return [SM_CX + x * SM_R, SM_CY - y * SM_R];
}

function smithGrid(z0, textScale) {
  const fs = n => Math.round(n * (textScale || 1));   // a small chart needs larger type
  const g = [];
  g.push('<clipPath id="sm-clip"><circle cx="' + SM_CX + '" cy="' + SM_CY +
         '" r="' + SM_R + '"/></clipPath>');
  g.push('<circle cx="' + SM_CX + '" cy="' + SM_CY + '" r="' + SM_R +
         '" fill="#0c1116" stroke="#4a5663" stroke-width="1.2"/>');
  g.push('<g clip-path="url(#sm-clip)" fill="none" stroke="#2f3a46" stroke-width="0.8">');
  SM_RES.forEach(r => {
    const rad = SM_R / (1 + r), cx = SM_CX + SM_R * (r / (1 + r));
    g.push('<circle cx="' + cx.toFixed(1) + '" cy="' + SM_CY + '" r="' +
           rad.toFixed(1) + '"' + (r === 1 ? ' stroke="#46525f"' : '') + '/>');
  });
  SM_REACT.forEach(x => {
    [1, -1].forEach(sign => {
      const rad = SM_R / x;
      const cy = SM_CY - sign * rad;
      g.push('<circle cx="' + (SM_CX + SM_R) + '" cy="' + cy.toFixed(1) +
             '" r="' + rad.toFixed(1) + '"/>');
    });
  });
  g.push('</g>');
  g.push('<line x1="' + (SM_CX - SM_R) + '" y1="' + SM_CY + '" x2="' +
         (SM_CX + SM_R) + '" y2="' + SM_CY + '" stroke="#46525f" stroke-width="1"/>');
  /* The three landmarks worth knowing by sight. */
  /* The resistance circles get their value in ohms, not just normalised: "0.5"
     means nothing to somebody learning, and "25 Ω" means everything. Where the
     circle crosses the axis, r maps to (r-1)/(r+1) on the chart. */
  if (z0) {
    SM_RES.concat([0]).forEach(r => {
      const at = (r - 1) / (r + 1);
      const [tx] = smXY(at, 0);
      g.push('<line x1="' + tx.toFixed(1) + '" y1="' + (SM_CY - 3) + '" x2="' +
             tx.toFixed(1) + '" y2="' + (SM_CY + 3) + '" stroke="#6b7784"/>');
      g.push('<text x="' + tx.toFixed(1) + '" y="' + (SM_CY + 15) +
             '" fill="#8b98a5" font-size="' + fs(9) + '" text-anchor="middle">' +
             Math.round(r * z0) + '&#937;</text>');
    });
  }
  g.push('<text x="' + (SM_CX - SM_R + 4) + '" y="' + (SM_CY - 9) +
         '" fill="#8b98a5" font-size="' + fs(10) + '">short</text>');
  g.push('<text x="' + (SM_CX + SM_R - 4) + '" y="' + (SM_CY - 9) +
         '" fill="#8b98a5" font-size="' + fs(10) + '" text-anchor="end">open</text>');
  g.push('<text x="' + SM_CX + '" y="' + (SM_CY - 9) +
         '" fill="#3fb950" font-size="' + fs(10) + '" text-anchor="middle">match</text>');
  g.push('<text x="' + (SM_CX + 6) + '" y="' + (SM_CY - SM_R + 16) +
         '" fill="#8b98a5" font-size="' + fs(10) + '">+jX inductive</text>');
  g.push('<text x="' + (SM_CX + 6) + '" y="' + (SM_CY + SM_R - 8) +
         '" fill="#8b98a5" font-size="' + fs(10) + '">&minus;jX capacitive</text>');
  return g.join('');
}

function smithPlot(d, measured) {
  const g = [smithGrid(d.z0)];
  if (measured) g.push(smithLocus(measured.rows, measured.at));
  const mag = d.load.gamma_mag;
  /* The constant-SWR circle: where a lossless line would keep you. */
  if (mag > 0.001) {
    g.push('<circle cx="' + SM_CX + '" cy="' + SM_CY + '" r="' +
           (mag * SM_R).toFixed(1) + '" fill="none" stroke="#ffb454" ' +
           'stroke-width="1" stroke-dasharray="4 3" opacity="0.75"/>');
  }
  /* The walk down the feedline, spiralling in as the line takes its cut. */
  const pts = d.path.map(p => smXY(p.x, p.y).map(n => n.toFixed(1)).join(',')).join(' ');
  g.push('<polyline points="' + pts + '" fill="none" stroke="#58a6ff" ' +
         'stroke-width="2" opacity="0.9"/>');
  const [lx, ly] = smXY(d.load.gx, d.load.gy);
  const [sx, sy] = smXY(d.shack.gx, d.shack.gy);
  g.push('<circle cx="' + lx.toFixed(1) + '" cy="' + ly.toFixed(1) +
         '" r="5.5" fill="#f85149" stroke="#0d1117" stroke-width="1.5"/>');
  g.push('<text x="' + (lx + 9).toFixed(1) + '" y="' + (ly - 7).toFixed(1) +
         '" fill="#f85149" font-size="11">antenna</text>');
  g.push('<circle cx="' + sx.toFixed(1) + '" cy="' + sy.toFixed(1) +
         '" r="5.5" fill="#3fb950" stroke="#0d1117" stroke-width="1.5"/>');
  g.push('<text x="' + (sx + 9).toFixed(1) + '" y="' + (sy + 15).toFixed(1) +
         '" fill="#3fb950" font-size="11">shack</text>');
  return '<svg viewBox="0 0 580 560" style="width:100%;max-width:580px">' +
         g.join('') + '</svg>';
}

/* The measurement on the Smith chart, which is the view the SWR plot cannot
   give. A point at or past |G| = 1 has no SWR - the formula divides by
   (1 - |G|) - so it is missing from that trace entirely and the trace can
   come out empty with nothing said. Here the same point simply lands outside
   the unit circle, and that is not a missing reading, it is the diagnosis:
   nothing passive returns more than was sent into it, so what you are looking
   at is an instrument with no calibration loaded. */
function smithLocus(rows, at) {
  if (!rows || !rows.length) return '';
  const g = [];
  const pts = rows.map(r => smXY(r.gx, r.gy).map(n => n.toFixed(1)).join(','))
                  .join(' ');
  g.push('<polyline points="' + pts + '" fill="none" stroke="#3fb950" ' +
         'stroke-width="2" opacity="0.85"/>');
  if (at) {
    const [mx, my] = smXY(at.gx, at.gy);
    g.push('<circle cx="' + mx.toFixed(1) + '" cy="' + my.toFixed(1) +
           '" r="6" fill="none" stroke="#3fb950" stroke-width="2"/>');
    g.push('<text x="' + (mx + 10).toFixed(1) + '" y="' + (my + 4).toFixed(1) +
           '" fill="#3fb950" font-size="11">' + at.mhz.toFixed(3) +
           ' MHz measured</text>');
  }
  return g.join('');
}

function smithNotes(d) {
  const turns = d.electrical_wavelengths;
  const out = [];
  const z = (o) => o.r.toFixed(1) + (o.x >= 0 ? ' + j' : ' − j') +
                   Math.abs(o.x).toFixed(1) + ' Ω';
  out.push('<p class="small"><b>At the antenna</b> the feedpoint is ' + z(d.load) +
    '. Divided by the line\'s ' + d.z0 + '&nbsp;&#937; that is ' +
    (d.load.r / d.z0).toFixed(2) + (d.load.x >= 0 ? ' + j' : ' − j') +
    Math.abs(d.load.x / d.z0).toFixed(2) + ', which is the red dot. SWR there is <b>' +
    (d.load.swr === null ? '∞' : d.load.swr.toFixed(2)) + ':1</b>.</p>');

  out.push('<p class="small"><b>Down the line</b> you travel ' + turns.toFixed(3) +
    ' wavelengths, which is ' + (turns * 2).toFixed(2) + ' turns around the chart. ' +
    'A full turn is <b>half</b> a wavelength, not a whole one &mdash; the chart ' +
    'repeats every 180&deg; of line, and that is the fact that catches everybody ' +
    'out. The shack sees ' + z(d.shack) + '.</p>');

  if (d.loss.matched_db > 0.05) {
    const flatter = d.shack.swr !== null && d.load.swr !== null &&
                    d.shack.swr < d.load.swr - 0.05;
    out.push('<p class="small"><b>The spiral is the loss.</b> ' +
      d.loss.matched_db.toFixed(2) + ' dB of it matched, ' +
      d.loss.total_db.toFixed(2) + ' dB with this mismatch &mdash; so of ' +
      d.loss.power_in + ' W in, <b>' + d.loss.power_at_antenna +
      ' W</b> reaches the antenna.' +
      (flatter
        ? ' Notice the shack SWR (<b>' + d.shack.swr.toFixed(2) + ':1</b>) is ' +
          'lower than the antenna\'s (' + d.load.swr.toFixed(2) + ':1). That is ' +
          'not an improvement. The reflected wave has to travel the lossy line ' +
          'twice, so the meter in the shack sees less of it &mdash; a bad ' +
          'feedline flatters the SWR meter by wasting the power it is not ' +
          'showing you.'
        : '') + '</p>');
  }
  const near = Math.abs(d.shack.x) < 8 && Math.abs(d.shack.r - d.z0) < 12;
  if (near) {
    out.push('<p class="small" style="color:var(--green)">At this length the ' +
      'line has brought the shack end close to the center. The antenna has not ' +
      'changed &mdash; the line has transformed it. This is what a matching ' +
      'section does, and why feedline length matters when the antenna is not ' +
      'resonant.</p>');
  }
  return out.join('');
}

/* Whether there is a measurement to offer, and whether the operator has asked
   for it. Kept as two questions because they answer differently: a sweep can
   exist while somebody is deliberately looking at a typed impedance instead,
   and taking a new sweep should not yank the chart out from under them. */
function smMeasSync() {
  const none = document.getElementById('sm-meas-none');
  const label = document.getElementById('sm-meas-on');
  const slider = document.getElementById('sm-point');
  if (!none || !label || !slider) return;
  const rows = (vnMeasured && vnMeasured.rows) || [];
  none.hidden = rows.length > 0;
  label.hidden = !rows.length;
  const on = rows.length && document.getElementById('sm-use').checked;
  slider.hidden = !on;
  if (!rows.length) { document.getElementById('sm-point-v').textContent = ''; return; }
  document.getElementById('sm-use-label').innerHTML =
    'Read it from the measured sweep &mdash; ' + rows.length + ' points, ' +
    vnMeasured.low_mhz.toFixed(3) + '–' + vnMeasured.high_mhz.toFixed(3) + ' MHz';
  slider.max = String(rows.length - 1);
  if (+slider.value > rows.length - 1) slider.value = String(rows.length - 1);
}

/* The sweep was taken on the Tools page and this is the Lab, so it comes off
   the server rather than out of a variable. Asked for once, not on every
   event: a slider dragged across the chart should not fetch a measurement on
   every pixel of the drag. */
let smAsked = false;

async function smHeldSweep() {
  if (smAsked || vnMeasured) return;
  smAsked = true;
  let d;
  try {
    d = await api('/api/vna/last');
  } catch (err) {
    return;                       // no sweep to be had is not a page error
  }
  if (!d || !d.sweep || !(d.sweep.rows || []).length) return;
  vnMeasured = d.sweep;
  smMeasSync();
  calcSmith();
}

function smMeasuredPoint() {
  const rows = (vnMeasured && vnMeasured.rows) || [];
  const use = document.getElementById('sm-use');
  if (!rows.length || !use || !use.checked) return null;
  const slider = document.getElementById('sm-point');
  return rows[Math.max(0, Math.min(rows.length - 1, +slider.value))] || null;
}

async function calcSmith() {
  const box = document.getElementById('sm-out');
  if (!box) return;
  smMeasSync();
  const point = smMeasuredPoint();
  if (point) {
    /* The measurement fills the boxes rather than bypassing them, so
       everything downstream - the walk down the line, the loss, the notes -
       is the same machinery working on a real antenna instead of a typed one.
       A resistance below zero is not a thing a feedline can be walked down,
       and it is what a point outside the circle means; it is floored here and
       named underneath rather than sent to the server to be refused. */
    setFrequency('sm-f', point.mhz.toFixed(3));
    document.getElementById('sm-r').value =
      Math.max(0, point.r === null ? 50 : point.r).toFixed(1);
    document.getElementById('sm-x').value =
      (point.x === null ? 0 : point.x).toFixed(1);
    document.getElementById('sm-point-v').innerHTML =
      point.mhz.toFixed(3) + ' MHz &nbsp; |&#915;| ' +
      (point.gmag === undefined ? '—' : point.gmag.toFixed(3)) +
      ' &nbsp; SWR ' + (point.swr === null ? 'undefined' : point.swr + ':1');
  }
  const q = new URLSearchParams({
    r: num('sm-r'), x: num('sm-x'), mhz: num('sm-f'),
    line: document.getElementById('sm-line').value,
    feet: num('sm-len'), watts: num('sm-w'),
  });
  /* The slider steps in feet because coax is sold and cut in feet, and the
     server is told feet. What the operator reads is their own. */
  document.getElementById('sm-len-v').textContent = highFtText(num('sm-len'));
  let d;
  try { d = await api('/api/smith?' + q); } catch (e) { return; }
  document.getElementById('sm-chart').innerHTML = smithPlot(d,
    point ? {rows: vnMeasured.rows, at: point} : null);
  const outside = point && point.gmag !== undefined && point.gmag >= 1
    ? '<p class="small" style="color:var(--amber)">This point is outside the ' +
      'circle: |&#915;| is ' + point.gmag.toFixed(3) + ', so more came back ' +
      'than went out and there is no SWR to quote. Nothing passive does that ' +
      '&mdash; it is what an uncalibrated instrument looks like, and it is why ' +
      'the SWR trace has a hole in it. Calibrate at the far end of the jumper ' +
      'that screws onto the antenna and sweep again.</p>'
    : '';
  box.innerHTML =
    '<div class="row" style="gap:1.1rem;flex-wrap:wrap">' +
      '<span>SWR at the antenna <b>' +
        (d.load.swr === null ? '∞' : d.load.swr.toFixed(2)) + ':1</b></span>' +
      '<span>at the shack <b>' +
        (d.shack.swr === null ? '∞' : d.shack.swr.toFixed(2)) + ':1</b></span>' +
      '<span>line loss <b>' + d.loss.total_db.toFixed(2) + ' dB</b></span>' +
      '<span>reaching the antenna <b>' + d.loss.power_at_antenna + ' W</b></span>' +
      '<span class="tiny muted">' + d.wavelength_ft + ' ft per wavelength in this line</span>' +
    '</div>' + outside + '<div class="mt">' + smithNotes(d) + '</div>';
}

if (document.getElementById('sm-chart')) {
  const sel = document.getElementById('sm-line');
  [['rg58', 'RG-58 — thin, common, lossy'], ['rg8x', 'RG-8X — mini-8'],
   ['rg213', 'RG-213 — full size'], ['lmr400', 'LMR-400 — low loss'],
   ['rg6', 'RG-6 — 75 Ω TV coax'], ['ladder', '450 Ω window line']]
    .forEach(([v, l]) => sel.insertAdjacentHTML('beforeend',
      '<option value="' + v + '"' + (v === 'rg213' ? ' selected' : '') + '>' + l + '</option>'));
  ['sm-r', 'sm-x', 'sm-f', 'sm-len', 'sm-w', 'sm-line',
   'sm-use', 'sm-point'].forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    el.addEventListener('input', calcSmith);
    el.addEventListener('change', calcSmith);
  });
  document.querySelectorAll('[data-preset]').forEach(b =>
    b.addEventListener('click', () => {
      const [r, x] = b.dataset.preset.split(',');
      document.getElementById('sm-r').value = r;
      document.getElementById('sm-x').value = x;
      calcSmith();
    }));
  const fromAnt = document.getElementById('sm-from-ant');
  if (fromAnt) fromAnt.addEventListener('click', () => {
    const a = window.LAB_ANTENNA;
    if (!a) { toast('Design one first', 'Build an antenna in the Antennas tab'); return; }
    document.getElementById('sm-r').value = a.z || 50;
    document.getElementById('sm-x').value = 0;
    setFrequency('sm-f', a.f);
    calcSmith();
    toast('Carried over', a.label + ' at ' + a.f + ' MHz');
  });
  calcSmith();
  smHeldSweep();
}

/* ---------- where the energy goes, and how much band you get ----------

   The two questions a gain figure does not answer, and the two that decide
   whether an antenna suits what you want. Both are computed rather than
   sketched: the elevation pattern from the ground reflection that height
   creates, the SWR curve from the antenna's Q. */

/* An elevation pattern is a slice through the whole vertical plane, not a
   quadrant of one. The points run 0 to 180: the horizon in front, over the
   top, and down to the horizon behind - so a vertical draws the two lobes
   it actually has (the side view of a doughnut), a dipole draws its mirror
   pair, and a beam draws its forward lobe with whatever it leaves behind
   it. Drawn as one quadrant, every antenna on the page looked like a beam.
   A shorter list that stops at 90 still plots, mirrored, because that is
   what a pattern with nothing said about its heading looks like. */
function polarPlot(points, opts) {
  const R = 118, cx = 155, cy = 148;
  const half = points.length && points[points.length - 1].deg <= 90.5;
  const whole = half
    ? points.concat(points.slice(0, -1).reverse().map(p => ({deg: 180 - p.deg, field: p.field})))
    : points;
  const pts = whole.map(p => {
    const rad = (p.deg / 180) * Math.PI;
    const r = R * p.field;
    return [(cx + r * Math.cos(rad)).toFixed(1),
            (cy - r * Math.sin(rad)).toFixed(1)].join(',');
  }).join(' ');
  const rings = [0.25, 0.5, 0.75, 1].map(f =>
    '<circle cx="' + cx + '" cy="' + cy + '" r="' + (R * f).toFixed(1) +
    '" fill="none" stroke="#2a3441"/>').join('');
  const spokes = [0, 15, 30, 45, 60, 75, 90, 105, 120, 135, 150, 165, 180].map(d => {
    const rad = (d / 180) * Math.PI;
    /* Labelled by how far up it is, both sides, because that is the
       question being asked of it - the far side is the same angle behind. */
    const up = d > 90 ? 180 - d : d;
    return '<line x1="' + cx + '" y1="' + cy + '" x2="' +
      (cx + R * Math.cos(rad)).toFixed(1) + '" y2="' +
      (cy - R * Math.sin(rad)).toFixed(1) + '" stroke="#222c36"/>' +
      '<text x="' + (cx + (R + 13) * Math.cos(rad)).toFixed(1) + '" y="' +
      (cy - (R + 13) * Math.sin(rad) + 4).toFixed(1) +
      '" fill="#626e7b" font-size="9" text-anchor="middle">' + up + '&#176;</text>';
  }).join('');
  return '<svg viewBox="0 0 310 180" style="width:100%;max-width:310px">' +
    rings + spokes +
    '<line x1="' + (cx - R - 6) + '" y1="' + cy + '" x2="' + (cx + R + 6) +
      '" y2="' + cy + '" stroke="#8b98a5"/>' +
    '<polygon points="' + cx + ',' + cy + ' ' + pts + '" fill="rgba(63,185,80,.22)" ' +
      'stroke="#3fb950" stroke-width="1.6"/>' +
    /* The takeoff angle, marked on every lobe that is actually at it. Both,
       for anything symmetric - which is most antennas - and the front alone
       for a beam, where marking the back would claim a lobe it does not
       have. Within a decibel counts as the same angle. */
    (opts && opts.mark !== undefined
      ? [opts.mark, 180 - opts.mark].filter((deg, n) => {
          if (!n) return true;
          const at = a => (whole.reduce((best, p) =>
            Math.abs(p.deg - a) < Math.abs(best.deg - a) ? p : best, whole[0]) || {}).field || 0;
          return at(deg) >= at(opts.mark) * 0.89;
        }).map(deg =>
          '<line x1="' + cx + '" y1="' + cy + '" x2="' +
          (cx + R * Math.cos(deg / 180 * Math.PI)).toFixed(1) + '" y2="' +
          (cy - R * Math.sin(deg / 180 * Math.PI)).toFixed(1) +
          '" stroke="#ffb454" stroke-width="1.4" stroke-dasharray="4 3"/>').join('')
      : '') +
    '</svg>';
}

/* The feed resistance the last pattern answer drew its SWR with, when it
   came from the height: the sweep at the foot of the tab reads the same, so
   the page gives one SWR for one height. */
let LAB_FEED_R = null;

/* Each request is numbered, and only the newest answer is drawn. A Pi
   answers a slow pattern after a quick one it was asked later, and the
   slower answer, drawn last, showed the antenna before - a dipole's words
   over a terminated wire, a compass that turned the wrong antenna. */
let patternAsked = 0;
async function drawPattern(type, mhz, heightFt, heading, slope, effHeight) {
  const box = document.getElementById('an-pattern');
  if (!box) return;
  let d;
  const asked = ++patternAsked;
  try {
    const nvisOn = (document.getElementById('an-nvis') || {}).checked ? 1 : 0;
    d = await api('/api/pattern?' + new URLSearchParams(
      {type: type, mhz: mhz, height: (effHeight || heightFt || 0),
       heading: heading || 0, nvis: nvisOn, slope: slope || 0,
       conductor: (COND && COND.key) || 'wire14',
       droop: type === 'invertedv' ? antAngle() : '',
       length: isTw(type) ? (num('an-len') || TW_DEFAULTS[type].len) : '',
       ends: isTw(type) ? twEnds() : ''}));
  } catch (e) { if (asked === patternAsked) box.innerHTML = ''; return; }
  if (asked !== patternAsked) return;      // a newer question is on its way
  const was = LAB_FEED_R;
  LAB_FEED_R = d.feed_r_from === 'height' ? d.feed_r : null;
  if (LAB_FEED_R !== was && document.getElementById('av-chart')) avUpdate();
  const b = d.bandwidth;
  const twGain = document.getElementById('an-tw-gain');
  if (twGain && d.gain_dbi !== null && d.gain_dbi !== undefined) {
    twGain.innerHTML = (d.gain_dbi >= 0 ? '+' : '') + d.gain_dbi.toFixed(1) + ' dBi' +
      ' <span class="tiny muted">(peak, over average ground, the resistor\'s half taken off; ' +
      d.length_wl + ' wavelengths of wire)</span>';
  }
  /* The plots in one box and their words in another, with the sliders that
     turn the plots between the two: turned from below, watching what one
     does, and the reading of it after. */
  const words = document.getElementById('an-pattern-words');
  const vNote = (type === 'invertedv' && effHeight && heightFt && effHeight < heightFt - 0.5)
    ? ' Taken from the <b>' + effHeight.toFixed(0) + ' ft</b> this V radiates from rather than its ' +
      heightFt.toFixed(0) + ' ft apex: the current is spread down the legs, so the mean height is lower and the angle higher.'
    : '';
  const elevationWords = '<p class="tiny muted">Strongest at <b>' + d.main_lobe_deg +
        '&deg;</b> above the horizon.' + vNote + ' ' +
        (d.shape === 'vertical'
          ? 'A vertical nulls straight up, along its own axis, and is strongest out along the ground &mdash; so its lobe is low whatever its height, which is why it works DX off a small plot. The last few degrees are the ground\'s doing, not the antenna\'s: drawn over average earth, where the reflection turns against the direct wave at grazing angles, so the field falls away to nothing right at the horizon and the lobe peaks a little above it. Over perfect ground it would run all the way down to zero degrees, and perfect ground is not a thing anybody has.'
          : d.shape === 'travelling' && isLongWire(type)
          ? 'Length and height both set this: the more wavelengths of leg, the lower and narrower the lobe the legs throw, and the height decides where the ground reflection adds to it. Drawn over average ground, which takes the last few degrees along the horizon.'
          : d.shape === 'travelling'
          ? 'Length sets this more than height does: the more wavelengths of wire, the lower the lobe off the resistor end. Drawn over average ground, which takes the last few degrees along the horizon.'
          : 'Height sets this, not the antenna: the ground reflection interferes with the direct wave, and where they add is where you radiate. Drawn over average ground &mdash; a real reflection, weaker and turned at low angles &mdash; so the deepest nulls are filled rather than bottomless.') +
        '</p>' +
        /* What the left half of the plot is. It is a slice through the
           whole vertical plane, and which two things it is a slice of
           depends on the antenna - so say which. */
        '<p class="tiny muted">The cut is the whole vertical plane: the way it faces on the right, ' +
        'behind it on the left. ' +
        (d.shape === 'vertical'
          ? 'A vertical’s pattern is a doughnut, the same in every direction round it &mdash; so the side view is two lobes and the plan view is a circle. There is no front to it.'
          : isBeam(type)
            ? 'A beam is the one antenna where the two halves differ, and the difference is what you bought it for: the rear lobe is held at ' + d.front_to_back_db + ' dB down' + (type === 'yagi' ? ', which is a good three-element Yagi rather than the hole a bare cosine would draw.' : ', the published figure for this design.')
            : type === 'vbeam'
            ? 'A V-beam fires both ways along the line that halves it, so the two halves are near mirror images. Laying it aims both lobes at once.'
            : d.shape === 'travelling'
            ? 'A terminated wire fires one way, off the resistor end, and what is behind it is what the resistor did not quite swallow. Turning it does aim it.'
            : 'A wire radiates broadside, both ways, so the two lobes are mirror images &mdash; there is as much behind it as in front. Turning it does not aim it; it moves the nulls off the ends.') +
        '</p>';
  const sharpWords = '<div class="panel-title">How sharp it is</div>' +
        '<p class="small muted"><b>' + (b.khz ? b.khz + ' kHz' : 'nothing') +
        '</b> under 2:1' + (b.khz ? ' (' + b.percent + '% of the frequency)' : '') +
        '. Q about ' + d.q + ' &mdash; ' + escapeHTML(d.fed) + '.</p>' +
        (d.feed_r_from === 'height'
          ? '<p class="tiny muted">Drawn with the feed at this height: about <b>' + d.feed_r +
            '&nbsp;&Omega;</b>, the heights table\'s figure. It is worked out over perfect ' +
            'ground, and real ground narrows the swing, so read it as the most this height ' +
            'can do to the match.</p>'
          : '') +
        '<p class="tiny muted">The trace for this, with a feedline on it and a ' +
        'length you can drag, is at the foot of this tab.</p>';
  if (words) {
    words.innerHTML = '<div class="grid cols-3" style="gap:1rem"><div>' + planWords(d) + '</div><div>' + elevationWords + '</div><div>' + sharpWords + '</div></div>' +
      positionNote(d) + repeaterList(d);
  }
  box.innerHTML =
    '<div class="grid ' + (words ? 'cols-2' : 'cols-3') + '" style="gap:1rem">' +
      '<div><div class="panel-title">Looking down on it</div>' +
        planPlot(d) + (words ? '' : planWords(d)) + '</div>' +
      '<div><div class="panel-title">Elevation pattern' +
        (d.shape === 'vertical' ? '' : ' at ' + d.height_wl + ' wavelengths up') +
        '</div>' + polarPlot(d.elevation_cut || d.elevation, {mark: d.main_lobe_deg}) +
        (words ? '' : elevationWords) + '</div>' +
      /* The SWR curve used to be drawn here too, small and static, next to
         the two patterns. It has moved to the sweep at the foot of this tab,
         where it is the same quantity with a feedline, a trim slider and a
         marker readout attached - two charts of one number on one page is one
         chart too many. What is kept is the sentence, because Q and what the
         feedpoint is fed through are not on the trace. */
      (words ? '' : '<div>' + sharpWords + '</div>') +
    '</div>' +
    /* Full width, below the three plots: six columns of repeater do not fit in
       a third of a page, and a table you have to scroll sideways to read the
       bearing of is a table that failed at its one job. */
    (words ? '' : positionNote(d) + repeaterList(d));
  wirePlanTurn(box, d);
}

/* ---------- the plan view ----------
   The elevation pattern argues about height; this one argues about which way
   round you hang it, which is the cheaper mistake to fix and the more common
   one to make. A dipole strung along the fence radiates across the fence, and
   if the fence points at the house then so does the antenna. */

/* Say so when the answers are about where the GPS says the station is rather
   than where somebody told ELMER they live. In a vehicle those are different
   places, and which one the figures came from is the whole answer. */
function positionNote(d) {
  /* Every source that is not the QTH on file is said, with what it can
     vouch for - not only gpsd - and anything that disagrees with it. */
  const pos = d.qth_position;
  if (!pos || pos.class === 'typed') return '';
  const age = d.qth_age_s;
  return '<p class="tiny muted">Position from ' + escapeHTML(pos.label) + ' &mdash; <b>' +
    escapeHTML(d.qth || '') + '</b>' + (age != null ? ', read ' +
    (!(age > 90) ? 'just now' : Math.round(age / 60) + ' min ago') : '') +
    '. These figures are about here, not about the QTH on file.' +
    (pos.disagree && pos.disagree.length
      ? ' <span class="warntext">' + pos.disagree.map(x => escapeHTML(x.with) + ' is ' + Math.round(x.km) +
          ' km from it').join('; ') + '.</span>' : '') + '</p>';
}

/* Break a place name into at most two lines at a word boundary, as evenly as
   the words allow. One word long is left alone: there is nowhere to break it,
   and half a word is worse than a wide one. */
function wrapName(name, limit) {
  limit = limit || 10;
  const words = String(name).split(' ');
  if (name.length <= limit || words.length < 2) return [name];
  let best = 1, bestCost = Infinity;
  for (let n = 1; n < words.length; n++) {
    const a = words.slice(0, n).join(' ').length;
    const b = words.slice(n).join(' ').length;
    const cost = Math.max(a, b) * 2 + Math.abs(a - b);
    if (cost < bestCost) { bestCost = cost; best = n; }
  }
  return [words.slice(0, best).join(' '), words.slice(best).join(' ')];
}

function planPlot(d) {
  /* Room around the rim for the place names: they sit outside the circle, and
     at the top and bottom they need more than the radius plus a whisker. */
  const R = 96, cx = 160, cy = 148;
  const at = (bearing, r) => [
    (cx + r * Math.sin(bearing * Math.PI / 180)).toFixed(1),
    (cy - r * Math.cos(bearing * Math.PI / 180)).toFixed(1)];
  const g = [];
  [0.33, 0.66, 1].forEach(f => g.push('<circle cx="' + cx + '" cy="' + cy +
    '" r="' + (R * f).toFixed(1) + '" fill="none" stroke="#2a3441"/>'));
  /* Compass letters inside the rim, place names outside it, so the two rings
     of text cannot land on each other. */
  ['N', 'E', 'S', 'W'].forEach((c, i) => {
    const [x, y] = at(i * 90, R - 11);
    g.push('<text x="' + x + '" y="' + (+y + 4) + '" fill="#8b98a5" font-size="10" ' +
           'text-anchor="middle">' + c + '</text>');
  });
  /* The pattern itself, as laid - both slices of it.
   *
   * The filled shape is the slice at the angle this antenna actually works
   * at; the dashed outline is the same pattern along the ground. For a beam
   * or a high wire the two nearly coincide and the outline just sits under
   * the fill. For a low NVIS wire they are a circle and a figure-of-eight,
   * and the gap between them is the whole point: the deep nulls everybody
   * knows a dipole has are a ground-level phenomenon, and a wire at a
   * sixteenth of a wavelength is not radiating along the ground at all.
   *
   * Drawing only the ground slice - which is what this did - told an
   * operator their 30 ft inverted V on 80 m was deaf east and west. At its
   * own main lobe it is within a tenth of a decibel of round. */
  const lobeDeg = (typeof d.main_lobe_deg === 'number') ? d.main_lobe_deg : null;
  const ground = d.azimuth || [];
  /* No working slice means the program behind this page is older than the
     page - which happens exactly once, to whoever updated ELMER without
     restarting it, and used to show them the old figure-of-eight with the
     new confident words underneath. Fall back to the ground slice, and say
     that is what it is, rather than letting it pass for the other one. */
  const lobe = d.azimuth_lobe || ground;
  const poly = rows => rows.map(p => at(p.bearing, R * p.field).join(',')).join(' ');
  const apart = lobeDeg !== null && ground.length === lobe.length &&
    ground.some((p, i) => Math.abs(p.field - lobe[i].field) > 0.03);
  if (apart) {
    g.push('<polygon points="' + poly(ground) + '" fill="none" ' +
           'stroke="#8b98a5" stroke-width="1.2" stroke-dasharray="4 3" opacity=".85"/>');
  }
  g.push('<polygon points="' + poly(lobe) + '" fill="rgba(63,185,80,.22)" ' +
         'stroke="#3fb950" stroke-width="1.6"/>');
  /* The antenna drawn on top, so the shape and the hardware line up. */
  if (d.shape !== 'vertical') {
    if (isBeam(d.type)) {
      const [hx, hy] = at(d.heading, R * 0.92);
      g.push('<line x1="' + cx + '" y1="' + cy + '" x2="' + hx + '" y2="' + hy +
             '" stroke="#ffb454" stroke-width="2.5"/>');
    } else {
      const [ax, ay] = at(d.heading, R * 0.8), [bx, by] = at(d.heading + 180, R * 0.8);
      g.push('<line x1="' + ax + '" y1="' + ay + '" x2="' + bx + '" y2="' + by +
             '" stroke="#ffb454" stroke-width="2.5"/>');
    }
  } else {
    g.push('<circle cx="' + cx + '" cy="' + cy + '" r="4" fill="#ffb454"/>');
  }
  /* The edge of what this antenna reaches, where that is a distance at all. */
  if (d.reach && d.reach.inner_km) {
    /* The hole in the middle of a DX ring is the whole surprise: a high wire
       cannot work the next county. Drawn as a dashed circle so it reads as a
       boundary rather than as coverage. */
    const rin = R * Math.min(1, d.reach.inner_km / d.reach.outer_km);
    g.push('<circle cx="' + cx + '" cy="' + cy + '" r="' + rin.toFixed(1) +
           '" fill="none" stroke="#f85149" stroke-width="1" stroke-dasharray="4 4"/>');
    g.push('<text x="' + cx + '" y="' + (cy - rin - 4).toFixed(1) +
           '" fill="#f85149" font-size="8" text-anchor="middle">skip zone</text>');
  }
  /* Where it lands, and how far it can. For one hop the reach is the far
     edge - the hop off the lobe's low side - and printed alone under "at 74
     degrees, where it works" it read as that steep ray reaching 679 miles,
     where it comes down about ninety out. So the landing comes first, off
     the angle the legend names, and the far edge after it as what it is. */
  if (d.reach && d.reach.radius_km) {
    const lands = d.reach.typical_km && d.reach.typical_km < d.reach.radius_km * 0.9;
    g.push('<text x="' + cx + '" y="' + (cy + R + 46) +
           '" fill="#626e7b" font-size="9" text-anchor="middle">' +
           (d.reach.through
             ? (d.reach.inner_km
                 ? 'tonight the main lobe goes through; nothing returns inside ' + awayText(d.reach.inner_km)
                 : 'tonight nothing this antenna sends comes back')
             : lands
             ? 'lands about ' + awayText(d.reach.typical_km) + '; lower rays reach ' +
               awayText(d.reach.radius_km)
             : 'reach about ' + awayText(d.reach.radius_km)) + '</text>');
  }
  /* Which trace is which. Only when they differ enough to be worth telling
     apart - on a beam they lie on top of each other and a legend would be
     two labels for one shape. */
  if (apart) {
    g.push('<text x="' + cx + '" y="' + (cy + R + 34) + '" text-anchor="middle" font-size="9">' +
           '<tspan fill="#3fb950">▰ at ' + Math.round(lobeDeg) + '°, where it works</tspan>' +
           '<tspan fill="#8b98a5">   ▱ along the ground</tspan></text>');
  }
  /* Real places, at their real bearings. Every one gets its spoke; the names
     are thinned where two sit close together, because four labels on top of
     each other is less use than three and a gap. */
  let lastLabel = -999;
  /* Where distance is known, plot it: a spoke that stops where the town
     actually is turns a bearing chart into a map, and it is what makes the
     skip-zone circle mean something rather than decorate something. */
  const scaleKm = (d.reach && d.reach.outer_km) || (d.reach && d.reach.radius_km) || 0;
  (d.dx || []).forEach(t => {
    const frac = (scaleKm && t.km) ? Math.min(1, t.km / scaleKm) : 1;
    const [x, y] = at(t.bearing, R * frac);
    const weak = t.db !== undefined && t.db < -6;
    g.push('<line x1="' + cx + '" y1="' + cy + '" x2="' + x + '" y2="' + y +
           '" stroke="' + (weak ? '#f85149' : '#39d3d8') + '" stroke-width="0.7" ' +
           'opacity="0.55"/>');
    g.push('<circle cx="' + x + '" cy="' + y + '" r="2.2" fill="' +
           (weak ? '#f85149' : '#39d3d8') + '"/>');
    /* A place is a target: tap it and the antenna is aimed at it. The dot
       is too small for a finger, so an invisible ring round it takes the tap. */
    const aim = ' data-bearing="' + t.bearing + '" data-place="' + escapeHTML(t.name) + '" style="cursor:pointer"';
    g.push('<circle cx="' + x + '" cy="' + y + '" r="8" fill="transparent"' + aim + '><title>Aim at ' +
           escapeHTML(t.name) + ', ' + Math.round(t.bearing) + '&deg;</title></circle>');
    if (t.bearing - lastLabel < 16) return;
    lastLabel = t.bearing;
    const [lx, ly] = at(t.bearing, R + 16);
    /* Wrap rather than cut. "Grand Forks" trimmed to "Grand" and "Saint Cloud"
       to "Saint" are not names of anywhere, and the compass exists to be read
       at a glance. Two short lines read; one clipped word does not. */
    const lines = wrapName(t.name);
    const dy = -(lines.length - 1) * 4.5;
    /* Read outward. Centered on its spot, a name due east or west ran back
       over the ring and the compass letter - "Ste. Marie" sat on the E - so
       one on the east side starts at its spot and one on the west ends at
       it; north and south stay centered. */
    const b = ((t.bearing % 360) + 360) % 360;
    const side = (b > 30 && b < 150) ? 'start' : (b > 210 && b < 330) ? 'end' : 'middle';
    const nudge = side === 'start' ? -6 : side === 'end' ? 6 : 0;
    g.push('<text x="' + (+lx + nudge) + '" y="' + (+ly + 3 + dy) + '" fill="' +
           (weak ? '#f85149' : '#8b98a5') + '" font-size="8" text-anchor="' + side + '"' + aim + '>' +
           lines.map((line, n) => '<tspan x="' + (+lx + nudge) + '" dy="' + (n ? 9 : 0) +
                     '">' + escapeHTML(line) + '</tspan>').join('') +
           '</text>');
  });
  /* The compass is the control: its center and radius ride on the SVG, so
     a pointer on it can be read as a bearing - see wirePlanTurn. */
  const turnable = d.shape !== 'vertical';
  return '<svg viewBox="0 0 320 300" style="width:100%;max-width:320px' +
         (turnable ? ';cursor:grab;touch-action:none' : '') + '" data-plan="1" data-type="' + escapeHTML(d.type || '') + '"' +
         ' data-cx="' + cx + '" data-cy="' + cy + '" data-r="' + R + '">' +
         g.join('') + '</svg>';
}

function planWords(d) {
  if (d.shape === 'vertical') {
    return '<p class="tiny muted">The same in every direction, so there is no ' +
      'wrong way to face it. That is what omnidirectional buys you, and what ' +
      'it costs: no gain anywhere, because there is no direction to take it ' +
      'from.</p>';
  }
  /* A beam and a terminated wire each fire one way, down the heading, and
     are weakest straight behind; a plain wire fires broadside both ways. */
  const oneWay = isBeam(d.type) || (isTw(d.type) && d.type !== 'vbeam');
  /* A V fires along the line that halves it, both ways, and is weakest
     across it: the opposite of a plain wire, which fires across itself. */
  const best = oneWay
    ? [d.heading]
    : d.type === 'vbeam'
    ? [d.heading % 360, (d.heading + 180) % 360]
    : [(d.heading + 90) % 360, (d.heading + 270) % 360];
  const nulls = oneWay
    ? [(d.heading + 180) % 360]
    : d.type === 'vbeam'
    ? [(d.heading + 90) % 360, (d.heading + 270) % 360]
    : [d.heading % 360, (d.heading + 180) % 360];
  const say = a => a.map(b => Math.round(b) + '&deg; ' + compass(b)).join(' and ');
  /* How much direction there actually is at the angle this antenna works at.
     A wire's nulls are a ground-level thing; at a high takeoff angle they are
     filled in, and at the zenith there is no direction at all. Calling a low
     NVIS wire "deaf" east and west - which this did, flatly, whatever the
     height - is false in the only sense that matters to somebody deciding
     which way to string it. */
  if (!d.azimuth_lobe) {
    return '<p class="tiny" style="color:var(--amber)">This is the pattern ' +
      '<b>along the ground</b> only. The slice at the angle the antenna works ' +
      'at comes from the program behind this page, and that program is older ' +
      'than this page &mdash; <b>restart ELMER</b> and it will be drawn.</p>';
  }
  const lobeRows = d.azimuth_lobe || d.azimuth || [];
  const deepest = lobeRows.length
    ? lobeRows.reduce((m, p) => Math.min(m, p.field), 1) : 0;
  const downDb = deepest > 0 ? -20 * Math.log10(deepest) : 99;
  const lobeDeg = Math.round(d.main_lobe_deg || 0);
  let html;
  if (!oneWay && downDb < 3) {
    /* Under 3 dB there is no useful direction, and saying there is sends
       somebody up a tower to turn a wire for nothing. */
    html = '<p class="tiny muted">At the <b>' + lobeDeg + '&deg;</b> this ' +
      'antenna actually radiates at, it is <b>within ' +
      (downDb < 0.5 ? 'half a decibel' : downDb.toFixed(1) + ' dB') +
      ' of the same in every direction</b> &mdash; so which way you string it ' +
      'barely matters. The dashed outline is the figure-of-eight it would have ' +
      'along the ground, where a wire this low radiates almost nothing. The ' +
      'deep nulls a dipole is famous for live in that outline, not in the ' +
      'sky you are using.</p>';
  } else {
    html = '<p class="tiny muted">Strongest toward <b>' + say(best) +
      '</b>, weakest toward <b>' + say(nulls) + '</b> &mdash; <b>' +
      (downDb > 30 ? 'a deep null' : downDb.toFixed(1) + ' dB down') +
      '</b> at the <b>' + lobeDeg + '&deg;</b> it works at. ' +
      (isPhased(d.type)
        ? 'Switch the feed and the whole pattern turns with it - no rotator, no boom.'
        : isBeam(d.type)
        ? 'Turn the boom and the whole pattern turns with it.'
        : d.type === 'vbeam'
        ? 'It fires along the line that halves the V, both ways &mdash; lay ' +
          'the V and you have aimed it.'
        : d.type === 'rhombic'
        ? 'It fires along its long axis, toward the resistor &mdash; lay the ' +
          'diamond and you have aimed it.'
        : isTw(d.type)
        ? 'It fires off the resistor end, along itself &mdash; turn the wire ' +
          'and the pattern turns with it.'
        : 'A wire radiates across itself, not along itself &mdash; so the ' +
          'direction it is strung decides the direction it hears.') + '</p>';
  }
  if (d.reach && d.reach.note) {
    html += '<p class="tiny muted">' + escapeHTML(d.reach.note) + '</p>';
  }
  /* Two answers, labelled, because they are not the same answer. The geometry
     is what this program can compute; the day is what decides whether any of
     it happens. Running them together as one paragraph is how a calculation
     gets mistaken for a promise. */
  if (d.reach && d.reach.lab) {
    html += '<p class="tiny muted"><b>On paper:</b> ' + escapeHTML(d.reach.lab) +
      '<br><b>In practice:</b> ' + escapeHTML(d.reach.real) + '</p>';
  }
  /* An empty compass is a real answer and a discouraging one, and the
     discouragement is misplaced: it means this combination is wrong, not that
     the operator is out of options. */
  if ((d.instead || []).length) {
    html += '<div class="instead"><p class="tiny"><b>Nothing in range with ' +
      'this setup.</b> That is a fixable problem, and rarely with the power ' +
      'knob:</p><ul class="tiny">';
    d.instead.forEach(a => {
      html += '<li><b>' + escapeHTML(a.do) + '.</b> ' + escapeHTML(a.why) + '</li>';
    });
    html += '</ul></div>';
  }

  /* Say where the names came from. A bundled answer is a guess at what is near
     you; a fetched one actually looked. */
  if (d.reach && d.reach.places_from === 'bundled' && (d.dx || []).length) {
    html += '<p class="tiny muted">Names from the list that ships with ELMER. ' +
      'Run <span class="mono">./elmer.py --fetch-places</span> once, with a ' +
      'network, and it will look up the towns actually around you &mdash; ' +
      'including the small ones no bundled list would carry.</p>';
  }
  const missed = (d.dx || []).filter(t => t.db < -6);
  const named = t => escapeHTML(t.region ? t.name + ', ' + t.region : t.name);
  if (missed.length) {
    html += '<p class="tiny" style="color:var(--red)">In the null from ' +
      escapeHTML(d.qth || 'here') + ': <b>' +
      missed.map(t => named(t) + ' (' + t.bearing + '&deg;, ' + t.db +
                 ' dB)').join(', ') + '</b>. Turning the antenna is free; the ' +
      'decibels are not.</p>';
  } else if ((d.dx || []).length) {
    html += '<p class="tiny" style="color:var(--green)">Nothing within reach ' +
      'is in the null at this orientation.</p>';
  } else if (d.reach && d.reach.kind === 'line_of_sight') {
    html += '<p class="tiny muted">Nothing in ELMER\'s list of towns is within ' +
      'line of sight of ' + escapeHTML(d.qth || 'here') + ', which is ordinary ' +
      'for VHF simplex &mdash; the repeater you are using is doing the reaching, ' +
      'not your antenna.</p>';
  } else if (d.reach && d.reach.radius_km) {
    /* The footprint is real even where the names are missing - an island, a
       thinly settled stretch, or anywhere outside the list's North American
       coverage. Say which of the two is missing. */
    html += '<p class="tiny muted">No towns in ELMER\'s list fall inside this ' +
      'footprint from ' + escapeHTML(d.qth || 'here') + '. The coverage is ' +
      'real; the names are what is missing, and the list is a few hundred ' +
      'North American cities rather than a gazetteer.</p>';
  }
  return html;
}

/* On FM the repeater is the antenna that matters, so name the ones in range.
   Nothing here claims a contact: it says where a machine is and how far, and
   marks the ones ELMER could only place to their county, because a bearing
   from a county centroid is a direction to a county. Terrain decides the rest,
   and terrain is not in a repeater list. */
function repeaterList(d) {
  const reps = d.repeaters || [];
  const cov = d.repeater_coverage;
  if (!reps.length) {
    /* An empty list means two very different things, and saying the wrong one
       is how a program loses somebody in a place they need it. Nothing on the
       air near you is a fact; nobody has ever looked here is an errand. */
    if (cov && !cov.known) {
      return '<p class="tiny" style="color:var(--amber)">' +
        (cov.nearest_km === null
          ? 'ELMER has no repeater list at all yet. '
          : 'ELMER knows no repeaters within ' + awayText(cov.nearest_km) +
            ' of here &mdash; that is a gap in what it has been told, ' +
            'not a quiet band. ') +
        'A RepeaterBook export for this area, imported into TowerWitch, gives ' +
        'it one; ELMER reads what TowerWitch holds. ' +
        'Do it while you have a signal, and the list keeps working after ' +
        'you lose one.</p>';
    }
    if (cov && cov.known) {
      return '<p class="tiny muted">No repeaters on this band within reach, ' +
        'though ELMER does know this area &mdash; the nearest it has is ' +
        awayText(cov.nearest_km) + ' off.</p>';
    }
    return '';
  }
  const approx = reps.some(r => r.approx);
  let out = '<div class="rep-list"><p class="tiny"><b>Repeaters within about ' +
    awayText(d.repeater_radius_km || 0) + '</b> ' +
    '<span class="muted">&mdash; a machine on a tower reaches much further ' +
    'than your antenna reaches another like it, which is the whole point of ' +
    'one.</span></p><table class="data rep-table"><tr>' +
    '<th>Output</th><th>Call</th><th>Where</th><th>Distance</th>' +
    '<th>Bearing</th><th>Tone</th></tr>';
  reps.forEach(r => {
    out += '<tr><td class="mono">' + r.output.toFixed(3) + '</td>' +
      '<td class="mono">' + escapeHTML(r.call) + '</td>' +
      '<td>' + escapeHTML(r.where || '') +
        (r.approx ? ' <span class="muted">~</span>' : '') + '</td>' +
      '<td>' + r.miles + ' mi</td>' +
      '<td>' + r.bearing + '&deg;' +
        (r.db !== undefined && r.db < -6
          ? ' <span style="color:var(--red)">' + r.db + ' dB</span>' : '') +
      '</td>' +
      '<td class="mono">' + (r.tone ? escapeHTML(String(r.tone)) : '&mdash;') +
      '</td></tr>';
  });
  out += '</table>';
  if (approx) {
    out += '<p class="tiny muted">~ placed to its county rather than its own ' +
      'site, so read that bearing as a direction to the county.</p>';
  }
  if (d.repeaters_from) {
    out += '<p class="tiny muted">List from ' + escapeHTML(d.repeaters_from) +
      '. Being in range on paper is not being in range: a hill between you ' +
      'and it wins every argument.</p>';
  }
  return out + '</div>';
}

/* ------------------------------------------------------------- sextant ---
   Where you are, from the sun and a clock.

   The arithmetic lives on the server, but the point of the tool is that it is
   shown rather than pronounced: somebody who might one day depend on this
   needs to have watched it work. So every correction that turns a sextant
   reading into a true altitude is listed with its sign and its reason, and the
   answer arrives with an honest uncertainty rather than a reassuring one. */

const SX_ROWS = document.getElementById('sx-rows');

function sxRow(n) {
  return '<tr>' +
    '<td class="mono muted">' + n + '</td>' +
    '<td class="row" style="gap:.3rem;flex-wrap:nowrap">' +
      '<input type="number" class="sx-deg" style="width:5.5rem" min="0" max="179" step="1" placeholder="deg">' +
      '<input type="number" class="sx-min" style="width:5.5rem" min="0" max="59.9" step="0.1" placeholder="min">' +
    '</td>' +
    '<td><input type="time" class="sx-time" step="1" style="width:9rem"></td>' +
    '<td><select class="sx-limb mono">' +
      '<option value="lower">lower</option>' +
      '<option value="upper">upper</option>' +
      '<option value="center">center</option>' +
    '</select></td>' +
    '<td><button class="btn sm ghost sx-now" title="stamp this row with the time now">now</button></td>' +
  '</tr>';
}

/* ------------------------------------------------------ the VNA trace ---
   What a NanoVNA puts on its screen, for an antenna that is still a plan.

   The point of drawing it rather than printing an SWR number is that the
   shape carries the instruction. A dip to the left of where you are means the
   antenna is long; a dip to the right means it is short; no dip at all means
   you are not looking in the right place. None of that survives being reduced
   to "2.4:1", which is what an SWR meter gives you and why an SWR meter
   cannot tell you which way to cut. */

const VN_W = 640, VN_H = 260, VN_L = 46, VN_R = 14, VN_T = 16, VN_B = 34;
const VN_TOP_SWR = 5;

function vnSwrY(swr) {                       // 1:1 at the floor, 5:1 at the ceiling
  const s = Math.max(1, Math.min(VN_TOP_SWR, swr || VN_TOP_SWR));
  return VN_H - VN_B - (s - 1) / (VN_TOP_SWR - 1) * (VN_H - VN_T - VN_B);
}

function vnPath(rows, key, lo, hi) {
  const pts = [];
  rows.forEach(r => {
    const v = r[key];
    if (v === null || v === undefined) return;
    const x = VN_L + (r.mhz - lo) / (hi - lo) * (VN_W - VN_L - VN_R);
    pts.push(x.toFixed(1) + ',' + vnSwrY(v).toFixed(1));
  });
  return pts.length ? 'M ' + pts.join(' L ') : '';
}

/* `extra` may carry a measured sweep and a cursor frequency. Everything is
   optional: the same chart draws a prediction alone, a measurement alone, or
   the two on top of each other, which is the comparison that teaches. */
function vnaChart(d, extra) {
  extra = extra || {};
  const rows = d.rows || [];
  if (!rows.length) return '<div class="tiny muted">no sweep</div>';
  const lo = extra.lo || rows[0].mhz, hi = extra.hi || rows[rows.length - 1].mhz;
  const X = mhz => VN_L + (mhz - lo) / (hi - lo) * (VN_W - VN_L - VN_R);
  const g = [];

  g.push('<rect x="' + VN_L + '" y="' + VN_T + '" width="' + (VN_W - VN_L - VN_R) +
         '" height="' + (VN_H - VN_T - VN_B) + '" fill="#0b1015" stroke="' +
         SX_LINE + '"/>');

  /* The 2:1 line is drawn heavier than the rest. It is not physics - nothing
     happens at 2:1 - but it is the number every rig's foldback is set near,
     so it is the line an operator is actually trying to get under. */
  [1.5, 2, 3, 5].forEach(s => {
    const y = vnSwrY(s);
    g.push('<line x1="' + VN_L + '" y1="' + y.toFixed(1) + '" x2="' + (VN_W - VN_R) +
           '" y2="' + y.toFixed(1) + '" stroke="' + (s === 2 ? '#4a5663' : '#222c36') +
           '" stroke-width="' + (s === 2 ? 1.2 : 0.8) + '"' +
           (s === 2 ? '' : ' stroke-dasharray="3 3"') + '/>');
    g.push('<text x="' + (VN_L - 6) + '" y="' + (y + 3.5).toFixed(1) + '" fill="' +
           SX_INK + '" font-size="10" text-anchor="end">' + s + ':1</text>');
  });

  const band = (d.antenna && d.antenna.band_2to1) || null;
  if (band && !band.wider_than_sweep) {
    g.push('<rect x="' + X(band.low_mhz).toFixed(1) + '" y="' + VN_T + '" width="' +
           Math.max(0, X(band.high_mhz) - X(band.low_mhz)).toFixed(1) + '" height="' +
           (VN_H - VN_T - VN_B) + '" fill="' + SX_OK + '" opacity=".07"/>');
  }

  for (let i = 0; i <= 4; i++) {
    const f = lo + (hi - lo) * i / 4, x = X(f);
    g.push('<line x1="' + x.toFixed(1) + '" y1="' + (VN_H - VN_B) + '" x2="' +
           x.toFixed(1) + '" y2="' + (VN_H - VN_B + 4) + '" stroke="' + SX_INK + '"/>');
    g.push('<text x="' + x.toFixed(1) + '" y="' + (VN_H - VN_B + 16) + '" fill="' +
           SX_INK + '" font-size="10" text-anchor="middle">' + f.toFixed(3) + '</text>');
  }
  g.push('<text x="' + ((VN_L + VN_W - VN_R) / 2) + '" y="' + (VN_H - 4) +
         '" fill="' + SX_INK + '" font-size="10" text-anchor="middle">MHz</text>');

  if (extra.cursor && extra.cursor >= lo && extra.cursor <= hi) {
    const x = X(extra.cursor);
    g.push('<line x1="' + x.toFixed(1) + '" y1="' + VN_T + '" x2="' + x.toFixed(1) +
           '" y2="' + (VN_H - VN_B) + '" stroke="#e6edf3" stroke-width="1" ' +
           'stroke-dasharray="4 3" opacity=".55"/>');
    g.push('<text x="' + (x + 4).toFixed(1) + '" y="' + (VN_T + 12) +
           '" fill="#e6edf3" font-size="10">where you transmit</text>');
  }

  if (d.feet) {
    const p = vnPath(rows, 'swr_in', lo, hi);
    if (p) g.push('<path d="' + p + '" fill="none" stroke="' + SX_GLASS +
                  '" stroke-width="1.6" stroke-dasharray="5 3"/>');
  }
  const main = vnPath(rows, 'swr', lo, hi);
  if (main) g.push('<path d="' + main + '" fill="none" stroke="' + SX_SUN +
                   '" stroke-width="2.2"/>');
  if (extra.measured && extra.measured.length) {
    const p = vnPath(extra.measured, 'swr', lo, hi);
    if (p) g.push('<path d="' + p + '" fill="none" stroke="' + SX_OK +
                  '" stroke-width="2"/>');
  }

  const best = d.antenna && d.antenna.best_mhz;
  if (best !== undefined && best !== null && best >= lo && best <= hi) {
    g.push('<circle cx="' + X(best).toFixed(1) + '" cy="' +
           vnSwrY(d.antenna.best_swr).toFixed(1) + '" r="4" fill="' + SX_SUN +
           '" stroke="#0b1015" stroke-width="1.5"/>');
  }

  const keys = [['antenna, at the feedpoint', SX_SUN, false]];
  if (d.feet) keys.push(['at the shack end of ' + highFtText(d.feet), SX_GLASS, true]);
  if (extra.measured && extra.measured.length) keys.push(['measured', SX_OK, false]);
  const legend = keys.map((k, i) =>
    '<span style="white-space:nowrap"><svg width="26" height="8" style="vertical-align:middle">' +
    '<line x1="1" y1="4" x2="25" y2="4" stroke="' + k[1] + '" stroke-width="2.4"' +
    (k[2] ? ' stroke-dasharray="5 3"' : '') + '/></svg> ' + k[0] + '</span>').join(
    '<span class="muted"> &nbsp;&middot;&nbsp; </span>');

  return '<svg viewBox="0 0 ' + VN_W + ' ' + VN_H + '" style="width:100%;max-width:' +
    VN_W + 'px">' + g.join('') + '</svg>' +
    '<div class="tiny muted" style="margin-top:.2rem">' + legend + '</div>';
}

/* The same sweep on a Smith chart, beside the SWR chart. SWR is a magnitude
   and throws the reactance away; this keeps it, so long against short - the
   question SWR alone cannot answer - is which half of the chart the trace
   crosses the middle line from. Everything here is drawn against 50 ohms,
   because that is what the instrument measures against and what the radio
   wants: a model on 75 ohm or window line is re-referenced from its own R and
   X rather than drawn against its line, so the two traces share one chart. */
function vnaSmith(d, measured) {
  const rows = (d && d.rows) || [];
  if (!rows.length && !(measured && measured.length)) return '';
  const g50 = (r, x) => {                     // Z -> reflection against 50 ohms
    const den = (r + 50) * (r + 50) + x * x;
    return den > 0 ? [(r * r + x * x - 2500) / den, 100 * x / den] : [1, 0];
  };
  const line = (pts, colour, dash) => pts.length < 2 ? '' :
    '<polyline points="' + pts.map(p => smXY(p[0], p[1]).map(n => n.toFixed(1)).join(',')).join(' ') +
    '" fill="none" stroke="' + colour + '" stroke-width="3"' +
    (dash ? ' stroke-dasharray="9 6"' : '') + ' opacity="0.9"/>';
  const g = [smithGrid(50, 1.8)];
  if (rows.length) {
    g.push(line(rows.map(r => g50(r.r, r.x)), SX_SUN, false));
    if (d.feet) g.push(line(rows.map(r => g50(r.r_in, r.x_in)), SX_GLASS, true));
  }
  if (measured && measured.length) {
    g.push(line(measured.map(r => [r.gx, r.gy]), SX_OK, false));
    /* Which end is the low frequency: a trace on a Smith chart has no axis,
       and the direction it turns is half of what it says. */
    const [sx, sy] = smXY(measured[0].gx, measured[0].gy);
    g.push('<circle cx="' + sx.toFixed(1) + '" cy="' + sy.toFixed(1) + '" r="7" fill="' + SX_OK + '"/>');
    g.push('<text x="' + (sx + 11).toFixed(1) + '" y="' + (sy + 5).toFixed(1) + '" fill="' + SX_OK +
           '" font-size="20">' + (+measured[0].mhz).toFixed(3) + '</text>');
  }
  const note = d && d.z0 && d.z0 !== 50
    ? ' The model is re-drawn against 50&nbsp;&#937;, not its ' + d.z0 + '&nbsp;&#937; line.' : '';
  return '<svg viewBox="0 0 580 560" style="width:100%;max-width:360px">' + g.join('') + '</svg>' +
    '<div class="tiny muted" style="margin-top:.2rem">Against 50&nbsp;&#937;. Center is the match; above the line ' +
    'is inductive (a resonant antenna too long), below capacitive (too short)' +
    (measured && measured.length ? '; the dot marks the low end of the sweep' : '') + '.' + note + '</div>';
}

/* The numbers under the trace: what a marker readout would say. */
function vnaMarkers(d) {
  const a = d.antenna || {}, sh = d.shack || {};
  const cell = (label, value, note) =>
    '<div class="panel stat"><span class="stat-label">' + label + '</span>' +
    '<span class="stat-value">' + value + '</span>' +
    '<span class="stat-note">' + (note || '') + '</span></div>';
  const band = a.band_2to1;
  return '<div class="grid cols-3 mt">' +
    cell('Resonance', a.resonance_mhz ? a.resonance_mhz.toFixed(3) + ' MHz' : '—',
         'where the reactance crosses zero') +
    cell('Best match', (a.best_swr !== undefined ? a.best_swr.toFixed(2) + ':1' : '—'),
         a.best_mhz ? 'at ' + a.best_mhz.toFixed(3) + ' MHz' : '') +
    cell('Under 2:1', band ? band.khz + ' kHz' : 'nowhere',
         band ? band.low_mhz.toFixed(3) + '–' + band.high_mhz.toFixed(3) +
           (band.wider_than_sweep ? ' (runs off the sweep)' : '') : 'not in this span') +
    (d.feet ? cell('At the shack', (sh.best_swr !== undefined ? sh.best_swr.toFixed(2) + ':1' : '—'),
         d.matched_loss_db + ' dB matched loss in ' + highFtText(d.feet)) : '') +
    '</div>';
}

/* --- the sweep on the Antennas tab, and the VNA tab ------------------------
   Both drive the same chart off the same endpoint. The only difference is
   that one of them can also ask a real instrument, and lay what it says over
   what the model predicted. */

let vnTimer = null;
function vnSoon(fn) {                 // a slider fires on every pixel of drag
  clearTimeout(vnTimer);
  vnTimer = setTimeout(fn, 110);
}

async function vnFetch(params) {
  try { return await api('/api/vna/sweep?' + new URLSearchParams(params)); }
  catch (e) { return null; }
}

function vnDraw(chartId, markerId, readId, d, extra) {
  if (!d) return;
  document.getElementById(chartId).innerHTML = vnaChart(d, extra);
  document.getElementById(markerId).innerHTML = vnaMarkers(d);
  document.getElementById(readId).innerHTML =
    (d.read || []).map(t => '<p style="margin:.35rem 0">' + t + '</p>').join('');
}

/* The Antennas tab. The trim slider is a length, not a frequency, because a
   length is what somebody is actually holding a pair of cutters over - and
   resonance goes inversely with it, so 5% long is a dip 5% low. */
async function avUpdate() {
  const trim = +document.getElementById('av-trim').value;
  const feet = +document.getElementById('av-feet').value;
  const f = parseFloat(document.getElementById('an-f').value);
  if (!isFinite(f) || f <= 0) return;
  document.getElementById('av-trim-v').textContent =
    trim.toFixed(2) + '% ' + (Math.abs(trim - 100) < 0.01 ? '(as calculated)'
      : trim > 100 ? '(long)' : '(short)');
  document.getElementById('av-feet-v').textContent =
    feet ? highFtText(feet) : 'measuring at the antenna';
  const d = await vnFetch({
    kind: document.getElementById('an-type').value,
    f0: (f / (trim / 100)).toFixed(6), center: f, span: 0.14,
    line: document.getElementById('av-line').value, feet: feet,
    r: LAB_FEED_R || '',
  });
  vnDraw('av-chart', 'av-markers', 'av-read', d, {cursor: f});
}

/* The VNA tab. Same chart, plus whatever the instrument on the bench says.
   `vnMeasured` is declared at the top of this file, not here - see the note
   beside it. */

/* What the instrument itself is set to, once it has said so - from driving it
   or from a sweep coming back. While this is known it owns the horizontal
   axis, because a chart that says 14.10-14.25 while the instrument in front
   of you is sweeping 14.00-14.35 is not a second opinion, it is a wrong
   caption. Touch the model's own center or span and it lets go: at that point
   the operator has taken the wheel and asked to look somewhere else. */
let vnFollow = null;

function vnFollowing(span) {
  if (!span) return;
  const lo = +span.low_mhz, hi = +span.high_mhz;
  // An instrument parked on a single frequency reports every point the same,
  // and a window with no width divides by zero and draws nothing. Decline to
  // follow that rather than take the axis somewhere it cannot come back from.
  if (!isFinite(lo) || !isFinite(hi) || hi <= lo) return;
  vnFollow = {low_mhz: lo, high_mhz: hi, points: span.points};
  const center = (lo + hi) / 2;
  const box = document.getElementById('vn-center');
  if (box) box.value = center.toFixed(3);   // set, not typed: fires nothing
  vnSoon(vnUpdate);
}

async function vnUpdate() {
  const f0 = parseFloat(document.getElementById('vn-f0').value);
  const feet = +document.getElementById('vn-feet').value;
  if (!isFinite(f0) || f0 <= 0) return;

  let center, span, lo, hi;
  if (vnFollow) {
    lo = vnFollow.low_mhz;
    hi = vnFollow.high_mhz;
    center = (lo + hi) / 2;
    span = (hi - lo) / center;
    document.getElementById('vn-span-v').textContent =
      'following the instrument: ' + lo.toFixed(3) + '–' + hi.toFixed(3) +
      ' MHz' + (vnFollow.points ? ', ' + vnFollow.points + ' points' : '');
  } else {
    const spanPct = +document.getElementById('vn-span').value;
    center = parseFloat(document.getElementById('vn-center').value) || f0;
    span = spanPct / 100;
    document.getElementById('vn-span-v').textContent = '±' + (spanPct / 2) + '%';
  }
  document.getElementById('vn-feet-v').textContent =
    feet ? highFtText(feet) : 'at the antenna';
  const d = await vnFetch({
    kind: document.getElementById('vn-kind').value,
    f0: f0, center: center, span: span,
    line: document.getElementById('vn-line').value, feet: feet,
  });
  if (!d) return;
  /* The axis is the instrument's when there is one, even where the model
     cannot follow it that far: the prediction is only defended near
     resonance, so a wide sweep draws it across the part it can answer for and
     leaves the rest to the measurement. Stretching the axis to fit the model
     instead would put the measured trace off the side of the picture, which
     is the bug this is here to stop. */
  vnDraw('vn-chart', 'vn-markers', 'vn-read', d, {
    cursor: center,
    measured: vnMeasured && vnMeasured.rows,
    lo: lo || d.low_mhz, hi: hi || d.high_mhz,
  });
  const smith = document.getElementById('vn-smith');
  if (smith) smith.innerHTML = vnaSmith(d, vnMeasured && vnMeasured.rows);
  window.vnLast = d;
}

function vnPorts(list, error) {
  const sel = document.getElementById('vn-port');
  sel.innerHTML = (list || []).map(p =>
    '<option value="' + p.device + '">' + p.device +
    (p.description ? ' — ' + p.description : '') + '</option>').join('');
  const any = (list || []).length > 0;
  document.getElementById('vn-id').disabled = !any;
  document.getElementById('vn-measure').disabled = !any;
  vnCtlEnable(any);
  const slots = document.getElementById('vn-ctl-slot');
  if (any && slots && !slots.options.length) {
    /* How many slots there are is the server's to say - five on an H, seven
       on an H4 - so it is asked once, when there is finally an instrument to
       ask about. */
    api('/api/vna/controls').then(c => {
      let html = '';
      for (let n = 0; n <= c.slots; n++) html += '<option>' + n + '</option>';
      slots.innerHTML = html;
    }).catch(() => { slots.innerHTML = '<option>0</option>'; });
  }
  document.getElementById('vn-dev').innerHTML = any
    ? (list[0].looks_right
        ? 'Found <b>' + escapeHTML(list[0].why) + '</b> on ' + list[0].device +
          '. Ask it what it is before sweeping.'
        : 'Found ' + list.length + ' serial port' + (list.length === 1 ? '' : 's') +
          ', none of which announces itself as a VNA. ' +
          escapeHTML(list[0].why) + '.')
    : '<span style="color:var(--amber)">' + escapeHTML(error || 'nothing found') +
      '</span> Plug it in, switch it on, and press again. On Linux you may need ' +
      'to be in the <span class="mono">dialout</span> group.';
}

/* ------------------------------------------------ driving the instrument */
/* Reading a VNA and driving one are different acts, and this is the second.
   Every press sends exactly one command and prints both halves of the
   exchange, because most of these are accepted in silence - "it said nothing"
   is the truth about this protocol rather than a shrug, and the instrument's
   own screen is two feet away and shows the rest.

   What may be sent is decided on the server, in one table, and so is the
   warning on anything that destroys work: this asks, is refused with the
   reason, puts that reason in front of the operator, and only then asks again
   having said it meant it. The page does not carry its own copy of what is
   dangerous, so the two cannot drift apart. */
/* A V2 (S-A-A-2) sends raw readings and is calibrated by ELMER, not by
   itself, so what ELMER holds for it is said wherever it matters: after
   "Ask what it is", and with every sweep. */
function vnCalWords(c) {
  if (!c) return '';
  if (!c.has) {
    return 'No calibration yet: ELMER calibrates a V2 itself. Set the span, then put the OPEN, ' +
      'SHORT and LOAD on the end of the jumper in turn, pressing each one\'s button below, then DONE.' +
      (c.measured && c.measured.length ? ' Measured so far: ' + c.measured.join(', ').toUpperCase() + '.' : '');
  }
  return 'ELMER\'s calibration: ' + c.low_mhz + '\u2013' + c.high_mhz + ' MHz, ' + c.points +
    ' points, made ' + escapeHTML(String(c.made || '').replace('T', ' ')) + ' UTC' +
    (c.applied ? ', applied.' : ', <b>not applied</b> \u2014 sweeps are raw.');
}

/* The calibration buttons, marked as each standard is measured, so the
   drill can be followed at a glance: OPEN, SHORT and LOAD turn green as
   they are done, and with a calibration made and none under way all of
   them and DONE stand green together. A V2 says what it holds
   (calibration.measured); an instrument that calibrates on its own screen
   says nothing, so there each button is marked as it succeeds and DONE or
   a reset clears the drill, and DONE marks it made as a V2's would be. */
function vnCalButtons() {
  return [...document.querySelectorAll('[data-vna="cal-step"], [data-vna="cal-done"]')];
}

function vnCalMarks(c) {
  if (!c) return;
  const measured = c.measured || [];
  const finished = c.has && !measured.length;
  vnCalButtons().forEach(b => {
    const v = b.getAttribute('data-vna') === 'cal-done' ? 'done' : b.getAttribute('data-value');
    const on = finished ? ['open', 'short', 'load', 'done'].includes(v) : measured.includes(v);
    b.classList.toggle('measured', on);
  });
}

function vnCalMarkStep(action, value) {
  if (action === 'cal-reset') { vnCalButtons().forEach(b => b.classList.remove('measured')); return; }
  if (action === 'cal-done') {       // made: the same look a V2's finished calibration has
    vnCalButtons().forEach(b => b.classList.toggle('measured', b.getAttribute('data-vna') === 'cal-done' ||
      ['open', 'short', 'load'].includes(b.getAttribute('data-value'))));
    return;
  }
  if (action !== 'cal-step') return;
  const done = document.querySelector('[data-vna="cal-done"]');
  if (done) done.classList.remove('measured');
  const b = document.querySelector('[data-vna="cal-step"][data-value="' + value + '"]');
  if (b) b.classList.add('measured');
}

function vnCtlEnable(on) {
  document.querySelectorAll('[data-vna]').forEach(b => { b.disabled = !on; });
}

function vnCtlSay(html, tone) {
  const box = document.getElementById('vn-ctl-out');
  if (!box) return;
  const line = document.createElement('div');
  line.className = 'small';
  line.style.cssText = 'border-left:2px solid ' + (tone || 'var(--line-2)') +
    ';padding:.2rem .6rem;margin-top:.35rem';
  line.innerHTML = html;
  box.prepend(line);
  while (box.children.length > 12) box.lastChild.remove();
}

function vnCtlValue(button) {
  const action = button.getAttribute('data-vna');
  if (action === 'cal-step') return button.getAttribute('data-value');
  if (action === 'save' || action === 'recall') {
    return parseInt(document.getElementById('vn-ctl-slot').value, 10);
  }
  if (action === 'sweep') {
    return {
      start_mhz: parseFloat(document.getElementById('vn-ctl-start').value),
      stop_mhz: parseFloat(document.getElementById('vn-ctl-stop').value),
      points: parseInt(document.getElementById('vn-ctl-points').value, 10),
    };
  }
  return null;
}

async function vnControl(button, confirmed) {
  const action = button.getAttribute('data-vna');
  const device = (document.getElementById('vn-port') || {}).value;
  if (!device) return;
  const label = button.textContent;
  button.disabled = true;
  button.textContent = 'Sending…';
  let d;
  try {
    d = await postJSON('/api/vna/control', {
      device: device, action: action, value: vnCtlValue(button),
      confirmed: !!confirmed,
    });
  } catch (err) {
    vnCtlSay('The server would not pass that on.', 'var(--red)');
    button.disabled = false; button.textContent = label;
    return;
  }
  button.disabled = false;
  button.textContent = label;

  if (!d.ok) {
    /* The refusal carries its own reason, which is the warning text. Asking
       again with that shown is the whole of the confirmation. */
    if (/^that one destroys/.test(d.error || '') && !confirmed &&
        confirm(d.error + '\n\nGo ahead?')) {
      return vnControl(button, true);
    }
    vnCtlSay(escapeHTML(d.error || 'refused'), 'var(--amber)');
    return;
  }
  const r = d.result;
  /* The instrument just told us where it is. That is the chart's window from
     now on - the whole point of setting a span is seeing it. */
  vnFollowing(r.span);
  const span = r.span
    ? ' &middot; now sweeping <b>' + r.span.low_mhz + '–' + r.span.high_mhz +
      ' MHz</b> over ' + r.span.points + ' points'
    : '';
  if (r.calibration) vnCtlSay(vnCalWords(r.calibration), 'var(--line-2)');
  if (r.calibration) vnCalMarks(r.calibration);
  else vnCalMarkStep(action, button.getAttribute('data-value'));
  vnCtlSay('<span class="mono">' + escapeHTML(r.sent) + '</span> &rarr; ' +
    (r.said ? '<span class="mono">' + escapeHTML(r.said) + '</span>'
            : '<span class="muted">accepted without comment</span>') + span,
    'var(--green)');
}

document.addEventListener('click', e => {
  const b = e.target.closest('[data-vna]');
  if (b && !b.disabled) vnControl(b, false);
});

if (document.getElementById('vn-chart')) {
  /* The analyzer's antenna is the station's (elmer.js): it opens on the one
     chosen last anywhere, and choosing one here chooses it everywhere. A
     length of coax on the analyzer is a cable being measured, not the
     station's antenna, and is not written. */
  const vnKind = document.getElementById('vn-kind');
  if (vnKind) {
    const st = stationAntenna();
    if (st && [...vnKind.options].some(o => o.value === st.kind)) vnKind.value = st.kind;
    vnKind.addEventListener('change', () => {
      /* A duck is a VHF and UHF antenna: chosen with an HF frequency in the
         box, it opens on 2 m rather than sweeping nonsense on 20. */
      const f0 = document.getElementById('vn-f0'), c = document.getElementById('vn-center');
      if (vnKind.value === 'duck' && f0 && (parseFloat(f0.value) || 0) < 28) {
        f0.value = '146.000';
        if (c) c.value = '146.000';
      }
      if (ANTENNA_KINDS.includes(vnKind.value)) setStationAntenna({kind: vnKind.value}, 'analyzer');
    });
    document.addEventListener('station-antenna', e => {
      const got = e.detail;
      if (got && [...vnKind.options].some(o => o.value === got.kind) && vnKind.value !== got.kind) {
        vnKind.value = got.kind;
        vnSoon(vnUpdate);
      }
    });
  }
  ['vn-f0', 'vn-center', 'vn-span', 'vn-kind', 'vn-line', 'vn-feet'].forEach(id => {
    const el = document.getElementById(id);
    // Moving the window by hand is a request to look somewhere else, so the
    // chart stops following the instrument until it is driven again.
    const own = (id === 'vn-center' || id === 'vn-span');
    el.addEventListener('input', () => {
      if (own) vnFollow = null;
      vnSoon(vnUpdate);
    });
    el.addEventListener('change', () => {
      if (own) vnFollow = null;
      vnSoon(vnUpdate);
    });
  });

  document.getElementById('vn-find').addEventListener('click', async e => {
    e.target.disabled = true;
    try {
      const d = await api('/api/vna/ports');
      vnPorts(d.ports, d.error);
    } catch (err) {
      document.getElementById('vn-dev').textContent = 'could not look for ports';
    }
    e.target.disabled = false;
  });

  document.getElementById('vn-id').addEventListener('click', async e => {
    const dev = document.getElementById('vn-port').value;
    e.target.disabled = true;
    document.getElementById('vn-dev').textContent = 'asking ' + dev + '…';
    try {
      const d = await api('/api/vna/identify?device=' + encodeURIComponent(dev));
      const fwBtn = document.getElementById('vn-fw');
      if (fwBtn) fwBtn.hidden = !(d.ok && d.info.family === 'v2' && !d.info.bootloader);
      document.getElementById('vn-dev').innerHTML = d.ok
        ? '<b>' + escapeHTML(dev) + '</b> answers:<pre class="mono tiny" ' +
          'style="white-space:pre-wrap;margin:.3rem 0">' +
          escapeHTML((d.info.info || '') + '\n' + (d.info.version || '')).trim() +
          '</pre>' + (d.info.family === 'v2'
            ? (d.info.updates ? '<div class="small">' + escapeHTML(d.info.updates.words) + '</div>' : '') +
              '<div class="small">' + vnCalWords(d.info.calibration) + '</div>'
            : '')
        : '<span style="color:var(--amber)">' + escapeHTML(d.error) + '</span>';
      if (d.ok && d.info.calibration) vnCalMarks(d.info.calibration);
    } catch (err) {
      document.getElementById('vn-dev').textContent = 'no answer from ' + dev;
    }
    e.target.disabled = false;
  });

  /* A V2's firmware: the official releases ELMER knows for its model, with
     what each changed and its checksum, and then the vendor's own page asked
     whether it lists anything newer. The instrument cannot say which of two
     builds that both report 1.2 it is running, and this says so. Nothing is
     written to the instrument: updating it is the vendor's procedure, from
     its bootloader, and the page points there. */
  const fwBtn = document.getElementById('vn-fw');
  if (fwBtn) fwBtn.addEventListener('click', async e => {
    const dev = document.getElementById('vn-port').value;
    e.target.disabled = true;
    const box = document.getElementById('vn-dev');
    box.innerHTML = 'reading the firmware from ' + escapeHTML(dev) + ' and asking the vendor\'s page\u2026';
    try {
      const d = await api('/api/vna/firmware?online=1&device=' + encodeURIComponent(dev));
      if (!d.ok) { box.innerHTML = '<span style="color:var(--amber)">' + escapeHTML(d.error) + '</span>'; }
      else {
        const u = d.updates || {};
        box.innerHTML = '<b>' + escapeHTML(d.model || 'NanoVNA V2') + '</b>, reporting firmware ' +
          escapeHTML(u.reported || '?') + '. ' + escapeHTML(u.words || '') +
          (u.releases ? '<ul class="small" style="margin:.4rem 0">' + u.releases.map(r =>
            '<li><b>' + escapeHTML(r.release) + '</b> (' + escapeHTML(r.status) + ') &mdash; ' + escapeHTML(r.notes) +
            '. <a href="' + escapeHTML(r.url) + '">' + escapeHTML(r.url.split('/').pop()) + '</a>, ' + r.bytes.toLocaleString() +
            ' bytes, SHA-256 <span class="mono tiny">' + escapeHTML(r.sha256) + '</span></li>').join('') + '</ul>' : '') +
          (d.page ? '<div class="small">' + escapeHTML(d.page.words) + '</div>'
                  : '<div class="small" style="color:var(--amber)">' + escapeHTML(d.page_error || '') + '</div>') +
          '<div class="tiny muted">Updating is done from the instrument\'s bootloader, with the vendor\'s procedure ' +
          '(<a href="' + escapeHTML(u.page || 'https://nanorfe.com/nanovna-firmware.html') + '">nanorfe.com</a>). ' +
          'Use only an image for this exact model: a V2 Plus image on a Plus4, or the other way round, will not run.</div>';
      }
    } catch (err) {
      box.textContent = 'could not check the firmware';
    }
    e.target.disabled = false;
  });

  document.getElementById('vn-measure').addEventListener('click', async e => {
    const dev = document.getElementById('vn-port').value;
    const d = window.vnLast;
    if (!d) return;
    /* Where the instrument is, if it has said - otherwise the window on
       screen. Imposing the model's span here would undo the span somebody
       had just set on the instrument, which is the opposite of driving it. */
    const low = vnFollow ? vnFollow.low_mhz : d.low_mhz;
    const high = vnFollow ? vnFollow.high_mhz : d.high_mhz;
    const points = (vnFollow && vnFollow.points) || 101;
    e.target.disabled = true;
    document.getElementById('vn-dev').innerHTML =
      'sweeping ' + low.toFixed(3) + '–' + high.toFixed(3) +
      ' MHz on ' + escapeHTML(dev) + '… this takes a few seconds.';
    try {
      const got = await api('/api/vna/measure?device=' + encodeURIComponent(dev) +
        '&start=' + low + '&stop=' + high + '&points=' + points);
      if (got.ok) {
        vnMeasured = got.sweep;
        // What came back is what it actually swept, which is not always what
        // it was asked for - so the axis follows the data, not the request.
        vnFollowing({low_mhz: got.sweep.low_mhz, high_mhz: got.sweep.high_mhz,
                     points: got.sweep.points});
        const calNote = got.sweep.calibration && got.sweep.calibration.note
          ? '<div style="color:var(--amber)"><b>' + escapeHTML(got.sweep.calibration.note) + '</b></div>' : '';
        document.getElementById('vn-dev').innerHTML = calNote +
          '<span style="color:var(--green)">' + got.sweep.points +
          ' points back from ' + escapeHTML(dev) + '.</span> The green trace is ' +
          'what it measured. Where it disagrees with the model, believe the ' +
          'instrument &mdash; but check the calibration below before you believe ' +
          'either of them.';
        /* "There is no green trace" has three causes and none of them is a
           drawing bug, so the page says which one it is rather than leaving
           somebody hunting for one.

           SWR is not defined at or past |G| = 1: the formula divides by
           (1 - |G|), and past unity more has come back than went out, which
           nothing passive does. Those points are null, they are missing from
           the trace, and if they all are then the trace is genuinely empty.
           That is the ordinary look of an instrument with no calibration
           loaded - and it is exactly what the Smith chart draws well, because
           there the same points land outside the circle instead of vanishing.

           Failing that, the scale here stops at 5:1, so a sweep entirely
           above it is drawn along the very top of the frame where it reads as
           part of the border. */
        const rows = got.sweep.rows || [];
        const drawn = rows.filter(r => r.swr !== null);
        const unity = got.sweep.over_unity || 0;
        let why = '';
        if (!drawn.length) {
          why = 'There is no SWR trace because SWR is not defined for any of ' +
            'it: every point came back at or past total reflection, |&#915;| ' +
            '&ge; 1, meaning more returned than went out. No passive antenna ' +
            'does that, so this is an instrument with no calibration loaded, ' +
            'or an open port. Take it to the Smith chart tab - it draws these ' +
            'points outside the circle, which is the picture that says so.';
        } else if (unity) {
          why = unity + ' of ' + rows.length + ' points came back at |&#915;| ' +
            '&ge; 1 and are missing from the trace, because SWR is not defined ' +
            'there. That is usually the calibration rather than the antenna.';
        } else if (drawn.every(r => r.swr >= 5)) {
          why = 'Every point is above 5:1, which is the top of this scale ' +
            '&mdash; the green trace is pinned along the ceiling rather than ' +
            'missing. An open port, no calibration, or the standards measured ' +
            'at the wrong end of the coax all look like this.';
        }
        if (why) {
          document.getElementById('vn-dev').innerHTML +=
            ' <span style="color:var(--amber)">' + why + '</span>';
        }
        // The other tab can offer it now, whether or not anybody goes there.
        smMeasSync();
        const ex = document.getElementById('vn-export');
        if (ex) ex.hidden = false;         // there is now something to export
        vnUpdate();
      } else {
        document.getElementById('vn-dev').innerHTML =
          '<span style="color:var(--amber)">' + escapeHTML(got.error) + '</span>';
      }
    } catch (err) {
      document.getElementById('vn-dev').textContent = 'the sweep did not come back';
    }
    e.target.disabled = false;
  });

  /* Out of the building. A sweep is the one number in this program that was
     measured rather than modelled, and a measurement that cannot leave the
     machine it was taken on is half a measurement. Touchstone is what the
     modeling packages, NanoVNA-Saver and an antenna manufacturer all read, so
     that is what goes out - the raw reflection coefficient the instrument
     handed back, not a picture of it and not a conversion of it.

     The file is fetched rather than linked because it is a POST: the sweep
     lives in this page and nowhere else, so it has to be sent up to be
     written. The blob is what turns the reply into a save dialog. */
  const exportBtn = document.getElementById('vn-export');
  if (exportBtn) exportBtn.addEventListener('click', async () => {
    if (!vnMeasured || !(vnMeasured.rows || []).length) return;
    const was = exportBtn.textContent;
    exportBtn.disabled = true; exportBtn.textContent = 'Writing\u2026';
    try {
      const kind = (document.getElementById('an-type') || {}).value || '';
      const res = await fetch('/api/vna/s1p', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          rows: vnMeasured.rows, device: vnMeasured.device,
          note: kind ? 'Antenna under test: ' + kind : ''})});
      if (!res.ok) throw new Error(res.status);
      const name = (res.headers.get('Content-Disposition') || '')
        .match(/filename="([^"]+)"/);
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement('a');
      a.href = url; a.download = name ? name[1] : 'sweep.s1p';
      document.body.appendChild(a); a.click(); a.remove();
      URL.revokeObjectURL(url);
      toast('Saved ' + (name ? name[1] : 'the sweep'),
            'Touchstone .s1p - any antenna program will read it');
    } catch (err) { toast('Could not write it', 'See data/elmer.log'); }
    exportBtn.disabled = false; exportBtn.textContent = was;
  });

  vnUpdate();
}

if (document.getElementById('av-chart')) {
  ['av-trim', 'av-feet', 'av-line', 'an-f', 'an-type'].forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    el.addEventListener('input', () => vnSoon(avUpdate));
    el.addEventListener('change', () => vnSoon(avUpdate));
  });
  avUpdate();
}

/* ------------------------------------------------- drawing the sextant ---
   The Smith chart is drawn rather than described because a transformation can
   only be watched. A sextant is drawn for a plainer reason: the skill has
   died, and the words "bring the lower limb tangent to the horizon and rock
   for the bottom of the arc" mean nothing at all to somebody who has never
   seen the thing. Three pictures - what the parts are, why the light gets to
   your eye at all, and what you are looking at while you do it. */

const SX_INK = '#8b98a5', SX_LINE = '#4a5663', SX_DIM = '#2f3a46',
      SX_SUN = '#ffb454', SX_GLASS = '#5b6b7d', SX_OK = '#3fb950';

function sxLabel(x, y, text, anchor) {
  return '<text x="' + x + '" y="' + y + '" fill="' + SX_INK +
    '" font-size="11" text-anchor="' + (anchor || 'start') + '">' + text + '</text>';
}

function sxLead(x1, y1, x2, y2) {
  return '<line x1="' + x1 + '" y1="' + y1 + '" x2="' + x2 + '" y2="' + y2 +
    '" stroke="' + SX_LINE + '" stroke-width="0.8" stroke-dasharray="2 2"/>';
}

/* --- 1. the instrument, with its parts named -------------------------------
   Pivot at the top, arc below it: the frame is a sector of sixty degrees,
   which is where the name comes from. The arc is graduated to a hundred and
   twenty, which is the fact the next picture explains. */
function sxInstrument() {
  const P = [330, 92], R = 196, IN = 150, ARM = 97;
  const at = (deg, r) => [P[0] + r * Math.cos(deg * Math.PI / 180),
                          P[1] + r * Math.sin(deg * Math.PI / 180)];
  const xy = a => a[0].toFixed(1) + ' ' + a[1].toFixed(1);
  const arm = at(ARM, R), g = [];

  g.push('<path d="M ' + xy(P) + ' L ' + xy(at(60, R)) + ' A ' + R + ' ' + R +
         ' 0 0 1 ' + xy(at(120, R)) + ' Z" fill="#151b23" stroke="' + SX_LINE +
         '" stroke-width="1.4"/>');
  g.push('<path d="M ' + xy(at(90, 44)) + ' L ' + xy(at(67, IN)) + ' A ' + IN +
         ' ' + IN + ' 0 0 1 ' + xy(at(113, IN)) + ' Z" fill="#0d1117" stroke="' +
         SX_DIM + '" stroke-width="1"/>');

  /* Ticks every 2.5 degrees of frame. The numbers are twice that, which is the
     whole trick of the instrument and is why they are worth drawing on. */
  for (let d = 60; d <= 120.01; d += 2.5) {
    const major = Math.abs(d % 5) < 0.01;
    g.push('<line x1="' + xy(at(d, R)) .replace(' ', '" y1="') + '" x2="' +
           xy(at(d, major ? R - 14 : R - 8)).replace(' ', '" y2="') +
           '" stroke="' + SX_INK + '" stroke-width="' + (major ? 1.1 : 0.6) + '"/>');
    if (Math.abs(d - 60) % 30 < 0.01) {          // 0, 60, 120 only: enough to
                                                 // make the point, and it
                                                 // leaves room for the callouts
      const t = at(d, R + 20);
      g.push('<text x="' + t[0].toFixed(1) + '" y="' + t[1].toFixed(1) +
             '" fill="' + SX_INK + '" font-size="11" text-anchor="middle" ' +
             'dominant-baseline="middle">' + Math.round((d - 60) * 2) + '</text>');
    }
  }

  g.push('<line x1="' + P[0] + '" y1="' + P[1] + '" x2="' + arm[0].toFixed(1) +
         '" y2="' + arm[1].toFixed(1) + '" stroke="' + SX_INK +
         '" stroke-width="8" stroke-linecap="round"/>');
  g.push('<line x1="' + P[0] + '" y1="' + P[1] + '" x2="' + arm[0].toFixed(1) +
         '" y2="' + arm[1].toFixed(1) + '" stroke="#c9d4e0" stroke-width="2.4"/>');
  g.push('<circle cx="' + arm[0].toFixed(1) + '" cy="' + arm[1].toFixed(1) +
         '" r="15" fill="#151b23" stroke="' + SX_INK + '" stroke-width="1.6"/>');
  g.push('<circle cx="' + arm[0].toFixed(1) + '" cy="' + arm[1].toFixed(1) +
         '" r="7.5" fill="' + SX_DIM + '"/>');
  g.push('<g transform="translate(' + P[0] + ',' + P[1] + ') rotate(-22)">' +
         '<rect x="-3.5" y="-20" width="7" height="40" rx="1.5" fill="#dfe7ef" ' +
         'stroke="' + SX_LINE + '"/></g>');

  g.push('<g transform="translate(240,198) rotate(-58)">' +
         '<rect x="-3.5" y="-21" width="7" height="21" rx="1.5" fill="#dfe7ef" ' +
         'stroke="' + SX_LINE + '"/>' +
         '<rect x="-3.5" y="0" width="7" height="21" rx="1.5" fill="none" ' +
         'stroke="' + SX_GLASS + '" stroke-dasharray="3 2"/></g>');
  g.push('<g transform="translate(289,144) rotate(-58)">' +
         '<rect x="-12" y="-4" width="10" height="17" fill="#8a6427"/>' +
         '<rect x="-1" y="-4" width="10" height="17" fill="#5c421d"/></g>');
  g.push('<g transform="translate(207,250) rotate(-58)">' +
         '<rect x="-5" y="-4" width="10" height="15" fill="#3a4a5a"/></g>');
  g.push('<rect x="112" y="190" width="116" height="18" rx="6" fill="#151b23" ' +
         'stroke="' + SX_INK + '" stroke-width="1.3"/>');
  g.push('<circle cx="112" cy="199" r="11" fill="#0d1117" stroke="' + SX_INK +
         '" stroke-width="1.3"/>');
  g.push('<rect x="356" y="140" width="27" height="78" rx="12" fill="#20160c" ' +
         'stroke="' + SX_LINE + '" stroke-width="1.2"/>');

  /* Numbered callouts against a list, rather than leader lines to text this
     code cannot measure and therefore cannot aim. */
  const marks = [[330, 74], [296, 158], [285, 126], [369, 150],
                 [366, 300], [222, 212], [196, 262], [150, 199], [212, 306]];
  const leads = [null, [318, 170], null, null, [325, 292], [236, 202],
                 [205, 252], null, [244, 276]];
  leads.forEach((l, i) => {
    if (l) g.push('<line x1="' + marks[i][0] + '" y1="' + marks[i][1] +
                  '" x2="' + l[0] + '" y2="' + l[1] + '" stroke="' + SX_LINE +
                  '" stroke-width="0.9"/>');
  });
  marks.forEach((m, i) => {
    g.push('<circle cx="' + m[0].toFixed(1) + '" cy="' + m[1].toFixed(1) +
           '" r="10" fill="#0d1117" stroke="' + SX_SUN + '" stroke-width="1.4"/>');
    g.push('<text x="' + m[0].toFixed(1) + '" y="' + m[1].toFixed(1) +
           '" fill="' + SX_SUN + '" font-size="11" text-anchor="middle" ' +
           'dominant-baseline="central">' + (i + 1) + '</text>');
  });

  const legend = [
    'Index mirror, fully silvered. It is fixed to the arm, so it turns when the arm does.',
    'Index arm. Swinging it is how you bring the sun down.',
    'Index shades. These go in <b>before</b> the instrument comes near your eye.',
    'Handle, on the back. The frame is held, never the arm.',
    'Micrometer drum and vernier: degrees come off the arc, minutes off here.',
    'Horizon glass. Silvered on one half, clear on the other, so you see the reflected sun and the real horizon at once.',
    'Horizon shades, for glare coming off water.',
    'Telescope. It looks at the horizon glass, not at the sky.',
    'The arc. Sixty degrees of frame &mdash; that is where the name comes from &mdash; graduated to 120.',
  ];
  return '<div class="row" style="gap:1.1rem;align-items:flex-start;flex-wrap:wrap">' +
    '<div style="flex:1 1 380px;min-width:300px">' +
      '<svg viewBox="0 0 470 330" style="width:100%">' + g.join('') + '</svg></div>' +
    '<div style="flex:1 1 250px;min-width:240px"><ol class="small muted" ' +
      'style="margin:0;padding-left:1.3rem;line-height:1.45">' +
      legend.map(t => '<li>' + t + '</li>').join('') + '</ol></div></div>';
}

/* --- 2. why it works at all -----------------------------------------------
   The part nobody guesses: you are not looking at the sun through the
   instrument. You are looking straight ahead at the horizon, through a piece
   of clear glass - and the sun has been folded down onto it by two mirrors.
   Both arrive at the same eye at the same instant, which is what makes the
   comparison possible from a moving deck. */
function sxOptics() {
  const SUN = [608, 56], IM = [558, 170], HG = [252, 238], EYE = [92, 266];
  const g = [];

  /* A mirror at b turning a ray a->b into b->c lies along the bisector, so it
     is drawn at the angle it would really sit at rather than a guessed one.
     Getting this wrong is what made the first attempt read as a straight
     line with a kink in it. */
  const unit = (p, q) => {
    const dx = q[0] - p[0], dy = q[1] - p[1], m = Math.hypot(dx, dy);
    return [dx / m, dy / m];
  };
  const mirrorDeg = (a, b, c) => {
    const u = unit(a, b), v = unit(b, c);
    const n = [v[0] - u[0], v[1] - u[1]];
    return Math.atan2(n[1], n[0]) * 180 / Math.PI + 90;
  };

  g.push('<line x1="690" y1="' + EYE[1] + '" x2="' + EYE[0] + '" y2="' + EYE[1] +
         '" stroke="' + SX_GLASS + '" stroke-width="1.8"/>');
  g.push('<text x="688" y="' + (EYE[1] + 18) + '" fill="' + SX_GLASS +
         '" font-size="11" text-anchor="end">the horizon, straight through the clear half</text>');

  g.push('<circle cx="' + SUN[0] + '" cy="' + SUN[1] + '" r="18" fill="' + SX_SUN + '"/>');
  for (let a = 0; a < 360; a += 45) {
    const rad = a * Math.PI / 180;
    g.push('<line x1="' + (SUN[0] + 24 * Math.cos(rad)).toFixed(1) + '" y1="' +
           (SUN[1] + 24 * Math.sin(rad)).toFixed(1) + '" x2="' +
           (SUN[0] + 33 * Math.cos(rad)).toFixed(1) + '" y2="' +
           (SUN[1] + 33 * Math.sin(rad)).toFixed(1) + '" stroke="' + SX_SUN +
           '" stroke-width="1.7"/>');
  }

  g.push('<polyline points="' + (SUN[0] - 8) + ',' + (SUN[1] + 24) + ' ' +
         IM + ' ' + HG + ' ' + EYE + '" fill="none" stroke="' + SX_SUN +
         '" stroke-width="2.2" stroke-linejoin="round"/>');
  /* Arrowheads placed along each leg, pointing the way the light travels. */
  [[SUN, IM, 0.55], [IM, HG, 0.5], [HG, EYE, 0.5]].forEach(([a, b, t]) => {
    const x = a[0] + (b[0] - a[0]) * t, y = a[1] + (b[1] - a[1]) * t;
    const deg = Math.atan2(b[1] - a[1], b[0] - a[0]) * 180 / Math.PI;
    g.push('<path d="M -6 -6 L 5 0 L -6 6" fill="none" stroke="' + SX_SUN +
           '" stroke-width="2" transform="translate(' + x.toFixed(1) + ',' +
           y.toFixed(1) + ') rotate(' + deg.toFixed(1) + ')"/>');
  });

  g.push('<g transform="translate(' + IM[0] + ',' + IM[1] + ') rotate(' +
         mirrorDeg(SUN, IM, HG).toFixed(1) + ')">' +
         '<rect x="-4" y="-30" width="8" height="60" rx="2" fill="#dfe7ef" ' +
         'stroke="' + SX_LINE + '"/></g>');
  g.push('<g transform="translate(' + HG[0] + ',' + HG[1] + ') rotate(' +
         mirrorDeg(IM, HG, EYE).toFixed(1) + ')">' +
         '<rect x="-4" y="-46" width="8" height="46" rx="2" fill="#dfe7ef" ' +
         'stroke="' + SX_LINE + '"/>' +
         '<rect x="-4" y="0" width="8" height="46" rx="2" fill="none" stroke="' +
         SX_GLASS + '" stroke-width="1.4" stroke-dasharray="4 3"/></g>');

  g.push('<circle cx="' + EYE[0] + '" cy="' + EYE[1] + '" r="16" fill="#151b23" ' +
         'stroke="' + SX_INK + '" stroke-width="1.6"/>');
  g.push('<circle cx="' + EYE[0] + '" cy="' + EYE[1] + '" r="5.5" fill="' + SX_INK + '"/>');

  g.push('<text x="' + EYE[0] + '" y="304" fill="' + SX_INK + '" font-size="11" ' +
         'text-anchor="middle">your eye</text>');
  g.push('<text x="' + (IM[0] - 22) + '" y="' + (IM[1] + 56) + '" fill="' + SX_INK +
         '" font-size="11" text-anchor="end">index mirror, on the arm</text>');
  g.push('<text x="' + (HG[0] + 20) + '" y="192" fill="' + SX_INK +
         '" font-size="11">horizon glass &mdash; silvered above&hellip;</text>');
  g.push('<text x="' + (HG[0] + 20) + '" y="300" fill="' + SX_GLASS +
         '" font-size="11">&hellip;and clear below</text>');
  g.push('<text x="16" y="40" fill="' + SX_SUN + '" font-size="12.5">' +
         'Swing the arm and the sun slides down your eyepiece to meet the horizon.</text>');
  g.push('<text x="16" y="62" fill="' + SX_INK + '" font-size="11">' +
         'Turn a mirror through an angle and the beam turns through twice it,</text>');
  g.push('<text x="16" y="79" fill="' + SX_INK + '" font-size="11">' +
         'which is why sixty degrees of frame is graduated to a hundred and twenty.</text>');
  return '<svg viewBox="0 0 700 320" style="width:100%;max-width:700px">' +
    g.join('') + '</svg>';
}

/* --- 3. what you actually see, step by step -------------------------------- */
const SX_VIEW = [
  {title: 'Shades in, arc at zero, look at the sun',
   note: 'Set the arc to zero and put the index shades in <b>before</b> the ' +
         'instrument comes up to your eye. Now look straight at the sun ' +
         'through it. Both images sit together, because at zero the mirrors ' +
         'are parallel.',
   suns: [[0, -46, 1]], horizon: null},
  {title: 'Swing the arm: the sun comes down',
   note: 'Keeping the sun in view, turn the index arm. Its image slides down ' +
         'the field. Follow it down, lowering the instrument as you go, until ' +
         'the horizon comes into the bottom of the view.',
   suns: [[0, -46, .25], [0, 4, 1]], horizon: 64, arrow: true},
  {title: 'Rock it: the sun swings an arc',
   note: 'Tilt the sextant slowly side to side. The sun swings through an arc ' +
         'and dips lowest when the instrument is truly vertical. <b>That</b> ' +
         'is the reading &mdash; a sight taken without rocking is always too high.',
   suns: [[-58, 8, .3], [0, 30, 1], [58, 8, .3]], horizon: 64, swing: true},
  {title: 'Contact: lower limb just kisses the horizon',
   note: 'At the bottom of the swing, turn the micrometer until the sun’s ' +
         'lower edge sits exactly on the horizon &mdash; touching, not ' +
         'overlapping. Call the instant. <b>Then</b> read the arc; it will not move.',
   suns: [[0, 42, 1]], horizon: 64, contact: true},
  {title: 'Inland: the same thing, twice over',
   note: 'With a pan of water there is no horizon, so you bring the real sun ' +
         'down to its own reflection until the two discs touch. The arc then ' +
         'reads <b>twice</b> the altitude &mdash; type in what it says and let ' +
         'ELMER halve it.',
   suns: [[0, -13, 1], [0, 29, .55]], horizon: null, pan: true},
];

function sxEyepiece(step) {
  const v = SX_VIEW[step] || SX_VIEW[0];
  const CX = 150, CY = 140, RAD = 112, g = [];
  g.push('<defs><clipPath id="sx-field"><circle cx="' + CX + '" cy="' + CY +
         '" r="' + RAD + '"/></clipPath></defs>');
  g.push('<circle cx="' + CX + '" cy="' + CY + '" r="' + RAD +
         '" fill="#0b1015" stroke="' + SX_LINE + '" stroke-width="3"/>');
  g.push('<g clip-path="url(#sx-field)">');
  if (v.horizon !== null && v.horizon !== undefined) {
    const y = CY + v.horizon;
    g.push('<rect x="' + (CX - RAD) + '" y="' + y + '" width="' + (RAD * 2) +
           '" height="' + RAD + '" fill="#111c26"/>');
    g.push('<line x1="' + (CX - RAD) + '" y1="' + y + '" x2="' + (CX + RAD) +
           '" y2="' + y + '" stroke="' + SX_GLASS + '" stroke-width="2"/>');
  }
  if (v.pan) {
    g.push('<line x1="' + (CX - RAD) + '" y1="' + (CY + 8) + '" x2="' +
           (CX + RAD) + '" y2="' + (CY + 8) + '" stroke="' + SX_DIM +
           '" stroke-width="1" stroke-dasharray="4 4"/>');
  }
  if (v.swing) {
    g.push('<path d="M ' + (CX - 76) + ' ' + (CY - 6) + ' Q ' + CX + ' ' +
           (CY + 56) + ' ' + (CX + 76) + ' ' + (CY - 6) + '" fill="none" ' +
           'stroke="' + SX_SUN + '" stroke-width="1" stroke-dasharray="3 3" ' +
           'opacity=".65"/>');
  }
  if (v.arrow) {
    g.push('<path d="M ' + (CX + 62) + ' ' + (CY - 40) + ' L ' + (CX + 62) +
           ' ' + (CY - 6) + '" stroke="' + SX_SUN + '" stroke-width="1.6" ' +
           'opacity=".8"/><path d="M ' + (CX + 56) + ' ' + (CY - 12) + ' L ' +
           (CX + 62) + ' ' + (CY - 2) + ' L ' + (CX + 68) + ' ' + (CY - 12) +
           '" fill="none" stroke="' + SX_SUN + '" stroke-width="1.6" opacity=".8"/>');
  }
  v.suns.forEach(([dx, dy, op]) =>
    g.push('<circle cx="' + (CX + dx) + '" cy="' + (CY + dy) + '" r="21" fill="' +
           SX_SUN + '" opacity="' + op + '"/>'));
  if (v.contact) {
    g.push('<circle cx="' + CX + '" cy="' + (CY + 42) + '" r="21" fill="none" ' +
           'stroke="' + SX_OK + '" stroke-width="2"/>');
  }
  g.push('</g>');
  return '<svg viewBox="0 0 300 300" style="width:100%;max-width:300px">' +
    g.join('') + '</svg>';
}

function sxShowStep(n) {
  const view = document.getElementById('sx-eyepiece');
  if (!view) return;
  const step = Math.max(0, Math.min(SX_VIEW.length - 1, n));
  view.dataset.step = step;
  view.innerHTML = sxEyepiece(step);
  document.getElementById('sx-step-title').innerHTML =
    '<b>' + (step + 1) + '.</b> ' + SX_VIEW[step].title;
  document.getElementById('sx-step-note').innerHTML = SX_VIEW[step].note;
  document.querySelectorAll('#sx-steps button').forEach((b, i) => {
    b.classList.toggle('primary', i === step);
    b.classList.toggle('ghost', i !== step);
  });
}

function sxDrawArt() {
  const a = document.getElementById('sx-instrument');
  if (!a || a.dataset.drawn) return;
  a.innerHTML = sxInstrument();
  document.getElementById('sx-optics').innerHTML = sxOptics();
  const steps = document.getElementById('sx-steps');
  steps.innerHTML = SX_VIEW.map((v, i) =>
    '<button class="btn sm ghost" data-step="' + i + '">' + (i + 1) + '</button>').join('');
  steps.addEventListener('click', e => {
    const b = e.target.closest('button[data-step]');
    if (b) sxShowStep(+b.dataset.step);
  });
  sxShowStep(0);
  a.dataset.drawn = '1';
}

/* A worked example, because "here is a form, take three sights" asks somebody
   to buy an instrument before they can find out whether any of this is real.
   These are the altitudes the sun genuinely had over a point in the Boundary
   Waters on 8 September 2026, rounded to the tenth of a minute a sextant can
   actually be read to. Pressing the button fills the form and works it out, so
   the first time anybody sees the arithmetic run it is running on numbers that
   land somewhere checkable rather than on their own first shaky sight. */
const SX_DEMO = {
  date: '2026-09-08', horizon: 'artificial', index: 0, height: 0,
  where: 'a lake in the Boundary Waters, about 20 miles east of Ely',
  truth: {lat: 47.95, lon: -91.50, grid: 'EN47fw'},
  sights: [
    {deg: 67, min: 3.0,  time: '15:10:00', limb: 'lower'},
    {deg: 94, min: 15.7, time: '18:20:00', limb: 'lower'},
    {deg: 64, min: 43.4, time: '21:05:00', limb: 'lower'},
  ],
};

function sxLoadDemo() {
  document.getElementById('sx-horizon').value = SX_DEMO.horizon;
  document.getElementById('sx-horizon').dispatchEvent(new Event('change'));
  document.getElementById('sx-index').value = SX_DEMO.index;
  document.getElementById('sx-height').value = SX_DEMO.height;
  document.getElementById('sx-date').value = SX_DEMO.date;
  document.getElementById('sx-useqth').checked = false;
  SX_ROWS.innerHTML = SX_DEMO.sights.map((_, i) => sxRow(i + 1)).join('');
  [...SX_ROWS.rows].forEach((row, i) => {
    const sight = SX_DEMO.sights[i];
    row.querySelector('.sx-deg').value = sight.deg;
    row.querySelector('.sx-min').value = sight.min;
    row.querySelector('.sx-time').value = sight.time;
    row.querySelector('.sx-limb').value = sight.limb;
  });
  sxSolve();
}

function sxRenumber() {
  [...SX_ROWS.rows].forEach((r, i) => { r.cells[0].textContent = i + 1; });
}

if (SX_ROWS) {
  SX_ROWS.innerHTML = sxRow(1) + sxRow(2) + sxRow(3);
  const today = new Date();
  document.getElementById('sx-date').value =
    today.toISOString().slice(0, 10);

  document.getElementById('sx-add').addEventListener('click', () => {
    if (SX_ROWS.rows.length >= 8) return;
    SX_ROWS.insertAdjacentHTML('beforeend', sxRow(SX_ROWS.rows.length + 1));
    sxRenumber();
  });

  /* Stamping the time from the machine's own clock, which is the one thing in
     this that has to be right - so it goes in to the second. */
  SX_ROWS.addEventListener('click', e => {
    const btn = e.target.closest('.sx-now');
    if (!btn) return;
    e.preventDefault();
    const now = new Date();
    btn.closest('tr').querySelector('.sx-time').value =
      now.toISOString().slice(11, 19);
    document.getElementById('sx-date').value = now.toISOString().slice(0, 10);
  });

  /* Dip is a sea-horizon correction. With a pan of water there is no horizon
     to be above, so the field says so rather than sitting there inviting a
     number that will be ignored. */
  const horizon = document.getElementById('sx-horizon');
  const heightNote = document.getElementById('sx-height-note');
  /* The three ways of taking a sight want three different sets of numbers,
     and offering fields that will be ignored is how people come to distrust a
     tool. Dip belongs to a sea horizon; a limb belongs to an instrument you
     sight through; a stick has neither. */
  const syncHorizon = () => {
    const how = horizon.value;
    const shadow = how === 'shadow';
    const sea = how === 'sea';
    document.getElementById('sx-height').disabled = !sea;
    heightNote.textContent = sea ? '' : '— no dip without a sea horizon';
    document.getElementById('sx-index').disabled = shadow;
    document.getElementById('sx-shadow-note').hidden = !shadow;
    document.getElementById('sx-head-angle').textContent =
      shadow ? 'Stick height / shadow length' : 'Sextant reading';
    document.getElementById('sx-head-limb').textContent = shadow ? '' : 'Limb';
    [...SX_ROWS.rows].forEach(r => {
      r.querySelector('.sx-deg').placeholder = shadow ? 'height' : 'deg';
      r.querySelector('.sx-min').placeholder = shadow ? 'shadow' : 'min';
      r.querySelector('.sx-deg').step = shadow ? 0.01 : 1;
      r.querySelector('.sx-min').step = shadow ? 0.01 : 0.1;
      r.querySelector('.sx-min').max = shadow ? 100000 : 59.9;
      r.querySelector('.sx-limb').hidden = shadow;
    });
  };
  horizon.addEventListener('change', syncHorizon);
  syncHorizon();

  document.getElementById('sx-go').addEventListener('click', sxSolve);
  /* The drawings cost nothing to build but there is no reason to build them
     for somebody who never opens the fold. */
  const art = document.getElementById('sx-art');
  if (art) art.addEventListener('toggle', () => { if (art.open) sxDrawArt(); });
  const demo = document.getElementById('sx-demo');
  if (demo) demo.addEventListener('click', sxLoadDemo);
}

async function sxSolve() {
  const out = document.getElementById('sx-out');
  const date = document.getElementById('sx-date').value;
  if (!date) { out.innerHTML = '<div class="watchout">Set the UTC date.</div>'; return; }

  const how = document.getElementById('sx-horizon').value;
  const shadow = how === 'shadow';
  const sights = [];
  for (const row of SX_ROWS.rows) {
    const a = parseFloat(row.querySelector('.sx-deg').value);
    const b = parseFloat(row.querySelector('.sx-min').value);
    const time = row.querySelector('.sx-time').value;
    if (!isFinite(a) || !time) continue;        // a blank row is not an error
    let hs;
    if (shadow) {
      if (!isFinite(b) || b <= 0 || a <= 0) continue;
      hs = Math.atan2(a, b) * 180 / Math.PI;    // atan(height / shadow)
    } else {
      hs = a + (isFinite(b) ? b : 0) / 60;
    }
    sights.push({hs: hs, when: date + 'T' + time + 'Z',
                 limb: shadow ? 'center' : row.querySelector('.sx-limb').value});
  }
  if (sights.length < 2) {
    out.innerHTML = '<div class="watchout">Two sights at least &mdash; one ' +
      'is a circle, not a place. Fill in the angle and the time for each.</div>';
    return;
  }

  out.innerHTML = '<div class="small muted">working&hellip;</div>';
  let d;
  try {
    d = await postJSON('/api/celestial/fix', {
      sights: sights,
      horizon: how,
      height_ft: parseFloat(document.getElementById('sx-height').value) || 0,
      index_error_arcmin: parseFloat(document.getElementById('sx-index').value) || 0,
      use_qth: document.getElementById('sx-useqth').checked,
    });
  } catch (e) {
    out.innerHTML = '<div class="watchout">' +
      escapeHTML((e && e.message) || 'that did not work') + '</div>';
    return;
  }
  if (!d.ok) {
    out.innerHTML = '<div class="watchout">' + escapeHTML(d.error) + '</div>';
    return;
  }
  out.innerHTML = sxWorking(d) + sxAnswer(d) + sxWalkOut(d);
}

/* A latitude and a longitude are not what somebody in trouble needs. "Which
   way do I walk, and how far" is, and the gap between the two is a skill
   nobody has any more. So the fix is followed by the part that uses it. */
/* Charts and topographic maps are ruled in degrees and minutes, not in the
   decimal degrees a computer likes, and the margin ticks somebody has to count
   along are minutes. Handing over only the decimal form leaves them to do a
   conversion in the one situation where arithmetic is hardest. */
function dm(value, pos, neg) {
  const hemi = value >= 0 ? pos : neg;
  const abs = Math.abs(value);
  const deg = Math.floor(abs);
  return deg + '&deg; ' + ((abs - deg) * 60).toFixed(1) + '&prime; ' + hemi;
}

function sxWalkOut(d) {
  const north = d.north || {};
  const places = d.landfall || [];
  const first = places[0];

  const rows = places.map(p =>
    '<tr><td><b>' + escapeHTML(p.name) +
      (p.region ? ' <span class="muted">' + escapeHTML(p.region) + '</span>' : '') +
    '</b></td>' +
    '<td class="mono">' + p.miles + ' mi</td>' +
    '<td class="mono">' + p.bearing + '&deg; true</td>' +
    '<td class="mono muted">' + compass(p.bearing) + '</td></tr>').join('');

  return '<div class="panel-title mt">Putting it on a map, and walking out</div>' +

    '<div class="small muted">Charts and topographic maps are ruled in degrees ' +
      'and minutes, and the ticks in the margin you count along are minutes. ' +
      'So the same position, in the form the map is in:</div>' +
    '<div class="mono mt" style="font-size:1.05rem">' +
      dm(d.lat, 'N', 'S') + ' &nbsp; ' + dm(d.lon, 'E', 'W') + '</div>' +
    '<div class="tiny muted">Find the latitude on the left and right edges, the ' +
      'longitude on the top and bottom, lay a straight edge between each pair, ' +
      'and you are where they cross &mdash; inside a circle of about <b>' +
      d.uncertainty_nm + ' nautical miles</b>, which is ' +
      Math.round(d.uncertainty_nm * 1.151) + ' statute miles and is the circle ' +
      'to draw rather than the dot.</div>' +

    (rows
      ? '<div class="panel-title mt" style="margin-bottom:.3rem">What is near you</div>' +
        '<table class="data" style="max-width:560px"><tbody>' + rows + '</tbody></table>' +
        '<div class="tiny muted">' +
          (d.landfall_from === 'bundled'
            ? 'From the list that ships with ELMER, which is a few hundred ' +
              'North American towns &mdash; so it names the ones worth walking ' +
              'to and misses the hamlet down the road.'
            : 'From the places ELMER looked up for this area while it had a ' +
              'network.') +
        '</div>'
      : '<div class="small muted mt">ELMER has no place list for here, so the ' +
        'position is all it can give you. On a paper map it is still the whole ' +
        'answer.</div>') +

    '<div class="panel-title mt" style="margin-bottom:.3rem">Finding true north ' +
      'without a compass</div>' +
    '<div class="small muted">Those bearings are <b>true</b>, not magnetic, and ' +
      'a compass points at neither without knowing the local declination. You do ' +
      'not need one: the sun that gave you the fix gives you north as well. ' +
      (north.sun_azimuth !== undefined
        ? 'Right now, from where you are, the sun bears <b>' + north.sun_azimuth +
          '&deg; true</b> and stands <b>' + north.sun_altitude + '&deg;</b> up. ' +
          'Face it, and true north is <b>' +
          Math.round(((360 - north.sun_azimuth) % 360)) + '&deg; to your right' +
          '</b> &mdash; or simply that the sun is ' + compass(north.sun_azimuth) +
          ' of you. '
        : '') +
      'Sight along a stick to the sun, turn off the angle, and you have a ' +
      'reference good to a degree or two, which is better than a compass with ' +
      'an unknown correction.</div>' +

    '<div class="panel-title mt" style="margin-bottom:.3rem">Then walk it</div>' +
    '<div class="small muted">' +
      (first
        ? '<b>Do not walk at ' + escapeHTML(first.name) + '.</b> It is a point, ' +
          'your position has a ' + d.uncertainty_nm + ' nm circle around it, ' +
          'and you will not know which side of the point you came out on. Walk ' +
          'at a <b>line</b> instead &mdash; a road, a river, a shoreline, a ' +
          'power line, a railway &mdash; because a line is impossible to miss ' +
          'and it tells you where you are the moment you reach it. '
        : '<b>Walk at a line, not at a point</b> &mdash; a road, a river, a ' +
          'shoreline, a power line. A point can be missed and a line cannot. ') +
      'Then <b>aim off</b>: pick a heading deliberately to one side of where ' +
      'the line meets your target, ten or fifteen degrees of it, so that when ' +
      'you hit the line you already know which way to turn along it. Aiming ' +
      'straight at a thing means arriving at the line with no idea whether it ' +
      'is left or right, and half of those guesses are wrong.</div>' +
    '<div class="small muted mt">Take a fresh set of sights after a few hours ' +
      'of walking. Two fixes are a track: they tell you your speed over the ' +
      'ground and whether you are actually going where you meant to, which one ' +
      'fix cannot. On foot in rough country three miles in an hour is good ' +
      'going, and it is usually less.</div>';
}

/* Every correction, with its sign and its reason. */
function sxWorking(d) {
  const shadow = document.getElementById('sx-horizon').value === 'shadow';
  return '<div class="panel-title mt">Working each sight up</div>' +
    '<div class="tiny muted">' + (shadow
      ? 'The angle a shadow gives you is not quite the sun\'s altitude ' +
        'either: the atmosphere has lifted it, and you are standing on a ' +
        'planet with a radius rather than at its center.'
      : 'A sextant reading is not an altitude. It is an altitude plus the ' +
        'instrument, your height, the atmosphere, and the fact that you ' +
        'brought an edge of the sun down rather than a center you cannot see.'
    ) + '</div>' +
    d.working.map(w =>
      '<table class="data mt" style="max-width:720px"><thead><tr>' +
        '<th colspan="3">Sight ' + w.n + ' &mdash; ' +
        escapeHTML(w.when.slice(11, 19)) + ' UTC' +
        (shadow ? '' : ', ' + escapeHTML(w.limb) + ' limb') +
        '</th></tr></thead><tbody>' +
      w.steps.map(s =>
        '<tr><td>' + escapeHTML(s.name) + '</td>' +
        '<td class="mono">' + s.value.toFixed(4) + '&deg;</td>' +
        '<td class="tiny muted">' + escapeHTML(s.why) + '</td></tr>').join('') +
      '<tr><td><b>true altitude</b></td><td class="mono"><b>' +
        w.ho.toFixed(4) + '&deg;</b></td>' +
        '<td class="tiny muted">what the sky actually did, good to about ' +
        w.sigma_arcmin + '&prime; the way you took it</td></tr>' +
      '</tbody></table>').join('');
}

function sxAnswer(d) {
  const cls = d.geometry === 'good' ? 'good' : d.geometry === 'usable' ? 'warn' : 'bad';
  const alts = (d.alternatives || []).map(a =>
    '<li class="small"><span class="mono">' + a.lat.toFixed(3) + ', ' +
    a.lon.toFixed(3) + '</span> (' + escapeHTML(a.grid) + ') &mdash; ' +
    a.away_nm + ' nm away</li>').join('');

  return '<div class="panel-title mt">Where that puts you</div>' +
    '<div class="row" style="gap:1.4rem;flex-wrap:wrap;align-items:baseline">' +
      '<span style="font:700 1.7rem var(--mono);color:var(--amber)">' +
        escapeHTML(d.grid) + '</span>' +
      '<span class="mono">' + d.lat.toFixed(4) + ', ' + d.lon.toFixed(4) + '</span>' +
      '<span class="pill ' + cls + '">&plusmn;' + d.uncertainty_nm +
        ' nautical miles</span>' +
      '<span class="pill">' + escapeHTML(d.geometry) + ' geometry, ' +
        d.bearing_spread_deg + '&deg; apart</span>' +
    '</div>' +
    /* The residual is not the safety check and must not be dressed up as one:
       three sights taken minutes apart can agree beautifully with each other
       and with the wrong place. */
    '<div class="tiny muted mt">Your ' + d.sights + ' sights agree with each ' +
      'other to <b>' + d.rms_arcmin + '&prime;</b>. That is not the same as ' +
      'being right &mdash; sights close together in time agree easily and can ' +
      'agree on the wrong place, which is why the figure to read is the ' +
      '&plusmn;' + d.uncertainty_nm + ' nm, worked out from how widely the ' +
      'bearings were spread rather than from how neatly they fit.' +
      (d.hinted ? ' Your saved QTH was used to settle which crossing you are at.' : '') +
    '</div>' +
    (d.ambiguous
      ? '<div class="watchout mt"><b>Two places fit.</b> ' +
        escapeHTML(d.ambiguity_note) + '<ul>' + alts + '</ul></div>'
      : (alts ? '<div class="tiny muted mt">Other crossings considered and ' +
                'rejected:<ul>' + alts + '</ul></div>' : '')) +
    '<div class="row mt">' +
      '<button class="btn sm" id="sx-setqth" data-lat="' + d.lat +
        '" data-lon="' + d.lon + '">Set this as my QTH</button>' +
      '<span class="tiny muted">a four-character grid needs about 30 nm; ' +
      'six characters needs about 2</span>' +
    '</div>';
}

/* Handing the answer to the rest of the program, which is the point of having
   worked it out on a unit whose GPS may have nothing to say. */
document.addEventListener('click', async e => {
  const btn = e.target.closest('#sx-setqth');
  if (!btn) return;
  e.preventDefault();
  btn.disabled = true;
  try {
    await saveQTH({lat: +btn.dataset.lat, lon: +btn.dataset.lon,
                   name: 'By sextant', short: 'By sextant', kind: 'celestial',
                   grid: btn.closest('#sx-out').querySelector('span').textContent});
    toast('QTH set', 'from your sights');
  } catch (err) {
    btn.disabled = false;
  }
});


/* ---------------------------------------------------------------- ground */
/* The ground under the antenna, rated from the public surveys - see
   siteground.py. A spot is rated with a signal and kept on the unit, so the
   list of kept spots below is what there is to hand in a field with none. */
(function () {
  const out = document.getElementById('g-out');
  if (!out) return;
  const kept = document.getElementById('g-kept');
  const whereBox = document.getElementById('g-where');
  const esc = s => (typeof escapeHTML === 'function' ? escapeHTML(String(s == null ? '' : s)) : String(s == null ? '' : s));

  function card(r) {
    if (!r.ok && r.error) return `<p class="small" style="color:var(--amber)">${esc(r.error)}</p>`;
    const when = r.rated ? new Date(r.rated * 1000).toLocaleDateString() : '';
    const lie = r.lie ? `<p class="small" style="margin:.3rem 0"><b>The lie of the land:</b> ${esc(r.lie.says)}.</p>` : '';
    const list = (xs) => xs && xs.length ? `<ul class="small" style="margin:.2rem 0 .4rem 1.1rem;padding:0">${xs.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '';
    const missing = r.missing && r.missing.length
      ? `<p class="tiny muted" style="margin:.3rem 0 0">Not known: ${r.missing.map(esc).join('; ')}.</p>` : '';
    return `<div class="panel" style="margin:0">
      <div class="row" style="justify-content:space-between;gap:.5rem;flex-wrap:wrap">
        <div><b style="font-size:1.1rem">${esc(r.label || 'Unrated')}</b>${r.name ? ` <span class="muted">&middot; ${esc(r.name)}</span>` : ''}</div>
        <div class="tiny mono muted">${Number(r.lat).toFixed(4)}, ${Number(r.lon).toFixed(4)}${r.kept ? ' &middot; kept ' + esc(when) : ''}</div>
      </div>
      <p class="small" style="margin:.3rem 0">${esc(r.headline || '')}</p>
      ${r.sigma != null ? `<p class="tiny mono muted" style="margin:0 0 .3rem">conductivity ${r.sigma} S/m &middot; permittivity ${r.epsilon} &middot; for the antenna patterns: ${esc(r.pattern)} ground</p>` : ''}
      ${list(r.why)}${lie}
      ${r.practical && r.practical.length ? '<p class="small" style="margin:.3rem 0 0"><b>Putting it up</b></p>' + list(r.practical) : ''}
      <p class="tiny muted" style="margin:.2rem 0 0">An estimate from surveys, not a measurement: radio sees a meter and more into the ground, and the soil survey describes the top couple.${r.kept ? ' <a href="#" data-g-refresh>Ask the surveys again</a>.' : ''}</p>
      ${missing}</div>`;
  }

  async function rate(params) {
    out.innerHTML = '<p class="small muted">Asking the surveys&hellip;</p>';
    try {
      const r = await fetch('/api/ground?' + new URLSearchParams(params));
      const d = await r.json();
      out.innerHTML = card(d);
      const again = out.querySelector('[data-g-refresh]');
      if (again) again.addEventListener('click', e => { e.preventDefault(); rate(Object.assign({}, params, {refresh: '1'})); });
      showKept();
    } catch (e) {
      out.innerHTML = '<p class="small" style="color:var(--amber)">The unit did not answer.</p>';
    }
  }

  async function showKept() {
    try {
      const d = await (await fetch('/api/ground/kept')).json();
      const spots = d.spots || [];
      kept.innerHTML = spots.length ? `<p class="small" style="margin:0 0 .2rem"><b>Kept on this unit</b> &mdash; ready without a signal</p>
        <table class="small" style="width:100%">${spots.map(s => `<tr><td><a href="#" data-g-lat="${s.lat}" data-g-lon="${s.lon}" data-g-name="${esc(s.name || '')}">${esc(s.name || (s.lat + ', ' + s.lon))}</a></td>
          <td>${esc(s.label || 'unrated')}</td><td class="tiny muted">${s.rated ? new Date(s.rated * 1000).toLocaleDateString() : ''}</td></tr>`).join('')}</table>` : '';
    } catch (e) { kept.innerHTML = ''; }
  }

  kept.addEventListener('click', e => {
    const a = e.target.closest('[data-g-lat]');
    if (!a) return;
    e.preventDefault();
    rate({lat: a.dataset.gLat, lon: a.dataset.gLon, name: a.dataset.gName});
  });
  document.getElementById('g-rate').addEventListener('click', () => {
    const w = whereBox.value.trim();
    rate(w ? {where: w} : {});
  });
  whereBox.addEventListener('keydown', e => { if (e.key === 'Enter') document.getElementById('g-rate').click(); });
  document.getElementById('g-qth').addEventListener('click', () => { whereBox.value = ''; rate({}); });
  document.getElementById('g-locate').addEventListener('click', async () => {
    out.innerHTML = '<p class="small muted">Finding where you are&hellip;</p>';
    try {
      const fix = await locateMe();
      rate({lat: fix.lat, lon: fix.lon, name: 'where I was'});
    } catch (e) {
      out.innerHTML = `<p class="small" style="color:var(--amber)">${esc(e.message || 'no position')}</p>`;
    }
  });
  showKept();
})();
