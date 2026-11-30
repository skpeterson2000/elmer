/* Parks and summits: what is near, what counts, and what this operator has.

   Nothing here reaches the network on its own. The references are whatever
   has already been fetched and held, and fetching more is a press - it is
   thirty-odd requests to somebody else's servers and the better part of a
   minute, and a page that spends that the moment it is opened is a page
   nobody can open quietly. */

let acData = null;

/* On the air now: the parks in the POTA sample the unit already holds,
   counted by band, each band a way into the Band Plan's reach map with the
   parks shown - which ones are calling, and which of them the band reaches
   from here. HF has the forecast under them; 6 m and 2 m have the map with
   the spots alone, since what opens them is not forecast. Anything else is
   counted and said, not linked. */
const AC_REACH_TOP_MHZ = 30;
const AC_SPOTS_ONLY = ['6m', '2m'];

async function acLive() {
  const words = document.getElementById('ac-live-words'), bands = document.getElementById('ac-live-bands');
  if (!words || !bands) return;
  let d;
  try { d = await api('/api/spots'); } catch (e) { return; }      // the panel's own words stand
  const pota = (d && d.pota) || {};
  const spots = pota.spots || [];
  const when = document.getElementById('ac-live-when');
  if (when) when.textContent = pota.as_of && !pota.stale ? 'POTA, as of ' + pota.as_of.slice(11, 16) + ' UTC' : '';
  if (!pota.as_of || pota.stale) {
    words.innerHTML = 'Who is activating shows here, and on the <a href="/bandplan#20m,spots">Band Plan\'s reach map</a>, ' +
      'once the unit has sampled the POTA feed - it does every twenty minutes while it has a network.';
    bands.innerHTML = '';
    return;
  }
  const by = {};
  spots.forEach(s => {
    if (!s.band) return;
    const b = by[s.band] || (by[s.band] = {name: s.band, mhz: s.mhz || 0, n: 0});
    b.n += 1;
  });
  const rows = Object.values(by).sort((a, b) => b.n - a.n || a.mhz - b.mhz);
  if (!rows.length) {
    words.innerHTML = 'No parks are on the air in the latest sample of the POTA feed. The ' +
      '<a href="/bandplan#20m,spots">Band Plan\'s reach map</a> shows them as they come up.';
    bands.innerHTML = '';
    return;
  }
  const total = rows.reduce((t, r) => t + r.n, 0);
  words.innerHTML = '<b>' + total + '</b> park' + (total === 1 ? ' is' : 's are') + ' on the air right now, each an ' +
    'operator calling for contacts. Pick a band to see them on the reach map, a tree at each park, over where that ' +
    'band reaches from you at this hour - the ones inside the bright part are the ones you can most likely work.';
  bands.innerHTML = rows.map(r => {
    const label = bandSwatch(r.name) + escapeHTML(r.name) + ' <span class="muted">&middot; ' + r.n + '</span>';
    return r.mhz && (r.mhz <= AC_REACH_TOP_MHZ || AC_SPOTS_ONLY.includes(r.name.replace(/\s+/g, '')))
      ? '<a class="btn sm" href="/bandplan#' + encodeURIComponent(r.name.replace(/\s+/g, '')) + ',spots">' + label + '</a>'
      : '<span class="btn sm ghost" title="no map for this band - the reach map covers HF, 6 m and 2 m">' +
        label + '</span>';
  }).join('');
}

/* The page and the filter have to count in the same thing. Asking somebody for
   a range in miles and answering in kilometers is the sort of mismatch that
   makes a reader distrust every other number on the page, and rightly. The
   server sends kilometers - it is what everything is computed in - and the
   unit is the operator's, from the gear. */
const AC_UNITS = (window.UNITS || {short: 'km', per_km: 1});

/* How old the held list is, said only when it is worth saying.
 *
 * A park that was there last month is almost certainly still there, so this
 * is not rot - it is that the lists move at the edges: POTA adds references
 * continually and retires a few, and SOTA associations revise summit lists at
 * their own pace. A reminder, never a refusal: stale data in the field beats
 * no data in the field, and the unit reading this in a valley cannot act on
 * it anyway. */
