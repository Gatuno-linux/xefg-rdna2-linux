# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

from cadence import analyze_dict, format_report


class CadenceTest(unittest.TestCase):
    def fixture(self):
        # 22 s of alternating 8/12 ms KMS flips around 10 ms (100 Hz).  Present
        # entries stay evenly spaced at 10 ms while generated/real GPU completion
        # takes 3/5 ms, so completion intervals alternate 12/8 ms.
        origin = 1_000_000_000
        drm = []
        vblank = origin
        for i in range(2200):
            drm.append({"sample_ns": str(vblank), "seq": str(100 + i),
                        "vblank_ns": str(vblank), "vrr_enabled": "1"})
            vblank += 8_000_000 if i % 2 == 0 else 12_000_000
        rows = []
        t = origin + 1_501_000_000
        for i in range(2000):
            role = "generated" if i % 2 == 0 else "real"
            gpu_after_ms = "3.0" if role == "generated" else "5.0"
            rows.append({"present": str(t), "role": role, "gpu_after_ms": gpu_after_ms})
            t += 10_000_000
        return rows, drm

    def test_completion_explains_kms_alternation(self):
        rows, drm = self.fixture()
        result = analyze_dict(rows, drm)
        self.assertEqual(result["sequence_gaps"], 0)
        self.assertEqual(result["vrr_samples"], ["1"])
        self.assertEqual(result["present_entry"]["count"], 1999)
        self.assertTrue(result["present_entry"]["lag1"] is None
                        or abs(result["present_entry"]["lag1"]) < 0.2)
        self.assertLess(result["gpu_completion"]["lag1"], -0.9)
        self.assertLess(result["kms"]["lag1"], -0.9)
        self.assertAlmostEqual(result["gpu_completion"]["mean_ms"], 10.0, places=2)
        self.assertAlmostEqual(result["kms"]["mean_ms"], 10.0, places=2)
        self.assertAlmostEqual(min(result["gpu_completion"]["alternating_medians_ms"]), 8.0, places=6)
        self.assertAlmostEqual(max(result["gpu_completion"]["alternating_medians_ms"]), 12.0, places=6)
        self.assertEqual(result["gpu_completion_transitions"]["generated->real"]["median_ms"], 12.0)
        self.assertEqual(result["gpu_completion_transitions"]["real->generated"]["median_ms"], 8.0)
        self.assertIn("Conclusão GPU", format_report(result))

    def test_missing_calibration_is_reported_not_used(self):
        rows, drm = self.fixture()
        rows[5]["gpu_after_ms"] = ""
        result = analyze_dict(rows, drm)
        self.assertEqual(result["window"]["missing_gpu_completion"], 1)
        self.assertEqual(result["window"]["gpu_completion_rows"], len(rows) - 1)

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            analyze_dict([], [])
        rows, drm = self.fixture()
        with self.assertRaises(ValueError):
            analyze_dict(rows[:2], drm)


if __name__ == "__main__":
    unittest.main()
