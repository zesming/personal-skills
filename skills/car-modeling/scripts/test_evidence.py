"""Run in Blender with --background --python-exit-code 1 --python scripts/test_evidence.py."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

try:
    import bpy
except ModuleNotFoundError as error:
    raise unittest.SkipTest("Evidence tests need Blender") from error

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_views import evidence_groups


def view(name, source, use="fit", **extra):
    return {"camera": name, "photo": name,
            "evidence": {"source": source, "subject": "real", "use": use, **extra}}


class EvidenceTests(unittest.TestCase):
    def test_inconsistent_reuse(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name, data in (("a", b"one"), ("b", b"two"), ("copy", b"one")):
                (root / name).write_bytes(data)
            base = view("a", "original")
            for other in (view("a", "new", "holdout"), view("copy", "new", "holdout"),
                          view("b", "original", "holdout"), view("b", "original", subject="model")):
                with self.subTest(other=other), self.assertRaises(ValueError):
                    evidence_groups([base, other], root)

    def test_frame_identity(self):
        base = view("a", "orbit.mov", time_s=0)
        spare = view("b", "orbit.mov", "holdout", time_s=8)
        self.assertEqual(evidence_groups([base, spare]), {"real/fit": ["a"], "real/holdout": ["b"]})
        spare["evidence"]["time_s"] = 0
        with self.assertRaises(ValueError):
            evidence_groups([base, spare])

    def test_legacy_and_self_checks(self):
        views = [{"camera": "left", "photo": "left.png"}, {"camera": "under"}]
        self.assertEqual(evidence_groups(views), {"unclassified": ["left"]})


if __name__ == "__main__":
    result = unittest.main(argv=[__file__], exit=False)
    if not result.result.wasSuccessful():
        raise RuntimeError("Evidence tests failed")
