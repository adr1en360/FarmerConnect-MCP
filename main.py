"""Backward-compatible checkout entry point for existing MCP clients."""
from farmerconnect_mcp.server import (  # noqa: F401
    calculate_agro_metric, calculate_land_area, calculate_plant_density,
    convert_kg_to_lbs, convert_meters_to_feet, convert_time, convert_timezone,
    estimate_yield, forward_geocode, get_crop_info, get_current_datetime,
    get_timestamp, get_historical_weather, get_weather, get_weather_forecast, get_weather_now, mcp,
    relative_time, reverse_geocode, start, watering_advice,
)

if __name__ == "__main__":
    start()
