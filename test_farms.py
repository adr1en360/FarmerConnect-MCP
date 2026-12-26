import os
import tempfile
import unittest
from pathlib import Path

from farmerconnect_mcp.farms import FarmStore


class FarmTests(unittest.TestCase):
    def test_reject_bad_values_and_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = FarmStore(Path(tmp).resolve())
            for area in (0, -1, float("inf"), float("nan")):
                self.assertIn("error", store.register("Test", area, "Rice"))
            self.assertIn("error", store.register(" ", 2, "Rice"))
            saved = store.register("A's plot", 1.5, "Rice")
            self.assertIn("error", store.register(" a'S PLOT ", 3, "Beans"))
            self.assertEqual(store.get(saved["farm_id"]), saved)
            self.assertIn("error", store.get("' OR 1=1 --"))

    def test_future_schema_and_relative_dir_rejected(self):
        from contextlib import closing
        with self.assertRaises(ValueError):
            FarmStore(Path("relative"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()
            with closing(FarmStore(path).connect()) as db:
                db.execute("PRAGMA user_version = 99")
            with self.assertRaises(ValueError):
                FarmStore(path)

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_private_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "data"
            store = FarmStore(path)
            self.assertEqual(path.stat().st_mode & 0o777, 0o700)
            self.assertEqual(store.path.stat().st_mode & 0o777, 0o600)
            store.path.unlink()
            store.path.symlink_to(path / "other")
            with self.assertRaises(ValueError):
                FarmStore(path)
            path.chmod(0o755)
            with self.assertRaises(ValueError):
                FarmStore(path)

    def test_upgrade_activity_order_and_bounds(self):
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()
            original = FarmStore(path)
            farm = original.register("Synthetic", 1, "Rice")
            with closing(original.connect()) as db:
                db.execute("DROP TABLE activities")
                db.execute("PRAGMA user_version = 1")
            store = FarmStore(path)
            key = farm["farm_id"]
            self.assertEqual(store.get(key), farm)
            for note in (" ", "x" * 501, "a\nb"):
                self.assertIn("error", store.record(key, "2024-02-29", note))
            for limit, offset in ((0, 0), (101, 0), (5, -1), (1, 2**63)):
                self.assertIn("error", store.history(key, limit, offset))
            first = store.record(key, "2024-02-29", "A")
            older = store.record(key, "2024-02-28", "B")
            last = store.record(key, "2024-02-29", "C")
            self.assertEqual(store.history(key, 2), {"activities": [last, first], "next_offset": 2})
            self.assertEqual(store.history(key, 2, 2), {"activities": [older], "next_offset": None})
