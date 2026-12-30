"""Run with Python and NumPy: python scripts/test_contours.py."""
import unittest

import numpy as np

import contours


class ContourTests(unittest.TestCase):
    def test_aligned_ends_do_not_hide_bulge(self):
        mask = np.zeros((8, 9), bool)
        mask[2:5, :] = True
        mask[5:7, 3:6] = True
        ref, model = contours.scan(mask, "top", np.array([[0, 3], [8, 3]]))
        result = contours.score(ref, model, len(ref), 1)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["delta_xy_px"], [0, -2])
        self.assertEqual(result["longest_run"]["samples"], 3)
        self.assertEqual(result["worst_at"], [3, 3])

    def test_missing_rows_are_pending_even_when_hits_match(self):
        mask = np.eye(6, dtype=bool)[::-1]
        mask[2] = False
        for side in ("top", "bottom", "left", "right"):
            ref, model = contours.scan(mask, side, np.array([[0, 0], [5, 5]]))
            result = contours.score(ref, model, len(ref), 0)
            self.assertEqual(result["status"], "pending")
            self.assertEqual(result["first_missing"], [3, 3])
            self.assertEqual(result["measured"], 5)
            self.assertEqual(result["max_px"], 0)

    def test_matching_boxes_do_not_hide_different_boundaries(self):
        square = np.array([[1, 1], [9, 1], [9, 9], [1, 9], [1, 1]], float)
        notch = np.insert(square, 1, [[4, 1], [5, 4], [6, 1]], axis=0)
        for a, b in ((square, notch), (notch, square)):
            result = contours.score(*contours.pair(a, b), tolerance=2)
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["max_px"], 3)
        self.assertEqual(contours.score(*contours.pair(square, square[::-1]), 0)["status"], "passed")

    def test_partial_and_absent_plans_cannot_pass(self):
        self.assertEqual(contours.coverage({})["status"], "pending")
        report = contours.coverage({"one": dict(status="passed", measured=7, covered=True),
                                    "two": dict(status="pending", measured=3, covered=False)})
        self.assertEqual(report["measured"], ["one", "two"])
        self.assertEqual(report["covered"], ["one"])
        self.assertEqual(report["status"], "pending")

    def test_bad_direction_or_binding_rejected(self):
        spec = dict(side="top", reference=[[0, 1], [2, 3]], tolerance=1)
        for change in (dict(side="up"), dict(tolerance=-1), dict(reference=[[2, 1], [1, 3]]),
                       dict(reference=[[0, 0], [8, 1]]), dict(vertices=[0, 1])):
            with self.assertRaises(ValueError):
                contours.validate({"edge": spec | change}, 8, 8, True)
        with self.assertRaises(ValueError):
            contours.validate({"edge": spec}, 8, 8, False)


if __name__ == "__main__":
    unittest.main()
