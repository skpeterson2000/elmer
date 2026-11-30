#!/usr/bin/env python3
"""ELMER - a study assistant and game for radio theory and propagation.

    ./elmer.py                 serve on http://0.0.0.0:5000
    ./elmer.py --kiosk         serve, and open full screen on this machine
    ./elmer.py --install-launcher   add ELMER to the applications menu
    ./elmer.py --doctor        self-check and print every URL to try
    ./elmer.py --build         rebuild the question pools from data/raw
    ./elmer.py --fetch         re-download the source pools, then rebuild
    ./elmer.py --stats         print progress to the terminal
    ./elmer.py --update        pull the latest ELMER and restart onto it
    ./elmer.py --log-level DEBUG   verbose console output
"""
import argparse
import os
import secrets
import signal
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _update_command(update, apply_it, assume_yes):
    """--update and --update-check, from the terminal.  True if all is well."""
    print("\n  Checking for updates...")
    status = update.check()
    state = status if status.get("checkout") else update.state()

    if status.get("error"):
        print(f"\n  {status['error']}")
        if not state.get("checkout"):
            print("\n  This directory was copied rather than cloned, so there is")
            print("  no link back to where ELMER comes from. To give it one:")
            print("\n      ./install.sh --connect")
            print("\n  which asks first, explains itself, and overwrites nothing.")
            print("  (./elmer.py --adopt makes the link alone, without")
            print("  offering to bring these files up to the release.)\n")
        else:
            print()
        return False

    print(f"      on {state['head']} ({state['date']}) - {state['subject']}")
    if not status["behind"]:
        print("\n  Already up to date.\n")
        return True

    print(f"\n  {status['behind']} update(s) waiting:\n")
    for commit in status["commits"]:
        print(f"      {commit['short']}  {commit['subject']}")
    why = update.blocked(status)
    if why:
        print(f"\n  Not applying it: {why}\n")
        return False
    if not apply_it:
        print("\n  Apply it with  ./elmer.py --update\n")
        return True
    if not assume_yes:
        try:
            answer = input("\n  Apply it? [Y/n] ").strip().lower()
        except EOFError:
            answer = "n"
        if answer not in ("", "y", "yes"):
            print("  Left alone.\n")
            return True

    ok, message, detail = update.apply()
    if not ok:
        print(f"\n  {message}\n")
        return False
    print(f"\n  {message} - {detail['subject']}")
    if detail.get("rerun_install") and not os.environ.get("ELMER_FROM_INSTALLER"):
        # From install.sh --update the installer goes straight on to do it.
        print()
        update._packages_at_the_terminal()
    print("\n  Start ELMER as usual to run the new code.\n")
    return True


def _wrap(text, width):
    """Break prose to a width, so terminal output stays readable."""
    words, line, out = text.split(), "", []
    for word in words:
        if line and len(line) + 1 + len(word) > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        out.append(line)
    return out


def _not_installed_here():
    """True when this copy cannot run: Flask is not where this Python looks."""
    import importlib.util
    return importlib.util.find_spec("flask") is None


def _ask(question, default_yes=True):
    """A yes or no at the keyboard. With no keyboard the answer is no,
    whatever the default: nothing here starts or removes anything on the
    strength of a pipe."""
    if not sys.stdin or not sys.stdin.isatty():
        return False
    try:
        answer = input(question).strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return not answer.startswith("n") if default_yes else answer.startswith("y")


