#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build reproducible public source/installer candidates or a local runtime payload manifest.

Modes:
  public  - assemble a clean source tarball, Git bundle, installer tarball,
            component/schema copies, candidate manifest, redistribution report
            summary and SHA256SUMS in a new output directory (requires a clean
            Git worktree and tracked files).
  runtime - validate a locally prepared RC11-shaped staging tree against
            packaging/components.json, optionally split MFG-Unlocker-derived
            files into local-preparation sources (--mark-mfg-unlocker), and
            write a private payload directory with manifest.json and SHA256SUMS.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_VERSION = "0.2.0-rdna2"
MANIFEST_NAME = "manifest.json"
MFG_PREP_PATHS = re.compile(
    r"^custom/XeMFG XMX/dlssg/xefg_mfg_programs/"
    r"((programs\.tsv)|([0-9]+\.dxil)|(xefg_cuda_layers\.fatbin)|"
    r"(vulkan/programs\.tsv)|(vulkan/LICENSE)|(vulkan/XEFG-PROGRAMS-NOTICE\.txt)|"
    r"(vulkan/(74[0-9]{2}|input_copy_[0-2])\.spv))$")
PUBLIC_INSTALLER_FILES = [
    "install.sh",
    "README.md",
    "LICENSE",
    "NOTICE.md",
    "external-sha256.json",
    "packaging/components.json",
    "packaging/manifest.schema.json",
    "packaging/README.md",
    "tools/install.py",
    "tools/verify_install.py",
    "tools/prepare_local_deps.py",
    "tools/check_distribution.py",
    "src/vulkan/VulkanInputCopy.h",
    "third_party/xefg_mfg_programs/vulkan/LICENSE",
    "third_party/xefg_mfg_programs/vulkan/SOURCE.txt",
    "third_party/xefg_mfg_programs/vulkan/XEFG-PROGRAMS-NOTICE.txt",
    "third_party/xefg_mfg_programs/vulkan/programs.tsv",
    "docs/rdna2/BUILD.md",
    "docs/rdna2/WINDOWS.md",
    "docs/rdna2/LAUNCHER.md",
    "docs/rdna2/INSTALLATION.md",
    "docs/rdna2/TROUBLESHOOTING.md",
    "docs/rdna2/COMPATIBILITY.md",
    "docs/rdna2/DEPENDENCIES.md",
    "docs/rdna2/DISTRIBUTION.md",
    "docs/rdna2/DISTRIBUTION-AUDIT.md",
]


class BuildError(Exception):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git(repo: Path, *args: str, capture: bool = True) -> bytes:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=capture)
    if result.returncode != 0:
        if capture:
            sys.stderr.write(result.stderr.decode("utf-8", "replace"))
        raise BuildError(f"git {' '.join(args)} failed with exit {result.returncode}")
    return result.stdout if capture else b""


def load_components(repo: Path = REPO) -> dict:
    data = json.loads((repo / "packaging/components.json").read_text(encoding="utf-8"))
    if data.get("schema") != 1 or not isinstance(data.get("components"), list) \
            or not isinstance(data.get("runtime_rules"), list):
        raise BuildError("packaging/components.json has an unsupported structure")
    return data


def match_rule(rel: str, components: dict) -> dict:
    for rule in components["runtime_rules"]:
        if re.fullmatch(rule["match"], rel):
            return rule
    raise BuildError(f"path is not covered by packaging/components.json runtime rules: {rel}")


def components_by_id(components: dict) -> dict:
    return {item["id"]: item for item in components["components"]}


