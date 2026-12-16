# Distribution architecture — XeFG RDNA 2 Linux/Proton

> **0.2.0-rdna2** adds automatic experimental Hybrid7 for listed RX 6000 adapters (with Stock opt-out), launcher modes and a bilingual Windows x64 testing guide ([WINDOWS.md](WINDOWS.md)).
>
> **Current release state (0.2.0-rdna2):** public releases provide source and installer tarballs, a 530-file category A/C payload ZIP (provider DLL, loader ASI, WMMA/coopmat shaders, manifests and `redistribution-report.json`) and `SHA256SUMS`. Category E/B/C local preparation data (the 145 MFG-Unlocker program files, `libxess_fg.dll` and OptiScaler) are not bundled; the 138 category E files remain outside the public ZIP and `blocked` from redistribution. The server-side source tree itself still commits no binaries. The historical strategy comparison below describes the 0.1.0 audit and remains as design rationale; for current requirements see [Compatibility](COMPATIBILITY.md).


Decision date: 2026-12-16. Public, sanitized version. See
[`DISTRIBUTION-AUDIT.md`](DISTRIBUTION-AUDIT.md) for evidence and
[`DEPENDENCIES.md`](DEPENDENCIES.md) for the component classes.

## 1. Chosen strategy: D — hybrid distribution

**Public source + installer + manifests/docs**, with:

- **Public payload eligible by class:** only category A source, metadata,
  notices and documentation. No binary payload is included in the current
  candidate; a future binary payload may include only components that remain A
  after a clean rebuild audit.
- **External dependencies supplied by the user:** OptiScaler host,
  `libxess_fg.dll` from an official OptiScaler/game installation (category B),
  and optionally the official MFG-Unlocker v1.7.3 release used only as a local
  preparation input.
- **Local preparation:** generated headers from tracked HLSL (category C), shader
  outputs generated from tracked HLSL/GLSL with official DXC/glslang, and the
  category E model program set extracted locally from a user-supplied official
  MFG-Unlocker release with pinned hash verification. The installer never
  downloads anything and never accepts third-party licenses.
- **Blocked for public binary release:** the provider DLL embeds all 82
  Intel-derived witness arrays from `RuntimeLayout.generated.h`, and the 54
  DXIL/83 SPIR-V model program sets are Intel-derived/mixed. These are category
  E and remain outside the public candidate until terms are clarified or the
  embedding is removed by an authorized, separately tested code change.

## 2. Strategy comparison

| Criterion | A — reduced FakeMichau-like | B — installer + local prep | C — local cross-build | D — hybrid (chosen) |
| --- | --- | --- | --- | --- |
| Terms compliance | Fails now: shipping our DLL would embed category E witnesses; model data also E | Compliant if public package has no E binaries and user supplies external deps | Compliant in principle but still needs category E headers/programs locally; MSVC SDK license must be obtained by user | Compliant: source/installer only; local prep from user-supplied official sources; E never published |
| Technical viability | DLL itself works; distribution model blocked | Viable now; no compiler required for install if user has a local payload/build | Viable only after obtaining MSVC CRT/SDK; cross-build not verified in this audit | Viable now; best combination of ready tooling and future binary option |
| Ease for common user | Easiest if allowed | Moderate: select OptiScaler, provide local payload/deps, run one command | Hard: Windows-style SDK/CRT setup or xwin terms | Moderate now; becomes easiest after an authorized A-only binary payload is published |
| Manual steps | 1 extract | `--doctor` + one install command; local prep of MFG set if needed | many build commands | One command for install/update/verify/rollback/uninstall; optional local prep |
| Developer-environment independence | High | High: installer uses known paths only and explicit `--optiscaler-dir`; no private paths | Medium: toolchain versions and Vulkan-Headers must be provisioned | High |
| Reproducibility | Binary build not verified here | Deterministic manifest/hash verification; state transactions tested | Needs SDK/CRT tree and generated headers | Strong for installer/source/manifests; binary rebuild flag remains a gap |
| Linux/Proton fit | Good | Good: Python 3 stdlib, Bash entrypoint, Steam/Flatpak/Proton/launcher detection, Wayland-safe | Cross-build tooling exists for Linux | Good |
| Preserves RC11 | Yes if same binaries | Yes: installs RC11-shaped payload and keeps Stock/Hybrid7 logic untouched | Depends on rebuild equivalence | Yes: functional source untouched; distribution code/tests/docs only |
| Update ease | Re-extract ZIP | Built-in `--update`, manifest + hash diff, preserved user files | Rebuild + copy | Built-in transactional update |
| Reversibility | Manual backup | Built-in backup snapshots and `--rollback`/`--uninstall` | Manual | Built-in rollback/uninstall verified in isolated tests |
| External infrastructure | GitHub release + user OptiScaler/runtime | No network in installer; GitHub for source/external downloads | Requires official SDK/CRT/compiler sources | Minimal; future release draft workflow prepared but inactive |
| Maintenance burden | Low but blocked legally | Low: manifests/docs/installer shared with future binary release | High: toolchain + CRT/SDK maintenance | Low-to-moderate; one installer serves source now and A-only payload later |

