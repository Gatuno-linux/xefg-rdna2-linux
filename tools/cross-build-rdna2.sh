#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Reproducible Linux x86_64 -> Windows x64 cross-build of the XeFG RDNA 2
# provider DLL and EarlyLoader ASI. Uses clang-cl + lld-link + llvm-ml with an
# MSVC CRT/SDK tree (for example from xwin 0.10.0) and Vulkan-Headers v1.4.363.
#
# Required environment or --msvc:
#   XEFG_MSVC_DIR            xwin splat root (contains crt/ and sdk/)
# Optional environment:
#   XEFG_VULKAN_INCLUDE_DIR  folder containing vulkan/vulkan.h (default: ../Vulkan-Headers/include beside XEFG_MSVC_DIR)
#   XEFG_CROSS_OUT           output/build directory (default: unique temporary directory)
#   XEFG_BUILD_ID            compiled build id (default: first 12 chars of git HEAD)
#
# Example:
#   XEFG_MSVC_DIR=$HOME/xefg-cross/msvc \
#   XEFG_VULKAN_INCLUDE_DIR=$HOME/xefg-cross/Vulkan-Headers/include \
#   XEFG_CROSS_OUT=$HOME/xefg-cross/out \
#   bash tools/cross-build-rdna2.sh
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
msvc="${XEFG_MSVC_DIR:-}"
vk="${XEFG_VULKAN_INCLUDE_DIR:-}"
out="${XEFG_CROSS_OUT:-}"
build_id="${XEFG_BUILD_ID:-$(git -C "$root" rev-parse --short=12 HEAD 2>/dev/null || echo local)}"

while (($#)); do
    case "$1" in
        --build-id) build_id="${2:?}"; shift ;;
        --out) out="${2:?}"; shift ;;
        --msvc) msvc="${2:?}"; shift ;;
        --vulkan-include) vk="${2:?}"; shift ;;
        -h|--help)
            sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
    shift
done

[[ -n "$msvc" ]] || { echo "set XEFG_MSVC_DIR or use --msvc" >&2; exit 2; }
vk="${vk:-$msvc/../Vulkan-Headers/include}"
for cmd in clang-cl lld-link llvm-ml python3; do
    command -v "$cmd" >/dev/null || { echo "missing tool: $cmd" >&2; exit 1; }
done
[[ -d "$msvc/crt/include" && -d "$msvc/sdk/include/um" ]] || { echo "invalid XEFG_MSVC_DIR: $msvc" >&2; exit 1; }
[[ -f "$vk/vulkan/vulkan.h" ]] || { echo "missing Vulkan-Headers at $vk" >&2; exit 1; }

if [[ -z "$out" ]]; then
    out=$(mktemp -d)
fi
mkdir -p "$out"
obj=$(mktemp -d "$out/obj.XXXXXXXX")
echo "Build directory: $obj"
for name in dlssg_to_xefg_intel_is_better.dll dlssg_to_xefg_loader.asi link-main.log link-loader.log; do
    [[ ! -L "$out/$name" ]] || { echo "refusing symlink: $name" >&2; exit 1; }
done

common=(
    /nologo /c /O2 /MT /utf-8 /W3 /bigobj /Gy
    /D WIN32_LEAN_AND_MEAN /D NOMINMAX /D UNICODE /D _UNICODE
    "/DXEFG_BUILD_ID=\"$build_id\""
    /imsvc "$msvc/crt/include"
    /imsvc "$msvc/sdk/include/ucrt"
    /imsvc "$msvc/sdk/include/shared"
    /imsvc "$msvc/sdk/include/um"
    /imsvc "$msvc/sdk/include/winrt"
    /I "$root/src"
    /I "$root/third_party/minhook/include"
    /I "$vk"
)
cxx_flags=(/std:c++20 /EHsc)

sources=(
    src/Exports.cpp
    src/ExportsVulkan.cpp
    src/FrameGenerator.cpp
    src/HudTierPass.cpp
    src/Log.cpp
    src/MfgKernels.cpp
    src/MfgPort/RuntimePayload.cpp
    src/MfgPort/Cuda/cuda_route.cpp
    src/MfgPort/Cuda/cuda_vulkan.cpp
    src/MfgPort/Dp4aPort.cpp
    src/MfgPort/Wmma/wmma_route.cpp
    src/Plugin.cpp
    src/RealVendor.cpp
    src/Timing/GpuProfiler.cpp
    src/VulkanPrograms.cpp
    src/VulkanProvider.cpp
    src/XeFG.cpp
    src/XeFGLoader.cpp
    src/host/XeFgHost.cpp
    src/pacing/HostPresentWait.cpp
    src/vulkan/D3D12VulkanWmma.cpp
    src/vulkan/Vkd3dInterop.cpp
    src/vulkan/VulkanCoopMat.cpp
    src/vulkan/VulkanHost.cpp
    src/vulkan/VulkanRuntime.cpp
    src/vulkan/VulkanTensor.cpp
    src/vulkan/xvk_commandlist.cpp
    src/vulkan/xvk_coopmat.cpp
    src/vulkan/xvk_device.cpp
    src/vulkan/xvk_dxgi.cpp
    src/vulkan/xvk_extra.cpp
    src/vulkan/xvk_pipeline.cpp
    src/vulkan/xvk_programs.cpp
    src/vulkan/xvk_queue.cpp
    src/vulkan/xvk_resource.cpp
    src/vulkan/xvk_tensor.cpp
    src/vulkan/xvk_util.cpp
    third_party/minhook/src/buffer.c
    third_party/minhook/src/hook.c
    third_party/minhook/src/trampoline.c
    third_party/minhook/src/hde/hde64.c
)