function acAge(cover) {
  if (!cover || cover.oldest_days === null || cover.oldest_days === undefined) {
    return '';
  }
  const days = cover.oldest_days;
  if (!cover.stale) {
    return days < 1 ? ', fetched today'
         : ', fetched ' + days + ' day' + (days === 1 ? '' : 's') + ' ago';
  }
  return ', <span style="color:var(--amber)">fetched ' + days + ' days ago ' +
         '&mdash; worth refreshing when there is a signal</span>';
}

function acAway(km) {
  /* Just the number. The unit is on the column heading, the way it is on
     the printed sheet - in a column this narrow "13 mi" wraps onto two lines
     and the table turns into a thicket. */
  if (km === null || km === undefined) return '\u2014';
  return Math.round(km * AC_UNITS.per_km);
}

function acPlace(row) {
  const summit = row.kind === 'summit';
  /* The reference carries the color because the reference is the thing that
     says which program a row belongs to - K-1234 is a park, W0M/xx-123 is a
     summit, and the two lists sit side by side where a glance can cross
     between them. Coloring the identifier means a row read out of the wrong
     column is visible as one. */
  return '<tr>' +
    '<td class="mono ' + (summit ? 'ref-summit' : 'ref-park') + '">' +
      '<a href="#ac-pick-panel" class="ac-ref" data-ref="' + escapeHTML(row.ref) + '">' +
      escapeHTML(row.ref) + '</a></td>' +
    '<td>' + escapeHTML(row.name) + '</td>' +
    '<td class="mono">' + acAway(row.km) + '</td>' +
    '<td class="mono">' + row.bearing + '&deg;</td>' +
    '<td class="tiny muted">' + (summit
      ? (row.alt_m ? row.alt_m + ' m' : '') +
        (row.points ? ' &middot; ' + row.points + ' pt' : '')
      : escapeHTML(row.where || '')) + '</td>' +
    '</tr>';
}

function acNear(d) {
  const box = document.getElementById('ac-near');
  const cover = document.getElementById('ac-cover');
  const note = document.getElementById('ac-note');
  if (!d.located) {
    cover.textContent = '';
    note.innerHTML = 'ELMER does not know where you are yet, and every answer ' +
      'here is an answer about a place. Set a QTH on the ' +
      '<a href="/propagation">propagation page</a> &mdash; a grid square is ' +
      'enough.';
    box.innerHTML = '';
    return;
  }
  const parks = d.parks || [], summits = d.summits || [];
  const held = d.held || {parks: 0, summits: 0};
  cover.textContent = 'from ' + d.qth;

  /* Nothing held and nothing near are different answers, and saying the
     second when the truth is the first is how a program loses somebody. */
  if (!d.coverage.known) {
    note.innerHTML = d.coverage.areas
      ? '<b>Nothing held for here.</b> ELMER has prepared somewhere else &mdash; ' +
        'the nearest is about ' + d.coverage.nearest_km + ' km away, which is ' +
        'not this. Fetch this area while there is a signal.'
      : '<b>Nothing held yet.</b> Fetch the parks and summits within ' +
        d.radius_km + ' km while there is a signal, and they are yours from ' +
        'then on &mdash; including in a valley with no bars, which is where ' +
        'they are wanted.';
    box.innerHTML = '';
    return;
  }
  const band = d.band || {};
  note.innerHTML = '<b>' + held.parks + ' park' + (held.parks === 1 ? '' : 's') +
    '</b> and <b>' + held.summits + ' summit' + (held.summits === 1 ? '' : 's') +
    '</b> between ' + acAway(band.inner_km || 0) + ' and ' + acAway(band.outer_km || d.radius_km) + ' ' + AC_UNITS.short +
    ' of ' + escapeHTML(d.qth) +
    acAge(d.coverage) +
    (band.note ? ' <span style="color:var(--amber)">' + escapeHTML(band.note) + '</span>' : '') +
    '. The nearest of each are below, ' +
    'and the distances are straight lines, which a road is not: reckon on more.';

  const table = (rows, total) => rows.length
    ? '<table class="data"><tr><th>Reference</th><th>Name</th>' +
        '<th>Away (' + AC_UNITS.short + ')</th>' +
      '<th>Bearing</th><th></th></tr>' + rows.map(acPlace).join('') + '</table>' +
      (total > rows.length
        ? '<p class="tiny muted">and ' + (total - rows.length) + ' more.</p>'
        : '')
    : '<p class="tiny muted">None held within the radius.</p>';
  box.innerHTML =
    '<div class="grid cols-2" style="gap:1.2rem">' +
      '<div class="prog prog-park">' +
        '<div class="panel-title">Parks</div>' +
        table(parks, held.parks) + '</div>' +
      '<div class="prog prog-summit">' +
        '<div class="panel-title">Summits</div>' +
        table(summits, held.summits) + '</div>' +
    '</div>';
}

