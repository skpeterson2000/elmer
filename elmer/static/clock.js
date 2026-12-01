/* The station clock: the shack at a glance, for a screen nobody is at.

   Three things are asked of the server, each as often as it changes:
   /api/clock once a minute (the sun and the moon, the sky, the spots rated
   from here, the log), the Band Plan's outlook every fifteen minutes, and
   the map's land and relief once. The clocks and the beacons are worked out
   here every second from the browser's own clock, because they are a clock.

   Nothing animates. The map is redrawn once a minute, which is as fast as
   the gray line moves far enough to see, and its day and night are worked
   out on a 360 by 180 grid and scaled up - a 4K screen does not need four
   million suns. A page that is up all day on a Pi has to cost next to
   nothing, so nothing here runs that does not have to. */

const CK = JSON.parse(document.getElementById('ck-data').textContent);
const D2R = Math.PI / 180;
const SUN_GROUND = -0.833;                 // the upper limb on the horizon, refraction in
let ckClock = null, ckOutlook = null, ckLand = null, ckCoast = null, ckRelief = null;
// When /api/clock last answered, so a clock whose unit has gone quiet - a
// browser on another machine, a Pi that has stopped - can say so rather than
// keep showing the last answer as if it were this minute's.
let ckAnswered = Date.now();
const SILENT_MS = 150 * 1000;

const QUALITY = s => s >= 80 ? 'q4' : s >= 60 ? 'q3' : s >= 35 ? 'q2' : s >= 15 ? 'q1' : 'q0';
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const pad = n => String(n).padStart(2, '0');
// "20 m" in the band plan, "20m" in the model: compared as written they never
// matched (shackclock.band_key says the same on the server).
const bandKey = name => String(name || '').replace(/\s+/g, '').toLowerCase();

function localTime(d, seconds) {
  if (CK.clock24) return pad(d.getHours()) + ':' + pad(d.getMinutes()) + (seconds ? ':' + pad(d.getSeconds()) : '');
  const h = d.getHours() % 12 || 12;
  return h + ':' + pad(d.getMinutes()) + (seconds ? ':' + pad(d.getSeconds()) : '') + (d.getHours() < 12 ? ' AM' : ' PM');
}
const at = iso => { const d = iso ? new Date(iso) : null; return d && !isNaN(d) ? localTime(d) : ''; };
// A time with its day when it is not today's: a reading from 3:40 yesterday
// afternoon is not "3:40 PM" to somebody reading it at breakfast.
const when = iso => {
  const d = iso ? new Date(iso) : null;
  if (!d || isNaN(d)) return '';
  const now = new Date(), y = new Date(now); y.setDate(now.getDate() - 1);
  if (d.toDateString() === now.toDateString()) return localTime(d);
  if (d.toDateString() === y.toDateString()) return 'yesterday ' + localTime(d);
  return d.toLocaleDateString('en-US', {weekday: 'short', month: 'short', day: 'numeric'}) + ' ' + localTime(d);
};
const ageWords = min => min < 90 ? min + ' minutes' : min < 48 * 60 ? Math.round(min / 60) + ' hours'
                                                                      : Math.round(min / 1440) + ' days';

/* ---------- the NCDXF beacons: the same arithmetic as shackclock.py ---------- */

function ckBeaconsAt(when) {
  const t = when || new Date();
  const into = ((t.getUTCHours() * 3600 + t.getUTCMinutes() * 60 + t.getUTCSeconds() +
                 t.getUTCMilliseconds() / 1000) % (10 * CK.beacons.length));
  const slot = Math.floor(into / 10), n = CK.beacons.length;
  return CK.beacon_khz.map((khz, band) => {
    const b = CK.beacons[((slot - band) % n + n) % n];
    return {khz: khz, call: b[0], where: b[1], left: Math.ceil(10 - (into - slot * 10))};
  });
}
window.ckBeaconsAt = ckBeaconsAt;

