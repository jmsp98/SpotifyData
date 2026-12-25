#!/bin/bash
# Refresh local genre decisions. Double-click to run.
cd "$(dirname "$0")" || exit 1

export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1 || [ ! -d .venv ]; then
    echo "Setup has not been run yet. Double-click setup.command first."
    status=1
else
    uv run --no-sync python -m scripts.refresh_genres "$@"
    status=$?
fi

if [ "$#" -eq 0 ] && [ -t 0 ]; then
    echo
    read -n 1 -s -r -p "Press any key to close this window..."
    echo
fi
exit "$status"
