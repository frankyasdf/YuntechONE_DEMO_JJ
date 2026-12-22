#!/bin/bash
cd "$(dirname "$0")"
ulimit -c 0
export QT_QPA_PLATFORM=xcb QT_OPENGL=desktop
for mode in xcb_glx xcb_egl; do
    echo "Testing $mode"
    export QT_XCB_GL_INTEGRATION=$mode
    export QTWEBENGINE_CHROMIUM_FLAGS="--ignore-gpu-blocklist --ignore-gpu-blacklist --enable-webgl --disable-software-rasterizer"
    /home/nvidia/miniconda3/envs/LLM/bin/python probe.py && exit 0
done
exit 1