/* ---------- the clocks, every second ---------- */

function tick() {
  const now = new Date();
  // The large clock carries the seconds; the small one is read for the minute.
  // AM and PM are set small, so a large 12-hour time fits where 24-hour does.
  const utc = pad(now.getUTCHours()) + ':' + pad(now.getUTCMinutes());
  document.getElementById('ck-utc').textContent = CK.local_first ? utc : utc + ':' + pad(now.getUTCSeconds());
  const local = localTime(now, CK.local_first).split(' ');
  document.getElementById('ck-local').innerHTML =
    esc(local[0]) + (local[1] ? '<span class="ck-ampm">' + esc(local[1]) + '</span>' : '');
  document.getElementById('ck-utc-date').textContent =
    now.toLocaleDateString('en-US', {weekday: 'short', month: 'short', day: 'numeric', timeZone: 'UTC'});
  // An activation's day is UTC's, and in the Americas it ends in the early
  // evening - the log says when, and so does the clock.
  const next = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1));
  document.getElementById('ck-local-date').textContent =
    now.toLocaleDateString('en-US', {weekday: 'short', month: 'short', day: 'numeric'}) +
    ' · UTC day ends ' + localTime(next);
  const beacons = document.querySelector('#ck-beacons .body');
  if (beacons) {
    beacons.innerHTML = ckBeaconsAt(now).map(b =>
      '<div class="ck-row"><span class="mono">' + (b.khz / 1000).toFixed(3) + '</span> <b>' + b.call +
      '</b> <span class="k">' + esc(b.where) + '</span><span class="v">' + b.left + '&nbsp;s</span></div>').join('') +
      '<div class="tiny muted">The schedule, not a status: NCDXF says which are on the air.</div>';
    // Said once: after that the panel is fit()'s to show or leave out, and
    // a second's tick must not put back a panel the screen had no room for.
    if (!document.getElementById('ck-beacons').dataset.has) { show('ck-beacons', true); fit(); }
  }
}

/* ---------- the map ---------- */

function nightLayer(dec, sunLon) {
  // Each cell's sun altitude, from the same spherical triangle as everywhere
  // else: daylight clear, the gray line amber - the sun below the ground but
  // still up for the D layer, which is ELMER's gray line on every page - and
  // night dark.
  const W = 360, H = 180, layer = document.createElement('canvas');
  layer.width = W; layer.height = H;
  const ctx = layer.getContext('2d'), img = ctx.createImageData(W, H), px = img.data;
  const sd = Math.sin(dec * D2R), cd = Math.cos(dec * D2R);
  const dLayer = SUN_GROUND - CK.d_layer_dip;
  // The edges are ramps a degree wide rather than steps: on a grid this
  // coarse a hard threshold draws a staircase once it is scaled up.
  const ramp = (v, width) => Math.max(0, Math.min(1, v / width));
  for (let y = 0; y < H; y++) {
    const lat = (90 - (y + 0.5)) * D2R, sl = Math.sin(lat), cl = Math.cos(lat);
    for (let x = 0; x < W; x++) {
      const lon = -180 + x + 0.5;
      const alt = Math.asin(sl * sd + cl * cd * Math.cos((lon - sunLon) * D2R)) / D2R;
      const i = (y * W + x) * 4;
      const below = ramp(SUN_GROUND - alt, 1.0);          // 0 in daylight, 1 once the sun is down
      const dark = ramp(dLayer - alt, 1.5);               // 0 on the gray line, 1 once it is past
      if (!below) { px[i + 3] = 0; continue; }
      // amber on the gray line, blending to the night's blue-black past it
      px[i] = 255 * (1 - dark) + 2 * dark;
      px[i + 1] = 170 * (1 - dark) + 6 * dark;
      px[i + 2] = 70 * (1 - dark) + 14 * dark;
      px[i + 3] = below * (92 * (1 - dark) + 165 * dark);
    }
  }
  ctx.putImageData(img, 0, 0);
  return layer;
}

