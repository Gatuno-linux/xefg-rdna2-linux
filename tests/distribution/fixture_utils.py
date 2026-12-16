# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable fixtures for the distribution/installer test suite.

No binary from any real release is committed.  Synthetic PE32+ containers are
built in memory with the minimal headers needed by the installer validators.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import struct
import subprocess
import sys
import warnings
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
INSTALLER = REPO / "install.sh"
VERIFIER = REPO / "tools/verify_install.py"
DEFAULT_BUILD_ID = "0123456789ab"
DEFAULT_VERSION = "0.1.0-rdna2"

PROVIDER_REL = "custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.dll"
LOADER_REL = "plugins/dlssg_to_xefg_loader.asi"
BUILD_ID_REL = "custom/XeMFG XMX/dlssg/xefg_mfg_programs/build_id.txt"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def make_pe(embedded_id: str | None = None, version_text: str | None = None) -> bytes:
    """Small PE32+ x86-64 container with DOS/COFF/optional headers and markers."""
    data = bytearray(512)
    data[0:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", data, 0x84, 0x8664, 1, 0, 0, 0, 0xF0, 0x2022)
    optional = 0x98
    struct.pack_into("<H", data, optional, 0x20B)
    if embedded_id is not None:
        data.extend(b"\n" + embedded_id.encode("ascii") + b"\0")
    if version_text is not None:
        stamp, size = {
            "1.3.1.78": (0x69CB0F4D, 0x15ED000),
            "1.3.4.95": (0x6A95ED0F, 0x15D7000),
        }.get(version_text, (0, 0))
        struct.pack_into("<I", data, 0x88, stamp)
        struct.pack_into("<I", data, optional + 56, size)
        # Keep UTF-16LE alignment and make the marker searchable near EOF.
        data.extend(b"\0\0" + version_text.encode("utf-16le") + b"\0\0")
    return bytes(data)


def make_optiscaler(root: Path, *, with_ini: bool = True, with_libxess: bool = True,
                    libxess_version: str | None = "1.3.1.78",
                    libxess_bytes: bytes | None = None,
                    libxess_in_subdir: bool = False) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    if with_ini:
        (root / "OptiScaler.ini").write_text(
            "[Plugins]\nLoadAsiPlugins=true\n\n[Plugin.XeMFG XMX]\nVulkanHooks=true\n",
            encoding="utf-8")
    if with_libxess:
        data = libxess_bytes if libxess_bytes is not None else make_pe(version_text=libxess_version)
        target = (root / "OptiScaler" / "libxess_fg.dll") if libxess_in_subdir else (root / "libxess_fg.dll")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return root


def default_payload_files(build_id: str = DEFAULT_BUILD_ID) -> dict[str, bytes]:
    return {
        PROVIDER_REL: make_pe(embedded_id=build_id),
        LOADER_REL: make_pe(),
        BUILD_ID_REL: build_id.encode("ascii"),
        "custom/XeMFG XMX/dlssg/xefg_mfg_programs/programs.tsv": b"34510306390392534204181\t" + b"0" * 64 + b"\n",
        "custom/XeMFG XMX/dlssg/xefg_mfg_programs/7400.spv": b"SPV fixture v1\n",
        "custom/XeMFG XMX/dlssg/LICENSE": b"GPL fixture license\n",
        "custom/XeMFG XMX/dlssg/NOTICE.md": b"fixture notice\n",
    }


def role_for_path(path: str) -> str:
    if path == PROVIDER_REL:
        return "provider_dll"
    if path == LOADER_REL:
        return "loader_asi"
    if path == BUILD_ID_REL:
        return "build_id"
    if path.endswith(".spv"):
        return "program"
    if path.endswith(".tsv"):
        return "program_manifest"
    if path.endswith("LICENSE"):
        return "license"
    if path.endswith("NOTICE.md"):
        return "notice"
    return "asset"


def write_payload(root: Path, files: dict[str, bytes] | None = None, *,
                  version: str = DEFAULT_VERSION, build_id: str = DEFAULT_BUILD_ID,
                  sources: dict[str, str] | None = None,
                  categories: dict[str, str] | None = None,
                  omit_manifest_files: set[str] | None = None,
                  extra_manifest_entries: list[dict] | None = None,
                  write_files: bool = True,
                  manifest_override: dict | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    files = default_payload_files(build_id) if files is None else files
    sources = sources or {}
    categories = categories or {}
    entries = []
    for rel, data in sorted(files.items()):
        if write_files:
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        entries.append({
            "path": rel,
            "size": len(data),
            "sha256": sha256_bytes(data),
            "role": role_for_path(rel),
            "source": sources.get(rel, "payload"),
            "category": categories.get(rel, "A"),
        })
    if omit_manifest_files:
        entries = [entry for entry in entries if entry["path"] not in omit_manifest_files]
    if extra_manifest_entries:
        entries.extend(extra_manifest_entries)
    manifest = {
        "schema": 1,
        "name": "XeFG RDNA 2 fixture",
        "version": version,
        "build_id": build_id,
        "files": entries,
        "external_requirements": [],
    }
    if manifest_override:
        manifest = manifest_override
    (root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return root


def run_cli(*args: str | Path, home: Path, extra_env: dict[str, str] | None = None,
            stdin_data: str | None = None, timeout: int = 90) -> subprocess.CompletedProcess:
    env = {
        "HOME": str(home),
        "PATH": "/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [str(INSTALLER), *[str(arg) for arg in args]],
        cwd=str(home), env=env, input=stdin_data,
        capture_output=True, text=True, timeout=timeout,
    )


def run_verifier(*args: str | Path, home: Path) -> subprocess.CompletedProcess:
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8",
           "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        [sys.executable, "-B", str(VERIFIER), *[str(arg) for arg in args]],
        cwd=str(home), env=env, capture_output=True, text=True, timeout=60,
    )


def snapshot_tree(root: Path) -> dict[str, tuple[str, str]]:
    state = {}
    if not root.exists():
        return state
    for current, dirs, files in os.walk(root, followlinks=False):
        base = Path(current)
        for name in sorted(dirs) + sorted(files):
            path = base / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                state[rel] = ("symlink", os.readlink(path))
            elif path.is_dir():
                state[rel] = ("dir", "")
            elif path.is_file():
                state[rel] = ("file", sha256_file(path))
            else:
                state[rel] = ("other", "")
    return state


def zip_directory(source: Path, archive_path: Path) -> None:
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(source.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(source).as_posix())


def make_special_zip(entries: list[tuple[str, bytes | None, int | None]], archive_path: Path) -> None:
    """Create a ZIP for negative tests; entries are (name, data or None, mode or None)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(archive_path, "w") as archive:
            for name, data, mode in entries:
                info = zipfile.ZipInfo(name)
                if mode is not None:
                    info.external_attr = (mode & 0xFFFF) << 16
                if data is None:
                    info.external_attr |= (stat.S_IFDIR & 0xFFFF) << 16
                    archive.writestr(info, b"")
                else:
                    archive.writestr(info, data)
