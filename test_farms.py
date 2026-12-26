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