Strategy A is rejected for the present tree. Strategy B/C are subsets of D;
Strategy D is adopted because it makes the installer and manifest machinery
useful now, supports local preparation of authorized categories, and keeps the
path open for an A-only public binary payload without changing the user-facing
flow.

## 3. User flow and automation boundary

| Step from the desired experience | Status in this candidate | Automatable? | Depends on external component or user action |
| --- | --- | --- | --- |
| 1. Access public repository | Yes (source-only edition) | Yes | GitHub hosting |
| 2. Download installer or appropriate distribution | Installer tarball produced by `tools/build_distribution.py`; source tarball and bundle | Yes | Publication of artifacts awaits explicit authorization |
| 3. Run one documented command | `./install.sh` (interactive guide) and `--doctor`/`--install`/etc. | Yes | None |
| 4. Select OptiScaler installation | Explicit `--optiscaler-dir` or interactive selection from bounded known roots; validates `OptiScaler.ini` | Yes, read-only detection | User must have OptiScaler installed from official source |
| 5. Identify and validate dependencies | `--doctor` and pre-install validation: PE32+ x64, compatible `libxess_fg.dll` 1.3.1.78/1.3.4.95, payload manifest/hash/build-id | Yes | External libxess must exist in OptiScaler root or `OptiScaler/` |
| 6. Prepare necessary components locally | `tools/prepare_local_deps.py` extracts pinned program set from user-supplied official MFG-Unlocker v1.7.3 ZIP/DLL; `--deps-dir`/`--mfg-unlocker` integrate with installer; shader generation tools documented | Partly automated; local extraction verified; shader regeneration requires DXC/glslang availability | User must obtain official MFG-Unlocker release and a locally authorized payload/DLL build for now |
| 7. Install RDNA 2 variant | `--install` transactional copy of validated payload, state manifest, hash before/after, lock, recovery | Yes, verified in isolated fixtures | Requires a local payload manifest (currently blocked category E DLL cannot be published) |
| 8. Open game through usual launcher | Not performed in this audit; no game files/prefixes touched | No | User action; game/launcher compatibility not universally promised |
| 9. Use Hybrid7 or Stock | RX 6950 XT selects Hybrid7 automatically; listed RX 6000 adapters select experimental Hybrid7 automatically under Wine/Proton when identity, SM 6.6 and shaders pass; Stock selectable via menu/INI, `XEFG_RDNA2_PROFILE=stock` or `XEFG_RDNA2_DOT4=0` | No installer profile changes; no OptiScaler.ini editing | User menu/environment choice; additional RX 6000 physical game test not done here |
| 10. Update/uninstall/restore without losing files | `--verify`, `--update`, `--rollback`, `--uninstall`; only managed files touched; backups and journal; user files preserved | Yes, tested in isolated fixtures | None |

## 4. Exact public/local/external split

| Location | Contents |
| --- | --- |
| Public source candidate | Tracked source, tests, public metadata/notices, docs, `install.sh`, `tools/install.py`, `tools/verify_install.py`, `tools/prepare_local_deps.py`, `tools/build_distribution.py`, `tools/check_distribution.py`, `packaging/components.json`, `packaging/manifest.schema.json`, `packaging/README.md`, disabled release workflow template |
| Local private/lab candidate | Optional reference-shaped runtime payload used for isolated installer tests and future authorized rebuilds; never committed; category E files remain outside Git and outside the public candidate |
| User-supplied external dependencies | OptiScaler installation (with `OptiScaler.ini`), unmodified `libxess_fg.dll` 1.3.1.78/1.3.4.95 from official OptiScaler/game, optional official `MFGUnlocker-v1.7.3.zip` or `MFGUnlocker.dll` |
| Public future payload (only after resolution/authorization) | Category A files only: source/license/notice metadata and, if a clean rebuild is audited, authorized own binaries such as the ASI or extracted-source shader outputs; never category E/B/C files |

## 5. Proposed first public distribution naming

Use **`0.1.0-rdna2`** as the first public distribution version (for example
`XeFG-RDNA2-Linux-0.1.0-rdna2` source candidate and installer tarball), with an
explicit suffix when only source is published if desired (`0.1.0-rdna2-source`).
Rationale: the project inherited internal RC labels and private `v1.0.x-rdna2`
tags; reusing those numbers publicly would be ambiguous. Semantic `0.1.0`
reflects the first user-facing distribution tooling/release effort, and
`-rdna2` identifies the supported profile scope. No existing release number or
tag is reused.

## 6. Answers to the decisive distribution questions

1. **Can an anonymous user download and use it now?** Not yet as a
   game-ready binary: the public repository is a source edition and the
   installer requires a locally authorized payload for the provider DLL. The
   source, tests, installer, verifier and local preparation tools are publicly
   usable.
