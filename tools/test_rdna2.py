# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the RDNA 2 launcher/analyzer regressions from tests/rdna2_launcher."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE = unittest.defaultTestLoader.discover(
    str(ROOT / 'tests/rdna2_launcher'), pattern='test_*.py')
RESULT = unittest.TextTestRunner(verbosity=2).run(SUITE)
sys.exit(0 if RESULT.wasSuccessful() else 1)
