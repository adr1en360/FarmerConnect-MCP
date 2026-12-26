import unittest

from farmerconnect_mcp.fields import measure_field


class FieldTests(unittest.TestCase):
    def test_unsupported_or_invalid(self):
        a, b, c = [3, 6], [3.01, 6], [3, 6.01]
        ring = [a, b, c, a]
        outside = [[3.1, 6], [3.2, 6], [3.1, 6.1], [3.1, 6]]
        for rings in (None, [], [None], [ring, outside], [ring * 501],
                      [[a, b, b, c, a]], [[a, b, [3.02, 6], a]],
                      [[a, b, [3, 8], a]], [[[179.9, 0], [-179.9, 0], [179.9, 1], [179.9, 0]]]):
            self.assertIn("error", measure_field({"type": "Polygon", "coordinates": rings}))
        for point in ([3, True], ["3", 6], [3, 6, 0], [3, 90], [181, 6],
                      [float("nan"), 6], [3, float("inf")], None):
            result = measure_field({"type": "Polygon", "coordinates": [[a, b, point, a]]})
            self.assertEqual(set(result), {"error"})
            self.assertNotIn("3.01", result["error"])
        for attrs in ({"type": "Feature"}, {"type": "Polygon", "crs": {}}):
            self.assertIn("error", measure_field(dict(attrs, coordinates=[ring])))