2. **Must the user compile anything?** Not for the installer itself; building
   the provider DLL/ASI from public source currently requires an MSVC/Windows SDK
   or cross-build tree (not verified in this audit), or an authorized local
   binary payload.
3. **Must the user already have OptiScaler?** Yes; the installer selects an
   existing OptiScaler root and never installs OptiScaler or `libxess_fg.dll`.
4. **Obligatory external components:** OptiScaler host and compatible
   `libxess_fg.dll`; for local preparation of the pinned model program set, an
   official MFG-Unlocker v1.7.3 release supplied by the user.
5. **Redistributable with documented grounding:** project source GPL-3.0-or-later
   and notices; matching MFG-Unlocker MIT/minhook/glslang notices; the loader ASI
   can be rebuilt from own GPL source; input-copy shaders are MFG-Unlocker MIT
   own shaders with notice; generated shader outputs from public MIT/GPL sources
   are permitted under their licenses once cleanly rebuilt and accompanied by
   sources/notices.
6. **Must remain private:** the provider DLL reference build as currently
   compiled (category E witnesses), the 54 DXIL and 83 Vulkan model program set
   (category E), `RuntimeLayout.generated.h` and any compiled binary embedding
   category E data, plus any private lab artifacts.
7. **Locally preparable under authorized process:** DXIL program set, Vulkan
   models, fatbin and generated headers via local tools after hash verification
   of user-supplied official upstream files; coopmat/shader outputs from tracked
   sources with official compilers; installer can consume them without network.
8. **Can we distribute our own DLL like FakeMichau?** Not under this audit's
   evidence: our DLL embeds Intel-derived witness bytes. If that becomes an
   authorized A-only component or is removed in a separate validated change, a
   FakeMichau-like DLL model is technically viable.
9. **Does the generated DLL incorporate a component of indeterminate
   redistribution?** Yes: `RuntimeLayout.generated.h` (82 Intel-derived witness
   arrays) compiled into the image; the generated shader tables are GPL/C and the
   input-copy modules are MIT, but the witness table is E.
10. **Can we offer a one-command installer?** Yes, functionally: `./install.sh`
    plus documented `--doctor`/`--install`/`--verify`/`--update`/`--rollback`/
    `--uninstall`, validated on disposable fixtures. A one-command game-ready
    public install remains blocked until an authorized public payload exists.
11. **Practical difference from MFG-Unlocker:** MFG-Unlocker ships one unified
    NVIDIA/XeMFG Windows DLL with its model data embedded and an explicit MIT
    carve-out for Intel program data, no Linux installer flow; our project is a
    GPL-3.0-or-later RDNA 2/Linux-focused OptiScaler custom provider requiring
    separate OptiScaler + `libxess_fg.dll` + `xefg_mfg_programs`, with an
    interactive pt-BR Linux installer, local preparation of user-supplied
    upstream data, and a source-only public candidate because the embedded
    witness table blocks redistribution.
12. **Can all preparation be done without the private repository?** Yes for the
    extracted program set (verified from official MFG-Unlocker v1.7.3) and for
    installer operations with a local payload; rebuilding the DLL from public
    source still requires the excluded generated headers (category C restore/DXC
    generation and E `RuntimeLayout.generated.h` not available from public source
    tree) and an MSVC/Windows SDK tree.
13. **Are Stock and RC11 preserved?** Yes: this task did not modify generation
    algorithms, layer masks, Wave32/Wave64 policy, inference, shaders, queues,
    synchronization, frame pacing or the RC11 menu; public changes are limited to
    distribution code, tests, docs, manifests, CI and installation tooling.
14. **Ready for a public release usable by common users?** Not yet for a binary
    game-ready release. The source/installer candidate is ready for review and
    future publication of source; category E components must be resolved first.
15. **What is missing exactly?** (a) Clarify authorization or remove
    `RuntimeLayout.generated.h` from the compiled provider DLL via a separate
    evidenced code change and tests; (b) decide publication of an A-only binary
    payload (at least provider DLL/ASI and any compiled shaders, with licenses and
    sources) and run the disabled release workflow after explicit authorization;
    (c) verify a clean cross-build or Windows build (MSVC CRT/SDK absent in this
    audit); (d) run a manual game/Proton check of the distributed layout; (e)
    keep local model data preparation documented and user-supplied.

## 7. Release workflow readiness

- Active `.github/workflows/linux.yml` remains test-only with `contents: read`
  and pinned checkout Action; it validates source tree, packaging metadata,
  bash syntax, shellcheck, Python/unittest, installer simulation, docs/privacy
  checks and the existing C++ Linux suites.
- `docs/ci-disabled/release-distribution.yml` is an inactive template for a
  future authorized release. It checks commit integrity and allowed files, refuses
  any category E/B/C or forbidden binary path in a public payload, generates
  SHA256SUMS/SBOM-like manifest from a prebuilt public payload, and creates a
  draft release only when explicitly triggered. It must be moved/activated only
  after authorization and a real GitHub Actions run.
