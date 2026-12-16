# Distribution audit — XeFG RDNA 2 Linux/Proton

Audit date: 2026-12-16. Public, sanitized version. All URLs, release assets and
hashes below were consulted on that date. No private repository paths or assets
are referenced in this document.

## 1. Reference projects and versions examined

| Project | Reference | License metadata | Release / commit examined |
| --- | --- | --- | --- |
| MFG-Unlocker (dashdogy) | https://github.com/dashdogy/MFG-Unlocker | MIT (`LICENSE`); `NOTICE.md` excludes Intel XeSS program data from MIT | `v1.7.3`, published 2026-12-03T06:29:41Z |
| dlssg-to-xefg (FakeMichau) | https://github.com/FakeMichau/dlssg-to-xefg | GPL-3.0 (`LICENSE`) | `build-22`, published 2026-12-16T01:50:08Z (`cd12f3a`) |
| Direct base (kedaitinh12) | https://github.com/kedaitinh12/dlssg-to-xefg-xmx | GPL-3.0; fork of `realdody/dlssg-to-xefg-xmx`, which is a fork of FakeMichau's repository | `cf71f1cf7576b0bb3340d2294209f643ad669156` (build 460, 2026-12-13); no GitHub releases |
| OptiScaler | https://github.com/optiscaler/OptiScaler | GPL-3.0 | Public latest release checked: `v0.9.5` (2026-11-16); reference LAN testing used an OptiScaler v10 pre-release with `libxess_fg.dll` 1.3.1.78 |
| Intel XeSS SDK | https://github.com/intel/xess | Intel Simplified Software License (Version October 2022), `LICENSE.txt`; GitHub metadata is `NOASSERTION` | `main` license and third-party notices consulted 2026-12-16 |
| glslang | https://github.com/KhronosGroup/glslang/releases/tag/16.6.0 | Project license text in `third_party/glslang/LICENSE.txt` | Release `16.6.0` (published 2026-09-11T17:45:50Z); Windows asset pinned in `third_party/glslang/README.md` |

Additional provenance consulted:

- MFG-Unlocker `BUILD.md` and `NOTICE.md` (main branch, 2026-12-16).
- FakeMichau `.github/workflows/release.yml` (master branch, 2026-12-16).
- `kedaitinh12/dlssg-to-xefg-xmx` commit `cf71f1c...` tree and `README.upstream.md` in this repository.
- `realdody/dlssg-to-xefg-xmx` GitHub fork metadata: created 2026-10-30, default branch `master`, parent `FakeMichau/dlssg-to-xefg`.

## 2. Observed release structures

### MFG-Unlocker v1.7.3

Release assets:

| Asset | Size | SHA-256 |
| --- | ---: | --- |
| `MFGUnlocker-v1.7.3.zip` | 5,365,303 | `004a22747fd00aa0ea906b5d9a6f2f7ef35578631b7f3849da73cba811cd1222` |
| `SHA256SUMS.txt` | 171 | `dbef1b48ca4164c56b2599dedade8c46b48e5854aa0c41d4eb2ca03855588a64` |

`SHA256SUMS.txt` lists the ZIP and `MFGUnlocker.dll`
(`ae31d1d40ad47c017e7a61c94b40ee828475ebc544bf4a84711c70b7fa46db7c`).
The ZIP contains a single file, `MFGUnlocker.dll` (15,880,704 bytes,
PE32+ x86-64). The DLL is a unified release for NVIDIA MFG and XeMFG
(standalone, through OptiScaler, or as OptiScaler's DLSS Frame Generation
provider). Its `NOTICE.md` states that the DLL embeds DXIL programs (46 derived
from Intel XeSS SDK programs and modified by MFG-Unlocker) and SPIR-V
translations (83 programs, 57 translated from Intel's SDK, the rest MFG-Unlocker
own programs). The notice explicitly says the Intel-derived program data is
Intel's work, is not covered by MFG-Unlocker's MIT license, and remains subject
to Intel's XeSS SDK terms. `BUILD.md` confirms the pinned XeSS program set and
CUDA kernel caches are separately prepared build inputs not included in the
source tree; the release also embeds licenses for Dear ImGui, MinHook and
Ultimate ASI Loader.

