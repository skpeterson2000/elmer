#!/usr/bin/env bash
#
# ELMER installer, and the way back to an install that already exists.
#
# Run on a machine with no ELMER on it, it installs what is missing and nothing
# that is not: it checks first, says exactly what it intends to do, and asks for
# sudo only if a system package is genuinely needed.
#
# Run on a machine that already has one, it asks what you came for instead of
# quietly doing an install again - update, repair, remove, or just look.
#
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"

usage() {
    cat <<'USAGE'
ELMER installer

  ./install.sh                 install, or ask what to do if already installed
  ./install.sh --update        fetch and apply the latest ELMER, then install
                               whatever new packages that version needs
  ./install.sh --repair        put back what is missing or changed, and re-check
  ./install.sh --check         run the self-check and change nothing
  ./install.sh --change        change an install that is already here: where
                               the icons go, menu or desktop or neither
  ./install.sh --connect       give a downloaded copy the link it needs to
                               update itself from now on
  ./install.sh --remove        take away the menu entry and the virtualenv
                               (--uninstall means the same thing)

  ./install.sh --yes           no questions; assume yes to all of them
  ./install.sh --venv          use a virtual environment instead of apt
  ./install.sh --no-launcher   do not ask about icons, and add none
  ./install.sh --discard-local-changes
                               with --repair, put modified tracked files back
                               as the repository has them without asking. The
                               edits are set aside with git stash, not thrown
                               away: git stash pop brings them back.

Your study data in data/ is never touched by any of these.
USAGE
}

ASSUME_YES=0
FORCE_VENV=0
WANT_LAUNCHER=1
DISCARD=0
MODE=""                       # update | after_update | repair | check | change | connect | remove | install

for arg in "$@"; do
    case "$arg" in
        --yes|-y)      ASSUME_YES=1 ;;
        --venv)        FORCE_VENV=1 ;;
        --no-launcher) WANT_LAUNCHER=0 ;;
        --update)      MODE=update ;;
        --after-update) MODE=after_update; WANT_LAUNCHER=0 ;;   # the new copy's half of --update
        --repair)      MODE=repair ;;
        --check)       MODE=check ;;
        --change|--icons) MODE=change ;;
        --connect)     MODE=connect ;;
        --remove|--uninstall) MODE=remove ;;
        --discard-local-changes) DISCARD=1 ;;
        --help|-h)     usage; exit 0 ;;
        *)             echo "unknown option: $arg (try --help)" >&2; exit 2 ;;
    esac
done

if [ -t 1 ]; then
    BOLD=$'\033[1m'; DIM=$'\033[2m'; GREEN=$'\033[32m'
    AMBER=$'\033[33m'; RED=$'\033[31m'; OFF=$'\033[0m'
else
    BOLD=""; DIM=""; GREEN=""; AMBER=""; RED=""; OFF=""
fi
ok()   { printf '  [ %sok%s ]  %s\n'   "$GREEN" "$OFF" "$*"; }
miss() { printf '  [%smiss%s]  %s\n'   "$AMBER" "$OFF" "$*"; }
warn() { printf '  [%swarn%s]  %s\n'   "$AMBER" "$OFF" "$*"; }
bad()  { printf '  [%sFAIL%s]  %s\n'   "$RED"   "$OFF" "$*"; }
head2(){ STEP="$*"; printf '\n%s%s%s\n' "$BOLD" "$*" "$OFF"; }
STEP=""                        # the step this run is on, for when it stops

ask() {
    # ask "question" -> 0 for yes
    [ "$ASSUME_YES" = 1 ] && return 0
    [ -t 0 ] || return 1                     # not a terminal: do not assume
    local reply
    read -r -p "  $1 [Y/n] " reply || return 1
    case "${reply:-y}" in [Yy]*) return 0 ;; *) return 1 ;; esac
}

