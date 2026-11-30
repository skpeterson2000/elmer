/* The software panel: what this install is, and whether it has fallen behind.

   The page never fetches from the network itself - it reads the answer the
   background check already cached, so opening the dashboard costs nothing.
   Everything that changes the install is offered only to a browser on the
   machine itself; a phone on the LAN sees the version and nothing to press. */

function updateStatusLine(d) {
  const st = d.state, s = d.status || {};
  if (!st.checkout) {
    return ['warn', 'This copy was downloaded rather than cloned, so it has ' +
                    'no link back to where ELMER comes from and cannot update ' +
                    'itself. To give it one - it asks first and overwrites nothing - ' +
                    'run <span class="mono">install.ps1</span> on Windows, which ' +
                    'fetches git if it is missing and offers the connect step, or ' +
                    '<span class="mono">./install.sh --connect</span> on a Pi.'];
  }
  if (s.error) return ['warn', escapeHTML(s.error)];
  if (!s.checked_at) return ['', 'Not checked yet.'];
  const when = new Date(s.checked_at * 1000).toLocaleString();
  if (s.behind) {
    return ['warn', '<b>' + s.behind + ' update' + (s.behind === 1 ? '' : 's') +
            ' waiting.</b> ' +
            /* A rewritten history is followed only when the updater can prove
               this unit has nothing of its own on it - and then it says so,
               because the press deserves to know it is not the usual one. */
            (s.moved ? 'The repository&rsquo;s history was rewritten &mdash; the usual ' +
                       'reason is something purged from it, a password say &mdash; and ' +
                       'this update follows it. Nothing on this unit changes but the program. '
                     : '') +
            'Checked ' + escapeHTML(when) + '.'];
  }
  return ['good', 'Up to date as of ' + escapeHTML(when) + '.'];
}

function renderUpdate(d) {
  const panel = document.getElementById('software');
  const strip = document.getElementById('update-strip');
  if (!panel) return;
  const st = d.state, s = d.status || {}, waiting = !!s.behind;
  const [tone, line] = updateStatusLine(d);

  panel.innerHTML =
    '<div class="panel-title">Software</div>' +
    '<div class="row" style="gap:.7rem;align-items:baseline">' +
      (st.head ? '<span class="pill mono">' + escapeHTML(st.head) + '</span>' : '') +
      (st.branch ? '<span class="tiny muted mono">' + escapeHTML(st.branch) + '</span>' : '') +
      (st.date ? '<span class="tiny muted">' + escapeHTML(st.date) + '</span>' : '') +
      (st.dirty ? '<span class="pill warn" title="uncommitted changes here">local changes</span>' : '') +
    '</div>' +
    (st.subject ? '<div class="small" style="margin-top:.3rem">' +
                  escapeHTML(st.subject) + '</div>' : '') +
    /* The supporters, under the build: the people who have bought the
       developer a coffee, from SUPPORTERS.md at the top of the checkout.
       Nothing is printed while the list is empty. */
    (d.supporter_words ? '<div class="tiny muted" style="margin-top:.3rem">With thanks to <b>' +
                  escapeHTML(d.supporter_words) + '</b>. The list is SUPPORTERS.md, beside the README.</div>' : '') +
    /* And how to join them. Always printed, because the promise of a name
       in the credits has to be findable before anyone is on the list. */
    '<div class="tiny muted" style="margin-top:.3rem">ELMER is a gift to the amateur radio ' +
      'community, free for noncommercial use. If you like it, thank the developer with a cup of coffee ' +
      '&mdash; or something more generous to fuel the next release &mdash; at ' +
      '<a href="https://github.com/sponsors/skpeterson2000" target="_blank" rel="noopener">' +
      'github.com/sponsors/skpeterson2000</a>. Supporters are named here and in SUPPORTERS.md, ' +
      'or not, as they prefer.</div>' +
    '<div class="small ' + (tone === 'warn' ? 'warntext' : 'muted') +
      '" style="margin-top:.5rem">' + line + '</div>' +
    (d.blocked && waiting
      ? '<div class="small warntext" style="margin-top:.3rem">Held back: ' +
        escapeHTML(d.blocked) + '</div>' : '') +
    (d.local ? updateControls(d, waiting) : '') +
    /* The last --kiosk launch, when it failed: said once, with the press
       that turns it into a problem report. The report carries the kiosk's
       facts whatever it is about; this only starts one with the words
       already in it. Nothing goes until the report's own send. */
    (d.local && d.kiosk_failed
      ? '<div class="small warntext" style="margin-top:.5rem">The kiosk did not come up full screen at its last start: ' +
        escapeHTML(d.kiosk_failed.verdict) + '. ' +
        '<button class="btn sm" data-report-kiosk="' + escapeHTML(d.kiosk_failed.verdict) + '">Report this</button></div>'
      : '') +
    /* The last run of install.sh, when it stopped: where, and where to look,
       with "Report this" - the problem report form, which carries the
       install's record - and "Put away". Nothing goes until the report's
       own send. */
    (d.local && d.install_failed
      ? '<div class="small warntext" id="install-stopped" style="margin-top:.5rem">The last install stopped at <b>' +
        escapeHTML(d.install_failed.step || 'the start') + '</b>' +
        (d.install_failed.at ? ' (' + escapeHTML(new Date(d.install_failed.at).toLocaleString()) + ')' : '') + '. ' +
        escapeHTML(d.install_failed.hint || '') + ' ' +
        '<button class="btn sm" data-report-install="' + escapeHTML(d.install_failed.step || 'the start') +
        '">Report this</button> <button class="btn sm ghost" data-install-away="1">Put away</button></div>'
      : '') +
    (d.local ? '<div class="row" style="gap:.6rem;margin-top:.6rem;align-items:center">' +
        '<button class="btn sm" data-report="1">Send feedback</button>' +
        '<span class="tiny muted">A comment, a question, a suggestion or a problem. ' +
        'A problem carries the versions, the recent errors and the tail of the log; the ' +
        'others carry your words and the build. Your callsign, QTH and network addresses ' +
        'are taken out. Nothing is sent until you press send.</span>' +
      '</div><div id="report-out"></div>' +
      /* Where reports go - the drop - and the weekly
         field report, which is off until switched on and says what it
         carries. Both local-only, like the report. */
      '<details class="derivation" id="mail-fold"><summary class="tiny muted" ' +
        'style="cursor:pointer">Where reports go, and the weekly field report</summary>' +
        '<div id="mail-out" class="tiny muted" style="margin:.4rem 0">Loading&hellip;</div>' +
      '</details>' +
      /* The log itself, for a screen with no terminal behind it. Loaded when
         opened, warnings and errors first, because that is what somebody
         standing at a kiosk that just said "reference e-3f9a" wants. */
      '<details class="derivation" id="log-fold"><summary class="tiny muted" ' +
        'style="cursor:pointer">Recent log</summary>' +
        '<div class="row" style="gap:.5rem;margin:.4rem 0;align-items:center">' +
          '<button class="btn sm ghost" data-log="WARNING">Warnings and errors</button>' +
          '<button class="btn sm ghost" data-log="ALL">Everything recent</button>' +
          '<input id="log-ref" class="mono" placeholder="reference, e.g. e-3f9a" ' +
            'style="width:12rem;padding:.3rem .5rem;border-radius:7px;border:1px solid var(--line-2);background:var(--panel);color:var(--text)">' +
          '<button class="btn sm ghost" data-log="REF">Find it</button>' +
        '</div><pre id="log-out" class="tiny" style="max-height:18rem;overflow:auto;white-space:pre-wrap;margin:0"></pre>' +
      '</details>' : '') +
    '<p class="tiny muted" style="margin:.7rem 0 0">' +
      'ELMER checks the repository it was installed from and tells you what it ' +
      'finds. It never applies an update on its own &mdash; that is always your ' +
      'press, whenever it suits you. Updating is a fast-forward, and never ' +
      'happens while there are local changes here.</p>';

  if (strip && d.last_run && (d.last_run.running || updating)) {
    // A job is under way, from this page or another: follow it.
    strip.innerHTML = updateRunHTML(d.last_run);
    if (!updating) { updating = true; followUpdate(strip); }
  } else if (strip && d.last_run && (!waiting || (d.last_run.still_needed || []).length)) {
    // How the last one went, while it has something to say: a newer update waiting comes first.
    strip.innerHTML = updateRunHTML(d.last_run);
  } else if (strip) {
    strip.innerHTML = waiting && !d.blocked
      ? '<div class="panel tight welcome"><div class="row" style="gap:.8rem">' +
          '<b>An ELMER update is waiting</b>' +
          '<span class="small muted">' + s.behind + ' commit' +
            (s.behind === 1 ? '' : 's') + ' &mdash; ' +
            escapeHTML((s.commits[0] || {}).subject || '') + '</span>' +
          (d.local ? '<button class="btn sm primary" data-update="apply" ' +
                     'style="margin-left:auto">Update now</button>' : '') +
        '</div></div>'
      : '';
  }
  // A redraw during an update - somebody pressing Check now while it runs -
  // would otherwise hand back a fresh button that looks pressable and is not.
  applyButtons(updating);
  // The window's own setting, shown as it is rather than as the first option.
  const ws = document.getElementById('window-start');
  if (ws) api('/api/window').then(w => { if (w && w.start) ws.value = w.start; }).catch(() => {});
}

