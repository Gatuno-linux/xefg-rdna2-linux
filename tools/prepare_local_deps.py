#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare the external XeFG program set locally from the official MFG-Unlocker release.

The Intel-derived program data and the MFG-Unlocker translations are not
redistributed by this project.  This tool reads a user-supplied, pinned
official MFG-Unlocker v1.7.3 archive (or the MFGUnlocker.dll extracted from it),
verifies its SHA-256, extracts the pinned 54 DXIL programs, the 83 Vulkan models
and the tensor-core fatbin, and checks every output against the hashes already
published by this repository.  It performs no network access and does not
accept any license on the user's behalf.

Usage:
    python3 tools/prepare_local_deps.py --mfg-unlocker MFGUnlocker-v1.7.3.zip --output DIR
    python3 tools/prepare_local_deps.py --mfg-unlocker MFGUnlocker.dll --output DIR
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

EXPECTED_ZIP_SHA256 = "004a22747fd00aa0ea906b5d9a6f2f7ef35578631b7f3849da73cba811cd1222"
EXPECTED_DLL_SHA256 = "ae31d1d40ad47c017e7a61c94b40ee828475ebc544bf4a84711c70b7fa46db7c"
EXPECTED_MANIFEST_SHA256 = "d74bd783d29280ed372653701ce9b0395362e381faace1213206e0bdd9bfc9e5"
EXPECTED_FATBIN_SHA256 = "2ffae52e7878ae7e374ff953b864204f079c3199dc904b2ce7ecf8b37ee130f7"
FATBIN_RESOURCE_ID = 7300
PROGRAM_COUNT = 54
VULKAN_IDS = tuple(str(value) for value in range(7400, 7483))
SPIRV_MAGIC = b"\x03\x02\x23\x07"
MAX_RESOURCE_BYTES = 64 << 20
MAX_ARCHIVE_BYTES = 256 << 20

class PrepareError(Exception):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _pe_sections(data: bytes):
    if len(data) < 0x100 or data[:2] != b"MZ":
        raise PrepareError("not a PE image")
    lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    if lfanew <= 0 or lfanew + 24 > len(data) or data[lfanew:lfanew + 4] != b"PE\0\0":
        raise PrepareError("not a PE image")
    section_count, = struct.unpack_from("<H", data, lfanew + 6)
    optional_size, = struct.unpack_from("<H", data, lfanew + 20)
    optional = lfanew + 24
    if optional + 112 > len(data) or struct.unpack_from("<H", data, optional)[0] != 0x20B:
        raise PrepareError("not a PE32+ image")
    resource_rva, resource_size = struct.unpack_from("<II", data, optional + 112 + 16)
    if not resource_rva or not resource_size or resource_size > MAX_RESOURCE_BYTES:
        raise PrepareError("PE image has no bounded resource directory")
    sections = []
    table = optional + optional_size
    for index in range(section_count):
        at = table + index * 40
        if at + 40 > len(data):
            raise PrepareError("truncated PE section table")
        virtual_size, virtual_address, raw_size, raw_pointer = struct.unpack_from(
            "<IIII", data, at + 8)
        sections.append((virtual_address, max(virtual_size, raw_size),
                         raw_pointer, raw_size))
    return data, resource_rva, sections


def _rva_to_offset(sections, rva: int) -> int:
    for virtual_address, span, raw_pointer, raw_size in sections:
        if virtual_address <= rva < virtual_address + span:
            offset = rva - virtual_address
            if offset >= raw_size:
                break
            return raw_pointer + offset
    raise PrepareError(f"RVA 0x{rva:x} is not backed by a PE section")


