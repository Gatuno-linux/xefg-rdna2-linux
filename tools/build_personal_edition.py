#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Assemble or verify the private offline kit for RX 6950 XT Personal Edition 1.0 RC1.

This tool never downloads files, never recompiles or alters PE binaries, and
never copies restricted third-party external MFG programs into the kit.
Instead, it validates the frozen M5 PE pair and the 668 external program hashes
read-only, writing a schema-1 manifest.json where external MFG programs are
referenced as source="deps" for local offline supply via --deps-dir.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

import install  # noqa: E402

KIT_LICENSES = ("LICENSE", "LICENSE-MFG-Unlocker.txt", "LICENSE-MinHook.txt", "NOTICE.md")
SHA_LINE_RE = re.compile(r"^([0-9a-f]{64})  (?:\./)?([^\s].*)$")
EXPECTED_PROGRAMS_COUNT = 668


class PersonalKitError(Exception):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_sha256sums(path: Path) -> list[tuple[str, str]]:
    if path.is_symlink() or not path.is_file():
        raise PersonalKitError(f"SHA256SUMS ausente ou inválido: {path}")
    entries: list[tuple[str, str]] = []
    seen: set[str] = set()
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        m = SHA_LINE_RE.fullmatch(line)
        if not m:
            raise PersonalKitError(f"linha inválida em {path.name}:{lineno}: {raw!r}")
        digest, rel = m.groups()
        rel = install._check_rel_path(rel, f"{path.name}:{lineno}")
        if rel in seen:
            raise PersonalKitError(f"caminho duplicado em {path.name}: {rel}")
        seen.add(rel)
        entries.append((digest, rel))
    if not entries:
        raise PersonalKitError(f"{path.name} está vazio")
    return entries


def verify_directory_sums(root: Path, sums_path: Path, expected_count: int | None = None) -> list[tuple[str, str]]:
    entries = parse_sha256sums(sums_path)
    if expected_count is not None and len(entries) != expected_count:
        raise PersonalKitError(
            f"{sums_path.name} tem {len(entries)} entradas, esperado {expected_count}"
        )
    for digest, rel in entries:
        target = install._safe_file_from_root(root, rel, f"entrada de {sums_path.name}")
        actual = sha256_file(target)
        if actual != digest:
            raise PersonalKitError(f"SHA-256 divergente para {rel}: esperado {digest}, obtido {actual}")
    return entries


def _readme_edition(edition_version: str, build_id: str, source_commit: str,
                    source_branch: str, programs_count: int, programs_sha: str) -> str:
    return f"""# XeFG RDNA 2 Linux — RX 6950 XT Personal Edition {edition_version} (Kit Privado)

Este kit reúne os binários PE32+ x86-64 da edição pessoal (`{build_id}`),
o marcador, os termos de licença, o inventário de dependências externas (`mfg_programs.sha256`),
um manifesto versionado (`manifest.json`, schema 1) e os checksums (`SHA256SUMS`).

> **Importante:** este kit **não é autossuficiente** e não redistribui programas externos
> restritos (`xefg_mfg_programs/*`) nem `libxess_fg.dll`. Forneça esses arquivos localmente
> no modo offline. Nenhum download é feito.

## Proveniência
- Edição: `rx6950xt-personal` · versão `{edition_version}`
- PE `build_id`: `{build_id}`
- Branch-fonte: `{source_branch}`
- Commit-fonte: `{source_commit}`
- Programas externos referenciados (`source: "deps"`): `{programs_count}` arquivos
- SHA-256 de `mfg_programs.sha256`: `{programs_sha}`
- Perfis preservados: `Stock` (fallback) e `Hybrid7` (`0x1C238` na fase 1; `0x00000238` na fase 2 em `3×`)

## Recomendação informativa (somente leitura)
- RX 6950 XT (`1002:73a5`), RADV, CachyOS KDE KWin Wayland nativo, `2560×1440@180 Hz`, VRR automático
- `3×` (`[DLSSG] OverrideInterpolationCount = 2`), `[Framerate] FramerateLimit = 179`, `[FrameGen] Overlap = auto`
- Não usar `Overlap=aftercapture` em `3×`
- Captura visual, dumps e instrumentações experimentais permanecem desligados por padrão

## Verificação e instalação offline (somente em destino explícito)
1. Verificar integridade do kit:
   ```bash
   sha256sum -c SHA256SUMS
   ```
2. Simular instalação (sem alterar arquivos):
   ```bash
   xefg-rdna2-rx6950xt-install --offline --dry-run --install \\
     --optiscaler-dir "/caminho/para/OptiScaler" \\
     --payload-dir "/caminho/para/rx6950xt-personal-{edition_version}-kit/payload" \\
     --deps-dir "/caminho/para/xefg_mfg_programs"
   ```
   *(Também aceita `--deps-dir` apontando para a raiz `OptiScaler` que contenha `custom/XeMFG XMX/dlssg/xefg_mfg_programs`.)*
3. Instalar / verificar / atualizar / reverter / remover:
   - Trocar `--dry-run --install` por `--install`, `--verify`, `--update`, `--rollback` ou `--uninstall`.

## Limitações
- `{edition_version}` é candidata local pessoal; não substitui o pacote genérico.
- A embalagem não altera shaders, ABI, pacing ou FPS.
"""