def _hand_off():
    """This copy is not installed. If another on this machine is, offer to
    start that one; otherwise say what to do, in the words that fit.

    This is the double-click on the wrong folder: the zip that was never
    installed, beside the clone that was. "No module named flask" is true
    and no help. Returns the exit code.
    """
    from elmer import copies
    rows = copies.survey()
    other = copies.best_other(rows)
    print("\n  This copy of ELMER is not installed - Flask is not here.")
    if other:
        print(f"\n  There is an installed ELMER at\n      {other['path']}")
        detail = []
        if other["commit"]:
            detail.append(f"build {other['commit']}")
        if other["answers"]:
            detail.append(f"{other['answers']} answers logged")
        if other["connected"]:
            detail.append("connected to the repository")
        if detail:
            print("      " + ", ".join(detail))
        if _ask("\n  Start that one instead? [Y/n] "):
            import subprocess
            subprocess.Popen(copies.launcher(other["path"]), cwd=other["path"],
                             creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
            print("  Started. This window can be closed.\n")
            return 0
    print("\n  To install this copy, open PowerShell in this folder and run\n"
          "      powershell -ExecutionPolicy Bypass -File install.ps1\n"
          "  (on a Pi: ./install.sh). It fetches what is missing and asks first.\n")
    if len(rows) > 1:
        print("  Every ELMER on this machine:\n")
        for r in rows:
            print("    " + copies.line(r) + "\n")
    return 1


def _copies_command(tidy=False):
    """List the copies; with tidy, offer to remove the empty ones."""
    from elmer import copies
    rows = copies.survey()
    print(f"\n  {len(rows)} cop{'y' if len(rows) == 1 else 'ies'} of ELMER on this machine:\n")
    for r in rows:
        print("    " + copies.line(r) + "\n")
    if not tidy:
        return 0
    empties = [r for r in rows if not r["this"] and not r["progress"]]
    kept = [r for r in rows if not r["this"] and r["progress"]]
    if kept:
        print("  Left alone, because they hold study, settings or reports:")
        for r in kept:
            print(f"      {r['path']}")
        print()
    if not empties:
        print("  Nothing to remove.\n")
        return 0
    if not sys.stdin or not sys.stdin.isatty():
        print("  Removing needs a keyboard to say yes at; nothing was removed.\n")
        return 0
    for r in empties:
        if _ask(f"  Remove {r['path']} - nothing of yours is in it? [y/N] ", default_yes=False):
            ok, why = copies.remove(r["path"])
            print(f"      {'removed' if ok else 'not removed: ' + why}\n")
        else:
            print("      left where it is\n")
    return 0


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="0.0.0.0",
                    help="interface to bind (default: all)")
    ap.add_argument("--port", type=int, default=5000)
    ap.add_argument("--debug", action="store_true",
                    help="Flask debug mode with auto-reload and tracebacks in the browser")
    ap.add_argument("--log-level", default="INFO",
                    choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                    help="console verbosity; the log file always keeps DEBUG")
    ap.add_argument("--no-log-file", action="store_true",
                    help="console only, do not write data/elmer.log")
    ap.add_argument("--kiosk", action="store_true",
                    help="open a full-screen browser on this machine and show "
                         "an Exit button that stops the server")
    ap.add_argument("--open", action="store_true",
                    help="open ELMER in this machine's own browser once it is "
                         "serving - an ordinary window, not the kiosk")
    ap.add_argument("--no-desktop-icon", action="store_true",
                    help="with --install-launcher: menu entry only, "
                         "nothing on the desktop")
    ap.add_argument("--install-launcher", action="store_true",
                    help="add ELMER to the applications menu and the desktop, "
                         "with its icon")
    ap.add_argument("--remove-launcher", action="store_true",
                    help="take the menu entry, icon and desktop shortcut away again")
    ap.add_argument("--doctor", action="store_true",
                    help="check the install and report where to reach it")
    ap.add_argument("--build", action="store_true", help="rebuild pools from data/raw")
    ap.add_argument("--fetch", action="store_true", help="re-download sources, then rebuild")
    ap.add_argument("--stats", action="store_true", help="print progress and exit")
    # The issuer's tool, not a menu item: cuts the supporter key for the
    # name to be printed, for the developer to send back with the thanks.
    # Kept out of --help on purpose - see elmer/supporter.py.
    ap.add_argument("--supporter-key", metavar="NAME", help=argparse.SUPPRESS)
    ap.add_argument("--revoke-key", nargs=2, metavar=("KEY", "NAME"), help=argparse.SUPPRESS)
    ap.add_argument("--issuer-init", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--user", metavar="NAME",
                    help="with --stats, whose progress to print on a shared unit")
    ap.add_argument("--update", action="store_true",
                    help="update this install from the repository it came from")
    ap.add_argument("--update-check", action="store_true",
                    help="report whether an update is waiting, and change nothing")
    ap.add_argument("--prepare", metavar="PLACE",
                    help="fetch and keep what ELMER needs about somewhere you "
                         "are going, while you still have a network - a town "
                         "and state, a grid square, or lat,lon")
    ap.add_argument("--trips", action="store_true",
                    help="list the places already prepared for use off-grid")
    ap.add_argument("--forget-trip", metavar="PLACE",
                    help="drop a prepared destination")
    ap.add_argument("--radius", type=int, default=None, metavar="KM",
                    help="with --prepare, how far around it to fetch "
                         "(default 800 km)")
    ap.add_argument("--report", action="store_true",
                    help="write a problem report - versions, recent errors and "
                         "the tail of the log - with the station's identity "
                         "taken out of it")
    ap.add_argument("--report-with-station", action="store_true",
                    help="with --report, leave the callsign, grid and network "
                         "addresses in. Only do this if you have read it")
    ap.add_argument("--install-report", action="store_true",
                    help="show the record of the last install that stopped, "
                         "and send it home if you say so")
    ap.add_argument("--gps", action="store_true",
                    help="ask the GPS where the station is, and say whether "
                         "ELMER will use it")
    ap.add_argument("--gpsd", metavar="HOST[:PORT]",
                    help="read the GPS on another machine - the Pi with the "
                         "antenna on it. 'off' goes back to the typed QTH, "
                         "'local' to this machine's own gpsd")
    ap.add_argument("--towerwitch-url", metavar="URL",
                    help="a TowerWitch that answers over the network, asked "
                         "when ELMER has no repeaters for where it is "
                         "('off' to forget it)")
    ap.add_argument("--import-repeaters", nargs="?", const=True, metavar="PATH",
                    help="read the repeater list out of a TowerWitch install "
                         "(found automatically, or give the path) and keep a "
                         "copy, so VHF and UHF can name what is in range")
    ap.add_argument("--fetch-places", action="store_true",
                    help="look up the towns around your QTH, for naming what "
                         "an antenna reaches")
    ap.add_argument("--fetch-nifog", action="store_true",
                    help="read the interoperability channels out of the current "
                         "NIFOG and cache them")
    ap.add_argument("--index-library", nargs="?", const=True, metavar="all",
                    help="index the manuals in data/library/ (new and changed "
                         "ones; say 'all' to redo every one)")
    ap.add_argument("--hindcast", nargs="?", const=30, type=int, metavar="DAYS",
                    help="run the propagation forecast blind over the last DAYS "
                         "days (default 30) against the ionosonde record, and "
                         "grade it - by sky, by lead, and against persistence")
    ap.add_argument("--adopt", action="store_true",
                    help="give a copied install a link to the repository so it "
                         "can update itself (./install.sh --connect asks first "
                         "and explains what it is doing)")
    ap.add_argument("--yes", "-y", action="store_true",
                    help="with --update, do not ask before applying it")
    ap.add_argument("--copies", action="store_true",
                    help="list every copy of ELMER on this machine - installed "
                         "or not, which build, how much study in it")
    ap.add_argument("--tidy", action="store_true",
                    help="the same list, then offer to remove the copies that "
                         "hold nothing - one question each, never this one, "
                         "never one with study or settings in it")
    args = ap.parse_args()

    # The other copies, before anything that needs Flask. A machine collects
    # them - a zip here, a clone there, OneDrive's Desktop - and the one that
    # was double-clicked is usually the one that was never installed.
    if args.copies or args.tidy:
        sys.exit(_copies_command(tidy=args.tidy))
    if _not_installed_here():
        sys.exit(_hand_off())

    # A reset asked for from the Developer panel is done here, before the
    # log or the database are opened - the only moment nothing in data/ is
    # held by this process. See elmer/devreset.py.
    from elmer import devreset as _devreset
    _reset_done = _devreset.perform_if_pending()

    from elmer import logs
    log_path = logs.setup(args.log_level, to_file=not args.no_log_file)
    if _reset_done is not None:
        if _reset_done.get("ok"):
            print(f"\n  Reset: {_reset_done.get('count', 0)} thing(s) taken from data/ - "
                  "this unit starts fresh.", flush=True)
        else:
            print(f"\n  Reset could not finish: {_reset_done.get('error')}", flush=True)

    # The kiosk is a Linux appliance: it finds the browser it started by
    # reading /proc, signals it by pid, and expects an X or Wayland session.
    # Somewhere else it would start, open nothing, and leave somebody looking
    # at a terminal wondering - so it says which of those two things happened.
    from elmer import host
    if args.kiosk and not host.can_kiosk():
        print(f"\n  --kiosk needs Linux and this is {host.name()}.")
        print(f"  Serving anyway - open http://localhost:{args.port} in a "
              f"browser.\n")
        args.kiosk = False

    if args.install_launcher or args.remove_launcher:
        if os.name == "nt":
            # The menu entry and the desktop file are the Linux desktop's. On
            # Windows ELMER goes on the Start Menu from the installer, and a
            # .desktop file written here would be a file nothing reads.
            print("\n  On Windows, ELMER goes on the Start Menu from the installer:")
            print("      powershell -ExecutionPolicy Bypass -File install.ps1 -Shortcut\n")
            sys.exit(1)
        from elmer import launcher
        if args.remove_launcher:
            removed = launcher.remove()
            if removed is None:
                # It belongs to another copy of ELMER, which is very likely the
                # one actually in use.  Say where it is rather than taking the
                # menu entry away from it.
                print(f"\n  The menu entry belongs to {launcher.owner()},")
                print("  not to this copy, so it has been left alone.")
                print("  Remove it from there, or delete")
                print(f"      {launcher.entry_path()}\n")
                sys.exit(1)
            print("\n  Removed:" if removed else "\n  Nothing to remove.")
            for path in removed:
                print(f"      {path}")
            print()
            return
        try:
            written = launcher.install(desktop=not args.no_desktop_icon)
        except (OSError, FileNotFoundError) as exc:
            print(f"\n  Could not install the launcher: {exc}\n")
            sys.exit(1)
        print("\n  ELMER is now in the applications menu. Installed:\n")
        for path in written:
            print(f"      {path}")
        print("\n  Clicking it starts ELMER full screen. Right-click the entry")
        print("  and choose \"Open in a window\" for an ordinary window instead.")
        print("  Remove it again with ./elmer.py --remove-launcher\n")
        return

    if args.doctor:
        from elmer.diagnostics import doctor
        sys.exit(0 if doctor(args.port) else 1)

    if args.fetch:
        from elmer.pools.fetch import fetch_all
        fetch_all()
        args.build = True
    if args.build:
        from elmer.pools.build import build_all
        print("Building question pools:")
        build_all()
        if not args.stats:
            return

    if args.issuer_init:
        from elmer import roster
        try:
            pk = roster.init_issuer()
        except FileExistsError as err:
            print(err)
            return
        print(f"issuer key kept at {roster.ISSUER_KEY} - back it up, and keep it out of the repository")
        print(f"public key, for PUBLIC_KEY_HEX in elmer/roster.py:\n  {pk}")
        return

    if args.supporter_key or args.revoke_key:
        from elmer import roster, supporter
        try:
            if args.supporter_key:
                key, count = supporter.issue(args.supporter_key)
                print(f"{key}  {args.supporter_key.strip()}")
            else:
                was = roster.revoke(args.revoke_key[0], args.revoke_key[1])
                count = roster.load()["count"]
                print("taken off the roster" if was else "was not on the roster")
        except (FileNotFoundError, ValueError) as err:
            print(err)
            return
        print(f"{roster.FILE.name}: {count} key{'s' if count != 1 else ''} - commit and push it, "
              "and send the key back with the thanks")
        return

    if args.stats:
        from elmer.report import print_stats
        print_stats(args.user)
        return

    if args.prepare:
        from elmer import trip
        # Flushed, or the fetch's own log line lands above the header.
        print(f"\n  Preparing for {args.prepare}\n", flush=True)
        ok, message, record = trip.prepare(
            args.prepare, args.radius or trip.DEFAULT_RADIUS_KM,
            progress=lambda line: print(f"    {line}"))
        if not record:
            print(f"\n  {message}\n")
            sys.exit(1)
        print(f"\n  {record['name']}  {record['grid']}  "
              f"({record['lat']}, {record['lon']}) - {message}")
        for line in record["have"]:
            print(f"    kept: {line}")
        for line in record["missing"]:
            print(f"    not kept: {line}")
        print("\n  What no preparation can carry with you:\n")
        for title, why in trip.cannot_pack():
            print(f"    {title}")
            for chunk in _wrap(why, 66):
                print(f"      {chunk}")
        print()
        sys.exit(0 if ok else 1)

    if args.forget_trip:
        from elmer import trip
        gone = trip.forget(args.forget_trip)
        print(f"\n  {'forgotten' if gone else 'nothing by that name'}\n")
        sys.exit(0)

    if args.trips:
        from elmer import trip
        rows = trip.listing()
        if not rows:
            print("\n  Nowhere prepared yet. Before you leave a network:")
            print("      ./elmer.py --prepare \"Moab, Utah\"\n")
            sys.exit(0)
        print("\n  Prepared for use off-grid:\n")
        for row in rows:
            when = time.strftime("%Y-%m-%d", time.localtime(row["prepared"]))
            print(f"    {row['name']:28s} {row['grid']:8s} "
                  f"{row['radius_km']} km   {when}")
            for line in row.get("have", []):
                print(f"        {line}")
            for line in row.get("missing", []):
                print(f"        (missing) {line}")
        print("\n  Set the QTH to one of these grid squares on the propagation")
        print("  page and everything ELMER says will be about there.\n")
        sys.exit(0)

    if args.install_report:
        from elmer import installreport
        if not installreport.last():
            print("\n  No install has been recorded on this unit.\n")
            sys.exit(0)
        installreport.main(["show"])
        if installreport.failed() and sys.stdin.isatty():
            reply = input("  Send this to ELMER's maintainer, so the fault can be found? [y/N] ")
            if reply.strip().lower().startswith("y"):
                sys.exit(installreport.main(["send"]))
            print("  Not sent.\n")
        sys.exit(0)

    if args.report or args.report_with_station:
        from elmer import bugreport, db
        try:
            connection = db.connect()
        except Exception:
            connection = None
        path, redacted, text = bugreport.write(
            connection, include_station=args.report_with_station)
        print(f"\n  Written to {path}\n")
        if redacted:
            print("  The callsign, the last two characters of the grid square,")
            print("  any coordinates and the addresses of machines on your")
            print("  network have been taken out. Versions, timings, errors and")
            print("  tracebacks are still in - those are the parts that find a")
            print("  fault.\n")
            print("  Read it before you send it. --report-with-station leaves")
            print("  the identifying detail in, if you would rather.\n")
        else:
            print("  This one has your callsign, grid and network addresses in")
            print("  it, because you asked for that. Read it before you send it.\n")
        if bugreport.CONTACT:
            print(f"  Send it to {bugreport.CONTACT} if you would like somebody")
            print("  to look at it. Nothing is sent anywhere by ELMER itself.\n")
        else:
            print("  ELMER does not send this anywhere. It is a file; it goes")
            print("  where you decide to put it.\n")
        sys.exit(0)

    if args.gpsd:
        from elmer import db, gps
        connection = db.connect()
        wanted = args.gpsd.strip()
        if wanted.lower() in ("off", "none"):
            db.unit_set(connection, "gps", "off")
            print("\n  GPS off. ELMER will use the QTH you typed in.\n")
        else:
            if wanted.lower() in ("local", "localhost", "here"):
                wanted = gps.DEFAULT_HOST
            db.unit_set(connection, "gps", "auto")
            db.unit_set(connection, "gpsd", wanted)
            host, port = gps.target(connection)
            print(f"\n  Reading the GPS at {host}:{port}.")
            found = gps.read_fix(host, port)
            if found:
                from elmer.geocode import to_grid
                print(f"  It answered: {to_grid(found['lat'], found['lon'])} "
                      f"({found['lat']:.5f}, {found['lon']:.5f}).\n")
            else:
                print("  Nothing answered there yet. ELMER will keep asking, "
                      "and\n  use the QTH you typed in meanwhile.\n")
        sys.exit(0)

    if args.gps:
        from elmer import db, gps
        connection = db.connect()
        host, port = gps.target(connection)
        if not gps.enabled(connection):
            print(f"\n  GPS is switched off for this unit "
                  f"(./elmer.py --gpsd {host} turns it back on).\n")
            sys.exit(0)
        print(f"\n  Asking gpsd at {host}:{port} ...")
        found = gps.read_fix(host, port)
        if not found:
            print("\n  No fix. That is not a fault: no GPS, none reachable, or")
            print("  none locked yet. ELMER uses the QTH you typed in until")
            print("  one answers.\n")
            sys.exit(1)
        from elmer.geocode import to_grid
        alt = found.get("alt_m")
        print(f"\n  {to_grid(found['lat'], found['lon'])}  "
              f"{found['lat']:.5f}, {found['lon']:.5f}"
              + (f"  {alt:.0f} m" if alt is not None else ""))
        print(f"  {found['mode']}D fix. ELMER will use this instead of the "
              f"typed QTH.\n")
        sys.exit(0)

    if args.towerwitch_url:
        from elmer import db, repeaters
        connection = db.connect()
        wanted = args.towerwitch_url.strip()
        if wanted.lower() in ("off", "none", ""):
            db.unit_set(connection, "towerwitch_url", "")
            print("\n  Forgotten. ELMER will use what is on disk.\n")
            sys.exit(0)
        db.unit_set(connection, "towerwitch_url", wanted)
        print(f"\n  Asking {wanted} ...")
        rows = repeaters.from_service(wanted, 46.0, -94.0, 100)
        if rows:
            print(f"  It answered with {len(rows)} repeaters. ELMER will ask "
                  f"it\n  whenever it has nothing for where it is.\n")
        else:
            print("  Nothing came back. The address is saved anyway - ELMER")
            print("  will try it when it needs to, and use what is on disk")
            print("  until then.\n")
        sys.exit(0)

    if args.import_repeaters:
        from elmer import repeaters
        where = None if args.import_repeaters is True else args.import_repeaters
        ok, message, count = repeaters.import_towerwitch(where)
        print(f"\n  {message}")
        if ok:
            rough = sum(1 for r in repeaters.load()[0] if r.get("approx"))
            print(f"  {count - rough} placed to their own town, {rough} only to "
                  f"their county.")
            print("  VHF and UHF will now name the machines in range.\n")
        else:
            print("  Nothing imported.\n")
        sys.exit(0 if ok else 1)

    if args.fetch_places:
        from elmer import db, places
        connection = db.connect()
        settings = db.get_profile(connection)["settings"]
        spot = settings.get("location") or {}
        if spot.get("lat") is None:
            print("\n  No QTH set. Put one in on the propagation page first -")
            print("  a grid square, coordinates or a town name will do.\n")
            sys.exit(1)
        print(f"\n  Looking up what is around {spot.get('short') or spot.get('grid')}...")
        try:
            for radius in (500, 100):
                rows = places.fetch(spot["lat"], spot["lon"], radius)
                print(f"      {len(rows):3d} towns within {radius} km")
        except Exception as exc:
            print(f"\n  Could not reach OpenStreetMap: {exc}")
            print("  ELMER will use its bundled list until this works.\n")
            sys.exit(1)
        print("\n  Cached. Antenna patterns will name these from now on,")
        print("  with or without a network.\n")
        return

    if args.fetch_nifog:
        from elmer import nifog
        print("\n  Fetching the current NIFOG from CISA...")
        try:
            record = nifog.refresh()
        except Exception as exc:
            print(f"\n  Could not read it: {exc}\n")
            sys.exit(1)
        print(f"      version {record['version']} ({record['dated']}), "
              f"{record['count']} interoperability channels")
        for group in nifog.by_band(record):
            print(f"      {group['band']:8s} {len(group['channels']):2d} channels")
        print("\n  None of these is amateur spectrum. Monitor freely; transmit")
        print("  only where you are licensed to.\n")
        return

    if args.hindcast:
        from datetime import datetime, timedelta, timezone
        from elmer import bugreport, db, hindcast
        connection = db.connect()
        try:
            loc = db.get_profile(connection)["settings"].get("location") or {}
        finally:
            connection.close()
        if loc.get("lat") is None:
            print("\n  Set a QTH first - the forecast is about a place, and so is its grade.\n")
            sys.exit(1)
        end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(hours=3)
        start = end - timedelta(days=int(args.hindcast))
        print(f"\n  Fetching {args.hindcast} days of ionosonde, Kp and flux history...")
        data = hindcast.fetch(start, end)
        if not data["stations"]:
            print("  No ionosonde station answered for that window - nothing to grade against.\n")
            sys.exit(1)
        build = bugreport.build_stamp().get("commit") or "unknown"
        print(f"  Forecasting every hour from {start:%Y-%m-%d %H}Z to {end:%Y-%m-%d %H}Z, blind, "
              f"for {loc.get('short') or loc.get('grid') or 'the QTH'}...")
        from elmer import forecastlog
        table = forecastlog.calibration()
        live = hindcast.run(start, end, loc["lat"], loc["lon"], data, build=build,
                            calibration=table, persist=True,
                            progress=lambda when, n: print(f"    {when:%m-%d}", end="", flush=True)
                            if n % (24 * 7) == 0 else None)
        print()
        print(hindcast.report(live))
        bare = hindcast.run(start, end, loc["lat"], loc["lon"], data, build=build + "+model-only")
        sk = bare["skill"]
        print("\n  the same span with the model alone - no record, no calibration - for comparison:")
        print("    by sky:   " + "   ".join(
            f"{k:8s} bias {v['bias']:+5.2f} mae {v['mae']:4.2f}" for k, v in sk["by_regime"].items() if v["n"]))
        print("    by lead:  " + "   ".join(
            f"{l:>2}h mae {sk['by_lead'][l]['mae']:4.2f}" for l in ("1", "6", "12", "24") if l in sk["by_lead"]))
        out = hindcast.CACHE / f"report-{start:%Y%m%d}-{end:%Y%m%d}-{build}.json"
        out.write_text(json.dumps({"live": live, "model_only": bare}, indent=1), encoding="utf-8")
        print(f"\n  Written to {out}\n")
        return

    if args.index_library:
        from elmer import library
        force = str(args.index_library).lower() == "all"
        books = library.books()
        print(f"\n  {len(books)} PDF{'s' if len(books) != 1 else ''} in the "
              f"Library at {library.SHELF}")
        if not books:
            print("  Copy your manuals in - a radio's, the Antenna Book, "
                  "anything you own as a PDF - and run this again.\n")
            return
        report = library.refresh(force=force)
        for name in report["indexed"]:
            print(f"      indexed  {name}")
        for name in report["kept"]:
            print(f"      kept     {name}")
        for name in report["dropped"]:
            print(f"      dropped  {name} (no longer in the Library)")
        for name, why in report["failed"].items():
            print(f"      FAILED   {name}: {why}")
        for row in library.catalogue():
            if row["indexed"]:
                print(f"  {row['title'][:48]:48s} {row['pages']:5d} pages  "
                      f"{row['bookmarks']:4d} bookmarks")
        print()
        return

    if args.adopt:
        from elmer import update
        ok, message, _ = update.adopt()
        print(f"\n  {message}\n" if ok else f"\n  Could not adopt this copy: {message}\n")
        sys.exit(0 if ok else 1)

    if args.update or args.update_check:
        from elmer import update
        sys.exit(0 if _update_command(update, apply_it=args.update,
                                      assume_yes=args.yes) else 1)

    from elmer.diagnostics import local_addresses, port_in_use

    # A restart is stepping into its own shoes: the socket it is about to bind
    # is the one it just let go of.  Wait for it rather than mistaking it for
    # another ELMER and standing aside - on an appliance that would leave a
    # blank screen and no server.
    from elmer import update as _update
    if os.environ.pop(_update.RESTART_FLAG, None):
        print("\n  Restarted on the updated code.", flush=True)
        for _ in range(80):
            if not port_in_use(args.port):
                break
            time.sleep(0.25)

    took_over = False
    if port_in_use(args.port):
        # Started from the menu entry there is no terminal to print to, so a
        # second click would look like nothing happening at all.  If ELMER is
        # already serving, put a window on that instead of refusing.
        #
        # An ordinary window rather than a kiosk one: that server is not ours to
        # stop, so its pages carry no Exit button, and a full screen window with
        # no way out and no button would strand the user.  But if the thing on
        # the port is another ELMER of ours, the operator can simply be asked
        # whether to take it over - which is what they usually want, and what a
        # message printed to a Terminal=false launcher could never tell them.
        if args.kiosk:
            from elmer import kiosk
            url = f"http://localhost:{args.port}"
            other = kiosk.serving_elsewhere(args.port)

            if other and kiosk.have_display():
                choice = kiosk.ask(
                    f"ELMER is already serving on port {args.port}.\n\n"
                    "Full screen has to be the instance that owns the server, so "
                    "that its Exit button can stop it.",
                    ["Stop it and go full screen", "Just open a window"])
                if choice == "Stop it and go full screen":
                    if kiosk.stop_other(other, args.port):
                        print(f"  stopped the ELMER already on port {args.port}")
                        took_over = True
                    else:
                        kiosk.tell("Could not stop the other instance.\n"
                                   "Opening a window on it instead.")

            if not took_over and kiosk.have_display():
                import webbrowser
                if webbrowser.open(url):
                    kiosk.tell(
                        f"ELMER is already serving on port {args.port}, so this is "
                        "an ordinary window.\n\nIt has no Exit button, because that "
                        "server is not this one's to stop.")
                    print(f"\n  ELMER is already serving on port {args.port} - "
                          f"opened {url} in a window.\n"
                          "  Stop that one first if you want the full-screen "
                          "kiosk with its Exit button.\n")
                    return

        if not took_over and args.open:
            # A double-click on elmer.cmd while ELMER is already up: the
            # person wanted a window, and there is a server to put one on.
            # Refusing here left a console that closed before it could be
            # read, and no window - which looks like nothing happening.
            import urllib.request
            import webbrowser
            url = f"http://localhost:{args.port}/"
            try:
                urllib.request.urlopen(url, timeout=3).close()
                serving = True
            except Exception:
                serving = False
            if serving and webbrowser.open(url):
                print(f"\n  ELMER is already running on port {args.port} - "
                      f"opened {url} in your browser instead.\n")
                return

        if not took_over:
            print(f"\n  Port {args.port} is already in use - ELMER may already be "
                  f"running.\n  Try http://localhost:{args.port} first, or start "
                  f"this one on another port with --port 5001\n")
            sys.exit(1)

    # Load the server before promising anywhere to reach it. This import is
    # where a missing dependency shows up, and printing the URLs first turned
    # that into a banner followed by silence - which reads as a hang, and from
    # the Terminal=false menu entry as nothing happening at all.
    import threading

    from elmer.app import app, warm, prefetch_sky

    print("\n  ELMER is starting. Open it at:\n")
    print(f"      http://localhost:{args.port}          (on this machine)")
    for interface, ip in local_addresses():
        print(f"      http://{ip}:{args.port}      (from another device, via {interface})")
    if log_path:
        print(f"\n  Logging to {log_path}")
        from elmer import host
        print(f"  Watch it live with:  {host.follow_log(log_path)}")

    # Say which build this is, in the log, before anything else happens. A log
    # that does not name its version costs whoever reads it the first hour.
    import logging
    from elmer import bugreport
    bugreport.log_stamp(logging.getLogger("elmer"))

    from elmer import update

    def _policy():
        from elmer import db
        connection = db.connect()
        try:
            return update.policy(connection)
        finally:
            connection.close()

    # Ask now, while nothing is in progress. Somebody who has just typed the
    # command will accept a pause; the same person half an hour into a drill
    # will not, and will not remember to come back to it either.
    #
    # On a kiosk there is no terminal to ask in, but there is a screen - and
    # the browser has not opened yet, so the question interrupts nothing at
    # all. The same dialogue that asks about taking over a port asks this.
    asker = None
    if args.kiosk:
        from elmer import kiosk as _kiosk
        if _kiosk.have_display():
            def asker(count, newest):
                plural = "" if count == 1 else "s"
                text = (f"An ELMER update is waiting: {count} change{plural}."
                        + (f"\n\n{newest}" if newest else "")
                        + "\n\nInstall it now? ELMER will restart into it, "
                          "which takes a moment.")
                answer = _kiosk.ask(text, ["Install now", "Not now"], timeout=45)
                return answer == "Install now"

    if _policy() != "off" and update.offer_at_startup(ask=asker):
        update.exec_restart()                       # never returns

    # What port this unit is actually on. Everything that tells the rest of the
    # network where to find it reads this - the announcement other units dial,
    # and the self-check that says whether the port is answering. It defaulted
    # to 5000 wherever it was not passed, so a unit started on any other port
    # told the network to call it on a port it was not listening to, and the
    # neighbours' boards and join buttons went nowhere.
    app.config["PORT"] = args.port

    browsers, quitting = [], None
    if args.kiosk:
        from elmer import kiosk
        if not kiosk.have_display():
            print("\n  --kiosk needs a screen, and this session has none.")
            print("  Serving normally instead; open one of the URLs above.\n")
        elif not kiosk.find_browser()[0]:
            print("\n  --kiosk needs chromium or firefox, and neither is installed.")
            print("  Serving normally instead; open one of the URLs above.\n")
        else:
            # Minted per run and handed only to loopback requests, so the Exit
            # button works on this screen and nowhere else on the network.
            app.config["KIOSK"] = True
            app.config["KIOSK_TOKEN"] = secrets.token_urlsafe(32)
            quitting = threading.Event()
            # After an update ELMER re-execs, which keeps its children: the
            # full-screen browser is still up, so it is taken back rather than
            # closed and reopened.  The screen never blinks.
            from elmer import update
            inherited = kiosk.adopt(os.environ.pop(update.RESTART_ENV, None))
            if inherited is not None:
                browsers = [inherited]
                kiosk.watch(inherited, quitting)
            else:
                browsers = kiosk.launch_when_ready(
                    f"http://localhost:{args.port}", args.port, quitting)

            # systemd stops a service with SIGTERM, which would otherwise kill
            # this process outright and leave the browser full screen with
            # nothing behind it.  Route it into the same exit as Ctrl+C.
            def _terminate(_signum, _frame):
                raise KeyboardInterrupt

            signal.signal(signal.SIGTERM, _terminate)
            print("\n  Opening full screen. Stop it with the Exit button in "
                  "the top bar,")
            print("  or with Ctrl+C here.")
    # Look for updates, and say so - that is the whole of it.  ELMER never
    # applies one on its own: nobody sitting down to study should find the
    # program changed underneath them.
    # What the last look found, said now rather than in a few seconds' time,
    # so it is on the screen before the browser is.  The fresh check follows
    # on its own thread: a slow network delays the news, never the launch.
    waiting = update.announce(update.cached())
    if waiting and _policy() != "off":
        print(f"\n  {waiting}")

    def _later(message):
        print(f"\n  {message}\n", flush=True)

    update.watch(_policy, on_found=_later)

    # A window, for the person who double-clicked. The browser is opened only
    # once the port answers, so it never lands on "connection refused" and a
    # reload; and it is the machine's own default browser, an ordinary tab,
    # not the kiosk - which is a Linux appliance and says so above.
    # On Windows the window is ELMER's own - Edge or Chrome as an app window,
    # in a profile of ELMER's own, so it is a process of ELMER's own - and
    # when it closes the server stops, the way the kiosk stops. Anywhere
    # else, or with neither browser, the URL goes to the default browser as
    # a tab, and the console says the tab will not stop the server.
    own_window = [None]
    window_quitting = threading.Event()
    if args.open and not app.config["KIOSK"]:
        # Decided before the first page is served, so that page can carry
        # the Exit button: a window of ELMER's own gets one, like the kiosk,
        # with a token minted per run and handed only to loopback requests.
        from elmer import window as _window
        if _window.find_browser()[0]:
            app.config["WINDOW"] = True
            app.config["KIOSK_TOKEN"] = secrets.token_urlsafe(32)
        def _open_when_ready(url=f"http://localhost:{args.port}/"):
            import urllib.request
            import webbrowser
            from elmer import window
            try:
                from elmer import db as _wdb
                _c = _wdb.connect()
                start = _wdb.unit_get(_c, window.START_SETTING, window.START_DEFAULT)
                _c.close()
            except Exception:
                start = window.START_DEFAULT
            # A window of ELMER's own opens now, on the splash, and waits
            # there where somebody can watch it start - the same page and
            # the same wait the kiosk has always had. This used to hold the
            # window back until the server answered, which meant up to a
            # minute of nothing on the screen and then a window, with no
            # way to tell a slow start from a dead one.
            if app.config.get("WINDOW") and window.SPLASH.is_file():
                process, name = window.launch(url, start, port=args.port)
                if process is not None:
                    own_window[0] = process
                    window.watch(process, window_quitting, args.port)
                    print(f"\n  Opened ELMER in a window of its own ({name}). "
                          "Closing that window stops ELMER.\n", flush=True)
                    return
                logging.getLogger("elmer").warning(
                    "window: the window did not open - falling back to a tab")
            # No window of ELMER's own, so this is a tab in somebody's
            # browser and there is no splash to hold it: wait for the server
            # first, because a tab opened on a dead port shows the browser's
            # own error page and nobody is going to press reload.
            #
            # Wait on the cheapest answer the server gives, not the home
            # page: polling / with a one-second timeout built a full page a
            # try, and on a day the page took longer than a second to build
            # every try timed out - fifty-eight of them, and no window.
            ping = f"http://127.0.0.1:{args.port}/api/ping"
            for _ in range(300):
                try:
                    urllib.request.urlopen(ping, timeout=3).close()
                    break
                except Exception:
                    time.sleep(0.2)
            else:
                logging.getLogger("elmer").warning("window: the server did not answer within a minute - no window opened")
                return
            process, name = window.launch(url, start)
            if process is not None:
                own_window[0] = process
                window.watch(process, window_quitting, args.port)
                print(f"\n  Opened ELMER in a window of its own ({name}). "
                      "Closing that window stops ELMER.\n", flush=True)
                return
            print(f"\n  Opening {url} in your browser. Closing the tab will not "
                  "stop ELMER - Ctrl+C here does.\n", flush=True)
            webbrowser.open(url)
        threading.Thread(target=_open_when_ready, daemon=True,
                         name="elmer-open").start()

    print("\n  Press Ctrl+C to stop.\n" if not app.config["KIOSK"] else "")

    try:
        # A table that was part of a net before the overnight reboot rejoins
        # it on its own, rather than waiting for somebody to walk every Pi in
        # the hall through a form before the doors open.
        try:
            from elmer import cohort, db as _db
            _conn = _db.connect()
            cohort.resume(_conn)
            # A station whose only GPS is somebody's phone should not have to
            # be told again after every reboot.
            _port = _db.unit_get(_conn, "phone_gps_port", 0)
            if _port:
                from elmer import phonegps
                phonegps.start(int(_port))
            # And watch how the fix goes, whatever it comes from, so the
            # verdict on it - move the phone, move the puck, get a receiver
            # - is read from the last quarter hour and not from one look.
            from elmer import gps as _gps
            if _gps.enabled(_conn):
                _gps.start_watch()
            # Listening for TowerWitch costs nothing and needs no setting up
            # at either end, so it is on unless somebody has turned it off.
            # A station that has to be told twice about the GPS it already
            # broadcasts is a station somebody has to keep fixing.
            # One ELMER should know when there is another on the network:
            # a unit with a receiver can tell one without, and neither should
            # have to be told the other exists before a club night.
            if _db.unit_get(_conn, "discovery", "on") != "off":
                from elmer import discovery as _disc
                from elmer.app import _describe_this_unit
                try:
                    _disc.start(_describe_this_unit)
                except OSError as _exc:
                    import logging
                    logging.getLogger("elmer").info(
                        "not announcing to other ELMERs: %s", _exc)
            if _db.unit_get(_conn, "towerwitch_net", "on") != "off":
                from elmer import towerwitch as _tw
                try:
                    _tw.start(int(_db.unit_get(_conn, "towerwitch_net_port", 0)
                                  or _tw.DEFAULT_PORT))
                except OSError as _exc:
                    import logging
                    logging.getLogger("elmer").info(
                        "not listening for TowerWitch: %s", _exc)
        except Exception:
            pass
        # The dashboard's first render reads a megabyte of pools off the card,
        # six tables out of SQLite and compiles the templates, and on a cold
        # Pi that is several seconds of nothing on screen. The browser takes a
        # moment to come up; this fills it.
        threading.Thread(target=warm, daemon=True, name="elmer-warm").start()
        # ELMER's own User's Guide, in the Library with the operator's
        # manuals: placed if it is missing, rebuilt if the text changed with
        # an update. It cannot be removed. See manual.py.
        def _guide():
            try:
                from elmer import db as _mdb, manual as _manual
                _manual.place(_mdb.connect())
            except Exception as _exc:
                import logging
                logging.getLogger("elmer").info("user's guide not placed: %s", _exc)
        threading.Thread(target=_guide, daemon=True, name="elmer-guide").start()
        # And the sky: the ionosonde network and the space-weather feed,
        # fetched once now so the Lab and the band plan open on a measurement
        # rather than a textbook layer. Network allowed to be absent.
        threading.Thread(target=prefetch_sky, daemon=True, name="elmer-sky").start()
        # And the Commission's amateur file, on a unit that has not got one.
        #
        # It used to be started by somebody typing their callsign in, which put
        # a two hundred megabyte download on the critical path of the one
        # question a new licensee most wants answered - so the answer came from
        # callook.info instead, and on the night callook was rebuilding its own
        # copy the program said there was no FCC record for a licence that had
        # nine years left on it. Started here, it is usually in place long
        # before anybody is asked for a callsign, and the lookup is a local
        # query. A unit that already has it does nothing; ELMER_ULS=off still
        # means off, and a machine with no network simply fails quietly.
        def _fcc_file():
            import logging
            from elmer import uls
            try:
                state = uls.ensure("amateur")
                logging.getLogger("elmer").info("uls: amateur file at start - %s", state)
            except Exception:
                logging.getLogger("elmer").exception("uls: could not start the amateur file")
        threading.Thread(target=_fcc_file, daemon=True, name="elmer-uls").start()
        # The weekly field report, if the operator has switched it on. The
        # thread looks at the clock once an hour and does nothing otherwise.
        from elmer import db as _fdb, fieldreport, spotlog
        fieldreport.watch(_fdb.connect)
        # The POTA spot feed, sampled while there is a network, so each
        # park's card can say which bands and hours people here are on.
        # One small public request every twenty minutes; empty if there is
        # no route out, and nothing of the operator's goes with it.
        spotlog.watch()
        # WSJT-X's decodes, for the reach map's "heard here" layer. It only
        # listens - on this machine alone unless the operator opens it - and
        # a port another program holds is stood aside from, not fought for.
        from elmer import wsjtx as _wsjtx
        _wsjtx.listener().start()
        # The FCC's license files: whichever this unit has read are looked
        # at again when the FCC posts a newer one - a HEAD request twice a
        # day, the download only on the Sunday it changes.
        from elmer import uls as _uls
        _uls.watch()
        # A request that never answers is otherwise invisible: the log line
        # is written when it completes. This writes it down while it is
        # stuck, with where its thread is - see elmer.logs.watch_stuck.
        from elmer import logs as _logs
        _logs.watch_stuck()
        # Windows cannot signal itself awake, so stopping the server there
        # needs one connection to this port to break the accept loop. See
        # elmer.host.stop_main_thread.
        app.config["PORT"] = args.port
        app.run(host=args.host, port=args.port, debug=args.debug, threaded=True,
                # The reloader runs a second copy of this process, which in
                # kiosk mode would mean a second browser on top of the first.
                use_reloader=args.debug and not args.kiosk)
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        print(f"\n  Could not bind {args.host}:{args.port} - {exc}\n"
              f"  Run ./elmer.py --doctor for a full check.\n")
        sys.exit(1)
    finally:
        restarting = bool(app.config.get("RESTART"))
        # The window of ELMER's own, if there is one: told the server is
        # going so its watcher does not fire too, and closed, so it does
        # not stand empty over a stopped server.
        if own_window[0] is not None:
            window_quitting.set()
            from elmer import window, kiosk
            window.close(own_window[0])
            # The popouts opened for off-site links go with it.
            kiosk.close_windows()
        if quitting is not None:
            quitting.set()
            from elmer import kiosk
            # A restart hands the kiosk window to the next process instead of
            # closing it, so an update on an appliance is invisible except for
            # the page reloading itself.
            # A restart to reset the unit closes the browser too: its
            # profile is in data/ and is about to go.
            keep = browsers[0].pid if (restarting and browsers and not _devreset.pending()) else None
            if keep is None:
                for process in browsers:
                    kiosk.close(process)
            # Windows opened for an off-site link are incidental either way.
            kiosk.close_windows()
        else:
            keep = None
        if restarting:
            from elmer import update
            update.exec_restart(keep)          # never returns
    print("\n  ELMER stopped.\n")


if __name__ == "__main__":
    main()
