# SPDX-License-Identifier: GPL-3.0-or-later
"""M13 exhaustive proof suite: P0-A transactional repair, failpoints, SIGKILL crash recovery,
and P0-B bidirectional version ordering & downgrade protection.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "tests/distribution"))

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


def _make_payload(root: Path, version: str, build_id: str, *,
                  edition_id: str | None = install.PERSONAL_EDITION_ID,
                  extra_tag: bytes = b"") -> Path:
    files = default_payload_files(build_id=build_id)
    if extra_tag:
        files[install.PROVIDER_REL] = files[install.PROVIDER_REL] + extra_tag
    write_payload(root, files, version=version, build_id=build_id)
    if edition_id is not None:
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


class M13TransactionalRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="xefg-m13-repair-")
        self.root = Path(self.tmp.name)
        self.p_rc2 = _make_payload(self.root / "payload-rc2", "1.0-rc2", "rc2rx6950")
        self.p_rc3 = _make_payload(self.root / "payload-rc3", "1.0-rc3", "rc3rx6950")
        self.p_101 = _make_payload(self.root / "payload-101", "1.0.1", "rc4rx6950")

    def tearDown(self):
        self.tmp.cleanup()

    def _setup_degraded_rc3_with_rc2_rollback(self, name: str = "game") -> tuple[Path, str, Path, Path]:
        """Install rc2 -> update to rc3 (creates rc2 rollback snapshot) -> degrade rc3 by deleting LICENSE."""
        opti = make_optiscaler(self.root / name)
        sentinel = opti / "user_sentinel.txt"
        sentinel.write_text("KEEP-USER-DATA\n", encoding="utf-8")
        self.assertEqual(_run_cli(
            "--install", "--non-interactive", "--optiscaler-dir", str(opti),
            "--payload-dir", str(self.p_rc2),
        ).returncode, 0)
        self.assertEqual(_run_cli(
            "--update", "--non-interactive", "--optiscaler-dir", str(opti),
            "--payload-dir", str(self.p_rc3),
        ).returncode, 0)
        st = install.load_state(opti)
        assert st is not None
        rb_txid = st["rollback"]["txid"]
        # Add an unknown user directory inside .xefg-rdna2/ and .xefg-rdna2/backups/ to prove preservation.
        unknown_note = opti / install.STATE_DIR_NAME / "user_notes.txt"
        unknown_note.write_text("do-not-delete\n", encoding="utf-8")
        unknown_bak = opti / install.STATE_DIR_NAME / "backups" / "manual-keep"
        unknown_bak.mkdir(parents=True, exist_ok=True)
        (unknown_bak / "keep.txt").write_text("manual-backup\n", encoding="utf-8")
        # Set non-default permission mode 0640 on a remaining managed file to test mode preservation on rollback/recovery.
        notice_path = opti / f"{install.PROVIDER_PREFIX}/NOTICE.md"
        os.chmod(notice_path, 0o640)
        # Degrade rc3 by removing LICENSE (simulating partial OptiScaler reinstall).
        (opti / f"{install.PROVIDER_PREFIX}/LICENSE").unlink()
        return opti, rb_txid, sentinel, unknown_note

    def _resolve(self, payload_dir: Path, work: Path):
        args = type("Args", (), {
            "payload_dir": str(payload_dir),
            "payload_archive": None,
            "deps_dir": None,
            "mfg_unlocker": None,
        })()
        _, resolved, _, _ = install._resolve_payload(args, work)
        return resolved

    def test_late_conflict_on_repair_preserves_everything(self):
        opti, rb_txid, sentinel, unknown_note = self._setup_degraded_rc3_with_rc2_rollback("late-conflict")
        rogue = opti / install.PROVIDER_PREFIX / "rogue_provider.dll"
        rogue.write_bytes(b"ROGUE")
        before = _snapshot_tree(opti)

        res = _run_cli(
            "--install", "--repair", "--non-interactive",
            "--optiscaler-dir", str(opti), "--payload-dir", str(self.p_rc3),
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("rogue_provider.dll", res.stderr)
        self.assertEqual(_snapshot_tree(opti), before)
        self.assertTrue((opti / install.STATE_DIR_NAME / "backups" / rb_txid / "previous.json").is_file())
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "KEEP-USER-DATA\n")
        self.assertEqual(unknown_note.read_text(encoding="utf-8"), "do-not-delete\n")

    def test_all_precommit_failpoints_preserve_degraded_state_and_rollback_snapshot(self):
        precommit_stages = (
            "after_staging",
            "after_backup",
            "after_journal",
            "mid_apply",
            "before_state_commit",
            "after_state_commit",
        )
        for stage in precommit_stages:
            with self.subTest(stage=stage):
                opti, rb_txid, sentinel, unknown_note = self._setup_degraded_rc3_with_rc2_rollback(f"fp-{stage}")
                before = _snapshot_tree(opti)
                work = self.root / f"work-{stage}"
                work.mkdir()
                resolved = self._resolve(self.p_rc3, work)

                def _boom(s: str, target_stage: str = stage):
                    if s == target_stage:
                        raise RuntimeError(f"injected failure at {s}")

                with mock.patch.object(install, "_failpoint", side_effect=_boom):
                    with self.assertRaises(install.DistError):
                        install.do_install(opti, resolved, repair=True)

                # Must restore exact pre-repair snapshot (including degraded LICENSE hole & 0640 mode & rc2 rollback)!
                self.assertEqual(_snapshot_tree(opti), before)
                self.assertFalse((opti / f"{install.PROVIDER_PREFIX}/LICENSE").exists())
                self.assertTrue((opti / install.STATE_DIR_NAME / "backups" / rb_txid / "previous.json").is_file())
                self.assertFalse((opti / install.STATE_DIR_NAME / "journal.json").exists())
                self.assertEqual(sentinel.read_text(encoding="utf-8"), "KEEP-USER-DATA\n")
                self.assertEqual(unknown_note.read_text(encoding="utf-8"), "do-not-delete\n")

    def test_postcommit_failpoints_finalize_cleanly_without_rolling_back(self):
        for stage in ("after_journal_committed", "post_commit_cleanup"):
            with self.subTest(stage=stage):
                opti, rb_txid, sentinel, unknown_note = self._setup_degraded_rc3_with_rc2_rollback(f"fp-{stage}")
                work = self.root / f"work-{stage}"
                work.mkdir()
                resolved = self._resolve(self.p_rc3, work)

                def _boom(s: str, target_stage: str = stage):
                    if s == target_stage:
                        raise RuntimeError(f"injected post-commit failure at {s}")

                with mock.patch.object(install, "_failpoint", side_effect=_boom):
                    with self.assertRaises(install.DistError):
                        install.do_install(opti, resolved, repair=True)

                # Run recovery TWICE -> first finishes cleanup if journal remained, second is idempotent no-op!
                rec1 = install.recover_interrupted(opti)
                rec2 = install.recover_interrupted(opti)
                if stage == "after_journal_committed":
                    self.assertTrue(rec1)
                self.assertFalse(rec2)

                # Repaired rc3 MUST stay committed and verify cleanly, with earlier rc2 rollback preserved!
                rc, errors, st = install.do_verify(opti, quiet=True)
                self.assertEqual(rc, 0, errors)
                assert st is not None
                self.assertEqual(st["version"], "1.0-rc3")
                self.assertEqual(st["rollback"]["txid"], rb_txid)
                self.assertTrue((opti / install.STATE_DIR_NAME / "backups" / rb_txid / "previous.json").is_file())
                self.assertEqual(sentinel.read_text(encoding="utf-8"), "KEEP-USER-DATA\n")
                self.assertEqual(unknown_note.read_text(encoding="utf-8"), "do-not-delete\n")

    def test_sigkill_precommit_and_postcommit_idempotent_recovery(self):
        helper = self.root / "sigkill_driver.py"
        helper.write_text(
            "import os, signal, sys\n"
            "from pathlib import Path\n"
            f"sys.path.insert(0, {str(REPO / 'tools')!r})\n"
            "import install\n"
            "target_stage = sys.argv[1]\n"
            "opti = Path(sys.argv[2])\n"
            "payload = Path(sys.argv[3])\n"
            "work = Path(sys.argv[4])\n"
            "def _kill(stage):\n"
            "    if stage == target_stage:\n"
            "        os.kill(os.getpid(), signal.SIGKILL)\n"
            "install._failpoint = _kill\n"
            "args = type('A', (), {'payload_dir': str(payload), 'payload_archive': None, 'deps_dir': None, 'mfg_unlocker': None})()\n"
            "_, resolved, _, _ = install._resolve_payload(args, work)\n"
            "install.do_install(opti, resolved, repair=True)\n",
            encoding="utf-8",
        )

        # 1) Pre-commit SIGKILL at mid_apply (upgrading degraded rc2 -> rc3 so DLL is overwritten before kill!)
        opti_pre = make_optiscaler(self.root / "sigkill-pre")
        sentinel = opti_pre / "sentinel.txt"
        sentinel.write_text("KEEP\n", encoding="utf-8")
        self.assertEqual(_run_cli(
            "--install", "--non-interactive", "--optiscaler-dir", str(opti_pre),
            "--payload-dir", str(self.p_rc2),
        ).returncode, 0)
        os.chmod(opti_pre / f"{install.PROVIDER_PREFIX}/NOTICE.md", 0o640)
        (opti_pre / f"{install.PROVIDER_PREFIX}/LICENSE").unlink()
        before_pre = _snapshot_tree(opti_pre)
        work_pre = self.root / "work-sigkill-pre"
        work_pre.mkdir()

        proc = subprocess.run([sys.executable, "-B", str(helper), "mid_apply", str(opti_pre), str(self.p_rc3), str(work_pre)],
                              check=False, capture_output=True)
        self.assertEqual(proc.returncode, -signal.SIGKILL)
        self.assertTrue((opti_pre / install.STATE_DIR_NAME / "journal.json").is_file())

        # Reopen in fresh process -> recover TWICE -> exact pre-crash degraded rc2 restored, 0640 preserved!
        self.assertTrue(install.recover_interrupted(opti_pre))
        self.assertFalse(install.recover_interrupted(opti_pre))
        self.assertEqual(_snapshot_tree(opti_pre), before_pre)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "KEEP\n")

        # 2) Post-commit SIGKILL at after_journal_committed
        opti_post, rb_txid, sentinel_post, _ = self._setup_degraded_rc3_with_rc2_rollback("sigkill-post")
        work_post = self.root / "work-sigkill-post"
        work_post.mkdir()
        proc2 = subprocess.run(
            [sys.executable, "-B", str(helper), "after_journal_committed", str(opti_post), str(self.p_rc3), str(work_post)],
            check=False, capture_output=True,
        )
        self.assertEqual(proc2.returncode, -signal.SIGKILL)
        self.assertTrue((opti_post / install.STATE_DIR_NAME / "journal.json").is_file())
        self.assertTrue(install.recover_interrupted(opti_post))
        self.assertFalse(install.recover_interrupted(opti_post))
        rc, errors, st = install.do_verify(opti_post, quiet=True)
        self.assertEqual(rc, 0, errors)
        assert st is not None
        self.assertEqual(st["rollback"]["txid"], rb_txid)
        self.assertEqual(sentinel_post.read_text(encoding="utf-8"), "KEEP-USER-DATA\n")

    def test_enospc_oserror_and_fsync_failure_preserve_state(self):
        opti, rb_txid, _, _ = self._setup_degraded_rc3_with_rc2_rollback("enospc")
        before = _snapshot_tree(opti)
        work = self.root / "work-enospc"
        work.mkdir()
        resolved = self._resolve(self.p_rc3, work)

        # Simulate ENOSPC during _apply_file
        with mock.patch.object(install, "_apply_file", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            with self.assertRaises(install.DistError):
                install.do_install(opti, resolved, repair=True)
        self.assertEqual(_snapshot_tree(opti), before)

        # Simulate os.replace failure mid-apply
        with mock.patch.object(os, "replace", side_effect=OSError(errno.EIO, "I/O error")):
            with self.assertRaises(install.DistError):
                install.do_install(opti, resolved, repair=True)
        self.assertEqual(_snapshot_tree(opti), before)
        self.assertTrue((opti / install.STATE_DIR_NAME / "backups" / rb_txid / "previous.json").is_file())

    def test_corrupt_journal_and_post_crash_user_edit_preserved(self):
        opti, _, _, _ = self._setup_degraded_rc3_with_rc2_rollback("corrupt-journal")
        jpath = opti / install.STATE_DIR_NAME / "journal.json"
        jpath.write_text("{truncated", encoding="utf-8")
        with self.assertRaises(install.DistError):
            install.recover_interrupted(opti)
        self.assertTrue(jpath.is_file())

        # Valid v2 journal with external user edit to a newly written file after crash -> must preserve edit!
        jpath.unlink()
        opti2 = make_optiscaler(self.root / "post-crash-edit")
        self.assertEqual(_run_cli(
            "--install", "--non-interactive", "--optiscaler-dir", str(opti2),
            "--payload-dir", str(self.p_rc2),
        ).returncode, 0)
        work = self.root / "work-pce"
        work.mkdir()
        resolved_rc3 = self._resolve(self.p_rc3, work)
        helper = self.root / "kill_update.py"
        helper.write_text(
            "import os, signal, sys\n"
            "from pathlib import Path\n"
            f"sys.path.insert(0, {str(REPO / 'tools')!r})\n"
            "import install\n"
            "install._failpoint = lambda s: os.kill(os.getpid(), signal.SIGKILL) if s == 'mid_apply' else None\n"
            "args = type('A', (), {'payload_dir': sys.argv[2], 'payload_archive': None, 'deps_dir': None, 'mfg_unlocker': None})()\n"
            "_, res, _, _ = install._resolve_payload(args, Path(sys.argv[3]))\n"
            "install.do_update(Path(sys.argv[1]), res)\n",
            encoding="utf-8",
        )
        p = subprocess.run([sys.executable, "-B", str(helper), str(opti2), str(self.p_rc3), str(work)],
                           check=False, capture_output=True)
        self.assertEqual(p.returncode, -signal.SIGKILL)
        # User externally modifies provider DLL after crash
        prov = opti2 / install.PROVIDER_REL
        prov.write_bytes(b"USER-POST-CRASH-EDIT")
        with self.assertRaises(install.DistError):
            install.recover_interrupted(opti2)
        self.assertEqual(prov.read_bytes(), b"USER-POST-CRASH-EDIT")

    def test_hardlink_user_modified_corrupted_state_and_unmanaged_refused(self):
        # 1) Hardlink refused on repair & install
        opti_hl = make_optiscaler(self.root / "hardlink-test")
        self.assertEqual(_run_cli(
            "--install", "--non-interactive", "--optiscaler-dir", str(opti_hl),
            "--payload-dir", str(self.p_rc3),
        ).returncode, 0)
        (opti_hl / f"{install.PROVIDER_PREFIX}/LICENSE").unlink()
        outside = self.root / "outside_hardlink_notice"
        os.link(opti_hl / f"{install.PROVIDER_PREFIX}/NOTICE.md", outside)
        res_hl = _run_cli(
            "--install", "--repair", "--non-interactive",
            "--optiscaler-dir", str(opti_hl), "--payload-dir", str(self.p_rc3),
        )
        self.assertNotEqual(res_hl.returncode, 0)
        self.assertIn("hardlink", res_hl.stderr.lower())

        # 2) User-modified managed file refused on repair (never overwrite local edits!)
        opti_mod, _, _, _ = self._setup_degraded_rc3_with_rc2_rollback("user-mod")
        notice = opti_mod / f"{install.PROVIDER_PREFIX}/NOTICE.md"
        notice.write_text("USER-CUSTOM-EDIT\n", encoding="utf-8")
        before_mod = _snapshot_tree(opti_mod)
        res_mod = _run_cli(
            "--install", "--repair", "--non-interactive",
            "--optiscaler-dir", str(opti_mod), "--payload-dir", str(self.p_rc3),
        )
        self.assertNotEqual(res_mod.returncode, 0)
        self.assertIn("modificado manualmente", res_mod.stderr.lower())
        self.assertEqual(_snapshot_tree(opti_mod), before_mod)

        # 3) Corrupted state.json with existing files -> refused without deleting!
        opti_cor = make_optiscaler(self.root / "corrupted-with-files")
        (opti_cor / install.LOADER_REL).parent.mkdir(parents=True, exist_ok=True)
        (opti_cor / install.LOADER_REL).write_bytes(b"MANUAL-LOADER")
        (opti_cor / install.STATE_DIR_NAME).mkdir(parents=True, exist_ok=True)
        (opti_cor / install.STATE_DIR_NAME / "state.json").write_text("{corrupt", encoding="utf-8")
        before_cor = _snapshot_tree(opti_cor)
        res_cor = _run_cli(
            "--install", "--repair", "--non-interactive",
            "--optiscaler-dir", str(opti_cor), "--payload-dir", str(self.p_rc3),
        )
        self.assertNotEqual(res_cor.returncode, 0)
        self.assertEqual(_snapshot_tree(opti_cor), before_cor)

        # 4) Corrupted state.json with NO managed files present -> safe repair succeeds & preserves unknown files!
        (opti_cor / install.LOADER_REL).unlink()
        keep = opti_cor / install.STATE_DIR_NAME / "keep_note.txt"
        keep.write_text("keep\n", encoding="utf-8")
        res_cor_ok = _run_cli(
            "--install", "--repair", "--non-interactive",
            "--optiscaler-dir", str(opti_cor), "--payload-dir", str(self.p_rc3),
        )
        self.assertEqual(res_cor_ok.returncode, 0, res_cor_ok.stderr)
        self.assertEqual(keep.read_text(encoding="utf-8"), "keep\n")

        # 5) Unmanaged manual without state.json -> refused on repair; byte-identical accepted with --adopt-existing
        opti_man = make_optiscaler(self.root / "unmanaged-manual")
        (opti_man / install.LOADER_REL).parent.mkdir(parents=True, exist_ok=True)
        (opti_man / install.LOADER_REL).write_bytes((self.p_rc3 / install.LOADER_REL).read_bytes())
        before_man = _snapshot_tree(opti_man)
        res_man_ref = _run_cli(
            "--install", "--repair", "--non-interactive",
            "--optiscaler-dir", str(opti_man), "--payload-dir", str(self.p_rc3),
        )
        self.assertNotEqual(res_man_ref.returncode, 0)
        self.assertEqual(_snapshot_tree(opti_man), before_man)
        res_man_adopt = _run_cli(
            "--install", "--adopt-existing", "--non-interactive",
            "--optiscaler-dir", str(opti_man), "--payload-dir", str(self.p_rc3),
        )
        self.assertEqual(res_man_adopt.returncode, 0, res_man_adopt.stderr)

    def test_post_preview_state_mutation_blocked_by_fingerprint(self):
        opti, _, _, _ = self._setup_degraded_rc3_with_rc2_rollback("toctou")
        fp1 = install.compute_state_fingerprint(opti)
        # External mutation happens between preview and execution!
        (opti / f"{install.PROVIDER_PREFIX}/NOTICE.md").write_text("CHANGED-AFTER-PREVIEW\n", encoding="utf-8")
        before = _snapshot_tree(opti)
        res = _run_cli(
            "--install", "--repair", "--non-interactive",
            "--expected-state-fingerprint", fp1,
            "--optiscaler-dir", str(opti), "--payload-dir", str(self.p_rc3),
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("mudou após a pré-visualização", res.stderr.lower())
        self.assertEqual(_snapshot_tree(opti), before)

    def test_repair_verify_rollback_to_rc2_and_uninstall_full_lifecycle(self):
        opti, rb_txid, sentinel, unknown_note = self._setup_degraded_rc3_with_rc2_rollback("full-lifecycle")
        # Dry-run writes nothing
        before = _snapshot_tree(opti)
        dry = _run_cli(
            "--install", "--repair", "--dry-run", "--non-interactive",
            "--optiscaler-dir", str(opti), "--payload-dir", str(self.p_rc3),
        )
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertEqual(_snapshot_tree(opti), before)

        # Real repair restores rc3 AND preserves rc2 rollback snapshot!
        rep = _run_cli(
            "--install", "--repair", "--non-interactive",
            "--optiscaler-dir", str(opti), "--payload-dir", str(self.p_rc3),
        )
        self.assertEqual(rep.returncode, 0, rep.stderr)
        ver = _run_cli("--verify", "--optiscaler-dir", str(opti))
        self.assertEqual(ver.returncode, 0, ver.stderr)
        st = install.load_state(opti)
        assert st is not None
        self.assertEqual(st["version"], "1.0-rc3")
        self.assertEqual(st["rollback"]["txid"], rb_txid)
        self.assertEqual(st["rollback"]["kind"], "previous_intact")

        # Explicit rollback restores rc2 cleanly!
        rb = _run_cli("--rollback", "--non-interactive", "--optiscaler-dir", str(opti))
        self.assertEqual(rb.returncode, 0, rb.stderr)
        st_rb = install.load_state(opti)
        assert st_rb is not None
        self.assertEqual(st_rb["version"], "1.0-rc2")
        self.assertEqual(st_rb["build_id"], "rc2rx6950")
        self.assertEqual(_run_cli("--verify", "--optiscaler-dir", str(opti)).returncode, 0)

        # Uninstall cleans managed files and preserves external sentinels & unknown notes
        un = _run_cli("--uninstall", "--non-interactive", "--optiscaler-dir", str(opti))
        self.assertEqual(un.returncode, 0, un.stderr)
        self.assertIsNone(install.load_state(opti))
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "KEEP-USER-DATA\n")
        self.assertEqual(unknown_note.read_text(encoding="utf-8"), "do-not-delete\n")

    def test_legacy_v1_journal_recovery_compatible(self):
        opti = make_optiscaler(self.root / "legacy-v1")
        self.assertEqual(_run_cli(
            "--install", "--non-interactive", "--optiscaler-dir", str(opti),
            "--payload-dir", str(self.p_rc2),
        ).returncode, 0)
        st_rc2 = install.load_state(opti)
        assert st_rc2 is not None
        txid = "abcdef0123456789"
        bak_dir = opti / install.STATE_DIR_NAME / "backups" / txid / "files"
        # Copy provider DLL into v1 backup and overwrite live DLL with rc3 DLL
        prov_bak = bak_dir / install.PROVIDER_REL
        prov_bak.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(opti / install.PROVIDER_REL, prov_bak)
        rc3_dll = (self.p_rc3 / install.PROVIDER_REL).read_bytes()
        (opti / install.PROVIDER_REL).write_bytes(rc3_dll)
        v1_journal = {
            "schema": 1,
            "txid": txid,
            "previous": st_rc2,
            "files": {install.PROVIDER_REL: {"size": len(rc3_dll), "sha256": _sha256(rc3_dll)}},
            "written_at": "2026-12-28T00:00:00Z",
        }
        (opti / install.STATE_DIR_NAME / "journal.json").write_text(json.dumps(v1_journal), encoding="utf-8")
        self.assertTrue(install.recover_interrupted(opti))
        self.assertFalse(install.recover_interrupted(opti))
        rc, errs, st_after = install.do_verify(opti, quiet=True)
        self.assertEqual(rc, 0, errs)
        assert st_after is not None
        self.assertEqual(st_after["version"], "1.0-rc2")


class M13VersionOrderingAndDowngradeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="xefg-m13-ver-")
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

    def test_strict_version_comparator_matrix(self):
        chain = [
            "0.0.0-adopted",
            "0.2.0-rdna2",
            "0.2.1-rdna2",
            "1.0-alpha1",
            "1.0-beta1",
            "1.0-rc1",
            "1.0-rc2",
            "1.0-rc3",
            "1.0-rc9",
            "1.0-rc10",
            "1.0",
            "1.0.1",
            "1.1",
            "1.10",
        ]
        for i in range(len(chain)):
            self.assertEqual(install.compare_content_versions(chain[i], chain[i]), 0)
            for j in range(i + 1, len(chain)):
                self.assertEqual(install.compare_content_versions(chain[i], chain[j]), -1,
                                 msg=f"expected {chain[i]} < {chain[j]}")
                self.assertEqual(install.compare_content_versions(chain[j], chain[i]), 1,
                                 msg=f"expected {chain[j]} > {chain[i]}")

        # Normalization equalities
        self.assertEqual(install.compare_content_versions("1.0", "1.0.0"), 0)
        self.assertEqual(install.compare_content_versions("1.0.0", "1.0.0+git123"), 0)
        self.assertEqual(install.compare_content_versions("1.0-rc3", "1.0.0-rc3"), 0)
        self.assertEqual(install.compare_content_versions("1.0.rc3", "1.0-rc3"), 0)

        # Unorderable / ambiguous strings -> None
        for bad in ("", "latest", "rc3", "1.0-custom", "1.0-dev1", "1.0.0.0", "foo.bar", None):
            self.assertIsNone(install.parse_content_version(bad), msg=f"should be unorderable: {bad!r}")
            self.assertIsNone(install.compare_content_versions("1.0-rc3", bad))

    def test_arch_vercmp_1_0_0_beats_1_0_rc3(self):
        vercmp = shutil.which("vercmp")
        if vercmp:
            out = subprocess.run([vercmp, "1.0.0-1", "1.0.rc3-1"], check=True, capture_output=True, text=True)
            self.assertGreater(int(out.stdout.strip()), 0)

    def test_downgrade_and_divergent_blocked_everywhere_including_yes_and_repair(self):
        p_rc2 = _make_payload(self.root / "p-rc2", "1.0-rc2", "rc2rx6950")
        p_rc3 = _make_payload(self.root / "p-rc3", "1.0-rc3", "rc3rx6950")
        p_rc3_alt = _make_payload(self.root / "p-rc3-alt", "1.0-rc3", "rc3alt999")
        p_rc3_div = _make_payload(self.root / "p-rc3-div", "1.0-rc3", "rc3rx6950", extra_tag=b"DIV")
        p_100_same = _make_payload(self.root / "p-100-same", "1.0.0", "rc3rx6950")
        # Make p_100_same have exact same file bytes as p_rc3 (packaging-only version bump)
        for rel in (install.PROVIDER_REL, install.LOADER_REL, install.BUILD_ID_REL):
            shutil.copyfile(p_rc3 / rel, p_100_same / rel)
        m_rc3 = json.loads((p_rc3 / "manifest.json").read_text(encoding="utf-8"))
        m_100_same = dict(m_rc3, version="1.0.0", edition=_edition_meta("1.0.0", "rc3rx6950"))
        (p_100_same / "manifest.json").write_text(json.dumps(m_100_same, indent=2) + "\n", encoding="utf-8")
        p_101 = _make_payload(self.root / "p-101", "1.0.1", "rc4rx6950")
        p_other_ed = _make_payload(self.root / "p-other-ed", "1.0.1", "rc4rx6950", edition_id="other-edition")

        opti = make_optiscaler(self.root / "game-ver")
        self.assertEqual(_run_cli(
            "--install", "--non-interactive", "--optiscaler-dir", str(opti), "--payload-dir", str(p_rc3),
            env_extra=self._env(),
        ).returncode, 0)

        # 1) RC3 installed + RC2 kit -> downgrade blocked in inspect, --update (--yes), --install, --repair, --dry-run!
        _install_personal_kit(self.xdg_data, p_rc2, "1.0-rc2")
        ins = _run_cli("--inspect-target", str(opti), "--json", env_extra=self._env())
        self.assertEqual(ins.returncode, 0, ins.stderr)
        d = json.loads(ins.stdout)
        self.assertEqual(d["transition"], "downgrade")
        self.assertFalse(d["update_available"])
        self.assertFalse(d["can_update"])
        self.assertFalse(d["can_repair"])

        for extra_flags in (
            ("--update", "--non-interactive", "--yes"),
            ("--update", "--dry-run", "--non-interactive"),
            ("--install", "--non-interactive", "--yes"),
            ("--install", "--repair", "--non-interactive", "--yes"),
        ):
            r = _run_cli(*extra_flags, "--optiscaler-dir", str(opti), "--payload-dir", str(p_rc2), env_extra=self._env())
            self.assertNotEqual(r.returncode, 0, msg=f"flags {extra_flags} must block downgrade")
        st = install.load_state(opti)
        assert st is not None
        self.assertEqual(st["version"], "1.0-rc3")

        # 2) Same version, different build_id -> blocked!
        _install_personal_kit(self.xdg_data, p_rc3_alt, "1.0-rc3-alt")
        d_alt = json.loads(_run_cli("--inspect-target", str(opti), "--json", env_extra=self._env()).stdout)
        self.assertEqual(d_alt["transition"], "same_version_different_build")
        self.assertFalse(d_alt["can_update"])
        r_alt = _run_cli("--update", "--non-interactive", "--yes",
                         "--optiscaler-dir", str(opti), "--payload-dir", str(p_rc3_alt), env_extra=self._env())
        self.assertNotEqual(r_alt.returncode, 0)

        # 3) Same version & same build_id, divergent content -> blocked!
        r_div = _run_cli("--update", "--non-interactive", "--yes",
                         "--optiscaler-dir", str(opti), "--payload-dir", str(p_rc3_div), env_extra=self._env())
        self.assertNotEqual(r_div.returncode, 0)

        # 4) Incompatible edition -> blocked!
        r_ed = _run_cli("--update", "--non-interactive", "--yes",
                        "--optiscaler-dir", str(opti), "--payload-dir", str(p_other_ed), env_extra=self._env())
        self.assertNotEqual(r_ed.returncode, 0)

        # 5) Packaging-only bump (1.0-rc3 -> 1.0.0 with identical frozen rc3rx6950 files) -> identical / idempotent!
        _install_personal_kit(self.xdg_data, p_100_same, "1.0.0-same")
        d_same = json.loads(_run_cli("--inspect-target", str(opti), "--json", env_extra=self._env()).stdout)
        self.assertEqual(d_same["transition"], "identical")
        self.assertFalse(d_same["update_available"])
        self.assertFalse(d_same["can_update"])
        before_same = _snapshot_tree(opti)
        r_same = _run_cli("--update", "--non-interactive",
                          "--optiscaler-dir", str(opti), "--payload-dir", str(p_100_same), env_extra=self._env())
        self.assertEqual(r_same.returncode, 0, r_same.stderr)
        self.assertEqual(_snapshot_tree(opti), before_same)

        # 6) Genuinely superior fixture 1.0.1 -> upgrade succeeds & explicit rollback back to 1.0-rc3 still works!
        _install_personal_kit(self.xdg_data, p_101, "1.0.1")
        d_up = json.loads(_run_cli("--inspect-target", str(opti), "--json", env_extra=self._env()).stdout)
        self.assertEqual(d_up["transition"], "upgrade")
        self.assertTrue(d_up["update_available"])
        self.assertTrue(d_up["can_update"])
        r_up = _run_cli("--update", "--non-interactive",
                        "--optiscaler-dir", str(opti), "--payload-dir", str(p_101), env_extra=self._env())
        self.assertEqual(r_up.returncode, 0, r_up.stderr)
        st_up = install.load_state(opti)
        assert st_up is not None
        self.assertEqual(st_up["version"], "1.0.1")

        # 7) Now 1.0.1 installed + 1.0-rc3 kit -> downgrade blocked!
        _install_personal_kit(self.xdg_data, p_rc3, "1.0-rc3")
        d_down = json.loads(_run_cli("--inspect-target", str(opti), "--json", env_extra=self._env()).stdout)
        self.assertEqual(d_down["transition"], "downgrade")
        self.assertFalse(d_down["can_update"])

        # 8) Explicit local snapshot rollback from 1.0.1 -> 1.0-rc3 still works!
        r_rb = _run_cli("--rollback", "--non-interactive", "--optiscaler-dir", str(opti), env_extra=self._env())
        self.assertEqual(r_rb.returncode, 0, r_rb.stderr)
        st_rb = install.load_state(opti)
        assert st_rb is not None
        self.assertEqual(st_rb["version"], "1.0-rc3")

        # 9) Installed 1.0.0 final + 1.0-rc3 kit (even with identical files!) -> downgrade blocked!
        opti_final = make_optiscaler(self.root / "game-final")
        self.assertEqual(_run_cli(
            "--install", "--non-interactive", "--optiscaler-dir", str(opti_final), "--payload-dir", str(p_100_same),
            env_extra=self._env(),
        ).returncode, 0)
        _install_personal_kit(self.xdg_data, p_rc3, "1.0-rc3")
        d_final_rc3 = json.loads(_run_cli("--inspect-target", str(opti_final), "--json", env_extra=self._env()).stdout)
        self.assertEqual(d_final_rc3["transition"], "downgrade")
        self.assertFalse(d_final_rc3["can_update"])
        self.assertNotEqual(_run_cli(
            "--update", "--non-interactive", "--yes",
            "--optiscaler-dir", str(opti_final), "--payload-dir", str(p_rc3), env_extra=self._env(),
        ).returncode, 0)


if __name__ == "__main__":
    unittest.main()