function tall() { return window.matchMedia('(max-aspect-ratio: 1/1)').matches; }

function drawMap() {
  const box = document.getElementById('ck-map'), canvas = document.getElementById('ck-canvas');
  const left = document.getElementById('ck-left'), head = document.getElementById('ck-head');
  // The map is 2:1, as wide as its column allows and no taller than the room
  // the clocks leave - on a tall screen, two fifths of the screen at most, so
  // the panels under it have the rest.
  const gap = parseFloat(getComputedStyle(left).rowGap) || 0;
  // (On a tall screen the column is as high as what is in it, so its own
  // height would only hand the map back the size it already had.)
  const room = tall() ? window.innerHeight * 0.4 : left.clientHeight - head.offsetHeight - gap;
  const w = Math.max(40, Math.floor(Math.min(box.clientWidth, room * 2)));
  const h = Math.floor(w / 2);
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.style.width = w + 'px'; canvas.style.height = h + 'px';
  canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const X = lon => (lon + 180) / 360 * w, Y = lat => (90 - lat) / 180 * h;
  if (ckRelief) ctx.drawImage(ckRelief, 0, 0, w, h);
  else {
    ctx.fillStyle = '#0b1622'; ctx.fillRect(0, 0, w, h);
    if (ckLand) {
      ctx.fillStyle = '#26303b';
      ctx.beginPath();
      (ckLand.land || []).forEach(ring => ring.forEach((p, n) => n ? ctx.lineTo(X(p[0]), Y(p[1])) : ctx.moveTo(X(p[0]), Y(p[1]))));
      ctx.fill('evenodd');
    }
  }
  if (ckClock) {
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(nightLayer(ckClock.sun.lat, ckClock.sun.lon), 0, 0, w, h);
  }
  if (ckCoast) {
    ctx.strokeStyle = 'rgba(235,240,245,.45)'; ctx.lineWidth = Math.max(0.6, w / 1600);
    ckCoast.forEach(line => {
      ctx.beginPath();
      line.forEach((p, n) => n ? ctx.lineTo(X(p[0]), Y(p[1])) : ctx.moveTo(X(p[0]), Y(p[1])));
      ctx.stroke();
    });
  }
  if (!ckClock) return;
  const size = Math.max(12, w / 38);
  const mark = (lat, lon, glyph, color) => {
    ctx.font = size + 'px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillStyle = 'rgba(0,0,0,.6)'; ctx.fillText(glyph, X(lon) + 1, Y(lat) + 1);
    ctx.fillStyle = color; ctx.fillText(glyph, X(lon), Y(lat));
  };
  if (CK.eme) {
    // The moon's footprint: everywhere it is above the horizon now. Its edge
    // is one latitude for each longitude, as the sun's terminator is, so it
    // is a line across the map and the moon's side is closed off at a pole.
    const edge = [];
    for (let lon = -180; lon <= 180; lon += 2) edge.push([lon, ckFootprint(lon)]);
    const pole = ckClock.moon.lat >= 0 ? 90 : -90;
    ctx.beginPath();
    edge.forEach(([lon, lat], n) => n ? ctx.lineTo(X(lon), Y(lat)) : ctx.moveTo(X(lon), Y(lat)));
    ctx.lineTo(X(180), Y(pole)); ctx.lineTo(X(-180), Y(pole)); ctx.closePath();
    ctx.fillStyle = 'rgba(190,215,255,.10)'; ctx.fill();
    ctx.beginPath();
    edge.forEach(([lon, lat], n) => n ? ctx.lineTo(X(lon), Y(lat)) : ctx.moveTo(X(lon), Y(lat)));
    ctx.setLineDash([Math.max(4, w / 160), Math.max(3, w / 240)]);
    ctx.strokeStyle = 'rgba(200,222,255,.75)'; ctx.lineWidth = Math.max(1, w / 900); ctx.stroke();
    ctx.setLineDash([]);
  }
  mark(ckClock.sun.lat, ckClock.sun.lon, '☀', '#ffd66b');
  mark(ckClock.moon.lat, ckClock.moon.lon, '☽', '#f3f6ff');
  if (ckClock.located) mark(ckClock.lat, ckClock.lon, '◯', '#ffffff');
  const partner = CK.eme && ckClock.eme && ckClock.eme.partner;
  if (partner) mark(partner.lat, partner.lon, '◆', '#dbe4f0');
}