function updateControls(d, waiting) {
  /* Looking is automatic; applying never is. The only choice here is whether
     ELMER looks at all. */
  const options = [['notify', 'tell me'], ['off', 'never check']];
  return '<div class="row" style="gap:.6rem;margin-top:.7rem">' +
    '<button class="btn sm" data-update="check">Check now</button>' +
    '<button class="btn sm" data-selfcheck="run" ' +
      'title="run the same checks as ./elmer.py --doctor">Check this install</button>' +
    (waiting && !d.blocked
      ? '<button class="btn sm primary" data-update="apply">Update now</button>' : '') +
    '<label class="tiny muted" style="margin-left:auto">When an update appears&nbsp;' +
      '<select id="update-policy">' + options.map(([v, label]) =>
        '<option value="' + v + '"' + (d.policy === v ? ' selected' : '') + '>' +
        label + '</option>').join('') + '</select></label>' +
    /* Only in the window of ELMER's own: how it opens next time. Full
       screen is the default and is first here, because that is what the
       program does unless somebody says otherwise. "the size I leave it"
       is last on purpose: it is the one answer that hands the question to
       the browser underneath, and this is not meant to feel like one. */
    (document.body.dataset.window
      ? '<label class="tiny muted">ELMER opens&nbsp;' +
        '<select id="window-start">' +
          '<option value="maximized">full screen</option>' +
          '<option value="1600x1000">1600 × 1000</option>' +
          '<option value="1280x860">1280 × 860</option>' +
          '<option value="as-left">the size I leave it</option>' +
        '</select></label>'
      : '') +
    '</div>' +
    (d.status && d.status.behind && d.status.commits.length
      ? '<ul class="facts" style="margin-top:.6rem">' + d.status.commits.map(c =>
          '<li><span class="mono tiny">' + escapeHTML(c.short) + '</span> ' +
          escapeHTML(c.subject) + '</li>').join('') + '</ul>'
      : '');
}

/* The same press is offered in two places - the strip across the top and the
   panel below it - and applying replaces only the one the operator happened
   to press. Left alone the other one stays lit and still says "Update now",
   which is an invitation to press it again while the first fast-forward is
   still running. So being busy belongs to the action rather than to whichever
   button carried it, and both are told. */
function applyButtons(busy) {
  document.querySelectorAll('[data-update="apply"]').forEach(b => {
    b.disabled = busy;
    b.textContent = busy ? 'Updating…' : 'Update now';
  });
}

