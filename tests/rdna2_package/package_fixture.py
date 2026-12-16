# SPDX-License-Identifier: GPL-3.0-or-later
"""Small, disposable package fixtures for tests/rdna2_package.

No Intel data or Windows binary is committed. The PE is a minimal export-only
container built in memory; the DXBC/SPIR-V payloads are headers with correct
sizes and hashes. The fixture exercises the package checker's layout, manifest,
ID, export and negative-path logic without a Windows build.
"""
import hashlib
import struct
import subprocess
import sys
from pathlib import Path


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def make_pe(path, names, dll_name="fixture.dll", embedded_id=None):
    """Minimal PE32+ with an export directory containing the given names."""
    names = sorted(set(names))
    if not names:
        raise ValueError("at least one export name is required")
    sec_rva = 0x1000
    sec_raw = 0x200
    sec_size = 0x1000
    n = len(names)
    funcs_off = 0x28
    nameptr_off = funcs_off + 4 * n
    ords_off = nameptr_off + 4 * n
    strings_off = ords_off + 2 * n
    dll_bytes = dll_name.encode("ascii") + b"\0"
    entries = []
    cursor = strings_off + len(dll_bytes)
    for name in names:
        encoded = name.encode("ascii") + b"\0"
        entries.append((cursor, encoded))
        cursor += len(encoded)
    if cursor > sec_size:
        raise ValueError("export names do not fit in the fixture section")

    data = bytearray(sec_raw + sec_size)
    data[0:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", data, 0x84, 0x8664, 1, 0, 0, 0, 0xF0, 0x2022)
    opt = 0x98
    struct.pack_into("<H", data, opt, 0x20B)
    struct.pack_into("<I", data, opt + 16, sec_rva)
    struct.pack_into("<I", data, opt + 20, sec_rva)
    struct.pack_into("<Q", data, opt + 24, 0x140000000)
    struct.pack_into("<II", data, opt + 32, 0x1000, 0x200)
    struct.pack_into("<I", data, opt + 56, 0x2000)
    struct.pack_into("<I", data, opt + 60, 0x200)
    struct.pack_into("<H", data, opt + 68, 3)
    struct.pack_into("<I", data, opt + 108, 16)
    struct.pack_into("<II", data, opt + 112, sec_rva, 40)
    section = opt + 0xF0
    data[section:section + 8] = b".rdata\0\0"
    struct.pack_into("<IIII", data, section + 8, sec_size, sec_rva, sec_size, sec_raw)
    struct.pack_into("<I", data, section + 36, 0x40000040)
    struct.pack_into("<IIHHIIIIIII", data, sec_raw, 0, 0, 0, 0,
                     sec_rva + strings_off, 1, n, n,
                     sec_rva + funcs_off, sec_rva + nameptr_off, sec_rva + ords_off)
    for index, (string_off, _) in enumerate(entries):
        struct.pack_into("<I", data, sec_raw + funcs_off + 4 * index, sec_rva)
        struct.pack_into("<I", data, sec_raw + nameptr_off + 4 * index, sec_rva + string_off)
        struct.pack_into("<H", data, sec_raw + ords_off + 2 * index, index)
    data[sec_raw + strings_off:sec_raw + strings_off + len(dll_bytes)] = dll_bytes
    for string_off, encoded in entries:
        data[sec_raw + string_off:sec_raw + string_off + len(encoded)] = encoded
    if embedded_id is not None:
        data.extend(b"\n" + embedded_id.encode("ascii") + b"\0")
    path.write_bytes(data)


def export_names(repo):
    sources = [
        repo / "src/Exports.cpp",
        repo / "src/ExportsVulkan.cpp",
        repo / "src/Plugin.cpp",
        repo / "src/loader/EarlyLoader.cpp",
    ]
    result = subprocess.run(
        [sys.executable, str(repo / "tools/CheckExports.py"), "--list", *map(str, sources)],
        check=True, capture_output=True, text=True,
    )
    return sorted(set(result.stdout.split()))


def dxbc(size=64):
    data = bytearray(size)
    data[0:4] = b"DXBC"
    data[24:28] = size.to_bytes(4, "little")
    return bytes(data)


def spirv(tag=0):
    return struct.pack("<5I", 0x07230203, 0x00010000, 0, (tag & 0xFFFFFFFF) + 1, 0)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_bytes(data)


def build_fixture(root, repo):
    """Create a valid release-shaped fixture. Returns paths and the build id."""
    root = Path(root)
    staging = root / "staging"
    base = staging / "custom" / "XeMFG XMX" / "dlssg"
    programs = base / "xefg_mfg_programs"
    wmma = programs / "wmma"
    vulkan = programs / "vulkan"
    coopmat = vulkan / "coopmat"
    build_id = "0123456789ab"

    for directory in (base, programs, wmma, vulkan, coopmat, staging / "plugins"):
        directory.mkdir(parents=True, exist_ok=True)

    make_pe(base / "dlssg_to_xefg_intel_is_better.dll", export_names(repo), embedded_id=build_id)
    make_pe(staging / "plugins" / "dlssg_to_xefg_loader.asi", export_names(repo))
    write(staging / "README-VI.md", "fixture README\n")
    for name in ("LICENSE", "NOTICE.md", "LICENSE-MFG-Unlocker.txt", "LICENSE-MinHook.txt"):
        write(base / name, "fixture license\n")
    write(programs / "LICENSE", "fixture program license\n")
    write(programs / "build_id.txt", build_id)
    write(programs / "xefg_cuda_layers.fatbin", b"fatbin-fixture" * 4)

    dxil_rows = []
    for index in range(54):
        name = f"d3d12_{index:03d}"
        payload = dxbc()
        write(programs / f"{name}.dxil", payload)
        dxil_rows.append(f"{name}\t{sha256(payload)}\t{len(payload)}")
    write(programs / "programs.tsv", "\n".join(dxil_rows) + "\n")

    wmma_header = "program\tkernel\tfamily\tin\tout\ttile_h\tgrid_z\tbytes\tsha256\n"
    for variant in ("", "dot4_split", "wave64"):
        variant_dir = wmma / variant if variant else wmma
        variant_dir.mkdir(parents=True, exist_ok=True)
        rows = [wmma_header]
        for index in range(17):
            program = f"wmma_{index:02d}"
            payload = dxbc()
            write(variant_dir / f"{program}.dxbc", payload)
            rows.append(f"{program}\tk_{index:02d}\t0\t1\t1\t16\t1\t{len(payload)}\t{sha256(payload)}\n")
        write(variant_dir / "wmma_layers.tsv", "".join(rows))

    vulkan_rows = []
    for value in range(7400, 7483):
        name = str(value)
        payload = spirv(value)
        write(vulkan / f"{name}.spv", payload)
        vulkan_rows.append(f"{name}\t{sha256(payload)}\t{len(payload)}")
    write(vulkan / "programs.tsv", "\n".join(vulkan_rows) + "\n")
    write(vulkan / "SOURCE.txt", "MFGUnlocker.asi fixture\n")
    write(vulkan / "LICENSE", "fixture Vulkan license\n")
    write(vulkan / "XEFG-PROGRAMS-NOTICE.txt", "fixture notice\n")
    for name in ("XeFGFlowUp.spv", "input_copy_0.spv", "input_copy_1.spv", "input_copy_2.spv"):
        write(vulkan / name, spirv())

    kernels = {}
    layer_lines = []
    for index in range(16):
        name = f"L_k{index:02d}"
        payload = spirv()
        write(coopmat / f"{name}.spv", payload)
        kernels[name] = (sha256(payload), len(payload))
        layer_lines.append(f"{name}\t{sha256(payload)}\t{len(payload)}\n")
    write(coopmat / "coopmat_layers.tsv", "".join(layer_lines))
    alias_header = "program\tkernel\tfamily\tin\tout\ttile_h\tgrid_z\tbytes\tsha256\n"
    alias_lines = [alias_header]
    for index in range(17):
        program = f"alias_{index:02d}"
        kernel = f"L_k{index % 16:02d}"
        digest, size = kernels[kernel]
        write(coopmat / f"{program}.spv", (coopmat / f"{kernel}.spv").read_bytes())
        alias_lines.append(f"{program}\t{kernel}\t0\t1\t1\t16\t1\t{size}\t{digest}\n")
    write(coopmat / "coopmat_programs.tsv", "".join(alias_lines))

    log = root / "msbuild.log"
    write(log, "Vulkan runtime: built in (Vulkan headers from fixture).\n")
    return {"staging": staging, "log": log, "build_id": build_id}
