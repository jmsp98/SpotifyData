#!/bin/bash
# One-time setup for the dashboard. Double-click to run.
cd "$(dirname "$0")" || exit 1

DATA_DIR="data/raw/SpotifyExtendedStreamingHistory"

pause_and_exit() {
    echo
    read -n 1 -s -r -p "Press any key to close this window..."
    echo
    exit "$1"
}

echo "=== Listening history dashboard setup ==="
echo

# 1. uv (manages Python and packages for us)
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
    echo "Step 1/3: Installing 'uv' (a small tool that installs Python and packages)."
    echo "It is placed in ~/.local/bin and does not change the rest of your system."
    if ! curl -LsSf https://astral.sh/uv/install.sh | sh; then
        echo
        echo "Could not install uv. Check your internet connection and try again."
        pause_and_exit 1
    fi
    export PATH="$HOME/.local/bin:$PATH"
else
    echo "Step 1/3: uv is already installed."
fi

# 2. Python and dependencies
echo
echo "Step 2/3: Installing Python and the packages the dashboard needs..."
if ! uv sync; then
    echo
    echo "Package installation failed. See the messages above."
    pause_and_exit 1
fi

# 3. Data folder
echo
echo "Step 3/3: Checking for your Spotify data..."
mkdir -p "$DATA_DIR"
if ls "$DATA_DIR"/Streaming_History_Audio_*.json >/dev/null 2>&1; then
    echo "Found your Spotify listening history."
else
    echo "No Spotify data found yet."
    echo "Copy your Streaming_History_Audio_*.json files into:"
    echo "  $(pwd)/$DATA_DIR"
    open "$DATA_DIR"
fi

echo
echo "Setup complete. Double-click launch.command to open the dashboard."
pause_and_exit 0
