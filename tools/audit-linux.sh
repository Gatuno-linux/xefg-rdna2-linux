#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
mode=${1:-quick}
case $mode in inventory|quick|full|artifact) ;; *) echo 'inventory | quick | full | artifact DIRETORIO [DLL_INTEL]' >&2; exit 2;; esac
git rev-parse HEAD
git status --short --branch
printf 'Kernel %s, ASAN_OPTIONS=%s\n' "$(uname -r)" "${ASAN_OPTIONS:-default}"
if [[ $mode == inventory ]]; then
    for cmd in git bash python3 g++ clang++ spirv-val spirv-dis glslangValidator vulkaninfo dxc renderdoccmd perf mangohud gamescope wine shellcheck actionlint gh pwsh msbuild; do
        printf '%-20s %s\n' "$cmd" "$(command -v "$cmd" || echo ausente)"
    done
    if command -v pacman >/dev/null; then
        for pkg in base-devel mesa vulkan-radeon lib32-vulkan-radeon vulkan-tools vulkan-headers vulkan-validation-layers directx-shader-compiler spirv-tools; do
            pacman -Q "$pkg" 2>/dev/null || echo "$pkg ausente"
        done
    fi
    exit 0
fi
if [[ $mode == artifact ]]; then
    root=${2:?informe a pasta do build 460}
    provider="$root/custom/XeMFG XMX/dlssg"
    python3 tools/rdna2-audit.py "$root"
    python3 tools/CheckExports.py "$provider/dlssg_to_xefg_intel_is_better.dll" src/Exports.cpp src/ExportsVulkan.cpp src/Plugin.cpp
    python3 tools/CheckExports.py "$root/plugins/dlssg_to_xefg_loader.asi" src/loader/EarlyLoader.cpp
    if [[ -n ${3:-} ]]; then
        python3 tools/CheckXeFgBuild.py "$3" --vulkan-programs "$provider/xefg_mfg_programs/vulkan"
    else
        echo 'Runtime Intel NÃO VERIFICADO'
    fi
    exit 0
fi
git diff --check HEAD
python3 tools/test_rdna2.py
python3 -B -m unittest discover -s tests/rdna2_package -p 'test_*.py'
bash tests/rdna2_inventory/run.sh
python3 tests/vulkan_runtime/ab_writer_test.py
python3 tests/vulkan_runtime/check_reasons.py
python3 tests/vulkan_runtime/check_layer_tables.py
python3 -B tools/present/test_pacing_lab.py
python3 -B tools/present/test_cadence.py
python3 -B tools/present/test_memory.py
bash tools/test-rdna2.sh
if [[ $mode == full ]]; then
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    (
        cd tests/vulkan_programs
        python3 extractor_test.py
        g++ -std=c++20 -fsanitize=undefined -I ../../src lookup_test.cpp -o "$tmp/lookup"
        "$tmp/lookup"
        g++ -std=c++20 -fsanitize=address,undefined -fno-sanitize-recover=undefined -DVULKANPROGRAMS_HOSTED -I stubs -I ../../src programs_test.cpp ../../src/VulkanPrograms.cpp -o "$tmp/programs"
        "$tmp/programs"
        "$tmp/programs" --missing
        "$tmp/programs" --real ../../third_party/xefg_mfg_programs/vulkan
    )
    python3 tests/xefg_build/check_tool.py
    bash tests/vulkan_runtime/check_syntax.sh clang++ g++
fi
printf 'PASS %s (Linux, sem jogo e sem build PE)\n' "$mode"