/* Where the moon sits on the horizon, at a longitude: the latitude where
   sin(alt) = sin(lat) sin(dec) + cos(lat) cos(dec) cos(H) is nought, with H
   the moon's hour angle there - the line the EME page and celestial.py use. */
function ckFootprint(lon) {
  const D2R = Math.PI / 180, m = ckClock.moon;
  const dec = Math.abs(m.lat) < 0.01 ? 0.01 : m.lat;
  return Math.atan(-Math.cos((lon - m.lon) * D2R) / Math.tan(dec * D2R)) / D2R;
}
window.ckFootprint = ckFootprint;

/* ---------- the panels ---------- */

function show(id, has) {
  const el = document.getElementById(id);
  el.dataset.has = has ? '1' : '';
  el.hidden = !has;
}
function body(id) { return document.querySelector('#' + id + ' .body'); }

/* The station's name over its place, as a station ID reads: whose station
   this is, from across the room, then where it is. */
function paintWhere(d) {
  const call = CK.callsign ? '<b class="ck-call">' + esc(CK.callsign) + '</b>' : '';
  const place = !d.located ? 'No QTH set' : CK.callsign
    ? esc(d.qth) + (d.grid && d.grid !== d.qth ? ' · ' + esc(d.grid) : '')
    : '<b>' + esc(d.qth) + '</b>' + (d.grid && d.grid !== d.qth ? '<br>' + esc(d.grid) : '');
  document.getElementById('ck-where').innerHTML = call + place;
}

function paintSky(sky) {
  if (!sky || !sky.ok) {
    body('ck-sky').innerHTML = '<span class="muted">No reading of the sky in hand yet.</span>';
    show('ck-sky', true);
    return;
  }
  const num = (label, v) => v == null || v === '' ? '' : '<div class="ck-num"><b>' + esc(v) + '</b>' + label + '</div>';
  const read = sky.fetched ? 'read ' + when(sky.fetched) : '';
  // Old, and why: a fetch on its way, or the source not answering. "A new
  // one on its way" was said all night by a unit with no connection.
  const age = !sky.stale ? '' : ' · ' + ageWords(sky.age_minutes) + ' old' +
    (sky.failing_since ? '; hamqsl.com has not answered since ' + when(sky.failing_since)
                       : ', a new one on its way');
  body('ck-sky').innerHTML = '<div class="ck-nums">' +
    num('solar flux', sky.sfi) + num('sunspots', sky.sunspots) + num('K index', sky.k_index) +
    num('A index', sky.a_index) + num('X-ray', sky.xray) +
    num('solar wind, km/s', sky.solar_wind) + num('aurora', sky.aurora) + '</div>' +
    (sky.verdict ? '<div class="tiny" style="margin-top:.25rem">' + esc(sky.verdict) + '</div>' : '') +
    '<div class="tiny ' + (sky.failing_since ? 'ck-old' : 'muted') + '">' + read + age + '</div>';
  show('ck-sky', true);
}

