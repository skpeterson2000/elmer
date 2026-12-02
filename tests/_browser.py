"""The smallest devtools client that will load a page and run a script in it.

For tests that need a real browser: a page's inline script either runs or it
does not, and nothing short of a JavaScript engine can say which. Chromium's
own --screenshot stopped noticing page loads after the upgrade to 152;
driving it over the devtools protocol does not depend on that. Pure Python -
the websocket handshake, masked client frames, and a handful of CDP calls -
so the test suite needs nothing installed beyond the browser the kiosk
already runs.

    from _browser import evaluate
    value = evaluate("http://127.0.0.1:5079/party", "typeof tick")

A page a test writes for itself goes through `serve()`, not a file:// URL:
Ubuntu's Chromium is a snap, and a snap has a /tmp of its own, so a page in
this process's temporary directory is a page that browser cannot see.

Nothing here waits for ever. A page that stops answering - a script whose
promise never settles, a renderer that has gone - fails the test after
ANSWER_S with a line that says so. It used to hang the CI job for six hours
with nothing printed.
"""
import atexit, base64, contextlib, functools, http.server, json, os, shutil, socket, struct, subprocess
import re, tempfile, threading, time, urllib.request
from pathlib import Path

ANSWER_S = 60.0             # the longest the browser may be silent before the test fails


class PageSilent(RuntimeError):
    """The browser stopped answering: the test fails rather than hangs."""


@contextlib.contextmanager
def serve(directory):
    """Serve `directory` on a loopback port for as long as the block runs.
    Yields the base URL, without a trailing slash."""
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass                        # a request log line per file is noise in a test

    handler = functools.partial(Quiet, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="test-pages")
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


@functools.lru_cache(maxsize=None)
def available():
    """A Chromium-family browser that actually runs, or None. Asked once per
    script: the answer does not change, and on Linux asking runs the browser.

    Raspberry Pi OS has `chromium`. GitHub's Ubuntu runners have Google Chrome
    under its own name, and an Ubuntu `chromium-browser` that is a stub
    printing "install the snap" and exiting non-zero - so each candidate is
    asked for its version before it is trusted.
    """
    for name in ("chromium", "google-chrome-stable", "google-chrome", "chrome",
                 "chromium-browser"):
        path = shutil.which(name)
        if not path:
            continue
        try:
            ok = subprocess.run([path, "--version"], capture_output=True,
                                timeout=20).returncode == 0
        except Exception:
            ok = False
        if ok:
            return path
    # Windows: Edge is Chromium and is on every machine; Chrome may be. Both
    # sit at known paths, and neither is asked for its version - on Windows
    # that opens a tab in the browser the person is using, not a probe.
    if os.name == "nt":
        for env, tail in (("ProgramFiles(x86)", r"Microsoft\Edge\Application\msedge.exe"),
                          ("ProgramFiles", r"Microsoft\Edge\Application\msedge.exe"),
                          ("ProgramFiles", r"Google\Chrome\Application\chrome.exe"),
                          ("LocalAppData", r"Google\Chrome\Application\chrome.exe")):
            base = os.environ.get(env)
            if base and os.path.isfile(os.path.join(base, tail)):
                return os.path.join(base, tail)
    return None


_next_port = [0]