# One question with three answers, for the cases where "no" is not the
# opposite of "yes" but a third thing.  Echoes the choice back, because a
# single keypress with no confirmation leaves somebody unsure what they picked.
choose3() {
    # choose3 "question" "1st" "2nd" "3rd" -> 1, 2 or 3 on stdout
    if [ "$ASSUME_YES" = 1 ] || [ ! -t 0 ]; then echo 1; return; fi
    printf '  %s\n' "$1" >&2
    printf '    %s1%s  %s\n' "$BOLD" "$OFF" "$2" >&2
    printf '    %s2%s  %s\n' "$BOLD" "$OFF" "$3" >&2
    printf '    %s3%s  %s\n' "$BOLD" "$OFF" "$4" >&2
    local reply
    read -r -p "  [1] " reply >&2 || { echo 1; return; }
    case "${reply:-1}" in 2) echo 2 ;; 3) echo 3 ;; *) echo 1 ;; esac
}

# The icons, asked the same way wherever it is reached from - the install
# walk, a repair, or "Change" on a machine that already has ELMER. Somebody
# who wants to move an icon should not have to reinstall to be asked again.
choose_icons() {
    head2 "Icons"
    HAVE_ENTRY=0
    "$PY" -c 'from elmer import launcher; raise SystemExit(0 if launcher.installed_here() else 1)' \
        2>/dev/null && HAVE_ENTRY=1
    # An entry holds an absolute path, so a folder that has been moved leaves
    # an icon that quietly does nothing. Worth naming, because the advice to
    # move a copy out of the downloads folder is what causes it.
    STALE=0
    if [ "$HAVE_ENTRY" = 0 ]; then
        "$PY" -c 'from elmer import launcher
gone = launcher.owner()
raise SystemExit(0 if launcher.installed() and gone and not gone.exists() else 1)' \
            2>/dev/null && STALE=1
    fi
    if [ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
        warn "no desktop session here, so no menu entry was added"
        printf '  %sRun ./install.sh again from the desktop to add one.%s\n' "$DIM" "$OFF"
    elif [ "$MODE" = repair ] && [ "$HAVE_ENTRY" = 1 ]; then
        # A repair puts the entry back as it should be without asking: it is
        # already there, and rewriting it is the repair.
        "$PY" ./elmer.py --log-level WARNING --install-launcher
    elif [ "$STALE" = 1 ]; then
        warn "the menu entry points at a folder that is no longer there"
        printf '  %sThat happens when ELMER is moved: the icon keeps the old path.%s\n' \
            "$DIM" "$OFF"
        if ask "Point it at this copy instead?"; then
            "$PY" ./elmer.py --log-level WARNING --install-launcher
        else
            printf '  %sleft alone — the icon will keep doing nothing%s\n' "$DIM" "$OFF"
        fi
    else
        # The menu entry is not part of the question. It is how somebody who
        # does not use a terminal finds this again tomorrow, it is invisible
        # until looked for, and one line takes it away. The desktop is a
        # surface people keep deliberately, so that part is asked.
        WANT=$(choose3 "ELMER goes in the applications menu. And on the desktop?" \
                       "Menu and desktop" \
                       "Menu only" \
                       "Neither — I will start it from the terminal")
        # --log-level WARNING keeps the launcher's own log line out of the
        # installer's output; a new user should not be reading log formatting.
        case "$WANT" in
            1) "$PY" ./elmer.py --log-level WARNING --install-launcher
               ok "in the menu, and on the desktop" ;;
            2) "$PY" ./elmer.py --log-level WARNING --install-launcher --no-desktop-icon
               ok "in the menu" ;;
            3) printf '  %sno icons — start it with ./elmer.py --kiosk%s\n' \
                   "$DIM" "$OFF"
               printf '  %sadd them later with ./elmer.py --install-launcher%s\n' \
                   "$DIM" "$OFF" ;;
        esac
    fi
}

