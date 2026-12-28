# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end and negative tests for the installer in disposable directories."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import stat
import struct
import sys
import tempfile
import unittest
from collections import namedtuple
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import install  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture_utils import (  # noqa: E402
    BUILD_ID_REL, DEFAULT_BUILD_ID, DEFAULT_VERSION, LOADER_REL, PROVIDER_REL,
    REPO, default_payload_files, make_optiscaler, make_pe, make_special_zip,
    run_cli, run_verifier, sha256_bytes, sha256_file, snapshot_tree,
    write_payload, zip_directory,
)


class InstallerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="xefg-dist-test-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()

    def make_pair(self, *, target_name="OptiScaler", with_user_files=True):
        target = self.root / target_name
        make_optiscaler(target)
        if with_user_files:
            (target / "user_game.ini").write_text("user game config\n", encoding="utf-8")
            (target / "custom" / "OutroProvedor").mkdir(parents=True, exist_ok=True)
            (target / "custom" / "OutroProvedor" / "keep.txt").write_text("other provider\n", encoding="utf-8")
            (target / "plugins").mkdir(parents=True, exist_ok=True)
            (target / "plugins" / "other_plugin.asi").write_bytes(b"other plugin bytes\n")
            user_notes = target / "custom" / "XeMFG XMX" / "dlssg" / "user_notes.txt"
            user_notes.parent.mkdir(parents=True, exist_ok=True)
            user_notes.write_text("user notes preserved\n", encoding="utf-8")
        payload = self.root / "payload-local cã"
        write_payload(payload)
        return target, payload

    def assert_rc(self, result, expected):
        self.assertEqual(result.returncode, expected,
                         msg=f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}")

    def test_adoption_preserves_unknown_files_through_lifecycle(self):
        target, payload = self.make_pair()
        folder = (target / PROVIDER_REL).parent
        (folder / "personal.ini").write_bytes(b"user config")
        (folder / "nested").mkdir()
        (folder / "nested/note.txt").write_bytes(b"keep")
        protected = snapshot_tree(target)
        # Partial manual installation without a build_id.txt
        (target / LOADER_REL).write_bytes((payload / LOADER_REL).read_bytes())
        newer = self.root / "newer"
        write_payload(newer, default_payload_files("abcdef012345"),
                      version="0.2.1-rdna2", build_id="abcdef012345")
        args = ("--install", "--adopt-existing", "--payload-dir", payload)
        before = snapshot_tree(target)
        for action in [(*args, "--dry-run"), args, ("--update", "--payload-dir", newer),
                       ("--rollback",), ("--verify",), ("--uninstall",)]:
            self.assert_rc(run_cli("--optiscaler-dir", target, *action, home=self.home), 0)
            current = snapshot_tree(target)
            if "--dry-run" in action:
                self.assertEqual(current, before)
            for rel, digest in protected.items():
                self.assertEqual(current.get(rel), digest, rel)
        self.assertEqual(snapshot_tree(target), protected)

    def test_partial_adoption_rollback_restores_manual_files(self):
        target, payload = self.make_pair()
        (target / PROVIDER_REL).write_bytes((payload / PROVIDER_REL).read_bytes())
        before = snapshot_tree(target)
        self.assert_rc(run_cli("--optiscaler-dir", target, "--install", "--adopt-existing",
                               "--payload-dir", payload, home=self.home), 0)
        self.assert_rc(run_cli("--optiscaler-dir", target, "--rollback", home=self.home), 0)
        self.assertEqual((target / PROVIDER_REL).read_bytes(), (payload / PROVIDER_REL).read_bytes())
        self.assertFalse((target / LOADER_REL).exists())
        current = snapshot_tree(target)
        for rel, digest in before.items():
            self.assertEqual(current.get(rel), digest, rel)

    def test_adoption_refuses_same_size_conflict(self):
        target, payload = self.make_pair()
        original = (payload / PROVIDER_REL).read_bytes()
        (target / PROVIDER_REL).write_bytes(b"!" + original[1:])
        before = snapshot_tree(target)
        for flags in [("--dry-run",), ()]:
            result = run_cli("--optiscaler-dir", target, "--install", "--adopt-existing",
                             "--payload-dir", payload, *flags, home=self.home)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("adoção recusada", result.stderr + result.stdout)
            self.assertEqual(snapshot_tree(target), before)

    def test_xess_exact_pe_identity(self):
        dll = self.root / "libxess_fg.dll"
        for version in ("1.3.1.78", "1.3.4.95"):
            valid = make_pe(version_text=version)
            dll.write_bytes(valid)
            self.assertEqual(install.validate_libxess(dll), version)
            for offset in (0x88, 0x98 + 56, 0x94):
                data = bytearray(valid)
                data[offset] ^= 0xff
                dll.write_bytes(data)
                with self.assertRaises(install.DistError):
                    install.validate_libxess(dll)
            dll.write_bytes(valid.replace(version.encode("utf-16le"),
                                          (version[:-2] + "99").encode("utf-16le")))
            with self.assertRaises(install.DistError):
                install.validate_libxess(dll)

    def test_help_version_doctor_nonauth_and_no_writes(self):
        result = run_cli("--help", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("--doctor", result.stdout)
        self.assertIn("--rollback", result.stdout)
        result = run_cli("--version", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("0.2.0-rdna2", result.stdout)
        before = snapshot_tree(self.home)
        result = run_cli("--doctor", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("diagnóstico", result.stdout)
        self.assertIn("Payload: não incluído", result.stdout)
        self.assertIn("OptiScaler.ini", result.stdout)
        self.assertNotIn("token", result.stdout.lower())
        self.assertEqual(snapshot_tree(self.home), before)

    def test_no_args_noninteractive_does_not_modify(self):
        result = run_cli(home=self.home, stdin_data="")
        self.assert_rc(result, 0)
        self.assertIn("Nenhuma alteração", result.stdout)
        self.assertEqual(snapshot_tree(self.home), {})
        target = self.root / "Opti"
        make_optiscaler(target)
        before = snapshot_tree(target)
        result = run_cli("--optiscaler-dir", target, home=self.home, stdin_data="")
        self.assert_rc(result, 0)
        self.assertEqual(snapshot_tree(target), before)

    def test_doctor_xdg_steam_library_and_safe_overrides(self):
        data = self.home / "custom-data"
        config = self.home / "custom-config"
        (config / "faugus-launcher").mkdir(parents=True)
        steam = data / "Steam/steamapps"
        steam.mkdir(parents=True)
        library = self.root / "Extra Steam"
        game = library / "steamapps/common/Game/OptiScaler"
        game.mkdir(parents=True)
        (game / "OptiScaler.ini").write_text("[Test]")
        (steam / "libraryfolders.vdf").write_text(f'"libraryfolders"\n{{\n "path" "{library}"\n}}')
        env = {"XDG_DATA_HOME": str(data), "XDG_CONFIG_HOME": str(config),
               "XDG_CURRENT_DESKTOP": "KDE", "VKD3D_CONFIG": "private-data",
               "PROTON_ENABLE_WAYLAND": "1"}
        result = run_cli("--doctor", home=self.home, extra_env=env)
        self.assert_rc(result, 0)
        for item in ("Kernel:", "KDE: True", "PROTON_ENABLE_WAYLAND=1", "faugus=sim", "Extra Steam"):
            self.assertIn(item, result.stdout)
        self.assertNotIn("private-data", result.stdout)
        self.assert_rc(run_cli("--doctor", "--payload-dir", self.root / "missing", home=self.home), 1)
        report = self.root / "report"
        report.symlink_to(game / "OptiScaler.ini")
        self.assert_rc(run_cli("--doctor", "--report", report, home=self.home), 1)
        self.assertEqual((game / "OptiScaler.ini").read_text(), "[Test]")

    def test_list_games_steam_faugus_and_sanitization(self):
        steam_apps = self.home / ".local/share/Steam/steamapps"
        steam_game = steam_apps / "common/Game One"
        steam_opti = steam_game / "OptiScaler"
        steam_opti.mkdir(parents=True)
        (steam_opti / "OptiScaler.ini").write_text("[Test]\n", encoding="utf-8")
        (steam_apps / "appmanifest_123.acf").write_text(
            '"AppState"\n{\n "appid" "123"\n "name" "Game One"\n "installdir" "Game One"\n}\n',
            encoding="utf-8")
        faugus_dir = self.home / "Games/Faugus Game"
        faugus_dir.mkdir(parents=True)
        (faugus_dir / "game.exe").write_bytes(b"MZ")
        (faugus_dir / "OptiScaler.ini").write_text("[Test]\n", encoding="utf-8")
        faugus_data = self.home / ".local/share/faugus-launcher"
        faugus_data.mkdir(parents=True)
        (faugus_data / "games.json").write_text(json.dumps([
            {"gameid": "faugus-game", "title": "Faugus Game",
             "path": str(faugus_dir / "game.exe")},
            {"gameid": "missing", "title": "Missing Game",
             "path": str(self.home / "Games/Missing/game.exe")},
        ]), encoding="utf-8")
        before = snapshot_tree(self.home)
        result = run_cli("--list-games", "--json", home=self.home)
        self.assert_rc(result, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["version"], DEFAULT_VERSION)
        by_name = {item["name"]: item for item in payload["games"]}
        self.assertEqual(set(by_name), {"Game One", "Faugus Game"})
        self.assertTrue(by_name["Game One"]["has_optiscaler"])
        self.assertEqual(by_name["Game One"]["launcher"], "steam")
        self.assertEqual(by_name["Game One"]["appid"], "123")
        self.assertTrue(by_name["Faugus Game"]["has_optiscaler"])
        self.assertEqual(by_name["Faugus Game"]["launcher"], "faugus")
        self.assertTrue(by_name["Faugus Game"]["optiscaler_dir"].startswith("~/"))
        self.assertNotIn(str(self.home), result.stdout)
        self.assertEqual(snapshot_tree(self.home), before)
        text = run_cli("--list-games", home=self.home)
        self.assert_rc(text, 0)
        self.assertIn("Game One", text.stdout)
        self.assertIn("Faugus Game", text.stdout)
        self.assertEqual(snapshot_tree(self.home), before)
        empty_home = self.root / "empty-home"
        empty_home.mkdir()
        empty = run_cli("--list-games", home=empty_home)
        self.assert_rc(empty, 0)
        self.assertIn("Nenhum jogo", empty.stdout)

    def test_doctor_json_aliases_and_export_report(self):
        data = {"XEFG_VK_GENERATED_BIAS_US": "2000", "XEFG_VK_PACING": "force",
                "VKD3D_CONFIG": "private-data"}
        for args in (("--doctor", "--json"), ("--detect", "--json"), ("--diagnose", "--json")):
            result = run_cli(*args, home=self.home, extra_env=data)
            self.assert_rc(result, 0)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["version"], DEFAULT_VERSION)
            self.assertFalse(payload["payload_available"])
            self.assertIn("environment", payload)
            env = payload["environment"]
            self.assertNotIn("optiscaler_objects", env)
            self.assertEqual(env["overrides"]["XEFG_VK_GENERATED_BIAS_US"], "2000")
            self.assertEqual(env["overrides"]["XEFG_VK_PACING"], "force")
            self.assertEqual(env["overrides"]["VKD3D_CONFIG"], "definida")
            self.assertNotIn(str(self.home), result.stdout)
        result = run_cli("--list-profiles", "--json", home=self.home)
        self.assert_rc(result, 0)
        profiles = json.loads(result.stdout)["profiles"]
        self.assertIn("hybrid7", profiles)
        self.assertIn("stock", profiles)
        text = run_cli("--list-profiles", home=self.home)
        self.assert_rc(text, 0)
        self.assertIn("0x1C238", text.stdout)
        report = self.root / "doctor.json"
        exported = run_cli("--doctor", "--json", "--export-report", report, home=self.home)
        self.assert_rc(exported, 0)
        self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["version"], DEFAULT_VERSION)
        self.assert_rc(run_cli("--doctor", "--export-report", report, home=self.home), 1)
        self.assert_rc(run_cli("--doctor", "--report", report, "--export-report", self.root / "x",
                               home=self.home), 2)

    def test_status_is_read_only_and_reports_degraded(self):
        target, payload = self.make_pair()
        before = snapshot_tree(target)
        result = run_cli("--status", "--optiscaler-dir", target, "--json", home=self.home)
        self.assert_rc(result, 0)
        item = json.loads(result.stdout)["installations"][0]
        self.assertEqual(item["status"], "not_installed")
        self.assertFalse(item["managed"])
        self.assertEqual(snapshot_tree(target), before)
        self.assert_rc(run_cli("--optiscaler-dir", target, "--install", "--payload-dir", payload,
                               home=self.home), 0)
        result = run_cli("--status", "--optiscaler-dir", target, "--json", home=self.home)
        self.assert_rc(result, 0)
        item = json.loads(result.stdout)["installations"][0]
        self.assertEqual(item["status"], "ok")
        self.assertEqual(item["version"], DEFAULT_VERSION)
        self.assertEqual(item["file_count"], len(default_payload_files()))
        (target / LOADER_REL).write_bytes(b"changed")
        before_degraded = snapshot_tree(target)
        result = run_cli("--status", "--optiscaler-dir", target, "--json", home=self.home)
        self.assert_rc(result, 1)
        item = json.loads(result.stdout)["installations"][0]
        self.assertEqual(item["status"], "degraded")
        self.assertTrue(item["problems"])
        self.assertEqual(snapshot_tree(target), before_degraded)
        verify = run_cli("--verify", "--optiscaler-dir", target, "--json", home=self.home)
        self.assert_rc(verify, 1)
        report = json.loads(verify.stdout)
        self.assertEqual(report["action"], "verify")
        self.assertTrue(report["errors"])

    def test_doctor_with_payload_and_optiscaler(self):
        target, payload = self.make_pair()
        before = snapshot_tree(target)
        result = run_cli("--doctor", "--optiscaler-dir", target,
                         "--payload-dir", payload, home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("Payload: local válido", result.stdout)
        self.assertIn("OptiScaler.ini", result.stdout)
        self.assertEqual(snapshot_tree(target), before)

    def test_doctor_reports_optiscaler_overlap_readonly(self):
        target, payload = self.make_pair()
        ini = target / "OptiScaler.ini"
        ini.write_text("[Plugins]\nLoadAsiPlugins=true\n\n[FrameGen]\nOverlap = auto\n"
                       "[Mod]\nOverlap = outro\n", encoding="utf-8")
        before = snapshot_tree(target)
        result = run_cli("--doctor", "--optiscaler-dir", target, "--payload-dir", payload,
                         "--json", home=self.home)
        self.assert_rc(result, 0)
        env = json.loads(result.stdout)["environment"]
        explicit = next(c for c in env["optiscaler_candidates"] if c["origin"] == "explicit")
        self.assertEqual(explicit["framegen_overlap"], "auto")
        self.assertIsNone(explicit["framegen_multiplier"])
        policy = json.loads(result.stdout)["presentation_policy"]
        self.assertFalse(policy["applied"])
        self.assertFalse(policy["limits_auto_applied"])
        self.assertEqual(policy["optiscaler"][0]["status"], "unknown")
        self.assertEqual(snapshot_tree(target), before)
        ini.write_text(
            "[FrameGen]\nOverlap = aftercapture ; experimental\n"
            "[DLSSG]\nOverrideInterpolationCount = 1\n"
            "[V-Sync]\nVulkanPresentMode = 2\n", encoding="utf-8")
        before = snapshot_tree(target)
        text = run_cli("--doctor", "--optiscaler-dir", target, "--payload-dir", payload,
                       "--json", home=self.home)
        self.assert_rc(text, 0)
        payload_json = json.loads(text.stdout)
        explicit = next(c for c in payload_json["environment"]["optiscaler_candidates"]
                        if c["origin"] == "explicit")
        self.assertEqual(explicit["framegen_overlap"], "aftercapture")
        self.assertEqual(explicit["framegen_multiplier"], 2)
        self.assertEqual(explicit["vulkan_present_mode"], "fifo")
        entry = payload_json["presentation_policy"]["optiscaler"][0]
        self.assertEqual(entry["status"], "experimental-candidate")
        self.assertTrue(any("Stock +7,4%" in r for r in entry["recommendations"]))
        plain = run_cli("--doctor", "--optiscaler-dir", target, "--payload-dir", payload,
                        home=self.home)
        self.assert_rc(plain, 0)
        self.assertIn("Overlap=aftercapture", plain.stdout)
        self.assertIn("FG≈2×", plain.stdout)
        self.assertIn("candidato experimental", plain.stdout)
        self.assertEqual(snapshot_tree(target), before)
        ini.write_text("[FrameGen]\nOverlap = aftercapture\n[DLSSG]\nOverrideInterpolationCount = 2\n",
                       encoding="utf-8")
        result = run_cli("--doctor", "--optiscaler-dir", target, "--payload-dir", payload,
                         "--json", home=self.home)
        self.assert_rc(result, 0)
        entry = json.loads(result.stdout)["presentation_policy"]["optiscaler"][0]
        self.assertEqual(entry["multiplier"], 3)
        self.assertEqual(entry["status"], "incompatible")
        ini.write_text("[FrameGen]\nOverlap = off\n[DLSSG]\nOverrideInterpolationCount = 2\n",
                       encoding="utf-8")
        result = run_cli("--doctor", "--optiscaler-dir", target, "--payload-dir", payload,
                         "--json", home=self.home)
        self.assert_rc(result, 0)
        entry = json.loads(result.stdout)["presentation_policy"]["optiscaler"][0]
        self.assertEqual(entry["status"], "info")
        self.assertTrue(any("179 FPS" in r for r in entry["recommendations"]))
        self.assertEqual(install.read_framegen_overlap(ini), "off")
        self.assertEqual(install.derive_fg_multiplier({"xefg.interpolationcount": "2"}), (3, "xefg.interpolationcount"))
        self.assertEqual(install.derive_fg_multiplier({"dlssg.overrideinterpolationcount": "auto"}), (None, None))
        ini.write_text("[Outro]\nOverlap = aftercapture\n", encoding="utf-8")
        self.assertIsNone(install.read_framegen_overlap(ini))

    def test_doctor_vkd3d_handoff_diagnostics_readonly(self):
        game = self.root / "game"
        game.mkdir()
        target = make_optiscaler(game / "OptiScaler")
        make_optiscaler(target)
        header = struct.pack("<IIIIQQ", 0x04534B56, 0x1002, 0x73A5, 0,
                             0x91320C71A02FCD80, 0xF8DD703D87B65E9E) + b"\0" * 16
        cache = game / "vkd3d-proton.cache"
        cache.write_bytes(header + b"\0" * 16)
        (game / "ffxvi_test.psol").write_bytes(b"PSOL fixture")
        logdir = game / "OptiScaler/custom/XeMFG XMX/dlssg"
        logdir.mkdir(parents=True, exist_ok=True)
        (logdir / "dlssg_to_xefg_intel_is_better.log").write_text(
            '[info] programs_build "state":"match","id":"fa83858f7f87"\n'
            '[info] wmma_rdna2_profile "requested_profile":"hybrid7","effective_profile":"hybrid7","fallback_reason":"none"\n'
            '[info] wmma_rdna2_dispatch "profile":"hybrid7","official_hybrid7_executed":true\n',
            encoding="utf-8")
        handoff_log = self.root / "handoff.csv"
        handoff_log.write_text(
            "t_ns,phase,near,allow,conf,rem_us,cap_us,overdue_us,interval_us,pre_us,loop_us,waited_us,overshoot_us,outcome,seq_delta,engage,exit,fault\n"
            "1000,0,0,0,0,3000,200,0,0,0,0,0,0,0,0,0,0,0\n"
            "2000,1,1,1,4,30,200,0,6900,0,20,20,0,1,1,1,0,0\n",
            encoding="utf-8")
        before = snapshot_tree(game)
        env = {"XEFG_VKD3D_BLIT_HANDOFF_US": "200",
               "XEFG_VKD3D_BLIT_HANDOFF_ADAPTIVE": "4",
               "XEFG_VKD3D_HANDOFF_LOG": str(handoff_log)}
        result = run_cli("--doctor", "--json", "--game-dir", game,
                         "--optiscaler-dir", target, home=self.home, extra_env=env)
        self.assert_rc(result, 0)
        payload = json.loads(result.stdout)
        diag = payload["vkd3d_handoff"]
        self.assertTrue(diag["enabled"])
        self.assertEqual(diag["env"]["mode"], "4 (v2 por swapchain, confiança/grace/fault/rearme)")
        self.assertTrue(diag["cache_layers"]["vkd3d_global"][0]["vkd3d"]["known_ge_build"])
        self.assertTrue(diag["cache_layers"]["psol"])
        self.assertEqual(diag["game_log"]["effective_profile"], "hybrid7")
        self.assertEqual(diag["env"]["log"]["tail_waits"], 1)
        self.assertEqual(diag["env"]["log"]["last_phase"], 1)
        self.assertNotIn(str(self.home), result.stdout)
        self.assertEqual(snapshot_tree(game), before)
        invalid = run_cli("--doctor", "--json", "--game-dir", game,
                          "--optiscaler-dir", target, home=self.home,
                          extra_env={"XEFG_VKD3D_BLIT_HANDOFF_US": "200",
                                     "XEFG_VKD3D_BLIT_HANDOFF_ADAPTIVE": "2"})
        self.assert_rc(invalid, 0)
        inv = json.loads(invalid.stdout)["vkd3d_handoff"]
        self.assertFalse(inv["enabled"])
        self.assertFalse(inv["env"]["valid"])
        self.assertIn("não suportado", inv["env"]["reason"])

    def test_doctor_outside_reference_gpu_profile(self):
        sysfs = self.root / "fake-drm"
        device = sysfs / "card0" / "device"
        (device / "driver").mkdir(parents=True)
        (device / "vendor").write_text("0x1002\n", encoding="ascii")
        (device / "device").write_text("0x73bf\n", encoding="ascii")
        result = run_cli("--doctor", home=self.home,
                         extra_env={"XEFG_INSTALL_SYSFS_DRM": str(sysfs)})
        self.assert_rc(result, 0)
        self.assertIn("Nenhuma GPU de referência", result.stdout)
        self.assertIn("Stock", result.stdout)
        self.assertIn("não modifica OptiScaler.ini", result.stdout)
        self.assertIn("Hybrid7 experimental é ativado automaticamente", result.stdout)
        self.assertIn("XEFG_RDNA2_PROFILE=stock", result.stdout)
        (device / "device").write_text("0x164e", encoding="ascii")
        result = run_cli("--doctor", home=self.home,
                         extra_env={"XEFG_INSTALL_SYSFS_DRM": str(sysfs)})
        self.assert_rc(result, 0)
        self.assertNotIn("Hybrid7 experimental é ativado automaticamente", result.stdout)
        self.assertNotIn("XEFG_RDNA2_PROFILE=stock", result.stdout)
        self.assertEqual(snapshot_tree(self.home), {})

    def test_doctor_presentation_backend_detail_and_observed_classification(self):
        # 1. Separacao estatica: sessao Wayland com PROTON_ENABLE_WAYLAND=1 nao prova backend observado
        env_wl = {
            "XDG_SESSION_TYPE": "wayland",
            "XDG_CURRENT_DESKTOP": "KDE",
            "WAYLAND_DISPLAY": "wayland-1",
            "DISPLAY": ":0",
            "PROTON_ENABLE_WAYLAND": "1",
        }
        result = run_cli("--doctor", "--json", home=self.home, extra_env=env_wl)
        self.assert_rc(result, 0)
        payload = json.loads(result.stdout)
        detail = payload["presentation_backend_detail"]
        self.assertEqual(detail["detected_environment"]["session_type"], "wayland")
        self.assertEqual(detail["detected_environment"]["compositor"], "kwin_wayland")
        self.assertEqual(detail["requested_backend"]["backend"], "wayland_native")
        self.assertEqual(detail["requested_backend"]["proton_enable_wayland"], "1")
        self.assertEqual(detail["observed_backend"]["backend"], "unknown")
        self.assertEqual(detail["observed_backend"]["state"], "unknown")
        self.assertEqual(payload["presentation_policy"]["presentation_backend_detail"], detail)
        self.assertIn("Backend solicitado: wayland_native", payload["text"])
        self.assertIn("Backend observado: unknown", payload["text"])

        # 2. Classificacao pura de backend observado: verificado, fallback, gamescope e desconhecido
        ok_wl = install.classify_observed_backend(
            "wayland_native",
            modules=["/tmp/wine/winewayland.so"],
            vulkan_surfaces=["vkCreateWaylandSurfaceKHR"],
        )
        self.assertEqual(ok_wl["backend"], "wayland_native")
        self.assertEqual(ok_wl["state"], "verified")

        fb = install.classify_observed_backend(
            "wayland_native",
            modules=["/tmp/wine/winex11.so"],
            vulkan_surfaces=["vkCreateXcbSurfaceKHR"],
        )
        self.assertEqual(fb["backend"], "xwayland")
        self.assertEqual(fb["state"], "fallback")

        gs = install.classify_observed_backend(
            "gamescope",
            modules=["/tmp/wine/winex11.so"],
            vulkan_surfaces=["vkCreateXlibSurfaceKHR"],
            gamescope_active=True,
        )
        self.assertEqual(gs["backend"], "gamescope")
        self.assertEqual(gs["state"], "verified")

        unk = install.classify_observed_backend("wayland_native")
        self.assertEqual(unk["backend"], "unknown")
        self.assertEqual(unk["state"], "unknown")

    def test_doctor_igpu_dgpu_flatpak_faugus_and_no_secrets_read(self):
        sysfs = self.root / "dual-drm"
        for name, dev in (("card0", "0x164e"), ("card1", "0x73a5")):
            d = sysfs / name / "device"
            (d / "driver").mkdir(parents=True)
            (d / "vendor").write_text("0x1002\n", encoding="ascii")
            (d / "device").write_text(dev + "\n", encoding="ascii")
        (self.home / ".var/app/com.valvesoftware.Steam/.local/share/Steam").mkdir(parents=True)
        (self.home / ".var/app/io.github.Faugus.faugus-launcher").mkdir(parents=True)
        custom_data = self.home / "xdg-data"
        steam_native = custom_data / "Steam"
        steam_native.mkdir(parents=True)
        game = self.root / "game-ro"
        opti = game / "OptiScaler"
        opti.mkdir(parents=True)
        (opti / "OptiScaler.ini").write_text("[FrameGen]\nOverlap = auto\n", encoding="utf-8")
        secret_file = self.home / ".env"
        secret_file.write_text("SUPER_SECRET_TOKEN=must-not-appear\n", encoding="utf-8")
        before_opti = snapshot_tree(game)
        before_home = snapshot_tree(self.home)
        result = run_cli(
            "--doctor", "--json", "--optiscaler-dir", opti,
            home=self.home,
            extra_env={
                "XEFG_INSTALL_SYSFS_DRM": str(sysfs),
                "XDG_DATA_HOME": str(custom_data),
                "SECRET_API_KEY": "must-not-appear",
                "GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0",
            },
        )
        self.assert_rc(result, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(len(payload["environment"]["gpu"]["cards"]), 2)
        self.assertTrue(payload["environment"]["gpu"]["reference_found"])
        self.assertTrue(payload["environment"]["steam"]["native"])
        self.assertTrue(payload["environment"]["steam"]["flatpak"])
        self.assertTrue(payload["environment"]["launchers"]["faugus"])
        self.assertEqual(payload["presentation_backend_detail"]["requested_backend"]["backend"], "gamescope")
        self.assertIn("Múltiplas GPUs detectadas", payload["text"])
        self.assertNotIn("must-not-appear", result.stdout)
        self.assertEqual(snapshot_tree(game), before_opti)
        self.assertEqual(snapshot_tree(self.home), before_home)

    def test_optiscaler_absent(self):
        payload = self.root / "payload"
        write_payload(payload)
        missing = self.root / "nao-existe"
        result = run_cli("--optiscaler-dir", missing, "--payload-dir", payload,
                         "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("não encontrado", result.stderr)
        self.assertFalse(missing.exists())

    def test_optiscaler_incompatible_variants_refused_without_writes(self):
        cases = []

        target = self.root / "no-ini"
        make_optiscaler(target, with_ini=False)
        cases.append((target, "OptiScaler.ini não encontrado"))

        target = self.root / "no-libxess"
        make_optiscaler(target, with_libxess=False)
        cases.append((target, "libxess_fg.dll não encontrado"))

        target = self.root / "bad-version"
        make_optiscaler(target, libxess_version="9.9.9.1")
        cases.append((target, "incompatível"))

        target = self.root / "not-pe"
        make_optiscaler(target, libxess_bytes=b"this is not a PE file")
        cases.append((target, "PE válido"))

        target = self.root / "empty-ini"
        make_optiscaler(target)
        (target / "OptiScaler.ini").write_text("", encoding="utf-8")
        cases.append((target, "OptiScaler.ini vazio"))

        payload = self.root / "payload"
        write_payload(payload)
        for index, (target, needle) in enumerate(cases):
            with self.subTest(index=index, needle=needle):
                before = snapshot_tree(target)
                result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                                 "--install", home=self.home)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(needle, result.stderr + result.stdout)
                self.assertEqual(snapshot_tree(target), before)
                self.assertFalse((target / ".xefg-rdna2").exists())

    def test_install_verify_reinstall_uninstall_with_spaces_unicode_and_preservation(self):
        target_base = self.root / "Jogo Ção 日本語"
        target_base.mkdir()
        target, payload = self.make_pair(target_name="Jogo Ção 日本語/OptiScaler")
        protected = {
            "OptiScaler.ini": sha256_file(target / "OptiScaler.ini"),
            "libxess_fg.dll": sha256_file(target / "libxess_fg.dll"),
            "user_game.ini": sha256_file(target / "user_game.ini"),
            "custom/OutroProvedor/keep.txt": sha256_file(target / "custom/OutroProvedor/keep.txt"),
            "plugins/other_plugin.asi": sha256_file(target / "plugins/other_plugin.asi"),
            "custom/XeMFG XMX/dlssg/user_notes.txt": sha256_file(target / "custom/XeMFG XMX/dlssg/user_notes.txt"),
        }
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                         "--offline", "--install", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("Modo offline", result.stdout)
        self.assertIn("Instalação concluída", result.stdout)
        for rel, digest in protected.items():
            self.assertEqual(sha256_file(target / rel), digest, msg=rel)
        files = default_payload_files()
        for rel, data in files.items():
            self.assertEqual((target / rel).read_bytes(), data, msg=rel)
        state = json.loads((target / ".xefg-rdna2/state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["version"], DEFAULT_VERSION)
        self.assertEqual(state["build_id"], DEFAULT_BUILD_ID)
        self.assertEqual(set(state["files"]), set(files))

        result = run_cli("--optiscaler-dir", target, "--verify", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("Instalação íntegra", result.stdout)
        report = self.root / "verify-report.json"
        result = run_verifier("--optiscaler-dir", target, "--report", report, home=self.home)
        self.assert_rc(result, 0)
        report_data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(report_data["exit_code"], 0)
        self.assertEqual(report_data["version"], DEFAULT_VERSION)
        self.assertEqual(report_data["file_count"], len(files))

        state_before = (target / ".xefg-rdna2/state.json").read_bytes()
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                         "--install", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("já instalada", result.stdout)
        self.assertEqual((target / ".xefg-rdna2/state.json").read_bytes(), state_before)

        result = run_cli("--optiscaler-dir", target, "--uninstall", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("Desinstalação concluída", result.stdout)
        for rel in files:
            self.assertFalse((target / rel).exists(), msg=rel)
        self.assertFalse((target / ".xefg-rdna2").exists())
        for rel, digest in protected.items():
            self.assertEqual(sha256_file(target / rel), digest, msg=rel)
        result = run_cli("--optiscaler-dir", target, "--verify", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("nenhuma instalação", result.stdout + result.stderr)
        result = run_verifier("--optiscaler-dir", target, home=self.home)
        self.assertNotEqual(result.returncode, 0)
        result = run_cli("--optiscaler-dir", target, "--uninstall", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("nenhuma instalação", result.stdout + result.stderr)

    def test_verify_without_state_fails(self):
        target, _ = self.make_pair()
        result = run_cli("--optiscaler-dir", target, "--verify", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("nenhuma instalação", result.stdout + result.stderr)

    def test_missing_corrupt_and_extra_payload_files_no_partial(self):
        # Missing file referenced by manifest.
        target, payload = self.make_pair()
        (payload / "custom/XeMFG XMX/dlssg/LICENSE").unlink()
        before = snapshot_tree(target)
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                         "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ausente", result.stderr)
        self.assertEqual(snapshot_tree(target), before)
        self.assertFalse((target / ".xefg-rdna2").exists())

        # Corrupted file (same size, hash mismatch).
        target2, payload2 = self.make_pair(target_name="Opti2")
        original_license = (payload2 / "custom/XeMFG XMX/dlssg/LICENSE").read_bytes()
        (payload2 / "custom/XeMFG XMX/dlssg/LICENSE").write_bytes(b"X" * len(original_license))
        before = snapshot_tree(target2)
        result = run_cli("--optiscaler-dir", target2, "--payload-dir", payload2,
                         "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SHA-256 divergente", result.stderr)
        self.assertEqual(snapshot_tree(target2), before)
        self.assertFalse((target2 / ".xefg-rdna2").exists())

        # Extra file not declared in manifest.
        target3, payload3 = self.make_pair(target_name="Opti3")
        (payload3 / "unexpected.txt").write_text("extra\n", encoding="utf-8")
        before = snapshot_tree(target3)
        result = run_cli("--optiscaler-dir", target3, "--payload-dir", payload3,
                         "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("não declarado", result.stderr)
        self.assertEqual(snapshot_tree(target3), before)

    def test_unmanaged_conflicts_are_refused_without_overwrite(self):
        target, payload = self.make_pair()
        conflict = target / "custom/XeMFG XMX/dlssg/LICENSE"
        conflict.parent.mkdir(parents=True, exist_ok=True)
        conflict.write_text("third party license\n", encoding="utf-8")
        before = snapshot_tree(target)
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                         "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("não gerenciado", result.stderr)
        self.assertEqual(snapshot_tree(target), before)
        self.assertEqual(conflict.read_text(encoding="utf-8"), "third party license\n")

        target2, payload2 = self.make_pair(target_name="OptiConflictDll")
        other_dll = target2 / "custom/XeMFG XMX/dlssg/other_provider.dll"
        other_dll.parent.mkdir(parents=True, exist_ok=True)
        other_dll.write_bytes(make_pe())
        before = snapshot_tree(target2)
        result = run_cli("--optiscaler-dir", target2, "--payload-dir", payload2,
                         "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("outra DLL de provedor", result.stderr)
        self.assertEqual(snapshot_tree(target2), before)

    def test_invalid_manifests_are_rejected(self):
        base_files = default_payload_files()
        base_entries = [
            {"path": rel, "size": len(data), "sha256": sha256_bytes(data),
             "role": "provider_dll" if rel == PROVIDER_REL else
                     "loader_asi" if rel == LOADER_REL else
                     "build_id" if rel == BUILD_ID_REL else "asset",
             "source": "payload", "category": "A"}
            for rel, data in sorted(base_files.items())
        ]
        variants = []

        def add(name, content):
            variants.append((name, content))

        add("not-json", "{ not json")
        add("wrong-schema", json.dumps({"schema": 2, "name": "x", "version": "1.0.0",
                                        "build_id": DEFAULT_BUILD_ID, "files": base_entries,
                                        "external_requirements": []}))
        add("duplicate-path", json.dumps({"schema": 1, "name": "x", "version": "1.0.0",
                                          "build_id": DEFAULT_BUILD_ID,
                                          "files": base_entries + [base_entries[0]],
                                          "external_requirements": []}))
        traversal = dict(base_entries[0], path="custom/XeMFG XMX/dlssg/../../../../evil.txt")
        add("traversal", json.dumps({"schema": 1, "name": "x", "version": "1.0.0",
                                     "build_id": DEFAULT_BUILD_ID, "files": base_entries + [traversal],
                                     "external_requirements": []}))
        absolute = dict(base_entries[0], path="/tmp/xefg-evil.txt")
        add("absolute", json.dumps({"schema": 1, "name": "x", "version": "1.0.0",
                                    "build_id": DEFAULT_BUILD_ID, "files": base_entries + [absolute],
                                    "external_requirements": []}))
        outside = dict(base_entries[0], path="other/file.txt")
        add("outside-managed", json.dumps({"schema": 1, "name": "x", "version": "1.0.0",
                                           "build_id": DEFAULT_BUILD_ID, "files": base_entries + [outside],
                                           "external_requirements": []}))
        bad_hash = dict(base_entries[0], sha256="0" * 64)
        add("bad-hash-value", json.dumps({"schema": 1, "name": "x", "version": "1.0.0",
                                          "build_id": DEFAULT_BUILD_ID, "files": [bad_hash] + base_entries[1:],
                                          "external_requirements": []}))
        bad_role = dict(base_entries[0], role="unknown_role")
        add("bad-role", json.dumps({"schema": 1, "name": "x", "version": "1.0.0",
                                    "build_id": DEFAULT_BUILD_ID, "files": [bad_role] + base_entries[1:],
                                    "external_requirements": []}))
        missing_role = [entry for entry in base_entries if entry["role"] != "build_id"]
        add("missing-required-role", json.dumps({"schema": 1, "name": "x", "version": "1.0.0",
                                                 "build_id": DEFAULT_BUILD_ID, "files": missing_role,
                                                 "external_requirements": []}))
        add("bad-version", json.dumps({"schema": 1, "name": "x", "version": "inv alid",
                                       "build_id": DEFAULT_BUILD_ID, "files": base_entries,
                                       "external_requirements": []}))
        add("bad-build-id", json.dumps({"schema": 1, "name": "x", "version": "1.0.0",
                                        "build_id": "XYZ", "files": base_entries,
                                        "external_requirements": []}))
        for index, (name, content) in enumerate(variants):
            with self.subTest(case=name):
                target = self.root / f"manifest-target-{index}"
                make_optiscaler(target)
                payload = self.root / f"manifest-payload-{index}"
                write_payload(payload)
                (payload / "manifest.json").write_text(content, encoding="utf-8")
                before = snapshot_tree(target)
                result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                                 "--install", home=self.home)
                self.assertNotEqual(result.returncode, 0, msg=name)
                self.assertEqual(snapshot_tree(target), before, msg=name)
                self.assertFalse((target / ".xefg-rdna2").exists(), msg=name)
        self.assertFalse(Path("/tmp/xefg-evil.txt").exists())

    def test_revision_mismatch_and_missing_compiled_id_refused(self):
        cases = []
        # build_id.txt differs from manifest.
        target, payload = self.make_pair()
        (payload / BUILD_ID_REL).write_bytes(b"ffffffffffff")
        # Manifest entry must be updated to match file size/hash so validation reaches cross-check.
        manifest = json.loads((payload / "manifest.json").read_text(encoding="utf-8"))
        data = (payload / BUILD_ID_REL).read_bytes()
        for entry in manifest["files"]:
            if entry["path"] == BUILD_ID_REL:
                entry["size"] = len(data)
                entry["sha256"] = sha256_bytes(data)
        (payload / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        cases.append((target, payload, "build_id.txt"))

        target2, payload2 = self.make_pair(target_name="OptiNoEmbedded")
        dll = payload2 / PROVIDER_REL
        dll.write_bytes(make_pe())  # no embedded build id
        manifest = json.loads((payload2 / "manifest.json").read_text(encoding="utf-8"))
        data = dll.read_bytes()
        for entry in manifest["files"]:
            if entry["path"] == PROVIDER_REL:
                entry["size"] = len(data)
                entry["sha256"] = sha256_bytes(data)
        (payload2 / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        cases.append((target2, payload2, "identificador compilado"))

        for index, (target, payload, needle) in enumerate(cases):
            with self.subTest(index=index):
                before = snapshot_tree(target)
                result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                                 "--install", home=self.home)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(needle, result.stderr)
                self.assertEqual(snapshot_tree(target), before)

    def test_safe_zip_archive_valid_and_invalid(self):
        target, payload = self.make_pair()
        archive = self.root / "valid payload.zip"
        zip_directory(payload, archive)
        result = run_cli("--optiscaler-dir", target, "--payload-archive", archive,
                         "--offline", "--install", home=self.home)
        self.assert_rc(result, 0)
        result = run_cli("--optiscaler-dir", target, "--verify", home=self.home)
        self.assert_rc(result, 0)
        result = run_cli("--optiscaler-dir", target, "--uninstall", home=self.home)
        self.assert_rc(result, 0)

        valid_manifest = (payload / "manifest.json").read_bytes()
        bad_archives = []
        bad_archives.append(("traversal", [("manifest.json", valid_manifest, None),
                                           ("../evil.txt", b"evil", None)]))
        bad_archives.append(("absolute", [("manifest.json", valid_manifest, None),
                                          ("/tmp/xefg-abs-evil.txt", b"evil", None)]))
        bad_archives.append(("backslash", [("manifest.json", valid_manifest, None),
                                           ("custom\\evil.txt", b"evil", None)]))
        bad_archives.append(("symlink", [("manifest.json", valid_manifest, None),
                                         ("custom/XeMFG XMX/dlssg/link", b"/etc/passwd",
                                          stat.S_IFLNK | 0o777)]))
        bad_archives.append(("duplicate", [("manifest.json", valid_manifest, None),
                                           ("manifest.json", valid_manifest, None)]))
        bad_archives.append(("no-manifest", [("custom/XeMFG XMX/dlssg/LICENSE", b"x", None)]))
        for index, (name, entries) in enumerate(bad_archives):
            with self.subTest(case=name):
                target_i = self.root / f"zip-target-{index}"
                make_optiscaler(target_i)
                before = snapshot_tree(target_i)
                bad_zip = self.root / f"bad-{name}.zip"
                make_special_zip(entries, bad_zip)
                result = run_cli("--optiscaler-dir", target_i, "--payload-archive", bad_zip,
                                 "--install", home=self.home)
                self.assertNotEqual(result.returncode, 0, msg=name)
                self.assertEqual(snapshot_tree(target_i), before, msg=name)
                self.assertFalse((target_i / ".xefg-rdna2").exists(), msg=name)
        self.assertFalse(Path("/tmp/xefg-abs-evil.txt").exists())
        not_zip = self.root / "not-a-zip.zip"
        not_zip.write_bytes(b"not a zip archive")
        target_n, _ = self.make_pair(target_name="OptiNotZip")
        before = snapshot_tree(target_n)
        result = run_cli("--optiscaler-dir", target_n, "--payload-archive", not_zip,
                         "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(snapshot_tree(target_n), before)

    def test_unexpected_symlink_refused_everywhere(self):
        # Symlink in target path component.
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "keep.txt").write_text("keep\n", encoding="utf-8")
        target = self.root / "OptiSymlink"
        make_optiscaler(target)
        payload = self.root / "payload-local cã"
        write_payload(payload)
        link_dir = target / "custom/XeMFG XMX/dlssg"
        link_dir.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(outside, link_dir)
        before_target = snapshot_tree(target)
        before_outside = snapshot_tree(outside)
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                         "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("link simbólico", result.stderr)
        self.assertEqual(snapshot_tree(outside), before_outside)
        self.assertEqual(snapshot_tree(target), before_target)

        # Symlink at destination file.
        target2, payload2 = self.make_pair(target_name="OptiSymlinkFile")
        (target2 / "plugins").mkdir(parents=True, exist_ok=True)
        os.symlink(outside / "keep.txt", target2 / LOADER_REL)
        before2 = snapshot_tree(target2)
        result = run_cli("--optiscaler-dir", target2, "--payload-dir", payload2,
                         "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("link simbólico", result.stderr)
        self.assertEqual(snapshot_tree(target2), before2)

        # Symlink inside payload.
        target3, payload3 = self.make_pair(target_name="OptiSymlinkPayload")
        license_path = payload3 / "custom/XeMFG XMX/dlssg/LICENSE"
        license_path.unlink()
        os.symlink(outside / "keep.txt", license_path)
        before3 = snapshot_tree(target3)
        result = run_cli("--optiscaler-dir", target3, "--payload-dir", payload3,
                         "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("link simbólico", result.stderr)
        self.assertEqual(snapshot_tree(target3), before3)
        self.assertEqual(snapshot_tree(outside), before_outside)

    def test_permission_denied_fails_before_write(self):
        if os.geteuid() == 0:
            self.skipTest("running as root ignores permission bits")
        target, payload = self.make_pair()
        before = snapshot_tree(target)
        os.chmod(target, 0o555)
        try:
            result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                             "--install", home=self.home)
        finally:
            os.chmod(target, 0o755)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("sem permissão de escrita", result.stderr)
        self.assertEqual(snapshot_tree(target), before)
        self.assertFalse((target / ".xefg-rdna2").exists())

    def test_insufficient_space_fails_controlled(self):
        target, payload = self.make_pair()
        before = snapshot_tree(target)
        usage = namedtuple("usage", "total used free")
        args = ["--optiscaler-dir", str(target), "--payload-dir", str(payload), "--install"]
        with mock.patch.object(install.shutil, "disk_usage", return_value=usage(0, 0, 1)):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
                rc = install.main(args)
        self.assertEqual(rc, 1)
        self.assertIn("espaço insuficiente", err.getvalue())
        self.assertEqual(snapshot_tree(target), before)

    def test_reverse_operations_dry_run_and_recovery(self):
        target, payload = self.make_pair()
        self.assert_rc(run_cli("--install", "--optiscaler-dir", target, "--payload-dir", payload,
                               home=self.home), 0)
        before = snapshot_tree(target)
        env = {"optiscaler_candidates": [], "optiscaler_objects": []}
        for choice in ("3", "4"):
            with mock.patch.object(install, "detect_environment", return_value=env), \
                    mock.patch.object(sys.stdin, "isatty", return_value=True), \
                    mock.patch("builtins.input", side_effect=[str(target), choice, "s"]), \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(install.main(["--dry-run"]), 0)
            self.assertIn("Simulação", output.getvalue())
            self.assertEqual(snapshot_tree(target), before)
        for action in ("--rollback", "--uninstall"):
            original = Path.unlink
            seen = []

            def interrupt(path, *args, **kwargs):
                if path.is_relative_to(target) and str(path.relative_to(target)) in default_payload_files():
                    seen.append(path)
                    if len(seen) == 2:
                        raise OSError("simulated failure")
                return original(path, *args, **kwargs)

            with mock.patch.object(Path, "unlink", interrupt), contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(install.main([action, "--optiscaler-dir", str(target)]), 1)
            self.assertEqual(len(seen), 2)
            self.assertEqual(snapshot_tree(target), before)

    def test_rollback_preflight_preserves_current_installation(self):
        target, payload = self.make_pair()
        self.assert_rc(run_cli("--install", "--optiscaler-dir", target, "--payload-dir", payload,
                               home=self.home), 0)
        files = default_payload_files("abcdef012345")
        files["custom/XeMFG XMX/dlssg/xefg_mfg_programs/7401.spv"] = b"added"
        update = self.root / "v2"
        write_payload(update, files, version="0.2.1-rdna2", build_id="abcdef012345")
        self.assert_rc(run_cli("--update", "--optiscaler-dir", target, "--payload-dir", update,
                               home=self.home), 0)
        state = install.load_state(target)
        snapshot = target / ".xefg-rdna2/backups" / state["rollback"]["txid"]
        (snapshot / "files" / BUILD_ID_REL).write_bytes(b"damaged")
        before = snapshot_tree(target)
        for flags in (["--dry-run"], []):
            result = run_cli("--rollback", "--optiscaler-dir", target, *flags, home=self.home)
            self.assert_rc(result, 1)
            self.assertIn("backup", result.stderr)
            self.assertEqual(snapshot_tree(target), before)
        self.assert_rc(run_cli("--verify", "--optiscaler-dir", target, home=self.home), 0)

    def test_concurrent_installation_lock(self):
        target, payload = self.make_pair()
        before = snapshot_tree(target)
        with install.installation_lock(target):
            result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                             "--install", home=self.home, extra_env={"TMPDIR": str(self.home)})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("em andamento", result.stderr)
        self.assertEqual(snapshot_tree(target), before)
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                         "--install", home=self.home)
        self.assert_rc(result, 0)

    def test_interrupted_install_journal_recovery(self):
        target, payload = self.make_pair()
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                         "--install", home=self.home)
        self.assert_rc(result, 0)
        state_path = target / ".xefg-rdna2/state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        txid = "abcdef012345"
        backup_dir = target / ".xefg-rdna2/backups" / txid / "files"
        license_rel = "custom/XeMFG XMX/dlssg/LICENSE"
        old_license = (target / license_rel).read_bytes()
        backup = backup_dir / license_rel
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_bytes(old_license)
        (target / license_rel).write_bytes(b"partial new version\n")
        new_rel = "custom/XeMFG XMX/dlssg/xefg_mfg_programs/7401.spv"
        (target / new_rel).write_bytes(b"new partial file\n")
        journal = {
            "schema": 1,
            "txid": txid,
            "previous": state,
            "files": {
                license_rel: {"size": len(b"partial new version\n"),
                              "sha256": sha256_bytes(b"partial new version\n")},
                new_rel: {"size": len(b"new partial file\n"),
                          "sha256": sha256_bytes(b"new partial file\n")},
            },
            "written_at": "2026-12-16T00:00:00Z",
        }
        (target / ".xefg-rdna2/journal.json").write_text(json.dumps(journal), encoding="utf-8")
        (target / ".xefg-rdna2" / f"staging-{txid}").mkdir()
        # verify is read-only: reports interruption but leaves journal/files intact.
        before_verify = snapshot_tree(target)
        result = run_cli("--optiscaler-dir", target, "--verify", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("interrompida", result.stdout + result.stderr)
        self.assertEqual(snapshot_tree(target), before_verify)
        # install recovers consistent v1 and then is idempotent for the same payload.
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                         "--install", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("Recuperação", result.stdout)
        self.assertIn("já instalada", result.stdout)
        self.assertFalse((target / ".xefg-rdna2/journal.json").exists())
        self.assertEqual((target / license_rel).read_bytes(), old_license)
        self.assertFalse((target / new_rel).exists())
        result = run_cli("--optiscaler-dir", target, "--verify", home=self.home)
        self.assert_rc(result, 0)

    def test_recovery_preserves_divergent_new_files(self):
        target, _ = self.make_pair()
        path = target / LOADER_REL
        path.write_bytes(b"user replacement")
        install._write_journal(target, "abcdef012345", None,
                               {LOADER_REL: {"size": 3, "sha256": sha256_bytes(b"new")}})
        before = snapshot_tree(target)
        with self.assertRaisesRegex(install.DistError, "divergente"), contextlib.redirect_stdout(io.StringIO()):
            install.recover_interrupted(target)
        self.assertEqual(snapshot_tree(target), before)

    def test_failure_during_update_auto_recovers_previous_state(self):
        target, payload_v1 = self.make_pair()
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload_v1,
                         "--install", home=self.home)
        self.assert_rc(result, 0)
        payload_v2 = self.root / "payload-v2"
        v2_files = default_payload_files("abcdef012345")
        v2_files["custom/XeMFG XMX/dlssg/LICENSE"] = b"v2 license\n"
        write_payload(payload_v2, v2_files, version="0.2.1-rdna2", build_id="abcdef012345")
        original = install._apply_file
        calls = {"n": 0}

        def flaky(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("simulated interruption during apply")
            return original(*args, **kwargs)

        args = ["--optiscaler-dir", str(target), "--payload-dir", str(payload_v2), "--update"]
        with mock.patch.object(install, "_apply_file", side_effect=flaky):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                rc = install.main(args)
        self.assertEqual(rc, 1)
        state = json.loads((target / ".xefg-rdna2/state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["version"], DEFAULT_VERSION)
        self.assertFalse((target / ".xefg-rdna2/journal.json").exists())
        result = run_cli("--optiscaler-dir", target, "--verify", home=self.home)
        self.assert_rc(result, 0)

    def test_update_rollback_preserves_settings_and_restores_hashes(self):
        target, payload_v1 = self.make_pair()
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload_v1,
                         "--install", home=self.home)
        self.assert_rc(result, 0)
        protected = {
            "OptiScaler.ini": sha256_file(target / "OptiScaler.ini"),
            "libxess_fg.dll": sha256_file(target / "libxess_fg.dll"),
            "custom/XeMFG XMX/dlssg/user_notes.txt": sha256_file(target / "custom/XeMFG XMX/dlssg/user_notes.txt"),
            "plugins/other_plugin.asi": sha256_file(target / "plugins/other_plugin.asi"),
        }
        v1_hashes = {rel: sha256_file(target / rel)
                     for rel in default_payload_files()}
        v2_files = default_payload_files("abcdef012345")
        v2_files["custom/XeMFG XMX/dlssg/LICENSE"] = b"v2 license\n"
        del v2_files["custom/XeMFG XMX/dlssg/xefg_mfg_programs/7400.spv"]
        v2_files["custom/XeMFG XMX/dlssg/xefg_mfg_programs/7401.spv"] = b"new v2 file\n"
        payload_v2 = self.root / "payload-v2"
        write_payload(payload_v2, v2_files, version="0.2.1-rdna2", build_id="abcdef012345")

        # Dry-run must not write.
        before_dry = snapshot_tree(target)
        result = run_cli("--dry-run", "--optiscaler-dir", target, "--payload-dir", payload_v2,
                         "--update", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("Simulação", result.stdout)
        self.assertEqual(snapshot_tree(target), before_dry)

        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload_v2,
                         "--update", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("Atualização concluída", result.stdout)
        state = json.loads((target / ".xefg-rdna2/state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["version"], "0.2.1-rdna2")
        self.assertEqual(state["build_id"], "abcdef012345")
        self.assertFalse((target / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/7400.spv").exists())
        self.assertTrue((target / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/7401.spv").exists())
        self.assertEqual((target / "custom/XeMFG XMX/dlssg/LICENSE").read_bytes(), b"v2 license\n")
        for rel, digest in protected.items():
            self.assertEqual(sha256_file(target / rel), digest, msg=rel)
        result = run_cli("--optiscaler-dir", target, "--verify", home=self.home)
        self.assert_rc(result, 0)

        # Same-version update is idempotent.
        state_before = (target / ".xefg-rdna2/state.json").read_bytes()
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload_v2,
                         "--update", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("já é a versão", result.stdout)
        self.assertEqual((target / ".xefg-rdna2/state.json").read_bytes(), state_before)

        # Rollback restores v1 by hashes and preserves user files.
        result = run_cli("--optiscaler-dir", target, "--rollback", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("Rollback concluído", result.stdout)
        state = json.loads((target / ".xefg-rdna2/state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["version"], DEFAULT_VERSION)
        self.assertEqual(state["build_id"], DEFAULT_BUILD_ID)
        self.assertFalse((target / "custom/XeMFG XMX/dlssg/xefg_mfg_programs/7401.spv").exists())
        for rel, digest in v1_hashes.items():
            self.assertEqual(sha256_file(target / rel), digest, msg=rel)
        for rel, digest in protected.items():
            self.assertEqual(sha256_file(target / rel), digest, msg=rel)
        result = run_cli("--optiscaler-dir", target, "--verify", home=self.home)
        self.assert_rc(result, 0)

    def test_update_refuses_manual_modification_and_changed_revision(self):
        target, payload_v1 = self.make_pair()
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload_v1,
                         "--install", home=self.home)
        self.assert_rc(result, 0)
        v2_files = default_payload_files("abcdef012345")
        v2_files["custom/XeMFG XMX/dlssg/LICENSE"] = b"v2 license\n"
        payload_v2 = self.root / "payload-v2"
        write_payload(payload_v2, v2_files, version="0.2.1-rdna2", build_id="abcdef012345")

        # Revision mismatch: DLL still embeds the old build id while manifest says new.
        mismatched = self.root / "payload-v2-mismatch"
        bad_files = default_payload_files(DEFAULT_BUILD_ID)
        bad_files["custom/XeMFG XMX/dlssg/LICENSE"] = b"v2 license\n"
        bad_files[BUILD_ID_REL] = b"abcdef012345"
        write_payload(mismatched, bad_files, version="0.2.1-rdna2", build_id="abcdef012345")
        before = snapshot_tree(target)
        result = run_cli("--optiscaler-dir", target, "--payload-dir", mismatched,
                         "--update", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("identificador compilado", result.stderr)
        self.assertEqual(snapshot_tree(target), before)

        license_rel = "custom/XeMFG XMX/dlssg/LICENSE"
        (target / license_rel).write_text("manual edit\n", encoding="utf-8")
        before = snapshot_tree(target)
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload_v2,
                         "--update", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("modificados", result.stderr)
        self.assertEqual(snapshot_tree(target), before)
        result = run_cli("--optiscaler-dir", target, "--verify", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("modificado", result.stdout)
        result = run_cli("--optiscaler-dir", target, "--uninstall", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("modificados", result.stderr)

    def test_rollback_after_first_install_removes_only_managed(self):
        target, payload = self.make_pair()
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                         "--install", home=self.home)
        self.assert_rc(result, 0)
        protected = {rel: sha256_file(target / rel) for rel in (
            "OptiScaler.ini", "libxess_fg.dll", "user_game.ini",
            "custom/XeMFG XMX/dlssg/user_notes.txt", "plugins/other_plugin.asi")}
        result = run_cli("--optiscaler-dir", target, "--rollback", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("Rollback concluído", result.stdout)
        for rel in default_payload_files():
            self.assertFalse((target / rel).exists(), msg=rel)
        self.assertFalse((target / ".xefg-rdna2").exists())
        for rel, digest in protected.items():
            self.assertEqual(sha256_file(target / rel), digest, msg=rel)

    def test_local_deps_and_mfg_preparation_inputs(self):
        # deps source requires deps dir and works offline when complete.
        target, payload = self.make_pair()
        manifest = json.loads((payload / "manifest.json").read_text(encoding="utf-8"))
        license_rel = "custom/XeMFG XMX/dlssg/LICENSE"
        license_data = (payload / license_rel).read_bytes()
        for entry in manifest["files"]:
            if entry["path"] == license_rel:
                entry["source"] = "deps"
        (payload / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (payload / license_rel).unlink()
        before = snapshot_tree(target)
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                         "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("deps-dir", result.stderr)
        self.assertEqual(snapshot_tree(target), before)

        deps = self.root / "local-deps"
        dep_file = deps / license_rel
        dep_file.parent.mkdir(parents=True, exist_ok=True)
        dep_file.write_bytes(license_data)
        result = run_cli("--optiscaler-dir", target, "--payload-dir", payload,
                         "--deps-dir", deps, "--offline", "--install", home=self.home)
        self.assert_rc(result, 0)
        self.assertEqual((target / license_rel).read_bytes(), license_data)
        result = run_cli("--optiscaler-dir", target, "--uninstall", home=self.home)
        self.assert_rc(result, 0)

        # Corrupt local dependency is refused.
        target2 = self.root / "OptiDepsCorrupt"
        make_optiscaler(target2)
        dep_file.write_bytes(b"X" * len(license_data))
        before2 = snapshot_tree(target2)
        result = run_cli("--optiscaler-dir", target2, "--payload-dir", payload,
                         "--deps-dir", deps, "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SHA-256 divergente", result.stderr)
        self.assertEqual(snapshot_tree(target2), before2)

        # mfg_unlocker source without a supplied official archive is refused before writes.
        target3, payload3 = self.make_pair(target_name="OptiMfgMissing")
        manifest3 = json.loads((payload3 / "manifest.json").read_text(encoding="utf-8"))
        spv_rel = "custom/XeMFG XMX/dlssg/xefg_mfg_programs/7400.spv"
        for entry in manifest3["files"]:
            if entry["path"] == spv_rel:
                entry["source"] = "mfg_unlocker"
        (payload3 / "manifest.json").write_text(json.dumps(manifest3), encoding="utf-8")
        (payload3 / spv_rel).unlink()
        before3 = snapshot_tree(target3)
        result = run_cli("--optiscaler-dir", target3, "--payload-dir", payload3,
                         "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("MFG-Unlocker", result.stderr)
        self.assertEqual(snapshot_tree(target3), before3)

    def test_dry_run_plans_without_writes(self):
        target, payload = self.make_pair()
        before = snapshot_tree(target)
        result = run_cli("--dry-run", "--optiscaler-dir", target, "--payload-dir", payload,
                         "--install", home=self.home)
        self.assert_rc(result, 0)
        self.assertIn("Simulação", result.stdout)
        self.assertIn("criar custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.dll", result.stdout)
        self.assertEqual(snapshot_tree(target), before)
        self.assertFalse((target / ".xefg-rdna2").exists())

    def test_game_dir_is_read_only_and_missing_is_rejected(self):
        target, payload = self.make_pair()
        game = self.root / "Game Dir 日本語"
        game.mkdir()
        (game / "game.exe").write_bytes(b"fake")
        game_before = snapshot_tree(game)
        result = run_cli("--optiscaler-dir", target, "--game-dir", game,
                         "--payload-dir", payload, "--install", home=self.home)
        self.assert_rc(result, 0)
        self.assertEqual(snapshot_tree(game), game_before)
        target2, payload2 = self.make_pair(target_name="OptiBadGame")
        before2 = snapshot_tree(target2)
        result = run_cli("--optiscaler-dir", target2, "--game-dir", self.root / "missing-game",
                         "--payload-dir", payload2, "--install", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("não encontrado", result.stderr)
        self.assertEqual(snapshot_tree(target2), before2)

    def test_report_sanitizes_home_path(self):
        target, payload = self.make_pair(target_name="home/OptiScaler")
        result = run_cli("--doctor", "--optiscaler-dir", target, "--report",
                         self.root / "doctor-report.txt", home=self.home)
        self.assert_rc(result, 0)
        text = (self.root / "doctor-report.txt").read_text(encoding="utf-8")
        self.assertIn("~", text)
        self.assertNotIn(str(self.home), text)
        self.assertNotIn("token", text.lower())


if __name__ == "__main__":
    unittest.main()