def pe_rcdata_resources(image: bytes) -> dict[int, bytes]:
    """Return {resource id: bytes} for RT_RCDATA (type 10) entries of a PE32+ image."""
    data, resource_rva, sections = _pe_sections(image)
    root = _rva_to_offset(sections, resource_rva)

    def entries(offset: int):
        if offset + 16 > len(data):
            raise PrepareError("truncated resource directory")
        named, ids = struct.unpack_from("<HH", data, offset + 12)
        count = named + ids
        if count > 65535:
            raise PrepareError("implausible resource directory")
        for index in range(count):
            at = offset + 16 + index * 8
            if at + 8 > len(data):
                raise PrepareError("truncated resource directory entry")
            name, target = struct.unpack_from("<II", data, at)
            yield name, target

    result: dict[int, bytes] = {}
    try:
        type_entries = list(entries(root))
    except (struct.error, OSError) as exc:
        raise PrepareError(f"cannot read PE resource directory: {exc}") from exc
    for type_name, type_target in type_entries:
        if type_name != 10 or not (type_target & 0x80000000):
            continue
        type_dir = root + (type_target & 0x7FFFFFFF)
        for resource_id, id_target in entries(type_dir):
            if resource_id & 0x80000000 or not (id_target & 0x80000000):
                continue
            lang_dir = root + (id_target & 0x7FFFFFFF)
            for _, lang_target in entries(lang_dir):
                if lang_target & 0x80000000:
                    continue
                data_entry = root + lang_target
                if data_entry + 16 > len(data):
                    raise PrepareError("truncated resource data entry")
                data_rva, size, _, _ = struct.unpack_from("<IIII", data, data_entry)
                if size > MAX_RESOURCE_BYTES:
                    raise PrepareError(f"resource {resource_id} is too large")
                file_offset = _rva_to_offset(sections, data_rva)
                if file_offset + size > len(data):
                    raise PrepareError(f"resource {resource_id} runs past the image")
                result[resource_id] = data[file_offset:file_offset + size]
    return result


def load_mfg_unlocker_dll(path: Path) -> bytes:
    """Read MFGUnlocker.dll from a pinned v1.7.3 ZIP or accept the pinned DLL itself."""
    path = Path(path)
    if not path.is_file():
        raise PrepareError(f"MFG-Unlocker file not found: {path}")
    if path.suffix.lower() == ".zip":
        if sha256_file(path) != EXPECTED_ZIP_SHA256:
            raise PrepareError(
                "MFG-Unlocker ZIP hash differs from pinned v1.7.3 release "
                f"({EXPECTED_ZIP_SHA256})")
        try:
            with zipfile.ZipFile(path) as archive:
                infos = [info for info in archive.infolist()
                         if info.filename.replace("\\", "/") == "MFGUnlocker.dll"]
                if len(infos) != 1:
                    raise PrepareError("ZIP does not contain exactly one MFGUnlocker.dll")
                info = infos[0]
                if info.file_size > MAX_ARCHIVE_BYTES:
                    raise PrepareError("MFGUnlocker.dll is too large")
                data = archive.read(info)
        except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
            raise PrepareError(f"cannot read MFG-Unlocker ZIP: {exc}") from exc
    else:
        data = path.read_bytes()
    if len(data) > MAX_ARCHIVE_BYTES:
        raise PrepareError("MFGUnlocker.dll is too large")
    if sha256_bytes(data) != EXPECTED_DLL_SHA256:
        raise PrepareError(
            "MFGUnlocker.dll hash differs from pinned v1.7.3 DLL "
            f"({EXPECTED_DLL_SHA256})")
    return data


def input_copy_modules(repo: Path) -> list[bytes]:
    """Recover the three input-copy SPIR-V modules compiled into VulkanInputCopy.h."""
    header = repo / "src/vulkan/VulkanInputCopy.h"
    if not header.is_file():
        return []
    text = header.read_text(encoding="utf-8", errors="strict")
    modules = []
    for index in range(3):
        match = re.search(
            rf"inline\s+constexpr\s+uint32_t\s+Shader{index}\[\]\s*=\s*\{{(.*?)\}};",
            text, re.S)
        if not match:
            raise PrepareError(f"VulkanInputCopy.h lacks Shader{index}")
        words = [int(word, 16) for word in re.findall(r"0x[0-9A-Fa-f]{8}", match.group(1))]
        if not words or words[0] != 0x07230203:
            raise PrepareError(f"VulkanInputCopy.h Shader{index} is not SPIR-V")
        data = struct.pack(f"<{len(words)}I", *words)
        pins = re.search(r"Sha256\[Count\]\s*=\s*\{(.*?)\};", text, re.S)
        if not pins:
            raise PrepareError("VulkanInputCopy.h lacks Sha256 pins")
        digests = re.findall(r'"([0-9a-f]{64})"', pins.group(1))
        if len(digests) != 3 or sha256_bytes(data) != digests[index]:
            raise PrepareError(f"VulkanInputCopy.h Shader{index} hash mismatch")
        modules.append(data)
    return modules


