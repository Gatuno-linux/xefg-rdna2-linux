# SPDX-License-Identifier: GPL-3.0-or-later
"""M14 regression suite: same build_id with divergent content must NEVER be classified
as upgrade, even when the candidate version is strictly higher (e.g. 1.0-rc3 -> 1.0.0).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_DEFAULT_REPO = Path(__file__).resolve().parents[2]
REPO = Path(os.environ.get("XEFG_TEST_REPO_ROOT", str(_DEFAULT_REPO))).resolve()
TEST_SUPPORT_DIR = Path(__file__).resolve().parent
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))
if str(TEST_SUPPORT_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_SUPPORT_DIR))

import install  # noqa: E402
from fixture_utils import default_payload_files, make_optiscaler, write_payload  # noqa: E402


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _edition_meta(version: str, build_id: str, edition_id: str = install.PERSONAL_EDITION_ID) -> dict:
    return {
        "id": edition_id,
        "name": install.PERSONAL_EDITION_NAME,
        "version": version,
        "pe_build_id": build_id,
        "channel": "personal-local",
        "target_gpu": "1002:73a5",
        "reference_profile": "hybrid7",
        "fallback_profile": "stock",
    }


def _make_state_and_manifest(
    *,
    inst_version: str = "1.0-rc3",
    inst_build: str | None = "rc3rx6950",
    tgt_version: str = "1.0.0",
    tgt_build: str | None = "rc3rx6950",
    edition_id: str = install.PERSONAL_EDITION_ID,
    use_by_path: bool = False,
) -> tuple[dict, dict]:
    base_files = {
        install.PROVIDER_REL: {
            "size": 1024,
            "sha256": "1" * 64,
            "role": "provider_dll",
            "category": "A",
            "source": "payload",
            "mode": "0644",
        },
        install.LOADER_REL: {
            "size": 512,
            "sha256": "2" * 64,
            "role": "loader_asi",
            "category": "A",
            "source": "payload",
            "mode": "0644",
        },
        install.BUILD_ID_REL: {
            "size": 9,
            "sha256": "3" * 64,
            "role": "build_id",
            "category": "A",
            "source": "payload",
            "mode": "0644",
        },
    }
    state = {
        "schema": install.STATE_SCHEMA,
        "name": install.PERSONAL_EDITION_NAME,
        "version": inst_version,
        "build_id": inst_build,
        "installed_at": "2026-12-28T00:00:00Z",
        "edition": _edition_meta(inst_version, inst_build or "", edition_id=edition_id),
        "files": {k: dict(v) for k, v in base_files.items()},
        "rollback": None,
    }
    manifest_files = [
        {
            "path": rel,
            "size": info["size"],
            "sha256": info["sha256"],
            "role": info["role"],
            "category": info["category"],
            "source": info["source"],
        }
        for rel, info in base_files.items()
    ]
    manifest: dict = {
        "schema": install.MANIFEST_SCHEMA,
        "name": install.PERSONAL_EDITION_NAME,
        "version": tgt_version,
        "build_id": tgt_build,
        "edition": _edition_meta(tgt_version, tgt_build or "", edition_id=edition_id),
        "files": manifest_files,
    }
    if use_by_path:
        manifest["_by_path"] = {e["path"]: e for e in manifest_files}
    return state, manifest


def _sync_manifest_indices(manifest: dict, *, include_by_path: bool) -> dict:
    if include_by_path:
        manifest["_by_path"] = {e["path"]: e for e in manifest["files"]}
    else:
        manifest.pop("_by_path", None)
    return manifest


def _make_consistent_payload(
    root: Path,
    version: str,
    build_id: str,
    *,
    mutate_provider_same_size: bool = False,
    mutate_provider_diff_size: bool = False,
    add_extra_file: bool = False,
    remove_notice: bool = False,
    rename_notice: bool = False,
    edition_id: str = install.PERSONAL_EDITION_ID,
) -> Path:
    files = default_payload_files(build_id=build_id)
    if mutate_provider_same_size:
        raw = bytearray(files[install.PROVIDER_REL])
        # Flip one unused byte inside the padding region (before embedded build_id marker).
        raw[0x120] ^= 0x5A
        assert len(raw) == len(files[install.PROVIDER_REL])
        files[install.PROVIDER_REL] = bytes(raw)
    if mutate_provider_diff_size:
        files[install.PROVIDER_REL] = files[install.PROVIDER_REL] + b"\x00\x00\x00\x00"
    if add_extra_file:
        files[f"{install.PROVIDER_PREFIX}/extra_asset.txt"] = b"EXTRA\n"
    if remove_notice:
        files.pop(f"{install.PROVIDER_PREFIX}/NOTICE.md", None)
    if rename_notice:
        data = files.pop(f"{install.PROVIDER_PREFIX}/NOTICE.md")
        files[f"{install.PROVIDER_PREFIX}/NOTICE-RENAMED.md"] = data
    write_payload(root, files, version=version, build_id=build_id)
    mpath = root / "manifest.json"
    m = json.loads(mpath.read_text(encoding="utf-8"))
    m["edition"] = _edition_meta(version, build_id, edition_id=edition_id)
    mpath.write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return root


def _install_personal_kit(xdg_data: Path, payload_src: Path, release_name: str) -> None:
    base = xdg_data / "xefg-rdna2-rx6950xt-personal"
    rel = base / "releases" / release_name
    kit_payload = rel / "kit" / "payload"
    deps_dir = rel / "deps" / "xefg_mfg_programs"
    if rel.exists():
        shutil.rmtree(rel)
    shutil.copytree(payload_src, kit_payload)
    deps_dir.mkdir(parents=True, exist_ok=True)
    current = base / "current"
    if current.is_symlink() or current.exists():
        current.unlink()
    current.symlink_to(f"releases/{release_name}")


def _snapshot_tree(root: Path) -> dict[str, tuple[str, str | int]]:
    snap: dict[str, tuple[str, str | int]] = {}
    for cur, dirs, files in os.walk(root):
        dirs.sort()
        files.sort()
        cur_p = Path(cur)
        for d in dirs:
            p = cur_p / d
            rel = p.relative_to(root).as_posix()
            snap[rel] = ("symlink" if p.is_symlink() else "dir", 0)
        for f in files:
            p = cur_p / f
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                snap[rel] = ("symlink", os.readlink(p))
            else:
                st = p.stat()
                snap[rel] = ("file", f"{stat.S_IMODE(st.st_mode):04o}:{_sha256(p.read_bytes())}")
    return snap


def _run_cli(*args: str, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-B", str(REPO / "tools/install.py"), *args],
        text=True, capture_output=True, check=False, env=env,
    )


class M14DivergentContentUnitTests(unittest.TestCase):
    def test_higher_version_same_build_divergent_dll_hash_blocked(self):
        for use_by_path in (False, True):
            with self.subTest(use_by_path=use_by_path):
                state, manifest = _make_state_and_manifest(
                    inst_version="1.0-rc3",
                    inst_build="rc3rx6950",
                    tgt_version="1.0.0",
                    tgt_build="rc3rx6950",
                    use_by_path=use_by_path,
                )
                # Change ONLY the DLL SHA-256 while preserving the exact size.
                for entry in manifest["files"]:
                    if entry["path"] == install.PROVIDER_REL:
                        entry["sha256"] = "9" * 64
                _sync_manifest_indices(manifest, include_by_path=use_by_path)
                tr = install.classify_transition(state, manifest)
                self.assertEqual(tr["code"], "divergent_content", tr)
                self.assertFalse(tr["allow_install"])
                self.assertFalse(tr["allow_update"])
                self.assertFalse(tr["allow_repair"])

    def test_all_divergence_kinds_list_and_by_path(self):
        cases = ("same_size_hash", "diff_size", "added_path", "removed_path", "renamed_path")
        for use_by_path in (False, True):
            for kind in cases:
                with self.subTest(use_by_path=use_by_path, kind=kind):
                    state, manifest = _make_state_and_manifest(
                        inst_version="1.0-rc3",
                        inst_build="rc3rx6950",
                        tgt_version="1.0.0",
                        tgt_build="rc3rx6950",
                        use_by_path=use_by_path,
                    )
                    if kind == "same_size_hash":
                        manifest["files"][0]["sha256"] = "a" * 64
                    elif kind == "diff_size":
                        manifest["files"][0]["size"] += 4
                        manifest["files"][0]["sha256"] = "b" * 64
                    elif kind == "added_path":
                        manifest["files"].append({
                            "path": f"{install.PROVIDER_PREFIX}/extra.bin",
                            "size": 10,
                            "sha256": "c" * 64,
                            "role": "asset",
                            "category": "A",
                            "source": "payload",
                        })
                    elif kind == "removed_path":
                        manifest["files"] = [e for e in manifest["files"] if e["path"] != install.LOADER_REL]
                    elif kind == "renamed_path":
                        for entry in manifest["files"]:
                            if entry["path"] == install.LOADER_REL:
                                entry["path"] = "plugins/dlssg_to_xefg_loader_renamed.asi"
                    _sync_manifest_indices(manifest, include_by_path=use_by_path)
                    tr = install.classify_transition(state, manifest)
                    self.assertEqual(tr["code"], "divergent_content", tr)
                    self.assertFalse(tr["allow_install"])
                    self.assertFalse(tr["allow_update"])
                    self.assertFalse(tr["allow_repair"])

    def test_missing_or_invalid_build_ids_never_equal(self):
        for bad_a, bad_b in ((None, None), ("", ""), ("INVALID", "INVALID")):
            with self.subTest(bad_a=bad_a, bad_b=bad_b):
                state, manifest = _make_state_and_manifest(
                    inst_version="1.0-rc3",
                    inst_build=bad_a,
                    tgt_version="1.0-rc3",
                    tgt_build=bad_b,
                )
                tr = install.classify_transition(state, manifest)
                self.assertNotEqual(tr["code"], "identical")
                self.assertEqual(tr["code"], "same_version_different_build")
                self.assertFalse(tr["allow_update"])
                self.assertFalse(tr["allow_repair"])

    def test_packaging_metadata_and_legitimate_transitions_preserved(self):
        # Packaging metadata differs, managed files & valid build_id identical -> identical!
        state, manifest = _make_state_and_manifest(
            inst_version="1.0-rc3",
            inst_build="rc3rx6950",
            tgt_version="1.0.0",
            tgt_build="rc3rx6950",
            use_by_path=True,
        )
        manifest["packaging_note"] = "pkgrel 2 metadata only"
        tr_same = install.classify_transition(state, manifest)
        self.assertEqual(tr_same["code"], "identical")
        self.assertFalse(tr_same["allow_update"])
        self.assertTrue(tr_same["allow_repair"])

        # Downgrade keeps priority even when build_id matches & files diverge.
        state_hi, manifest_lo = _make_state_and_manifest(
            inst_version="1.0.0",
            inst_build="rc3rx6950",
            tgt_version="1.0-rc3",
            tgt_build="rc3rx6950",
            use_by_path=True,
        )
        manifest_lo["files"][0]["sha256"] = "d" * 64
        _sync_manifest_indices(manifest_lo, include_by_path=True)
        tr_down = install.classify_transition(state_hi, manifest_lo)
        self.assertEqual(tr_down["code"], "downgrade")
        self.assertFalse(tr_down["allow_update"])
        self.assertFalse(tr_down["allow_repair"])

        # Legitimate higher version with NEW build_id -> upgrade allowed.
        state_up, manifest_up = _make_state_and_manifest(
            inst_version="1.0-rc3",
            inst_build="rc3rx6950",
            tgt_version="1.0.1",
            tgt_build="rc4rx6950",
            use_by_path=True,
        )
        manifest_up["files"][0]["sha256"] = "e" * 64
        _sync_manifest_indices(manifest_up, include_by_path=True)
        tr_up = install.classify_transition(state_up, manifest_up)
        self.assertEqual(tr_up["code"], "upgrade")
        self.assertTrue(tr_up["allow_update"])
        self.assertTrue(tr_up["allow_repair"])


class M14DivergentContentIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="xefg-m14-div-")
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.xdg_data = self.root / "xdg-data"
        self.xdg_config = self.root / "xdg-config"
        for d in (self.home, self.xdg_data, self.xdg_config):
            d.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _env(self) -> dict[str, str]:
        return {
            "HOME": str(self.home),
            "XDG_DATA_HOME": str(self.xdg_data),
            "XDG_CONFIG_HOME": str(self.xdg_config),
        }

    def test_consistent_divergent_payload_blocked_across_cli_and_preserves_rollback(self):
        p_rc2 = _make_consistent_payload(self.root / "p-rc2", "1.0-rc2", "rc2rx6950")
        p_rc3 = _make_consistent_payload(self.root / "p-rc3", "1.0-rc3", "rc3rx6950")
        variants = {
            "same_size_hash": _make_consistent_payload(
                self.root / "p-100-samesize", "1.0.0", "rc3rx6950", mutate_provider_same_size=True),
            "diff_size": _make_consistent_payload(
                self.root / "p-100-diffsize", "1.0.0", "rc3rx6950", mutate_provider_diff_size=True),
            "added_file": _make_consistent_payload(
                self.root / "p-100-added", "1.0.0", "rc3rx6950", add_extra_file=True),
            "removed_file": _make_consistent_payload(
                self.root / "p-100-removed", "1.0.0", "rc3rx6950", remove_notice=True),
            "renamed_file": _make_consistent_payload(
                self.root / "p-100-renamed", "1.0.0", "rc3rx6950", rename_notice=True),
        }

        # Confirm each synthetic payload passes independent payload validation (not failing before comparison).
        for name, pdir in variants.items():
            with self.subTest(validate_payload=name):
                work = self.root / f"work-val-{name}"
                work.mkdir()
                args = type("Args", (), {
                    "payload_dir": str(pdir), "payload_archive": None, "deps_dir": None, "mfg_unlocker": None,
                })()
                install._resolve_payload(args, work)

        # Install rc2 -> update to rc3 (creates real rc2 rollback snapshot).
        opti = make_optiscaler(self.root / "game-opti")
        sentinel = opti / "user_sentinel.txt"
        sentinel.write_text("KEEP-M14\n", encoding="utf-8")
        self.assertEqual(_run_cli(
            "--install", "--non-interactive", "--optiscaler-dir", str(opti), "--payload-dir", str(p_rc2),
            env_extra=self._env(),
        ).returncode, 0)
        self.assertEqual(_run_cli(
            "--update", "--non-interactive", "--optiscaler-dir", str(opti), "--payload-dir", str(p_rc3),
            env_extra=self._env(),
        ).returncode, 0)
        st_rc3 = install.load_state(opti)
        assert st_rc3 is not None
        rb_txid = st_rc3["rollback"]["txid"]
        before = _snapshot_tree(opti)

        for name, pdir in variants.items():
            with self.subTest(variant=name):
                _install_personal_kit(self.xdg_data, pdir, f"1.0.0-{name}")
                ins = _run_cli("--inspect-target", str(opti), "--json", env_extra=self._env())
                self.assertEqual(ins.returncode, 0, ins.stderr)
                data = json.loads(ins.stdout)
                self.assertEqual(data["transition"], "divergent_content", data)
                self.assertFalse(data["update_available"])
                self.assertFalse(data["can_update"])
                self.assertFalse(data["can_repair"])
                self.assertIn("divergente", data["transition_reason_pt"].lower())

                for flags in (
                    ("--update", "--non-interactive"),
                    ("--update", "--non-interactive", "--yes"),
                    ("--update", "--dry-run", "--non-interactive"),
                    ("--install", "--non-interactive", "--yes"),
                    ("--install", "--repair", "--non-interactive", "--yes"),
                    ("--install", "--adopt-existing", "--non-interactive", "--yes"),
                ):
                    r = _run_cli(*flags, "--optiscaler-dir", str(opti), "--payload-dir", str(pdir),
                                 env_extra=self._env())
                    self.assertNotEqual(r.returncode, 0, msg=f"{name} {flags} must fail")
                    self.assertIn("divergent_content", r.stderr)

                self.assertEqual(_snapshot_tree(opti), before)
                self.assertTrue((opti / install.STATE_DIR_NAME / "backups" / rb_txid / "previous.json").is_file())
                self.assertEqual(sentinel.read_text(encoding="utf-8"), "KEEP-M14\n")

        # Explicit rollback to rc2 still works after all blocked attempts.
        rb = _run_cli("--rollback", "--non-interactive", "--optiscaler-dir", str(opti), env_extra=self._env())
        self.assertEqual(rb.returncode, 0, rb.stderr)
        st_after = install.load_state(opti)
        assert st_after is not None
        self.assertEqual(st_after["version"], "1.0-rc2")
        self.assertEqual(st_after["build_id"], "rc2rx6950")

    def test_degraded_identical_manifest_repair_still_works(self):
        p_rc3 = _make_consistent_payload(self.root / "p-rc3-rep", "1.0-rc3", "rc3rx6950")
        opti = make_optiscaler(self.root / "game-repair")
        self.assertEqual(_run_cli(
            "--install", "--non-interactive", "--optiscaler-dir", str(opti), "--payload-dir", str(p_rc3),
            env_extra=self._env(),
        ).returncode, 0)
        (opti / f"{install.PROVIDER_PREFIX}/LICENSE").unlink()
        _install_personal_kit(self.xdg_data, p_rc3, "1.0-rc3")
        ins = json.loads(_run_cli("--inspect-target", str(opti), "--json", env_extra=self._env()).stdout)
        self.assertEqual(ins["xefg_state"], "degraded")
        self.assertEqual(ins["transition"], "identical")
        self.assertTrue(ins["can_repair"])
        rep = _run_cli("--install", "--repair", "--non-interactive", "--optiscaler-dir", str(opti),
                       "--payload-dir", str(p_rc3), env_extra=self._env())
        self.assertEqual(rep.returncode, 0, rep.stderr)
        self.assertEqual(_run_cli("--verify", "--optiscaler-dir", str(opti), env_extra=self._env()).returncode, 0)


if __name__ == "__main__":
    unittest.main()
