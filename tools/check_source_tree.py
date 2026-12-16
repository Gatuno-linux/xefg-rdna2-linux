"""Check the Git index, not ignored files restored for a local build."""
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def validate_manifest(manifest):
    expected = {"third_party/glslang/glslang.exe"}
    expected.update("src/MfgPort/" + name + ".h" for name in
                    ("HalfInputs", "XeFGFlowUp", "XeFGSplatPadded", "RuntimeLayout.generated"))
    for key in [*range(7400, 7483), "input_copy_0", "input_copy_1", "input_copy_2"]:
        expected.add(f"third_party/xefg_mfg_programs/vulkan/{key}.spv")
    if (set(manifest) != expected
            or not all(re.fullmatch("[a-f0-9]{64}", v) for v in manifest.values())):
        raise SystemExit("Unexpected external manifest")


def main():
    entries = {}
    for record in git("ls-files", "-s", "-z").split(b"\0"):
        if record:
            meta, path = record.split(b"\t", 1)
            entries[path.decode()] = meta.decode().split()
    manifest = json.loads(git("show", ":external-sha256.json"))
    validate_manifest(manifest)
    required = {"LICENSE", "NOTICE.md", "src/vulkan/LICENSE-MFG-Unlocker.txt",
                "third_party/minhook/LICENSE.txt", "third_party/glslang/LICENSE.txt",
                "third_party/xefg_mfg_programs/vulkan/LICENSE",
                "third_party/xefg_mfg_programs/vulkan/XEFG-PROGRAMS-NOTICE.txt"}
    if required - entries.keys():
        raise SystemExit("Missing license or notice")
    blocked = set("dll asi exe lib sys so obj o a pdb bin dxbc dxil fatbin spv ptx onnx "
                  "safetensors zip 7z rar tar gz tgz bz2 zst xz log key pem pfx p12 dmp "
                  "dylib whl msi iso img apk deb rpm nupkg jar class pyc pyo".split())
    errors = []
    for path, (mode, oid, stage) in entries.items():
        p = Path(path)
        if (mode not in {"100644", "100755"} or stage != "0" or path in manifest
                or p.suffix.lower().lstrip(".") in blocked or p.name.startswith(".env")
                or (p.suffix.lower() == ".csv" and not re.fullmatch(
                    r"tests/rdna2_launcher/fixtures/[0-3]\.csv", path))):
            errors.append(path)
            continue
        if b"\0" in git("cat-file", "blob", oid):
            errors.append(path)
    if errors:
        raise SystemExit("Unexpected files in Git: " + ", ".join(errors))
    print(f"PASS: {len(entries)} tracked files, {len(manifest)} external inputs excluded")


if __name__ == "__main__":
    main()
