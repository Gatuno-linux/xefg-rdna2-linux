# SPDX-License-Identifier: GPL-3.0-or-later
"""Regression tests for tools/check_rdna2_package.py, using disposable fixtures."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import package_fixture  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "tools" / "check_rdna2_package.py"
BASE_ARGS = ["--skip-deep", "--skip-spirv"]


class PackageCheckerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        fixture = package_fixture.build_fixture(self.root, REPO)
        self.staging = fixture["staging"]
        self.log = fixture["log"]
        self.build_id = fixture["build_id"]

    def run_checker(self, *args, include_log=True):
        command = [sys.executable, str(TOOL), str(self.staging), *args, *BASE_ARGS]
        if include_log:
            command += ["--build-log", str(self.log)]
        return subprocess.run(command, cwd=REPO, capture_output=True, text=True)

    def assert_fail(self, result, needle):
        self.assertEqual(result.returncode, 1, msg=result.stdout + result.stderr)
        self.assertIn(needle, result.stdout + result.stderr)

    def assert_usage(self, result, needle):
        self.assertEqual(result.returncode, 2, msg=result.stdout + result.stderr)
        self.assertIn(needle, result.stdout + result.stderr)

    def make_origin(self):
        origin = self.root / "origin"
        origin.mkdir()
        base = self.staging / "custom/XeMFG XMX/dlssg"
        shutil.copy2(base / "dlssg_to_xefg_intel_is_better.dll",
                     origin / "dlssg_to_xefg_intel_is_better.dll")
        shutil.copy2(self.staging / "plugins/dlssg_to_xefg_loader.asi",
                     origin / "dlssg_to_xefg_loader.asi")
        shutil.copytree(base / "xefg_mfg_programs", origin / "xefg_mfg_programs")
        return origin

    def test_valid_fixture_passes(self):
        result = self.run_checker("--build-id", self.build_id)
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assertIn("PASS package", result.stdout)

    def test_help(self):
        result = subprocess.run([sys.executable, str(TOOL), "--help"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn("usage:", result.stdout)

    def test_zip460_is_rejected(self):
        (self.staging / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/build_id.txt").write_text("cf71f1cf7576")
        result = self.run_checker()
        self.assert_fail(result, "460")

    def test_missing_build_id_is_rejected(self):
        (self.staging / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/build_id.txt").unlink()
        result = self.run_checker()
        self.assert_fail(result, "build_id")

    def test_local_build_id_is_rejected(self):
        (self.staging / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/build_id.txt").write_text("local")
        result = self.run_checker()
        self.assert_fail(result, "12-character")

    def test_wrong_build_id_is_rejected(self):
        (self.staging / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/build_id.txt").write_text("ffffffffffff")
        result = self.run_checker("--build-id", self.build_id)
        self.assert_fail(result, "build_id")

    def test_missing_internal_vulkan_program_is_rejected(self):
        (self.staging / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/vulkan/7441.spv").unlink()
        result = self.run_checker()
        self.assert_fail(result, "7441")

    def test_missing_vulkan_manifest_row_is_rejected(self):
        path = self.staging / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/vulkan/programs.tsv"
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        lines = [line for line in lines if not line.startswith("7441\t")]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        result = self.run_checker()
        self.assert_fail(result, "7400-7482")

    def test_extra_vulkan_program_is_rejected(self):
        vulkan = self.staging / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/vulkan"
        payload = package_fixture.spirv(7483)
        (vulkan / "7483.spv").write_bytes(payload)
        with (vulkan / "programs.tsv").open("a", encoding="utf-8") as stream:
            stream.write(f"7483\t{package_fixture.sha256(payload)}\t{len(payload)}\n")
        result = self.run_checker()
        self.assert_fail(result, "7483")

    def test_duplicate_vulkan_program_is_rejected(self):
        path = self.staging / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/vulkan/programs.tsv"
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        lines.append(next(line for line in lines if line.startswith("7441\t")))
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        result = self.run_checker()
        self.assert_fail(result, "duplicate")

    def test_substituted_vulkan_program_is_rejected(self):
        vulkan = self.staging / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/vulkan"
        (vulkan / "7441.spv").write_bytes((vulkan / "7400.spv").read_bytes())
        result = self.run_checker()
        self.assert_fail(result, "SHA-256")

    def test_compiled_identity_mismatch_is_rejected(self):
        dll = self.staging / "custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.dll"
        package_fixture.make_pe(dll, package_fixture.export_names(REPO), embedded_id="cf71f1cf7576")
        result = self.run_checker("--build-id", self.build_id)
        self.assert_fail(result, "compiled XEFG_BUILD_ID")

    def test_origin_hashes_match(self):
        origin = self.make_origin()
        result = self.run_checker("--build-id", self.build_id, "--origin", str(origin))
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assertIn("origin/staging", result.stdout)

    def test_origin_binary_swap_is_rejected(self):
        origin = self.make_origin()
        dll = self.staging / "custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.dll"
        dll.write_bytes(dll.read_bytes() + b"swapped")
        result = self.run_checker("--build-id", self.build_id, "--origin", str(origin))
        self.assert_fail(result, "origin")

    def test_hash_mismatch_is_rejected(self):
        path = self.staging / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/wmma/dot4_split/wmma_00.dxbc"
        data = bytearray(path.read_bytes())
        data[40] ^= 0xFF
        path.write_bytes(data)
        result = self.run_checker()
        self.assert_fail(result, "SHA-256")

    def test_duplicate_alias_is_rejected(self):
        path = self.staging / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/vulkan/coopmat/coopmat_programs.tsv"
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        lines.append(lines[1])
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        result = self.run_checker()
        self.assert_fail(result, "duplicate")

    def test_bad_loader_is_rejected(self):
        (self.staging / "plugins/dlssg_to_xefg_loader.asi").write_text("not a PE\n")
        result = self.run_checker()
        self.assert_fail(result, "not a PE")

    def test_vulkan_runtime_absent_from_log_is_rejected(self):
        self.log.write_text("Vulkan runtime: NOT built, no Vulkan headers were found.\n")
        result = self.run_checker()
        self.assert_fail(result, "NOT built")

    def test_contradictory_vulkan_runtime_log_is_rejected(self):
        self.log.write_text("Vulkan runtime: built in\nVulkan runtime: NOT built\n")
        result = self.run_checker()
        self.assert_fail(result, "contradictory")

    def test_missing_log_is_reported_unverified(self):
        result = self.run_checker("--build-id", self.build_id, include_log=False)
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assertIn("NÃO VERIFICADO", result.stdout)

    def test_stale_manifest_is_rejected(self):
        manifest = self.root / "manifest.json"
        first = self.run_checker("--build-id", self.build_id, "--write-manifest", str(manifest))
        self.assertEqual(first.returncode, 0, msg=first.stdout + first.stderr)
        self.assertTrue(manifest.is_file())
        same = self.run_checker("--build-id", self.build_id, "--manifest", str(manifest))
        self.assertEqual(same.returncode, 0, msg=same.stdout + same.stderr)
        (self.staging / "README-VI.md").write_text("changed after manifest\n")
        stale = self.run_checker("--build-id", self.build_id, "--manifest", str(manifest))
        self.assert_fail(stale, "differs")

    def test_manifest_collision_is_rejected_without_overwriting(self):
        manifest = self.root / "manifest.json"
        first = self.run_checker("--build-id", self.build_id, "--write-manifest", str(manifest))
        self.assertEqual(first.returncode, 0, msg=first.stdout + first.stderr)
        before = manifest.read_bytes()
        collision = self.run_checker("--build-id", self.build_id,
                                     "--manifest", str(manifest), "--write-manifest", str(manifest))
        self.assert_usage(collision, "different files")
        self.assertEqual(manifest.read_bytes(), before)

    def test_manifest_is_compared_before_writing(self):
        reference = self.root / "reference.json"
        output = self.root / "output.json"
        first = self.run_checker("--build-id", self.build_id, "--write-manifest", str(reference))
        self.assertEqual(first.returncode, 0, msg=first.stdout + first.stderr)
        before = reference.read_bytes()
        (self.staging / "README-VI.md").write_text("changed before compare/write\n")
        stale = self.run_checker("--build-id", self.build_id, "--manifest", str(reference),
                                 "--write-manifest", str(output))
        self.assert_fail(stale, "differs")
        self.assertEqual(reference.read_bytes(), before)
        self.assertFalse(output.exists())

    def test_manifest_is_written_after_a_successful_compare(self):
        reference = self.root / "reference.json"
        output = self.root / "output.json"
        first = self.run_checker("--build-id", self.build_id, "--write-manifest", str(reference))
        self.assertEqual(first.returncode, 0, msg=first.stdout + first.stderr)
        result = self.run_checker("--build-id", self.build_id, "--manifest", str(reference),
                                  "--write-manifest", str(output))
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assertTrue(output.is_file())
        self.assertEqual(output.read_bytes(), reference.read_bytes())


if __name__ == "__main__":
    unittest.main()