/* The update job, as a bar and its steps (see elmer/upgrade.py). The bar
   counts steps that are over - a fifth each, and the install step filled
   by packages done - and nothing else: no timer, no estimate inside a
   step, because a bar that guesses is a bar that lies. A step in progress
   says what it is doing, and the bar waits for it. */
const RUN_MARK = {done: '✓', doing: '…', todo: '·', skipped: '–', you: '!', failed: '✗'};

function updateRunHTML(job) {
  const pct = Math.round(100 * (job.fraction || 0));
  const [over, of] = job.step_of || [0, 5];
  const doing = (job.steps || []).find(s => s.state === 'doing');
  const failed = (job.steps || []).find(s => s.state === 'failed');
  let head;
  if (job.running) {
    head = '<b>Updating</b> &mdash; step ' + Math.min(of, over + 1) + ' of ' + of + ': ' +
      escapeHTML(doing ? doing.label.toLowerCase() : 'starting');
    if (doing && doing.key === 'install' && job.packages && job.packages.of) {
      head += ' (' + job.packages.done + ' of ' + job.packages.of + ' package' + (job.packages.of === 1 ? '' : 's') + ')';
    }
  } else if (job.ok === false) {
    head = '<b>The update stopped</b>' + (failed ? ' at &ldquo;' + escapeHTML(failed.label.toLowerCase()) + '&rdquo;' : '') +
      '. Nothing after that step was done.';
  } else {
    head = '<b>Updated' + (job.to ? ' to <span class="mono">' + escapeHTML(job.to) + '</span>' : '') + '.</b>';
  }
  const rows = (job.steps || []).map(s =>
    '<li class="tiny' + (s.state === 'todo' || s.state === 'skipped' ? ' muted' : '') + '"' +
      (s.state === 'you' || s.state === 'failed' ? ' style="color:var(--amber)"' : '') + '>' +
      '<span class="mono" style="display:inline-block;width:1.1rem">' + (RUN_MARK[s.state] || '·') + '</span>' +
      escapeHTML(s.label) + (s.words ? ' &mdash; ' + escapeHTML(s.words) : '') + '</li>').join('');
  const left = job.still_needed || [];
  const hand = left.length && job.by_hand
    ? '<div class="small" style="margin-top:.5rem;color:var(--amber)"><b>Still to do:</b> ' +
      escapeHTML(left.map(r => r.pip).join(', ')) + ' is not installed yet. ' + escapeHTML(job.by_hand.words) +
      ' <span class="mono">' + escapeHTML(job.by_hand.command) + '</span>. ELMER runs without it meanwhile; ' +
      'the part that needs it says so. This goes away when it is in.</div>'
    : '';
  return '<div class="panel tight welcome">' +
    '<div class="small">' + head + '</div>' +
    '<div class="meter" style="margin:.45rem 0" role="progressbar" aria-valuemin="0" aria-valuemax="100" ' +
      'aria-valuenow="' + pct + '" title="' + over + ' of ' + of + ' steps over">' +
      '<i class="' + (job.ok === false ? 'fill-mid' : 'fill-high') + '" style="width:' + pct + '%"></i></div>' +
    '<ul style="list-style:none;margin:0;padding:0">' + rows + '</ul>' + hand + '</div>';
}

/* A second press before the first repaints would start a second job; the
   server refuses it anyway, but the button should not offer it. */
let updating = false;

/* Follow the job until it is over. While the server restarts onto the new
   code it does not answer, which is expected: the page keeps asking, and
   the last step is ticked only when the server is back on the new commit.
   A finished update with nothing left to do reloads the page onto the new
   code; one with a package still to install stays, so the words do. */
async function followUpdate(box, tries) {
  let lost = 0;
  for (;;) {
    await new Promise(r => setTimeout(r, 1000));
    let job = null;
    try {
      const res = await fetch('/api/update/progress', {cache: 'no-store'});
      if (res.ok) job = (await res.json()).progress;
      lost = 0;
    } catch (e) {
      // still restarting
      if (++lost > (tries || 120)) {
        box.innerHTML = '<div class="panel tight welcome">ELMER updated but has not come back yet. ' +
          'Reload the page in a moment.</div>';
        return;
      }
      continue;
    }
    if (!job) continue;
    box.innerHTML = updateRunHTML(job);
    if (job.running) continue;
    updating = false;
    if (job.ok && !(job.still_needed || []).length && (job.steps || []).some(s => s.key === 'restart' && s.state === 'done')) {
      setTimeout(() => location.reload(), 1500);
    } else {
      applyButtons(false);
    }
    return;
  }
}

async function applyUpdate() {
  if (updating) return;
  updating = true;
  applyButtons(true);
  const strip = document.getElementById('update-strip');
  const panel = document.getElementById('software');
  const box = strip || panel;
  let res;
  try {
    res = await fetch('/api/update/apply', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: '{}'});
  } catch (err) {
    // Contact lost is not the same as refused: the update may well have
    // started, so this follows it rather than offering the press again.
    return followUpdate(box);
  }
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    // Refused, and nothing has changed - so the press comes back, because
    // holding a machine that has not moved is worse than saying no.
    updating = false;
    applyButtons(false);
    box.innerHTML = '<div class="panel tight welcome">Could not update: ' +
                    escapeHTML(d.message || res.status) + '</div>';
    return;
  }
  if (d.progress) box.innerHTML = updateRunHTML(d.progress);
  followUpdate(box);
}

document.addEventListener('click', async e => {
  const button = e.target.closest('[data-update]');
  if (!button) return;
  if (button.dataset.update === 'apply') return applyUpdate();
  button.disabled = true;
  button.textContent = 'Checking…';
  try {
    renderUpdate(await postJSON('/api/update/check', {}));
  } catch (err) {
    button.disabled = false;
    button.textContent = 'Check now';
  }
});

