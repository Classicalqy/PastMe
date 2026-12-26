"""Contract checks for the fictional UI fixture, separate from personal exports."""

from unittest import TestCase

from dearme.coverage import SNAPSHOTS
from dearme.showcase import STORIES, build_showcase


class ShowcaseTests(TestCase):
    def test_visible_records_match_each_cutoff(self):
        data = build_showcase()
        self.assertTrue(data["synthetic"])
        self.assertEqual(tuple(s["key"] for s in data["snapshots"]), SNAPSHOTS)
        for snap in data["snapshots"]:
            expected = [s for s in STORIES if s.day[:7] <= snap["key"]]
            ids = [item["id"] for item in snap["items"]]
            self.assertEqual(ids, [s.day for s in expected])
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual([m["text"] for m in snap["items"]], [s.quote for s in expected])
            self.assertTrue(set(snap["greeting"]["sources"]).issubset(ids))

    def test_first_exhibit_is_independent_of_last(self):
        snapshots = build_showcase()["snapshots"]
        first, last = snapshots[0], snapshots[-1]
        self.assertNotIn("示波器", str(first))
        self.assertIn("示波器", str(last))