# A question whose answer throws something away. Deliberately not routed
# through ask(): --yes means "do not pester me", it does not mean "and you may
# delete my work while you are at it".
confirm_destructive() {
    [ "$DISCARD" = 1 ] && return 0
    [ -t 0 ] || return 1
    local reply
    read -r -p "  $1 [y/N] " reply || return 1
    case "$reply" in [Yy]*) return 0 ;; *) return 1 ;; esac
}

do_remove() {
    head2 "Removing ELMER's menu entry and virtual environment"
    local out rc=0
    out="$("$PY" ./elmer.py --remove-launcher 2>&1)" || rc=$?
    if [ "$rc" != 0 ]; then
        # The entry belongs to another copy of ELMER. elmer.py has already
        # said so and said where; repeating it as a warning would only argue
        # with itself.
        printf '%s\n' "$out" | sed 's/^  //; s/^/  /'
    elif printf '%s' "$out" | grep -q "Nothing to remove"; then
        warn "no menu entry to remove"
    else
        ok "menu entry removed"
    fi
    if [ -d .venv ]; then
        rm -rf .venv && ok "virtual environment removed"
    fi
    printf '\n  Your study data in data/ has been left alone.\n'
    printf '  Delete the whole directory to remove ELMER itself.\n\n'
}

is_checkout() { git rev-parse --git-dir >/dev/null 2>&1; }

# A copy that was downloaded rather than cloned arrives as plain files with no
# link back to where ELMER came from, so it cannot tell whether it is current
# and has nothing to fetch from. Giving it that link is one command, but it is
# a command nobody should have to know: it belongs behind a question in plain
# words, which is what this is.
connect_repository() {
    head2 "This copy was downloaded rather than cloned"
    printf '  It has no link back to where ELMER comes from, so it cannot\n'
    printf '  tell whether it is current, and has nothing to update from.\n\n'
    printf '  Connecting it fetches that history alongside the files already\n'
    printf '  here. %sIt overwrites nothing%s - not one file, and never your\n' "$BOLD" "$OFF"
    printf '  study data in data/.\n\n'
    if ! ask "Connect this copy so it can update itself?"; then
        warn "left as it is - this copy cannot update itself"
        return 1
    fi
    "$PY" ./elmer.py --adopt || return 1

    # Connecting says where the current release is; it does not make these
    # files into it. Left there, the install is a contradiction - the newest
    # version by its own reckoning, running whatever came in the zip - and it
    # would cheerfully report itself up to date. So finish the job.
    local differs count
    differs="$(git status --porcelain --untracked-files=no || true)"
    if [ -z "$differs" ]; then
        ok "connected, and these files already match the current release"
        return 0
    fi
    count="$(printf '%s\n' "$differs" | wc -l)"
    head2 "$count file(s) here differ from the current release"
    printf '%s\n' "$differs" | head -12 | sed 's/^/      /'
    [ "$count" -gt 12 ] && printf '      %s...and %d more%s\n' "$DIM" "$((count - 12))" "$OFF"
    printf '\n  Almost certainly that is just the copy you downloaded being an\n'
    printf '  older one. Replacing them with the current release is what\n'
    printf '  updating means here.\n'
    printf '  %sIf you edited any of those files yourself, those edits go too.%s\n' "$AMBER" "$OFF"
    printf '  %sYour study data in data/ is not affected.%s\n' "$DIM" "$OFF"
    local self_changed=0
    case "$differs" in *install.sh*) self_changed=1 ;; esac
    if confirm_destructive "Bring these files up to the current release?"; then
        git checkout -- . && ok "this install is now the current release"
        # Bash reads a script as it goes. If this installer was one of the
        # files just replaced, the rest of this run would be read out of a
        # file that changed underneath it - so stop cleanly and let the new
        # one do the rest. Connecting is done and does not need repeating.
        if [ "$self_changed" = 1 ]; then
            printf '\n  %sinstall.sh was one of those files, so this run is reading a\n' "$DIM"
            printf '  script that has changed underneath it. Run ./install.sh again\n'
            printf '  to carry on from the new one.%s\n\n' "$OFF"
            exit 0
        fi
    else
        warn "left alone - ELMER would report itself current while running the older files"
        printf '  %sRun ./install.sh --connect again when you have looked them over.%s\n' \
            "$DIM" "$OFF"
        return 1
    fi
}

