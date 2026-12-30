# SPDX-License-Identifier: GPL-3.0-or-later
"""Static distribution, documentation, licensing metadata, privacy and workflow checks."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import check_distribution  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
import install  # noqa: E402

FORBIDDEN_EXTENSIONS = {
    "dll", "asi", "exe", "spv", "dxil", "dxbc", "fatbin", "dylib", "so", "lib", "sys",
    "obj", "o", "a", "pdb", "ptx", "onnx", "safetensors", "zip", "7z", "rar", "tar", "gz",
    "tgz", "bz2", "xz", "zst", "whl", "msi", "iso", "img", "apk", "deb", "rpm", "nupkg",
    "jar", "log", "key", "pem", "pfx", "p12", "dmp", "bin",
}


class StaticDistributionTest(unittest.TestCase):
    def test_check_source_tree_and_distribution(self):
        for script in ("tools/check_source_tree.py", "tools/check_distribution.py"):
            result = subprocess.run([sys.executable, "-B", str(REPO / script)],
                                    cwd=REPO, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            self.assertIn("PASS", result.stdout)

    def test_components_metadata_and_hashes(self):
        data = json.loads((REPO / "packaging/components.json").read_text(encoding="utf-8"))
        external = json.loads((REPO / "external-sha256.json").read_text(encoding="utf-8"))
        self.assertEqual(len(external), 90)
        by_id = {item["id"]: item for item in data["components"]}
        for cid in ("runtime-layout-generated", "halfinputs-header", "xefgflowup-header",
                    "xefgsplatpadded-header", "glslang-windows-exe"):
            self.assertIn(cid, by_id)
            self.assertIn(by_id[cid]["category"], "ABCDE")
        self.assertEqual(by_id["runtime-layout-generated"]["category"], "E")
        self.assertFalse(by_id["runtime-layout-generated"]["build_required"])
        self.assertEqual(by_id["provider-dll"]["category"], "A")
        self.assertEqual(by_id["glslang-windows-exe"]["category"], "D")
        self.assertIn("glslangValidator", by_id["glslang-windows-exe"]["substitution"])
        for cid, rel in (
            ("halfinputs-header", "src/MfgPort/HalfInputs.h"),
            ("xefgflowup-header", "src/MfgPort/XeFGFlowUp.h"),
            ("xefgsplatpadded-header", "src/MfgPort/XeFGSplatPadded.h"),
            ("glslang-windows-exe", "third_party/glslang/glslang.exe"),
        ):
            self.assertEqual(by_id[cid]["sha256"], external[rel])
        for component in data["components"]:
            self.assertTrue(component["evidence"], component["id"])
            self.assertTrue(component["redistribution_conditions"], component["id"])
            self.assertIn(component["category"], data["category_definitions"])
        self.assertEqual(data["distribution_summary"]["chosen_strategy"].split()[0], "D")
        self.assertFalse(data["distribution_summary"]["public_source_package"] is None)

    def test_schema_parses_and_requires_managed_manifest(self):
        schema = json.loads((REPO / "packaging/manifest.schema.json").read_text(encoding="utf-8"))
        self.assertIn("2020-12", schema["$schema"])
        required = set(schema["required"])
        self.assertTrue({"schema", "name", "version", "build_id", "files"} <= required)
        item = schema["properties"]["files"]["items"]
        self.assertTrue({"path", "size", "sha256", "role", "source", "category"} <= set(item["required"]))

    def test_required_docs_and_readme_bilingual_content(self):
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        for token in (
            "Hybrid7", "Stock", "RX 6950 XT", "RDNA 2", "OptiScaler",
            "libxess_fg.dll", "MFGUnlocker-v1.7.3", "instalador", "install.sh",
            "--rollback", "--uninstall", "--verify", "--doctor", "--dry-run",
            "Final Fantasy XVI",
            "kedaitinh12", "realdody", "FakeMichau", "dashdogy", "MFG-Unlocker",
            "Intel XeSS", "GitHub Actions", "dados pessoais",
        ):
            self.assertIn(token, readme, msg=f"README missing {token}")
        self.assertIn("## English", readme)
        english = readme.split("## English", 1)[1]
        for token in ("OptiScaler", "libxess_fg.dll", "Hybrid7", "Stock", "GPL",
                      "install.sh", "rollback", "uninstall", "GitHub Actions",
                      "personal", "FakeMichau", "realdody", "dashdogy"):
            self.assertIn(token, english, msg=f"English README missing {token}")
        self.assertNotIn("releases/latest", readme)
        self.assertNotIn("img.shields.io/github/v/release", readme)
        for rel, tokens in {
            "docs/rdna2/DISTRIBUTION-AUDIT.md": ("MFG-Unlocker", "FakeMichau", "v1.7.3", "build-22",
                                                    "Intel", "LICENSE", "RuntimeLayout.generated.h"),
            "docs/rdna2/DEPENDENCIES.md": ("RuntimeLayout.generated.h", "HalfInputs.h", "XeFGFlowUp.h",
                                              "XeFGSplatPadded.h", "glslang.exe", "prepare_local_deps.py",
                                              "category E", "Category E"),
            "docs/rdna2/DISTRIBUTION.md": ("Strategy D", "Strategy A", "Hybrid7", "0.2.0-rdna2",
                                             "blocked", "local preparation"),
            "docs/rdna2/INSTALLATION.md": ("--doctor", "--install", "--verify", "--update",
                                             "--rollback", "--uninstall", "--dry-run", "--offline",
                                             "prepare_local_deps.py", "libxess_fg.dll"),
            "docs/rdna2/TROUBLESHOOTING.md": ("OptiScaler.ini", "libxess_fg.dll", "rollback",
                                                "journal", "SHA-256", "link simbólico"),
            "docs/rdna2/COMPATIBILITY.md": ("1002:73a5", "Hybrid7", "Stock", "RDNA 2", "OptiScaler",
                                              "Not verified"),
            "CHANGELOG.md": ("0.2.0-rdna2", "install.sh", "category E"),
            "docs/ci-disabled/release-distribution.yml": ("--draft", "workflow_dispatch", "contents: write",
                                                            "source-only", "forbidden"),
        }.items():
            text = (REPO / rel).read_text(encoding="utf-8")
            for token in tokens:
                self.assertIn(token, text, msg=f"{rel} missing {token}")

    def test_local_markdown_links_exist(self):
        markdown_files = [REPO / "README.md", REPO / "NOTICE.md", REPO / "CHANGELOG.md"]
        markdown_files += sorted((REPO / "docs/rdna2").glob("*.md")) if (REPO / "docs/rdna2").is_dir() else []
        markdown_files += sorted((REPO / "docs/linux").glob("*.md")) if (REPO / "docs/linux").is_dir() else []
        markdown_files += [REPO / "packaging/README.md", REPO / "gui/README.md"]
        link_re = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
        for path in markdown_files:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            for target in link_re.findall(text):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                clean = target.split("#", 1)[0]
                if not clean:
                    continue
                resolved = (path.parent / clean).resolve()
                self.assertTrue(resolved.exists(), msg=f"{path.relative_to(REPO)} -> {target} missing")

    def test_no_private_strings_or_forbidden_files_in_public_tree(self):
        patterns = [
            re.compile(r"/home/(?!user\b|username\b|<user>|example\b|FICTICIO\b)[a-zA-Z0-9._-]+(?:/|\b)"),
            re.compile(r"[A-Za-z]:\\Users\\(?!user\b|username\b|<user>|Public\b)[a-zA-Z0-9._-]+", re.I),
            re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
            re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
            re.compile(r"AKIA[0-9A-Z]{16}"),
            re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        ]
        text_extensions = {"md", "txt", "py", "sh", "json", "yml", "yaml", "cpp", "h", "hlsl",
                           "hlsli", "comp", "ps1", "bat", "vcxproj", "sln", "asm", "csv"}
        for path in sorted(REPO.rglob("*")):
            if ".git" in path.parts or "__pycache__" in path.parts:
                continue
            if not path.is_file() or path.is_symlink():
                continue
            suffix = path.suffix.lower().lstrip(".")
            self.assertNotIn(suffix, FORBIDDEN_EXTENSIONS, msg=f"forbidden file in tree: {path}")
            if suffix not in text_extensions and suffix != "gitignore":
                continue
            data = path.read_bytes()
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                continue
            for pattern in patterns:
                match = pattern.search(text)
                if match is not None:
                    self.fail(f"{path.relative_to(REPO)} matched forbidden pattern {match.group(0)[:40]!r}")
        for relative in ("src/MfgPort/HalfInputs.h", "src/MfgPort/XeFGFlowUp.h",
                         "src/MfgPort/XeFGSplatPadded.h", "src/MfgPort/RuntimeLayout.generated.h",
                         "third_party/glslang/glslang.exe"):
            self.assertFalse((REPO / relative).exists(), msg=f"excluded external file present: {relative}")

    def test_installer_entrypoint_syntax_and_shellcheck(self):
        install_sh = REPO / "install.sh"
        self.assertTrue(install_sh.is_file())
        self.assertTrue(install_sh.stat().st_mode & 0o111)
        result = subprocess.run(["bash", "-n", str(install_sh)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        shellcheck = shutil.which("shellcheck")
        if shellcheck:
            check = subprocess.run([shellcheck, "-S", "warning", str(install_sh)],
                                   capture_output=True, text=True)
            self.assertEqual(check.returncode, 0, msg=check.stdout + check.stderr)
        else:
            self.skipTest("shellcheck not installed")

    def test_workflows_permissions_pinning_and_inactive_template(self):
        workflows = sorted((REPO / ".github/workflows").glob("*.yml"))
        self.assertEqual([p.name for p in workflows], ["cachyos-release.yml", "linux.yml", "windows-build.yml"])
        release = workflows[0].read_text(encoding="utf-8")
        self.assertIn("contents: write", release)
        self.assertNotIn("pull_request", release)
        self.assertNotIn("branches:", release)
        self.assertRegex(release, r"uses:\s+actions/checkout@[0-9a-f]{40}")
        self.assertIn("persist-credentials: false", release)
        self.assertIn("tags: ['v1.0.0-3']", release)
        self.assertIn("gh release create v1.0.0-3", release)
        self.assertIn("--verify-tag", release)
        self.assertIn("sha256sum -c SHA256SUMS", release)
        active = (REPO / ".github/workflows/linux.yml").read_text(encoding="utf-8")
        self.assertIn("permissions:", active)
        self.assertIn("contents: read", active)
        self.assertNotIn("contents: write", active)
        self.assertNotIn("pull_request_target", active)
        self.assertRegex(active, r"uses:\s+actions/checkout@[0-9a-f]{40}")
        self.assertIn("tools/check_source_tree.py", active)
        self.assertIn("tools/check_distribution.py", active)
        self.assertIn("shellcheck", active)
        self.assertIn("tests/distribution", active)
        self.assertIn("audit-linux.sh quick", active)
        self.assertNotIn("gh release", active)
        self.assertNotIn("docker push", active)
        win = (REPO / ".github/workflows/windows-build.yml").read_text(encoding="utf-8")
        self.assertIn("permissions:", win)
        self.assertIn("contents: read", win)
        self.assertNotIn("contents: write", win)
        self.assertNotIn("pull_request_target", win)
        self.assertRegex(win, r"uses:\s+actions/checkout@[0-9a-f]{40}")
        self.assertIn("tools/generate_shader_headers.py", win)
        self.assertIn("tools/CheckExports.py", win)
        self.assertNotIn("gh release", win)
        template = REPO / "docs/ci-disabled/release-distribution.yml"
        self.assertTrue(template.is_file())
        text = template.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", text)
        self.assertNotIn("pull_request:", text)
        self.assertNotIn("pull_request_target", text)
        self.assertIn("--draft", text)
        self.assertIn("source-only", text)
        self.assertIn("forbidden", text)
        self.assertRegex(text, r"uses:\s+actions/checkout@[0-9a-f]{40}")
        self.assertNotIn("tools/check_source_tree.py", active.split("jobs:", 1)[0])

    def test_four_excluded_headers_documented_individually(self):
        for rel in ("src/MfgPort/HalfInputs.h", "src/MfgPort/XeFGFlowUp.h",
                    "src/MfgPort/XeFGSplatPadded.h", "src/MfgPort/RuntimeLayout.generated.h"):
            self.assertFalse((REPO / rel).exists())
        deps = (REPO / "docs/rdna2/DEPENDENCIES.md").read_text(encoding="utf-8")
        for token in ("HalfInputs.h", "XeFGFlowUp.h", "XeFGSplatPadded.h",
                      "RuntimeLayout.generated.h", "glslang.exe", "glslangValidator",
                      "prepare_local_deps.py"):
            self.assertIn(token, deps)

    def test_experimental_ids_match_runtime_and_docs(self):
        policy = (REPO / "src/Timing/AbPolicy.h").read_text()
        ids = policy.split("kExperimentalRx6000Ids{", 1)[1].split("};", 1)[0]
        devices = re.findall(r"0x([0-9a-f]{4})u", ids.lower())
        self.assertEqual(len(devices), 8)
        self.assertEqual(set(devices), install.EXPERIMENTAL_RX6000)
        self.assertNotIn(install.REFERENCE_GPU[1], devices)
        doc = (REPO / "docs/rdna2/COMPATIBILITY.md").read_text().lower()
        for device in devices:
            self.assertIn(device, doc)

    def test_installer_version_and_help(self):
        import contextlib
        import io
        self.assertEqual(install.VERSION, "0.2.0-rdna2")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(install.main(["--help"]), 0)
            self.assertEqual(install.main(["--version"]), 0)
        for flag in ("--doctor", "--status", "--list-profiles", "--list-games", "--json"):
            self.assertIn(flag, output.getvalue())

    def test_linux_packaging_and_gui_metadata(self):
        desktop = (REPO / "packaging/xefg-rdna2-gui.desktop").read_text(encoding="utf-8")
        for token in ("[Desktop Entry]", "Type=Application", "Exec=xefg-rdna2-gui",
                      "TryExec=xefg-rdna2-gui", "Icon=xefg-rdna2", "Categories=Utility;",
                      "Name[pt_BR]=", "Comment[pt_BR]="):
            self.assertIn(token, desktop)
        icon = (REPO / "packaging/icons/hicolor/scalable/apps/xefg-rdna2.svg").read_text(encoding="utf-8")
        self.assertIn("<svg", icon)
        self.assertIn("</svg>", icon)
        for rel in ("gui/CMakeLists.txt", "gui/qml/Main.qml", "gui/src/backend.cpp",
                    "gui/smoke-test.sh", "tools/package-linux.py"):
            path = REPO / rel
            self.assertTrue(path.is_file(), rel)
            self.assertNotIn("__pycache__", path.parts)
        self.assertTrue((REPO / "gui/smoke-test.sh").stat().st_mode & 0o111)
        pkg = (REPO / "tools/package-linux.py").read_text(encoding="utf-8")
        for token in ("git archive", "PKGBUILD", "xefg-rdna2-gui.desktop", "python3 -B"):
            self.assertIn(token, pkg)


if __name__ == "__main__":
    unittest.main()
