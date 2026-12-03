/* Shared helpers: JSON calls, achievement toasts, meter coloring. */

/* Anything that goes wrong in the browser gets shipped to the server log, so
   a page that "just sits there" leaves a trace in data/elmer.log instead of
   only in a console nobody has open. */
function reportError(kind, message, extra) {
  try {
    navigator.sendBeacon
      ? navigator.sendBeacon('/api/client-error', new Blob(
          [JSON.stringify(Object.assign({ kind, message, page: location.pathname }, extra || {}))],
          { type: 'application/json' }))
      : fetch('/api/client-error', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(Object.assign({ kind, message, page: location.pathname }, extra || {}))
        });
  } catch (e) { /* reporting must never itself break the page */ }
}

window.addEventListener('error', e => {
  reportError('js-error', e.message, { line: e.lineno, stack: e.error && e.error.stack });
  banner('Something went wrong on this page. Details are in data/elmer.log.');
});
window.addEventListener('unhandledrejection', e => {
  const r = e.reason;
  reportError('promise-rejection', r && r.message ? r.message : String(r),
              { stack: r && r.stack });
});

/* A visible failure beats a page that silently stays on "Loading…". */
function banner(text) {
  let el = document.getElementById('elmer-banner');
  if (!el) {
    el = document.createElement('div');
    el.id = 'elmer-banner';
    el.className = 'errbar';
    document.body.prepend(el);
  }
  el.textContent = text;
}

async function api(url, options) {
  const opts = options || {};
  let res;
  try {
    res = await fetch(url, Object.assign({
      headers: { 'Content-Type': 'application/json' }
    }, options || {}));
  } catch (err) {
    reportError('network', 'fetch failed for ' + url + ': ' + err.message);
    banner('Lost contact with the ELMER server. Is it still running?');
    throw err;
  }
  if (!res.ok) {
    const body = await res.text().catch(() => '');
    /* Two different things arrive here and they must not be treated alike.

       A 4xx carrying a JSON message is the server refusing on purpose, in a
       sentence somebody wrote for whoever is standing at the screen: that
       account already has a password, no round is open, that is not a band.
       It is an answer, not a fault. Filing it as a bug fills the operator's
       own report with their own typing, and replacing it with "The server
       returned 400 for /api/users/password" throws away the only part of the
       answer that was any use to them.

       Anything else - a 500, a 4xx with an HTML body, something in the way -
       is a fault, and keeps the banner, which stays until the page is
       reloaded: a fault does not stop mattering after five seconds.
       Both keys are read, because the program says it both ways: the two
       error handlers wrap abort(400, "...") and abort(403, "...") - which is
       most of the refusals in the program - as `error`, and the handful
       written out longhand answer with `message`. Reading only one of them
       would have covered thirteen refusals and missed eighty-six. */
    let refused = '';
    if (res.status >= 400 && res.status < 500) {
      try {
        const said = JSON.parse(body);
        const sentence = said && (said.message || said.error);
        if (typeof sentence === 'string') refused = sentence.trim();
      } catch (err) { /* not JSON, so not a sentence anybody wrote */ }
    }
    /* Locked, rather than refused.
     *
     * A sealed account cannot save its QTH until somebody gives the
     * password. ELMER used to answer that with "Not done" and a sentence
     * telling the operator to go and find a menu - which is a refusal, a
     * lecture and an errand, for something that could be asked for on the
     * spot. It asks here instead, and when the password opens the account
     * the request that was refused is simply made again, so the thing the
     * person was doing finishes rather than having to be started over. */
    if (res.status === 423 && typeof askPassword === 'function' && !opts._retried) {
      let said = null;
      try { said = JSON.parse(body); } catch (err) { /* not JSON */ }
      if (said && said.locked && said.user) {
        const password = await askPassword({
          title: 'Unlock ' + (said.name || 'this account'),
          label: 'Your password',
          note: said.message || 'This is kept with your account and sealed with your password.',
        });
        if (password) {
          const opened = await fetch('/api/users/switch', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({id: said.user, password: password})}).catch(() => null);
          if (opened && opened.ok) return api(url, Object.assign({}, opts, {_retried: true}));
          toast('Not this time', 'That password does not open this account.');
          const err = new Error('locked');
          err.refusal = true; err.status = 423;
          throw err;
        }
      }
    }
    if (refused) {
      if (document.getElementById('toaster')) toast('Not done', refused);
      else banner(refused);          // no toaster on this page; still say it
      const err = new Error(refused);
      err.refusal = true;            // callers: the reason has been given
      err.status = res.status;
      throw err;
    }
    reportError('http', url + ' -> ' + res.status, { stack: body.slice(0, 500) });
    /* A 500 carries a reference the log line has too, so the operator can
       say "e-3f9a" and somebody can find the traceback in one grep. */
    let ref = '';
    try { ref = (JSON.parse(body) || {}).ref || ''; } catch (err) { /* not JSON */ }
    banner('The server returned ' + res.status + ' for ' + url + '.' +
           (ref ? ' Reference ' + ref + ' - it is in the log under that.' : ''));
    throw new Error(url + ' -> ' + res.status + (ref ? ' (' + ref + ')' : ''));
  }
  return res.json();
}

function postJSON(url, body) {
  return api(url, { method: 'POST', body: JSON.stringify(body) });
}

/* -------------------------------------------------------------- distance
 * How far away a thing is, in the operator's units.
 *
 * One preference, read at the moment of use rather than at load, because
 * the Station panel can change it without a reload. It governs distances
 * across the ground and nothing else: a band is still 40 meters, wire is
 * still cut in feet, and the F2 layer is still 300 km up, because those
 * are names and measurements rather than answers to "how far is that".
 *
 * A skip zone is an answer to "how far is that" - it is the distance to
 * the nearest station who can hear you - so it moves with this.
 */
function unitSystem() {
  return window.UNITS || {short: 'km', per_km: 1, long: 'kilometers',
                          short_len: 'm', per_m: 1, short_small: 'mm', per_small: 1000};
}

