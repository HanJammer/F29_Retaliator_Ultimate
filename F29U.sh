#!/bin/sh
# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
# F29U - builds the Sound Blaster copy of F29 Retaliator and runs it in DOSBox Staging (Linux, macOS).
#   ./F29U.sh            build the copy if there is none yet, then ask whether to start DOSBox
#   ./F29U.sh build      build again, then ask whether to start DOSBox
#   ./F29U.sh run        start the copy at once (builds it first if there is none yet)
#   ./F29U.sh speaker    run the copy without a Sound Blaster (PC speaker, as the original)
# Folders next to this file: game/     the PC (DOS) game files (X.EXE, RETAL.00, RETAL.01, ...)
#                            fmtowns/  the FM Towns CD image (.cue / .ccd / .img / .iso / .bin)
# The copy is written to work/RETAL - the files in game/ are never changed.
# Environment: DOSBOX = path to dosbox, F29_CYCLES = DOSBox cycles (default 10000).
# Building needs only Python 3.11+, no extra packages.
cd "$(dirname "$0")" || exit 1

version_ok() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; }
PY=""
for p in .venv/bin/python python3.13 python3.12 python3.11 python3 python; do
    if command -v "$p" >/dev/null 2>&1 && version_ok "$p"; then PY=$p; break; fi
done
if [ -z "$PY" ]; then
    echo "Python 3.11+ not found. Install it (Linux: your package manager, macOS: python.org or Homebrew)."
    exit 1
fi

if [ -z "$DOSBOX" ]; then
    for d in dosbox-staging dosbox; do
        if command -v "$d" >/dev/null 2>&1; then DOSBOX=$(command -v "$d"); break; fi
    done
fi
if [ -z "$DOSBOX" ] && [ -x "/Applications/DOSBox Staging.app/Contents/MacOS/dosbox" ]; then
    DOSBOX="/Applications/DOSBox Staging.app/Contents/MacOS/dosbox"
fi
F29_CYCLES=${F29_CYCLES:-10000}

MODE=$1
if [ "$MODE" = build ] || { [ "$MODE" != speaker ] && { [ ! -f work/f29u_dosbox.conf ] || [ ! -f work/RETAL/X.EXE ]; }; }; then
    "$PY" -I patch/build.py --copy game fmtowns work --cycles "$F29_CYCLES" || {
        echo
        echo "Build failed - see the messages above."
        exit 1
    }
fi
if [ ! -f work/f29u_dosbox.conf ]; then
    echo "No game copy yet - run: ./F29U.sh build"
    exit 1
fi
if [ -z "$DOSBOX" ]; then
    echo
    echo "The game copy is ready in work/RETAL, but DOSBox Staging was not found."
    echo "Install it from https://www.dosbox-staging.org/ or set DOSBOX to the path of dosbox,"
    echo "then run ./F29U.sh again. Config file: work/f29u_dosbox.conf"
    exit 1
fi
if [ "$MODE" != run ] && [ "$MODE" != speaker ]; then
    echo
    echo "The patched copy is ready in work/RETAL."
    printf "Start the game in DOSBox now? [Y/N] "
    read -r ans || ans=n
    case $ans in
        [Yy]*) ;;
        *) echo "Start it later with: ./F29U.sh run   (or ./F29U.sh speaker without the Sound Blaster)"; exit 0 ;;
    esac
fi
cd work || exit 1
CONF=f29u_dosbox.conf
[ "$MODE" = speaker ] && CONF=f29u_speaker_dosbox.conf
exec "$DOSBOX" -noprimaryconf -nolocalconf -conf "$CONF"
