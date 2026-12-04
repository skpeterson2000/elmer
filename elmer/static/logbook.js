/* The station log: a contact at a time, whatever it was for - at home with
   nothing started, in a session away with no program, or in an activation,
   counted the way its program counts.

   Everything here is the signed-in account's own, from /api/logbook, which
   fetches nothing: park names are the held lists', and a park-to-park is
   filled in from the last POTA sample the unit took. So the page works the
   same at the park with no signal as at home.

   The form keeps the band, the frequency and the mode between contacts,
   because an activator calls CQ on one frequency for an hour and should
   type the other station's call and nothing else. */

let lbState = null;
let lbView = null;            // the activation being looked at, when it is not the open one
let lbEditing = null;         // the contact being corrected
let lbCheckTimer = null;

const LB_KEEP = 'elmer.logbook.form';
/* A park or a summit handed over by the Parks and summits page ("Start the
   activation here"): it fills the start form, or offers to end the one
   that is open. */
const LB_START = (new URLSearchParams(location.search).get('start') || '').toUpperCase();

/* The program the start form offers first: the one last started in this
   browser, and None - just operating - until one has been. */
const LB_PROGRAM = 'elmer.logbook.program';

function lbProgram(p) { return p === 'none' ? 'Operating' : p === 'sota' ? 'SOTA' : 'POTA'; }

/* A session with no program, named by its label or by where it is not. */
function lbSessionName(a) { return a.note ? escapeHTML(a.note) : 'away from home'; }

function lbRefsHTML(refs, names) {
  return (refs || []).map(r => {
    const summit = r.indexOf('/') >= 0;
    const name = (names || {})[r];
    return '<span class="mono ' + (summit ? 'ref-summit' : 'ref-park') + '" style="color:var(' +
      (summit ? '--blue' : '--green') + ')">' + escapeHTML(r) + '</span>' +
      (name ? ' <span class="small">' + escapeHTML(name) + '</span>' : '');
  }).join(' &middot; ');
}

function lbTime(stamp) { return stamp ? stamp.slice(11, 16) : ''; }

/* The UTC day's end in the operator's own clock: in the Americas it is the
   early evening, which is the thing nobody remembers at the park. */
function lbLocal(stamp) {
  const d = new Date(stamp);
  return isNaN(d) ? '' : d.toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});
}

async function lbLoad() {
  const url = '/api/logbook' + (lbView ? '?activation=' + lbView : '');
  lbState = await api(url);
  lbRender();
}

function lbRender() {
  lbRenderAct();
  lbRenderEntry();
  lbRenderList();
  lbRenderWorked();
  lbRenderPast();
  lbRenderWsjtx();
}

function lbRenderTally(t, open) {
  if (!t) return '';
  if (t.program === 'none') {
    // Nothing asked for: the contacts, by UTC day, as a fact.
    const ds = t.days.length ? t.days : [{day: t.clock.day, contacts: 0, p2p: 0}];
    return '<div class="lb-days mt" style="margin-top:.8rem">' + ds.map(d =>
      '<div><div class="lb-count made" style="color:var(--text)">' + d.contacts + '<small> contact' +
      (d.contacts === 1 ? '' : 's') + '</small></div><div class="tiny muted mono">' + escapeHTML(d.day) + ' UTC' +
      (d.p2p ? ' &middot; ' + d.p2p + ' with a park or summit' : '') + '</div></div>').join('') + '</div>' +
      '<p class="small muted" style="margin:.6rem 0 0;max-width:80ch">No program, so nothing is counted toward ' +
      'anything: the contacts carry the call and grid above, and that is all.</p>';
  }
  const days = t.days.length ? t.days : [{day: t.clock.day, counted: 0, contacts: 0, dupes: 0, p2p: 0, needs: t.needs}];
  const asks = t.program === 'sota'
    ? 'SOTA asks for ' + t.needs + ' different stations for the summit\'s points; one contact makes it an activation.'
    : 'POTA asks for ' + t.needs + ' contacts in one UTC day.';
  let html = '<div class="lb-days mt" style="margin-top:.8rem">' + days.map(d =>
    '<div><div class="lb-count' + (d.counted >= d.needs ? ' made' : '') + '">' + d.counted +
    '<small> of ' + d.needs + '</small></div>' +
    '<div class="tiny muted mono">' + escapeHTML(d.day) + ' UTC' +
    (d.dupes ? ' &middot; ' + d.dupes + ' duplicate' + (d.dupes === 1 ? '' : 's') + ', not counted' : '') +
    (d.p2p ? ' &middot; ' + d.p2p + ' ' + (t.program === 'sota' ? 'summit-to-summit or park' : 'park-to-park') : '') +
    '</div></div>').join('') + '</div>';
  html += '<p class="small muted" style="margin:.6rem 0 0;max-width:80ch">' + asks;
  if (days.length > 1) {
    html += ' These contacts fall in ' + days.length + ' UTC days, and each day is counted on its own.';
  }
  html += '</p>';
  if (open) {
    const c = t.clock;
    const ends = lbLocal(c.ends);
    if (c.closing) {
      html += '<p class="small" style="margin:.4rem 0 0;color:var(--amber)">The UTC day ends in ' + c.minutes_left +
        ' minute' + (c.minutes_left === 1 ? '' : 's') + (ends ? ', at ' + ends + ' your time' : '') +
        '. Contacts after that count toward ' + escapeHTML(lbNextDay(c.day)) + '.</p>';
    } else if (ends) {
      html += '<p class="tiny muted" style="margin:.3rem 0 0">This UTC day ends at ' + ends + ' your time.</p>';
    }
  }
  return html;
}