function acRules(d) {
  const box = document.getElementById('ac-rules');
  box.innerHTML = (d.programs || []).map(p =>
    '<div>' +
      '<div class="panel-title" style="margin:0">' + escapeHTML(p.name) + '</div>' +
      '<p class="small" style="margin:.4rem 0"><b>' + p.qualifies +
        ' QSOs.</b> ' + escapeHTML(p.qualifies_note) + '</p>' +
      '<ul class="facts tiny muted" style="padding-left:1rem;line-height:1.5">' +
        '<li><b>Where:</b> ' + escapeHTML(p.where) + '</li>' +
        '<li><b>Power:</b> ' + escapeHTML(p.power) + '</li>' +
        '<li><b>Repeaters:</b> ' + (p.repeaters ? 'count' : 'do not count') +
          '. Satellites ' + (p.satellites ? 'do' : 'do not') + '.</li>' +
        '<li><b>Spotting:</b> ' + escapeHTML(p.self_spot) + '</li>' +
        '<li><b>Again:</b> ' + escapeHTML(p.again) + '</li>' +
      '</ul>' +
      '<p class="tiny muted" style="margin:.3rem 0 0">' +
        escapeHTML(p.source) + ' &middot; read ' + escapeHTML(p.read) + '</p>' +
    '</div>').join('');
}

/* Whose land it is: what the regulations say, each with its citation, and
   the edition it was read from - so an operator relying on it can check it
   and can see how old this copy is. */
function acLand(d) {
  const box = document.getElementById('ac-land');
  const land = d.land || {};
  if (!box || !(land.rules || []).length) return;
  box.innerHTML = land.rules.map(r =>
    '<div style="margin:.5rem 0 .8rem">' +
      '<div class="small"><b>' + escapeHTML(r.who) + '</b></div>' +
      '<p class="tiny muted" style="margin:.2rem 0;max-width:80ch;line-height:1.5">' +
        escapeHTML(r.what) + '</p>' +
      '<div class="tiny mono muted">' + escapeHTML(r.cite) + '</div>' +
    '</div>').join('') +
    '<p class="tiny muted" style="margin:.6rem 0 0">' + escapeHTML(land.source) +
      ' &middot; read ' + escapeHTML(land.read) + '</p>';
}

/* Worst news first: the one that stops the trip is the one that changes what
   somebody packs, and there is no point burying it under three that are fine. */
const AC_RANK = {forbidden: 0, 'no credit': 1, counts: 2};

function acVerdicts() {
  const box = document.getElementById('ac-verdicts');
  if (!acData) return;
  const ticked = Array.from(
    document.querySelectorAll('#ac-gear input:checked')).map(el => el.value);
  if (!ticked.length) {
    box.innerHTML = '<p class="tiny muted">Tick what you would take.</p>';
    return;
  }
  box.innerHTML = (acData.programs || []).map(p => {
    const rows = ticked
      .filter(k => acData.gear[k])
      .map(k => ({key: k, v: acData.gear[k][p.key], note: acData.gear[k].note}))
      .sort((a, b) => (AC_RANK[a.v] ?? 3) - (AC_RANK[b.v] ?? 3));
    const tone = v => v === 'forbidden' ? 'var(--red)'
                    : v === 'no credit' ? 'var(--amber)' : 'var(--green)';
    return '<div style="margin-top:.7rem">' +
      '<b class="small">' + escapeHTML(p.name) + '</b>' +
      rows.map(r =>
        '<div class="small" style="border-left:2px solid ' + tone(r.v) +
          ';padding:.2rem .6rem;margin-top:.3rem">' +
          '<b style="color:' + tone(r.v) + '">' + escapeHTML(r.v) + '</b> &mdash; ' +
          escapeHTML(r.note) + '</div>').join('') +
      '</div>';
  }).join('');
}

/* The awards half. A callsign leaving this unit for somebody else's server is
   the operator's decision, so the panel says what it would send, to whom, and
   what comes back - and then waits. */