/* The vertical, and anything measured along a wire: how high to hang it, how
   long to cut it, how far up the F2 layer is, how tall the hill in the way
   stands. Metres for metric, feet for imperial and nautical both - a chart
   gives height in feet, and nobody in America hangs an antenna in metres.

   This file used to say wire stays in feet and the F2 layer stays in km
   whatever the operator chose. That was the program noting a preference and
   filing it. */
function high(m, digits) {
  if (m === null || m === undefined || isNaN(m)) return null;
  const value = m * (unitSystem().per_m || 1);
  return digits ? +value.toFixed(digits) : Math.round(value);
}

function highText(m, digits) {
  const value = high(m, digits);
  return value === null ? '\u2014'
    : value.toLocaleString() + ' ' + (unitSystem().short_len || 'm');
}

function highUnit() { return unitSystem().short_len || 'm'; }

/* The antenna pages work in feet throughout - a half wave on 40 m is 33 feet
   to anybody who has cut one - so these take feet and render them in whatever
   the operator reads. Feet stay feet for imperial and nautical; metric gets
   metres. */
const M_PER_FT = 0.3048, M_PER_IN = 0.0254;
function highFt(ft, digits) { return high(ft === null || ft === undefined ? null : ft * M_PER_FT, digits); }
function highFtText(ft, digits) { return highText(ft === null || ft === undefined ? null : ft * M_PER_FT, digits); }
function acrossInText(inches, digits) {
  return acrossText(inches === null || inches === undefined ? null : inches * M_PER_IN, digits);
}

/* Measured across rather than along - wire gauge, a gap, a spacing. */
function across(m, digits) {
  if (m === null || m === undefined || isNaN(m)) return null;
  return +(m * (unitSystem().per_small || 1000)).toFixed(digits === undefined ? 1 : digits);
}

function acrossText(m, digits) {
  const value = across(m, digits);
  return value === null ? '\u2014' : value + ' ' + (unitSystem().short_small || 'mm');
}

/* From the operator's units back to metres, for anything typed or dragged. */
function toMetres(value) {
  if (value === null || value === undefined || isNaN(value)) return null;
  return value / (unitSystem().per_m || 1);
}

function away(km, digits) {
  /* The number alone, for a caller placing its own unit. */
  if (km === null || km === undefined || isNaN(km)) return null;
  const value = km * unitSystem().per_km;
  return digits ? +value.toFixed(digits) : Math.round(value);
}

function awayText(km, digits) {
  /* The number with its unit on it, the way a screen or a sheet wants it. */
  const value = away(km, digits);
  return value === null ? '\u2014' : value.toLocaleString() + ' ' + unitSystem().short;
}

function awayUnit() {
  return unitSystem().short;
}

function toast(title, text, ms) {
  const box = document.getElementById('toaster');
  if (!box) return;
  const el = document.createElement('div');
  el.className = 'toast';
  el.innerHTML = '<b></b><span></span>';
  el.querySelector('b').textContent = title;
  el.querySelector('span').textContent = text || '';
  box.appendChild(el);
  setTimeout(() => el.remove(), ms || 5200);
}

/* A quiet badge is a short milestone for somebody already licensed: it is
   counted, and the verdict notes it, but it gets no toast. */
function showAchievements(list) {
  (list || []).filter(a => !a.quiet).forEach(a => toast('🏅 ' + a.name, a.description, 7000));
}

/* Mastery color bands: red below 50%, amber to 80%, green above. */
function fillClass(value) {
  return value >= 0.8 ? 'fill-high' : value >= 0.5 ? 'fill-mid' : 'fill-low';
}

function meterHTML(value, thin) {
  const pct = Math.max(0, Math.min(1, value || 0)) * 100;
  return '<div class="meter' + (thin ? ' thin' : '') + '"><i class="' +
         fillClass(value) + '" style="width:' + pct.toFixed(1) + '%"></i></div>';
}

function pct(value, digits) {
  return (100 * (value || 0)).toFixed(digits === undefined ? 0 : digits) + '%';
}

function escapeHTML(s) {
  const d = document.createElement('div');
  d.textContent = s == null ? '' : s;
  return d.innerHTML;
}

/* One color a band, everywhere. The palette is palette.py's, written into
   the page head as --band-20m and its kin and as window.BAND_PALETTE; these
   are the only way a page should print a band's name, so that 20 m is the
   same green on the reach map, the band buttons, the Lab's chips and the
   outlook. "20 m" and "20m" are the same band. The color is never alone:
   the name is always printed beside it. */
const BAND_BY_KEY = {};
(window.BAND_PALETTE || []).forEach(b => { BAND_BY_KEY[b.key] = b; });
function bandKey(name) { return String(name || '').replace(/\s+/g, '').toLowerCase(); }
function bandColor(name) { const b = BAND_BY_KEY[bandKey(name)]; return b ? b.color : null; }
/* The inline style that hands an element its band: --band and --band-rgb,
   which .band-tag, .band-btn and .band-chip read. Nothing for a name that
   is not a band, so the element falls back to the neutral color. */
function bandStyle(name) {
  const b = BAND_BY_KEY[bandKey(name)];
  return b ? '--band:var(--' + b.css + ');--band-rgb:var(--' + b.css + '-rgb)' : '';
}
function bandSwatch(name) {
  return bandColor(name) ? '<i class="band-swatch" style="' + bandStyle(name) + '"></i>' : '';
}
/* The band's name, in its color, with its swatch: what to print wherever
   a band is named in running text. */
function bandTag(name, extraClass) {
  return '<span class="band-tag' + (extraClass ? ' ' + extraClass : '') + '" style="' + bandStyle(name) + '">' +
    bandSwatch(name) + escapeHTML(name) + '</span>';
}
/* The same tag as a link into the band plan, opened on that band: a band
   rated good on the wall chart is a band somebody wants to go and look at.
   The band plan reads the band from the address (#20m), and has 11 m as a
   band of its own, so CB links too. A name the palette does not know stays
   a plain tag. */