A read-only resource audit of the distributed DLL counted 264 RT_RCDATA
resources and found the pinned program manifest
`d74bd783d29280ed372653701ce9b0395362e381faace1213206e0bdd9bfc9e5` (54 DXIL rows,
30 unique DXIL hashes), all 83 Vulkan SPIR-V model hashes and the pinned
tensor-core fatbin (`2ffae52e7878ae7e374ff953b864204f079c3199dc904b2ce7ecf8b37ee130f7`).
The three input-copy SPIR-V modules are not present as separate RCDATA
resources; they are MFG-Unlocker's own shaders and their hashes are pinned by the
project's generator and `src/vulkan/VulkanInputCopy.h`.

### FakeMichau build-22

Release asset `dlssg-to-xefg-22.zip`: 5,940,000 bytes, SHA-256
`0f4f5fccc797d76e729046acf27ef668aabefb62c93ace3a5333914a922765a2`.
The ZIP contains exactly two files:

```text
custom/dlssg-to-xefg/LICENSE
custom/dlssg-to-xefg/dlssg/dlssg_to_xefg_intel_is_better.dll
```

The DLL is PE32+ x86-64 (10,278,912 bytes, SHA-256
`8a32ba52aa99ada42832f5d5e7a83cbb0bbe5caaec2ac8cc59d3fdb4eb274f4a`).
No checksum asset is published separately by that workflow; GitHub exposes the
asset digest. The workflow `.github/workflows/release.yml` builds on
`windows-latest` with MSBuild on every push to `master`, copies the DLL and
`LICENSE` into the `custom/dlssg-to-xefg` layout, creates a ZIP and publishes a
GitHub release. The README requires OptiScaler and a separate
`libxess_fg.dll` (XeFG 1.3.1.78 or 1.3.4.95) unless the game already supplies one.
The repository commits compiled shader headers such as `src/shaders/HalfInputs.h`
and uses its own shader/build layout; the release itself contains no
`xefg_mfg_programs` directory.

### kedaitinh12/dlssg-to-xefg-xmx base and our RC11 public edition

The base commit `cf71f1cf7576b0bb3340d2294209f643ad669156` is a fork of
`realdody/dlssg-to-xefg-xmx` and ultimately of FakeMichau's project. Its public
tree contains the build workflows, `third_party/minhook`, MFG-Unlocker-derived
Vulkan layer sources, and the 91 external inputs later separated by this source
edition (including the four generated headers, 86 SPIR-V files and
`third_party/glslang/glslang.exe`).

The RC11 public source edition (`973bbcd`, 303 tracked files) excludes those 91
external inputs by SHA-256 manifest (`external-sha256.json`, 86 SPIR-V,
`glslang.exe`, three generated shader headers and
`RuntimeLayout.generated.h`). It preserves the RC11 RDNA 2 behavior: the
`Hybrid7` profile requests Wave32 on seven model-16 layers and keeps ten layers
on the stock path, with automatic fallback to Stock outside the validated
RX 6950 XT identity; Stock remains selectable. The reference RC11 release-shaped
staging tree observed in the local audit contains 676 files: 455 SPIR-V,
99 DXBC, 58 DXIL, 51 TSV manifests, five text metadata/license files, two
Markdown docs, one fatbin, one provider DLL and one ASI loader (plus directory
entries in the ZIP count).

## 3. Component relationships and technical differences

| Aspect | MFG-Unlocker v1.7.3 | FakeMichau build-22 | Our RC11 |
| --- | --- | --- | --- |
| Own code license | MIT | GPL-3.0 | GPL-3.0-or-later |
| Embedded third-party program data | Yes, inside DLL; Intel terms explicitly carved out | No separate Intel-derived program directory in release; external `libxess_fg.dll` required | Model programs live in `xefg_mfg_programs/` next to DLL (54 DXIL, 83 Vulkan SPIR-V, WMMA/coopmat/replacements/fatbin); `libxess_fg.dll` also required |
| Code provenance | Original MFG-Unlocker implementation | Original GPL project; forked by realdody and kedaitinh12 | Ports MFG-Unlocker code (MIT) and adapts FakeMichau/upstream code; adds RDNA 2 Hybrid7, Linux/Proton testing and cross-build tooling |
| Release automation | GitHub releases via project build process; assets ZIP + checksums | GitHub Actions on push to `master`; ZIP built with MSBuild | Public Linux source-only CI (`linux.yml`) on Ubuntu; Windows build workflow disabled/not in public active workflows; installer workflow prepared but not active |
| User inputs | Game + MFG-Unlocker DLL renamed as proxy; OptiScaler optional | OptiScaler + `libxess_fg.dll` | OptiScaler + `libxess_fg.dll` + `xefg_mfg_programs` program set; source/build or authorized payload for the provider DLL/ASI |
| Embedded Intel-derived witness table | Yes (MFG-Unlocker source builds `runtime_layout.generated.h`) | Not observed in release layout | `RuntimeLayout.generated.h` is compiled into our provider DLL and is excluded from public Git |
| Redistribution status | MFG-Unlocker publishes own DLL with explicit MIT carve-out for Intel program data; we cannot treat that publication as authorization for our use | GPL-3.0 DLL + LICENSE only | Provider DLL and model program set are category E for public redistribution in this audit; loader ASI and source are category A/C |

