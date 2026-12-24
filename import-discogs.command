#!/bin/bash
# Import the Discogs catalogue into a local database. Double-click to run.
# With no arguments it builds a selective catalogue for the local listening history.
# Optional overrides (from a terminal): --dump-dir DIR  --output FILE
cd "$(dirname "$0")" || exit 1

# Only pause for a double-click: no arguments and a real terminal window.
# Automation (scripts, CI, other tools) never gets a pause.
should_pause() {
    [ "$#" -eq 0 ] && [ -t 0 ]
}

finish() {
    local status=$1
    shift
    if should_pause "$@"; then
        echo
        read -n 1 -s -r -p "Press any key to close this window..."
        echo
    fi
    exit "$status"
}

export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
    echo "The 'uv' tool is not installed yet. Double-click setup.command first."
    finish 1 "$@"
fi

if [ ! -d .venv ]; then
    echo "Setup has not been run yet. Double-click setup.command first."
    finish 1 "$@"
fi

echo "Importing the Discogs catalogue. This can take a while."
echo
if [ "$#" -eq 0 ]; then
    uv run --no-sync python -m scripts.import_discogs --history data/raw/SpotifyExtendedStreamingHistory
else
    uv run --no-sync python -m scripts.import_discogs "$@"
fi
status=$?

if [ "$status" -ne 0 ]; then
    echo
    echo "The Discogs import stopped with an error (see above)."
fi
finish "$status" "$@"
