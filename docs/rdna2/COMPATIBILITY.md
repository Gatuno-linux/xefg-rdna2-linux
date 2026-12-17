# Compatibility, tested hardware and requirements

Compatibility statements here describe evidence collected up to 2026-12-17.
They are not a promise of universal compatibility.

## Reference environment

| Item | Reference value / note |
| --- | --- |
| OS / architecture | CachyOS Linux x86_64 (Arch-family), kernel 7.3.x reference station |
| CPU / GPU | AMD Ryzen 9 9900X3D; AMD Radeon RX 6950 XT (Navi 21, PCI `1002:73a5`, RADV, Mesa 26.3.x reference) |
| Session / display | Wayland; reference display 2560x1440, VRR/HDR untouched by this work |
| Compatibility layer | Steam/Proton on Linux; Proton-CachyOS and GE-Proton are the documented Proton families; exact versions vary and must be checked locally with `--doctor` |
| Plugin host | OptiScaler v10 pre-release family (reference environment checked OptiScaler v10.0.0-pre1 2026-12 builds); public OptiScaler releases are GPL-3.0 and may differ |
| Intel runtime | `libxess_fg.dll` XeFG 1.3.1.78 or 1.3.4.95; must be unmodified from an official source |
| Native Windows validation (2026-12-17) | Windows 11 Pro 26H2 10.0.26300.10251 x64; AMD Radeon RX 6950 XT (`1002:73a5`); AMD Software 26.12.1 / driver 32.0.21045.35002; Final Fantasy XVI 1.03, D3D12, 2560×1440, 3× FG, model 16, Hybrid7; unmodified Intel `libxess_fg.dll` 1.3.1.78; OptiScaler 10.0.0-dev `d5d0bb91`; XeFG `fa83858f7f87` (`v0.2.0-rdna2`) |
| RDNA 2 profile | `Hybrid7`: Wave32 on seven model-16 layers and ten layers on the Stock path, automatically selected on the validated `1002:73a5` identity and, experimentally, on listed RX 6000 identities under Wine/Proton with the verified shader set; Stock remains the safe fallback and explicit opt-out |
| Reference game scenario | Final Fantasy XVI on the reference station (RDNA 2 Linux/Proton checks from the RC11 development history) and in the native Windows 11 reference configuration above (validated 2026-12-17); this distribution audit itself did not run the game or measure performance |

The compatibility of this reference GPU **does not prove universal RDNA 2
compatibility**.

## Compatibility matrix

| Platform / component | Status | Notes |
| --- | --- | --- |
| CachyOS / Arch Linux x86_64, Wayland, Steam + Proton | Supported focus | Installer is Python standard library + Bash; offline once payload/deps exist |
| Other Linux distributions | Limited / not promised | Tools/tests use POSIX/Linux features; report issues with details; no universal promise |
| Steam native | Detection supported (read-only known paths) | Detection is informational; installer never edits Steam or Proton prefixes |
| Steam Flatpak | Detection supported (read-only known paths) | OptiScaler root must still be selected explicitly; no automatic game modification |
| Heroic / Lutris / Faugus | Known paths detected (read-only) | Detection only; install behavior requires OptiScaler layout with `OptiScaler.ini` |
| RX 6950 XT (`1002:73a5`) | Reference target | Reference Hybrid7 Auto, INI and live toggle preserved |
| RX 6000 Navi 21 | Experimental (automatic) | AMD `73af`, `73bf` (6900 XT and 6800 series); Hybrid7 auto under Wine/Proton when checks pass, Stock opt-out |
| RX 6000 Navi 22 | Experimental (automatic) | AMD `73df` (6700/6750 series and mobile variants); Hybrid7 auto under Wine/Proton when checks pass, Stock opt-out |
| RX 6000 Navi 23 | Experimental (automatic) | AMD `73e0`, `73ef`, `73ff` (6600/6650 series and related variants); Hybrid7 auto under Wine/Proton when checks pass, Stock opt-out |
| RX 6000 Navi 24 | Experimental (automatic) | AMD `7424`, `743f` (6300/6400/6500 series and related variants); Hybrid7 auto under Wine/Proton when checks pass, Stock opt-out |
| Other RDNA 2 IDs, APUs | Not eligible | Stock profile automatically and for override requests |
| AMD RDNA 3 / RDNA 4 | Not verified by this distribution audit | Cooperative-matrix outputs exist in RC11 payload but are not tested here |
| NVIDIA GPUs / CUDA route | Not verified | Optional fatbin/CUDA path not needed for RDNA 2; not compiled or redistributed in this audit |
| Intel Arc / XMX native | Not verified | Not part of RDNA 2 reference distribution |
| OptiScaler other versions/layouts | Not guaranteed | Installer requires `OptiScaler.ini` and compatible plugin/custom-provider support; test with the official release/layout you use |
| `libxess_fg.dll` 1.3.1.78 / 1.3.4.95 | Known builds | Installer checks PE32+ x64, exact version, TimeDateStamp and SizeOfImage; deep program compatibility is audited by `tools/CheckXeFgBuild.py` when available |
| Windows x64 | Reference configuration validated in native gameplay (2026-12-17); experimental overall | CI builds the PE x64 DLL/ASI and exports. The public `v0.2.0-rdna2` build (`fa83858f7f87`, payload DLL `323f481b…`) passed native Windows 11 Pro 26H2 gameplay validation with the RX 6950 XT, FFXVI 1.03 (D3D12, 2560×1440, 3× FG, model 16) and Hybrid7 (Stock, Auto, explicit Hybrid7 and `XEFG_RDNA2_DOT4=0` fallback). Other GPUs, games and drivers remain unvalidated natively; on native Windows only the RX 6950 XT may select Hybrid7, other RX 6000 cards stay Stock (`experimental_requires_wine`). See [WINDOWS.md](WINDOWS.md) and the validation section below |
| Game execution, visual quality and performance | Reference game validated on Linux/Proton and in the native Windows 11 reference configuration (RX 6950 XT, 2026-12-17); not a benchmark | FFXVI sessions on the reference station completed cleanly; the public Windows build passed Stock/Auto/Hybrid7/DOT4-fallback sessions, while a local experimental reconstruction variant tied in FPS. No universal FPS, latency or visual-quality claim is made |