def build_kit(
    edition_dir: Path,
    programs_dir: Path,
    output_dir: Path,
    *,
    expected_build_id: str = install.PERSONAL_EDITION_PE_BUILD_ID,
    expected_commit: str | None = None,
    expected_programs_count: int = EXPECTED_PROGRAMS_COUNT,
    edition_version: str = install.PERSONAL_EDITION_VERSION,
    source_branch: str = "personal/rx6950xt",
) -> dict:
    edition_dir = edition_dir.resolve()
    programs_dir = programs_dir.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        raise PersonalKitError(f"diretório de saída deve estar vazio: {output_dir}")
    if output_dir.is_symlink():
        raise PersonalKitError("diretório de saída não pode ser symlink")

    # 1. Verify frozen edition directory against its SHA256SUMS
    verify_directory_sums(edition_dir, edition_dir / "SHA256SUMS")

    build_id = (edition_dir / "build_id.txt").read_text(encoding="ascii").strip()
    if build_id != expected_build_id:
        raise PersonalKitError(f"build_id divergente: {build_id!r} != {expected_build_id!r}")
    if not install.BUILD_ID_RE.fullmatch(build_id):
        raise PersonalKitError(f"build_id inválido: {build_id!r}")

    source_commit = (edition_dir / "source_commit.txt").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"^[0-9a-f]{40}$", source_commit):
        raise PersonalKitError(f"source_commit inválido: {source_commit!r}")
    if expected_commit and source_commit != expected_commit:
        raise PersonalKitError(f"source_commit divergente: {source_commit} != {expected_commit}")

    dll_src = install._safe_file_from_root(edition_dir, "dlssg_to_xefg_intel_is_better.dll", "DLL M5")
    asi_src = install._safe_file_from_root(edition_dir, "dlssg_to_xefg_loader.asi", "ASI M5")
    install.inspect_pe32plus(dll_src, "DLL do provedor")
    install.inspect_pe32plus(asi_src, "carregador ASI")
    if (build_id.encode("ascii") + b"\0") not in dll_src.read_bytes():
        raise PersonalKitError(f"marcador compilado {build_id!r} ausente na DLL")

    # 2. Verify external programs read-only (never copied into the kit)
    mfg_sums_src = install._safe_file_from_root(edition_dir, "mfg_programs.sha256", "mfg_programs.sha256")
    prog_entries = verify_directory_sums(programs_dir, mfg_sums_src, expected_count=expected_programs_count)
    programs_manifest_sha = sha256_file(mfg_sums_src)

    # 3. Assemble strict install.py payload under output_dir/payload/
    output_dir.mkdir(parents=True, exist_ok=True)
    payload_dir = output_dir / "payload"
    payload_dir.mkdir(parents=True, exist_ok=True)
    managed_payload: list[tuple[Path, str, str, str]] = [
        (dll_src, install.PROVIDER_REL, "provider_dll", "A"),
        (asi_src, install.LOADER_REL, "loader_asi", "A"),
        (edition_dir / "build_id.txt", install.BUILD_ID_REL, "build_id", "A"),
        (edition_dir / "LICENSE", f"{install.PROVIDER_PREFIX}/LICENSE", "license", "A"),
        (edition_dir / "LICENSE-MFG-Unlocker.txt", f"{install.PROVIDER_PREFIX}/LICENSE-MFG-Unlocker.txt", "license", "A"),
        (edition_dir / "LICENSE-MinHook.txt", f"{install.PROVIDER_PREFIX}/LICENSE-MinHook.txt", "license", "A"),
        (edition_dir / "NOTICE.md", f"{install.PROVIDER_PREFIX}/NOTICE.md", "notice", "A"),
    ]

    files_manifest: list[dict] = []
    for src, rel, role, cat in managed_payload:
        dest = payload_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        dest.chmod(0o644)
        files_manifest.append({
            "path": rel,
            "size": dest.stat().st_size,
            "sha256": sha256_file(dest),
            "role": role,
            "source": "payload",
            "category": cat,
        })

    # External MFG programs referenced as source="deps" (not copied into kit)
    for digest, short_rel in sorted(prog_entries, key=lambda x: x[1]):
        src = install._safe_file_from_root(programs_dir, short_rel, "programa externo")
        role = "program_manifest" if short_rel.endswith("programs.tsv") else (
            "vulkan_manifest" if short_rel == "vulkan/programs.tsv" else (
                "license" if short_rel.endswith("LICENSE") else (
                    "notice" if short_rel.endswith("NOTICE.txt") else "program"
                )
            )
        )
        files_manifest.append({
            "path": f"{install.PROGRAMS_PREFIX}{short_rel}",
            "size": src.stat().st_size,
            "sha256": digest,
            "role": role,
            "source": "deps",
            "category": "E",
        })

    files_manifest.sort(key=lambda e: e["path"])
    dll_sha = sha256_file(dll_src)
    asi_sha = sha256_file(asi_src)

    manifest = {
        "schema": 1,
        "name": install.PERSONAL_EDITION_NAME,
        "version": edition_version,
        "build_id": build_id,
        "edition": {
            "id": install.PERSONAL_EDITION_ID,
            "name": install.PERSONAL_EDITION_NAME,
            "version": edition_version,
            "pe_build_id": build_id,
            "channel": "personal-rc",
            "target_gpu": "1002:73a5",
            "reference_profile": "hybrid7",
            "fallback_profile": "stock",
        },
        "provenance": {
            "source_commit": source_commit,
            "source_branch": source_branch,
            "pe_build_id": build_id,
            "runtime_frozen": True,
            "dll_sha256": dll_sha,
            "asi_sha256": asi_sha,
            "programs_manifest_sha256": programs_manifest_sha,
            "programs_count": len(prog_entries),
        },
        "files": files_manifest,
        "external_requirements": [
            {"id": "external-optiscaler", "category": "E", "required": True, "filename": "OptiScaler.ini"},
            {"id": "external-libxess-fg", "category": "E", "required": True, "filename": "libxess_fg.dll"},
            {
                "id": "external-mfg-programs",
                "category": "E",
                "required": True,
                "count": len(prog_entries),
                "sha256_inventory": "mfg_programs.sha256",
                "supply_via": "--deps-dir",
            },
        ],
    }
    install.validate_manifest(manifest)

    (payload_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (output_dir / "build_id.txt").write_text(build_id + "\n", encoding="ascii")
    (output_dir / "source_commit.txt").write_text(source_commit + "\n", encoding="ascii")
    shutil.copyfile(mfg_sums_src, output_dir / "mfg_programs.sha256")
    (output_dir / "mfg_programs.sha256").chmod(0o644)
    for lic in KIT_LICENSES:
        shutil.copyfile(edition_dir / lic, output_dir / lic)
        (output_dir / lic).chmod(0o644)
    (output_dir / "README-EDITION.md").write_text(
        _readme_edition(edition_version, build_id, source_commit, source_branch,
                        len(prog_entries), programs_manifest_sha),
        encoding="utf-8",
    )

    # Validate payload strictly using install.py's own validator
    loaded = install.load_payload_manifest(payload_dir)
    install.validate_payload_tree(payload_dir, loaded)

    # Kit-level SHA256SUMS (relative paths only, excluding SHA256SUMS itself)
    sum_lines = []
    for path in sorted(output_dir.rglob("*")):
        if not path.is_file() or path.name == "SHA256SUMS":
            continue
        rel = path.relative_to(output_dir).as_posix()
        sum_lines.append(f"{sha256_file(path)}  {rel}")
    (output_dir / "SHA256SUMS").write_text("\n".join(sum_lines) + "\n", encoding="utf-8")

    return {
        "kit_dir": str(output_dir),
        "build_id": build_id,
        "source_commit": source_commit,
        "dll_sha256": dll_sha,
        "asi_sha256": asi_sha,
        "payload_files": len(managed_payload),
        "external_deps_files": len(prog_entries),
        "kit_total_files": len(sum_lines) + 1,
    }


def verify_kit(kit_dir: Path, programs_dir: Path | None = None) -> dict:
    kit_dir = kit_dir.resolve()
    verify_directory_sums(kit_dir, kit_dir / "SHA256SUMS")
    payload_dir = kit_dir / "payload"
    manifest = install.load_payload_manifest(payload_dir)
    install.validate_payload_tree(payload_dir, manifest)
    if programs_dir is not None:
        programs_dir = programs_dir.resolve()
        verify_directory_sums(programs_dir, kit_dir / "mfg_programs.sha256")
    return {
        "ok": True,
        "build_id": manifest["build_id"],
        "version": manifest["version"],
        "files_total": len(manifest["files"]),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--edition-dir", type=Path, help="pasta congelada edition-m5 com SHA256SUMS")
    ap.add_argument("--programs-dir", type=Path, help="pasta somente leitura com xefg_mfg_programs")
    ap.add_argument("--output", type=Path, help="diretório novo/vazio para o kit privado")
    ap.add_argument("--expected-build-id", default=install.PERSONAL_EDITION_PE_BUILD_ID)
    ap.add_argument("--expected-commit", default=None)
    ap.add_argument("--source-branch", default="personal/rx6950xt")
    ap.add_argument("--edition-version", default=install.PERSONAL_EDITION_VERSION)
    ap.add_argument("--expected-programs-count", type=int, default=EXPECTED_PROGRAMS_COUNT)
    ap.add_argument("--verify-kit", type=Path, help="apenas verifica um kit já montado")
    args = ap.parse_args(argv)
    try:
        if args.verify_kit:
            res = verify_kit(args.verify_kit, args.programs_dir)
        else:
            if not (args.edition_dir and args.programs_dir and args.output):
                ap.error("--edition-dir, --programs-dir e --output são obrigatórios para montar o kit")
            res = build_kit(
                args.edition_dir,
                args.programs_dir,
                args.output,
                expected_build_id=args.expected_build_id,
                expected_commit=args.expected_commit,
                expected_programs_count=args.expected_programs_count,
                edition_version=args.edition_version,
                source_branch=args.source_branch,
            )
    except (PersonalKitError, install.DistError, OSError, ValueError) as exc:
        print(f"[ERRO] {exc}", file=sys.stderr)
        return 1
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