function bandLink(name, extraClass) {
  const b = BAND_BY_KEY[bandKey(name)];
  if (!b) return bandTag(name, extraClass);
  return '<a class="band-tag' + (extraClass ? ' ' + extraClass : '') + '" style="' + bandStyle(name) +
    '" href="/bandplan#' + encodeURIComponent(b.key) + '" title="open the band plan on ' + escapeHTML(name) + '">' +
    bandSwatch(name) + escapeHTML(name) + '</a>';
}

function fmtDuration(seconds) {
  const m = Math.floor(seconds / 60), s = Math.floor(seconds % 60);
  return m + ':' + String(s).padStart(2, '0');
}

/* Render a figure: SVGs go in an <object> so they stay crisp and selectable.
   A question that names a part - "component 3 in figure T-2" - gets the
   part cut out and enlarged beside the figure (figure.js), the way the
   game screens show it. */
function figureHTML(url, highlight) {
  if (!url) return '';
  if (highlight && window.figureBlock && !url.endsWith('.svg')) {
    return figureBlock({figure: url, highlight: highlight}, {size: 'medium'});
  }
  const tag = url.endsWith('.svg')
    ? '<object type="image/svg+xml" data="' + url + '"></object>'
    : '<img src="' + url + '" alt="pool diagram">';
  return '<div class="figure-wrap">' + tag + '</div>';
}

/* Maidenhead locator -> latitude/longitude at the center of the square. */
function gridToLatLon(loc) {
  const g = (loc || '').trim().toUpperCase();
  if (!/^[A-R]{2}[0-9]{2}([A-X]{2})?$/.test(g)) return null;
  let lon = (g.charCodeAt(0) - 65) * 20 - 180 + (+g[2]) * 2;
  let lat = (g.charCodeAt(1) - 65) * 10 - 90 + (+g[3]);
  if (g.length === 6) {
    lon += (g.charCodeAt(4) - 65) * (2 / 24) + (1 / 24);
    lat += (g.charCodeAt(5) - 65) * (1 / 24) + (0.5 / 24);
  } else {
    lon += 1; lat += 0.5;
  }
  return { lat: +lat.toFixed(4), lon: +lon.toFixed(4), grid: g };
}


/* ---------------------------------------------------------------- explain */
/* One renderer for the explanation block, shared by the pool browser and the
   drill screen, so the two can never drift apart. */

function explanationHTML(x, opts) {
  opts = opts || {};
  if (!x) return '';
  const parts = [];

  if (x.why) {
    parts.push(sect('Why this is the answer', '<p>' + escapeHTML(x.why) + '</p>' +
      (x.watch_out ? '<p class="watchout">Watch out: ' + escapeHTML(x.watch_out) + '</p>' : '')));
  }

  if (x.concept) {
    let body = x.concept.note ? '<p>' + escapeHTML(x.concept.note) + '</p>' : '';
    if (x.concept.key_facts && x.concept.key_facts.length) {
      body += '<ul class="facts">' + x.concept.key_facts
        .map(f => '<li>' + escapeHTML(f) + '</li>').join('') + '</ul>';
    }
    if (x.concept.lab) {
      body += '<a class="btn sm ghost" href="/lab#' + x.concept.lab + '">Try it in the Lab &rarr;</a>';
    }
    parts.push(sect('Concept &mdash; ' + escapeHTML(x.section) + ' ' +
                    escapeHTML(trim(x.section_title, 90)), body));
  }

  (x.rules || []).forEach(r => {
    const blocks = r.blocks.map(b => b.indexOf(' | ') >= 0
      ? '<div class="rulerow">' + escapeHTML(b) + '</div>'
      : '<p>' + escapeHTML(b) + '</p>').join('');
    parts.push(sect('FCC rule ' + escapeHTML(r.citation) + ' &mdash; ' + escapeHTML(r.title),
      blocks + (r.truncated ? '<p class="muted tiny">(rule continues)</p>' : '') +
      '<a class="tiny" href="' + r.url + '" target="_blank" rel="noopener">read the full section on eCFR &rarr;</a>'));
  });

  if (!parts.length && !opts.alwaysNote) {
    parts.push(sect('Syllabus', '<p class="muted">No written explanation yet for this one. ' +
      'It sits in <b>' + escapeHTML(x.section) + '</b> &mdash; ' +
      escapeHTML(trim(x.section_title, 140)) + '. Add your own reasoning below and it ' +
      'will show here every time this question comes round.</p>'));
  }

  parts.push(noteEditor(x, opts));
  return '<div class="explain">' + parts.join('') + '</div>';

  function sect(head, body) {
    return '<div class="explain-sect"><div class="explain-head">' + head + '</div>' + body + '</div>';
  }
}

function trim(s, n) {
  s = s || '';
  return s.length > n ? s.slice(0, n - 1) + '…' : s;
}

function noteEditor(x, opts) {
  const id = 'note-' + x.question_id;
  return '<div class="explain-sect note-sect">' +
    '<div class="explain-head">Your note' +
      (x.user_note ? '' : ' <span class="muted tiny">&mdash; optional</span>') + '</div>' +
    '<textarea class="notebox" id="' + id + '" rows="2" ' +
      'placeholder="What made this click? In your own words it sticks better. Ctrl+Enter saves, Esc returns the keyboard to the drill."' +
      ' data-pool="' + escapeHTML(opts.pool || '') + '" data-q="' + escapeHTML(x.question_id) + '">' +
      escapeHTML(x.user_note || '') + '</textarea>' +
    '<div class="row"><button class="btn sm" data-save="' + id + '">Save note</button>' +
      '<span class="tiny muted" id="' + id + '-status"></span></div>' +
    '</div>';
}

