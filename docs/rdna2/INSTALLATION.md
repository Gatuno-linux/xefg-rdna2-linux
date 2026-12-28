# Installation guide — XeFG RDNA 2 Linux/Proton

This guide describes the Linux installer (`install.sh` / `tools/install.py`) and
the local payload workflow. Installation messages are in Brazilian Portuguese;
this documentation is in English.

> **Current public state:** release `v0.2.0-rdna2` ships source and installer
> tarballs, a 530-file category A/C payload ZIP (including the provider DLL,
> loader ASI, WMMA/coopmat shaders and manifests) and a redistribution report.
> `libxess_fg.dll`, OptiScaler and the 145 local MFG-Unlocker program files
> (category E) are **not** redistributed: the installer extracts the pinned
> MFG-Unlocker data locally from a user-supplied official v1.7.3 archive after
> SHA-256 verification. It never downloads files or accepts third-party
> licenses on your behalf. The Windows x64 build is experimental/manual; see
> [WINDOWS.md](WINDOWS.md).

## 1. Requirements

- Linux x86_64, preferably CachyOS or Arch Linux; Wayland sessions and
  Steam/Proton setups are the documented focus. Other systems may run the
  installer but compatibility is not promised.
- Python 3.10 or newer (standard library only), Bash and Git (Git is needed for
  source operations, not at install time).
- An existing OptiScaler installation whose root contains `OptiScaler.ini`, and
  a compatible unmodified `libxess_fg.dll` (XeFG 1.3.1.78 or 1.3.4.95) in that root or
  in its `OptiScaler/` subfolder. Obtain both from official OptiScaler/game
  sources.
- A local payload directory or ZIP with `manifest.json` validated by
  [`packaging/manifest.schema.json`](../../packaging/manifest.schema.json). For
  local program preparation, the official
  `MFGUnlocker-v1.7.3.zip` (or the `MFGUnlocker.dll` extracted from it) is
  optional but required when the payload manifest marks entries with
  `source: "mfg_unlocker"`.
- The RX 6950 XT / RDNA 2 profile is the reference hardware. On other GPUs the
  installer prints a clear notice; it never edits `OptiScaler.ini` or fixes a
  profile. On listed RX 6000 cards under Wine/Proton, the runtime selects
  experimental Hybrid7 automatically when the eligibility checks pass. See
  [experimental eligibility](COMPATIBILITY.md) for the ID list and fallback rules.

## 2. Obtain components from official sources

1. Clone or download this public repository (source edition) and run the
   commands below from its root.
2. Download the payload ZIP from the release (`XeFG-RDNA2-Linux-0.2.0-rdna2-payload-<BUILD_ID>.zip`) or prepare a local payload from a locally authorized build. You can validate the manifest and installer behavior with synthetic fixtures using the test suite.
3. If the payload manifest uses `mfg_unlocker` entries, download the official
   MFG-Unlocker v1.7.3 release ZIP from
   `https://github.com/dashdogy/MFG-Unlocker/releases/tag/v1.7.3`. The installer
   verifies the pinned ZIP/DLL SHA-256 and extracts the pinned program set
   locally with `tools/prepare_local_deps.py`.
4. Do not copy a private release or a private repository path into a public
   configuration. The public flow does not require GitHub authentication.

### Manual local program preparation (optional standalone command)

```bash
python3 tools/prepare_local_deps.py \
  --mfg-unlocker /path/to/MFGUnlocker-v1.7.3.zip \
  --output /tmp/xefg-local-deps/xefg_mfg_programs
```

This verifies the official release and writes the 54 DXIL programs, 83 Vulkan
models, 3 input-copy SPIR-V modules, pinned manifests, notices, and fatbin in
`/tmp/xefg-local-deps/xefg_mfg_programs`. It performs no network access and
refuses a corrupt or different file.

## 3. Diagnose first

```bash
./install.sh --version
./install.sh --doctor
./install.sh --doctor --report ~/xefg-doctor.txt
./install.sh --doctor --json
./install.sh --detect          # alias de --doctor
./install.sh --status --optiscaler-dir "/path/to/OptiScaler" --json
./install.sh --list-profiles
```

`--detect` and `--diagnose` são aliases somente leitura de `--doctor`.
`--export-report FILE` é equivalente a `--report FILE`. `--json` produz saída
estruturada sanitizada em `--doctor`, `--status`, `--list-profiles` e
`--verify`. `--status` não altera a instalação e retorna código 1 apenas
quando o estado gerenciado está degradado ou há journal pendente.

`--doctor` is read-only. It reports Linux distribution, GPU detection (reference
`1002:73a5` notice without personal identifiers), optional Vulkan/RADV summary
(device/driver names only, no UUIDs), Wayland session hints, known
Steam/Flatpak/Proton locations, additional Steam Linux Runtime libraries,
detected Proton prefix count, Heroic/Lutris/Faugus locations, OptiScaler
candidates found in bounded known roots, tool availability, and payload
validity. Paths are displayed with `~` for the home directory. It does not scan the whole home tree,
does not read game saves, and does not emit serial numbers or UUIDs.