document.addEventListener('change', async e => {
  const start = e.target.closest('#window-start');
  if (start) {
    await api('/api/window', {method: 'POST', headers: {'Content-Type': 'application/json'},
                              body: JSON.stringify({start: start.value})});
    return;
  }
  if (e.target.id !== 'update-policy') return;
  renderUpdate(await postJSON('/api/update/policy', {policy: e.target.value}));
  toast('Updates', {notify: 'ELMER will tell you when one appears, and wait',
                    off: 'ELMER will not check for updates'}[e.target.value]);
});

api('/api/update').then(renderUpdate).catch(() => {});


/* Writing a report is a local action with a file as its only result. It is
   deliberately not a "send" button: what leaves this machine is the
   operator's decision, made after reading the thing. */
/* Report a problem, in three presses. The first opens a place to say what
   happened - the one thing the log cannot - and a box to put the callsign
   on it so a reply can reach them. The second writes the file and shows it.
   The third sends what was just read. Nothing leaves on the first two. */
/* What kind of thing this is, and the prompt that fits it. The machine's
   own account - the log - goes with a problem and nothing else. */
const REPORT_KINDS = [
  ['problem', 'a problem', 'What happened? What were you doing when it went wrong? (optional, but it is the one thing the log cannot say)'],
  ['question', 'a question', 'What would you like to know? Where in ELMER were you when the question came up?'],
  ['suggestion', 'a suggestion', 'What would make ELMER better, and what would it do for you?'],
  ['comment', 'a comment', 'Anything at all - what worked, what did not, what you thought.'],
];
function reportKind() {
  const el = document.querySelector('input[name="report-kind"]:checked');
  return el ? el.value : 'problem';
}
function reportForm() {
  return '<div style="margin:.5rem 0">' +
    '<div class="row" style="gap:.9rem;flex-wrap:wrap;margin-bottom:.4rem">' +
      '<span class="tiny muted">This is</span>' +
      REPORT_KINDS.map(([k, label]) =>
        '<label class="tiny" style="display:flex;gap:.3rem;align-items:center;cursor:pointer;color:var(--text)">' +
          '<input type="radio" name="report-kind" value="' + k + '"' + (k === 'problem' ? ' checked' : '') + '> ' + label + '</label>').join('') +
    '</div>' +
    '<textarea id="report-said" rows="3" placeholder="' + escapeHTML(REPORT_KINDS[0][2]) + '" ' +
      'style="width:100%;max-width:44rem;box-sizing:border-box;padding:.4rem .5rem;border-radius:7px;border:1px solid var(--line-2);background:var(--panel);color:var(--text);font:inherit;font-size:.85em"></textarea>' +
    '<div class="row" style="gap:.7rem;align-items:center;flex-wrap:wrap;margin-top:.4rem">' +
      '<label class="tiny" style="display:flex;gap:.4rem;align-items:center;cursor:pointer;color:var(--text)">' +
        '<input type="checkbox" id="report-station"> Put my callsign on it, so a reply can reach me</label>' +
      '<button class="btn sm" data-report-write="1">Write it</button>' +
      '<span class="tiny muted" id="report-carries">Written to a file first and shown here. A problem carries the log; the rest carry your words and the build. Nothing is sent until you press send.</span>' +
    '</div>' +
    '<div id="report-result"></div>' +
  '</div>';
}

function reportBody(send) {
  const said = document.getElementById('report-said');
  const station = document.getElementById('report-station');
  return JSON.stringify({said: said ? said.value : '', kind: reportKind(),
                         station: !!(station && station.checked), send: !!send});
}

/* The prompt follows the kind: "what went wrong" is the wrong question to
   put under a suggestion. */
document.addEventListener('change', e => {
  const r = e.target.closest('input[name="report-kind"]');
  if (!r) return;
  const said = document.getElementById('report-said');
  const row = REPORT_KINDS.find(k => k[0] === r.value);
  if (said && row) said.placeholder = row[2];
});

document.addEventListener('click', e => {
  const btn = e.target.closest('[data-report]');
  if (!btn) return;
  const out = document.getElementById('report-out');
  if (out) out.innerHTML = reportForm();
  const said = document.getElementById('report-said');
  if (said) said.focus();
});

/* "Report this" beside a stopped install: a problem, with where it stopped
   already said - the report adds the install's record. "Put away" forgets
   the line without sending anything. */
document.addEventListener('click', async e => {
  const btn = e.target.closest('[data-report-install]');
  if (btn) {
    const out = document.getElementById('report-out');
    if (!out) return;
    out.innerHTML = reportForm();
    const said = document.getElementById('report-said');
    if (said) {
      said.value = 'The install stopped at ' + btn.dataset.reportInstall + '.';
      said.focus();
    }
    out.scrollIntoView({block: 'nearest'});
    return;
  }
  const away = e.target.closest('[data-install-away]');
  if (!away) return;
  await fetch('/api/install-report/dismiss', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                              body: '{}'}).catch(() => null);
  const line = away.closest('div');
  if (line) line.remove();
});

/* "Report this" beside a failed kiosk start: the same form, a problem,
   with the verdict already said - the report adds the kiosk's facts. */
document.addEventListener('click', e => {
  const btn = e.target.closest('[data-report-kiosk]');
  if (!btn) return;
  const out = document.getElementById('report-out');
  if (!out) return;
  out.innerHTML = reportForm();
  const said = document.getElementById('report-said');
  if (said) {
    said.value = 'The kiosk did not come up full screen: ' + btn.dataset.reportKiosk + '.';
    said.focus();
  }
  out.scrollIntoView({block: 'nearest'});
});

/* The file, as things to press. A path on a kiosk with no file manager is
   a fact; "Open it" and "Save it" are what somebody can do with it. And the
   address to mail it to is a mailto link with the subject filled in, for a
   machine that has a mail program - on one that does not it is still the
   address, spelled out. */
