#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../tests/vulkan_runtime"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
flags=(-std=c++20 -pthread "-fsanitize=address,undefined" -fno-sanitize-recover=all -I stubs -I ../../src)
for test in rdna2_plan ab_policy triplet selective_sync policy plugin_diagnostics fallback_flow_scale xefg_loader_policy eval_diagnostics visual_capture early_loader; do
    g++ "${flags[@]}" "${test}_test.cpp" -o "$tmp/$test"
    "$tmp/$test"
done
bash check_regressions.sh
cd ../vulkan_provider
for test in vk_builtin vk; do
    extra=()
    if [[ $test == vk ]]; then extra+=(../../src/VulkanRuntimeOff.cpp); fi
    g++ "${flags[@]}" '-D__declspec(x)=' "${test}_test.cpp" ../../src/{ExportsVulkan,VulkanProvider}.cpp "${extra[@]}" -o "$tmp/$test"
    "$tmp/$test"
done
