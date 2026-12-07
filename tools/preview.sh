#!/bin/bash
# Render the device's screens to preview/*.png without the device (see tools/preview.py).
set -euo pipefail
cd "$(dirname "$0")/.."
CHROME="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
docker run --rm --platform linux/amd64 -v "$PWD":/w micropython/unix:latest -X heapsize=32M /w/tools/preview.py
for f in preview/*.svg; do
  n="${f%.svg}"
  printf '<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Montserrat:wght@500&display=swap"><style>html,body{margin:0;background:#000}svg{display:block}</style>%s' "$(cat "$f")" > "$n.html"
  "$CHROME" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 --virtual-time-budget=3000 \
    --window-size=640,480 --screenshot="$PWD/$n.png" "file://$PWD/$n.html" >/dev/null 2>&1
  rm -f "$n.html"
done
echo "preview/: $(ls preview/*.png | wc -l | tr -d ' ') screens"