async function saveNote(box) {
  const status = document.getElementById(box.id + '-status');
  try {
    await postJSON('/api/note', {
      pool: box.dataset.pool, question_id: box.dataset.q, body: box.value
    });
    if (status) {
      status.textContent = box.value.trim() ? 'saved' : 'cleared';
      setTimeout(() => { status.textContent = ''; }, 2500);
    }
  } catch (err) {
    if (status) status.textContent = 'could not save';
  }
}

/* Delegated so it works for content rendered at any time. */
document.addEventListener('click', e => {
  const target = e.target.closest('[data-save]');
  if (target) saveNote(document.getElementById(target.dataset.save));
});

/* Inside a note box: Ctrl/Cmd+Enter saves, Escape hands the keyboard back to
   the page shortcuts. Everything else, including the space bar, is just text. */
document.addEventListener('keydown', e => {
  const box = e.target;
  if (!box || !box.classList || !box.classList.contains('notebox')) return;
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    saveNote(box);
  } else if (e.key === 'Escape') {
    saveNote(box);
    box.blur();
  }
});

/* True when the user is typing into a field, so page-level keyboard shortcuts
   stay out of the way. Without this, a space typed into the note box triggers
   "next question" instead of a space. */
/* ------------------------------------------------------- remembering where
   you were.

   Leaving a page to check something and coming back should not cost you your
   place. It is a small thing until you count it: open the band plan, find your
   band, go to the Lab for one number, come back, and the band plan has
   forgotten you and is showing 160 m again - so you re-select the band, then
   have to remember what you came back for.

   Per browser rather than per account, because it is a convenience about this
   screen rather than anything worth carrying between machines. Storage can be
   absent or refused, so every read and write is allowed to fail quietly and
   the caller gets whatever it would have used anyway. */

function remember(key, value) {
  try { localStorage.setItem('elmer.' + key, JSON.stringify(value)); }
  catch (e) { /* private window, or storage refused: not worth a word */ }
}

function recall(key, fallback) {
  try {
    const raw = localStorage.getItem('elmer.' + key);
    return raw === null ? fallback : JSON.parse(raw);
  } catch (e) {
    return fallback;
  }
}

/* The station's antenna: one record, whichever page it was chosen on.
   The Lab, the Band Plan's reach map and the analyzer on Tools each had a
   picker and a memory of its own, and a V chosen on the Band Plan was a
   dipole in the Lab. Each now writes what it is set to here and reads it on
   opening, the newest word winning: the kind, its height, which way it is
   laid, the ground under it, and a terminated wire's length and ends. Watts
   and mode are not the antenna, and stay with the page that set them.

   Kept with the account, on the unit (Scott, 2026-12-03), and handed to the
   page with it (window.STATION_ANTENNA): it was kept per browser, so the
   unit's own screen and a phone each had an antenna of their own, and the
   station clock drew its reach map for whichever its browser had. A copy
   stays in this browser, so another tab hears of a change at once and a
   page that is nobody's still has one. The newest word wins, by when it
   was set: a page that opens before a change made a moment ago has reached
   the unit takes this browser's newer one and sends it on, rather than
   putting the older one back over it. An account with none yet takes this
   browser's the same way. */
const STATION_ANTENNA_KEY = 'station.antenna';
const ANTENNA_KINDS = ['dipole', 'invertedv', 'efhw', 'bowtie', 'loop', 'quarter', 'fiveeighth',
                       'jpole', 'groundplane', 'yagi', 'whip', 'whipdipole', 'screwdriver', 'tefv',
                       'termsloper', 'vbeam', 'rhombic', 'moxon', 'hexbeam', 'quad', 'phased2', 'foursquare', 'deltaloop', 'collinear',
                       'duck'];
const antennaOk = a => !!(a && ANTENNA_KINDS.includes(a.kind));
let stationAntennaNow = (() => {
  const kept = window.STATION_ANTENNA, local = recall(STATION_ANTENNA_KEY, null);
  if (kept === undefined) return antennaOk(local) ? local : null;     // a page that is nobody's
  if (antennaOk(local) && (!antennaOk(kept) || (+local.at || 0) > (+kept.at || 0))) {
    setTimeout(() => postJSON('/api/settings', {station_antenna: local}).catch(() => {}), 0);
    return local;
  }
  if (antennaOk(kept)) { remember(STATION_ANTENNA_KEY, kept); return kept; }
  return null;
})();

function stationAntenna() {
  return antennaOk(stationAntennaNow) ? stationAntennaNow : null;
}

/* Merge what this page knows into the record. A new kind drops the details
   that belonged to the old one - a Yagi does not inherit a vee's length.
   Sent to the unit when it has changed, a moment after the last change, so
   a height typed a digit at a time is one request, not three. */
let stationAntennaSend = null;
function setStationAntenna(fields, from) {
  if (!fields || (fields.kind && !ANTENNA_KINDS.includes(fields.kind))) return;
  const was = stationAntennaNow || {};
  const base = fields.kind && fields.kind !== was.kind ? {kind: fields.kind} : was;
  const next = Object.assign({}, base, fields, {at: Date.now(), from: from || ''});
  Object.keys(next).forEach(k => { if (next[k] === undefined || next[k] === null || next[k] === '') delete next[k]; });
  const same = (a, b) => JSON.stringify(Object.assign({}, a, {at: 0, from: ''})) ===
                         JSON.stringify(Object.assign({}, b, {at: 0, from: ''}));
  const changed = !same(was, next);
  stationAntennaNow = next;
  remember(STATION_ANTENNA_KEY, next);
  if (!changed || window.STATION_ANTENNA === undefined) return;
  clearTimeout(stationAntennaSend);
  stationAntennaSend = setTimeout(stationAntennaFlush, 400);
}
function stationAntennaFlush() {
  if (!stationAntennaSend) return;
  clearTimeout(stationAntennaSend); stationAntennaSend = null;
  // keepalive, so a change made just before leaving the page still arrives
  fetch('/api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, keepalive: true,
                          body: JSON.stringify({station_antenna: stationAntennaNow})}).catch(() => {});
}
window.addEventListener('pagehide', stationAntennaFlush);