## Native Windows 11 validation (2026-12-17)

The public Windows x64 `v0.2.0-rdna2` build (`fa83858f7f87`, payload provider DLL `323f481b…`) passed a native in-game validation in Final Fantasy XVI 1.03 on Windows 11 Pro 26H2 (D3D12, 2560×1440, 3× FG, model 16, Hybrid7, RX 6950 XT `1002:73a5`, driver 32.0.21045.35002, unmodified `libxess_fg.dll` 1.3.1.78, OptiScaler 10.0.0-dev `d5d0bb91`). Four sessions logged `programs_build` `fa83858f7f87`, WMMA active, 2560×1440, active model 16, `execute_success=true`, `warn=0`, `fail=0` and clean exit:

- Stock (`XEFG_RDNA2_PROFILE=stock`): `effective_profile=stock`, `fallback_reason=profile_stock`, no Wave32/Wave64 replacements, `used_dot4=false`.
- Auto (no override; `Rdna2Hybrid7=true` in INI): `effective_profile=hybrid7`, `fallback_reason=none`, mask `0x1C238`, 12 Wave32 / 0 Wave64, `used_dot4=true`, zero fallbacks.
- Explicit Hybrid7 (`XEFG_RDNA2_PROFILE=hybrid7-experimental`): same effective Hybrid7 result.
- DOT4 fallback (`XEFG_RDNA2_PROFILE=hybrid7-experimental`, `XEFG_RDNA2_DOT4=0`): `effective_profile=stock`, `fallback_reason=rdna2_dot4_env_off`, `used_dot4=false`.

An additional round-15 evaluation used local opt-in Windows builds (`integration_r15`/`integration_mixed`, internal build ID `fa83858f7f87`, not distributed in Git or the release payload) to compare the original model-16 reconstruction with a mixed `h_reuse` (I1) + original (I2) variant. It was bit-exact (51 expanded cases + fuzz; 20 in-game events, 60 comparisons of 58,982,400 active bytes = 3,538,944,000 bytes, zero differences), and paired GPU timing showed an internal dispatch gain for the mixed variant (pair 659.68 → 646.90 µs, −1.94%, winning 6/6 cycles in TM; RGP/SPM: 8 valid of 14 captures, exact ISA identity). However, the 4×120 s ABBA FPS test tied (original 167.875/167.600 vs mixed 175.358/166.708 presented FPS; 5.2% same-variant drift), so there is no perceptible FPS gain and the original build remains recommended. Scope is limited to the reference configuration above; other GPUs, games, drivers, resolutions and FG/profile combinations remain unvalidated, and other RX 6000 cards stay on Stock on native Windows (`experimental_requires_wine`). Details are in [WINDOWS.md](WINDOWS.md).

## Requirements summary

- Linux x86_64, Bash, Python 3.10+.
- Existing OptiScaler root with `OptiScaler.ini` and compatible unmodified
  `libxess_fg.dll` (1.3.1.78 or 1.3.4.95) from an official source.
- A payload for the provider DLL/ASI/shaders: use the release payload ZIP or a
  locally authorized build (see [DISTRIBUTION.md](DISTRIBUTION.md)). The source
  repository itself does not commit binaries; the 145 local MFG-Unlocker program
  files remain outside the ZIP and are prepared locally from the official
  v1.7.3 archive. Native Windows x64 testing instructions are in
  [WINDOWS.md](WINDOWS.md).