do_update() {
    head2 "Updating ELMER"
    if ! is_checkout; then
        connect_repository || return 1
        head2 "Updating ELMER"
    fi
    if [ "$ASSUME_YES" = 1 ]; then
        ELMER_FROM_INSTALLER=1 "$PY" ./elmer.py --update --yes || return 1
    else
        ELMER_FROM_INSTALLER=1 "$PY" ./elmer.py --update || return 1
    fi
    # The version just put in place may need packages this one never heard
    # of, and this script may itself be one of the files that changed. So
    # the rest is the new copy's: it checks what is here and installs what
    # is missing, the same walk an install makes, without the icons. exec,
    # so not another line of this old copy is read.
    local args=(--after-update)
    [ "$ASSUME_YES" = 1 ] && args+=(--yes)
    [ "$FORCE_VENV" = 1 ] && args+=(--venv)
    exec "$HERE/install.sh" "${args[@]}"
}

# Tracked files that have drifted from the repository are the one thing that
# stops an install updating, and putting them back is the whole of "repair" for
# a checkout. Untracked files are left alone: they are nobody's business but
# their owner's.
repair_tracked_files() {
    if ! is_checkout; then
        connect_repository || true    # declining is an answer; carry on repairing
        return 0
    fi
    local changed
    changed="$(git status --porcelain --untracked-files=no || true)"
    if [ -z "$changed" ]; then
        ok "no local changes - this install matches the repository"
        return 0
    fi
    head2 "Local changes"
    printf '  These tracked files differ from the repository:\n\n'
    printf '%s\n' "$changed" | sed 's/^/      /'
    printf '\n  These are edits made on this machine, not updates from the\n'
    printf '  repository. Putting the files back is what lets a drifted install\n'
    printf '  update again. The edits are set aside, not thrown away:\n'
    printf '  %sgit stash pop%s in this folder brings them back.\n' "$BOLD" "$OFF"
    if confirm_destructive "Set these edits aside and put the files back?"; then
        local label
        label="ELMER repair $(date '+%Y-%m-%d %H:%M')"
        # A unit that only ever pulls has no git identity, and stash
        # records one, so it is given ELMER's for this one command.
        if git -c user.name=ELMER -c user.email=elmer@localhost stash push --quiet -m "$label"; then
            ok "edits set aside as \"$label\" - git stash list shows them"
        else
            bad "git could not set the edits aside, so nothing was changed"
        fi
    else
        warn "left alone - updates will stay blocked while they differ"
    fi
}

# --------------------------------------------------------------------- python
head2 "ELMER installer"
printf '  %s%s%s\n' "$DIM" "$HERE" "$OFF"

head2 "Python"
PY=python3
if [ -x .venv/bin/python ]; then
    PY=.venv/bin/python
    ok "using the existing virtual environment at .venv"
fi
if ! command -v "$PY" >/dev/null 2>&1 && [ ! -x "$PY" ]; then
    bad "python3 is not installed. Install it and run this again."
    exit 1
fi
PYVER="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
if "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
    ok "python $PYVER"
else
    bad "python $PYVER is too old; ELMER needs 3.9 or newer"
    exit 1
fi