/* Another page of ELMER open in this browser changed it: tell this one. */
window.addEventListener('storage', e => {
  if (e.key === 'elmer.' + STATION_ANTENNA_KEY) {
    const got = recall(STATION_ANTENNA_KEY, null);
    if (antennaOk(got)) stationAntennaNow = got;
    document.dispatchEvent(new CustomEvent('station-antenna', {detail: stationAntenna()}));
  }
});

function isTyping(event) {
  const el = event.target;
  if (!el) return false;
  const tag = (el.tagName || '').toUpperCase();
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' ||
         el.isContentEditable === true;
}

/* ---------- kiosk exit ----------
   The button only exists when the server runs with --kiosk and the page was
   served to the machine itself, so the token never travels the network. */
async function quitElmer(button) {
  button.disabled = true;
  try {
    const res = await fetch('/api/quit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token: button.dataset.token })
    });
    if (!res.ok) throw new Error('server replied ' + res.status);
  } catch (err) {
    /* A dropped connection here means the server stopped before it could
       answer, which is the thing we asked for - not a failure to report. */
  }
  const veil = document.createElement('div');
  veil.className = 'exit-veil';
  const again = document.body.dataset.window
    ? 'Start it again from the Start Menu, or with <code>elmer.cmd</code>'
    : 'Start it again with <code>./elmer.py --kiosk</code>';
  veil.innerHTML = '<div class="mark">ELMER</div>' +
                   '<p>Stopped. You can close this window.</p>' +
                   '<p>' + again + '</p>';
  document.body.appendChild(veil);
}

/* The question before stopping names who it would stop. A unit with a
   table of people at it, or running a net with people at other tables, is
   not one to switch off on a reflex - so the count is fetched first and
   put in the question, and the question is the same whether the button is
   the kiosk's or the Windows window's. */
async function confirmQuit() {
  let people = null;
  try {
    const r = await fetch('/api/people', {cache: 'no-store'});
    if (r.ok) people = await r.json();
  } catch (err) { /* the server answers or it does not; the question stands either way */ }
  if (people && people.total > 0) {
    const bits = [];
    if (people.here) bits.push(people.here + (people.here === 1 ? ' person' : ' people') + ' at this table');
    if (people.others) bits.push(people.others + (people.others === 1 ? ' person' : ' people') + ' at ' +
                                 people.tables + (people.tables === 1 ? ' other table' : ' other tables') + ' of the net');
    return confirm(bits.join(' and ') + (people.total === 1 ? ' is' : ' are') + ' playing on this unit from another device.\n\n' +
                   'Stop ELMER anyway? Their game ends with it.');
  }
  return confirm('Stop ELMER and close this window?');
}

document.addEventListener('click', async e => {
  const button = e.target.closest('#exit-btn');
  if (!button) return;
  if (await confirmQuit()) quitElmer(button);
});

/* ---------- off-site links ----------
   In kiosk mode the browser is full screen with no back button, no tabs and no
   address bar, so a link to the FCC or eCFR would strand the operator there:
   no way back to the study session, no way to reach the Exit button. Every
   off-site link is therefore routed through ELMER's own /away page, which
   stays inside ELMER and opens the site in a window that can be closed.
   Anywhere else - a laptop, a phone on the LAN - links behave normally. */
function isOffSite(link) {
  return !!link && /^https?:$/.test(link.protocol) && link.host !== location.host;
}

document.addEventListener('click', e => {
  if (document.body.dataset.kiosk !== '1' || e.defaultPrevented) return;
  const link = e.target.closest('a[href]');
  if (!isOffSite(link)) return;
  e.preventDefault();
  location.href = '/away?url=' + encodeURIComponent(link.href) +
                  '&from=' + encodeURIComponent(location.pathname + location.search);
});

/* ------------------------------------------------------------ places ----- */
/* One place input that takes whatever the operator happens to know: a grid
   square, a lat,lon pair, or the name of a town or lake. Grids and coordinates
   resolve instantly in the browser; only a name needs the server. */

function latLonToGrid(lat, lon) {
  lat = Math.max(-90, Math.min(90, lat)) + 90;
  lon = Math.max(-180, Math.min(180, lon)) + 180;
  const A = 65, a = 97;
  return String.fromCharCode(A + Math.floor(lon / 20)) +
         String.fromCharCode(A + Math.floor(lat / 10)) +
         Math.floor((lon % 20) / 2) + Math.floor(lat % 10) +
         String.fromCharCode(a + Math.floor((lon % 2) / (2 / 24))) +
         String.fromCharCode(a + Math.floor((lat % 1) / (1 / 24)));
}

function placeLocal(text) {
  const t = (text || '').trim();
  const grid = gridToLatLon(t);
  if (grid) return {name: t.toUpperCase(), short: t.toUpperCase(), kind: 'grid',
                    lat: grid.lat, lon: grid.lon, grid: latLonToGrid(grid.lat, grid.lon)};
  const m = t.match(/^\s*(-?\d{1,3}(?:\.\d+)?)\s*[, ]\s*(-?\d{1,3}(?:\.\d+)?)\s*$/);
  if (m) {
    const lat = +m[1], lon = +m[2];
    if (lat >= -90 && lat <= 90 && lon >= -180 && lon <= 180) {
      const label = lat.toFixed(4) + ', ' + lon.toFixed(4);
      return {name: label, short: label, kind: 'coordinates',
              lat: lat, lon: lon, grid: latLonToGrid(lat, lon)};
    }
  }
  return null;
}

