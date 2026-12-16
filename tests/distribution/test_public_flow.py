# SPDX-License-Identifier: GPL-3.0-or-later
"""Public-flow, build tooling and privacy tests independent of private paths."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
import build_distribution as build  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture_utils import (  # noqa: E402
    BUILD_ID_REL, DEFAULT_BUILD_ID, LOADER_REL, PROVIDER_REL, make_pe,
    run_cli, snapshot_tree, write_payload,
)


class PublicFlowTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="xefg-public-flow-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.home = self.root / "anonymous-home"
        self.home.mkdir()

    def test_anonymous_environment_without_credentials_works_readonly(self):
        home_before = snapshot_tree(self.home)
        for args in (("--version",), ("--help",), ("--doctor",)):
            result = run_cli(*args, home=self.home)
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assertEqual(snapshot_tree(self.home), home_before)
        doctor = run_cli("--doctor", home=self.home)
        self.assertNotIn("token", doctor.stdout.lower())
        self.assertIn("Payload: não incluído", doctor.stdout)

    def test_tools_have_no_network_client_imports(self):
        files = [REPO / "tools/install.py", REPO / "tools/verify_install.py",
                 REPO / "tools/prepare_local_deps.py", REPO / "tools/build_distribution.py",
                 REPO / "tools/check_distribution.py"]
        forbidden = re.compile(r"^\s*(?:import|from)\s+(urllib|http\.client|requests|socket|ftplib)\b",
                               re.M)
        for path in files:
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(forbidden.search(text), msg=f"network import in {path.name}")
            self.assertNotIn("curl | bash", text)

    def test_build_runtime_manifest_rules_and_unknown_rejection(self):
        components = build.load_components(REPO)
        staging = self.root / "staging"
        files = {
            PROVIDER_REL: make_pe(embedded_id=DEFAULT_BUILD_ID),
            LOADER_REL: make_pe(),
            BUILD_ID_REL: DEFAULT_BUILD_ID.encode("ascii"),
            "custom/XeMFG XMX/dlssg/LICENSE": b"license\n",
            "custom/XeMFG XMX/dlssg/xefg_mfg_programs/programs.tsv": b"manifest\n",
            "custom/XeMFG XMX/dlssg/xefg_mfg_programs/34510306390392534204181.dxil": b"DXBCfixture\n",
            "custom/XeMFG XMX/dlssg/xefg_mfg_programs/vulkan/7400.spv": b"spv\n",
            "custom/XeMFG XMX/dlssg/xefg_mfg_programs/wmma/aa016078.dxbc": b"dxbc\n",
            "custom/XeMFG XMX/dlssg/xefg_mfg_programs/vulkan/coopmat/L_x.spv": b"spv\n",
        }
        for rel, data in files.items():
            path = staging / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (staging / "README-VI.md").write_text("ignored root doc\n", encoding="utf-8")
        manifest, ignored = build.build_manifest_from_staging(
            staging, "0.2.0-rdna2", DEFAULT_BUILD_ID, components, REPO, mark_mfg_unlocker=True)
        self.assertEqual(ignored, ["README-VI.md"])
        by_path = {entry["path"]: entry for entry in manifest["files"]}
        self.assertEqual(by_path[PROVIDER_REL]["role"], "provider_dll")
        self.assertEqual(by_path[PROVIDER_REL]["category"], "A")
        self.assertEqual(by_path[BUILD_ID_REL]["role"], "build_id")
        self.assertEqual(by_path["custom/XeMFG XMX/dlssg/xefg_mfg_programs/34510306390392534204181.dxil"]["source"],
                         "mfg_unlocker")
        self.assertEqual(by_path["custom/XeMFG XMX/dlssg/xefg_mfg_programs/wmma/aa016078.dxbc"]["category"], "C")
        report = build.summary_report(manifest, components)
        self.assertTrue(report["publishable"])
        self.assertEqual(report["blocking_category_e_count"], 0)
        self.assertEqual(report["files_by_category"]["E"], 3)

        # Without marking MFG-Unlocker files as local, category E files in payload block publication.
        manifest_unmarked, _ = build.build_manifest_from_staging(
            staging, "0.2.0-rdna2", DEFAULT_BUILD_ID, components, REPO, mark_mfg_unlocker=False)
        report_unmarked = build.summary_report(manifest_unmarked, components)
        self.assertFalse(report_unmarked["publishable"])
        self.assertEqual(report_unmarked["blocking_category_e_count"], 3)

        # Unknown/unclassified file must be rejected rather than silently packed.
        (staging / "unexpected.bin").write_bytes(b"x")
        with self.assertRaises(build.BuildError):
            build.build_manifest_from_staging(
                staging, "0.2.0-rdna2", DEFAULT_BUILD_ID, components, REPO)

    def test_runtime_candidate_split_payload_writes_manifest_and_checksums(self):
        components = build.load_components(REPO)
        staging = self.root / "staging-split"
        files = {
            PROVIDER_REL: make_pe(embedded_id=DEFAULT_BUILD_ID),
            LOADER_REL: make_pe(),
            BUILD_ID_REL: DEFAULT_BUILD_ID.encode("ascii"),
            "custom/XeMFG XMX/dlssg/LICENSE": b"license\n",
            "custom/XeMFG XMX/dlssg/xefg_mfg_programs/programs.tsv": b"manifest\n",
            "custom/XeMFG XMX/dlssg/xefg_mfg_programs/34510306390392534204181.dxil": b"DXBCfixture\n",
        }
        for rel, data in files.items():
            path = staging / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        output = self.root / "runtime-out"
        summary = build.build_runtime_candidate(
            staging, output, "0.2.0-rdna2", DEFAULT_BUILD_ID,
            mark_mfg=True, omit_mfg=True, repo=REPO)
        self.assertEqual(summary["mfg_unlocker_files"], 2)  # programs.tsv + dxil
        manifest = json.loads((output / "payload/manifest.json").read_text(encoding="utf-8"))
        sources = {entry["path"]: entry["source"] for entry in manifest["files"]}
        self.assertEqual(sources["custom/XeMFG XMX/dlssg/xefg_mfg_programs/programs.tsv"], "mfg_unlocker")
        self.assertFalse((output / "payload/custom/XeMFG XMX/dlssg/xefg_mfg_programs/programs.tsv").exists())
        self.assertTrue((output / "SHA256SUMS").is_file())
        rep = json.loads((output / "redistribution-report.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["blocking_category_e_count"], 0)
        self.assertTrue(rep["publishable"])

    def test_candidate_metadata_has_no_personal_paths(self):
        text = (REPO / "packaging/components.json").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"/home/(?!user\b|username\b|<user>|example\b|FICTICIO\b)[a-zA-Z0-9._-]+(?:/|\b)", text))
        self.assertIsNone(re.search(r"[A-Za-z]:\\Users\\(?!user\b|username\b|<user>|Public\b)[a-zA-Z0-9._-]+", text, re.I))


if __name__ == "__main__":
    unittest.main()
