# Component dependencies and redistribution classification

Machine-readable source of truth: [`packaging/components.json`](../../packaging/components.json).
This document explains the families and the decisions behind the A–E classes.
Audit date: 2026-12-16.

## Classes

| Class | Meaning | In the proposed public package? |
| --- | --- | --- |
| A | Redistribution grounded in own code or demonstrated authorization with identified obligations | Yes (source/metadata/notices and clearly authorized items) |
| B | External user dependency obtained through an authorized source | No; verified locally only |
| C | Local preparation: generation/preparation is technically possible under applicable terms | No; generated locally by the user/build |
| D | Exclusion: unnecessary or build-only tool | No |
| E | Indeterminate: insufficient evidence to authorize redistribution | **Never** |

## Runtime and build dependency map

| Family / key files | Category | Runtime need | RDNA 2 need | Local preparation / substitution |
| --- | --- | --- | --- | --- |
| Project source, tests, docs, tools, installer (`src/`, `tests/`, `tools/`, `docs/`, `install.sh`) | A | No (build/dev) | No | Maintained in Git; GPL-3.0-or-later with complete source |
| `dlssg_to_xefg_intel_is_better.dll` (provider DLL) | **E** | Yes | Yes | Built locally from source plus generated headers, but the compiled image embeds the E witness table; do not publish until resolved |
| `dlssg_to_xefg_loader.asi` (loader ASI) | A | Yes | Yes | Rebuild from `src/loader/EarlyLoader.cpp`; own GPL code, no third-party payload observed |
| `src/MfgPort/RuntimeLayout.generated.h` | **E** | No (compiled into DLL) | Yes | Cannot be generated from public sources; generated from Intel `libxess_fg.dll` bytes; excluded from Git and public distribution |
| `src/MfgPort/HalfInputs.h` | C | No (compiled into DLL) | No (optional feature) | Compile `HalfInputs.hlsl` to DXIL with official DXC and emit the upstream `uint8_t[]` table format |
| `src/MfgPort/XeFGFlowUp.h` | C | No (compiled into DLL) | No (optional path) | Compile `XeFGFlowUp.hlsl` to DXIL with official DXC and emit the table |
| `src/MfgPort/XeFGSplatPadded.h` | C | No (compiled into DLL) | No (optional half-res/padded path) | Compile `XeFGSplatPadded.hlsl` to DXIL with official DXC and emit the table |
| `third_party/glslang/glslang.exe` | D | No | No | Build-only Windows binary; replace on Linux with the system `glslangValidator` (official package, observed `1:1.4.363.0-1.1`) or official upstream release; `GenerateXeFgCoopMat.py --glslang` already supports it |
| 54 DXIL programs + `programs.tsv` (`xefg_mfg_programs/*.dxil`) | **E** | Yes | Yes | Prepare locally with `tools/prepare_local_deps.py` from a user-supplied official MFG-Unlocker v1.7.3 ZIP/DLL after pinned SHA-256 checks; never publish |
| 83 Vulkan models + `vulkan/programs.tsv` (`xefg_mfg_programs/vulkan/74xx.spv`) | **E** | Yes | Yes | Same local preparation from official MFG-Unlocker v1.7.3; all hashes match tracked `programs.tsv` and `external-sha256.json`; never publish |
| `input_copy_0..2.spv` | A | No (already embedded in `VulkanInputCopy.h`) | No | MFG-Unlocker MIT own input-copy shaders; `prepare_local_deps.py` recovers byte-exact modules from the tracked `VulkanInputCopy.h` pins |
| `xefg_cuda_layers.fatbin` | C | Optional NVIDIA route | No | Extract locally from official MFG-Unlocker v1.7.3 or rebuild from MIT `src/MfgPort/Cuda/xefg_cuda_layers.cu` with a user-supplied CUDA Toolkit; not needed for RX 6950 XT |
| `wmma/*.dxbc` + variants (`dot4_split`, `wave64`) and TSV manifests | C | Yes | Yes (Hybrid7/WMMA) | Compile tracked MIT `src/MfgPort/Wmma/xefg_wmma_layers.hlsl` with DXC `cs_6_6` per variant; manifests include hashes; verify with `tools/CheckXeFgWmma.py` |
| `vulkan/coopmat/**` | C | Optional Vulkan coopmat route | No (RDNA 2 lacks coopmat) | Generate with `python3 tools/GenerateXeFgCoopMat.py --output DIR --glslang <glslangValidator>` from MIT `.comp`; verify with `tools/CheckXeFgCoopMat.py` |
| `vulkan/XeFGFlowUp.spv` | C | Optional Vulkan route | No | Compile GPL-3.0-or-later `src/MfgPort/XeFGFlowUp.hlsl` with DXC `-spirv -T cs_6_2 ...`; not rebuilt in this audit (DXC absent) |
| `replacements/*.dxil`, `*.spv` | C | Optional splat replacements | No (standard path falls back) | Compile tracked MIT/GPL shader sources with DXC/glslang; six reference files; no clean rebuild verified here |
| Text metadata/notices (`third_party/xefg_mfg_programs/vulkan/`, `LICENSE`, `NOTICE.md`, MIT/BSD notices) | A | Metadata/license | Yes | Include verbatim; never remove credits or third-party notices |
| OptiScaler host installation | B | Yes | Yes | User obtains from official project; installer selects an explicit root with `OptiScaler.ini` and never modifies host files except our managed custom/plugin paths |
| `libxess_fg.dll` (Intel XeSS runtime) | B | Yes | Yes | User obtains unmodified from official OptiScaler/game; installer verifies PE32+ x64 and compatible 1.3.1.78/1.3.4.95 version; never redistributes or accepts licenses |
| Official `MFGUnlocker-v1.7.3.zip` / `MFGUnlocker.dll` | B | No (preparation input) | No | User obtains from official MFG-Unlocker release; optional input to local extraction of category E program data; never redistributed |
| MSVC CRT/Windows SDK, `xwin`, Visual Studio/MSBuild, Vulkan-Headers | D | No | No | Build-only; obtain from official sources under their licenses; do not auto-accept EULA; cross-build not verified in this audit because the tree is absent |
| Official DXC, Khronos glslang/SPIRV-Tools, Linux `glslangValidator` | D | No | No | Build-only; obtain official releases/distribution packages; no Windows executable required for Linux SPIR-V preparation |

