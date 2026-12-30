# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for RX 6950 XT Personal Edition 1.0 RC1 metadata, offline kit and packaging."""
from __future__ import annotations

import hashlib
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

import importlib.util  # noqa: E402
import build_personal_edition as bpe  # noqa: E402
import install  # noqa: E402


def _load_pkg_module():
    spec = importlib.util.spec_from_file_location("package_linux", REPO / "tools/package-linux.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _fake_pe32plus(marker: str) -> bytes:
    buf = bytearray(0x200)
    buf[0:2] = b"MZ"
    struct.pack_into("<I", buf, 0x3C, 0x80)
    buf[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", buf, 0x84, 0x8664)  # AMD64
    struct.pack_into("<H", buf, 0x94, 0xF0)    # SizeOfOptionalHeader
    struct.pack_into("<H", buf, 0x98, 0x20B)   # PE32+
    payload = marker.encode("ascii") + b"\0"
    buf[0x1A0:0x1A0 + len(payload)] = payload
    return bytes(buf)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class PersonalEditionTest(unittest.TestCase):
    def test_build_id_regex_accepts_personal_and_rejects_invalid(self):
        for ok in ("a49395349936", "m5rx6950b", "rc1_rx6950", "personal-1"):
            self.assertRegex(ok, install.BUILD_ID_RE)
        for bad in ("XYZ", "M5RX6950B", "a", "../evil", "bad id", "12345"):
            self.assertIsNone(install.BUILD_ID_RE.fullmatch(bad), msg=f"should reject {bad!r}")

    def test_personal_recommendation_readonly_unknown_gpu(self):
        env = {
            "gpu": {"reference_found": False, "cards": []},
            "session": {"type": "x11", "wayland_display_set": False, "kde": False},
            "platform": {"distro": "Other Linux"},
            "vulkan": {"devices": []},
            "presentation_policy": {
                "optiscaler": [{"path": "/tmp/OptiScaler", "multiplier": 2, "overlap": "aftercapture"}]
            },
        }
        rec = install.build_personal_recommendation(env)
        self.assertTrue(rec["read_only"])
        self.assertFalse(rec["applies_changes"])
        self.assertFalse(rec["reference_gpu_detected"])
        self.assertEqual(rec["fallback_profile"], "stock")
        fields = {d["field"] for d in rec["environment_differences"]}
        self.assertTrue({"gpu", "vulkan_driver", "distro", "session", "desktop"} <= fields)
        ini_fields = {d["field"] for d in rec["optiscaler_differences"]}
        self.assertEqual(ini_fields, {"multiplier", "overlap"})

    def test_personal_recommendation_matches_rx6950xt_wayland(self):
        env = {
            "gpu": {"reference_found": True, "cards": [{"vendor": "1002", "device": "73a5"}]},
            "session": {"type": "wayland", "wayland_display_set": True, "kde": True},
            "platform": {"distro": "CachyOS Linux"},
            "vulkan": {"devices": [{"driverName": "radv", "driverInfo": "Mesa 26.3"}]},
            "presentation_policy": {
                "optiscaler": [{"path": "/tmp/OptiScaler", "multiplier": 3, "overlap": "auto"}]
            },
        }
        rec = install.build_personal_recommendation(env)
        self.assertTrue(rec["reference_gpu_detected"])
        self.assertEqual(rec["environment_differences"], [])
        self.assertEqual(rec["optiscaler_differences"], [])
        self.assertIn("não comprova VRR ativo", rec["vrr_note"])

    def test_build_and_verify_offline_kit_with_fixture_deps(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ed = root / "edition-m5"
            progs = root / "programs"
            kit = root / "kit"
            ed.mkdir()
            progs.mkdir()

            dll = _fake_pe32plus("m5rx6950b")
            asi = _fake_pe32plus("loader")
            (ed / "dlssg_to_xefg_intel_is_better.dll").write_bytes(dll)
            (ed / "dlssg_to_xefg_loader.asi").write_bytes(asi)
            (ed / "build_id.txt").write_text("m5rx6950b\n", encoding="ascii")
            commit = "059743e5b9ce1d24dbfd97edf3cae6bfec822a38"
            (ed / "source_commit.txt").write_text(commit + "\n", encoding="ascii")
            for lic in bpe.KIT_LICENSES:
                (ed / lic).write_text(f"license {lic}\n", encoding="utf-8")
            (ed / "README.md").write_text("fixture\n", encoding="utf-8")

            p1 = b"prog-data-1"
            p2 = b"prog-data-2"
            (progs / "123456.dxil").write_bytes(p1)
            (progs / "vulkan").mkdir()
            (progs / "vulkan/7400.spv").write_bytes(p2)
            (ed / "mfg_programs.sha256").write_text(
                f"{_sha256(p1)}  ./123456.dxil\n{_sha256(p2)}  ./vulkan/7400.spv\n",
                encoding="utf-8",
            )
            sums = []
            for p in sorted(ed.iterdir()):
                if p.is_file():
                    sums.append(f"{_sha256(p.read_bytes())}  {p.name}")
            (ed / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")

            res = bpe.build_kit(
                ed, progs, kit,
                expected_build_id="m5rx6950b",
                expected_commit=commit,
                expected_programs_count=2,
            )
            self.assertEqual(res["payload_files"], 7)
            self.assertEqual(res["external_deps_files"], 2)
            # External programs must NOT be copied into the kit
            self.assertFalse(list(kit.rglob("*.dxil")))
            self.assertFalse(list(kit.rglob("*.spv")))
            ver = bpe.verify_kit(kit, progs)
            self.assertTrue(ver["ok"])
            self.assertEqual(ver["build_id"], "m5rx6950b")

            # Tamper with marker/file must fail verification
            (kit / "build_id.txt").write_text("tampered\n", encoding="ascii")
            with self.assertRaises(bpe.PersonalKitError):
                bpe.verify_kit(kit)

    def test_package_linux_personal_does_not_replace_generic(self):
        mod = _load_pkg_module()
        _, pkgver, *_ = mod._pkg_metadata("personal-rx6950xt")
        pb = mod._pkgbuild(pkgver, 1, "0" * 64, "0" * 40, edition="personal-rx6950xt")
        self.assertIn("pkgname=xefg-rdna2-rx6950xt-personal", pb)
        self.assertIn(f"pkgver={pkgver}", pb)
        self.assertNotIn("replaces=", pb)
        self.assertNotIn("provides=", pb)
        self.assertNotIn("conflicts=", pb)
        self.assertIn("/usr/bin/xefg-rdna2-rx6950xt-gui", pb)
        self.assertIn("/usr/bin/xefg-rdna2-rx6950xt-install", pb)
        self.assertIn("xefg-rdna2-rx6950xt-gui.desktop", pb)
        self.assertIn("NOTICE.md", pb)


if __name__ == "__main__":
    unittest.main()
