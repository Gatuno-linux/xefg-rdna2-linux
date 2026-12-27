#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
cd "$(dirname "$0")"
out=${1:?pass an absolute path to a new directory}
[[ $out == /* ]] || exit 2
mkdir -m 700 "$out"
c++ -std=c++17 -O2 -Wall -Wextra -fPIC -shared -fvisibility=hidden wsi.cpp -o "$out/wsi.so"
read -r -a drm_flags <<<"$(pkg-config --cflags --libs libdrm)"
cc -Wall -Wextra -O2 crtc.c "${drm_flags[@]}" -o "$out/crtc"
cc -Wall -Wextra -O2 xcomplete.c -lxcb-present -lxcb -o "$out/xcomplete"
cp layer.json "$out/"