## 4. Licensing findings that drive the distribution strategy

Intel's `LICENSE.txt` (Simplified Software License, Version October 2022) states:
"Use and Redistribution. You may use and redistribute the software, which is
provided in binary form only, (the 'Software'), without modification, provided
the following conditions are met: Redistributions must reproduce the above
copyright notice and these terms of use in the Software and in the documentation
and/or other materials provided with the distribution. ... No reverse
engineering, decompilation, or disassembly of the Software is permitted, nor any
modification or alteration of the Software or its operation at any time,
including during execution."

Consequences for this project:

1. The 54 DXIL programs, the 83 Vulkan model programs and any program data
   derived/translated from Intel's XeSS SDK are **not** ours to redistribute
   under MFG-Unlocker's MIT license or our GPL license. MFG-Unlocker's own notice
   says the same. They are category E and must be prepared locally only from a
   user-supplied official MFG-Unlocker release, without our project
   redistributing them.
2. `RuntimeLayout.generated.h` contains byte witnesses generated from Intel's
   `libxess_fg.dll`. MFG-Unlocker publishes its source under MIT, but the
   underlying bytes are Intel runtime code patterns and the MIT claim does not
   establish Intel authorization. It is category E for our public distribution.
   Because the provider DLL compiles this header into its image (verified: all
   82 witness arrays appear in the reference DLL), the provider DLL itself also
   remains category E until the component is removed or its terms are clarified.
3. `libxess_fg.dll` is an Intel binary runtime. It can be obtained unmodified by
   users from official OptiScaler or game distributions with the Intel notice;
   this project does not redistribute it. It is category B.
4. MFG-Unlocker's own CUDA kernel source, MinHook (BSD-2-Clause), Khronos
   Vulkan-Headers/glslang (permissive licenses), OptiScaler (GPL-3.0) and the
   project's own GPL-3.0-or-later code retain their respective permissions and
   obligations. Notices must remain in every distribution.
5. `third_party/glslang/glslang.exe` and the Windows MSVC/Windows SDK are
   build-only tools. They are not shipped in a runtime distribution. On Linux,
   `tools/GenerateXeFgCoopMat.py` already accepts a system `glslangValidator`;
   the installed native package reports version `1:1.4.363.0-1.1` and provides a
   compatible compiler for local SPIR-V preparation without the Windows binary.

## 5. Audit conclusions

- The current public repository is a source-only edition and remains the correct
  public artifact until binary redistribution questions for category E
  components are resolved.
- A distribution similar to FakeMichau's (shipping only the GPL DLL) is the right
  long-term model **only if** the provider DLL no longer embeds Intel-derived
  witness data and the model program set is prepared locally by the user from
  official upstream sources. In the present tree the DLL still embeds the
  witnesses, so shipping it is not authorized by this audit.
- A hybrid strategy (source + installer + validator + safe local preparation from
  official MFG-Unlocker and OptiScaler sources) is viable now and is the chosen
  architecture in `docs/rdna2/DISTRIBUTION.md`.
- Local preparation from the official `MFG-Unlocker v1.7.3` release was verified
  in lab: after SHA-256 checks of the official ZIP/DLL, extraction produced all
  54 DXIL programs matching manifest `d74bd783...`, all 83 Vulkan models matching
  the tracked `programs.tsv`, the three input-copy modules matching
  `src/vulkan/VulkanInputCopy.h` pins, and the pinned fatbin. No private
  repository access was needed.