main_objs=()
for s in "${sources[@]}"; do
    name="$(printf '%s' "${s%.*}" | tr '/.' '__')"
    of="$obj/$name.obj"
    log="$obj/$name.compile.log"
    args=("${common[@]}")
    if [[ "$s" == *.cpp ]]; then
        args+=("${cxx_flags[@]}")
    fi
    # HwSpin.h uses MONITORX/MWAITX and TPAUSE intrinsics on the Vulkan host.
    if [[ "$s" == "src/vulkan/VulkanHost.cpp" ]]; then
        args+=(-mmwaitx -mwaitpkg)
    fi
    if clang-cl --target=x86_64-pc-windows-msvc "${args[@]}" "/Fo$of" "$root/$s" >"$log" 2>&1; then
        main_objs+=("$of")
    else
        echo "FAIL $s" >&2
        head -40 "$log" >&2
        exit 1
    fi
done
printf 'compiled %d main sources\n' "${#main_objs[@]}"

clang-cl --target=x86_64-pc-windows-msvc /nologo /c /O2 /MT /Fo"$obj/cross-build-shims.obj" "$root/tools/cross-build-shims.c" >"$obj/cross-build-shims.compile.log" 2>&1
llvm-ml -m64 -c -Fo"$obj/XeFgHostTailJump.obj" "$root/src/host/XeFgHostTailJump.asm" >"$obj/XeFgHostTailJump.compile.log" 2>&1

libdirs=(
    "/LIBPATH:$msvc/crt/lib/x86_64"
    "/LIBPATH:$msvc/sdk/lib/um/x86_64"
    "/LIBPATH:$msvc/sdk/lib/ucrt/x86_64"
)
link_common=(/nologo /DLL /MACHINE:X64 /SUBSYSTEM:WINDOWS /OPT:REF /OPT:ICF "${libdirs[@]}")
lld-link "${link_common[@]}" /OUT:"$out/dlssg_to_xefg_intel_is_better.dll" \
    "${main_objs[@]}" "$obj/cross-build-shims.obj" "$obj/XeFgHostTailJump.obj" \
    d3d12.lib dxgi.lib bcrypt.lib advapi32.lib user32.lib >"$out/link-main.log" 2>&1 || {
        echo "DLL link failed" >&2; head -60 "$out/link-main.log" >&2; exit 1;
    }

clang-cl --target=x86_64-pc-windows-msvc "${common[@]}" "${cxx_flags[@]}" /Fo"$obj/EarlyLoader.obj" "$root/src/loader/EarlyLoader.cpp" >"$obj/EarlyLoader.compile.log" 2>&1 || {
    echo "EarlyLoader compile failed" >&2; head -40 "$obj/EarlyLoader.compile.log" >&2; exit 1;
}
lld-link "${link_common[@]}" /OUT:"$out/dlssg_to_xefg_loader.asi" \
    "$obj/EarlyLoader.obj" "$obj/cross-build-shims.obj" >"$out/link-loader.log" 2>&1 || {
        echo "ASI link failed" >&2; head -60 "$out/link-loader.log" >&2; exit 1;
    }

echo "Cross-build Linux x86_64 -> PE32+ x64"
echo "clang-cl: $(clang-cl --version | head -1)"
echo "lld-link: $(lld-link --version | head -1)"
echo "llvm-ml: $(llvm-ml /? 2>&1 | head -1 || true)"
echo "Vulkan runtime: built in (Vulkan headers from $vk)"
echo "MSVC CRT/SDK: $msvc"
echo "build_id=$build_id"
sha256sum "$out/dlssg_to_xefg_intel_is_better.dll" "$out/dlssg_to_xefg_loader.asi"
ls -l "$out/dlssg_to_xefg_intel_is_better.dll" "$out/dlssg_to_xefg_loader.asi"
