#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Static checks for the public distribution tree, metadata, notices and privacy.

This complements tools/check_source_tree.py and tools/audit-linux.sh.  It uses
the Git index when available and also scans tracked text files for personal
paths, private repository names and common credential patterns.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REQUIRED_FILES = [
    "README.md",
    "NOTICE.md",
    "LICENSE",
    "AGENTS.md",
    "install.sh",
    "packaging/components.json",
    "packaging/manifest.schema.json",
    "packaging/README.md",
    "tools/install.py",
    "tools/verify_install.py",
    "tools/prepare_local_deps.py",
    "tools/build_distribution.py",
    "tools/check_distribution.py",
    "docs/rdna2/DISTRIBUTION.md",
    "docs/rdna2/DISTRIBUTION-AUDIT.md",
    "docs/rdna2/DEPENDENCIES.md",
    "docs/rdna2/INSTALLATION.md",
    "docs/rdna2/TROUBLESHOOTING.md",
    "docs/rdna2/COMPATIBILITY.md",
    "docs/ci-disabled/release-distribution.yml",
    "tests/distribution",
]
REQUIRED_COMPONENT_FIELDS = [
    "id", "name", "function", "origin", "version", "sha256", "generation",
    "license", "notices", "build_required", "runtime_required", "rdna2_required",
    "local_generation", "substitution", "redistribution_conditions", "evidence",
    "decision", "category",
]
REQUIRED_COMPONENT_IDS = {
    "project-source", "installer-distribution-tools", "provider-dll", "loader-asi",
    "runtime-layout-generated", "halfinputs-header", "xefgflowup-header",
    "xefgsplatpadded-header", "glslang-windows-exe", "mfg-dxil-programs",
    "mfg-vulkan-programs", "mfg-input-copy-spirv", "mfg-cuda-fatbin", "wmma-dxbc",
    "vulkan-coopmat", "vulkan-flowup-spv", "splat-replacements",
    "vulkan-model-metadata", "runtime-licenses-notices", "external-optiscaler",
    "external-libxess-fg", "external-mfg-unlocker", "build-toolchain-windows",
    "build-toolchain-shader",
}
FORBIDDEN_EXTENSIONS = {
    "dll", "asi", "exe", "spv", "dxil", "dxbc", "fatbin", "dylib", "so", "lib", "sys",
    "obj", "o", "a", "pdb", "ptx", "onnx", "safetensors", "zip", "7z", "rar", "tar", "gz",
    "tgz", "bz2", "xz", "zst", "whl", "msi", "iso", "img", "apk", "deb", "rpm", "nupkg",
    "jar", "log", "key", "pem", "pfx", "p12", "dmp", "bin",
}
ALLOWED_BINARY_FIXTURE_SUFFIX = set()  # no committed binary fixtures
PERSONAL_PATTERNS = [
    ("absolute Linux home path", re.compile(r"/home/(?!user\b|username\b|<user>|example\b|FICTICIO\b)[a-zA-Z0-9._-]+(?:/|\b)")),
    ("Windows user profile path", re.compile(r"[A-Za-z]:\\Users\\(?!user\b|username\b|<user>|Public\b)[a-zA-Z0-9._-]+", re.I)),
    ("GitHub classic token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("GitHub fine-grained token", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Slack token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
]


def active_personal_patterns() -> list[tuple[str, re.Pattern[str]]]:
    patterns = list(PERSONAL_PATTERNS)
    extra = os.environ.get("XEFG_EXTRA_FORBIDDEN_PATTERNS", "")
    for token in (item.strip() for item in extra.replace("\n", ",").split(",")):
        if token:
            patterns.append(("custom forbidden pattern", re.compile(re.escape(token), re.I)))
    return patterns


class CheckError(Exception):
    pass


def tracked_files(repo: Path) -> list[str]:
    result = subprocess.run(["git", "ls-files", "-z"], cwd=repo, capture_output=True)
    if result.returncode != 0:
        raise CheckError("not a Git repository or git ls-files failed")
    return [item.decode("utf-8") for item in result.stdout.split(b"\0") if item]


def check_tracked_hygiene(repo: Path, files: list[str]) -> int:
    errors = []
    for rel in files:
        p = Path(rel)
        suffix = p.suffix.lower().lstrip(".")
        if suffix in FORBIDDEN_EXTENSIONS:
            errors.append(f"forbidden tracked file extension: {rel}")
        if rel in ("src/MfgPort/HalfInputs.h", "src/MfgPort/XeFGFlowUp.h",
                   "src/MfgPort/XeFGSplatPadded.h", "src/MfgPort/RuntimeLayout.generated.h",
                   "third_party/glslang/glslang.exe") or rel.startswith("third_party/xefg_mfg_programs/vulkan/") \
                and rel.endswith(".spv"):
            errors.append(f"excluded external input is tracked: {rel}")
        if rel.startswith("third_party/xefg_mfg_programs/vulkan/") and suffix == "tsv":
            # programs.tsv is the public metadata manifest; no binary external files.
            if rel != "third_party/xefg_mfg_programs/vulkan/programs.tsv":
                errors.append(f"unexpected tracked manifest data: {rel}")
        path = repo / rel
        if path.is_symlink():
            errors.append(f"tracked symlink not allowed: {rel}")
            continue
        if not path.is_file() or path.stat().st_size > 2_000_000:
            continue
        try:
            data = path.read_bytes()
        except OSError as exc:
            errors.append(f"cannot read {rel}: {exc}")
            continue
        if b"\0" in data and suffix not in ("png", "jpg", "jpeg", "gif", "ico"):
            # Text sources and metadata must not contain NUL bytes.
            if suffix in ("md", "txt", "py", "sh", "json", "yml", "yaml", "cpp", "h",
                          "hlsl", "hlsli", "comp", "ps1", "bat", "vcxproj", "sln", "asm"):
                errors.append(f"text file contains NUL: {rel}")
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for label, pattern in active_personal_patterns():
            match = pattern.search(text)
            if match:
                errors.append(f"{label} found in {rel}: {match.group(0)[:60]!r}")
    if errors:
        raise CheckError("\n".join(errors))
    return len(files)


def check_components(repo: Path) -> dict:
    path = repo / "packaging/components.json"
    if not path.is_file():
        raise CheckError("packaging/components.json is missing")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != 1:
        raise CheckError("components.json schema must be 1")
    definitions = data.get("category_definitions", {})
    if set(definitions) != {"A", "B", "C", "D", "E"}:
        raise CheckError("category_definitions must define A-E")
    components = data.get("components")
    if not isinstance(components, list) or not components:
        raise CheckError("components list is missing")
    seen = set()
    for item in components:
        if not isinstance(item, dict):
            raise CheckError("component entry is not an object")
        missing = [field for field in REQUIRED_COMPONENT_FIELDS if field not in item]
        if missing:
            raise CheckError(f"component {item.get('id')} missing fields: {missing}")
        cid = item["id"]
        if not isinstance(cid, str) or not re.fullmatch(r"[a-z0-9-]+", cid):
            raise CheckError(f"invalid component id: {cid!r}")
        if cid in seen:
            raise CheckError(f"duplicate component id: {cid}")
        seen.add(cid)
        if item["category"] not in definitions:
            raise CheckError(f"component {cid} has invalid category {item['category']!r}")
        for boolean in ("build_required", "runtime_required", "rdna2_required", "local_generation"):
            if not isinstance(item[boolean], bool):
                raise CheckError(f"component {cid} field {boolean} must be boolean")
    missing_ids = sorted(REQUIRED_COMPONENT_IDS - seen)
    if missing_ids:
        raise CheckError(f"components.json lacks required entries: {missing_ids}")
    by_id = {item["id"]: item for item in components}
    for required_blocking in ("runtime-layout-generated", "mfg-dxil-programs",
                              "mfg-vulkan-programs"):
        if by_id[required_blocking]["category"] != "E":
            raise CheckError(f"{required_blocking} must remain category E under this audit")
    if by_id["runtime-layout-generated"]["build_required"]:
        raise CheckError("runtime-layout-generated must not be build_required after numeric RVA migration")
    if by_id["provider-dll"]["category"] != "A":
        raise CheckError("provider-dll should be category A once RuntimeLayout.generated.h is removed")
    rules = data.get("runtime_rules")
    if not isinstance(rules, list) or not rules:
        raise CheckError("runtime_rules missing")
    for rule in rules:
        if not isinstance(rule, dict) or not all(k in rule for k in ("match", "component", "role", "category")):
            raise CheckError("malformed runtime rule")
        re.compile(rule["match"])
        if rule["component"] not in by_id:
            raise CheckError(f"runtime rule references unknown component {rule['component']}")
        if rule["category"] not in definitions:
            raise CheckError("runtime rule has invalid category")
    return data


def check_schema(repo: Path) -> dict:
    path = repo / "packaging/manifest.schema.json"
    if not path.is_file():
        raise CheckError("packaging/manifest.schema.json is missing")
    data = json.loads(path.read_text(encoding="utf-8"))
    if "2020-12" not in data.get("$schema", ""):
        raise CheckError("manifest.schema.json must use JSON Schema draft 2020-12")
    required = set(data.get("required", []))
    if not {"schema", "name", "version", "build_id", "files", "external_requirements"} <= required:
        raise CheckError("manifest.schema.json lacks required top-level properties")
    return data


def check_external_manifest(repo: Path) -> dict:
    path = repo / "external-sha256.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    expected = {"third_party/glslang/glslang.exe"}
    expected.update(f"src/MfgPort/{name}.h" for name in
                    ("HalfInputs", "XeFGFlowUp", "XeFGSplatPadded"))
    for key in [*range(7400, 7483), "input_copy_0", "input_copy_1", "input_copy_2"]:
        expected.add(f"third_party/xefg_mfg_programs/vulkan/{key}.spv")
    if set(data) != expected or len(data) != 90:
        raise CheckError("external-sha256.json must have the 90 pinned external inputs")
    if not all(re.fullmatch(r"[a-f0-9]{64}", value) for value in data.values()):
        raise CheckError("external-sha256.json contains an invalid hash")
    return data


def check_required_files(repo: Path) -> None:
    missing = [rel for rel in REQUIRED_FILES if not (repo / rel).exists()]
    if missing:
        raise CheckError("required public distribution files are missing: " + ", ".join(missing))
    install = repo / "install.sh"
    if not install.is_file() or not install.read_text(encoding="utf-8").startswith("#!/usr/bin/env bash"):
        raise CheckError("install.sh must be a Bash entrypoint")
    if not (install.stat().st_mode & 0o111):
        raise CheckError("install.sh must be executable")


def main() -> int:
    try:
        repo = REPO
        files = tracked_files(repo)
        count = check_tracked_hygiene(repo, files)
        check_components(repo)
        check_schema(repo)
        check_external_manifest(repo)
        check_required_files(repo)
    except (CheckError, json.JSONDecodeError, OSError, re.error) as exc:
        print(f"FAIL distribution checks: {exc}", file=sys.stderr)
        return 1
    print(f"PASS distribution checks: {count} tracked files scanned, no personal paths or credentials, "
          "packaging metadata and required public files present")
    return 0


if __name__ == "__main__":
    sys.exit(main())