# ------------------------------------------------------------ where is this?
# Nothing stops a program running from the wastebasket or the downloads folder
# - not on Raspberry Pi OS, and not on most others. That is exactly why this
# check exists: the operating system will let somebody install here and say
# nothing, and the day the folder is emptied their study data goes with it.
check_location() {
    local kind concerns
    kind="$("$PY" -c 'from elmer.diagnostics import install_location
print(install_location()["kind"])' 2>/dev/null || echo unknown)"
    concerns="$("$PY" -c 'from elmer.diagnostics import install_location
print("\n".join(install_location()["concerns"]))' 2>/dev/null || true)"
    [ -z "$concerns" ] && { ok "installed in a sensible place ($kind)"; return 0; }

    head2 "This is not a good place to keep ELMER"
    printf '%s\n' "$concerns" | sed 's/^/  - /'
    printf '\n  ELMER keeps everything in data/ next to itself: your progress,\n'
    printf '  your settings, your logs. Moving the whole folder somewhere\n'
    printf '  permanent takes them with it, and nothing else needs doing.\n\n'
    printf '  %sSomewhere like ~/ELMER.%s\n\n' "$DIM" "$OFF"
    if [ "$kind" = "trash" ]; then
        bad "refusing to install from the wastebasket"
        printf '  Move the folder out of the wastebasket and run this again.\n\n'
        exit 1
    fi
    if ! ask "Carry on installing here anyway?"; then
        printf '\n  Nothing done. Move the folder and run this again.\n\n'
        exit 0
    fi
    warn "carrying on in $kind storage - you have been told"
}

# ------------------------------------------------- is there one here already?
# Any of these means somebody has run ELMER on this machine before, so running
# the installer again is far more likely to be a question than a first install.
installed_signs() {
    local signs=()
    [ -f data/elmer.db ] && signs+=("study data")
    [ -d .venv ] && signs+=("virtual environment")
    "$PY" -c 'from elmer import launcher; raise SystemExit(0 if launcher.installed_here() else 1)' \
        2>/dev/null && signs+=("menu entry")
    # Joined by hand: IFS uses only its first character, so "', '" would put
    # the comma in and leave the space out.
    local out=""
    local sign
    for sign in ${signs[@]+"${signs[@]}"}; do out="${out:+$out, }$sign"; done
    printf '%s' "$out"
}

check_location

# The menu entry goes in the invoking user's own share directory, and data/
# takes the ownership of whoever writes it. Installed with sudo, both belong
# to root: the icon appears in a menu nobody uses, and ELMER cannot save
# anything when the desktop user later runs it.
if [ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ]; then
    head2 "Running as root"
    printf '  ELMER does not need root, and installing as root puts the menu\n'
    printf '  entry in root'"'"'s applications menu rather than %s'"'"'s, and makes\n' "$SUDO_USER"
    printf '  data/ root-owned so nothing can be saved when %s runs it.\n\n' "$SUDO_USER"
    printf '  %sRun ./install.sh without sudo. It asks for sudo only if a system%s\n' "$DIM" "$OFF"
    printf '  %spackage is genuinely needed.%s\n\n' "$DIM" "$OFF"
    if ! ask "Carry on as root anyway?"; then
        printf '\n  Nothing done.\n\n'
        exit 0
    fi
fi

SIGNS="$(installed_signs || true)"

if [ -z "$MODE" ] && [ -n "$SIGNS" ] && [ -t 0 ] && [ "$ASSUME_YES" = 0 ]; then
    head2 "ELMER is already installed here"
    printf '  %sfound: %s%s\n\n' "$DIM" "$SIGNS" "$OFF"
    if is_checkout; then
        printf '    1) Update    fetch the latest ELMER, apply it, and install what it needs\n'
    else
        printf '    1) Update    connect this downloaded copy, then bring it up to date\n'
    fi
    printf '    2) Repair    put back anything missing; set edits made here aside\n'
    # Third because it is the one somebody comes back for. Update and repair
    # are things that go wrong; changing your mind about an icon is not, and
    # having to reinstall to be asked again is why somebody sits looking for
    # the way to do it.
    printf '    3) Change    where the icons go: menu, desktop, or neither\n'
    printf '    4) Remove    take away the menu entry and the virtualenv\n'
    printf '    5) Check     run the self-check and change nothing\n'
    printf '    6) Quit\n\n'
    printf '  %sYour study data in data/ is left alone by all of these.%s\n\n' \
        "$DIM" "$OFF"
    read -r -p "  Which? [1-6, default 5] " choice || choice=6
    case "${choice:-5}" in
        1) MODE=update ;;
        2) MODE=repair ;;
        3) MODE=change ;;
        4) MODE=remove ;;
        5) MODE=check ;;
        6|q|Q) printf '\n  Nothing done.\n\n'; exit 0 ;;
        *) printf '\n  Not one of the options, so nothing done.\n\n'; exit 2 ;;
    esac
