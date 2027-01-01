import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from base_cache import entries, store


class CacheTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "source.blend"
        self.source.write_bytes(b"test asset")
        self.record = dict(vehicle="GT-1", revision="r1", state="candidate", variant="GT race",
                           sources=[dict(source="studio", author="artist", license="private")],
                           dimensions_mm=dict(wheelbase=2600), changes="fitted",
                           checks={k: dict(status="passed", evidence="report " + k)
                                   for k in ("white", "assembly", "reopen", "independent")},
                           open_items=["rear"])

    def test_variants_and_immutable_copy(self):
        store(self.root, self.source, self.record)
        self.source.write_bytes(b"changed")
        with self.assertRaises(FileExistsError):
            store(self.root, self.source, self.record)
        self.assertEqual(list(entries(self.root, "GT-1-road")), [])
        item, = entries(self.root, "GT-1")
        self.assertEqual(Path(item["path"]).read_bytes(), b"test asset")
        Path(item["path"]).write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            list(entries(self.root, "GT-1"))

    def test_missing_evidence_and_bad_ids(self):
        for changes in (dict(state="verified"), dict(revision=".."), dict(vehicle="../road"),
                        dict(sources=[]), dict(dimensions_mm={"width": -1})):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                store(self.root, self.source, dict(self.record, **changes))

    def test_verified_requires_every_check(self):
        record = dict(self.record, state="verified", open_items=[])
        for change in (dict(status="failed"), dict(status="pending"), dict(evidence=" ")):
            checks = dict(record["checks"])
            checks["independent"] = dict(checks["independent"], **change)
            with self.assertRaises(ValueError):
                store(self.root, self.source, dict(record, checks=checks))
        with self.assertRaises(ValueError):
            store(self.root, self.source, dict(record, checks=dict(white="record")))
        store(self.root, self.source, record)
        item, = entries(self.root, "GT-1")
        self.assertEqual(item["state"], "verified")

    def test_bad_filename_is_not_cached(self):
        backup = self.source.rename(self.source.with_suffix(".blend~"))
        with self.assertRaises(ValueError):
            store(self.root, backup, self.record)
        self.assertEqual(list(entries(self.root, "GT-1")), [])