/* Attach search behavior to one input. `onPick` fires with the chosen place. */
function initPlace(inputId, opts) {
  const input = document.getElementById(inputId);
  if (!input) return null;
  opts = opts || {};
  const hint = document.getElementById(inputId + '-hint');
  const list = document.getElementById(inputId + '-results');

  function setPlace(place, quiet) {
    input._place = place;
    if (place) {
      input.dataset.lat = place.lat;
      input.dataset.lon = place.lon;
      input.dataset.grid = place.grid;
      if (hint) hint.innerHTML = '<b>' + escapeHTML(place.short) + '</b> &middot; ' +
        escapeHTML(place.grid) + ' &middot; ' + place.lat.toFixed(4) + ', ' + place.lon.toFixed(4);
    } else if (hint) {
      hint.textContent = '';
    }
    if (list) { list.hidden = true; list.innerHTML = ''; }
    if (!quiet && opts.onPick) opts.onPick(place);
  }

  /* What the lookup came to, so whoever called it can say something true:
     'picked' (a place is set, and onPick has already run), 'choose' (several
     matches are on screen and the person has to pick), 'none' (nothing
     matched) or 'empty' (there was nothing to look for).

     It used to return nothing at all, which is how the Set QTH button came to
     report "Not found" for an empty box and for a box with six matches showing
     under it - and to report nothing whatsoever when a lookup failed. */
  async function lookup() {
    const text = input.value;
    const local = placeLocal(text);
    if (local) { setPlace(local); return 'picked'; }
    if (!text.trim()) { setPlace(null); return 'empty'; }
    if (hint) hint.textContent = 'searching…';
    let results = [];
    try {
      results = (await api('/api/geocode?' + new URLSearchParams({q: text}))).results;
    } catch (e) { results = []; }
    if (!results.length) {
      if (hint) hint.innerHTML = '<span style="color:var(--red)">no place found &mdash; ' +
        'try adding a state or county, or use a grid square</span>';
      // A list left over from the last search is not an answer to this one.
      if (list) { list.hidden = true; list.innerHTML = ''; }
      return 'none';
    }
    if (results.length === 1) { setPlace(results[0]); input.value = results[0].short; return 'picked'; }
    if (hint) hint.textContent = results.length + ' matches — pick one';
    if (list) {
      list.hidden = false;
      list.innerHTML = results.map((r, i) =>
        '<button class="place-row" data-i="' + i + '">' +
          '<span class="place-row-name">' + escapeHTML(r.short) + '</span>' +
          '<span class="place-row-kind">' + escapeHTML(r.kind || '') + '</span>' +
          '<span class="place-row-grid">' + escapeHTML(r.grid) + '</span>' +
          '<span class="place-row-full">' + escapeHTML(r.name) + '</span>' +
        '</button>').join('');
      list.querySelectorAll('.place-row').forEach(b => b.addEventListener('click', () => {
        const chosen = results[+b.dataset.i];
        input.value = chosen.short;
        setPlace(chosen);
      }));
    }
    return 'choose';
  }

  input.addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); lookup(); }
  });
  input.addEventListener('blur', () => { if (!input._place) lookup(); });
  input.addEventListener('input', () => { input._place = null; });
  /* A place the server already knows about, handed over in data attributes.
     Without this the box arrived showing "Pequot Lakes" while the page held
     no place at all, so the first press of Set QTH had to go and geocode the
     name it had just been given - which on a unit with no network meant the
     QTH on screen was the one QTH that could not be set. */
  if (input.dataset.lat && input.dataset.lon && !input._place) {
    setPlace({lat: parseFloat(input.dataset.lat), lon: parseFloat(input.dataset.lon),
              grid: input.dataset.grid || '', short: input.dataset.short || input.value,
              name: input.dataset.name || input.dataset.short || input.value}, true);
  }
  return {input: input, lookup: lookup, set: setPlace,
          get: () => input._place || placeLocal(input.value)};
}


/* The Set QTH button, wired the same way wherever there is one.

   Every branch here was a way of pretending. An empty box reported "Not
   found", which is not what happens when nothing was looked for. Six matches
   on screen reported "Not found" as well. A typo changed a line of small grey
   text and nothing else, so the press looked like it had worked. A town name
   was saved twice, once by the picker and once by the caller. And on the EME
   page the button had no handler attached at all - it was a button that did
   nothing, quietly, forever.

   `save` is called exactly once, and only with a real place. */
function wireSetQTH(buttonId, picker, save) {
  const btn = document.getElementById(buttonId);
  if (!btn) return;
  if (!picker) {
    // No box to read a place out of. Say so on the button rather than leaving
    // something that looks pressable and is not.
    btn.disabled = true;
    btn.title = 'the place box is missing from this page';
    return;
  }
  btn.addEventListener('click', async () => {
    const already = picker.get();
    if (already) {
      // Show what is being set, so the line under the box is about this press
      // and not about whatever the last one failed to find. Quietly, because
      // onPick would otherwise save it a second time.
      picker.set(already, true);
      save(already);
      return;
    }
    const how = await picker.lookup();
    // 'picked' means the picker set it, and setting it is what runs onPick -
    // which has already saved. Saving here too is the double save.
    if (how === 'picked') return;
    if (how === 'empty') {
      picker.input.focus();
      toast('Nothing to set yet',
            'Type a town, a grid square like EN34kp, or coordinates such as 46.60, -94.31.');
      return;
    }
    if (how === 'choose') {
      toast('More than one place matches', 'Pick the right one from the list below the box.');
      return;
    }
    toast('No place found', 'Try adding a state or county, or use a grid square.');
  });
}

/* Browser geolocation. Only offered where it can actually work: browsers
   refuse it outside a secure context, which over plain HTTP means localhost
   only - so on the LAN address the button stays hidden rather than failing. */
function geolocationAvailable() {
  return !!(navigator.geolocation && window.isSecureContext);
}

/* The station's own GPS, read by the server from gpsd. This is the source
   that actually works on a Pi in a vehicle: the browser's geolocation
   resolves through a network lookup service Chromium has no key for, and it
   never consults gpsd - so on the machine with the receiver plugged into it,
   the browser was the one thing that could not answer. */