function reportLinks(d) {
  return ' <a class="btn sm ghost" href="' + d.view + '" target="_blank">Open it</a>' +
         ' <a class="btn sm ghost" href="' + d.download + '">Save it</a>';
}
function mailtoContact(contact, subject) {
  return '<a class="mono" href="mailto:' + encodeURIComponent(contact) +
         '?subject=' + encodeURIComponent('[ELMER] ' + subject) + '">' + escapeHTML(contact) + '</a>';
}
/* What to do when the report cannot go from here: the same three things,
   said plainly, for the person who most needs them said plainly. */
function byHand(d, why, subject) {
  return '<div class="tiny" style="margin:.4rem 0;padding:.5rem .7rem;border:1px solid var(--line-2);border-radius:7px;color:var(--text)">' +
    (why ? '<span class="warntext">' + escapeHTML(why) + '</span> ' : '') +
    'You can still get it there by hand: <b>Open it</b> and copy the text into a message, or ' +
    '<b>Save it</b> and attach the file, to ' + mailtoContact(d.contact, subject || 'problem report') + '.' +
    reportLinks(d) +
  '</div>';
}

/* The report last written, and the words and choices it was written from:
   a send while they still stand sends that file rather than building it
   again, which cost the whole self-check a second time. */
let reportWritten = null;

document.addEventListener('click', async e => {
  const btn = e.target.closest('[data-report-write]');
  if (!btn) return;
  const out = document.getElementById('report-result');
  btn.disabled = true;
  if (out) out.innerHTML = '<p class="tiny muted">Writing...</p>';
  try {
    const asked = reportBody(false);
    const d = await api('/api/report', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: asked,
    });
    reportWritten = {name: String(d.path || '').split(/[\\/]/).pop(), body: asked};
    if (out) out.innerHTML =
      '<p class="tiny" style="margin:.5rem 0 .2rem">Written to <span class="mono">' +
        escapeHTML(d.path) + '</span>' +
        (d.redacted ? ' &mdash; callsigns, places and network addresses removed.'
                    : ' &mdash; <b>with your callsign on it</b>, as you asked.') +
        reportLinks(d) +
        (d.way
            ? ' <button class="btn sm primary" data-report-send="1">Send it to ' + escapeHTML(d.contact_name || d.contact) + '</button>' +
              ' <span class="muted">' + escapeHTML(d.way.detail) + '</span>'
            : '') +
        '<span id="report-sent"></span>' +
      '</p>' +
      (d.way ? '' : byHand(d, 'Nothing on this unit is set to send it.')) +
      '<div id="report-byhand"></div>' +
      '<details><summary class="tiny muted" style="cursor:pointer">' +
        'Read it before you send it</summary>' +
        '<pre class="tiny" style="max-height:16rem;overflow:auto;white-space:pre-wrap">' +
        escapeHTML(d.text.slice(0, 20000)) + '</pre></details>';
    /* The next press, where it can be seen. The report was written below
       the button that wrote it, at the foot of a long page, and on a
       kiosk-height screen Send landed under the edge - with the mail
       settings' fold beside it looking like the way to send. */
    const send = out && out.querySelector('[data-report-send]');
    const next = send || (out && out.querySelector('p'));
    if (next) {
      next.scrollIntoView({block: 'center', behavior: 'smooth'});
      if (send) send.focus({preventScroll: true});
    }
  } catch (err) {
    if (out) out.innerHTML = '<p class="tiny warntext">Could not write a report.</p>';
  }
  btn.disabled = false;
});

/* The press that sends: the report just written, as it stands - so what
   goes is what was just read - or, if the words or the callsign box have
   changed since, written again from them first; and sent by whichever door
   is open - the drop, or the unit's own mail
   settings. If the door does not open, the by-hand way appears with the
   reason, and the report it wrote is the one the links point at. */
document.addEventListener('click', async e => {
  const btn = e.target.closest('[data-report-send]');
  if (!btn) return;
  btn.disabled = true;
  const said = document.getElementById('report-sent');
  const hand = document.getElementById('report-byhand');
  try {
    const body = JSON.parse(reportBody(true));
    if (reportWritten && reportWritten.body === reportBody(false)) body.report = reportWritten.name;
    const d = await api('/api/report', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body),
    });
    if (said) said.innerHTML = d.sent
      ? ' <span style="color:var(--green)">Sent.</span>'
      : ' <span class="warntext">Not sent.</span>';
    if (hand) hand.innerHTML = d.sent ? '' : byHand(d, 'Not sent: ' + (d.detail || '') + '.');
  } catch (err) {
    if (said) said.innerHTML = ' <span class="warntext">Could not send.</span>';
  }
  btn.disabled = false;
});

