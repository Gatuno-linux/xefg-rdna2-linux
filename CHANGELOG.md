# Changelog — XeFG RDNA 2 Linux/Proton

## 0.2.0-rdna2 · local candidate

- Enable experimental Hybrid7 automatically for selected discrete Navi 21–24 RX 6000 IDs under Wine/Proton when runtime eligibility checks pass; keep Stock opt-out/fallback and accept `hybrid7-experimental` as an explicit override alias.
- Keep WMMA active in Stock when `XEFG_RDNA2_DOT4=0` and report actual Wave32/Wave64 replacement dispatches in `used_dot4`.
- Preserve RX 6950 XT Auto, INI, live toggle and explicit Stock. Keep the fixed seven-layer Wave32 mask.
- Update launcher, menu, installer diagnostics, versioned packages and policy tests.
- Review the bilingual README and docs, add the step-by-step experimental Windows x64 guide (`docs/rdna2/WINDOWS.md`) with PowerShell commands, native-Windows GPU behavior, log checks and rollback, and publish `v0.2.0-rdna2` with verified release assets.
- Hardware validation on additional adapters remains pending.


## 2026-12-16 — Distribution architecture, installer and redistribution audit (0.1.0-rdna2)

- Added a sanitized public distribution audit (`docs/rdna2/DISTRIBUTION-AUDIT.md`),
  component dependency register (`docs/rdna2/DEPENDENCIES.md`,
  `packaging/components.json`, `packaging/manifest.schema.json`), chosen hybrid
  strategy (`docs/rdna2/DISTRIBUTION.md`), installation/troubleshooting/
  compatibility guides and bilingual README updates.
- Added `install.sh`, `tools/install.py`, `tools/verify_install.py` and
  `tools/prepare_local_deps.py`: Brazilian Portuguese CLI, read-only doctor,
  dry-run, transactional install/update/rollback/uninstall, per-installation
  lock, symlink/path safety, safe ZIP validation, local state manifest and
  recovery of interrupted operations. The installer performs no downloads and
  never accepts third-party licenses.
- Added `tools/build_distribution.py` and `tools/check_distribution.py` plus a
  distribution test suite covering isolated installation, update preservation,
  rollback by hashes, uninstall preservation, offline operation, invalid
  manifests/archives, corruption, conflicts, permissions, space, locks,
  interrupted recovery and privacy/metadata checks.
- Extended active CI (`.github/workflows/linux.yml`) with packaging/privacy,
  syntax, ShellCheck and distribution tests while keeping `contents: read`.
  Added an inactive release-workflow template under `docs/ci-disabled/` until
  publication is explicitly authorized.
- Preserved RC11 functional code, Stock and Hybrid7 paths, menu behavior and all
  original credits/notices. Components classified category E (provider DLL embedding the
  Intel-derived witness table and the DXIL/Vulkan model program sets) remain
  excluded from the proposed public distribution; local preparation from the
  official MFG-Unlocker v1.7.3 release was verified without private repositories.
- Validation summary for this entry is recorded in the task evidence directory;
  no game, Proton prefix, driver, real game installation or private release was
  modified, and no push, PR or release was created.