## Individual examination of the four excluded headers

1. **`src/MfgPort/HalfInputs.h`** (20,953 bytes, SHA-256
   `ea537cbc0694dbf7d6ab84d3f06dd28f22a72ebb9f4dee648afe18fa8add650a`):
   generated by upstream `build.py` from the tracked GPL-3.0-or-later
   `HalfInputs.hlsl`. It contains a compiled DXIL blob as a C++ table. It can be
   regenerated locally from the tracked source with an official DXC compiler.
   Category C; not included in Git/public package.
2. **`src/MfgPort/XeFGFlowUp.h`** (20,030 bytes, SHA-256
   `a9ac396c6d4aa6530a3bc23ddbc22919a8623814d4751d65fac0e0fd7ade4d72`):
   generated from tracked `XeFGFlowUp.hlsl` (GPL-3.0-or-later). Same generation
   path and optional flow-upsample feature. Category C.
3. **`src/MfgPort/XeFGSplatPadded.h`** (22,751 bytes, SHA-256
   `74a52e48e521bd63463ddfd21c59b5388f987a29bf2b9881fcfd9ff09d30259a`):
   generated from tracked `XeFGSplatPadded.hlsl` (GPL-3.0-or-later). Same
   generation path, optional padded-splat feature. Category C.
4. **`src/MfgPort/RuntimeLayout.generated.h`** (280,936 bytes, SHA-256
   `c8fc3211b5ec57a2a1eda47001f5ff305b540d808c79cc73753a298516cee284`):
   a table of 82 byte witnesses (`fg78_*`, `fg68_*`, `fg95_*`) and relocation
   edges generated by MFG-Unlocker's `tests/make_xefg_layout.py` from Intel
   `libxess_fg.dll` code. It is byte-identical to MFG-Unlocker's public
   `source/native/xess/runtime_layout.generated.h`, which that project publishes
   under MIT, but the witness bytes are Intel runtime code patterns. It cannot
   be generated from public repository sources. Intel's XeSS license prohibits
   reverse engineering, decompilation or disassembly and only allows unmodified
   binary redistribution with notice. Category **E**; excluded from Git and from
   any proposed public binary payload. The provider DLL embeds all 82 arrays, so
   it inherits this exclusion until replaced/clarified.

## External component hashes pinned for local verification

- MFG-Unlocker v1.7.3 ZIP:
  `004a22747fd00aa0ea906b5d9a6f2f7ef35578631b7f3849da73cba811cd1222`
- MFGUnlocker.dll:
  `ae31d1d40ad47c017e7a61c94b40ee828475ebc544bf4a84711c70b7fa46db7c`
- Pinned DXIL manifest:
  `d74bd783d29280ed372653701ce9b0395362e381faace1213206e0bdd9bfc9e5`
- Tensor-core fatbin:
  `2ffae52e7878ae7e374ff953b864204f079c3199dc904b2ce7ecf8b37ee130f7`
- Vulkan model manifest (tracked public):
  `b2e2822b3281c31fc1f71e048e29ce283fc4e83e7f1b65651489ab1d9da5b37e`
- Public external input manifest: [`external-sha256.json`](../../external-sha256.json)
  (91 entries: 86 SPIR-V, one glslang executable, three generated headers and
  `RuntimeLayout.generated.h`).

## Local preparation that is already demonstrated

```bash
python3 tools/prepare_local_deps.py \
  --mfg-unlocker /path/to/MFGUnlocker-v1.7.3.zip \
  --output /tmp/xefg-deps/xefg_mfg_programs
```

The tool performs no network access and refuses a different ZIP/DLL or any
corrupt output. It verifies the pinned manifest SHA-256, all 54 DXIL rows, all
83 Vulkan models against the tracked public `programs.tsv`, all three input-copy
modules against `VulkanInputCopy.h`, the fatbin pin, and every SPIR-V hash in
`external-sha256.json`. It writes a truthful local `SOURCE.txt`; the remaining
145 program files match the RC11 reference package byte-for-byte. This is a
local preparation mechanism, not a redistribution authorization.

## Explicitly not distributed

- No DLL, ASI, SPIR-V, DXIL, DXBC, fatbin, archive, model weights or
  Intel-derived data is committed to Git.
- Category E components (provider DLL with embedded witnesses, DXIL/Vulkan
  model program sets) must not appear in any public release payload.
- Category B dependencies (`OptiScaler`, `libxess_fg.dll`, official MFG-Unlocker
  release) are never bundled; the installer only validates a user-supplied copy.
- Build-only tools (MSVC SDK, DXC, glslang, xwin) are not bundled.