function paintSun(d) {
  const s = d.sun, m = d.moon, lines = [];
  const row = (k, v) => '<div class="ck-row"><span class="k">' + k + '</span><span class="v">' + v + '</span></div>';
  if (d.located) {
    if (s.up_all_day) lines.push(row('Sun', 'up all day'));
    else if (s.down_all_day) lines.push(row('Sun', 'down all day'));
    else {
      lines.push(row('Sunrise, sunset', at(s.rise) + ' · ' + at(s.set)));
      if (s.set && s.d_layer_set) lines.push(row('Gray line, evening', at(s.set) + '–' + at(s.d_layer_set)));
      if (s.d_layer_rise && s.rise) lines.push(row('Gray line, morning', at(s.d_layer_rise) + '–' + at(s.rise)));
    }
    lines.push(row('Sun now', s.altitude > 0 ? Math.round(s.altitude) + '° up' : Math.round(-s.altitude) + '° down'));
  }
  const phase = m.phase || {};
  let moon = esc(phase.name || '') + ', ' + Math.round((phase.lit || 0) * 100) + '% lit';
  if (d.located && m.altitude != null) {
    moon += m.up ? ' · up ' + Math.round(m.altitude) + '°' + (m.verdict ? ', EME ' + esc(m.verdict) : '')
                 : (m.rise ? ' · rises ' + at(m.rise) : ' · down');
  }
  lines.push(row('Moon', moon));
  const met = d.meteors || {};
  if (met.now) lines.push(row('Meteors', esc(met.now.name) + (met.now.days ? ', peak in ' + met.now.days + ' d' : ', peak today') + ' (ZHR ' + met.now.zhr + ')'));
  else if (met.next && met.next.days <= 14) lines.push(row('Meteors', esc(met.next.name) + ' in ' + met.next.days + ' days'));
  if (!d.located) lines.push('<div class="tiny muted">Set a QTH for the times from here.</div>');
  body('ck-sun').innerHTML = lines.join('');
  show('ck-sun', true);
}

const EME_WORD = {good: 'q4', fair: 'q2', poor: 'q1', down: 'q0'};

function paintEme(d) {
  if (!CK.eme) return;
  const e = d.eme;
  if (!e) {
    body('ck-eme').innerHTML = '<span class="muted">' + (d.located ? 'The moon is not in hand this minute.'
                                                                    : 'Set a QTH for the moon from here.') + '</span>';
    show('ck-eme', true);
    return;
  }
  const row = (k, v) => '<div class="ck-row"><span class="k">' + k + '</span><span class="v">' + v + '</span></div>';
  const lines = [];
  lines.push('<div><span class="ck-eme-word ' + (EME_WORD[e.verdict] || 'q0') + '">' + esc(e.verdict) + '</span> ' +
             '<span class="tiny">' + esc((e.reasons || []).join('; ')) + '</span></div>');
  if (e.up) {
    lines.push(row('Point', 'az ' + Math.round(e.azimuth) + '° · el ' + Math.round(e.altitude) + '°'));
    if (e.set) lines.push(row('Sets', at(e.set)));
  } else if (e.rise) lines.push(row('Rises', at(e.rise)));
  const loss = e.loss_db || 0;
  lines.push(row('Path loss', Math.abs(loss) < 0.05 ? 'the average'
                 : Math.abs(loss).toFixed(1) + ' dB ' + (loss > 0 ? 'over' : 'under') + ' the average'));
  lines.push(row('From the sun', Math.round(e.sun_separation) + '°'));
  lines.push(row('Declination', (e.declination >= 0 ? '+' : '') + Math.round(e.declination) + '°'));
  const p = e.partner;
  if (p) {
    const spans = p.windows || [];
    const now = Date.now();
    let when = 'no window in the next day';
    if (spans.length) {
      const [a, b] = spans[0];
      when = new Date(a).getTime() <= now + 60000 ? 'both see it now, until ' + at(b) : 'both see it ' + at(a) + '–' + at(b);
    }
    lines.push(row('Sked, ' + esc(p.grid), (p.distance != null ? p.distance + ' ' + esc(CK.unit) + ' · ' : '') + when));
  }
  body('ck-eme').innerHTML = lines.join('');
  show('ck-eme', true);
}