/* ---- where reports go, and the weekly field report */
async function renderMail() {
  const box = document.getElementById('mail-out');
  if (!box) return;
  let m, f;
  try {
    [m, f] = await Promise.all([api('/api/mail'), api('/api/fieldreport')]);
  } catch (err) { box.textContent = 'Could not read where reports go.'; return; }
  const s = f.settings || {};
  const last = s.last_result;
  const way = m.way;   // the drop, or null where this unit has none
  /* Reports go by the drop and only the drop. This panel held the unit's
     own mail-server settings once - host, login, app password - a form
     beside the report that nothing needed; see mail.py. */
  box.innerHTML =
    '<p class="tiny" style="margin:.2rem 0 .5rem;color:var(--text)">' +
      (way ? 'Reports go to <b>' + escapeHTML(m.contact_name) + '</b> by the project&rsquo;s drop, ' +
             'with nothing of yours on them and nothing to set up.'
           : 'Nothing is set to send with on this unit: a report is written here, and the page ' +
             'says where to mail it (<span class="mono">' + escapeHTML(m.contact) + '</span>).') +
      (m.old_settings ? ' <span class="warntext">An old <span class="mono">data/mail.json</span> is still ' +
         'on this unit with a mail password in it; nothing uses it now, and it can be deleted.</span>' : '') +
    '</p>' +
    '<div style="margin-top:.8rem;border-top:1px solid var(--line);padding-top:.6rem">' +
      '<label class="tiny" style="display:flex;gap:.5rem;align-items:flex-start;cursor:pointer;color:var(--text)">' +
        '<input type="checkbox" id="fr-optin"' + (s.opt_in ? ' checked' : '') + ' style="margin-top:.2rem">' +
        '<span><b>Send a weekly field report.</b> ' + escapeHTML(f.what) + '</span></label>' +
      '<div class="row" style="gap:.5rem;margin-top:.5rem;align-items:center;flex-wrap:wrap">' +
        '<button class="btn sm ghost" id="fr-preview">Read what it would send</button>' +
        '<button class="btn sm ghost" id="fr-send"' + (way ? '' : ' disabled') + '>Send one now</button>' +
        '<span class="tiny muted">' +
          (s.last_sent ? 'last sent ' + new Date(s.last_sent * 1000).toLocaleString() : 'none sent yet') +
          (last && !last.sent ? ' &middot; <span class="warntext">last attempt: ' + escapeHTML(last.detail || '') + '</span>' : '') +
        '</span>' +
      '</div>' +
      '<div id="fr-out"></div>' +
    '</div>';

  document.getElementById('fr-optin').onchange = async e => {
    await api('/api/fieldreport', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                   body: JSON.stringify({opt_in: e.target.checked})});
    renderMail();
  };
  const show = r => {
    const out = document.getElementById('fr-out');
    const text = (r.result && r.result.text) || (r.latest && r.latest.text) || '';
    const file = r.result || r.latest;
    const links = file && file.name ? reportLinks({view: '/report/' + file.name,
                                                   download: '/report/' + file.name + '?save=1'}) : '';
    out.innerHTML = (r.result ? '<p class="tiny" style="margin:.4rem 0 0">' +
        (r.result.sent ? '<span style="color:var(--green)">Sent.</span>'
                       : '<span class="warntext">Not sent: ' + escapeHTML(r.result.detail || '') + '</span>') +
        ' Written to <span class="mono">' + escapeHTML(r.result.path) + '</span>' + links + '</p>' +
        (r.result.sent ? '' : byHand({contact: m.contact, view: '/report/' + r.result.name,
                                      download: '/report/' + r.result.name + '?save=1'}, '', 'field report'))
      : (file ? '<p class="tiny" style="margin:.4rem 0 0">Written to <span class="mono">' +
                escapeHTML(file.path) + '</span>' + links + '</p>' : '')) +
      '<pre class="tiny" style="max-height:18rem;overflow:auto;white-space:pre-wrap;margin-top:.4rem">' +
        escapeHTML(text.slice(0, 20000)) + '</pre>';
  };
  document.getElementById('fr-preview').onclick = async () => {
    show(await api('/api/fieldreport', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({preview: true})}));
  };
  document.getElementById('fr-send').onclick = async () => {
    show(await api('/api/fieldreport', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({send: true})}));
    renderMail();
  };
}
document.addEventListener('toggle', e => {
  if (e.target && e.target.id === 'mail-fold' && e.target.open) renderMail();
}, true);

document.addEventListener('click', async e => {
  const btn = e.target.closest('[data-log]');
  if (!btn) return;
  const out = document.getElementById('log-out');
  const mode = btn.dataset.log;
  let q = '/api/log?lines=400';
  if (mode === 'WARNING') q += '&level=WARNING';
  if (mode === 'REF') {
    const ref = (document.getElementById('log-ref').value || '').trim();
    if (!ref) { out.textContent = 'Type the reference the page showed.'; return; }
    q += '&ref=' + encodeURIComponent(ref);
  }
  out.textContent = 'Reading…';
  try {
    const d = await api(q);
    out.textContent = d.lines.length ? d.lines.join('\n')
      : (mode === 'REF' ? 'Nothing under that reference in the last 400 lines.'
                        : 'Nothing at that level in the last 400 lines.');
    out.scrollTop = out.scrollHeight;
  } catch (err) { out.textContent = 'Could not read the log from here - it is at data/elmer.log.'; }
});

/* ------------------------------------------------------------ self-check */
/* The same checks --doctor runs, for somebody who is not at a terminal - and
   on a kiosk there is no terminal to be at. It reports; it does not repair
   on its own. Where a line has one known remedy, the local screen gets a
   Fix beside it that does that one thing when pressed, says what it did,
   and looks again; every other line says what to do about it instead of
   offering a button that claims to have done it. */

function checkRow(c, canFix) {
  const tone = c.state === 'ok' ? 'ok' : (c.state === 'warn' ? 'warn' : 'bad');
  const mark = c.state === 'ok' ? '✓' : (c.state === 'warn' ? '!' : '×');
  return '<li class="check ' + tone + '"><span class="mark">' + mark + '</span>' +
         '<b>' + escapeHTML(c.label) + '</b>' +
         (c.detail ? '<span>' + escapeHTML(c.detail) + '</span>' : '') +
         (c.fix && canFix
           ? ' <button class="btn sm" data-fix="' + escapeHTML(c.fix) + '">Fix</button>'
           : '') + '</li>';
}

async function runFix(btn) {
  const name = btn.dataset.fix;
  const row = btn.closest('li');
  btn.disabled = true; btn.textContent = 'Working…';
  let r;
  try {
    r = await api('/api/doctor/fix', {method: 'POST', body: JSON.stringify({fix: name})});
  } catch (e) {
    r = {ok: false, said: 'the press did not go through - details are in data/elmer.log'};
  }
  if (row) {
    row.insertAdjacentHTML('beforeend', '<span class="tiny ' + (r.ok ? 'ok' : 'bad') + '">' +
      (r.ok ? 'Done: ' : 'Not done: ') + escapeHTML(r.said || '') + '</span>');
  }
  btn.remove();
  if (r.ok) setTimeout(() => runSelfCheck(), 1500);   // look again, with the result in view
}