function acAwards() {
  const box = document.getElementById('ac-awards');
  if (!box) return;
  if (!window.CALLSIGN) {
    box.innerHTML = '<p class="small muted">No callsign on this unit, so there ' +
      'is nothing to look up.</p>';
    return;
  }
  if (window.POTA_ASKED !== true) {
    box.innerHTML =
      '<p class="small">ELMER can show what <b>' + escapeHTML(window.CALLSIGN) +
        '</b> has done in POTA. It would send that callsign to ' +
        '<span class="mono">api.pota.app</span> and keep what comes back: the ' +
        'awards and the counts. The name, the town and the avatar the endpoint ' +
        'also returns are thrown away, and nothing else about this unit is ' +
        'sent.</p>' +
      '<div class="row" style="gap:.5rem">' +
        '<button class="btn sm primary" data-pota="yes">Look it up</button>' +
        '<button class="btn sm ghost" data-pota="no">No thanks</button>' +
      '</div>';
    return;
  }
  box.innerHTML = '<p class="tiny muted">Asking POTA&hellip;</p>';
  api('/api/pota/' + encodeURIComponent(window.CALLSIGN)).then(d => {
    if (!d.ok && !d.found) {
      box.innerHTML = '<p class="small muted">' +
        escapeHTML(window.CALLSIGN) + ' has no POTA record, which is not a ' +
        'fault &mdash; most licensees have never chased a park.</p>';
      return;
    }
    if (!d.ok) {
      box.innerHTML = '<p class="small" style="color:var(--amber)">' +
        escapeHTML(d.error || 'POTA could not be reached') + '</p>';
      return;
    }
    const a = d.activator || {}, h = d.hunter || {};
    box.innerHTML =
      (d.stale ? '<p class="tiny" style="color:var(--amber)">Held from an ' +
        'earlier look &mdash; POTA could not be reached just now.</p>' : '') +
      '<div class="row" style="gap:1.4rem;flex-wrap:wrap">' +
        '<span>Activator <b>' + a.activations + '</b> activations, <b>' +
          a.parks + '</b> parks, <b>' + a.qsos + '</b> QSOs</span>' +
        '<span>Hunter <b>' + h.parks + '</b> parks, <b>' + h.qsos +
          '</b> QSOs</span>' +
      '</div>' +
      ((d.awards || []).length
        ? '<table class="data mt"><tr><th>Award</th><th>Granted</th></tr>' +
          d.awards.map(w => '<tr><td>' + escapeHTML(w.name) + '</td>' +
            '<td class="mono">' + escapeHTML(w.granted) + '</td></tr>').join('') +
          '</table>'
        : '<p class="tiny muted mt">No awards on the record yet.</p>');
  }).catch(() => {
    box.innerHTML = '<p class="small muted">POTA could not be reached.</p>';
  });
}

document.addEventListener('click', async e => {
  const said = e.target.closest('[data-pota]');
  if (said) {
    window.POTA_ASKED = said.dataset.pota === 'yes';
    await postJSON('/api/settings', {pota: window.POTA_ASKED}).catch(() => {});
    if (window.POTA_ASKED) acAwards();
    else document.getElementById('ac-awards').innerHTML =
      '<p class="small muted">Left alone. Nothing has been sent anywhere.</p>';
    return;
  }
  const sheet = e.target.closest('#ac-print');
  if (sheet) {
    /* Straight to the PDF, in the page. A full-screen browser has no
       downloads folder anybody can reach, so the shelf is where it goes and
       the shelf is inside ELMER - see prints.py. */
    const what = document.getElementById('ac-print-what').value;
    const say = document.getElementById('ac-fetch-say');
    const inner = document.getElementById('ac-inner').value;
    const outer = document.getElementById('ac-outer').value;
    /* Empty means here. Anything typed is resolved on the server, which
       already accepts a town, a grid square or coordinates and does the first
       two without touching the network. */
    const from = document.getElementById('ac-from').value.trim();
    sheet.disabled = true;
    const was = sheet.textContent;
    sheet.textContent = 'Printing…';
    try {
      const res = await fetch('/api/activations/print', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({want: what, inner: inner,
                              outer: outer, from: from})});
      const d = await res.json().catch(() => ({}));
      if (!res.ok) {
        say.innerHTML = '<span style="color:var(--amber)">' +
          escapeHTML(d.error || 'nothing to print yet') + '</span>';
        sheet.disabled = false; sheet.textContent = was;
        return;
      }
      location.href = d.view;
    } catch (err) {
      say.innerHTML = '<span style="color:var(--amber)">could not build the ' +
        'sheet &mdash; see data/elmer.log</span>';
      sheet.disabled = false; sheet.textContent = was;
    }
    return;
  }

  const go = e.target.closest('#ac-fetch');
  if (!go) return;
  const say = document.getElementById('ac-fetch-say');
  const from = ((document.getElementById('ac-from') || {}).value || '').trim();
  go.disabled = true;
  say.textContent = 'asking POTA and SOTA about ' + (from || 'here') + ' - this takes most of a minute…';
  try {
    const d = await postJSON('/api/activations/prepare', {from: from});
    say.textContent = d.ok
      ? d.area.parks + ' parks and ' + d.area.summits + ' summits held around ' + (d.area.label || from || 'here') + '.'
      : (d.error || 'could not fetch');
  } catch (err) {
    say.textContent = 'could not fetch just now.';
  }
  go.disabled = false;
  acLoad();
});