fi

[ -z "$MODE" ] && MODE=install

# ------------------------------------------------------------ when it stops
# Everything a run that installs prints is kept in the state folder, and if
# the run stops, elmer/installreport.py records where, says where to look,
# and offers - only offers - to send a report of it home: shown first, asked
# with a default of no, never assumed by --yes, never asked with no terminal.
# An update hands over to the new installer with exec, and the new one keeps
# writing to this run's copy rather than starting another.
LAST_CMD=""
ask_no() {
    # ask_no "question" -> 0 only for a typed yes
    [ -t 0 ] || return 1
    local reply
    read -r -p "  $1 [y/N] " reply || return 1
    case "$reply" in [Yy]*) return 0 ;; *) return 1 ;; esac
}
install_finished() {
    local code=$1
    set +e
    trap - EXIT ERR
    if [ "$code" = 0 ]; then
        "$PY" -m elmer.installreport ok >/dev/null 2>&1
        exit 0
    fi
    if [ "$code" = 130 ]; then                # stopped with Ctrl-C: nothing went wrong
        exit "$code"
    fi
    "$PY" -m elmer.installreport stop "$STEP" "$LAST_CMD" "$code" 2>/dev/null \
        || printf '\n  The install stopped at: %s\n  Everything it printed is in %s.\n' \
                  "${STEP:-the start}" "${ELMER_INSTALL_LOG:-the terminal above}"
    if [ -t 0 ] && "$PY" -m elmer.installreport show 2>/dev/null; then
        if ask_no "Send this to ELMER's maintainer, so the fault can be found?"; then
            "$PY" -m elmer.installreport send
        else
            printf '  %sNot sent. ./elmer.py --install-report shows it again, and sends it if you say so.%s\n' \
                "$DIM" "$OFF"
        fi
    fi
    exit "$code"
}
case "$MODE" in
    update|after_update|repair|install)
        STATE_DIR="${ELMER_STATE:-$HERE/data}"
        if [ -z "${ELMER_INSTALL_LOG:-}" ] && mkdir -p "$STATE_DIR" 2>/dev/null; then
            export ELMER_INSTALL_LOG="$STATE_DIR/install-last.log"
            exec > >(tee "$ELMER_INSTALL_LOG") 2>&1
        fi
        set -E
        trap 'LAST_CMD=$BASH_COMMAND' ERR
        trap 'install_finished $?' EXIT
        ;;
esac
# ------------------------------------------------------- (end: when it stops)

case "$MODE" in
    remove) do_remove; exit 0 ;;
    update) do_update; exit $? ;;
    check)  head2 "Checking the install"; "$PY" ./elmer.py --doctor; exit $? ;;
    change)
        choose_icons
        printf '\n%sDone.%s  Start it with %s./elmer.py --kiosk%s\n\n' \
            "$BOLD" "$OFF" "$BOLD" "$OFF"
        exit 0 ;;
    connect)
        if is_checkout; then
            ok "this install is already connected - nothing to do"
            exit 0
        fi
        connect_repository
        exit $? ;;
esac

# From here on it is an install or a repair, which are the same walk: check
# what is here, put back what is not.
if [ "$MODE" = repair ]; then
    head2 "Repairing"
    repair_tracked_files
fi

# ------------------------------------------------------------ what is missing
head2 "Checking what is already here"

declare -a MISSING_PY=() MISSING_APT=() MISSING_OPT=()

