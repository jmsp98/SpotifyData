#!/bin/bash
# Optional artwork pre-download. Double-click to run.
cd "$(dirname "$0")" || exit 1

if [ ! -x .venv/bin/python ]; then
    echo "Setup has not been run yet. Double-click setup.command first."
    status=1
else
    .venv/bin/python scripts/predownload_artwork.py
    status=$?
fi

echo
read -n 1 -s -r -p "Press any key to close this window..."
echo
exit "$status"