function lbNextDay(day) {
  const d = new Date(day + 'T00:00:00Z');
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

function lbExports(a) {
  if (!a || !a.contacts && !(lbState.contacts || []).length) return '';
  const base = '/api/logbook/export/' + a.id;
  if (a.program === 'none') return '<a class="btn sm" href="' + base + '">ADIF</a>';
  if (a.program === 'sota') {
    /* The SOTA database takes each UTC day as a file of its own. */
    const days = ((a.tally || lbState.tally || {}).days || []).map(d => d.day);
    const one = days.length < 2;
    return (one ? [days[0] || ''] : days).map(day => {
      const q = day ? '?day=' + day : '';
      return '<a class="btn sm" href="' + base + q + '">SOTA CSV' + (one ? '' : ' ' + escapeHTML(day.slice(5))) + '</a> ' +
        '<a class="btn sm" href="' + base + (q ? q + '&' : '?') + 'format=adi">ADIF' + (one ? '' : ' ' + escapeHTML(day.slice(5))) + '</a>';
    }).join(' ');
  }
  return a.refs.map(r => '<a class="btn sm" href="' + base + '?ref=' + encodeURIComponent(r) + '">ADIF for ' +
    escapeHTML(r) + '</a>').join(' ');
}

function lbRenderAct() {
  const box = document.getElementById('lb-act');
  const s = lbState, a = s.activation;
  if (a) {
    const open = !a.ended;
    box.innerHTML =
      '<div class="spread"><div class="panel-title" style="margin:0">' +
      (a.program === 'none' ? (open ? 'Operating' : 'A session, ended') + ' &middot; ' + lbSessionName(a)
                            : (open ? 'Activating' : 'An activation, ended') + ' &middot; ' + lbProgram(a.program)) + '</div>' +
      '<span class="tiny muted mono">' + escapeHTML(a.my_call) + (a.my_grid ? ' &middot; ' + escapeHTML(a.my_grid) : '') +
      ' &middot; from ' + escapeHTML(a.started.slice(0, 10)) + ' ' + lbTime(a.started) + ' UTC' +
      (a.ended ? ' to ' + lbTime(a.ended) : '') + '</span></div>' +
      '<div style="margin-top:.5rem;font-size:1.05rem">' + lbRefsHTML(a.refs, s.names) + '</div>' +
      lbRenderTally(s.tally, open) +
      '<div class="row mt" style="margin-top:.8rem">' +
      (open ? '<button class="btn sm" id="lb-finish">End this ' + (a.program === 'none' ? 'session' : 'activation') + '</button>'
            : '<button class="btn sm" id="lb-resume">Carry on with it</button>' +
              ' <button class="btn sm ghost" id="lb-back">Back to the log</button>') +
      ' ' + lbExports(Object.assign({}, a, {contacts: s.contacts.length})) + '</div>' +
      (open && a.program !== 'none' ? lbFieldExtras(a, s) : '');
    lbWireSpot();
    const fin = document.getElementById('lb-finish');
    if (fin) fin.onclick = async () => { lbState = await api('/api/logbook/finish', {method: 'POST', body: '{}'}); lbRender(); };
    const res = document.getElementById('lb-resume');
    if (res) res.onclick = async () => {
      lbState = await api('/api/logbook/resume', {method: 'POST', body: JSON.stringify({id: a.id})});
      lbView = null; lbRender();
    };
    const back = document.getElementById('lb-back');
    if (back) back.onclick = () => { lbView = null; lbLoad(); };
    if (open && LB_START && !a.refs.includes(LB_START) && !lbView) {
      const note = document.createElement('p');
      note.className = 'small';
      note.style.cssText = 'margin:.7rem 0 0';
      note.innerHTML = 'You came here to start <span class="mono">' + escapeHTML(LB_START) + '</span>, and this ' +
        'activation is still open. <button class="btn sm" id="lb-switch">End this one and start ' +
        escapeHTML(LB_START) + '</button>';
      box.appendChild(note);
      document.getElementById('lb-switch').onclick = async () => {
        lbState = await api('/api/logbook/finish', {method: 'POST', body: '{}'});
        lbRender();
      };
    }
    return;
  }
  const d = s.defaults || {};
  box.innerHTML =
    '<div class="panel-title">Operating</div>' +
    '<p class="small muted" style="margin:.3rem 0 .7rem;max-width:80ch" id="lb-start-say"></p>' +
    '<div class="row" style="align-items:flex-end;gap:.8rem">' +
    '<div class="field" style="margin:0"><label for="lb-prog">Program</label><select id="lb-prog">' +
    '<option value="none">None - just operating</option><option value="pota">POTA</option>' +
    '<option value="sota">SOTA</option></select></div>' +
    '<div class="field" style="margin:0;min-width:14rem;flex:1" id="lb-refs-field"><label for="lb-refs">Park or summit</label>' +
    '<input id="lb-refs" spellcheck="false" placeholder="US-1234, or a name"></div>' +
    '<div class="field" style="margin:0;min-width:14rem;flex:1" id="lb-label-field"><label for="lb-label">What or where ' +
    '<span class="muted">(if you like)</span></label>' +
    '<input id="lb-label" maxlength="60" placeholder="Field Day, the jeep at Lake Itasca"></div>' +
    '<div class="field" style="margin:0"><label for="lb-mycall">Signing as</label>' +
    '<input id="lb-mycall" spellcheck="false" style="width:9rem;text-transform:uppercase" value="' +
    escapeHTML(d.my_call || '') + '"></div>' +
    '<div class="field" style="margin:0"><label for="lb-mygrid">Grid</label>' +
    '<input id="lb-mygrid" spellcheck="false" style="width:6.5rem" value="' + escapeHTML(d.my_grid || '') + '"></div>' +
    '<button class="btn primary" id="lb-start">Start</button></div>' +
    '<div id="lb-ref-matches" class="row" style="margin-top:.5rem;gap:.4rem"></div>' +
    '<p class="tiny muted" style="margin:.4rem 0 0">The grid is where the station is now' +
    (d.where ? ' (' + escapeHTML(d.where) + ')' : '') + '; correct it if you are setting this up at home.</p>';
  const prog = document.getElementById('lb-prog');
  let last = '';
  try { last = localStorage.getItem(LB_PROGRAM) || ''; } catch (e) { last = ''; }
  prog.value = ['none', 'pota', 'sota'].includes(last) ? last : 'none';
  const refs = document.getElementById('lb-refs');
  if (LB_START && !refs.value) {
    refs.value = LB_START;
    prog.value = LB_START.indexOf('/') >= 0 ? 'sota' : 'pota';
  }
  prog.onchange = lbStartShape;
  lbStartShape();
  let t = null;
  refs.oninput = () => { clearTimeout(t); t = setTimeout(lbRefSearch, 300); };
  document.getElementById('lb-start').onclick = lbStart;
}

/* The start form for the program picked: a park or a summit to name for
   an activation; for none, a label if wanted, and words saying that at
   home there is nothing to start at all. */
function lbStartShape() {
  const none = document.getElementById('lb-prog').value === 'none';
  document.getElementById('lb-refs-field').hidden = none;
  document.getElementById('lb-label-field').hidden = !none;
  document.getElementById('lb-ref-matches').innerHTML = '';
  document.getElementById('lb-start').textContent = none ? 'Start a session' : 'Start the activation';
  document.getElementById('lb-start-say').textContent = none
    ? 'At home there is nothing to start: log your contacts below. Away from home - a Field Day site, the car, ' +
      'a cabin - start a session, and its contacts carry the call and grid you sign with there. Nothing is counted ' +
      'toward a program.'
    : 'An activation counts its contacts the way ' + lbProgram(document.getElementById('lb-prog').value) +
      ' will and writes the file it takes. Name the park, or both parks of a two-fer, or the summit.';
}

async function lbRefSearch() {
  const box = document.getElementById('lb-ref-matches');
  const input = document.getElementById('lb-refs');
  if (!box || !input) return;
  const words = input.value.split(',');
  const last = words[words.length - 1].trim();
  if (last.length < 3 || /^[A-Z0-9]{1,4}-\d{4,5}$/i.test(last) || /^[A-Z0-9]{1,4}\/[A-Z]{2}-\d{3}$/i.test(last)) {
    box.innerHTML = '';
    return;
  }
  let d;
  try { d = await api('/api/reference?q=' + encodeURIComponent(last)); } catch (e) { return; }
  box.innerHTML = (d.matches || []).slice(0, 8).map(m =>
    '<button class="btn sm" data-ref="' + escapeHTML(m.ref) + '" data-kind="' + escapeHTML(m.kind || '') + '">' +
    '<span class="mono">' + escapeHTML(m.ref) + '</span> ' + escapeHTML(m.name || '') + '</button>').join('');
  box.querySelectorAll('button').forEach(b => b.onclick = () => {
    words[words.length - 1] = ' ' + b.dataset.ref;
    input.value = words.join(',').replace(/^ /, '');
    if (b.dataset.kind === 'summit') document.getElementById('lb-prog').value = 'sota';
    box.innerHTML = '';
    input.focus();
  });
}

async function lbStart() {
  const program = document.getElementById('lb-prog').value;
  const body = {
    program: program,
    refs: program === 'none' ? '' : document.getElementById('lb-refs').value,
    note: program === 'none' ? document.getElementById('lb-label').value : '',
    my_call: document.getElementById('lb-mycall').value,
    my_grid: document.getElementById('lb-mygrid').value,
  };
  try {
    lbState = await api('/api/logbook/start', {method: 'POST', body: JSON.stringify(body)});
  } catch (e) { return; }
  try { localStorage.setItem(LB_PROGRAM, program); } catch (e) { /* a private window keeps nothing */ }
  lbView = null;
  lbRender();
  document.getElementById('lb-call').focus();
}

/* What only an open activation in the field has: a spot for a park, and
   for a summit where the GPS puts you against the top. */
function lbFieldExtras(a, s) {
  if (a.program === 'sota') {
    const z = s.zone;
    let words = '';
    if (z && z.far) {
      words = 'The position this unit has is ' + z.km + ' km from the summit, so its height says nothing about the zone yet.';
    } else if (z) {
      words = 'The ' + (z.source === 'phone' ? 'phone\'s' : 'GPS') + ' height puts you ' +
        (z.below_m > 0 ? z.below_m + ' m below' : Math.abs(z.below_m) + ' m above') + ' the summit\'s ' + z.summit_m +
        ' m, ' + Math.round(z.km * 1000) + ' m from its point. The activation zone is typically within ' + z.zone_m +
        ' vertical meters of the top, and the Association sets it. A GPS height is good to ten or twenty meters at best, ' +
        'so the ground under your feet is the better judge.';
    } else {
      words = 'With a GPS fix that has a height in it, this says how far below the top you are.';
    }
    return '<p class="small" style="margin:.8rem 0 0;max-width:80ch">' + words + '</p>' +
      '<p class="tiny muted" style="margin:.3rem 0 0;max-width:80ch">SOTA\'s spotting service is not open to new programs, ' +
      'so ELMER does not post there. Spot yourself at <a href="https://sotawatch.sota.org.uk/" target="_blank" ' +
      'rel="noopener">SOTAwatch</a>, signed in as yourself.</p>';
  }
  return '<div style="margin-top:.9rem;border-top:1px solid var(--line);padding-top:.7rem">' +
    '<div class="row" style="gap:.5rem;align-items:flex-end">' +
    '<div class="field" style="margin:0"><label for="lb-spot-khz">Spot me on kHz</label>' +
    '<input id="lb-spot-khz" style="width:7rem" inputmode="decimal"></div>' +
    '<div class="field" style="margin:0"><label for="lb-spot-mode">Mode</label>' +
    '<input id="lb-spot-mode" style="width:5rem;text-transform:uppercase"></div>' +
    '<div class="field" style="margin:0;flex:1;min-width:10rem"><label for="lb-spot-note">Comment</label>' +
    '<input id="lb-spot-note" maxlength="80" placeholder="QRV, 5 W to an EFHW"></div>' +
    '<button class="btn sm" id="lb-spot-look">Spot me on POTA</button></div>' +
    '<div id="lb-spot-say" class="small" style="margin-top:.4rem"></div></div>';
}

function lbWireSpot() {
  const look = document.getElementById('lb-spot-look');
  if (!look) return;
  const khz = document.getElementById('lb-spot-khz'), mode = document.getElementById('lb-spot-mode');
  /* Where you are calling: the form's frequency, or the last contact's. */
  const last = (lbState.contacts || []).find(r => r.freq_khz);
  khz.value = document.getElementById('lb-freq').value || (last ? last.freq_khz : '');
  mode.value = document.getElementById('lb-freq').value ? document.getElementById('lb-mode').value
    : (last ? last.mode : document.getElementById('lb-mode').value);
  const say = document.getElementById('lb-spot-say');
  const body = send => JSON.stringify({freq_khz: khz.value, mode: mode.value.toUpperCase(),
                                       comment: document.getElementById('lb-spot-note').value, send: send});
  look.onclick = async () => {
    let d;
    try { d = await api('/api/logbook/spot', {method: 'POST', body: body(false)}); } catch (e) { return; }
    const sp = d.spot;
    /* Everything that will leave the unit, before it does. */
    say.innerHTML = 'This goes to POTA\'s spot list, at ' + escapeHTML(d.to) + ': <span class="mono">' +
      escapeHTML(sp.activator) + ' at ' + escapeHTML(sp.reference) + ' on ' + escapeHTML(sp.frequency) + ' kHz ' +
      escapeHTML(sp.mode) + '</span>' + (sp.comments ? ', "' + escapeHTML(sp.comments) + '"' : '') +
      ', spotted by ' + escapeHTML(sp.spotter) + ', from ELMER. Nothing else goes with it. ' +
      '<button class="btn sm primary" id="lb-spot-send">Send it</button> ' +
      '<button class="btn sm ghost" id="lb-spot-no">Not now</button>';
    document.getElementById('lb-spot-no').onclick = () => { say.innerHTML = ''; };
    document.getElementById('lb-spot-send').onclick = async () => {
      say.textContent = 'sending\u2026';
      let r;
      try { r = await api('/api/logbook/spot', {method: 'POST', body: body(true)}); } catch (e) { say.textContent = ''; return; }
      say.innerHTML = r.sent ? '<span style="color:var(--green)">Spotted at ' + lbTime(new Date().toISOString()) +
        ' UTC.</span>' : '<span style="color:var(--amber)">' + escapeHTML(r.message) + '</span>';
    };
  };
}

function lbRenderEntry() {
  const a = lbState.activation;
  const panel = document.getElementById('lb-entry');
  const looking = a && a.ended;
  panel.hidden = looking && !lbEditing;
  const title = document.getElementById('lb-entry-title');
  title.textContent = lbEditing ? 'Correct a contact'
    : !a ? 'Log a contact'
    : a.program === 'none' ? 'Log a contact' + (a.note ? ' - ' + a.note : ', away from home')
    : 'Log a contact at ' + a.refs.join(', ');
  document.getElementById('lb-log').textContent = lbEditing ? 'Save the correction' : 'Log it';
  document.getElementById('lb-cancel-edit').hidden = !lbEditing;
}

function lbRenderList() {
  const s = lbState, a = s.activation;
  const rows = s.contacts || [];
  document.getElementById('lb-list-title').textContent = !a ? 'Your log'
    : a.program === 'none' ? 'Contacts in this session' : 'Contacts in this activation';
  // Your log is the contacts made outside a session or an activation; those
  // are kept with theirs, listed below.
  document.getElementById('lb-list-note').textContent = rows.length
    ? rows.length + ' contact' + (rows.length === 1 ? '' : 's') + ', newest first' +
      (!a && (lbState.activations || []).length ? '; a session\'s or an activation\'s are with it, below' : '') : '';
  const box = document.getElementById('lb-list');
  if (!rows.length) {
    box.innerHTML = '<p class="small muted" style="margin:0">None yet.</p>';
    return;
  }
  box.innerHTML = '<table class="data"><thead><tr><th>UTC</th><th>Call</th><th>Band</th><th>Mode</th>' +
    '<th>Sent</th><th>Rcvd</th><th>Their ref</th><th>Note</th><th></th></tr></thead><tbody>' +
    rows.map(r => '<tr' + (r.dupe ? ' class="lb-dupe" title="a duplicate: logged, and not counted again"' : '') + '>' +
      '<td class="mono">' + escapeHTML(r.utc.slice(5, 10)) + ' ' + lbTime(r.utc) + '</td>' +
      '<td class="mono"><b>' + escapeHTML(r.call) + '</b></td>' +
      '<td class="mono">' + escapeHTML(r.band) + (r.freq_khz ? ' <span class="tiny muted">' + r.freq_khz + '</span>' : '') + '</td>' +
      '<td class="mono">' + escapeHTML(r.mode) + (r.source === 'wsjtx' ? ' <span class="tiny muted">WSJT-X</span>' : '') + '</td>' +
      '<td class="mono">' + escapeHTML(r.rst_sent) + '</td><td class="mono">' + escapeHTML(r.rst_rcvd) + '</td>' +
      '<td class="mono">' + escapeHTML((r.their_refs || []).join(', ')) + '</td>' +
      '<td class="small">' + escapeHTML([r.name, r.their_state, r.note].filter(Boolean).join(' · ')) + '</td>' +
      '<td class="lb-keep" style="white-space:nowrap"><button class="btn sm ghost" data-edit="' + r.id + '">Correct</button> ' +
      '<button class="btn sm ghost" data-del="' + r.id + '" title="delete this contact">&times;</button></td></tr>').join('') +
    '</tbody></table>';
  box.querySelectorAll('[data-edit]').forEach(b => b.onclick = () => lbEdit(+b.dataset.edit));
  box.querySelectorAll('[data-del]').forEach(b => b.onclick = async () => {
    const row = rows.find(r => r.id === +b.dataset.del);
    if (!row || !confirm('Delete the contact with ' + row.call + ' at ' + lbTime(row.utc) + ' UTC?')) return;
    lbState = await api('/api/logbook/qso/' + row.id + '/delete', {method: 'POST', body: '{}'});
    lbRender();
  });
}

/* What the log has worked, from every contact in it: worked, not
   confirmed, and no goal set - the fifty states are shown because that is
   how a state is looked for, not as a count to go. */
const LB_STATES = ['AL', 'AK', 'AZ', 'AR', 'CA', 'CO', 'CT', 'DE', 'FL', 'GA', 'HI', 'ID', 'IL', 'IN', 'IA', 'KS',
  'KY', 'LA', 'ME', 'MD', 'MA', 'MI', 'MN', 'MS', 'MO', 'MT', 'NE', 'NV', 'NH', 'NJ', 'NM', 'NY', 'NC', 'ND', 'OH',
  'OK', 'OR', 'PA', 'RI', 'SC', 'SD', 'TN', 'TX', 'UT', 'VT', 'VA', 'WA', 'WV', 'WI', 'WY'];

function lbRenderWorked() {
  const w = lbState.worked;
  const box = document.getElementById('lb-worked');
  if (!box) return;
  if (!w || !w.contacts) {
    box.innerHTML = '<p class="small muted" style="margin:0">Once there are contacts in the log, what they have ' +
      'worked is here: stations, states, grid squares, parks and summits.</p>';
    return;
  }
  const one = (n, word, words) => '<div><div class="n">' + n + '</div><div class="tiny muted">' + (n === 1 ? word : words) + '</div></div>';
  const list = (items, max) => items.length > max
    ? escapeHTML(items.slice(0, max).join(' ')) + ' <span class="muted">and ' + (items.length - max) + ' more</span>'
    : escapeHTML(items.join(' '));
  const lit = new Set(w.states);
  box.innerHTML =
    '<div class="lb-worked">' + one(w.stations.length, 'station', 'stations') +
    one(w.states.length, 'state of ' + w.states_of, 'states of ' + w.states_of) +
    one(w.grids.length, 'grid square', 'grid squares') + one(w.parks.length, 'park', 'parks') +
    one(w.summits.length, 'summit', 'summits') + '</div>' +
    '<div class="lb-states" aria-label="The states worked">' + LB_STATES.map(st =>
      '<span' + (lit.has(st) ? ' class="on"' : '') + '>' + st + '</span>').join('') + '</div>' +
    (w.grids.length ? '<p class="small" style="margin:.6rem 0 0"><span class="muted">Grid squares:</span> <span class="mono">' +
      list(w.grids, 60) + '</span></p>' : '') +
    (w.parks.length ? '<p class="small" style="margin:.3rem 0 0"><span class="muted">Parks:</span> <span class="mono">' +
      list(w.parks, 40) + '</span></p>' : '') +
    (w.summits.length ? '<p class="small" style="margin:.3rem 0 0"><span class="muted">Summits:</span> <span class="mono">' +
      list(w.summits, 40) + '</span></p>' : '') +
    '<p class="tiny muted" style="margin:.6rem 0 0;max-width:80ch">From the ' + w.contacts + ' contact' +
    (w.contacts === 1 ? '' : 's') + ' in this log: worked, not confirmed. A confirmation is the other ' +
    'station\'s, and Logbook of the World\'s. A state counts when it is typed in the State box, and a grid ' +
    'square when it is in Their grid or came from WSJT-X.</p>';
}

function lbRenderPast() {
  const box = document.getElementById('lb-past');
  const acts = lbState.activations || [];
  const home = '<p class="small" style="margin:.2rem 0 .6rem">' +
    (lbState.home_count ? lbState.home_count + ' contact' + (lbState.home_count === 1 ? '' : 's') +
      ' outside a session or an activation. ' : '') +
    (lbView || (lbState.activation && lbState.activation.ended) ? '<a href="#" id="lb-home">Back to the log</a>' : '') + '</p>';
  if (!acts.length) {
    box.innerHTML = home + '<p class="small muted" style="margin:0">None yet. One starts at the top of the page, ' +
      'when you are away from home or at a park or a summit.</p>';
  } else {
    box.innerHTML = home + '<table class="data"><thead><tr><th>Started</th><th>Where</th><th>Contacts</th>' +
      '<th>Counted</th><th></th></tr></thead><tbody>' + acts.map(a => {
        const best = a.tally.days.reduce((m, d) => Math.max(m, d.counted), 0);
        return '<tr><td class="mono">' + escapeHTML(a.started.slice(0, 10)) + ' ' + lbTime(a.started) + '</td>' +
          '<td>' + lbProgram(a.program) + ' ' + (a.program === 'none' ? lbSessionName(a) : lbRefsHTML(a.refs, a.names)) +
          (a.ended ? '' : ' <span class="pill info">open</span>') + '</td>' +
          '<td class="mono">' + a.contacts + '</td>' +
          // A session counts nothing toward anything, so there is nothing to say here.
          '<td class="mono">' + (a.program === 'none' ? '<span class="muted">-</span>'
            : (a.tally.made ? '<span class="pill good">' + best + ' of ' + a.tally.needs + '</span>'
                            : best + ' of ' + a.tally.needs) +
              (a.tally.days.length > 1 ? ' <span class="tiny muted">best of ' + a.tally.days.length + ' UTC days</span>' : '')) + '</td>' +
          '<td style="white-space:nowrap"><button class="btn sm" data-open="' + a.id + '">Open</button> ' +
          (a.contacts ? lbExports(a) + ' ' : '') +
          '<button class="btn sm ghost" data-drop="' + a.id + '" title="delete this activation and its contacts">&times;</button></td></tr>';
      }).join('') + '</tbody></table>';
  }
  const back = document.getElementById('lb-home');
  if (back) back.onclick = e => { e.preventDefault(); lbView = null; lbLoad(); };
  box.querySelectorAll('[data-open]').forEach(b => b.onclick = () => {
    lbView = +b.dataset.open; lbEditing = null; lbLoad(); window.scrollTo(0, 0);
  });
  box.querySelectorAll('[data-drop]').forEach(b => b.onclick = async () => {
    const a = acts.find(x => x.id === +b.dataset.drop);
    if (!a || !confirm('Delete ' + (a.program === 'none' ? 'the session ' + (a.note || 'away from home')
                                                          : 'the activation at ' + a.refs.join(', ')) +
                       ' and its ' + a.contacts + ' contact' +
                       (a.contacts === 1 ? '' : 's') + '? Export it first if you have not uploaded it.')) return;
    lbState = await api('/api/logbook/activation/' + a.id + '/delete', {method: 'POST', body: '{}'});
    if (lbView === a.id) lbView = null;
    lbLoad();
  });
}

function lbRenderWsjtx() {
  const w = lbState.wsjtx, box = document.getElementById('lb-wsjtx');
  let words;
  if (!w.listening) {
    words = 'ELMER is not listening for WSJT-X just now. The listener is set on the Band Plan, under Spots.';
  } else {
    words = 'Listening on ' + escapeHTML(w.where) + (w.dial && w.dial.length
      ? ', where WSJT-X is on ' + w.dial.map(d => d.mhz + ' MHz ' + escapeHTML(d.mode)).join(', ') : '') + '.';
  }
  let after = '';
  if (w.mine && w.last_logged) {
    after = ' The last to arrive: ' + escapeHTML(w.last_logged.call) + ' on ' + escapeHTML(w.last_logged.band) +
      ' ' + escapeHTML(w.last_logged.mode) + ' at ' + lbTime(w.last_logged.utc) + ' UTC.';
  } else if (!w.mine && !w.someone && w.logged_nowhere) {
    after = ' WSJT-X has logged ' + w.logged_nowhere + ' contact' + (w.logged_nowhere === 1 ? '' : 's') +
      ' since ELMER started that went to no log here, because no account has asked for them.';
  }
  box.innerHTML = '<label class="small" style="display:flex;gap:.5rem;align-items:center;margin:.3rem 0">' +
    '<input type="checkbox" id="lb-wsjtx-on"' + (w.mine ? ' checked' : '') + '> ' +
    'Contacts I log in WSJT-X or JTDX come to this log</label>' +
    '<p class="tiny muted" style="margin:.2rem 0 0;max-width:80ch">' + words + after +
    (w.someone ? ' Another account on this unit is taking them now; ticking this takes them for yours instead.' : '') +
    ' One account at a time, because a contact belongs in one log. It goes to the open session or activation, ' +
    'or to your log when none is open.</p>';
  document.getElementById('lb-wsjtx-on').onchange = async e => {
    lbState = await api('/api/logbook/wsjtx', {method: 'POST', body: JSON.stringify({on: e.target.checked})});
    lbRender();
  };
}

/* The form ------------------------------------------------------------- */

function lbForm() {
  const f = document.getElementById('lb-form');
  const out = {};
  for (const el of f.querySelectorAll('input, select')) out[el.name] = el.value.trim();
  out.call = out.call.toUpperCase();
  if (!out.time) { delete out.time; if (!out.date) delete out.date; }
  return out;
}

function lbKeep() {
  try {
    localStorage.setItem(LB_KEEP, JSON.stringify({
      band: document.getElementById('lb-band').value, mode: document.getElementById('lb-mode').value,
      freq: document.getElementById('lb-freq').value}));
  } catch (e) { /* a private window keeps nothing; the form still works */ }
}

function lbRestore() {
  let kept = {};
  try { kept = JSON.parse(localStorage.getItem(LB_KEEP) || '{}') || {}; } catch (e) { kept = {}; }
  if (kept.band) document.getElementById('lb-band').value = kept.band;
  else document.getElementById('lb-band').value = '20m';
  if (kept.mode) document.getElementById('lb-mode').value = kept.mode;
  if (kept.freq) document.getElementById('lb-freq').value = kept.freq;
  lbDefaultReports(true);
}

function lbDefaultReports(force) {
  const mode = document.getElementById('lb-mode').value;
  const rst = (window.LB_RST || {})[mode] || '';
  for (const id of ['lb-sent', 'lb-rcvd']) {
    const el = document.getElementById(id);
    if (force || !el.dataset.typed) { el.value = rst; el.dataset.typed = ''; }
  }
}

function lbClearCall() {
  for (const id of ['lb-call', 'lb-their', 'lb-state', 'lb-grid', 'lb-name', 'lb-note', 'lb-time', 'lb-date']) {
    document.getElementById(id).value = '';
  }
  document.getElementById('lb-check').textContent = '';
  lbDefaultReports(true);
}

async function lbSubmit(e) {
  e.preventDefault();
  const say = document.getElementById('lb-say');
  const body = lbForm();
  if (!body.call) { document.getElementById('lb-call').focus(); return; }
  try {
    if (lbEditing) {
      lbState = await api('/api/logbook/qso/' + lbEditing, {method: 'POST', body: JSON.stringify(body)});
      say.textContent = 'Corrected.';
      lbEditing = null;
    } else {
      lbState = await api('/api/logbook/qso', {method: 'POST', body: JSON.stringify(body)});
      say.innerHTML = lbState.dupe
        ? '<span style="color:var(--amber)">Logged ' + escapeHTML(body.call) + ' - a duplicate of ' +
          lbTime(lbState.dupe.utc) + ' UTC, so it is not counted again.</span>'
        : 'Logged ' + escapeHTML(body.call) + '.' + lbFirsts(lbState.new);
    }
  } catch (err) {
    say.innerHTML = err && err.refusal ? '<span style="color:var(--amber)">' + escapeHTML(err.message) + '</span>' : '';
    return;
  }
  lbKeep();
  lbClearCall();
  lbRender();
  document.getElementById('lb-call').focus();
}

/* What a contact added to the log, said once, plainly: a station never
   worked before, a new state, grid square, park or summit. */
function lbFirsts(n) {
  if (!n) return '';
  const said = [];
  if (n.states) said.push('a new state, ' + n.states.join(', '));
  if (n.grids) said.push('a new grid square, ' + n.grids.join(', '));
  if (n.parks) said.push('a new park, ' + n.parks.join(', '));
  if (n.summits) said.push('a new summit, ' + n.summits.join(', '));
  if (n.stations && !said.length) said.push('the first contact with ' + n.stations.join(', '));
  return said.length ? ' <span class="muted">' + escapeHTML(said.join('; ')) + '.</span>' : '';
}

function lbEdit(id) {
  const r = (lbState.contacts || []).find(x => x.id === id);
  if (!r) return;
  lbEditing = id;
  const set = (elId, v) => { document.getElementById(elId).value = v == null ? '' : v; };
  set('lb-call', r.call); set('lb-band', r.band); set('lb-freq', r.freq_khz || ''); set('lb-mode', r.mode);
  set('lb-sent', r.rst_sent); set('lb-rcvd', r.rst_rcvd); set('lb-their', (r.their_refs || []).join(', '));
  set('lb-state', r.their_state); set('lb-grid', r.their_grid); set('lb-name', r.name); set('lb-note', r.note);
  set('lb-time', r.utc.slice(11, 13) + r.utc.slice(14, 16)); set('lb-date', r.utc.slice(0, 10));
  document.getElementById('lb-sent').dataset.typed = '1';
  document.getElementById('lb-rcvd').dataset.typed = '1';
  lbRenderEntry();
  document.getElementById('lb-entry').scrollIntoView({block: 'start'});
  document.getElementById('lb-call').focus();
}

/* While the call is typed: a duplicate here, the last time it was worked,
   and the park it is spotted at - which fills in the park-to-park and,
   when the box is empty, the band and frequency the spot gives. */
async function lbCheck() {
  const line = document.getElementById('lb-check');
  const call = document.getElementById('lb-call').value.trim();
  if (call.length < 3 || lbEditing) { line.textContent = ''; return; }
  const q = '?call=' + encodeURIComponent(call) + '&band=' + encodeURIComponent(document.getElementById('lb-band').value) +
    '&mode=' + encodeURIComponent(document.getElementById('lb-mode').value) +
    '&their=' + encodeURIComponent(document.getElementById('lb-their').value);
  let d;
  try { d = await api('/api/logbook/check' + q); } catch (e) { return; }
  if (!d.call || d.call !== document.getElementById('lb-call').value.trim().toUpperCase()) return;
  const parts = [];
  if (d.dupe) {
    parts.push('<span style="color:var(--amber)">Already worked at ' + lbTime(d.dupe.utc) + ' UTC on ' +
      escapeHTML(d.dupe.band) + ' ' + escapeHTML(d.dupe.mode) + ' - another would be a duplicate.</span>');
  }
  if (d.spotted) {
    const their = document.getElementById('lb-their');
    if (!their.value) their.value = d.spotted.ref;
    parts.push('Spotted at <span class="mono">' + escapeHTML(d.spotted.ref) + '</span> ' + escapeHTML(d.spotted.name) +
      (d.spotted.mhz ? ' on ' + d.spotted.mhz + ' MHz ' + escapeHTML(d.spotted.mode) : '') + '.');
  }
  if (d.before && d.before.length) {
    const b = d.before[0];
    parts.push('Worked before: ' + escapeHTML(b.utc.slice(0, 10)) + ' on ' + escapeHTML(b.band) + ' ' + escapeHTML(b.mode) +
      (d.before.length > 1 ? ', and ' + (d.before.length - 1) + ' more' : '') + '.');
  }
  line.innerHTML = parts.join(' ');
}

function lbClock() {
  const el = document.getElementById('lb-utc');
  if (el) el.textContent = new Date().toISOString().slice(11, 16);
}

document.addEventListener('DOMContentLoaded', () => {
  lbRestore();
  document.getElementById('lb-form').addEventListener('submit', lbSubmit);
  document.getElementById('lb-cancel-edit').onclick = () => { lbEditing = null; lbClearCall(); lbRender(); };
  document.getElementById('lb-mode').onchange = () => lbDefaultReports(false);
  for (const id of ['lb-sent', 'lb-rcvd']) {
    document.getElementById(id).addEventListener('input', e => { e.target.dataset.typed = '1'; });
  }
  document.getElementById('lb-freq').addEventListener('change', () => {
    /* The band follows the frequency, so a typed 7032 cannot be logged on
       the 20 m left selected from the last contact. */
    let khz = parseFloat(document.getElementById('lb-freq').value);
    if (!khz) return;
    if (khz < 100) khz *= 1000;
    const band = lbBandFor(khz / 1000);
    if (band) document.getElementById('lb-band').value = band;
  });
  document.getElementById('lb-call').addEventListener('input', () => {
    clearTimeout(lbCheckTimer);
    lbCheckTimer = setTimeout(lbCheck, 350);
  });
  lbClock();
  setInterval(lbClock, 15000);
  // The day's count and the clock beside it move on their own; once a
  // minute is enough, and a contact from WSJT-X arrives with it.
  setInterval(() => {
    const busy = lbEditing || document.activeElement === document.getElementById('lb-call') ||
      document.getElementById('lb-spot-send') || document.getElementById('lb-act').contains(document.activeElement);
    if (!busy) lbLoad();
  }, 60000);
  lbLoad();
});

/* The band a frequency falls in, from the band plan's edges, which the
   server hands the page so that there is one list of them. */
function lbBandFor(mhz) {
  const hit = (window.LB_BANDS || []).find(e => mhz >= e[1] && mhz <= e[2]);
  return hit ? hit[0] : null;
}