The development installer checks the running kernel, installed Arch packages, XDG data and configuration roots, and additional Steam libraries listed in `steamapps/libraryfolders.vdf`. Environment hints apply only to the process running the diagnostic. Confirm the actual driver, Wine backend and presentation mode in the game session. An explicitly supplied invalid payload returns status 1. Use a new filename for each report. Existing destinations and symbolic links are refused.

`--doctor` also includes a **read-only** `vkd3d_handoff` section (JSON and
text; shown in the GUI diagnosis tab). It validates the optional
`XEFG_VKD3D_BLIT_HANDOFF_*` environment values (unknown modes are reported as
disabled), parses the 48-byte VKS4 headers of `vkd3d-proton.cache(.write)`
when present (build ID compared to the known GE build `0x91320c71a02fcd80`),
lists `.psol`/XeFG/prefix cache files found in the supplied game/prefix paths
and known Steam prefixes, extracts the last OptiScaler profile/mask lines,
and summarizes the tail of the optional handoff CSV log. It never installs
the experimental DLL/patch, never edits Proton/games/caches and reports the
queue topology as runtime-only confirmation. Experimental package artifacts
remain external to the repository.

## 4. Install with one command

Explicit target and local payload:

```bash
./install.sh \
  --optiscaler-dir "/path/to/OptiScaler" \
  --payload-dir "/path/to/local-payload" \
  --install
```

With a ZIP payload and local MFG-Unlocker preparation:

```bash
./install.sh \
  --optiscaler-dir "/path/to/OptiScaler" \
  --payload-archive "/path/to/local-payload.zip" \
  --mfg-unlocker "/path/to/MFGUnlocker-v1.7.3.zip" \
  --offline --install
```

Or place `MFGUnlocker-v1.7.3.zip` in `--deps-dir DIR` and omit `--mfg-unlocker`.
Options summary:

| Option | Purpose |
| --- | --- |
| `--optiscaler-dir PATH` | OptiScaler root containing `OptiScaler.ini`; the only directory written by the installer |
| `--game-dir PATH` | Optional game directory used only for read-only detection/validation; never modified |
| `--payload-dir DIR` | Local payload directory with `manifest.json` |
| `--payload-archive ZIP` | Local ZIP payload; validated for traversal, absolute paths, symlinks and size before safe extraction |
| `--deps-dir DIR` | Local dependencies directory (for `source: "deps"` entries and/or MFG-Unlocker ZIP/DLL) |
| `--mfg-unlocker PATH` | Official MFG-Unlocker v1.7.3 ZIP or `MFGUnlocker.dll` for local program preparation |
| `--offline` | Declares offline operation (the installer never performs network access) |
| `--non-interactive` | Do not prompt; requires explicit action and target options |
| `--yes` | Confirms an explicitly requested operation in non-interactive contexts if prompted by wrappers |
| `--report FILE` | Writes a sanitized diagnostic/operation report |
| `--dry-run` | Validates and prints the planned actions without writing anything |
| `--help`, `--version` | Usage or version |

Running `./install.sh` without arguments starts an oriented interactive flow:
it lists OptiScaler candidates, lets you choose one, shows the installation
state, and only performs an operation after explicit confirmation. In a
non-interactive session it prints guidance and makes no changes.

### Supported operations

```bash
./install.sh --doctor
./install.sh --dry-run --optiscaler-dir "/path/to/OptiScaler" --payload-dir "/path/to/payload"
./install.sh --optiscaler-dir "/path/to/OptiScaler" --payload-dir "/path/to/payload" --install
./install.sh --optiscaler-dir "/path/to/OptiScaler" --verify
python3 tools/verify_install.py --optiscaler-dir "/path/to/OptiScaler" --report ~/xefg-verify.json
./install.sh --optiscaler-dir "/path/to/OptiScaler" --payload-dir "/path/to/new-payload" --update
./install.sh --optiscaler-dir "/path/to/OptiScaler" --rollback
./install.sh --optiscaler-dir "/path/to/OptiScaler" --uninstall
```

## 5. What is installed and what is preserved

The installer writes only these managed paths inside the selected OptiScaler
root:

```text
custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.dll
custom/XeMFG XMX/dlssg/xefg_mfg_programs/...
custom/XeMFG XMX/dlssg/LICENSE
custom/XeMFG XMX/dlssg/LICENSE-MFG-Unlocker.txt
custom/XeMFG XMX/dlssg/LICENSE-MinHook.txt
custom/XeMFG XMX/dlssg/NOTICE.md
plugins/dlssg_to_xefg_loader.asi
```

