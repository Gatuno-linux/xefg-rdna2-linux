#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify a staged XeMFG XMX Windows package independently of the build tree.

    python3 tools/check_rdna2_package.py STAGING --build-id <12 hex> \
        --build-log msbuild.log --write-manifest package.json

The staging directory is the release-shaped tree produced by the Windows workflow:

    staging/custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.dll
    staging/custom/XeMFG XMX/dlssg/xefg_mfg_programs/...
    staging/plugins/dlssg_to_xefg_loader.asi

The checker rejects a package that mixes generations or silently loses a payload.
It distinguishes the original 460 ZIP (build_id cf71f1cf7576) from a new build:
the ZIP is audited by tools/rdna2-audit.py, not by this checker.

Reused checkers: tools/CheckExports.py, tools/CheckXeFgWmma.py,
tools/CheckXeFgCoopMat.py, tools/CheckXeFgUNetChain.py,
tests/vulkan_runtime/check_layer_tables.py and tools/CheckXeFgBuild.py.
The manifests are also checked generically here, so a missing checker cannot
turn a missing/hash-mismatched program into a pass.

Exit codes: 0 verified, 1 validation failure, 2 usage/input error.
Standard library only.
"""
import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASE_460_ID = "cf71f1cf7576"
BUILD_ID_RE = re.compile(r"^[0-9a-f]{12}$")
VULKAN_MODEL_IDS = tuple(str(value) for value in range(7400, 7483))  # 83 exact ids
VULKAN_MODELS = len(VULKAN_MODEL_IDS)
WMMA_PROGRAMS = 17
COOPMAT_KERNELS = 16
COOPMAT_ALIASES = 17
PROGRAMS_DXIL = 54
DXIL_MAGIC = b"DXBC"
SPIRV_MAGIC = 0x07230203
DLL_SOURCES = ("src/Exports.cpp", "src/ExportsVulkan.cpp", "src/Plugin.cpp")
ASI_SOURCES = ("src/loader/EarlyLoader.cpp",)
UNET_HELPERS = (
    "PortRepackUNet.dxil",
    "PortRepackUNetParams.dxil",
    "PortUNetUp.dxil",
    "PortUNetUpTex.dxil",
    "WaveMatrixSelfTest_rdna4.dxil",
    "WaveMatrixSelfTest_rdna3.dxil",
    "PortVerifySnapUNet.dxil",
    "PortVerifyCmpUNet.dxil",
)


class PackageError(Exception):
    pass


class UsageError(Exception):
    pass


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def require_file(path, label):
    if not path.is_file():
        raise PackageError(f"missing {label}: {path}")
    return path


def require_dir(path, label):
    if not path.is_dir():
        raise PackageError(f"missing {label}: {path}")
    return path


def read_text(path):
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise PackageError(f"{path}: not UTF-8 text ({exc})") from exc


def read_dict_tsv(path, required):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        fields = reader.fieldnames or []
        missing = [name for name in required if name not in fields]
        if missing:
            raise PackageError(f"{path}: missing columns {missing}")
        return list(reader)


def read_rows_tsv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return [row for row in csv.reader(stream, delimiter="\t") if row]


def check_dxbc(path, label):
    data = path.read_bytes()
    if len(data) < 32 or data[:4] != DXIL_MAGIC:
        raise PackageError(f"{label}: not a DXBC/DXIL container: {path}")
    declared = int.from_bytes(data[24:28], "little")
    if declared != len(data):
        raise PackageError(f"{label}: DXBC size field {declared} != file size {len(data)}: {path}")
    return data


def check_spirv(path, label):
    data = path.read_bytes()
    if len(data) < 20 or len(data) % 4 or int.from_bytes(data[:4], "little") != SPIRV_MAGIC:
        raise PackageError(f"{label}: not a SPIR-V module: {path}")
    return data


def check_hashed_file(path, digest, size, label, container):
    data = container(path, label)
    if size is not None and len(data) != size:
        raise PackageError(f"{label}: size {len(data)} != manifest {size}: {path}")
    actual = hashlib.sha256(data).hexdigest()
    if actual != digest.lower():
        raise PackageError(f"{label}: SHA-256 {actual} != manifest {digest}: {path}")


def check_program_tsv(tsv, kind):
    rows = read_rows_tsv(tsv)
    if rows and rows[0][0].strip().lower() in ("program", "id"):
        rows = rows[1:]
    if kind == "dxil" and len(rows) != PROGRAMS_DXIL:
        raise PackageError(f"{tsv}: expected {PROGRAMS_DXIL} D3D12 program rows, got {len(rows)}")
    seen = set()
    for row in rows:
        if len(row) < 2:
            raise PackageError(f"{tsv}: malformed row {row!r}")
        name = row[0].strip()
        digest = row[1].strip()
        size = int(row[2]) if len(row) > 2 and row[2].strip().isdigit() else None
        if not name or name in seen:
            raise PackageError(f"{tsv}: duplicate or empty program {name!r}")
        seen.add(name)
        if not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            raise PackageError(f"{tsv}: invalid SHA-256 for {name}: {digest!r}")
        suffix = ".dxil" if kind == "dxil" else ".spv"
        path = tsv.parent / f"{name}{suffix}"
        container = check_dxbc if kind == "dxil" else check_spirv
        check_hashed_file(path, digest, size, f"{kind} program {name}", container)
    if kind == "spv":
        expected = set(VULKAN_MODEL_IDS)
        missing = [name for name in VULKAN_MODEL_IDS if name not in seen]
        extra = sorted(seen - expected, key=lambda value: (len(value), value))
        if missing or extra:
            raise PackageError(
                f"{tsv}: Vulkan model set must be exactly 7400-7482 ({VULKAN_MODELS} ids); "
                f"missing={missing[:8]} extra={extra[:8]}")
    return len(seen)


def check_wmma_variant(root):
    manifest = root / "wmma_layers.tsv"
    require_file(manifest, "WMMA manifest")
    rows = read_dict_tsv(manifest, ("program", "kernel", "bytes", "sha256"))
    seen = set()
    for row in rows:
        program = row.get("program", "").strip()
        if not program or program in seen:
            raise PackageError(f"{manifest}: duplicate or empty program {program!r}")
        seen.add(program)
    if len(rows) != WMMA_PROGRAMS:
        raise PackageError(f"{manifest}: expected {WMMA_PROGRAMS} rows, got {len(rows)}")
    for row in rows:
        program = row.get("program", "").strip()
        if not row.get("kernel", "").strip():
            raise PackageError(f"{manifest}: program {program} has no kernel")
        try:
            size = int(row["bytes"])
        except (KeyError, ValueError) as exc:
            raise PackageError(f"{manifest}: invalid bytes for {program}") from exc
        check_hashed_file(root / f"{program}.dxbc", row.get("sha256", ""), size,
                          f"WMMA program {program}", check_dxbc)
    return len(seen)


def check_coopmat(root):
    layers_path = root / "coopmat_layers.tsv"
    programs_path = root / "coopmat_programs.tsv"
    require_file(layers_path, "cooperative-matrix layer manifest")
    require_file(programs_path, "cooperative-matrix program manifest")
    kernels = {}
    for line in read_text(layers_path).splitlines():
        fields = line.split()
        if not fields:
            continue
        if len(fields) != 3:
            raise PackageError(f"{layers_path}: malformed line {line!r}")
        name, digest, size = fields[0], fields[1], int(fields[2])
        if name in kernels:
            raise PackageError(f"{layers_path}: duplicate kernel {name}")
        check_hashed_file(root / f"{name}.spv", digest, size, f"coopmat kernel {name}", check_spirv)
        kernels[name] = (digest.lower(), size)
    if len(kernels) != COOPMAT_KERNELS:
        raise PackageError(f"{layers_path}: expected {COOPMAT_KERNELS} kernels, got {len(kernels)}")
    rows = read_dict_tsv(programs_path, ("program", "kernel", "bytes", "sha256"))
    seen = set()
    for row in rows:
        program = row.get("program", "").strip()
        kernel = row.get("kernel", "").strip()
        if not program or program in seen:
            raise PackageError(f"{programs_path}: duplicate or empty alias {program!r}")
        seen.add(program)
        if kernel not in kernels:
            raise PackageError(f"{programs_path}: alias {program} uses unknown kernel {kernel!r}")
        digest, size = kernels[kernel]
        try:
            declared_size = int(row["bytes"])
        except (KeyError, ValueError) as exc:
            raise PackageError(f"{programs_path}: invalid bytes for alias {program}") from exc
        if row.get("sha256", "").lower() != digest or declared_size != size:
            raise PackageError(f"{programs_path}: alias {program} does not match kernel {kernel}")
        check_hashed_file(root / f"{program}.spv", digest, size, f"coopmat alias {program}", check_spirv)
    if len(rows) != COOPMAT_ALIASES:
        raise PackageError(f"{programs_path}: expected {COOPMAT_ALIASES} aliases, got {len(rows)}")
    return len(kernels), len(seen)


def check_unet(root):
    if not root.is_dir():
        return None
    for helper in UNET_HELPERS:
        check_dxbc(root / helper, f"U-Net helper {helper}")
    for backend in ("amd_ext", "amd_ext_rdna3"):
        backend_dir = root / backend
        require_dir(backend_dir, f"U-Net backend {backend}")
        manifest = backend_dir / "unet_chain.tsv"
        require_file(manifest, f"U-Net manifest {backend}")
        rows = read_dict_tsv(manifest, ("size_class", "step", "file", "bytes", "sha256"))
        if len(rows) != 36:
            raise PackageError(f"{manifest}: expected 36 entries, got {len(rows)}")
        seen = set()
        for row in rows:
            key = (int(row["size_class"]), int(row["step"]))
            if key in seen:
                raise PackageError(f"{manifest}: duplicate entry {key}")
            seen.add(key)
            check_hashed_file(backend_dir / row["file"], row["sha256"], int(row["bytes"]),
                              f"U-Net {backend} {key}", check_dxbc)
    return len(UNET_HELPERS), 2


def check_native_wmma(root):
    present = []
    for name, minimum in (("amd_ext", 18), ("amd_ext_rdna3", 18), ("linalg", 17)):
        directory = root / name
        if not directory.is_dir():
            continue
        count = len(list(directory.glob("*.dxil")))
        if count < minimum:
            raise PackageError(f"{directory}: incomplete payload ({count} .dxil, expected >= {minimum})")
        present.append(f"{name}={count}")
    return present


def check_build_log(path):
    if path is None:
        print("WARN build log not provided; Vulkan runtime NÃO VERIFICADO")
        return False
    text = path.read_text(encoding="utf-8", errors="replace")
    built = "Vulkan runtime: built in" in text
    not_built = "Vulkan runtime: NOT built" in text
    if built and not_built:
        raise PackageError(f"{path}: contradictory Vulkan runtime lines (built in and NOT built)")
    if not_built:
        raise PackageError(f"{path}: build log says the Vulkan runtime was NOT built")
    if not built:
        raise PackageError(f"{path}: no 'Vulkan runtime: built in' line")
    print("OK Vulkan runtime built into the DLL")
    return True


def run_tool(command, label, cwd=REPO):
    try:
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PackageError(f"{label}: could not run {command[0]}: {exc}") from exc
    if result.returncode != 0:
        tail = (result.stdout + result.stderr).strip().splitlines()
        tail = "\n".join(tail[-20:])
        raise PackageError(f"{label} failed (exit {result.returncode})\n{tail}")
    last = (result.stdout.strip().splitlines() or ["OK"])[-1]
    print(f"OK {label}: {last}")
    return result.stdout


def check_exports(dll, asi):
    run_tool([sys.executable, str(REPO / "tools/CheckExports.py"), str(dll), *DLL_SOURCES],
             "DLL exports")
    run_tool([sys.executable, str(REPO / "tools/CheckExports.py"), str(asi), *ASI_SOURCES],
             "ASI exports")


def deep_checks(paths, cuda_rebuilt, dll_intel, skip_spirv):
    run_tool([sys.executable, str(REPO / "tools/CheckXeFgWmma.py"), str(paths["wmma"])],
             "WMMA manifest/table")
    run_tool([sys.executable, str(REPO / "tools/CheckXeFgCoopMat.py"), str(paths["coopmat"])],
             "cooperative-matrix manifest/table")
    if paths["unet"].is_dir():
        backends = ["amd_ext", "amd_ext_rdna3"]
        if (paths["unet"] / "linalg").is_dir():
            backends.append("linalg")
        run_tool([sys.executable, str(REPO / "tools/CheckXeFgUNetChain.py"), str(paths["unet"]),
                  "--backends", *backends], "U-Net chain manifest/table")
    else:
        print("WARN wmma/unet_chain absent; optional U-Net payload NÃO VERIFICADO")
    fatbin_cmd = [sys.executable, str(REPO / "tests/vulkan_runtime/check_layer_tables.py"),
                  "--fatbin", str(paths["fatbin"])]
    if cuda_rebuilt:
        fatbin_cmd.append("--no-pin")
    run_tool(fatbin_cmd, "tensor-core fatbin tables")
    if dll_intel is not None:
        run_tool([sys.executable, str(REPO / "tools/CheckXeFgBuild.py"), str(dll_intel),
                  "--vulkan-programs", str(paths["vulkan"])], "external libxess_fg.dll")
    else:
        print("WARN external libxess_fg.dll not supplied; Intel runtime NÃO VERIFICADO (optional)")
    if skip_spirv:
        print("WARN spirv-val skipped by request")
        return
    spirv_val = shutil.which("spirv-val")
    if not spirv_val:
        print("WARN spirv-val not found; SPIR-V structural validation NÃO VERIFICADO")
        return
    spv_files = sorted(paths["vulkan"].rglob("*.spv"))
    for path in spv_files:
        run_tool([spirv_val, "--target-env", "vulkan1.3", str(path)],
                 f"spirv-val {path.relative_to(paths['vulkan'])}")


def check_build_id(programs, expected):
    path = programs / "build_id.txt"
    if not path.is_file():
        raise PackageError(f"no build_id.txt in {programs}; this looks like the original 460 ZIP "
                           "(use tools/rdna2-audit.py), not a new build")
    build_id = path.read_text(encoding="ascii", errors="replace").strip()
    if build_id == BASE_460_ID:
        raise PackageError(f"build_id {BASE_460_ID} is the original 460 base; "
                           "use tools/rdna2-audit.py for that ZIP")
    if not BUILD_ID_RE.fullmatch(build_id):
        raise PackageError(f"build_id '{build_id}' is not a 12-character lowercase Git SHA")
    if expected and build_id != expected:
        raise PackageError(f"build_id {build_id} != expected {expected} (stale staging or wrong build)")
    return build_id


def check_compiled_id(dll, build_id):
    data = dll.read_bytes()
    marker = build_id.encode("ascii") + b"\0"
    if marker not in data:
        raise PackageError(
            f"{dll}: compiled XEFG_BUILD_ID {build_id} not found; "
            "the DLL is from another build even if build_id.txt was relabelled")
    print(f"OK compiled build ID {build_id} present in {dll.name}")


def compare_file(actual, origin, label):
    if not origin.is_file():
        raise PackageError(f"{label}: missing origin file {origin}")
    actual_size = actual.stat().st_size
    origin_size = origin.stat().st_size
    if actual_size != origin_size:
        raise PackageError(f"{label}: staging size {actual_size} != origin {origin_size}: {actual}")
    actual_hash = sha256_file(actual)
    origin_hash = sha256_file(origin)
    if actual_hash != origin_hash:
        raise PackageError(f"{label}: staging SHA-256 {actual_hash} != origin {origin_hash}: {actual}")
    print(f"OK {label}: {actual_hash[:12]}... matches origin")


def check_origin(paths, origin):
    origin = origin.resolve()
    require_dir(origin, "origin build directory")
    origin_programs = origin / "xefg_mfg_programs"
    require_dir(origin_programs, "origin xefg_mfg_programs")
    compare_file(paths["dll"], origin / "dlssg_to_xefg_intel_is_better.dll", "DLL origin/staging")
    compare_file(paths["asi"], origin / "dlssg_to_xefg_loader.asi", "ASI origin/staging")
    staging_files = {
        path.relative_to(paths["programs"]).as_posix(): path
        for path in paths["programs"].rglob("*")
        if path.is_file() and path.name != ".inputs.sha256"
    }
    origin_files = {
        path.relative_to(origin_programs).as_posix(): path
        for path in origin_programs.rglob("*")
        if path.is_file() and path.name != ".inputs.sha256"
    }
    missing_origin = sorted(set(staging_files) - set(origin_files))
    missing_staging = sorted(set(origin_files) - set(staging_files))
    if missing_origin:
        raise PackageError(f"origin/staging: staging files absent from origin: {missing_origin[:8]}")
    if missing_staging:
        raise PackageError(f"origin/staging: origin files absent from staging: {missing_staging[:8]}")
    for rel in sorted(staging_files):
        compare_file(staging_files[rel], origin_files[rel], f"program {rel} origin/staging")
    print(f"OK origin/staging matches {len(staging_files)} program files, DLL and ASI")


def find_paths(staging):
    base = staging / "custom" / "XeMFG XMX" / "dlssg"
    programs = base / "xefg_mfg_programs"
    vulkan = programs / "vulkan"
    return {
        "staging": staging,
        "base": base,
        "plugins": staging / "plugins",
        "dll": base / "dlssg_to_xefg_intel_is_better.dll",
        "asi": staging / "plugins" / "dlssg_to_xefg_loader.asi",
        "programs": programs,
        "wmma": programs / "wmma",
        "vulkan": vulkan,
        "coopmat": vulkan / "coopmat",
        "unet": programs / "wmma" / "unet_chain",
        "fatbin": programs / "xefg_cuda_layers.fatbin",
    }


def check_shape(paths):
    for key, label in (("base", "staging custom directory"), ("plugins", "staging plugins directory"),
                       ("programs", "xefg_mfg_programs"), ("wmma", "WMMA directory"),
                       ("vulkan", "Vulkan models directory"), ("coopmat", "coopmat directory")):
        require_dir(paths[key], label)
    require_file(paths["dll"], "DLL")
    require_file(paths["asi"], "ASI")
    require_file(paths["fatbin"], "tensor-core fatbin")
    require_file(paths["staging"] / "README-VI.md", "staging README-VI.md")
    for name in ("LICENSE", "NOTICE.md", "LICENSE-MFG-Unlocker.txt", "LICENSE-MinHook.txt"):
        require_file(paths["base"] / name, f"license {name}")
    require_file(paths["programs"] / "LICENSE", "program set LICENSE")
    for name in ("programs.tsv", "SOURCE.txt", "LICENSE", "7400.spv", "7482.spv",
                 "XeFGFlowUp.spv", "input_copy_0.spv", "input_copy_1.spv", "input_copy_2.spv"):
        require_file(paths["vulkan"] / name, f"Vulkan payload {name}")
    for name in ("wmma_layers.tsv",):
        require_file(paths["wmma"] / name, f"WMMA payload {name}")
    for variant in ("dot4_split", "wave64"):
        require_dir(paths["wmma"] / variant, f"WMMA variant {variant}")
        require_file(paths["wmma"] / variant / "wmma_layers.tsv", f"WMMA variant {variant} manifest")


def build_manifest(staging, build_id, exclude=None):
    exclude = {path.resolve() for path in (exclude or [])}
    files = {}
    for path in sorted(staging.rglob("*")):
        if path.is_dir():
            continue
        if path.resolve() in exclude:
            continue
        rel = path.relative_to(staging).as_posix()
        # These are optional third-party binaries, never part of the reproducible package.
        if rel == "libxess_fg.dll":
            continue
        files[rel] = {"size": path.stat().st_size, "sha256": sha256_file(path)}
    return {"schema": 1, "build_id": build_id, "files": files}


def compare_manifest(expected_path, actual):
    try:
        expected = json.loads(expected_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PackageError(f"{expected_path}: cannot read manifest: {exc}") from exc
    if expected.get("schema") != 1:
        raise PackageError(f"{expected_path}: unsupported manifest schema {expected.get('schema')!r}")
    if expected.get("build_id") != actual["build_id"]:
        raise PackageError(f"{expected_path}: build_id {expected.get('build_id')} != {actual['build_id']}")
    lhs, rhs = expected.get("files", {}), actual["files"]
    missing = sorted(set(lhs) - set(rhs))
    extra = sorted(set(rhs) - set(lhs))
    changed = []
    for rel in sorted(set(lhs) & set(rhs)):
        if lhs[rel].get("size") != rhs[rel]["size"] or lhs[rel].get("sha256") != rhs[rel]["sha256"]:
            changed.append(rel)
    if missing or extra or changed:
        details = []
        if missing:
            details.append(f"missing={missing[:5]}")
        if extra:
            details.append(f"extra={extra[:5]}")
        if changed:
            details.append(f"changed={changed[:5]}")
        raise PackageError(f"{expected_path}: package differs ({'; '.join(details)})")
    print(f"OK manifest matches {len(lhs)} files")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("staging", type=Path, help="release-shaped staging directory")
    parser.add_argument("--build-id", help="expected 12-character lowercase Git SHA")
    parser.add_argument("--build-log", type=Path, help="msbuild log that must say the Vulkan runtime was built")
    parser.add_argument("--manifest", type=Path, help="expected JSON manifest to compare exactly")
    parser.add_argument("--write-manifest", type=Path, help="write the package manifest here")
    parser.add_argument("--origin", type=Path,
                        help="bin/Release build tree to compare with staging (DLL, ASI and programs)")
    parser.add_argument("--dll-intel", type=Path, help="optional external libxess_fg.dll to inspect")
    parser.add_argument("--cuda-rebuilt", action="store_true",
                        help="the tensor-core fatbin was rebuilt with unpinned nvcc; pass --no-pin")
    parser.add_argument("--skip-deep", action="store_true",
                        help="skip the external shader/table checkers (fixture tests)")
    parser.add_argument("--skip-spirv", action="store_true", help="skip spirv-val")
    args = parser.parse_args(argv)

    try:
        staging = args.staging.resolve()
        if not staging.is_dir():
            raise UsageError(f"staging directory not found: {staging}")
        if args.manifest and args.write_manifest and args.manifest.resolve() == args.write_manifest.resolve():
            raise UsageError("--manifest and --write-manifest must be different files")
        for manifest_path in (args.manifest, args.write_manifest):
            if manifest_path and manifest_path.resolve().is_relative_to(staging):
                raise UsageError(f"manifest {manifest_path} must be outside the staging directory")
        paths = find_paths(staging)
        build_id = check_build_id(paths["programs"], args.build_id)
        check_shape(paths)
        check_compiled_id(paths["dll"], build_id)
        if args.origin is not None:
            check_origin(paths, args.origin)
        else:
            print("WARN origin build tree not supplied; origin/staging hashes NÃO VERIFICADO")
        check_build_log(args.build_log)
        check_exports(paths["dll"], paths["asi"])
        dxil_count = check_program_tsv(paths["programs"] / "programs.tsv", "dxil")
        spv_count = check_program_tsv(paths["vulkan"] / "programs.tsv", "spv")
        wmma_counts = {variant: check_wmma_variant(paths["wmma"] / variant if variant else paths["wmma"])
                       for variant in ("", "dot4_split", "wave64")}
        kernels, aliases = check_coopmat(paths["coopmat"])
        unet = check_unet(paths["unet"])
        native = check_native_wmma(paths["wmma"])
        if not args.skip_deep:
            deep_checks(paths, args.cuda_rebuilt, args.dll_intel, args.skip_spirv)
        actual = build_manifest(staging, build_id, [args.write_manifest] if args.write_manifest else None)
        if args.manifest:
            compare_manifest(args.manifest, actual)
        if args.write_manifest:
            args.write_manifest.parent.mkdir(parents=True, exist_ok=True)
            args.write_manifest.write_text(json.dumps(actual, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            print(f"OK wrote manifest {args.write_manifest} ({len(actual['files'])} files)")
        print(f"PASS package {build_id}: {dxil_count} D3D12 programs, {spv_count} Vulkan models, "
              f"WMMA {wmma_counts}, coopmat {kernels} kernels/{aliases} aliases, "
              f"U-Net {unet or 'optional-absent'}, native {native or 'optional-absent'}")
        return 0
    except UsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except PackageError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