- For local extraction of the pinned MFG-Unlocker program set: official
  `MFGUnlocker-v1.7.3.zip` or `MFGUnlocker.dll` supplied by the user; the
  installer/prepare tool verifies pinned SHA-256 and does no downloads.
- For local shader regeneration: official DXC (Windows/Linux release as
  applicable) and/or Linux `glslangValidator` (installed reference package
  `1:1.4.363.0-1.1`). Windows `glslang.exe` is build-only and excluded.
- For building the provider DLL/ASI: Windows MSVC/MSBuild/SDK or Linux
  cross-build (`clang-cl`, `lld-link`, `llvm-ml`, MSVC CRT/SDK tree,
  Vulkan-Headers v1.4.363); obtain toolchains under their own terms; not
  verified in this audit.

## External dependencies and licensing boundaries

- OptiScaler (GPL-3.0), Intel `libxess_fg.dll` (Intel Simplified Software
  License, binary only, unmodified redistribution permitted with notice; no
  reverse engineering/disassembly/modification), MFG-Unlocker (MIT for its code,
  Intel-derived program data excluded from MIT), glslang/SPIRV-Tools and
  Vulkan-Headers (permissive licenses), MinHook (BSD-2-Clause).
- The installer does not bundle or redistribute any of these user dependencies.
  Category E components in this repository's audit (provider DLL with embedded
  witness table, DXIL/Vulkan model program sets) are not part of the proposed
  public package. See [DEPENDENCIES.md](DEPENDENCIES.md) and
  [DISTRIBUTION-AUDIT.md](DISTRIBUTION-AUDIT.md).

## Reporting compatibility issues

Report the Linux distribution/kernel family, GPU vendor/device ID and driver
name/version, Proton/OptiScaler/`libxess_fg.dll` versions, the selected profile
(Stock/Hybrid7), game name/resolution/frame multiplier if relevant, and the
installer `--doctor` report with paths/genuine personal details reviewed out.
Do not include tokens, account names, serial numbers, UUIDs, full logs, saves or
personal game captures.

## 0.2.0-rdna2 · experimental eligibility

IDs use AMD vendor `1002`, based on libdrm `amdgpu.ids` and the
[PCI ID database](https://github.com/pciutils/pciids/blob/master/pci.ids).
Several revisions and mobile models share IDs. The list indicates eligibility,
not confirmed performance or exact retail model identification. The installer
reports candidates. Only the active D3D12 adapter determines the runtime result.

On Linux/Wine or Proton, the listed RX 6000 adapters select experimental
Hybrid7 automatically on the WMMA network path when the runtime checks pass;
no environment variable is required. The driver must report a trusted,
unambiguous discrete RDNA 2 adapter, SM 6.6 and the seven Wave32 shaders.
Missing requirements, DOT4 disabled, split/Wave64 mode or a conflicting
mask reject the profile and fall back to Stock. Inspect `fallback_reason` in
`wmma_rdna2_profile` (listed experimental adapters log `"experimental_adapter":true`).
On success, expect `effective_profile=hybrid7` and verify actual dispatch
with `used_dot4=true`, `execute_success=true` and zero fallback dispatches.
To force Stock, disable the menu/INI option, set `XEFG_RDNA2_PROFILE=stock`
or set `XEFG_RDNA2_DOT4=0` for the game process. The explicit
`XEFG_RDNA2_PROFILE=hybrid7-experimental` value remains accepted as an override
alias. An explicit non-WMMA path remains the user's choice. No VRAM or speed guarantee.

Em RDNA 2 compatível, `XEFG_RDNA2_DOT4=0` mantém WMMA em Stock.
No evento `wmma_rdna2_dispatch`, espere `used_dot4=false`, zero despachos
Wave32 e Wave64 e `execute_success=true`. Remova a variável e reinicie
o jogo para voltar ao perfil habitual. Nas RX 6000 adicionais elegíveis,
o Hybrid7 experimental é automático no Wine/Proton com WMMA; para forçar
Stock, desative no menu/INI ou use `XEFG_RDNA2_PROFILE=stock`.

On supported RDNA 2 adapters, `XEFG_RDNA2_DOT4=0` keeps WMMA in Stock mode.
The `used_dot4` field reports actual Wave32 or Wave64 replacements.
Successful Stock dispatches report `used_dot4=false` and `execute_success=true`.
On additional eligible RX 6000 adapters, experimental Hybrid7 is automatic
under Wine/Proton with WMMA; use the menu/INI option off or
`XEFG_RDNA2_PROFILE=stock` to force Stock.