/* Why the last attempt failed, so the page can say something more useful than
   that it failed. Kept beside the call rather than thrown, because not having
   a GPS is an ordinary state and not an error. */
let lastFixReason = null;

async function serverFix() {
  try {
    const d = await api('/api/gps');
    if (d && d.located) { lastFixReason = null; return d; }
    lastFixReason = (d && d.detail) || null;
    return null;
  } catch (e) {
    lastFixReason = 'the server did not answer';
    return null;
  }
}

/* Whether to offer the button at all. The server's GPS works over plain HTTP
   on the LAN address, where browser geolocation is refused outright, so ask
   about both rather than hiding the button wherever the browser is fussy. */
async function locationAvailable() {
  return geolocationAvailable() || !!(await serverFix());
}

/* Ask the browser where it is. Only ever reached when the station has no
   fix of its own, because on the machine with the receiver the browser is
   the source least likely to know. */
function browserFix() {
  return new Promise((resolve, reject) => {
    navigator.geolocation.getCurrentPosition(
      async pos => {
        const {latitude: lat, longitude: lon, accuracy} = pos.coords;
        /* Where it came from and how sure, kept with it. On a desktop the
           browser answers from the network - an IP address or the nearest
           Wi-Fi - and can be a county out; its accuracy was thrown away here
           and the guess saved as the QTH with nothing to say what it was. */
        const how = {source: 'browser', browser: true,
                     accuracy_m: (typeof accuracy === 'number' && isFinite(accuracy)) ? Math.round(accuracy) : null};
        try {
          resolve(Object.assign(await api('/api/reverse-geocode?' +
            new URLSearchParams({lat: lat, lon: lon})), how));
        } catch (e) {
          resolve(Object.assign({name: lat.toFixed(4) + ', ' + lon.toFixed(4),
                   short: lat.toFixed(4) + ', ' + lon.toFixed(4),
                   kind: 'coordinates', lat: lat, lon: lon,
                   grid: latLonToGrid(lat, lon)}, how));
        }
      },
      err => reject(err), {timeout: 15000, maximumAge: 600000});
  });
}

/* A position about to be taken that is not a fix - a browser guess coarser
   than 100 m, or one the server says nobody vouches for (TowerWitch's
   fallback) - is shown for what it is and taken only if the operator says
   so. It used to be saved as the QTH without a word. */
const FIX_METRES = 100;

function confirmUnvouched(place) {
  const browserGuess = place.source === 'browser' &&
    !(place.accuracy_m != null && place.accuracy_m <= FIX_METRES);
  if (!browserGuess && place.vouch !== 'unvouched') return place;
  const within = place.accuracy_m != null
    ? (place.accuracy_m >= 1000 ? (place.accuracy_m / 1000).toFixed(1) + ' km' : place.accuracy_m + ' m')
    : 'an accuracy it does not give';
  const what = browserGuess
    ? 'Your browser puts you near ' + (place.short || place.grid) + ', to within ' + within +
      '. That is likely your internet provider\'s or a Wi-Fi network\'s location, not a GPS fix.'
    : 'The only position available is ' + (place.label || 'one nobody vouches for') +
      ', near ' + (place.short || place.grid) + '.';
  if (!window.confirm(what + '\n\nUse it as your QTH anyway?')) {
    const err = new Error('not taken - ' + (browserGuess ? 'the browser\'s position was too coarse to trust'
                                                         : 'the position was not one anything vouches for'));
    err.reason = err.message;
    throw err;
  }
  return place;
}

async function locateMe() {
  // The GPS on the station first: it knows about this lay-by, and it needs
  // neither a secure context nor a network lookup service.
  const fix = await serverFix();
  if (fix) return confirmUnvouched(fix);
  if (!geolocationAvailable()) {
    // Carry the server's own account of what is missing, so the page can
    // repeat it rather than inventing a vaguer one.
    const err = new Error(lastFixReason || 'this unit has no GPS');
    err.reason = lastFixReason;
    throw err;
  }
  let guess;
  try {
    guess = await browserFix();
  } catch (e) {
    const err = new Error(lastFixReason ||
      'the browser would not give a position either');
    err.reason = lastFixReason;
    throw err;
  }
  return confirmUnvouched(guess);
}

function saveQTH(place) {
  return postJSON('/api/settings', {location: place});
}


/* ------------------------------------------------------------- nav tabs */
/* A tab is a whole page load, and on a Pi that is long enough for somebody to
   decide the press did not register. The second press throws away the load
   already running and starts it again, so the page they are waiting for
   arrives later for having asked twice. The tab says it heard, the same way
   the update button says "Updating".

   Only for navigations this page is actually going to perform. A held
   modifier or a middle click opens the page somewhere else and leaves this
   one exactly where it is, and a tab left glowing for a load that is not
   happening here would be a lie. */
let goingTab = null, goingAt = 0;

/* Long enough to cover the impatient second tap, short enough that a load
   which has genuinely stalled can still be asked for again. Blocking the
   press outright would be tidier and would trap anybody whose server has
   gone away mid-navigation. */
const TAB_REPEAT_MS = 1500;

