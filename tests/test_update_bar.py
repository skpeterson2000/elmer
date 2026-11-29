#!/usr/bin/env python3
"""The update job on the dashboard, in the browser: the bar and its steps.

    python3 tests/test_update_bar.py

The bar is drawn from the job's own fraction - steps over, the install step
by packages - and says which step of how many it is on, so it is checked
against a job handed to it rather than a real update. Then the strip: a
package still waiting for somebody is said there after the reload, until
it is in, and a newer update waiting takes the strip back from a finished
one. And the follow: through a restart, when the server does not answer for
a while, to the end, where a package still needed keeps the words on the
screen instead of reloading them away - the bug this replaced.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer
import _browser  # noqa: E402

FAILS = []


def check(label, got, want):
    ok = got == want
    # ascii(), not repr(): a Windows console is cp1252 and has no tick mark,
    # and printing the marks this test reads took the test down there.
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {ascii(got)}" + ("" if ok else f"  (wanted {ascii(want)})"))
    if not ok:
        FAILS.append(label)


JS = r"""
(async () => {
  const out = {};
  const step = (key, label, state, words) => ({key, label, state, words: words || ''});
  const job = (states, extra) => Object.assign({
    running: true, ok: null, to: null, packages: {done: 0, of: 0}, still_needed: [], by_hand: null,
    steps: [step('fetch', 'Fetching the new version', states[0], '1 change'),
            step('apply', 'Putting it in place', states[1]),
            step('check', 'Checking what it needs', states[2]),
            step('install', 'Installing what it needs', states[3]),
            step('restart', 'Starting again on it', states[4])]}, extra || {});
  const html = j => { const d = document.createElement('div'); d.innerHTML = updateRunHTML(j); return d; };

  let d = html(job(['done', 'done', 'done', 'doing', 'todo'],
                   {fraction: 0.7, step_of: [3, 5], packages: {done: 1, of: 2, now: 'scipy'}}));
  out.running_text = d.querySelector('.small').textContent;
  out.running_width = d.querySelector('.meter i').style.width;
  out.running_aria = d.querySelector('[role="progressbar"]').getAttribute('aria-valuenow');
  out.marks = [...d.querySelectorAll('li')].map(li => li.textContent.trim()[0]).join('');

  d = html(job(['done', 'failed', 'skipped', 'skipped', 'skipped'],
               {running: false, ok: false, fraction: 1, step_of: [5, 5]}));
  out.failed_text = d.querySelector('.small').textContent;
  out.failed_fill = d.querySelector('.meter i').className;

  const waitingFor = job(['done', 'done', 'done', 'you', 'done'],
    {running: false, ok: true, to: 'abc1234', fraction: 1, step_of: [5, 5],
     still_needed: [{pip: 'sounddevice', module: 'sounddevice', apt: 'python3-sounddevice'}],
     by_hand: {command: './install.sh --update', words: 'Run ./install.sh --update in ELMER’s folder.'}});
  d = html(waitingFor);
  out.done_text = d.querySelector('.small').textContent;
  out.still = d.textContent.includes('Still to do: sounddevice is not installed yet') &&
              d.textContent.includes('./install.sh --update');

  const bad = job(['done', 'done', 'done', 'done', 'todo'], {fraction: 0.8, step_of: [4, 5]});
  bad.steps[0].words = '<img src=x onerror=alert(1)>';
  out.injected = html(bad).querySelector('img') !== null;

  // The strip, after the reload: a package still waiting is said there.
  const base = {state: {checkout: true, head: 'abc1234'}, status: {checked_at: Date.now() / 1000, behind: 0, commits: []},
                local: true, blocked: null};
  renderUpdate(Object.assign({}, base, {last_run: waitingFor}));
  out.strip_still = document.getElementById('update-strip').textContent.includes('Still to do');
  // A newer update waiting takes the strip back from a finished one.
  const finished = Object.assign({}, waitingFor, {still_needed: [], by_hand: null});
  renderUpdate(Object.assign({}, base, {status: {checked_at: Date.now() / 1000, behind: 2,
    commits: [{short: 'def5678', subject: 'Something new'}]}, last_run: finished}));
  out.strip_waiting = document.getElementById('update-strip').textContent.includes('An ELMER update is waiting');

  // The follow: running, the server away for a restart, then over with a
  // package still needed - which stays on the screen.
  const answers = [job(['done', 'done', 'done', 'done', 'doing'], {fraction: 0.8, step_of: [4, 5]}), 'down', 'down',
                   waitingFor];
  const realFetch = window.fetch;
  window.fetch = async () => {
    const a = answers.shift();
    if (a === 'down') throw new TypeError('Failed to fetch');
    return {ok: true, json: async () => ({ok: true, progress: a})};
  };
  const box = document.createElement('div');
  document.body.appendChild(box);
  await followUpdate(box);
  window.fetch = realFetch;
  out.follow_end = box.textContent.includes('Updated to abc1234') && box.textContent.includes('Still to do');
  out.follow_all_read = answers.length === 0;
  return JSON.stringify(out);
})()
"""


def main():
    check("chromium is on this machine", bool(_browser.available()), True)
    if not _browser.available():
        print("\nFAILED: this test needs chromium")
        return 1
    port = _browser._free_port()
    server = subprocess.Popen(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, %r)\nfrom elmer.app import app\n"
         "app.run(host='127.0.0.1', port=%d, threaded=True, use_reloader=False)" % (str(ROOT), port)],
        env=dict(os.environ), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(150):
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=1).close()
                break
            except Exception:
                time.sleep(0.2)
        else:
            raise SystemExit("the throwaway server never answered")
        got = json.loads(_browser.evaluate("http://127.0.0.1:%d/" % port, JS, settle=2.0))
    finally:
        server.terminate()

    print("\n-- the bar counts steps --")
    check("which step of how many, and the packages within it", got["running_text"],
          "Updating — step 4 of 5: installing what it needs (1 of 2 packages)")
    check("  the bar at the job's own fraction", (got["running_width"], got["running_aria"]), ("70%", "70"))
    check("  each step marked: over, over, over, under way, to come", got["marks"], "✓✓✓…·")
    check("a stopped update says where, and that nothing after it was done", got["failed_text"],
          "The update stopped at “putting it in place”. Nothing after that step was done.")
    check("  in amber, not green", got["failed_fill"], "fill-mid")
    check("a finished one names the commit", got["done_text"], "Updated to abc1234.")
    check("  and says what is still to do, and what to run", got["still"], True)
    check("words from the server are text, never markup", got["injected"], False)

    print("\n-- the strip, after the reload --")
    check("a package still waiting is said there", got["strip_still"], True)
    check("a newer update waiting takes the strip back", got["strip_waiting"], True)

    print("\n-- following it through the restart --")
    check("the server away for a while is waited out", got["follow_all_read"], True)
    check("  and a package still needed stays on the screen, not reloaded away", got["follow_end"], True)

    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