function paintSpots(sp) {
  const rows = (sp && sp.rows) || [];
  if (!rows.length) {
    body('ck-spots').innerHTML = '<span class="muted">' +
      (sp && sp.stale ? 'The last sample of the spot feed is over an hour old.' : 'No activators in the latest sample.') + '</span>';
    show('ck-spots', true);
    return;
  }
  const html = rows.map(r => {
    let how = esc(r.band || '') + ' ' + esc(r.mode || '');
    if (r.distance != null) how += ' · ' + r.distance + ' ' + esc(CK.unit) + ' ' + r.bearing + '°';
    const word = r.rated ? '<div class="how ' + (r.works ? QUALITY(r.score || 0) : 'q0') + '">' + esc(r.label || '') + '</div>' : '';
    return '<div class="ck-spot" data-trim="1"><div class="who"><b>' + esc(r.call) + '</b> ' + esc(r.ref) +
      ' <span class="muted">' + esc(r.name || '') + '</span><div class="tiny muted">' + how + '</div></div>' + word + '</div>';
  }).join('');
  body('ck-spots').innerHTML = html + '<div class="tiny muted" id="ck-spots-foot"></div>';
  body('ck-spots').dataset.total = sp.count;
  show('ck-spots', true);
}

function paintLog(lg) {
  if (!lg || !lg.last) { show('ck-log', false); return; }
  const when = lg.last.utc ? lg.last.utc.slice(11, 16) + 'Z' : '';
  body('ck-log').innerHTML =
    '<div class="ck-row"><span class="k">This UTC day</span><span class="v">' + lg.today +
    (lg.today === 1 ? ' contact' : ' contacts') + '</span></div>' +
    '<div class="ck-row"><span class="k">Last</span><span class="v">' + esc(lg.last.call) + ' ' +
    esc(lg.last.band) + ' ' + esc(lg.last.mode) + ' ' + when + '</span></div>';
  show('ck-log', true);
}

/* The strip across the top when the readings have stopped: the unit not
   answering this page, or the sky not renewed and its source not answering.
   A reading a few minutes past its time with a fetch under way is not news;
   one with fetches failing, or over an hour old, is. */
function paintStale() {
  const el = document.getElementById('ck-stale');
  if (!el) return;
  const sky = (ckClock && ckClock.sky) || {};
  let big = '', small = '';
  if (Date.now() - ckAnswered > SILENT_MS) {
    big = 'The unit has not answered since ' + localTime(new Date(ckAnswered));
    small = 'Everything on this screen is from then. The clock itself keeps time.';
  } else if (sky.ok && sky.stale && (sky.failing_since || sky.age_minutes >= 60)) {
    big = 'No new readings since ' + when(sky.fetched);
    small = (sky.failing_since
      ? 'hamqsl.com, where the sky comes from, has not answered since ' + when(sky.failing_since) +
        (sky.tried ? ' (last tried ' + at(sky.tried) + ')' : '') + '. '
      : '') + 'The sky and the bands here are from ' + when(sky.fetched) + '.';
  }
  el.innerHTML = big ? esc(big) + '<small>' + esc(small) + '</small>' : '';
  const was = el.hidden;
  el.hidden = !big;
  if (was !== el.hidden) layout();
}
window.ckPaintStale = paintStale;

/* Whether the calibration still stands for here and now, by the guide's
   rules for when to run it (forecastlog.standing): a quiet line when it does,
   and what would bring it up to date when it does not. */
function calibrationWords(st) {
  if (!st) return '';
  const day = iso => { const d = iso ? new Date(iso) : null;
    return d && !isNaN(d) ? d.toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: 'numeric'}) : ''; };
  const there = 'on the Propagation page';
  switch (st.state) {
    case 'current': return 'Calibrated for here: this month from a run on ' + day(st.made) + '.';
    case 'due': return 'This month\'s calibration is from a run on ' + day(st.made) +
                       '; a quarter run ' + there + ' would bring it up to date.';
    case 'month': return 'This month is not calibrated yet; a quarter run ' + there + ' would measure it.';
    case 'moved':
      return 'Calibrated about ' + st.distance + ' ' + CK.unit + ' from here; run it again for this QTH, ' + there + '.';
    case 'none': return 'Not calibrated for this place yet: Calibrate my forecast, ' + there + '.';
  }
  return '';
}

