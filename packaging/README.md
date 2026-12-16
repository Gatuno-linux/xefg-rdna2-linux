# Packaging metadata

This directory is part of the public source edition and contains no binary
payload. It documents the component classification and the local payload
manifest format used by `install.sh` / `tools/install.py`.

- `components.json` is the machine-readable component and redistribution
  register for RC11 and this distribution branch. Every family has origin,
  version, hashes where applicable, build/runtime/RDNA 2 need, local generation
  possibility, evidence and an A–E classification.
- `manifest.schema.json` describes the JSON manifest expected inside a local
  payload directory (or ZIP) supplied with `--payload-dir` / `--payload-archive`.
  The installer validates the manifest itself and rejects unknown paths,
  traversal, duplicate files or unexpected roles before writing anything.

## Classification summary

| Class | Meaning | Public package treatment |
| --- | --- | --- |
| A | Redistribution grounded | Source, metadata, notices and identified authorized components |
| B | External user dependency | Not redistributed; user obtains OptiScaler, `libxess_fg.dll` and MFG-Unlocker locally |
| C | Local preparation | Generated or prepared locally from public sources or authorized tools |
| D | Exclusion | Build-only or unnecessary tools, not shipped |
| E | Indeterminate | Never included in the proposed public distribution |

The RC11 provider DLL (`provider-dll`) is classified E because the compiled
image embeds all 82 Intel-derived byte witnesses from
`src/MfgPort/RuntimeLayout.generated.h` and the generated shader tables. The
54 DXIL programs, 83 Vulkan model programs and other Intel-derived data are
also classified E for redistribution. The installer supports local
preparation of the pinned program set from a user-supplied official
MFG-Unlocker v1.7.3 release (`tools/prepare_local_deps.py`) after hash checks;
this does not change their redistribution status.

## Local payload workflow

1. Obtain the public source tree (this repository) and a locally authorized
   payload produced from a build or a future public release.
2. Obtain OptiScaler and a compatible `libxess_fg.dll` from an official source.
3. Optionally download the official `MFGUnlocker-v1.7.3.zip` and pass its path
   with `--mfg-unlocker` or place it in `--deps-dir`; the installer extracts
   only when the payload manifest declares `source: "mfg_unlocker"` entries.
4. Run `./install.sh --doctor`, then `./install.sh --optiscaler-dir PATH
   --payload-dir PAYLOAD --install` (or `--payload-archive ZIP`). All payload
   entries are hash-validated before the first write and operations are
   transactional, with `--verify`, `--update`, `--rollback` and `--uninstall`.

The release workflow template lives in `docs/ci-disabled/release-distribution.yml`
and is intentionally inactive until publication is explicitly authorized.
