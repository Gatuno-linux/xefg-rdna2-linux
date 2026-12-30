import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import online_setup as online


class OnlineTests(unittest.TestCase):
    def test_reject_modified_download(self):
        with tempfile.TemporaryDirectory() as d:
            stream = io.BytesIO(b"modified")
            stream.url = online.INTEL[0]
            with patch.object(online.urllib.request, "urlopen", return_value=stream):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    online.fetch(online.INTEL, Path(d) / "test.dll")

    def test_no_host_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "game.exe").touch()
            (root / "DXGI.dll").write_bytes(b"keep")
            with patch.object(online, "fetch", side_effect=AssertionError):
                with self.assertRaises(ValueError):
                    online.prepare(root, True)
            self.assertEqual((root / "DXGI.dll").read_bytes(), b"keep")

    def test_atomic_no_replace(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "src").touch()
            (root / "dst").symlink_to("missing")
            with self.assertRaises(OSError):
                online.move_new(root / "src", root / "dst")
            self.assertTrue((root / "dst").is_symlink())