function renderSelfCheck(d) {
  const box = document.getElementById('selfcheck');
  if (!box) return;
  const bad = d.counts.FAIL || 0, warn = d.counts.warn || 0;
  const verdict = bad
    ? '<b class="bad">' + bad + ' fault' + (bad === 1 ? '' : 's') + ' found</b>'
    : (warn ? '<b class="warn">' + warn + ' thing' + (warn === 1 ? '' : 's') +
              ' worth a look</b>'
            : '<b class="ok">Everything checks out</b>');
  box.innerHTML =
    '<div class="panel"><div class="panel-title">Self-check</div>' +
    '<p class="tiny muted">' + verdict + ' &mdash; ' + d.checks.length +
      ' checks. This looks; it does not change anything.</p>' +
    '<ul class="checks">' + d.checks.map(c => checkRow(c, d.can_fix)).join('') + '</ul>' +
    (bad || warn
      ? '<p class="tiny muted">' +
        (d.checks.some(c => c.fix)
          ? (d.can_fix
              ? 'A <b>Fix</b> does the one thing that line calls for, when pressed, ' +
                'and says what it did. '
              : 'Lines with a known remedy offer a Fix on the unit’s own screen. ')
          : '') +
        'Changed files are put back from a terminal, on purpose: ' +
        '<span class="mono">./install.sh --repair</span> puts them back as the ' +
        'repository has them, and sets the edits aside rather than throwing them away: ' +
        '<span class="mono">git stash pop</span> brings them back.</p>'
      : '') +
    '<div class="row" style="margin-top:.7rem">' +
      '<button class="btn sm" data-selfcheck="run">Check again</button></div>' +
    '</div>';
}

async function runSelfCheck(btn) {
  const box = document.getElementById('selfcheck');
  if (btn) { btn.disabled = true; btn.textContent = 'Checking…'; }
  else if (box) box.innerHTML = '<div class="panel"><p class="tiny muted">Checking…</p></div>';
  try {
    renderSelfCheck(await api('/api/doctor'));
  } catch (e) {
    if (box) box.innerHTML = '<div class="panel"><p class="tiny bad">' +
      'The self-check could not run. Details are in data/elmer.log.</p></div>';
  }
}

document.addEventListener('click', e => {
  const b = e.target.closest('[data-selfcheck]');
  if (b) runSelfCheck(b);
  const f = e.target.closest('[data-fix]');
  if (f) runFix(f);
});

/* ------------------------------------------------------- other ELMERs here */
/* A unit on its own has no way of knowing the shack Pi is up, or that four
   tables are already playing. Saying so is most of the value; what to do about
   it is the rest.

   It says how many and not who. A hall with nine units in it would put nine
   names, nine addresses and nine version strings on the dashboard, and none of
   them answers the only question the operator has, which is what this unit
   should do about the others. There are three answers, and this panel is those
   three:

     Independently  run a tournament for the players in front of this unit
     Host           run a net from here for everyone who reports in
     Table          take a table under a net somebody else is running

   The tournaments themselves are named, because that is the one choice here
   that needs a name on it: Technician in this corner, General in that one,
   Extra in the next room, and a unit joining has to say which. Nothing is
   started on a neighbour's say-so - the roles are offered on this screen and
   taken by somebody pressing one. */

let peersQuiet = false;          // "not now" lasts until the page is reloaded
let peerState = {};

function peerHeadline(n, nets) {
  if (!n) return (nets || []).length === 1 ? 'A game was found on the network.'
                                           : 'Games were found on the network.';
  return n === 1 ? 'Another ELMER is on the network.'
                 : n + ' other ELMERs are on the network.';
}

/* What a net is doing, so a person can tell a waiting room from a game
   under way from a break between. */
function netState(n) {
  if (n.mode === 'intermission') return 'intermission';
  if (n.mode === 'study') return 'studying';
  if (n.round) return 'round ' + n.round;
  return 'waiting for players';
}

/* What is going on out there, in one line. */
function peerStanding(d) {
  const s = d.summary || {}, me = d.me || {}, nets = s.nets || [];
  if (me.hosting) {
    const u = me.units || 0;
    return 'This unit is running <b>' + escapeHTML(me.name || 'a net') + '</b>' +
      (u ? ', with ' + u + ' table' + (u === 1 ? '' : 's') + ' reporting in.' : '.');
  }
  if (me.table_of) {
    return 'This unit is a table in <b>' +
      escapeHTML(me.table_in || 'somebody else’s net') + '</b>.';
  }
  if (nets.length > 1) {
    return nets.length + ' nets are running out there. A table can only be in one.';
  }
  if (nets.length) {
    return '<b>' + escapeHTML(nets[0].name) + '</b> is running out there, and ' +
           'this unit can take a table in it.';
  }
  if (s.playing) return 'A tournament is running out there, on its own table.';
  return 'Nobody is playing. A tournament takes two minutes and somebody to start it.';
}

function netButton(n) {
  // How big it already is, inside the button: two of these sit side by side,
  // and a table count floating between them belongs to neither.
  const tables = n.units
    ? ' <span class="count">&middot; ' + n.units + ' table' +
      (n.units === 1 ? '' : 's') + '</span>' : '';
  return '<button class="btn sm" data-role="table" data-net="' +
    escapeHTML(n.url) + '">Join ' + escapeHTML(n.name) + tables +
    ' <span class="count">&middot; ' + escapeHTML(netState(n)) + '</span></button>';
}

/* The picker that names a net before it is opened. Three tournaments on one
   network are told apart by their material, so it is chosen here rather than
   left until the first round. */
function hostPicker(d) {
  const opts = (d.difficulties || []).map(
    ([key, label]) => '<option value="' + escapeHTML(key) + '">' +
                      escapeHTML(label) + '</option>').join('');
  return '<span class="row" style="gap:.4rem">' +
    '<button class="btn sm primary" data-role="host">Host</button>' +
    (opts ? '<select class="btn sm" id="host-difficulty">' + opts + '</select>' : '') +
    '</span>';
}

function roleRow(head, what) {
  return '<li class="role">' + head +
         '<span class="tiny muted">' + what + '</span></li>';
}

function currentRole(what) {
  return '<span class="pill good">' + what + '</span>';
}