function paintBands(o) {
  if (!o || !o.ok) {
    body('ck-bands').innerHTML = '<span class="muted">No outlook without a reading of the sky.</span>';
    show('ck-bands', true);
    return;
  }
  // Above about 30 MHz the model has nothing to say, so 6 m is left to the
  // Band Plan, which says what the network is reporting instead.
  const rows = (o.bands || []).filter(b => b.mhz < 30).map(b => {
    const score = (b.now && b.now.score) || 0;
    const cells = (b.hours || []).slice(0, 7).map(h => '<i class="' + QUALITY(h.score) + '" title="' +
      at(h.at) + ' ' + h.score + '/100"></i>').join('');
    const mine = !CK.permitted || CK.permitted.indexOf(bandKey(b.band)) >= 0;
    return '<div class="ck-band ' + QUALITY(score) + (mine ? '' : ' not-yours') + '">' +
      '<span class="name">' + esc(b.band) + '</span><span class="word">' + esc((b.now && b.now.label) || '') +
      '</span><span class="ck-strip">' + cells + '</span></div>';
  }).join('');
  // How good the outlook has been, from this unit's own record, with the
  // count beside it - said only once there is a record to say. Until then
  // the line rests: "not yet enough record here" read across a room as the
  // unit not knowing where it was, when the calibration page already says
  // what the record is and how it grows (Scott, 2026-11-30).
  let record = '';
  const six = o.record && o.record.skill && o.record.skill.by_lead && o.record.skill.by_lead['6'];
  if (!o.located) record = 'Now only: set a QTH for the next six hours from here.';
  else {
    record = calibrationWords(o.record && o.record.standing);
    if (six && six.n >= 24 && six.mae != null) {
      record += ' Six hours ahead, the MUF forecast has been off by ' + six.mae.toFixed(1) +
        ' MHz on average here (' + six.n + ' readings).';
    }
  }
  const sky = (ckClock && ckClock.sky) || {};
  const from = sky.stale && sky.fetched ? 'From the sky as read ' + when(sky.fetched) + '. ' : '';
  body('ck-bands').innerHTML = rows + '<div class="tiny muted" style="margin-top:.2rem">' +
    (from ? '<span class="ck-old">' + esc(from) + '</span>' : '') + 'Now and the next six hours. ' + record + '</div>';
  show('ck-bands', true);
}

/* ---------- fitting the screen ---------- */

/* Measured, not assumed. Everything with something to show goes in, each
   panel in its home: the bands, the sky, the sun and the spots beside the
   map, the beacons and the log under it. Then, while the column beside the
   map overflows, the spot list gives up rows from its foot (down to three),
   and after that its lowest-ranked panel moves down under the map. Under
   the map the same again, and there a panel that still does not fit is
   left out - always the lowest-ranked one left. On a tall screen there is
   no room beside the map, so there is one column and it is all ranked
   together. Nothing is shrunk to make room, and nothing is cut in half. */