check_py() {                                  # check_py <import> <apt> <pip>
    if "$PY" -c "import $1" >/dev/null 2>&1; then
        ok "$1"
    else
        miss "$1"
        MISSING_PY+=("$3")
        MISSING_APT+=("$2")
    fi
}
check_bin() {                                 # check_bin <binary> <apt> <why>
    if command -v "$1" >/dev/null 2>&1; then
        ok "$1"
    else
        miss "$1 — $3"
        MISSING_APT+=("$2")
    fi
}
check_optional() {                            # check_optional <binary> <apt> <why>
    if command -v "$1" >/dev/null 2>&1; then
        ok "$1"
    else
        warn "$1 not found — $3"
        MISSING_OPT+=("$2")
    fi
}

check_py flask python3-flask "Flask>=2.2"
check_py PIL python3-pil "Pillow>=9.0"
check_py reportlab python3-reportlab "reportlab>=3.6"
check_py numpy python3-numpy "numpy>=1.24"
check_py scipy python3-scipy "scipy>=1.10"
check_py serial python3-serial "pyserial>=3.4"
# The receiver's audio, for the CW decoder (elmer/audio_in.py). sounddevice is
# shipped in elmer/vendor, because Raspberry Pi OS and Debian stable have no
# apt package for it; what it needs from apt is cffi and the PortAudio library.
# An installed sounddevice, where there is one, is used first.
check_sound() {
    if "$PY" - >/dev/null 2>&1 <<'EOF'
import sys
sys.path.insert(0, ".")
try:
    from elmer import audio_in
    audio_in.sounddevice()
except (ImportError, OSError):
    raise SystemExit(1)
except Exception as exc:
    # PortAudio found no sound server to listen through (a Pi with no
    # desktop): everything is installed, there is only nothing to hear yet.
    if type(exc).__name__ != "PortAudioError":
        raise SystemExit(1)
EOF
    then
        ok "sounddevice"
    else
        miss "sounddevice — cffi or the PortAudio library under it"
        MISSING_PY+=("sounddevice>=0.4")
        MISSING_APT+=(python3-cffi libportaudio2)
    fi
}
check_sound
# arecord is how ELMER hears the radio on Linux: a process of its own, so the
# audio is captured outside ELMER's server.
check_bin arecord alsa-utils "how ELMER hears the radio's audio"
check_bin pdftotext poppler-utils "needed to build the question pools"
check_bin pdftoppm poppler-utils "needed to build the question pools"
check_bin pdfimages poppler-utils "needed to build the question pools"
check_bin ss iproute2 "used to spot an ELMER already running"
# Needed, not optional: an optional package is only installed alongside a
# needed one, so a unit that had everything else would never get it - and
# without it a kiosk whose browser comes up in a window on X cannot be set
# full screen from outside (see kiosk._force). Small, and harmless headless.
check_bin wmctrl wmctrl "lets the kiosk set its window full screen when the browser does not"
check_optional zenity zenity "kiosk mode cannot ask questions without it"
if command -v chromium >/dev/null 2>&1 || command -v chromium-browser >/dev/null 2>&1 \
   || command -v firefox >/dev/null 2>&1; then
    ok "a browser for kiosk mode"
else
    warn "no chromium or firefox — kiosk mode will not start"
    MISSING_OPT+=(chromium)
fi

# dedupe, preserving order
dedupe() { printf '%s\n' "$@" | awk 'NF && !seen[$0]++'; }