document.addEventListener('change', e => {
  if (e.target.closest('#ac-gear')) acVerdicts();
});

/* The fetch button says where it will fetch: here, or the place typed. */
function acFetchWords() {
  const go = document.getElementById('ac-fetch');
  const from = ((document.getElementById('ac-from') || {}).value || '').trim();
  if (go) go.textContent = from ? 'Fetch what is near ' + from : 'Fetch what is near';
}

async function acLoad() {
  const q = new URLSearchParams({
    inner: (document.getElementById('ac-inner') || {}).value || 0,
    outer: (document.getElementById('ac-outer') || {}).value || 50,
    from: ((document.getElementById('ac-from') || {}).value || '').trim()});
  try {
    acData = await api('/api/activations?' + q);
  } catch (e) { return; }
  acNear(acData);
  acRules(acData);
  acLand(acData);
  acVerdicts();
}

if (document.getElementById('ac-live')) { acLive(); setInterval(acLive, 2 * 60 * 1000); }

if (document.getElementById('ac-near')) {
  acLoad();
  acAwards();
  /* The band and the place it is around drive the list as they change -
     a moment after the typing stops, so a town is looked up once. */
  let acBandTimer = null;
  ['ac-inner', 'ac-outer', 'ac-from'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.addEventListener('input', () => { clearTimeout(acBandTimer); acBandTimer = setTimeout(acLoad, id === 'ac-from' ? 700 : 250); acFetchWords(); });
  });
  acFetchWords();
}


/* ---------------------------------------------------- one place, picked */
/* The program's own record of a park or a summit, read out: how many
   made it, on what, when, and who was last. Fetched while there is a signal
   and held on disk after, the same bargain as the lists. The spots inside it
   are ELMER's own, from data/landmarks.json, and each is a button that sets
   the "of" box on this page to it - so "mile 55" is one press, not a search. */
function acCard(r) {
  const box = document.getElementById('ac-pick-card');
  parkArrive(box, r.kind === 'summit');
  parkCard(r, box, {onSpot: name => {
    const from = document.getElementById('ac-from');
    if (!from) return;
    from.value = name;
    const hint = document.getElementById('ac-from-hint');
    if (hint) hint.textContent = 'the printed sheet is measured from ' + name;
    toast('Sheet from ' + name, 'Print nearest measures from there now');
  }});
  /* The two things somebody does next with a place they have looked up:
     put it in the day, or start working it. */
  const next = document.getElementById('ac-pick-next');
  if (next) {
    next.innerHTML = r.ref ? (typeof otAdd === 'function'
      ? '<button class="btn sm" id="ac-to-day">Add to the day out</button> ' : '') +
      '<a class="btn sm" href="/logbook?start=' + encodeURIComponent(r.ref) + '">Start an activation here</a>' : '';
    const add = document.getElementById('ac-to-day');
    if (add) add.onclick = () => otAdd(r.ref);
  }
}

