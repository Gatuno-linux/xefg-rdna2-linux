# SPDX-License-Identifier: GPL-3.0-or-later
"""Unit tests for M10 OptiScaler layout resolution, kit discovery, and --inspect-target."""
from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

import install  # noqa: E402


def make_fake_pe(path: Path, timestamp: int = 0x69CB0F4D, size_of_image: int = 0x15ED000,
                 version_str: str | None = "1.3.1.78") -> None:
    """Create a minimal synthetic PE32+ file matching XESS_BUILDS or custom identity."""
    data = bytearray(512)
    data[0:2] = b"MZ"
    lfanew = 0x80
    struct.pack_into("<I", data, 0x3C, lfanew)
    data[lfanew:lfanew + 4] = b"PE\x00\x00"
    struct.pack_into("<H", data, lfanew + 4, 0x8664)  # AMD64
    struct.pack_into("<I", data, lfanew + 8, timestamp)
    struct.pack_into("<H", data, lfanew + 20, 240)  # SizeOfOptionalHeader
    opt = lfanew + 24
    struct.pack_into("<H", data, opt, 0x20B)  # PE32+
    struct.pack_into("<I", data, opt + 56, size_of_image)
    if version_str:
        data.extend(version_str.encode("utf-16le"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(data))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_synthetic_kit(xdg_data: Path, *, build_id: str = "rc3rx6950",
                       version: str = "1.0-rc3", deps_count: int = 3,
                       escape_symlink: bool = False, drop_one_dep: bool = False,
                       symlink_dep: bool = False, edition_id: str = install.PERSONAL_EDITION_ID) -> Path:
    base = xdg_data / "xefg-rdna2-rx6950xt-personal"
    rel = base / "releases" / version
    payload_dir = rel / "kit" / "payload"
    deps_dir = rel / "deps" / "xefg_mfg_programs"
    payload_dir.mkdir(parents=True, exist_ok=True)
    deps_dir.mkdir(parents=True, exist_ok=True)

    files = []
    # Minimal payload entries
    bid_bytes = (build_id + "\n").encode("ascii")
    bid_rel = install.BUILD_ID_REL
    files.append({
        "path": bid_rel, "role": "build_id", "category": "A",
        "source": "payload", "size": len(bid_bytes), "sha256": sha256_bytes(bid_bytes),
    })
    bid_path = payload_dir / bid_rel
    bid_path.parent.mkdir(parents=True, exist_ok=True)
    bid_path.write_bytes(bid_bytes)

    for idx in range(deps_count):
        name = f"{10000 + idx}.dxil"
        body = f"fake-dxil-{idx}".encode("ascii")
        if not (drop_one_dep and idx == deps_count - 1):
            target = deps_dir / name
            if symlink_dep and idx == 0:
                real = rel / "elsewhere.dxil"
                real.write_bytes(body)
                target.symlink_to(real)
            else:
                target.write_bytes(body)
        files.append({
            "path": install.PROGRAMS_PREFIX + name, "role": "program", "category": "B",
            "source": "deps", "size": len(body), "sha256": sha256_bytes(body),
        })

    manifest = {
        "schema": 1,
        "name": install.PERSONAL_EDITION_NAME,
        "version": version,
        "build_id": build_id,
        "edition": {
            "id": edition_id,
            "name": install.PERSONAL_EDITION_NAME,
            "version": version,
            "pe_build_id": build_id,
            "channel": "personal-rc",
            "target_gpu": "1002:73a5",
            "reference_profile": "hybrid7",
            "fallback_profile": "stock",
        },
        "files": files,
    }
    (payload_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    current = base / "current"
    if escape_symlink:
        evil = xdg_data / "evil-release"
        evil.mkdir(parents=True, exist_ok=True)
        current.symlink_to(evil)
    else:
        current.symlink_to(rel)
    return rel


def run_cli(*args: str, home: Path, xdg_data: Path | None = None,
            xdg_config: Path | None = None) -> subprocess.CompletedProcess:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(home),
        "XDG_DATA_HOME": str(xdg_data or (home / ".local/share")),
        "XDG_CONFIG_HOME": str(xdg_config or (home / ".config")),
        "PYTHONDONTWRITEBYTECODE": "1",
        "LC_ALL": "C.UTF-8",
    }
    return subprocess.run(
        [sys.executable, "-B", str(REPO / "tools/install.py"), *args],
        capture_output=True, text=True, env=env, timeout=20,
    )


class TestM10Resolver(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="xefg-m10-test-")
        self.root = Path(self._tmp.name)
        self.home = self.root / "home"
        self.xdg_data = self.home / ".local/share"
        self.xdg_config = self.home / ".config"
        self.home.mkdir(parents=True)
        self.xdg_data.mkdir(parents=True)
        self.xdg_config.mkdir(parents=True)

    def tearDown(self):
        # Restore permissions so TemporaryDirectory cleanup works
        for dirpath, dirnames, filenames in os.walk(self.root):
            os.chmod(dirpath, 0o700)
            for name in filenames:
                p = Path(dirpath) / name
                if not p.is_symlink():
                    try:
                        os.chmod(p, 0o600)
                    except OSError:
                        pass
        self._tmp.cleanup()

    def _run_in_env(self, fn):
        old_home = os.environ.get("HOME")
        old_xdg = os.environ.get("XDG_DATA_HOME")
        os.environ["HOME"] = str(self.home)
        os.environ["XDG_DATA_HOME"] = str(self.xdg_data)
        try:
            return fn()
        finally:
            if old_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = old_home
            if old_xdg is None:
                os.environ.pop("XDG_DATA_HOME", None)
            else:
                os.environ["XDG_DATA_HOME"] = old_xdg

    def test_split_subdir_ffxvi_from_root_and_subdir(self):
        game = self.home / "Games" / "FINAL FANTASY XVI"
        opti = game / "OptiScaler"
        (opti / "custom").mkdir(parents=True)
        (opti / "plugins").mkdir(parents=True)
        (game / "OptiScaler.ini").write_text("[FrameGen]\nOverlap=auto\n", encoding="utf-8")
        make_fake_pe(opti / "libxess_fg.dll")

        res_root = self._run_in_env(lambda: install.resolve_optiscaler_layout(game))
        self.assertEqual(res_root["layout"], "split_subdir")
        self.assertEqual(res_root["effective_target_raw"], str(opti.resolve()))
        self.assertEqual(res_root["ini_path_raw"], str((game / "OptiScaler.ini").resolve()))
        self.assertEqual(res_root["libxess_status"], "ok")
        self.assertEqual(res_root["libxess_version"], "1.3.1.78")
        self.assertEqual(res_root["xefg_state"], "not_installed")
        self.assertTrue(res_root["writable"])

        res_sub = self._run_in_env(lambda: install.resolve_optiscaler_layout(opti))
        self.assertEqual(res_sub["layout"], "split_subdir")
        self.assertEqual(res_sub["effective_target_raw"], str(opti.resolve()))
        self.assertEqual(res_sub["game_dir_raw"], str(game.resolve()))
        self.assertEqual(res_sub["ini_path_raw"], str((game / "OptiScaler.ini").resolve()))

    def test_split_subdir_without_dll_still_resolves_target(self):
        game = self.home / "Games" / "SplitNoDll"
        opti = game / "OptiScaler"
        (opti / "plugins").mkdir(parents=True)
        (game / "OptiScaler.ini").write_text("[General]\n", encoding="utf-8")
        res = self._run_in_env(lambda: install.resolve_optiscaler_layout(game))
        self.assertEqual(res["layout"], "split_subdir")
        self.assertEqual(res["effective_target_raw"], str(opti.resolve()))
        self.assertEqual(res["libxess_status"], "missing")
        self.assertIsNotNone(res["blocking_reason"])

    def test_flat_and_subdir_and_nested(self):
        flat = self.home / "Games" / "FlatGame"
        flat.mkdir(parents=True)
        (flat / "OptiScaler.ini").write_text("[General]\n", encoding="utf-8")
        make_fake_pe(flat / "libxess_fg.dll", timestamp=0x6A95ED0F, size_of_image=0x15D7000, version_str="1.3.4.95")
        r_flat = self._run_in_env(lambda: install.resolve_optiscaler_layout(flat))
        self.assertEqual(r_flat["layout"], "flat")
        self.assertEqual(r_flat["effective_target_raw"], str(flat.resolve()))
        self.assertEqual(r_flat["libxess_version"], "1.3.4.95")

        sub_game = self.home / "Games" / "SubGame"
        sub_opti = sub_game / "OptiScaler"
        sub_opti.mkdir(parents=True)
        (sub_opti / "OptiScaler.ini").write_text("[General]\n", encoding="utf-8")
        make_fake_pe(sub_opti / "libxess_fg.dll")
        r_sub = self._run_in_env(lambda: install.resolve_optiscaler_layout(sub_game))
        self.assertEqual(r_sub["layout"], "subdir")
        self.assertEqual(r_sub["effective_target_raw"], str(sub_opti.resolve()))

        nested_game = self.home / "Games" / "NestedGame"
        nested_opti = nested_game / "Binaries" / "Win64"
        nested_opti.mkdir(parents=True)
        (nested_opti / "OptiScaler.ini").write_text("[General]\n", encoding="utf-8")
        r_nest = self._run_in_env(lambda: install.resolve_optiscaler_layout(nested_game))
        self.assertEqual(r_nest["layout"], "subdir")
        self.assertEqual(r_nest["effective_target_raw"], str(nested_opti.resolve()))

    def test_ambiguous_layouts(self):
        game = self.home / "Games" / "TwoLibs"
        opti = game / "OptiScaler"
        opti.mkdir(parents=True)
        (game / "OptiScaler.ini").write_text("[General]\n", encoding="utf-8")
        make_fake_pe(game / "libxess_fg.dll")
        make_fake_pe(opti / "libxess_fg.dll")
        res = self._run_in_env(lambda: install.resolve_optiscaler_layout(game))
        self.assertEqual(res["layout"], "ambiguous")
        self.assertIsNone(res["effective_target_raw"])
        self.assertEqual(len(res["candidates_raw"]), 2)

        # Also ambiguous when invoked directly on OptiScaler/ subdir
        res_sub = self._run_in_env(lambda: install.resolve_optiscaler_layout(opti))
        self.assertEqual(res_sub["layout"], "ambiguous")

        multi = self.home / "Games" / "TwoNested"
        for name in ("BranchA", "BranchB"):
            d = multi / name
            d.mkdir(parents=True)
            (d / "OptiScaler.ini").write_text("[General]\n", encoding="utf-8")
        res_multi = self._run_in_env(lambda: install.resolve_optiscaler_layout(multi))
        self.assertEqual(res_multi["layout"], "ambiguous")
        self.assertEqual(len(res_multi["candidates_raw"]), 2)

    def test_missing_empty_and_escaping_symlinks(self):
        empty_game = self.home / "Games" / "NoOpti"
        empty_game.mkdir(parents=True)
        self.assertEqual(self._run_in_env(lambda: install.resolve_optiscaler_layout(empty_game))["layout"], "missing")

        zero_ini = self.home / "Games" / "ZeroIni"
        zero_ini.mkdir(parents=True)
        (zero_ini / "OptiScaler.ini").write_text("", encoding="utf-8")
        self.assertEqual(self._run_in_env(lambda: install.resolve_optiscaler_layout(zero_ini))["layout"], "invalid")

        real_outside = self.root / "outside"
        real_outside.mkdir()
        (real_outside / "OptiScaler.ini").write_text("[General]\n", encoding="utf-8")

        sym_game = self.home / "Games" / "SymRoot"
        sym_game.symlink_to(real_outside)
        self.assertEqual(self._run_in_env(lambda: install.resolve_optiscaler_layout(sym_game))["layout"], "invalid")

        sym_ini = self.home / "Games" / "SymIni"
        sym_ini.mkdir(parents=True)
        (sym_ini / "OptiScaler.ini").symlink_to(real_outside / "OptiScaler.ini")
        self.assertEqual(self._run_in_env(lambda: install.resolve_optiscaler_layout(sym_ini))["layout"], "invalid")

        sym_sub = self.home / "Games" / "SymSub"
        sym_sub.mkdir(parents=True)
        (sym_sub / "OptiScaler.ini").write_text("[General]\n", encoding="utf-8")
        (sym_sub / "OptiScaler").symlink_to(real_outside)
        self.assertEqual(self._run_in_env(lambda: install.resolve_optiscaler_layout(sym_sub))["layout"], "invalid")

        sym_custom = self.home / "Games" / "SymCustom"
        sym_custom.mkdir(parents=True)
        (sym_custom / "OptiScaler.ini").write_text("[General]\n", encoding="utf-8")
        (sym_custom / "custom").symlink_to(real_outside)
        self.assertEqual(self._run_in_env(lambda: install.resolve_optiscaler_layout(sym_custom))["layout"], "invalid")

    def test_unmanaged_manual_and_incompatible_dll(self):
        manual = self.home / "Games" / "ManualXeFG"
        (manual / install.PROVIDER_PREFIX).mkdir(parents=True)
        (manual / "OptiScaler.ini").write_text("[General]\n", encoding="utf-8")
        make_fake_pe(manual / "libxess_fg.dll")
        (manual / install.PROVIDER_REL).write_bytes(b"MZ")
        res = self._run_in_env(lambda: install.resolve_optiscaler_layout(manual))
        self.assertEqual(res["xefg_state"], "unmanaged_manual")
        self.assertIsNotNone(res["blocking_reason"])

        bad_dll = self.home / "Games" / "BadDll"
        bad_dll.mkdir(parents=True)
        (bad_dll / "OptiScaler.ini").write_text("[General]\n", encoding="utf-8")
        make_fake_pe(bad_dll / "libxess_fg.dll", timestamp=0x11111111, size_of_image=0x2222000, version_str="1.3.1.99")
        res_bad = self._run_in_env(lambda: install.resolve_optiscaler_layout(bad_dll))
        self.assertEqual(res_bad["libxess_status"], "incompatible")
        self.assertIsNotNone(res_bad["blocking_reason"])

    def test_unicode_and_spaces_path(self):
        game = self.home / "Games" / "Ação & Fantasia — Edição Especial"
        opti = game / "OptiScaler"
        opti.mkdir(parents=True)
        (game / "OptiScaler.ini").write_text("[FrameGen]\n", encoding="utf-8")
        make_fake_pe(opti / "libxess_fg.dll")
        res = self._run_in_env(lambda: install.resolve_optiscaler_layout(game))
        self.assertEqual(res["layout"], "split_subdir")
        self.assertEqual(res["effective_target_raw"], str(opti.resolve()))
        self.assertTrue(res["effective_target"].startswith("~/Games/Ação & Fantasia"))

    def test_readonly_target_detected_without_writing(self):
        if os.geteuid() == 0:
            self.skipTest("running as root bypasses chmod 0555")
        game = self.home / "Games" / "ReadOnlyGame"
        game.mkdir(parents=True)
        (game / "OptiScaler.ini").write_text("[General]\n", encoding="utf-8")
        make_fake_pe(game / "libxess_fg.dll")
        os.chmod(game, 0o555)
        try:
            res = self._run_in_env(lambda: install.resolve_optiscaler_layout(game))
            self.assertFalse(res["writable"])
            self.assertIn("permissão", res["blocking_reason"].lower())
        finally:
            os.chmod(game, 0o700)

    def test_discover_personal_kit_cases(self):
        # Missing
        self.assertEqual(self._run_in_env(install.discover_personal_kit)["status"], "missing")

        # Valid
        make_synthetic_kit(self.xdg_data, deps_count=4)
        ok = self._run_in_env(install.discover_personal_kit)
        self.assertTrue(ok["available"])
        self.assertEqual(ok["status"], "ready")
        self.assertEqual(ok["deps_count"], 4)
        self.assertEqual(ok["deps_expected"], 4)
        self.assertEqual(ok["build_id"], "rc3rx6950")
        self.assertEqual(ok["version"], "1.0-rc3")

        # Older valid personal release (e.g. rollback of current -> releases/1.0-rc1) must also be accepted
        old_rel_xdg = self.root / "old-rel-xdg"
        old_rel_xdg.mkdir()
        make_synthetic_kit(old_rel_xdg, build_id="m5rx6950b", version="1.0-rc1", deps_count=2)
        old = os.environ.get("XDG_DATA_HOME")
        os.environ["XDG_DATA_HOME"] = str(old_rel_xdg)
        try:
            older = install.discover_personal_kit()
            self.assertTrue(older["available"])
            self.assertEqual(older["version"], "1.0-rc1")
            self.assertEqual(older["build_id"], "m5rx6950b")
        finally:
            if old is None:
                os.environ.pop("XDG_DATA_HOME", None)
            else:
                os.environ["XDG_DATA_HOME"] = old

        # Wrong edition.id must be rejected
        wrong_ed_xdg = self.root / "wrong-ed-xdg"
        wrong_ed_xdg.mkdir()
        make_synthetic_kit(wrong_ed_xdg, build_id="m5rx6950b", version="1.0-rc1", deps_count=2, edition_id="other-edition")
        os.environ["XDG_DATA_HOME"] = str(wrong_ed_xdg)
        try:
            bad_ed = install.discover_personal_kit()
            self.assertFalse(bad_ed["available"])
            self.assertEqual(bad_ed["status"], "invalid_manifest")
        finally:
            if old is None:
                os.environ.pop("XDG_DATA_HOME", None)
            else:
                os.environ["XDG_DATA_HOME"] = old

        # Escape symlink
        bad_xdg = self.root / "bad-xdg"
        bad_xdg.mkdir()
        make_synthetic_kit(bad_xdg, escape_symlink=True)
        old = os.environ.get("XDG_DATA_HOME")
        os.environ["XDG_DATA_HOME"] = str(bad_xdg)
        try:
            self.assertEqual(install.discover_personal_kit()["status"], "unsafe_symlink")
        finally:
            if old is None:
                os.environ.pop("XDG_DATA_HOME", None)
            else:
                os.environ["XDG_DATA_HOME"] = old

        # Missing dep
        miss_xdg = self.root / "miss-xdg"
        miss_xdg.mkdir()
        make_synthetic_kit(miss_xdg, deps_count=3, drop_one_dep=True)
        os.environ["XDG_DATA_HOME"] = str(miss_xdg)
        try:
            miss = install.discover_personal_kit()
            self.assertFalse(miss["available"])
            self.assertEqual(miss["status"], "missing_deps")
            self.assertEqual(miss["deps_count"], 2)
        finally:
            if old is None:
                os.environ.pop("XDG_DATA_HOME", None)
            else:
                os.environ["XDG_DATA_HOME"] = old

        # Symlink dep rejected
        sym_xdg = self.root / "sym-xdg"
        sym_xdg.mkdir()
        make_synthetic_kit(sym_xdg, deps_count=3, symlink_dep=True)
        os.environ["XDG_DATA_HOME"] = str(sym_xdg)
        try:
            sym = install.discover_personal_kit()
            self.assertFalse(sym["available"])
            self.assertEqual(sym["status"], "missing_deps")
            self.assertEqual(sym["deps_count"], 2)
        finally:
            if old is None:
                os.environ.pop("XDG_DATA_HOME", None)
            else:
                os.environ["XDG_DATA_HOME"] = old

    def test_cli_inspect_target_and_list_games_game_id(self):
        make_synthetic_kit(self.xdg_data, deps_count=2)
        steam_apps = self.xdg_data / "Steam/steamapps"
        game = steam_apps / "common/FFXVI Test"
        opti = game / "OptiScaler"
        (opti / "plugins").mkdir(parents=True)
        (game / "OptiScaler.ini").write_text("[FrameGen]\nOverlap=auto\n", encoding="utf-8")
        make_fake_pe(opti / "libxess_fg.dll")
        (steam_apps / "appmanifest_2515020.acf").write_text(
            '"AppState"\n{\n "appid" "2515020"\n "name" "FFXVI Test"\n "installdir" "FFXVI Test"\n}\n',
            encoding="utf-8",
        )

        # --list-games --json stays sanitized and includes stable game_id/layout/effective_target
        lg = run_cli("--list-games", "--json", home=self.home, xdg_data=self.xdg_data, xdg_config=self.xdg_config)
        self.assertEqual(lg.returncode, 0, lg.stderr)
        self.assertNotIn(str(self.home), lg.stdout)
        games = json.loads(lg.stdout)["games"]
        self.assertEqual(len(games), 1)
        g = games[0]
        self.assertTrue(g["game_id"].startswith("steam:2515020:"))
        self.assertEqual(g["layout"], "split_subdir")
        self.assertTrue(g["effective_target"].endswith("/FFXVI Test/OptiScaler"))

        # --inspect-target --json returns raw paths for internal backend + sanitized display fields
        report_file = self.root / "inspect-report.json"
        ins = run_cli("--inspect-target", str(game), "--json", "--report", str(report_file),
                      home=self.home, xdg_data=self.xdg_data, xdg_config=self.xdg_config)
        self.assertEqual(ins.returncode, 0, ins.stderr)
        data = json.loads(ins.stdout)
        self.assertEqual(data["layout"], "split_subdir")
        self.assertEqual(data["effective_target_raw"], str(opti.resolve()))
        self.assertTrue(data["effective_target"].startswith("~/"))
        self.assertTrue(data["kit"]["available"])
        self.assertTrue(data["can_install"])
        self.assertFalse(data["can_verify"])
        # Written report must sanitize home directory
        self.assertNotIn(str(self.home), report_file.read_text(encoding="utf-8"))

    def test_degraded_and_unmanaged_repair_flags_and_dryrun(self):
        make_synthetic_kit(self.xdg_data, deps_count=2)
        game = self.home / "Games" / "RepairGame"
        opti = game / "OptiScaler"
        (opti / "custom").mkdir(parents=True)
        (opti / "plugins").mkdir(parents=True)
        (game / "OptiScaler.ini").write_text("[FrameGen]\nOverlap=auto\n", encoding="utf-8")
        make_fake_pe(opti / "libxess_fg.dll")
        # Simulate user replacing OptiScaler: custom/ empty, old state.json + old ASI remain
        (opti / install.LOADER_REL).write_bytes(b"OLD_ASI")
        state_dir = opti / install.STATE_DIR_NAME
        state_dir.mkdir(parents=True)
        old_state = {
            "schema": 1,
            "name": "XeFG RDNA 2 - Linux/Proton",
            "version": "0.2.0-rdna2",
            "build_id": "fa83858f7f87",
            "installed_at": "2026-12-20T21:17:00Z",
            "files": {
                install.PROVIDER_REL: {
                    "size": 10, "sha256": "a" * 64, "role": "provider_dll",
                    "category": "A", "source": "payload", "mode": "0644",
                },
                install.LOADER_REL: {
                    "size": 7, "sha256": sha256_bytes(b"OLD_ASI"), "role": "loader_asi",
                    "category": "A", "source": "payload", "mode": "0644",
                },
            },
            "rollback": {"txid": "0123456789abcdef"},
        }
        (state_dir / "state.json").write_text(json.dumps(old_state), encoding="utf-8")

        ins = run_cli("--inspect-target", str(game), "--json",
                      home=self.home, xdg_data=self.xdg_data, xdg_config=self.xdg_config)
        self.assertEqual(ins.returncode, 0, ins.stderr)
        data = json.loads(ins.stdout)
        self.assertEqual(data["xefg_state"], "degraded")
        self.assertFalse(data["can_install"])
        self.assertTrue(data["can_repair"])
        self.assertFalse(data["can_rollback"])
        self.assertFalse(data["can_uninstall"])
        self.assertIn("Instalar XeFG", data["action_hint"])

        # --repair without --install must fail
        bad = run_cli("--repair", "--optiscaler-dir", str(game),
                      home=self.home, xdg_data=self.xdg_data, xdg_config=self.xdg_config)
        self.assertEqual(bad.returncode, 2)

        # Unmanaged manual without ownership proof must refuse blind repair (can_repair=False)
        (state_dir / "state.json").unlink()
        ins_man = run_cli("--inspect-target", str(game), "--json",
                          home=self.home, xdg_data=self.xdg_data, xdg_config=self.xdg_config)
        self.assertEqual(ins_man.returncode, 0, ins_man.stderr)
        dman = json.loads(ins_man.stdout)
        self.assertEqual(dman["xefg_state"], "unmanaged_manual")
        self.assertFalse(dman["can_repair"])
        self.assertFalse(dman["can_install"])
        self.assertFalse(dman["can_rollback"])

        # Symlink in .xefg-rdna2/ must be rejected during --install --repair --dry-run
        # Populate minimal valid provider_dll & loader_asi in synthetic kit so manifest validation passes
        kit = self._run_in_env(install.discover_personal_kit)
        payload_root = Path(kit["payload_dir_raw"])
        manifest = json.loads((payload_root / "manifest.json").read_text(encoding="utf-8"))
        for rel, role in ((install.PROVIDER_REL, "provider_dll"), (install.LOADER_REL, "loader_asi")):
            dst = payload_root / rel
            make_fake_pe(dst, timestamp=0x69CB0F4D, size_of_image=0x1000, version_str=None)
            raw = dst.read_bytes() + b"rc3rx6950\x00"
            dst.write_bytes(raw)
            manifest["files"].append({
                "path": rel, "role": role, "category": "A",
                "source": "payload", "size": len(raw), "sha256": sha256_bytes(raw),
            })
        (payload_root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        evil = self.root / "evil"
        evil.mkdir()
        (state_dir / "link").symlink_to(evil)
        dry_sym = run_cli("--install", "--repair", "--dry-run", "--non-interactive",
                          "--optiscaler-dir", str(game),
                          "--payload-dir", kit["payload_dir_raw"],
                          "--deps-dir", kit["deps_dir_raw"],
                          home=self.home, xdg_data=self.xdg_data, xdg_config=self.xdg_config)
        self.assertNotEqual(dry_sym.returncode, 0)
        self.assertIn("link simbólico", dry_sym.stderr.lower())

        # Remove evil symlink -> --dry-run passes without modifying old ASI, real --repair succeeds cleanly
        (state_dir / "link").unlink()
        (state_dir / "state.json").write_text(json.dumps(old_state), encoding="utf-8")
        sentinel = opti / "third_party_keep.txt"
        sentinel.write_text("keep-me\n", encoding="utf-8")
        dry_ok = run_cli("--install", "--repair", "--dry-run", "--non-interactive",
                         "--optiscaler-dir", str(game),
                         "--payload-dir", kit["payload_dir_raw"],
                         "--deps-dir", kit["deps_dir_raw"],
                         home=self.home, xdg_data=self.xdg_data, xdg_config=self.xdg_config)
        self.assertEqual(dry_ok.returncode, 0, dry_ok.stderr)
        self.assertEqual((opti / install.LOADER_REL).read_bytes(), b"OLD_ASI")

        real_ok = run_cli("--install", "--repair", "--non-interactive",
                          "--optiscaler-dir", str(game),
                          "--payload-dir", kit["payload_dir_raw"],
                          "--deps-dir", kit["deps_dir_raw"],
                          home=self.home, xdg_data=self.xdg_data, xdg_config=self.xdg_config)
        self.assertEqual(real_ok.returncode, 0, real_ok.stderr)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep-me\n")
        self.assertEqual((game / "OptiScaler.ini").read_text(encoding="utf-8"), "[FrameGen]\nOverlap=auto\n")
        ins_after = run_cli("--inspect-target", str(game), "--json",
                            home=self.home, xdg_data=self.xdg_data, xdg_config=self.xdg_config)
        after = json.loads(ins_after.stdout)
        self.assertEqual(after["xefg_state"], "installed")
        self.assertEqual(after["installed_build_id"], "rc3rx6950")
        self.assertFalse(after["can_repair"])


if __name__ == "__main__":
    unittest.main()
