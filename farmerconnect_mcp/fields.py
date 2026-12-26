"""Local WGS84 field measurements."""
from typing import Any, Dict

from geographiclib.geodesic import Geodesic
from shapely.geometry import Polygon


def measure_field(geometry: Dict[str, Any]) -> Dict[str, Any]:
    """Measure a GeoJSON Polygon in [longitude, latitude]. Subtract holes from
    area and include their boundaries in perimeter. Returns m², ha and metres.
    """
    rings = geometry.get("coordinates")
    if geometry.get("type") != "Polygon" or "crs" in geometry or not isinstance(rings, list) or not rings:
        return {"error": "Supply a WGS84 GeoJSON Polygon geometry with coordinates."}

    remaining = 2000
    for ring in rings:
        if not isinstance(ring, list) or len(ring) < 4:
            return {"error": "Each ring needs at least four positions including closure."}
        remaining -= len(ring)
        if remaining < 0:
            return {"error": "A field may contain at most 2000 positions."}
        for point in ring:
            if (not isinstance(point, list) or len(point) != 2
                    or any(type(v) not in (float, int) for v in point)
                    or not -180 <= point[0] <= 180 or not -90 < point[1] < 90):
                return {"error": "Use numeric [longitude, latitude] pairs within range, excluding poles."}
        if ring[0] != ring[-1]:
            return {"error": "Close each ring by repeating the first position."}
        if len(set(map(tuple, ring[:-1]))) != len(ring) - 1:
            return {"error": "Only the closing position may repeat."}

    field = Polygon(rings[0], rings[1:])
    west, south, east, north = field.bounds
    if east - west > 1 or north - south > 1:
        return {"error": "Use a local field spanning at most one degree per axis without wrapping."}
    if not field.is_valid:
        return {"error": "Invalid field topology. Check crossings, zero area and hole placement."}

    area = perimeter = 0.0
    for index, ring in enumerate(rings):
        polygon = Geodesic.WGS84.Polygon()
        for lon, lat in ring[:-1]:
            polygon.AddPoint(lat, lon)
        _, length, signed_area = polygon.Compute()
        area += abs(signed_area) if index == 0 else -abs(signed_area)
        perimeter += length
    if not area > 0:
        return {"error": "Cannot resolve a positive field area."}
    return {"area_m2": area, "area_ha": area / 10000, "perimeter_m": perimeter}