def _write_checked(target: Path, data: bytes, digest: str, size: int | None = None) -> None:
    if size is not None and len(data) != size:
        raise PrepareError(f"size mismatch for {target.name}")
    if sha256_bytes(data) != digest:
        raise PrepareError(f"SHA-256 mismatch for {target.name}")
    if target.is_symlink():
        raise PrepareError(f"refusing symlink output path: {target}")
    if target.exists():
        if not target.is_file() or target.read_bytes() != data:
            raise PrepareError(f"existing output differs: {target}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as stream:
        stream.write(data)


def prepare_from_mfg_unlocker(input_path: Path, output_dir: Path, repo: Path = REPO) -> dict:
    """Extract and verify the pinned XeFG program set into output_dir.

    Returns a summary dictionary with file counts and aggregate manifest hashes.
    Existing identical files are accepted; a differing existing file aborts
    without overwriting it.
    """
    repo = Path(repo).resolve()
    output_dir = Path(output_dir)
    if output_dir.is_symlink():
        raise PrepareError(f"refusing symlink output directory: {output_dir}")
    if output_dir.exists() and not output_dir.is_dir():
        raise PrepareError(f"output path is not a directory: {output_dir}")

    dll = load_mfg_unlocker_dll(input_path)
    try:
        resources = pe_rcdata_resources(dll)
    except (struct.error, OSError) as exc:
        raise PrepareError(f"cannot read MFGUnlocker.dll resources: {exc}") from exc

    by_hash = {sha256_bytes(data): data for data in resources.values()}
    manifest_bytes = None
    for data in resources.values():
        if sha256_bytes(data) == EXPECTED_MANIFEST_SHA256:
            manifest_bytes = data
            break
    if manifest_bytes is None:
        raise PrepareError("pinned XeFG program manifest is not in MFGUnlocker.dll")

    rows = []
    for raw_line in manifest_bytes.decode("ascii").splitlines():
        if not raw_line:
            continue
        parts = raw_line.split("\t")
        if len(parts) != 2 or not re.fullmatch(r"[0-9]{4,24}", parts[0]) \
                or not re.fullmatch(r"[0-9a-f]{64}", parts[1]):
            raise PrepareError("malformed programs.tsv row in MFGUnlocker.dll")
        rows.append((parts[0], parts[1]))
    if len(rows) != PROGRAM_COUNT:
        raise PrepareError(f"expected {PROGRAM_COUNT} DXIL rows, got {len(rows)}")
    dxil_written = 0
    _write_checked(output_dir / "programs.tsv", manifest_bytes, EXPECTED_MANIFEST_SHA256)
    for key, digest in rows:
        data = by_hash.get(digest)
        if data is None:
            raise PrepareError(f"DXIL program {key} is missing from MFGUnlocker.dll")
        _write_checked(output_dir / f"{key}.dxil", data, digest)
        dxil_written += 1

    fatbin = resources.get(FATBIN_RESOURCE_ID)
    if fatbin is None or sha256_bytes(fatbin) != EXPECTED_FATBIN_SHA256:
        fatbin = by_hash.get(EXPECTED_FATBIN_SHA256)
    if fatbin is None:
        raise PrepareError("pinned tensor-core fatbin is missing from MFGUnlocker.dll")
    _write_checked(output_dir / "xefg_cuda_layers.fatbin", fatbin, EXPECTED_FATBIN_SHA256)

    vulkan_source = repo / "third_party/xefg_mfg_programs/vulkan"
    vulkan_manifest_path = vulkan_source / "programs.tsv"
    if not vulkan_manifest_path.is_file():
        raise PrepareError("repository Vulkan programs.tsv is missing")
    vulkan_manifest = vulkan_manifest_path.read_bytes()
    vulkan_rows = []
    for line in vulkan_manifest.decode("utf-8-sig").splitlines():
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) < 10:
            raise PrepareError("malformed Vulkan programs.tsv row")
        vulkan_rows.append(parts)
    if tuple(row[0] for row in vulkan_rows) != VULKAN_IDS:
        raise PrepareError("Vulkan programs.tsv does not list exactly ids 7400-7482")
    vulkan_out = output_dir / "vulkan"
    spv_written = 0
    for parts in vulkan_rows:
        program_id, digest, size_text = parts[0], parts[1], parts[2]
        size = int(size_text)
        data = by_hash.get(digest)
        if data is None:
            raise PrepareError(f"Vulkan model {program_id} is missing from MFGUnlocker.dll")
        if len(data) != size or data[:4] != SPIRV_MAGIC or len(data) < 20 or len(data) % 4:
            raise PrepareError(f"Vulkan model {program_id} is not the pinned SPIR-V")
        _write_checked(vulkan_out / f"{program_id}.spv", data, digest, size)
        spv_written += 1

    for name in ("programs.tsv", "LICENSE", "XEFG-PROGRAMS-NOTICE.txt"):
        source = vulkan_source / name
        if not source.is_file():
            raise PrepareError(f"repository notice file is missing: {name}")
        data = source.read_bytes()
        _write_checked(vulkan_out / name, data, sha256_bytes(data))
        if name == "LICENSE":
            _write_checked(output_dir / "LICENSE", data, sha256_bytes(data))

    input_copies = input_copy_modules(repo)
    external = json.loads((repo / "external-sha256.json").read_text(encoding="utf-8"))
    for index, data in enumerate(input_copies):
        rel = f"third_party/xefg_mfg_programs/vulkan/input_copy_{index}.spv"
        expected = external.get(rel)
        if expected != sha256_bytes(data):
            raise PrepareError(f"input_copy_{index}.spv does not match external-sha256.json")
        _write_checked(vulkan_out / f"input_copy_{index}.spv", data, expected, len(data))

    # Verify every SPIR-V input in the public manifest, including the input-copy modules.
    for rel, expected in external.items():
        if not rel.startswith("third_party/xefg_mfg_programs/vulkan/") or not rel.endswith(".spv"):
            continue
        name = rel.rsplit("/", 1)[-1]
        candidate = vulkan_out / name
        if not candidate.is_file() or sha256_file(candidate) != expected:
            raise PrepareError(f"restored SPIR-V does not match public manifest: {name}")

    # Truthful local provenance note (metadata only; runtime hashes cover the .spv files).
    (vulkan_out / "SOURCE.txt").write_text(
        "MFG Unlocker release: v1.7.3\n"
        f"MFGUnlocker.dll sha256: {EXPECTED_DLL_SHA256}\n"
        "programs: 83 (ids 7400-7491; public programs.tsv pinned in repository)\n"
        f"programs.tsv sha256: {sha256_bytes(vulkan_manifest)}\n"
        "input-copy shaders: 3, recovered from src/vulkan/VulkanInputCopy.h pins\n"
        "prepared locally by tools/prepare_local_deps.py (not redistributed)\n",
        encoding="ascii", newline="\n")

    return {
        "dxil": dxil_written,
        "spv": spv_written,
        "input_copy": len(input_copies),
        "fatbin": 1,
        "manifest_sha256": EXPECTED_MANIFEST_SHA256,
        "output": str(output_dir),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mfg-unlocker", required=True, type=Path,
                        help="official MFGUnlocker-v1.7.3.zip or MFGUnlocker.dll")
    parser.add_argument("--output", required=True, type=Path,
                        help="directory that receives xefg_mfg_programs/")
    parser.add_argument("--repo-root", type=Path, default=REPO,
                        help="repository root with the public manifests (default: this repo)")
    args = parser.parse_args(argv)
    try:
        summary = prepare_from_mfg_unlocker(args.mfg_unlocker, args.output, args.repo_root)
    except (PrepareError, OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1
    print(f"OK: {summary['dxil']} programas DXIL, {summary['spv']} modelos Vulkan, "
          f"{summary['input_copy']} input-copy e fatbin preparados localmente em {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