function renderPeers(d) {
  const box = document.getElementById('peers');
  if (!box) return;
  // The panel redraws on a timer, and a redraw that forgets which tournament
  // the operator had just picked is worse than no redraw at all.
  const picked = (document.getElementById('host-difficulty') || {}).value;
  const s = d.summary || {}, me = d.me || {}, nets = s.nets || [];
  // Company heard, or a game found by looking: either is worth the panel.
  if (peersQuiet || (!s.count && !nets.length)) { box.innerHTML = ''; return; }
  // Nothing is "current" on a unit with no tournament running on it.
  const now = me.hosting ? 'host'
            : me.table_of ? 'table'
            : me.playing_here ? 'alone' : '';

  const rows = [
    roleRow(now === 'alone' ? currentRole('Independently')
              : '<button class="btn sm" data-role="alone">Independently</button>',
            'Run a tournament on this unit for the players in front of it, and ' +
            'leave the others to themselves.' +
            (now === 'alone' ? ' <b>This is what it is doing now.</b>' : '')),
    roleRow(now === 'host' ? currentRole('Host') : hostPicker(d),
            'Run a net from here: this unit sets the question and keeps the ' +
            'leaderboard, and every unit that joins it answers the same one.' +
            (now === 'host'
              ? ' <b>This is what it is doing now.</b> ' +
                '<a href="/net">Back to net control &rarr;</a>' : '')),
    // A table in a net is a place to go, not a badge: the table screen is
    // where the join code is and where the hall's questions land.
    roleRow(now === 'table' ? '<a class="pill good" href="/party/1" style="text-decoration:none">Table</a>'
              : (nets.length
                  ? '<span class="row" style="gap:.4rem">' +
                    nets.map(netButton).join('') + '</span>'
                  : '<span class="pill">Table</span>'),
            'Keep this unit’s own players and its own screen, and hand the ' +
            'scores to whoever is running the net.' +
            (now === 'table' ? ' <b>This is what it is doing now.</b> ' +
                '<a href="/party/1">To the table screen, with the join code &rarr;</a>'
              : nets.length ? ''
              : ' <b>Nothing to join yet</b> — a table becomes possible the ' +
                'moment one of them opens a net.')),
  ];

  box.innerHTML =
    '<div class="panel"><div class="panel-title">' + peerHeadline(s.count, nets) + '</div>' +
    '<p class="tiny">' + peerStanding(d) +
      (s.with_fix ? ' One of them has a GPS fix, which this unit will use if it ' +
                    'has none of its own.' : '') +
    '</p>' +
    '<p class="tiny muted">A tournament here can be run three ways:</p>' +
    '<ul class="roles">' + rows.join('') + '</ul>' +
    '<div class="row" style="gap:.5rem;margin-top:.6rem">' +
      '<a class="btn sm ghost" href="/net/board">Big board</a>' +
      '<button class="btn sm ghost" data-peers="hide">Not now</button>' +
    '</div></div>';

  const pick = document.getElementById('host-difficulty');
  if (pick && picked) pick.value = picked;
}

/* Taking a role. Each one is this unit's own decision about itself: nothing
   here reaches out and changes what a neighbour is doing. */
async function takeRole(role, netUrl) {
  if (role === 'host') {
    const pick = document.getElementById('host-difficulty');
    location.href = '/net' + (pick ? '?difficulty=' + encodeURIComponent(pick.value) : '');
    return;
  }
  const me = peerState.me || {};
  // Going independent while running a hall closes the net under everybody in
  // it. A tournament other people are in is not something to end on one
  // mis-aimed press.
  if (role === 'alone' && me.hosting &&
      !confirm('Close the net? Tables in it will find it gone and carry on ' +
               'by themselves.')) return;
  try {
    if (role === 'alone') {
      await postJSON('/api/party/net', { join: false });
      await postJSON('/api/net/end', {});
    } else if (role === 'table') {
      if (!netUrl) return;
      await postJSON('/api/party/net', { url: netUrl });
    }
  } catch (e) { return; }               // api() has already said so on screen
  location.href = '/party/1';
}

async function pollPeers() {
  try {
    peerState = await api('/api/peers');
    renderPeers(peerState);
  } catch (e) { /* quiet */ }
}

/* Look for a game: the sweep asks every address on this unit's subnets on
   ELMER's port and the server remembers what answered for a minute, so the
   ordinary panel shows it - the same panel, whether heard or found. It
   also un-hides a panel that "Not now" put away, because the press is the
   person changing their mind. */
async function scanForGames(button) {
  const said = document.getElementById('scan-said');
  button.disabled = true;
  if (said) said.textContent = 'looking…';
  let d;
  try {
    d = await api('/api/nets/scan', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
  } catch (e) {
    button.disabled = false;
    if (said) said.textContent = 'could not look - see data/elmer.log';
    return;
  }
  button.disabled = false;
  const n = (d.nets || []).length;
  if (said) said.textContent = n
    ? n + ' net' + (n === 1 ? '' : 's') + ' found - shown at the top of the page'
    : 'no game found - ' + d.asked + ' addresses asked, ' + d.answered + ' ELMER' +
      (d.answered === 1 ? '' : 's') + ' answered, none running a net';
  peersQuiet = false;
  await pollPeers();
  const box = document.getElementById('peers');
  if (n && box && box.firstElementChild) box.firstElementChild.scrollIntoView({behavior: 'smooth', block: 'nearest'});
}

document.addEventListener('click', e => {
  const sc = e.target.closest('[data-scan-games]');
  if (sc) { scanForGames(sc); return; }
  if (e.target.closest('[data-peers="hide"]')) {
    peersQuiet = true;
    const box = document.getElementById('peers');
    if (box) box.innerHTML = '';
    return;
  }
  const b = e.target.closest('[data-role]');
  if (b) takeRole(b.getAttribute('data-role'), b.getAttribute('data-net'));
});

pollPeers();
setInterval(pollPeers, 20000);