Installer state, manifests, staging and backups live in
`<OptiScaler>/.xefg-rdna2/`. `OptiScaler.ini`, `libxess_fg.dll`, other providers
under `custom/`, other plugins under `plugins/`, user configuration files, logs
and game/prefix files are never modified. Existing unmanaged files at a managed
destination path cause a refusal before any write (no silent overwrite); another
DLL provider in `custom/XeMFG XMX/dlssg` is also refused because the runtime
expects a single provider DLL there.

Safety properties implemented and covered by tests:

- full pre-validation of payload manifest, extension allowlist, hashes, sizes,
  PE32+ x64 headers, compiled build ID in the DLL, `build_id.txt` consistency and
  external `libxess_fg.dll` compatibility before writing;
- safe ZIP validation/extraction rejecting absolute/traversal paths, backslashes,
  duplicate names, symlinks, devices, encrypted entries and oversized content;
- target permission and free-space checks before creating staging/state;
- non-blocking Linux directory lock on the selected root, independent of TMPDIR;
- journaled install, update, rollback and uninstall with preflight, staging and
  backups. Interrupted operations are retried on the next mutating command.
  Recovery stops if it detects unrelated edits or damaged backups;
- symlink rejection in destination components and payload paths;
- local state manifest with SHA-256/size of every managed file.

## 6. Game configuration after installation

The installer does not edit `OptiScaler.ini` and does not launch games. Follow
the OptiScaler/custom-provider layout already supported by your installation and
select **XeMFG XMX** as the DLSSG replacement/provider in OptiScaler's menu,
save settings, and restart the game. Select **WMMA** as the network path. The
RX 6950 XT retains automatic Hybrid7; the other listed RX 6000 cards also
select experimental Hybrid7 automatically under Wine/Proton when identity,
SM 6.6 and the seven Wave32 shaders validate. No environment variable is
required. For a Stock comparison, disable the RDNA 2 Hybrid7 option in the
menu/INI, set `XEFG_RDNA2_PROFILE=stock`, or set `XEFG_RDNA2_DOT4=0` in the
game's launch environment only. `XEFG_RDNA2_PROFILE=hybrid7-experimental`
remains accepted as an explicit override; remove it to return to automatic UI
control. Missing requirements fall back to Stock with `fallback_reason` in
`wmma_rdna2_profile`.

## 7. Verification, update, rollback, uninstall

- `--verify` checks every managed file's size/SHA-256, state integrity, and the
  presence/version of `libxess_fg.dll`. It does not repair or write.
- `--update` requires an existing managed state, refuses if any managed file was
  modified manually or if a new destination path is occupied by an unmanaged
  file, backs up previous files that change, replaces individual files atomically, and keeps user
  files. Updating to the same payload/version is an idempotent no-op.
- `--rollback` restores the previous snapshot created by the last
  install/update. After a first install, if there is no earlier managed state,
  rollback restores the "no managed files" configuration by removing only
  managed files and state. It refuses if current managed files were modified.
- `--uninstall` removes only files listed in the installer state and empty
  directories left by them, then removes `.xefg-rdna2/` if empty; unrelated files such as
  logs or user configs remain.

Exit codes: `0` success, `1` validation/operation error, `2` CLI usage error.
For a detailed operation table, see [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## 8. Manual alternative and local build

If you prefer not to use the installer, copy a locally authorized payload tree
into the OptiScaler root preserving the exact layout shown in section 5 and keep
a copy/hashes of any files you replace (or use the installer's `--dry-run` first
to inspect the plan). Do not overwrite another provider DLL or `OptiScaler.ini`.

Building the provider DLL/ASI from this source is documented in
[BUILD.md](BUILD.md). The public source tree requires the 91 excluded external
inputs only for the extended/full suite and Windows build preparation; the
cross-build requires `clang-cl`, `lld-link`, `llvm-ml`, an MSVC CRT/Windows SDK
tree (for example from xwin obtained under Microsoft's terms) and
Vulkan-Headers v1.4.363. In this audit that toolchain tree was absent, so a clean
cross-build remains `NÃO VERIFICADO`; do not record a build as verified until
all required tools and license terms are satisfied by the user.

## 9. Compatibility and reporting

Read [COMPATIBILITY.md](COMPATIBILITY.md) before reporting issues. When asking
for help, include only the installer output (you may generate a sanitized
`--report`), the runtime log name/lines without tokens or personal paths, your
distribution/GPU model and driver/Proton version. Never publish full logs,
account names, game saves, serial numbers, UUIDs, tokens or capture images
containing personal information.

### Adopting a manual installation

Use `--install --adopt-existing` only to transfer matching files to installer
management. Preview with `--dry-run`. Existing paths in the incoming manifest
must match its size and SHA-256. A mismatch aborts installation. Files outside
the manifest remain unmanaged. Uninstall removes adopted files too.