def _free_port():
    """A port nothing is listening on, for a server or a browser to take.

    Asking the system for any free one and letting it go before the server
    binds it is safe with one script running at a time. With several side
    by side (tools/runtests.py), a script beside this one could be handed
    the same port in that gap, and talk to the wrong ELMER. So the runner
    gives each script running at once a block of its own (ELMER_TEST_PORTS,
    "lo-hi"), below the range the system hands out, and ports come from it
    in turn. A script run by itself asks the system, as before."""
    block = os.environ.get("ELMER_TEST_PORTS", "")
    if re.fullmatch(r"\d+-\d+", block):
        lo, hi = (int(n) for n in block.split("-"))
        for port in range(max(lo, _next_port[0]), hi):
            with socket.socket() as s:
                try:
                    s.bind(("127.0.0.1", port))
                except OSError:
                    continue
            _next_port[0] = port + 1
            return port
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def evaluate(url, js, width=1024, height=600, settle=2.0, port=None, flags=(), cookies=None,
             out=None, clip=None):
    """Load `url` in a headless Chromium, wait `settle` seconds, return `js`.

    One browser per test script, not one per call. Starting Chromium was a
    second or more on a CI runner, several on Windows, and the suite started
    it over a hundred times. So the first call starts one and the rest reuse
    it; it is stopped when the script ends. Each call still gets a browser
    context of its own - its own cookies, storage and cache, as separate as
    the fresh profile each call used to have - which is closed after it, so
    no call sees anything another left behind.

    A call that names its own `port` gets a browser of its own on that port,
    as every call used to, and so does every call when ELMER_TEST_FRESH_BROWSER
    is set - the way back, if sharing is ever suspected. A browser that has
    died or stopped answering is put away, and the call starts another.

    `out` writes a PNG of the page as well, and `clip` is a CSS selector to
    crop it to - which is the difference between a picture of a page and a
    picture of the thing being explained. See tools/guideshots.py, which is
    what this is for: figures for the guide that are taken from the running
    program and can be taken again, rather than drawn once by hand and left
    to go stale as the program moves under them.
    """
    chromium = available()
    if not chromium:
        raise RuntimeError("no chromium on this machine")
    fresh = port is not None or bool(os.environ.get("ELMER_TEST_FRESH_BROWSER"))
    # A cold Chromium sometimes dies at launch and never binds its debug port
    # - a race that has nothing to do with the page under test. Retrying the
    # whole launch turns that flake into a pass rather than a red build; a
    # genuine failure (no browser, a real page fault) still fails, because it
    # fails the same way every attempt.
    last = None
    with _lock:
        for attempt in range(3):
            browser = None
            try:
                browser = _Browser(chromium, port or _free_port(), tuple(flags), width, height) if fresh \
                    else _shared(chromium, tuple(flags), width, height)
                return browser.drive(url, out, width, height, js, settle, cookies, clip)
            except _LaunchFlake as exc:
                last = exc
                if browser is not None and not fresh:
                    _forget(browser)
                time.sleep(0.5)
            except (PageSilent, OSError):
                # A browser that went quiet is not trusted with the next call.
                if browser is not None and not fresh:
                    _forget(browser)
                raise
            finally:
                if fresh and browser is not None:
                    browser.close()
    raise SystemExit(str(last) if last else "chromium never launched")


class _LaunchFlake(Exception):
    """Chromium did not come up this time; the launch is worth retrying."""


_lock = threading.RLock()
_browsers = {}                  # flags -> the browser this script shares


def _shared(chromium, flags, w, h):
    browser = _browsers.get(flags)
    if browser is not None and browser.alive():
        return browser
    if browser is not None:
        _forget(browser)
    browser = _Browser(chromium, _free_port(), flags, w, h)
    _browsers[flags] = browser
    return browser


def _forget(browser):
    for key, held in list(_browsers.items()):
        if held is browser:
            del _browsers[key]
    browser.close()


@atexit.register
def _close_all():
    for browser in list(_browsers.values()):
        browser.close()
    _browsers.clear()


class _Socket:
    """One devtools websocket: the browser's own, or one page's."""

    def __init__(self, port, path, url=""):
        self.url = url
        self.s = socket.create_connection(("127.0.0.1", port))
        self.s.settimeout(ANSWER_S)
        self.s.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n"
                        f"Sec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            try:
                chunk = self.s.recv(4096)
            except socket.timeout:
                raise PageSilent(f"the browser did not open its devtools socket in {ANSWER_S:.0f} s") from None
            if not chunk:
                raise PageSilent("the browser closed its devtools socket before the handshake")
            buf += chunk
        self.buf = buf.split(b"\r\n\r\n", 1)[1]
        self.next_id = 1
        # A native dialog - alert(), confirm(), prompt() - with nobody to
        # answer it. Headless Chromium closes it on its own and, in the builds
        # this has been seen on, takes the renderer down with it; after that
        # the Runtime.evaluate in flight is never answered and the test hangs
        # for ever with nothing printed. Found the first time a page was
        # driven with two accounts on the unit, which is when ELMER offers a
        # password in a confirm(). Answered here, with Cancel, the moment it
        # opens: the dialog closes cleanly and the page goes on. Cancel is the
        # answer that changes nothing.
        self.dialogs = 0

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass

    def _send(self, obj):
        data = json.dumps(obj).encode()
        mask = os.urandom(4)
        head = bytes([0x81])
        n = len(data)
        if n < 126: head += bytes([0x80 | n])
        elif n < 65536: head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else: head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _fill(self):
        try:
            chunk = self.s.recv(65536)
        except socket.timeout:
            raise PageSilent(f"the browser said nothing for {ANSWER_S:.0f} s: a script that "
                             f"never finished, or a page that never loaded ({self.url})") from None
        if not chunk:
            raise PageSilent(f"the browser closed the connection ({self.url})")
        self.buf += chunk

    def _recv(self):
        while len(self.buf) < 2:
            self._fill()
        n = self.buf[1] & 0x7F; off = 2
        if n == 126:
            while len(self.buf) < 4: self._fill()
            n = struct.unpack(">H", self.buf[2:4])[0]; off = 4
        elif n == 127:
            while len(self.buf) < 10: self._fill()
            n = struct.unpack(">Q", self.buf[2:10])[0]; off = 10
        while len(self.buf) < off + n:
            self._fill()
        payload, self.buf = self.buf[off:off + n], self.buf[off + n:]
        return json.loads(payload)

    def call(self, method, **params):
        ident = self.next_id
        self.next_id += 1
        self._send({"id": ident, "method": method, "params": params})
        while True:
            msg = self._recv()
            if msg.get("method") == "Page.javascriptDialogOpening":
                self.dialogs += 1
                self._send({"id": 900000 + self.dialogs, "method": "Page.handleJavaScriptDialog",
                            "params": {"accept": False}})
                continue
            if msg.get("method") == "Inspector.targetCrashed":
                raise RuntimeError("the page crashed under the test")
            if msg.get("id") == ident:
                if "error" in msg and method.startswith("Target."):
                    raise _LaunchFlake(f"{method}: {msg['error'].get('message')}")
                return msg.get("result", msg)


