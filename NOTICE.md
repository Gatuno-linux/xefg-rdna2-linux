# Third-party notices

This source edition preserves the original attributions and license texts.
Distribution metadata classifies components as A–E in
`packaging/components.json` and `docs/rdna2/DEPENDENCIES.md`. No binary payload,
compiled shader, Intel runtime, model weight or Intel-derived program data is
included in the public source repository. Local preparation from a
user-supplied official MFG-Unlocker release is documented in
`docs/rdna2/INSTALLATION.md`; it does not change the redistribution terms below.

## MFG-Unlocker

`src/MfgPort/` and the model port in `src/MfgKernels.cpp` are ported from
[MFG-Unlocker](https://github.com/dashdogy/MFG-Unlocker), specifically `source/native/xess/runtime_layout.h`,
`runtime_layout.generated.h`, `runtime_payload.*`, `port/model_port.h`, `port/shader_port.h`, the tensor-core
route and kernels in `xess/cuda/`, and the NVAPI ownership helpers in `adapter_discovery.h` and `overlay_native.h`.

MIT License, Copyright (c) 2026 Michael Robles. The build writes a copy next to the generated program set. The full text
is reproduced here:

```
MIT License

Copyright (c) 2026 Michael Robles

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

## Intel XeSS Frame Generation program data

This project does not ship Intel's XeSS SDK binaries, model weights or tensors, and it does not commit the ported
program set either. Intel's XeSS SDK license permits use and redistribution of the unmodified binary software only
with the copyright notice and terms included, and prohibits reverse engineering, decompilation or disassembly of the
software and modification or alteration of the software or its operation; the project does not rely on that license to
redistribute modified/translated program data or derived witness tables. Components with indeterminate redistribution
evidence are classified E and excluded from the proposed public distribution. The build downloads MFG-Unlocker's pinned v1.7.0 release dll, extracts `xefg_mfg_programs\programs.tsv`
and the DXIL programs it lists, and verifies them against MFG-Unlocker's pinned manifest SHA-256. The dll reads that set
from next to itself at runtime. The release dll itself is not redistributed by this project.

That program data is derived from programs in Intel's XeSS SDK and is not covered by MFG-Unlocker's MIT license; it
remains subject to Intel's license terms for the XeSS SDK. MFG-Unlocker's own description of it is in
`source/native/xess/XEFG-PROGRAMS-NOTICE.txt`.

## NVIDIA and the tensor-core kernels

`src/MfgPort/Cuda/` contains MFG-Unlocker's XeFG tensor-core route and kernels, covered by the MIT text above. The
tensor-core fatbin is extracted at build time from MFG-Unlocker's pinned release DLL (RCDATA 7300, SHA-256
`2ffae52e…`), where it was built with CUDA Toolkit 13.2. The optional `CudaRoot` source build compiles
`xefg_cuda_layers.cu` with CUDA 13.2 instead. The dll does not link or ship the CUDA runtime. The route calls NVIDIA's
D3D12 NvAPI extensions in the installed driver at runtime. The NVIDIA driver and CUDA Toolkit are subject to NVIDIA's
terms; this project does not redistribute the CUDA Toolkit.

Intel and XeSS are trademarks of Intel Corporation or its subsidiaries.

## Coldwood1026/OptiScaler & Magpie Experimental

`src/host/XeFgPatchTransaction.h` and the XeFG unlock byte-pattern cross-checks in `src/host/XeFgHostPolicy.h`
incorporate transactional patching and unlock site designs adapted from:

- [Coldwood1026/OptiScaler](https://github.com/Coldwood1026/OptiScaler) (`@70676c5`, `XeFGUnlock.h`, `XeFGPacing.h`, GPL-3.0).
- [Magpie Experimental 0.7.1](https://github.com/SAOG0721/Magpie/releases/tag/v0.7.1-experimental) (`XeSSFGPatchTransaction.h`, `XeSSFGCompatibility.h`, `XeSSFGPacing.h`, GPL-3.0).

## Upstream dlssg-to-xefg and fork lineage

The public source edition credits the code lineage from
[FakeMichau/dlssg-to-xefg](https://github.com/FakeMichau/dlssg-to-xefg) through
the intermediate fork
[realdody/dlssg-to-xefg-xmx](https://github.com/realdody/dlssg-to-xefg-xmx) and
[kedaitinh12/dlssg-to-xefg-xmx](https://github.com/kedaitinh12/dlssg-to-xefg-xmx)
commit `cf71f1cf7576b0bb3340d2294209f643ad669156`. The specific RDNA 2 and
Linux/Proton changes are documented in `README.md` and `docs/rdna2/`.

`src/MfgPort/HalfInputs.hlsl`, `src/MfgPort/HalfInputs.h`, `src/MfgPort/XeFGSplatPadded.hlsl`,
`src/MfgPort/XeFGSplatPadded.h`, the `SPLAT_PADDED` edge-padding variant in `src/MfgPort/splat_motion_aware.hlsl`,
`src/MfgPort/XeFGFlowUp.hlsl`, `src/MfgPort/XeFGFlowUp.h`, and the OptiScaler HUD timing idle gate
(`Timing::Wanted`), the `CalledFrom` return-address + stack-walk fallback pattern in `src/Util.h`, and the vkd3d-proton
D3D12-to-Vulkan interop layer (`ID3D12DXVKInteropDevice` / `ID3D12DXVKInteropDevice1`, RADV cooperative-matrix feature
probe, resource/layout mapping, Begin/End command-buffer interop, and frame-pair side-switch policy in
`src/vulkan/Vkd3dInterop.h`, `src/vulkan/Vkd3dInterop.cpp`, and `src/vulkan/Vkd3dInteropPolicy.h`, adapted from upstream
`src/Exports.cpp:19–47, 109–243, 368–398`) are ported or adapted from upstream
[dlssg-to-xefg](https://github.com/FakeMichau/dlssg-to-xefg) (GPL-3.0-or-later).

## larp-dilih (DropItLikeItsHot)

The startup Windows TDR registry diagnostic (`TdrLevel`, `TdrDelay`, `TdrDdiDelay` logging and `TdrLevel` 0/1 warning
in `src/Log.cpp` and `src/vulkan/Vkd3dInteropPolicy.h`) is adapted from `crates/larp-gpu/src/tdr.rs` in
`larp-dilih` (DropItLikeItsHot v1.3.2, GPL-3.0-or-later).