function fit() {
  const side = document.getElementById('ck-side'), under = document.getElementById('ck-under');
  const all = Array.from(document.querySelectorAll('.ck-p')).sort((a, b) => a.dataset.rank - b.dataset.rank);
  all.forEach(p => {
    (p.dataset.under && !tall() ? under : side).appendChild(p);
    p.hidden = !p.dataset.has;
  });
  const over = el => el.scrollHeight > el.clientHeight + 1;
  const spots = document.getElementById('ck-spots');
  const trims = Array.from(spots.querySelectorAll('[data-trim]'));
  trims.forEach(r => { r.hidden = false; });
  let shown = trims.length;
  const trim = area => { while (spots.parentNode === area && !spots.hidden && over(area) && shown > 3) trims[--shown].hidden = true; };
  const ranked = area => all.filter(p => p.parentNode === area && !p.hidden);
  trim(side);
  if (!tall()) {
    while (over(side) && ranked(side).length > 1) {
      const last = ranked(side).pop();
      under.insertBefore(last, under.firstChild);
      if (last === spots) { trims.forEach(r => { r.hidden = false; }); shown = trims.length; }
    }
    trim(under);
  }
  const area = tall() ? side : under;
  for (let list = ranked(area); over(area) && list.length; list = ranked(area)) list.pop().hidden = true;
  // Room left beside the map. Panels move under it while the column beside
  // it overflows, and the lowest of them may then be left out for want of
  // room there - while the column it left has room to spare, empty under
  // the sun and the moon. So a panel left out is tried beside the map, in
  // rank order, and kept where it fits; the first that does not stays out,
  // and so does everything ranked below it.
  if (!tall()) {
    for (const p of all.filter(p => p.hidden && p.dataset.has)) {
      side.appendChild(p);
      p.hidden = false;
      if (over(side)) { p.hidden = true; break; }
    }
  }
  const foot = document.getElementById('ck-spots-foot');
  if (foot) {
    const total = +body('ck-spots').dataset.total || trims.length;
    foot.textContent = shown < total ? shown + ' of ' + total + ' activators, the best placed from here first' : '';
  }
  window.ckFitted = all.filter(p => !p.hidden).map(p => p.id);
}

function layout() { drawMap(); fit(); }

/* ---------- asking the server ---------- */

async function loadClock() {
  try {
    const r = await fetch('/api/clock');
    if (!r.ok) throw new Error(r.status);
    ckClock = await r.json();
  } catch (e) {
    console.warn('station clock: /api/clock did not answer: ' + e);
    paintStale();
    return;
  }
  ckAnswered = Date.now();
  paintStale();
  if (ckOutlook) paintBands(ckOutlook);
  paintWhere(ckClock); paintSky(ckClock.sky); paintEme(ckClock); paintSun(ckClock); paintSpots(ckClock.spots);
  paintLog(ckClock.log);
  layout();
}

async function loadBands() {
  try {
    const r = await fetch('/api/propagation/outlook');
    ckOutlook = await r.json();
  } catch (e) {
    console.warn('station clock: the outlook did not answer: ' + e);
    return;
  }
  paintBands(ckOutlook);
  fit();
}

fetch('/static/maps/coast.json').then(r => r.json()).then(c => { ckCoast = c; drawMap(); }).catch(() => {});
fetch('/static/maps/land.json').then(r => r.json()).then(l => { ckLand = l; if (!ckRelief) drawMap(); }).catch(() => {});
{
  const img = new Image();
  img.onload = () => { ckRelief = img; drawMap(); };
  img.src = '/static/maps/relief.jpg';
}

tick();
setInterval(tick, 1000);
loadClock();
loadBands();
setInterval(loadClock, 60 * 1000);
setInterval(loadBands, 15 * 60 * 1000);
window.addEventListener('resize', layout);

/* A touch, a key or a click goes back to where the operator was. Laid over
   a page (elmer.js, StationClock), that is the page underneath, untouched;
   opened as a page of its own, it is the one before it. */
const OVER = new URLSearchParams(location.search).has('over') && window.parent !== window;
function leave() {
  if (OVER) window.parent.postMessage({elmer: 'clock-leave'}, location.origin);
  else if (history.length > 1) history.back();
  else location.href = '/';
}
document.addEventListener('pointerdown', leave);
document.addEventListener('keydown', leave);
setTimeout(() => { document.getElementById('ck-hint').hidden = true; }, 15000);