def _profile_base(chromium):
    """Where a throwaway profile goes: the system's temporary folder, except
    for a browser that is a snap (Ubuntu's chromium is), which has a /tmp of
    its own, private, under /tmp/snap-private-tmp. A profile made in our /tmp
    was written into the snap's: ours stayed empty, our rmtree removed the
    empty folder, and the profile - about 280 files - stayed in the snap's
    until a reboot. A suite run left some 20,000 there, and the runs of a
    few weeks filled /tmp's million inodes on 2026-12-02, so that nothing
    could be made in /tmp at all. A snap can write in ~/snap/<name>/common,
    and so can we, so the profile goes there and is thrown away whole."""
    if chromium and (str(chromium).startswith("/snap/") or os.path.realpath(chromium) == "/usr/lib/snapd/snapd"):
        base = Path.home() / "snap" / Path(chromium).name / "common"
        try:
            base.mkdir(parents=True, exist_ok=True)
            return str(base)
        except OSError:
            pass
    return None


class _Browser:
    """A headless Chromium, and the pages it is asked to drive."""

    def __init__(self, chromium, port, flags, w, h):
        self.port = port
        # A profile of its own, thrown away after: a headless browser sharing
        # the profile of the one the person is using would be a tab in their
        # face on Windows, and a locked profile elsewhere. Made where we can
        # see it to throw it away (_profile_base).
        self.profile = tempfile.mkdtemp(prefix="elmer-browser-", dir=_profile_base(chromium))
        self.proc = subprocess.Popen(
            [chromium, "--headless=new", "--disable-gpu", "--no-sandbox",
             "--disable-dev-shm-usage", f"--remote-debugging-port={port}",
             f"--user-data-dir={self.profile}", "--no-first-run",
             f"--window-size={w},{h}", *flags, "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.sock = None
        # Unset until it answers. A Chromium that quits before answering
        # leaves the loop by its break, not its end, and that was an
        # UnboundLocalError, which the caller does not retry, rather than a
        # launch flake, which it does.
        version = None
        for _ in range(200):          # a cold Chromium on a Pi can take 30 s to answer
            try:
                version = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version"))
                break
            except Exception:
                if self.proc.poll() is not None:
                    break
                time.sleep(0.2)
        if not version:
            quit_early = self.proc.poll() is not None
            self.close()
            raise _LaunchFlake("chromium quit before it answered on the debugging port" if quit_early
                               else "chromium never answered on the debugging port")
        self.sock = _Socket(port, version["webSocketDebuggerUrl"].split(f":{port}", 1)[1])

    def alive(self):
        return self.proc.poll() is None and self.sock is not None

    def close(self):
        if self.sock is not None:
            self.sock.close()
            self.sock = None
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        # On Windows the browser's own children hold files in the profile
        # for a moment after it has gone, and a file in use cannot be
        # removed there, so one try left the profile in %TEMP% - which
        # test_browser_profile caught on CI's Windows runner. Tried again
        # for a few seconds, until it is gone.
        for _ in range(40):
            shutil.rmtree(self.profile, ignore_errors=True)
            if not os.path.exists(self.profile):
                break
            time.sleep(0.25)

    def drive(self, url, out, w, h, js, settle, cookies, clip):
        # A context of its own for this call - cookies, storage and cache as
        # separate as a fresh profile - and a page in it, both closed after.
        context = self.sock.call("Target.createBrowserContext", disposeOnDetach=False)["browserContextId"]
        target = None
        page = None
        try:
            target = self.sock.call("Target.createTarget", url="about:blank", browserContextId=context,
                                    width=w, height=h)["targetId"]
            # A page that closes as it is opened, before anything has been
            # asked of it, is the browser not bringing it up - under a busy
            # machine, now and then - and is worth a fresh browser and another
            # go, as a launch that never answered is. Nothing has happened on
            # the page yet, so trying again cannot do anything twice.
            try:
                page = _Socket(self.port, f"/devtools/page/{target}", url)
                page.call("Page.enable")
            except (PageSilent, OSError) as exc:
                raise _LaunchFlake(f"the page did not open: {exc}") from None
            return _drive(page, url, out, w, h, js, settle, cookies, clip)
        finally:
            if page is not None:
                page.close()
            try:
                if target:
                    self.sock.call("Target.closeTarget", targetId=target)
                self.sock.call("Target.disposeBrowserContext", browserContextId=context)
            except (PageSilent, OSError, _LaunchFlake, RuntimeError):
                pass


def _drive(page, url, out, w, h, js, settle, cookies, clip):
    # Up to the page being loaded, a broken connection is the browser, not
    # the test - Chromium under a busy machine now and then resets a page as
    # it loads - and loading it again is what a reload does, with the test's
    # own script not yet run. So it is a launch that did not take, and is
    # tried again on a fresh browser. After this, a failure is the test's.
    try:
        _load(page, url, w, h, cookies)
    except (PageSilent, OSError) as exc:
        raise _LaunchFlake(f"the page did not load: {exc}") from None
    return _after_load(page, url, out, js, settle, clip)


def _load(page, url, w, h, cookies):
    page.call("Page.enable")
    page.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False)
    # Signed in before the page is asked for. ELMER's own pages send a
    # browser that has not said who it is to the door at /who, which is the
    # point of that door - so a test driving a page says who it is first,
    # the same as a person.
    for name, value in sorted((cookies or {}).items()):
        page.call("Network.setCookie", name=name, value=str(value), url=url)
    page.call("Page.navigate", url=url)
    # The page is loaded before it is settled. `settle` was a plain sleep,
    # so it was buying two things at once - waiting for the scripts to
    # arrive, and waiting for whatever the page does afterwards - and on a
    # machine busy running the rest of the suite the first of those ate the
    # whole budget. A test would then call a function the page had not
    # finished defining and report the page as broken: "antennaFields is
    # not defined", twelve dead calculators, one slow load. Loading is
    # waited for now, up to fifteen seconds, and `settle` is spent on what
    # it was meant for. Tests that wait for their own function as well lose
    # nothing by it.
    waited = 0.0
    while waited < 15.0:
        ready = page.call("Runtime.evaluate", returnByValue=True, expression="document.readyState")
        if (ready.get("result") or {}).get("value") == "complete":
            break
        time.sleep(0.1)
        waited += 0.1


def _after_load(page, url, out, js, settle, clip):
    time.sleep(settle)
    value = None
    if js:
        got = page.call("Runtime.evaluate", expression=js, returnByValue=True, awaitPromise=True)
        value = (got.get("result") or {}).get("value")
        if got.get("exceptionDetails"):
            value = "EXCEPTION " + str(got["exceptionDetails"].get("text"))
    if out:
        window = None
        if clip:
            # Where the thing being explained actually sits, asked of the
            # page rather than guessed at. A figure cropped to the panel is
            # worth three of the whole window with the panel somewhere in it.
            box = page.call("Runtime.evaluate", returnByValue=True, expression=(
                "(() => { const el = document.querySelector(" + json.dumps(clip) + ");"
                " if (!el) return null; const r = el.getBoundingClientRect();"
                " return {x: r.x + window.scrollX, y: r.y + window.scrollY,"
                " width: r.width, height: r.height}; })()"))
            window = ((box.get("result") or {}).get("value")) or None
        args = {"format": "png"}
        if window and window["width"] > 1 and window["height"] > 1:
            pad = 10
            args["clip"] = {"x": max(0, window["x"] - pad), "y": max(0, window["y"] - pad),
                            "width": window["width"] + pad * 2,
                            "height": window["height"] + pad * 2, "scale": 1}
            args["captureBeyondViewport"] = True
        shot = page.call("Page.captureScreenshot", **args)
        open(out, "wb").write(base64.b64decode(shot["data"]))
    return value
