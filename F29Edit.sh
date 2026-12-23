#!/bin/sh
# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
# F-29 Editor - graphics, palettes, 3D models, object placement and texts of F29 Retaliator (Linux, macOS).
#   ./F29Edit.sh                  open the editor (app window via pywebview, or the web browser without it)
#   ./F29Edit.sh --browser        open it in the web browser
#   ./F29Edit.sh --game work/RETAL open this game folder
# The editor only reads the game it opens; changes go into a mod (a copy made with "Create mod...").
cd "$(dirname "$0")" || exit 1

# Python: the private environment .venv/ next to this file - never the system Python's packages.
# Without it, offer to create .venv from any Python 3.11+ and install the packages there.
version_ok() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; }
PY=""
if [ -x .venv/bin/python ] && version_ok .venv/bin/python && .venv/bin/python -c "import numpy, PIL, fastapi, uvicorn, pydantic" >/dev/null 2>&1; then
    PY=.venv/bin/python
fi
if [ -z "$PY" ]; then
    PYANY=""
    for p in python3.13 python3.12 python3.11 python3 python; do
        if command -v "$p" >/dev/null 2>&1 && version_ok "$p"; then PYANY=$p; break; fi
    done
    if [ -z "$PYANY" ]; then
        echo "Python 3.11+ not found. Install it (Linux: your package manager, macOS: python.org or Homebrew)."
        exit 1
    fi
    OLDVENV=""
    if [ -x .venv/bin/python ] && ! version_ok .venv/bin/python; then
        OLDVENV=1
        echo "The folder .venv next to this file was made with Python older than 3.11 or does not work."
        echo "It will be deleted and made again with: $PYANY"
    fi
    echo "The Python packages are not installed yet. They go into a private folder .venv next to this"
    echo "file (needs internet, a minute or two); your system Python is not changed."
    printf "Create .venv and install them now [y/N]? "
    read -r answer
    case "$answer" in y|Y|yes|YES) ;; *) exit 1 ;; esac
    [ -n "$OLDVENV" ] && rm -rf .venv
    if [ ! -x .venv/bin/python ]; then
        "$PYANY" -m venv .venv || {
            echo "Could not create .venv with: $PYANY -m venv .venv"
            echo "(Debian / Ubuntu: install the python3-venv package first)"
            exit 1
        }
    fi
    .venv/bin/python -m pip install -r requirements.txt || {
        echo "Installing the packages failed - see the messages above."
        exit 1
    }
    PY=.venv/bin/python
fi

exec "$PY" -m f29edit "$@"
