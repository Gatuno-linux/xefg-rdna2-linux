# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for local dependency preparation helpers and negative paths."""
from __future__ import annotations

import json
import os
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
import prepare_local_deps as prep  # noqa: E402


class LocalDepsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="xefg-deps-test-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_input_copy_modules_match_public_manifest(self):
        modules = prep.input_copy_modules(REPO)
        self.assertEqual(len(modules), 3)
        external = json.loads((REPO / "external-sha256.json").read_text(encoding="utf-8"))
        for index, data in enumerate(modules):
            rel = f"third_party/xefg_mfg_programs/vulkan/input_copy_{index}.spv"
            self.assertEqual(prep.sha256_bytes(data), external[rel])
            self.assertEqual(data[:4], prep.SPIRV_MAGIC)
            self.assertEqual(len(data) % 4, 0)

    def test_pe_resource_parser_rejects_invalid_input(self):
        with self.assertRaises(prep.PrepareError):
            prep.pe_rcdata_resources(b"not a pe")
        with self.assertRaises(prep.PrepareError):
            prep.pe_rcdata_resources(b"MZ")
        with self.assertRaises(prep.PrepareError):
            prep.pe_rcdata_resources(b"MZ" + b"\0" * 0x100)

    def test_wrong_mfg_unlocker_files_rejected_without_output(self):
        out = self.root / "out"
        missing = self.root / "missing.zip"
        with self.assertRaises(prep.PrepareError):
            prep.prepare_from_mfg_unlocker(missing, out, REPO)
        wrong_dll = self.root / "MFGUnlocker.dll"
        wrong_dll.write_bytes(b"not the pinned dll")
        with self.assertRaises(prep.PrepareError) as ctx:
            prep.prepare_from_mfg_unlocker(wrong_dll, out, REPO)
        self.assertIn("hash differs", str(ctx.exception))
        self.assertFalse(out.exists())
        wrong_zip = self.root / "MFGUnlocker-v1.7.3.zip"
        with zipfile.ZipFile(wrong_zip, "w") as archive:
            archive.writestr("MFGUnlocker.dll", b"wrong")
        with self.assertRaises(prep.PrepareError) as ctx:
            prep.prepare_from_mfg_unlocker(wrong_zip, out, REPO)
        self.assertIn("ZIP hash differs", str(ctx.exception))
        self.assertFalse(out.exists())

    def test_load_mfg_unlocker_dll_rejects_missing(self):
        with self.assertRaises(prep.PrepareError):
            prep.load_mfg_unlocker_dll(self.root / "missing")

    def test_synthetic_pe_without_pinned_manifest_is_rejected(self):
        # Build a tiny PE32+ with a resource-like header but no pinned resources.
        data = bytearray(0x400)
        data[0:2] = b"MZ"
        struct.pack_into("<I", data, 0x3C, 0x80)
        data[0x80:0x84] = b"PE\0\0"
        struct.pack_into("<HHIIIHH", data, 0x84, 0x8664, 1, 0, 0, 0, 0xF0, 0x2022)
        struct.pack_into("<H", data, 0x98, 0x20B)
        # No resource directory: parser should reject cleanly.
        with self.assertRaises(prep.PrepareError):
            prep.pe_rcdata_resources(bytes(data))

    @unittest.skipUnless(os.environ.get("XEFG_TEST_MFG_UNLOCKER"),
                         "set XEFG_TEST_MFG_UNLOCKER to an official MFGUnlocker-v1.7.3.zip for lab extraction test")
    def test_lab_extraction_from_official_mfg_release(self):
        official = Path(os.environ["XEFG_TEST_MFG_UNLOCKER"])
        output = self.root / "xefg_mfg_programs"
        summary = prep.prepare_from_mfg_unlocker(official, output, REPO)
        self.assertEqual(summary["dxil"], 54)
        self.assertEqual(summary["spv"], 83)
        self.assertEqual(summary["input_copy"], 3)
        self.assertEqual(summary["fatbin"], 1)
        self.assertEqual((output / "programs.tsv").read_bytes().__len__(), 4825)
        external = json.loads((REPO / "external-sha256.json").read_text(encoding="utf-8"))
        for rel, expected in external.items():
            if rel.endswith(".spv"):
                candidate = output / "vulkan" / rel.rsplit("/", 1)[-1]
                self.assertEqual(prep.sha256_file(candidate), expected, msg=rel)


if __name__ == "__main__":
    unittest.main()