def build_manifest_from_staging(staging: Path, version: str, build_id: str,
                                components: dict, repo: Path = REPO,
                                mark_mfg_unlocker: bool = False) -> dict:
    staging = Path(staging)
    if staging.is_symlink() or not staging.is_dir():
        raise BuildError(f"staging directory not found: {staging}")
    if not re.fullmatch(r"([0-9a-f]{12}|[a-z][a-z0-9_-]{5,31})", build_id):
        raise BuildError("build_id must be 12 lowercase hex characters or a valid lowercase edition id")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", version):
        raise BuildError("invalid distribution version")
    comp_by_id = components_by_id(components)
    files = []
    ignored = []
    for path in sorted(staging.rglob("*")):
        if path.is_dir():
            continue
        rel = path.relative_to(staging).as_posix()
        if rel == "README-VI.md":
            ignored.append(rel)
            continue
        if path.is_symlink() or not path.is_file():
            raise BuildError(f"refusing non-regular or symlink payload entry: {rel}")
        rule = match_rule(rel, components)
        component = comp_by_id.get(rule["component"])
        if component is None:
            raise BuildError(f"runtime rule references unknown component: {rule['component']}")
        if rule["category"] not in ("A", "B", "C", "D", "E"):
            raise BuildError(f"invalid category in rule for {rel}")
        source = "mfg_unlocker" if mark_mfg_unlocker and MFG_PREP_PATHS.fullmatch(rel) else "payload"
        files.append({
            "path": rel,
            "size": path.stat().st_size,
            "sha256": sha256_file(path),
            "role": rule["role"],
            "source": source,
            "category": rule["category"],
        })
    if not files:
        raise BuildError("staging directory contains no managed payload files")
    required_roles = {"provider_dll": "custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.dll",
                      "loader_asi": "plugins/dlssg_to_xefg_loader.asi",
                      "build_id": "custom/XeMFG XMX/dlssg/xefg_mfg_programs/build_id.txt"}
    found = {entry["path"]: entry["role"] for entry in files}
    for role, rel in required_roles.items():
        if found.get(rel) != role:
            raise BuildError(f"staging lacks required {role} at {rel}")
    build_id_path = staging / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/build_id.txt"
    if build_id_path.read_text(encoding="ascii").strip() != build_id:
        raise BuildError("staging build_id.txt does not match requested build_id")
    provider = staging / "custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.dll"
    if build_id.encode("ascii") + b"\0" not in provider.read_bytes():
        raise BuildError("provider DLL does not contain compiled build id")
    external = [
        {"id": item["id"], "category": item["category"], "required": item["required"],
         "filename": item.get("filename", "")}
        for item in components.get("external_requirements", [])
    ]
    manifest = {
        "schema": 1,
        "name": "XeFG RDNA 2 - Linux/Proton",
        "version": version,
        "build_id": build_id,
        "files": files,
        "external_requirements": external,
    }
    return manifest, ignored


def summary_report(manifest: dict, components: dict) -> dict:
    categories = Counter(entry["category"] for entry in manifest["files"])
    payload_categories = Counter(entry["category"] for entry in manifest["files"] if entry["source"] == "payload")
    sources = Counter(entry["source"] for entry in manifest["files"])
    bytes_by_category = Counter()
    blocking = []
    for entry in manifest["files"]:
        bytes_by_category[entry["category"]] += entry["size"]
        if entry["category"] == "E" and entry["source"] == "payload":
            blocking.append(entry["path"])
    return {
        "name": manifest["name"],
        "version": manifest["version"],
        "build_id": manifest["build_id"],
        "file_count": len(manifest["files"]),
        "bytes_by_category": {key: bytes_by_category[key] for key in sorted(bytes_by_category)},
        "files_by_category": {key: categories[key] for key in sorted(categories)},
        "payload_files_by_category": {key: payload_categories[key] for key in sorted(payload_categories)},
        "files_by_source": {key: sources[key] for key in sorted(sources)},
        "publishable": len(blocking) == 0 and payload_categories.get("B", 0) == 0,
        "blocking_category_e_count": len(blocking),
        "blocking_category_e_paths": blocking,
        "categories": components.get("category_definitions", {}),
        "notes": [
            "Category E files must never be published in a payload; source='mfg_unlocker' entries are prepared locally by the user.",
            "Category B requirements are user-supplied dependencies and are not part of the payload.",
            "Category C files are local preparation artifacts; keep them out of a source-only public package.",
        ],
    }