document.addEventListener('click', e => {
  /* A tab in the bar, or the name in the corner, which is the Dashboard
     button. The icon inside the name is not: announce.js takes that press
     for itself and cancels it, so it never gets this far. */
  const tab = e.target.closest('.nav a, a.brand');
  if (!tab || e.defaultPrevented) return;
  if (e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  if (tab.target && tab.target !== '_self') return;

  if (tab === goingTab && Date.now() - goingAt < TAB_REPEAT_MS) {
    e.preventDefault();               // already on its way; asking again is
    return;                           // how it gets slower, not faster
  }
  document.querySelectorAll('.nav a.going, a.brand.going').forEach(a =>
    a.classList.remove('going'));
  tab.classList.add('going');
  goingTab = tab;
  goingAt = Date.now();
});

/* The Back button hands this page back exactly as it was left, mark and all.
   The load it was announcing finished long ago, so it comes off. */
window.addEventListener('pageshow', e => {
  if (!e.persisted) return;
  document.querySelectorAll('.nav a.going, a.brand.going').forEach(a =>
    a.classList.remove('going'));
  goingTab = null;
});

/* The station clock (shackclock.py, /clock) laid over the page in a frame,
   rather than navigated to, so the page under it is exactly as it was -
   its scroll, its half-typed box, its slider - when a touch takes it away.

   It comes up by itself only on the unit's own screen, over a page that may
   be covered (body data-rest, the operator's quiet minutes; the server
   leaves it off everywhere else), and only when the unit is not busy with
   something this page cannot see - a game at a table, a net. The clocks in
   the bar open it by hand on any page: the person asked. */
const StationClock = (() => {
  let frame = null, last = Date.now(), overflow = '';
  const leaveOnKey = () => close();
  function open() {
    if (frame) return;
    // The page under the cover keeps its scroll position, but not its
    // scrollbar: drawn over the clock's right edge, it was the one thing
    // on the screen that belonged to the page underneath.
    overflow = document.documentElement.style.overflow;
    document.documentElement.style.overflow = 'hidden';
    frame = document.createElement('iframe');
    frame.id = 'station-clock';
    frame.title = 'Station clock';
    frame.src = '/clock?over=1';
    frame.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;border:0;' +
                          'z-index:2147483000;background:#06090d';
    document.body.appendChild(frame);
    // A key goes to this page, not the frame, until the frame is touched.
    window.addEventListener('keydown', leaveOnKey, true);
  }
  function close() {
    if (!frame) return;
    window.removeEventListener('keydown', leaveOnKey, true);
    frame.remove();
    frame = null;
    document.documentElement.style.overflow = overflow;
    last = Date.now();
  }
  window.addEventListener('message', e => {
    if (e.origin === location.origin && e.data && e.data.elmer === 'clock-leave') close();
  });
  const rest = parseFloat(document.body.dataset.rest || '0');
  if (rest > 0) {
    const quiet = rest * 60000;
    const poke = () => { last = Date.now(); };
    ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart', 'scroll'].forEach(ev =>
      window.addEventListener(ev, poke, {passive: true, capture: true}));
    setInterval(async () => {
      if (frame || document.hidden || Date.now() - last < quiet) return;
      try {
        const d = await (await fetch('/api/clock/rest')).json();
        // Busy elsewhere: wait a whole quiet spell again rather than asking
        // every few seconds.
        if (d.busy) { last = Date.now(); return; }
      } catch (e) {
        return;
      }
      open();
    }, Math.min(30000, Math.max(1000, quiet / 4)));
  }
  return {open: open, close: close, isOpen: () => !!frame};
})();
window.StationClock = StationClock;

/* Local and Zulu in the bar (base.html). Ticked on the second rather than
   every thousand milliseconds from whenever the page loaded, so the two
   clocks change together and on time. Zulu is 24-hour with its Z, as a log
   writes it; local is in the reader's own habit, with the zone it is in -
   or 24-hour as well, where the Station panel says so (data-local24).
   Each says its whole date on hover: Zulu's turns over in the evening for
   anybody west of Greenwich, and the date is the half of a log entry that
   goes wrong. */
(function clocks() {
  const local = document.querySelector('#clock-local .clock-t');
  const utc = document.querySelector('#clock-utc .clock-t');
  if (!local || !utc) return;
  const localLab = document.querySelector('#clock-local .clock-lab');
  const two = n => String(n).padStart(2, '0');
  const local24 = (document.getElementById('clocks') || {dataset: {}}).dataset.local24 === '1';
  let zone = '';
  try {
    zone = (new Intl.DateTimeFormat(undefined, {timeZoneName: 'short'})
      .formatToParts(new Date()).find(p => p.type === 'timeZoneName') || {}).value || '';
  } catch (e) { zone = ''; }       // an old browser: the label is plain "Local"
  if (localLab && zone) localLab.textContent = 'Local ' + zone;
  const tick = () => {
    const now = new Date();
    local.textContent = local24
      ? two(now.getHours()) + ':' + two(now.getMinutes()) + ':' + two(now.getSeconds())
      : now.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit', second: '2-digit'});
    utc.textContent = two(now.getUTCHours()) + ':' + two(now.getUTCMinutes()) + ':' +
                      two(now.getUTCSeconds()) + 'Z';
    local.parentElement.title = 'local time - ' + now.toLocaleDateString([], {
      weekday: 'short', year: 'numeric', month: 'short', day: 'numeric'});
    utc.parentElement.title = 'UTC, the time a log is kept in - ' + now.getUTCFullYear() + '-' +
      two(now.getUTCMonth() + 1) + '-' + two(now.getUTCDate());
    setTimeout(tick, 1000 - now.getMilliseconds() + 5);
  };
  tick();
  /* A phone shows one clock (elmer.css). A tap turns it to local for
     LOCAL_GLANCE_MS and back; a second tap turns it back at once. Every page
     starts on Zulu. On a wider screen both clocks are already there, and a
     click on them opens the station clock instead. */
  const box = document.getElementById('clocks');
  const LOCAL_GLANCE_MS = 10000;
  const phone = () => window.matchMedia('(max-width: 640px)').matches;
  let back = null;
  if (box) {
    box.setAttribute('role', 'button');
    box.setAttribute('tabindex', '0');
    const label = () => box.setAttribute('aria-label', phone() ? 'show local time for a moment'
                                                              : 'open the station clock');
    label();
    window.addEventListener('resize', label);
    const flip = () => {
      clearTimeout(back);
      const on = box.classList.toggle('show-local');
      if (on) back = setTimeout(() => box.classList.remove('show-local'), LOCAL_GLANCE_MS);
    };
    const press = () => (phone() ? flip() : StationClock.open());
    box.addEventListener('click', press);
    box.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); press(); } });
  }
})();