async function acPickRef(ref) {
  const hint = document.getElementById('ac-pick-hint');
  hint.textContent = 'asking the program\u2026';
  document.getElementById('ac-pick-matches').hidden = true;
  try {
    acCard(await api('/api/reference?ref=' + encodeURIComponent(ref)));
    hint.textContent = '';
  } catch (e) {
    hint.textContent = 'could not look that up';
  }
}

async function acPick() {
  const text = document.getElementById('ac-pick').value.trim();
  if (!text) return;
  if (/^[A-Z0-9]{1,3}-\d{3,6}$/i.test(text) || /^[A-Z0-9]+\/[A-Z]{2}-\d{3}$/i.test(text)) {
    acPickRef(text.toUpperCase());
    return;
  }
  const hint = document.getElementById('ac-pick-hint');
  const list = document.getElementById('ac-pick-matches');
  let d;
  try { d = await api('/api/reference?q=' + encodeURIComponent(text)); } catch (e) { d = {matches: []}; }
  const m = d.matches || [];
  if (!m.length) {
    hint.textContent = 'nothing held by that name - a reference works anywhere, and "Fetch what is near" brings the state parks and summits in';
    list.hidden = true;
    return;
  }
  if (m.length === 1) { acPickRef(m[0].ref); return; }
  hint.textContent = m.length + ' held - pick one';
  list.hidden = false;
  list.innerHTML = m.map(r => '<button class="btn sm ghost ac-match" data-ref="' + escapeHTML(r.ref) + '">' +
    '<span class="mono ' + (r.kind === 'summit' ? 'ref-summit' : 'ref-park') + '">' + escapeHTML(r.ref) + '</span> ' +
    escapeHTML(r.name) + (r.activations ? ' <span class="tiny muted">' + r.activations + ' act.</span>' : '') + '</button>').join(' ');
  list.querySelectorAll('.ac-match').forEach(b => b.addEventListener('click', () => acPickRef(b.dataset.ref)));
}

document.getElementById('ac-pick-go').addEventListener('click', acPick);
document.getElementById('ac-pick').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); acPick(); } });
document.addEventListener('click', e => {
  const a = e.target.closest('.ac-ref');
  if (!a) return;
  document.getElementById('ac-pick').value = a.dataset.ref;
  acPickRef(a.dataset.ref);
});



/* State parks held whole, for finding a park by its name: the ones held,
   each with a way to let it go, and one more to hold. The QTH's own state is
   offered first. Holding is one request to POTA and a press, never a load. */
async function acStates(d) {
  if (!d) {
    try { d = await api('/api/references/states'); } catch (e) { return; }
  }
  const box = document.getElementById('ac-states-held');
  const pick = document.getElementById('ac-state-pick');
  if (!box || !pick) return;
  box.innerHTML = (d.held || []).length
    ? d.held.map(s => '<span class="pill">' + escapeHTML(s.name) + ' &middot; ' + s.parks +
        ' <button class="btn sm ghost" data-state-drop="' + escapeHTML(s.code) + '" title="let this list go">&times;</button></span>').join('')
    : '<span class="tiny muted">none held</span>';
  const held = new Set((d.held || []).map(s => s.code));
  const choices = (d.regions || []).filter(([code]) => !held.has(code));
  if (d.suggest && !held.has(d.suggest)) {
    const i = choices.findIndex(([code]) => code === d.suggest);
    if (i > 0) choices.unshift(choices.splice(i, 1)[0]);
  }
  pick.innerHTML = choices.map(([code, name]) => '<option value="' + escapeHTML(code) + '">' + escapeHTML(name) + '</option>').join('');
}

document.addEventListener('click', async e => {
  const drop = e.target.closest('[data-state-drop]');
  const hold = e.target.closest('#ac-state-hold');
  if (!drop && !hold) return;
  const say = document.getElementById('ac-state-say');
  const code = drop ? drop.dataset.stateDrop : (document.getElementById('ac-state-pick') || {}).value;
  if (!code) return;
  if (hold) { hold.disabled = true; say.textContent = 'asking POTA for ' + code + '…'; }
  try {
    const d = await postJSON('/api/references/state', {code: code, drop: !!drop});
    say.textContent = drop ? '' : (d.ok ? d.parks + ' parks held for ' + code + '.' : (d.error || 'could not hold that list'));
    await acStates();
  } catch (err) {
    say.textContent = 'could not reach POTA just now.';
  }
  if (hold) hold.disabled = false;
});

acStates();
