# Troubleshooting — installer and dependencies

All installer messages are in Brazilian Portuguese; this guide is in English.
Run `./install.sh --doctor` and `./install.sh --verify --optiscaler-dir PATH`
first. The installer never downloads components or modifies files outside the
selected OptiScaler root.

## Quick reference

| Message / situation | Meaning and action |
| --- | --- |
| `OptiScaler.ini não encontrado em ...` | The selected folder is not the OptiScaler root. Select the folder that contains `OptiScaler.ini` (normally the game folder where OptiScaler was extracted) or pass the correct `--optiscaler-dir`. |
| `OptiScaler.ini vazio` | Your OptiScaler installation is incomplete; re-extract OptiScaler from an official release. The installer will not write there. |
| `libxess_fg.dll não encontrado` | Copy the unmodified compatible `libxess_fg.dll` (XeFG 1.3.1.78 or 1.3.4.95) from an official OptiScaler/game installation to the OptiScaler root (or `OptiScaler/libxess_fg.dll`). Do not copy an unknown or renamed file. |
| `libxess_fg.dll incompatível: versão ...` | The runtime version is outside the compatibility range documented in [COMPATIBILITY.md](COMPATIBILITY.md). Use the official compatible OptiScaler/runtime; the installer does not redistribute it. |
| `payload binário não encontrado` | No payload path was supplied. Download the release payload ZIP or build one locally and pass it with `--payload-dir`/`--payload-archive`; see [INSTALLATION.md](INSTALLATION.md) and [DISTRIBUTION.md](DISTRIBUTION.md). For manual Windows testing see [WINDOWS.md](WINDOWS.md). |
| `manifesto do payload inválido` / `schema não suportado` | The payload `manifest.json` is missing, not JSON, wrong schema, has unsafe paths or missing fields. Rebuild the payload with `tools/build_distribution.py runtime` and inspect it with `python3 -m json.tool`. |
| `SHA-256 divergente para ...` / `tamanho divergente` | A payload or dependency file is corrupt, mixed from another revision, or changed after manifest generation. Do not bypass; regenerate the payload/dependency from a trusted local source. |
| `build_id.txt ... difere do manifesto` or `a DLL não contém o identificador compilado` | The payload mixes files from different builds/revisions. Use a single consistent build; the installer refuses before writing. |
| `arquivo existente não gerenciado no destino` | Another project or manual installation already occupies a managed path. Nothing was overwritten. Back up/remove it manually, or use another OptiScaler root. |
| `outra DLL de provedor encontrada em custom/XeMFG XMX/dlssg` | Keep only one provider DLL in that folder; OptiScaler loads one from it. Move the unrelated DLL away and retry. |
| `link simbólico inesperado` | A destination or payload path contains a symlink. The installer refuses to follow it. Inspect the path and replace the symlink with a regular file/dir before installing. |
| `sem permissão de escrita em ...` | The target or an existing parent directory is not writable by your user. Fix ownership/permissions of that OptiScaler folder (do not use sudo for normal game-folder installs) and retry. |
| `espaço insuficiente em ...` | Free disk space on the filesystem holding the OptiScaler folder (the installer needs payload size plus backup/margin). |
| `outra instalação do XeFG RDNA 2 está em andamento` | Another installer process holds the per-OptiScaler lock. Wait for it to finish; do not delete lock files manually while a process is running. |
| `Instalação interrompida detectada` / journal present | A previous apply was interrupted (crash/power loss). Run any mutating command for the same root (`--install`, `--update` or `--rollback`); it restores the previous state consistently before continuing. `--verify` reports the condition but does not write. |
| `arquivos gerenciados modificados ou ausentes; atualização/desinstalação recusada` | A file recorded by the installer changed size/hash or disappeared. Inspect the listed files; restore them from backup/state or your local payload, then run `--verify`. The installer protects against overwriting manual edits. |
| `snapshot de rollback ausente ou corrompido` | The rollback backup in `.xefg-rdna2/backups` is missing. Restore from your own backup; the installer will not invent a previous state. |
| `instalação existente detectada; use --update` | A managed installation already exists and the new payload differs. Use `--update` (or `--install` with the same version for an idempotent check). |
| `rollback concluído` after first install | For a first install there was no earlier managed state; rollback removed only managed files and left user files intact. |
| GPU notice outside `1002:73a5` | Informational. The installer does not edit `OptiScaler.ini` or fix profiles. On listed RX 6000 cards under Wine/Proton, the runtime selects experimental Hybrid7 automatically when the [eligibility](COMPATIBILITY.md) checks pass. Check the active GPU, WMMA path, shaders and `fallback_reason` in `wmma_rdna2_profile`; disable the menu/INI option or set `XEFG_RDNA2_PROFILE=stock` for Stock. |
| `Payload: não incluído nesta edição de código-fonte` in doctor | Expected when `--payload-dir`, `--payload-archive` or `XEFG_PAYLOAD_DIR` is omitted. Download the release payload ZIP or point the installer to a local payload; see [INSTALLATION.md](INSTALLATION.md). |
| Invalid ZIP error (`nome proibido`, `link simbólico`, `caminho absoluto`, `tamanho`) | The archive failed the safe extraction policy. Do not extract it into the OptiScaler folder manually; rebuild/repackage it from trusted local files. |

## State, logs and reporting

- Installer state: `<OptiScaler>/.xefg-rdna2/state.json`, journal
  `journal.json`, backups `backups/`. Keep this directory while an installation
  is managed; `--uninstall` removes it after removing managed files.
- Runtime log: usually
  `custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.log` next to the
  provider DLL. The installer never deletes or edits it.
- Use `./install.sh --doctor --report /path/to/report.txt` or
  `python3 tools/verify_install.py --optiscaler-dir PATH --report FILE` for a
  sanitized report. Home-directory paths are shortened to `~`; the report does
  not include environment dumps, credentials or hardware UUIDs.
- When opening an issue, include the exit code, sanitized report, distribution
  and GPU/driver/Proton version, and only the relevant log lines. Remove account
  names, full home paths, game paths, tokens, serial numbers, UUIDs, captures
  with personal content and game saves.

## When a full local build fails

The extended tests need the 91 external inputs restored in a separate working
copy (`python3 tools/restore_external.py PATH_TO_UPSTREAM_CLONE`); the cross-build
needs an MSVC CRT/Windows SDK tree and Vulkan-Headers v1.4.363 as described in
[BUILD.md](BUILD.md). If `clang-cl`, `lld-link`, `llvm-ml`, `xwin` or the SDK
tree is missing, the build is not verified: do not treat a skipped build as a
pass. Never auto-accept a third-party license or use an unknown mirror.
