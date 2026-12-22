#!/bin/bash
set -eu
cd "$(dirname "$0")"
page=preview/index.html
if [[ ${1:-} == --voice ]]; then exec /home/nvidia/miniconda3/envs/LLM/bin/python voice.py; fi
origin=${ONE_PREVIEW_ORIGIN:-file://$PWD}
if [[ ${1:-} == --model ]]; then page=index.html; fi
browser="$HOME/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome"
exec "$browser" --user-data-dir="$(mktemp -d /tmp/one-view.XXXXXXXX)" --window-size=1280,720 --no-first-run --disable-background-networking --no-default-browser-check --ozone-platform=x11 --use-gl=angle --use-angle=gl --ignore-gpu-blocklist --disable-software-rasterizer --app="$origin/$page"
