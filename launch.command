#!/bin/bash
# Start the dashboard. Double-click to run.
# New data is detected automatically; pass --reprocess from a terminal to force a rebuild.
cd "$(dirname "$0")" || exit 1

DATA_DIR="data/raw/SpotifyExtendedStreamingHistory"

pause_and_exit() {
    echo
    read -n 1 -s -r -p "Press any key to close this window..."
    echo
    exit "$1"
}

export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1 || [ ! -d .venv ]; then
    echo "Setup has not been run yet. Double-click setup.command first."
    pause_and_exit 1
fi

if ! ls "$DATA_DIR"/Streaming_History_Audio_*.json >/dev/null 2>&1; then
    echo "No Spotify data found."
    echo "Copy your Streaming_History_Audio_*.json files into:"
    echo "  $(pwd)/$DATA_DIR"
    open "$DATA_DIR"
    pause_and_exit 1
fi

if [ "$#" -eq 0 ] && [ -t 0 ]; then
    ./refresh-genres.command --on-launch || echo "Opening with the last saved genres."
fi

echo "Starting the dashboard. Your browser will open shortly."
echo "Keep this window open while you use it. Close it to stop the dashboard."
echo
uv run python scripts/run_dashboard.py --saved-discogs-only "$@"
status=$?

if [ $status -ne 0 ]; then
    echo
    echo "The dashboard stopped with an error (see above)."
    pause_and_exit $status
fi