# --------------------------------------------------------------- installing
NEED_APT=()
if [ ${#MISSING_APT[@]} -gt 0 ]; then
    mapfile -t NEED_APT < <(dedupe "${MISSING_APT[@]}")
fi
NEED_OPT=()
if [ ${#MISSING_OPT[@]} -gt 0 ]; then
    mapfile -t NEED_OPT < <(dedupe "${MISSING_OPT[@]}")
fi

USE_VENV=$FORCE_VENV
if [ "$FORCE_VENV" = 0 ] && [ ${#NEED_APT[@]} -gt 0 ]; then
    if command -v apt-get >/dev/null 2>&1; then
        head2 "System packages needed"
        printf '  %s\n' "${NEED_APT[@]}"
        [ ${#NEED_OPT[@]} -gt 0 ] && printf '  %s(optional: %s)%s\n' \
            "$DIM" "${NEED_OPT[*]}" "$OFF"
        if ask "Install these with apt? (needs sudo)"; then
            WANT=("${NEED_APT[@]}")
            [ ${#NEED_OPT[@]} -gt 0 ] && WANT+=("${NEED_OPT[@]}")
            sudo apt-get update -qq
            # One name apt does not know makes apt refuse the whole list, and
            # the install stopped there with nothing installed. So each is
            # asked about first; one apt lacks is named and the rest go in.
            ALL=()
            for p in "${WANT[@]}"; do
                if apt-cache policy "$p" 2>/dev/null | grep -q 'Candidate: [^(]'; then
                    ALL+=("$p")
                else
                    warn "apt has no $p here - left out; ./elmer.py --doctor will say what that means"
                fi
            done
            if [ ${#ALL[@]} -gt 0 ]; then
                sudo apt-get install -y "${ALL[@]}"
                ok "system packages installed"
            fi
        else
            USE_VENV=1
        fi
    else
        warn "no apt here, so Python packages go in a virtual environment"
        USE_VENV=1
    fi
fi

if [ "$USE_VENV" = 1 ]; then
    head2 "Virtual environment"
    # --system-site-packages so anything already installed system-wide is reused
    [ -d .venv ] || "$PY" -m venv --system-site-packages .venv
    PY=.venv/bin/python
    # pip reports parse errors for unrelated system packages when the venv can
    # see them. Those are not ours to fix and reading like an install failure is
    # worse than not mentioning them.
    "$PY" -m pip install --quiet --upgrade pip 2>&1 \
        | grep -v 'Error parsing dependencies of' || true
    "$PY" -m pip install --quiet -r requirements.txt 2>&1 \
        | grep -v 'Error parsing dependencies of' || true
    "$PY" - <<'EOF' || { bad "python packages did not install"; exit 1; }
import flask, PIL, reportlab, numpy, scipy   # noqa: F401  - presence is the test
EOF
    ok "python packages installed into .venv"
    warn "start ELMER with .venv/bin/python elmer.py, or let the menu entry do it"
fi

# ------------------------------------------------------------- question pools
head2 "Question pools"
if ls data/pools/*.json >/dev/null 2>&1; then
    COUNT="$("$PY" - <<'EOF'
import glob, json
print(sum(len(json.load(open(f))["questions"]) for f in glob.glob("data/pools/*.json")))
EOF
)"
    ok "$COUNT questions already built"
else
    if command -v pdftotext >/dev/null 2>&1; then
        printf '  building from data/raw ...\n'
        "$PY" ./elmer.py --build
    else
        bad "cannot build the pools without poppler-utils"
        exit 1
    fi
fi

# ------------------------------------------------------------------ launcher
if [ "$WANT_LAUNCHER" = 1 ]; then
    choose_icons
fi

# -------------------------------------------------------------------- finish
head2 "Checking the install"
"$PY" ./elmer.py --doctor || true

if [ "$MODE" = repair ]; then
    printf '\n%sRepaired.%s\n' "$BOLD" "$OFF"
elif [ "$MODE" = after_update ]; then
    printf '\n%sUp to date, with everything this version needs.%s\n' "$BOLD" "$OFF"
else
    printf '\n%sReady.%s\n' "$BOLD" "$OFF"
fi
printf '  Start it with        %s./elmer.py%s\n' "$BOLD" "$OFF"
printf '  Full screen with     %s./elmer.py --kiosk%s\n' "$BOLD" "$OFF"
printf '  Check the install    %s./elmer.py --doctor%s\n' "$BOLD" "$OFF"
printf '  Update it later      %s./elmer.py --update%s\n' "$BOLD" "$OFF"
printf '  Update, repair or remove\n'
printf '                       %s./install.sh%s  %s(it asks)%s\n\n' \
    "$BOLD" "$OFF" "$DIM" "$OFF"