def write_manifest_and_checksums(output: Path, manifest: dict, staging: Path,
                                  copy_payload: bool, report: dict,
                                  omit_non_payload: bool = True) -> None:
    payload_root = output / "payload"
    payload_root.mkdir(parents=True, exist_ok=False)
    checksum_lines = []
    for entry in manifest["files"]:
        if copy_payload and (not omit_non_payload or entry["source"] == "payload"):
            src = staging / entry["path"]
            dest = payload_root / entry["path"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists() or dest.is_symlink():
                raise BuildError(f"duplicate payload path: {entry['path']}")
            with src.open("rb") as reader, dest.open("xb") as writer:
                shutil.copyfileobj(reader, writer, length=1 << 20)
            if sha256_file(dest) != entry["sha256"] or dest.stat().st_size != entry["size"]:
                raise BuildError(f"payload copy verification failed for {entry['path']}")
            checksum_lines.append(f"{entry['sha256']}  payload/{entry['path']}")
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    (payload_root / MANIFEST_NAME).write_bytes(manifest_bytes)
    checksum_lines.append(f"{sha256_bytes(manifest_bytes)}  payload/{MANIFEST_NAME}")
    checksum_lines.sort(key=lambda line: line.split("  ", 1)[1])
    (output / "SHA256SUMS").write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    (output / "redistribution-report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def build_runtime_candidate(staging: Path, output: Path, version: str, build_id: str,
                            mark_mfg: bool, omit_mfg: bool,
                            repo: Path = REPO) -> dict:
    components = load_components(repo)
    manifest, ignored = build_manifest_from_staging(
        staging, version, build_id, components, repo, mark_mfg_unlocker=mark_mfg)
    if omit_mfg and not mark_mfg:
        raise BuildError("--omit-mfg-from-payload requires --mark-mfg-unlocker")
    report = summary_report(manifest, components)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    write_manifest_and_checksums(output, manifest, Path(staging), copy_payload=True,
                                  report=report, omit_non_payload=omit_mfg)
    summary = {
        "mode": "runtime",
        "output": str(output),
        "version": version,
        "build_id": build_id,
        "files": len(manifest["files"]),
        "payload_files": sum(1 for entry in manifest["files"] if entry["source"] == "payload"),
        "mfg_unlocker_files": sum(1 for entry in manifest["files"] if entry["source"] == "mfg_unlocker"),
        "ignored": ignored,
        "redistribution_report": report,
    }
    print(f"OK runtime candidate: {summary['files']} managed files "
          f"({summary['payload_files']} in payload, {summary['mfg_unlocker_files']} from local MFG-Unlocker)"
          f"; category E files={report['files_by_category'].get('E', 0)} (not publishable)")
    return summary


def _gzip_bytes(data: bytes) -> bytes:
    out = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as stream:
        stream.write(data)
    return out.getvalue()


def build_public_candidate(output: Path, version: str, branch: str | None = None,
                           repo: Path = REPO, allow_dirty: bool = False) -> dict:
    status = git(repo, "status", "--porcelain").decode("utf-8", "replace").strip()
    if status and not allow_dirty:
        raise BuildError("Git worktree is not clean; commit changes before building a candidate")
    commit = git(repo, "rev-parse", "HEAD").decode().strip()
    branch = branch or git(repo, "rev-parse", "--abbrev-ref", "HEAD").decode().strip()
    if branch in ("HEAD", ""):
        raise BuildError("cannot build a public candidate from a detached HEAD")
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        raise BuildError("invalid commit id")
    components = load_components(repo)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)

    # 1. Deterministic source tarball from git archive.
    prefix = f"XeFG-RDNA2-Linux-{version}"
    tar_bytes = git(repo, "archive", "--format=tar", f"--prefix={prefix}/", "HEAD")
    (output / f"XeFG-RDNA2-Linux-{version}-source.tar.gz").write_bytes(_gzip_bytes(tar_bytes))

    # 2. Git bundle of the candidate branch.
    bundle_name = f"xefg-rdna2-{version}-{commit[:7]}.bundle"
    bundle_path = output / bundle_name
    git(repo, "bundle", "create", str(bundle_path), branch, capture=False)
    git(repo, "bundle", "verify", str(bundle_path), capture=False)

    # 3. Installer tarball containing only public source/scripts/metadata/docs.
    installer_tar = io.BytesIO()
    listed = git(repo, "ls-tree", "-r", "--name-only", "HEAD").decode().splitlines()
    missing = [path for path in PUBLIC_INSTALLER_FILES if path not in listed]
    if missing:
        raise BuildError("missing public installer files in tracked tree: " + ", ".join(missing))
    with tarfile.open(fileobj=installer_tar, mode="w") as archive:
        for rel in sorted(PUBLIC_INSTALLER_FILES):
            data = git(repo, "show", f"HEAD:{rel}")
            mode = 0o755 if rel in ("install.sh", "tools/install.py", "tools/verify_install.py",
                                    "tools/prepare_local_deps.py", "tools/check_distribution.py") else 0o644
            info = tarfile.TarInfo(f"{prefix}-installer/{rel}")
            info.size = len(data)
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mode = mode
            info.type = tarfile.REGTYPE
            archive.addfile(info, io.BytesIO(data))
    (output / f"XeFG-RDNA2-Linux-installer-{version}.tar.gz").write_bytes(
        _gzip_bytes(installer_tar.getvalue()))

    # 4. Copies of the machine-readable packaging metadata.
    shutil.copyfile(repo / "packaging/components.json", output / "components.json")
    shutil.copyfile(repo / "packaging/manifest.schema.json", output / "manifest.schema.json")

    # 5. Redistribution summary for the source candidate.
    categories = Counter(item["category"] for item in components["components"])
    report = {
        "name": "XeFG RDNA 2 - Linux/Proton",
        "version": version,
        "branch": branch,
        "commit": commit,
        "public_binary_payload": False,
        "component_count_by_category": {key: categories[key] for key in sorted(categories)},
        "blocking_components": [item["id"] for item in components["components"]
                                if item["category"] == "E" and item["runtime_required"]],
        "categories": components.get("category_definitions", {}),
        "chosen_strategy": components.get("distribution_summary", {}).get("chosen_strategy"),
    }
    (output / "redistribution-report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    artifacts = sorted(p for p in output.iterdir() if p.is_file())
    candidate = {
        "name": "XeFG RDNA 2 - Linux/Proton",
        "version": version,
        "branch": branch,
        "commit": commit,
        "generated_at_utc": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "artifacts": [{"name": path.name, "size": path.stat().st_size,
                       "sha256": sha256_file(path)} for path in artifacts],
        "public_binary_payload": False,
    }
    (output / "candidate-manifest.json").write_text(
        json.dumps(candidate, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    checksum_lines = []
    for path in sorted(output.iterdir()):
        if path.is_file() and path.name != "SHA256SUMS":
            checksum_lines.append(f"{sha256_file(path)}  {path.name}")
    (output / "SHA256SUMS").write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    print(f"OK public candidate: {len(artifacts) + 1} files, commit {commit[:12]}, version {version}")
    return candidate


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    public = sub.add_parser("public", help="build a public source/installer candidate")
    public.add_argument("--output", required=True, type=Path)
    public.add_argument("--version", default=DEFAULT_VERSION)
    public.add_argument("--branch")
    public.add_argument("--allow-dirty", action="store_true")
    runtime = sub.add_parser("runtime", help="build a private runtime payload candidate manifest")
    runtime.add_argument("--staging", required=True, type=Path)
    runtime.add_argument("--output", required=True, type=Path)
    runtime.add_argument("--version", default=DEFAULT_VERSION)
    runtime.add_argument("--build-id", required=True)
    runtime.add_argument("--mark-mfg-unlocker", action="store_true")
    runtime.add_argument("--omit-mfg-from-payload", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.mode == "public":
            build_public_candidate(args.output, args.version, args.branch,
                                   allow_dirty=args.allow_dirty)
        else:
            build_runtime_candidate(args.staging, args.output, args.version, args.build_id,
                                    args.mark_mfg_unlocker, args.omit_mfg_from_payload)
    except (BuildError, OSError, ValueError, KeyError, re.error) as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
