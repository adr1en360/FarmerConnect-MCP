import asyncio
from functools import wraps
import datetime
import logging
import os
import math
from typing import Dict, Any
from pathlib import Path

import pytz
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

if __package__:
    from . import transport
    from .fields import measure_field
    from .water import estimate_crop_water_demand
    from .budget import simulate_farm_budget
    from .planting import assess_planting_window
    from .risks import assess_weather_risks
    from .geocoding import Geocoder, GeocodingUnavailable, LocationIQ, OpenMeteoGeocoder
    from .crops import CropProvider, CropUnavailable, LocalCrops, Wikipedia
    from .weather import OpenMeteo, WeatherProvider, WeatherUnavailable
else:  # Direct execution of server.py from a checkout
    import transport
    from fields import measure_field
    from water import estimate_crop_water_demand
    from budget import simulate_farm_budget
    from planting import assess_planting_window
    from risks import assess_weather_risks
    from geocoding import Geocoder, GeocodingUnavailable, LocationIQ, OpenMeteoGeocoder
    from crops import CropProvider, CropUnavailable, LocalCrops, Wikipedia
    from weather import OpenMeteo, WeatherProvider, WeatherUnavailable

mcp = FastMCP("farmerconnect-mcp", lifespan=transport.lifespan)
mcp.tool()(measure_field)
mcp.tool()(estimate_crop_water_demand)
mcp.tool()(simulate_farm_budget)
mcp.tool()(assess_planting_window)
mcp.tool()(assess_weather_risks)


def network_tool(fn):
    """Register a coroutine with MCP and retain the synchronous Python entry point."""
    mcp.tool()(fn)

    @wraps(fn)
    def call(*args, **kwargs):
        return asyncio.run(fn(*args, **kwargs))

    return call

logging.basicConfig(level=logging.INFO)


load_dotenv(Path(__file__).resolve().parent.parent / ".env")
LOCATIONIQ_API_KEY = os.getenv("LOCATIONIQ_API_KEY")

# HTTPX logs full query strings at INFO, including the LocationIQ key.
logging.getLogger("httpx").setLevel(logging.WARNING)
CROP_DB = Path(__file__).with_name("crop_database.json")
TIMEOUT = 10.0
crop_providers: tuple[CropProvider, ...] = (LocalCrops(CROP_DB), Wikipedia(TIMEOUT))

# --- AGRICULTURAL TOOLS ---

@network_tool
async def get_crop_info(crop_name: str, location: str) -> Dict[str, Any]:
    """
    Provides encyclopedic information about a specific crop in a given location.

    This tool first checks a local, Africa-centric database for information.
    If the crop is not found, it will attempt to find information using Wikipedia.

    Args:
        crop_name (str): The common name of the crop (e.g., 'maize', 'cassava').
        location (str): The location (e.g., 'Kenya', 'Nigeria') to provide context.
                         (Note: Location is not used in the local database V1).

    Returns:
        A dictionary containing details about the crop, or an error message.
    """
    name = crop_name.strip()
    if not name or "|" in name or "\x1f" in name:
        return {"error": "Supply one non-empty crop name."}
    try:
        for provider in crop_providers:
            result = await provider.lookup(name)
            if result is not None:
                return result
    except CropUnavailable as exc:
        return {"error": str(exc)}
    return {"error": f"Crop '{name}' not found in local database or on Wikipedia."}


@mcp.tool()
def calculate_agro_metric(calculation_type: str, inputs: Dict[str, Any]) -> Dict[str, Any]:
    """
    Perform basic agricultural calculations and unit conversions.

    Supports operations such as land area, plant density, yield estimation,
    and simple conversions for weight (kg ↔ lbs) and length (meters ↔ feet).

    Args:
        calculation_type (str): The type of calculation to perform.
        inputs (dict): Input parameters required for the chosen calculation.

    Returns:
        dict: A result dictionary with the computed value and unit,
              or an "error" key if the request is invalid.
    """
    def number(key, *, positive=False):
        value = inputs[key]
        if isinstance(value, bool):
            raise ValueError(key)
        n = float(value)
        if not math.isfinite(n) or n < 0 or (positive and n == 0):
            raise ValueError(key)
        return n

    def unit(key):
        label = inputs[key]
        if not isinstance(label, str) or not label.strip():
            raise ValueError(key)
        return label.strip()

    try:
        if calculation_type == "land_area":
            result = number("length", positive=True) * number("width", positive=True)
            key, label = "area", "square " + unit("unit")
        elif calculation_type == "plant_density":
            count = number("plant_count")
            if not count.is_integer():
                raise ValueError("plant_count")
            result = count / number("area", positive=True)
            key, label = "density", "plants per " + unit("area_unit")
        elif calculation_type == "yield_estimate":
            result = number("area", positive=True) * number("avg_yield_per_unit")
            key, label = "estimated_yield", "kg"
        elif calculation_type in ("convert_weight", "convert_length"):
            source, label, factor = (
                ("kg", "lbs", 2.20462) if calculation_type == "convert_weight"
                else ("meters", "feet", 3.28084)
            )
            if (inputs["from_unit"], inputs["to_unit"]) != (source, label):
                return {"error": f"Expected {source} to {label}."}
            key, result = "value", number("value") * factor
        else:
            return {"error": "Unknown calculation type."}
        if not math.isfinite(result):
            raise ValueError("result")
        return {key: result, "unit": label}
    except (KeyError, TypeError, ValueError, OverflowError):
        return {"error": "Check required fields, units and finite non-negative values. "
                         "Dimensions and areas must be positive and counts must be whole numbers."}


def valid_coordinates(lat, lng):
    return -90 <= lat <= 90 and -180 <= lng <= 180


weather_provider: WeatherProvider = OpenMeteo(timeout=TIMEOUT)
_WEATHER_ERROR = "Weather service unavailable or invalid response."


@network_tool
async def get_weather_now(lat: float, lng: float) -> Dict[str, Any]:
    """Get modelled current conditions. Read current_units and current.interval (seconds)."""
    if not valid_coordinates(lat, lng):
        return {"error": "Coordinates out of range."}
    try:
        active = transport.session.get()
        if active is not None:
            return await active.current(lat, lng, weather_provider.current)
        return await weather_provider.current(lat, lng)
    except WeatherUnavailable:
        return {"error": _WEATHER_ERROR}


@network_tool
async def get_weather_forecast(lat: float, lng: float, days: int = 7) -> Dict[str, Any]:
    """Get 1–16 days of Open-Meteo forecasts by local date, starting today."""
    if not 1 <= days <= 16:
        return {"error": "Forecast days must be between 1 and 16."}
    if not valid_coordinates(lat, lng):
        return {"error": "Coordinates out of range."}
    try:
        return await weather_provider.forecast(lat, lng, days)
    except WeatherUnavailable:
        return {"error": _WEATHER_ERROR}


@network_tool
async def get_historical_weather(lat: float, lng: float, start_date: str, end_date: str) -> Dict[str, Any]:
    """ERA5 reanalysis for 1–366 local days inclusive (YYYY-MM-DD), ending at least
    five days before today's UTC date. Modelled precipitation and temperature, not station readings.
    """
    if not valid_coordinates(lat, lng):
        return {"error": "Coordinates out of range."}
    try:
        start, end = map(datetime.date.fromisoformat, (start_date, end_date))
        if start.isoformat() != start_date or end.isoformat() != end_date:
            raise ValueError
    except ValueError:
        return {"error": "Use calendar dates in YYYY-MM-DD format."}
    if start.year < 1940 or not 0 <= (end - start).days < 366:
        return {"error": "Request 1 to 366 consecutive days starting in 1940 or later."}
    if (datetime.datetime.now(datetime.UTC).date() - end).days < 5:
        return {"error": "ERA5 has a publication delay. End at least five days before today (UTC)."}
    try:
        return await weather_provider.history(lat, lng, start, end)
    except WeatherUnavailable:
        return {"error": "Historical weather unavailable or incomplete. Try an earlier range or retry later."}


@network_tool
async def forward_geocode(place_name: str, country_code: str = "") -> Dict[str, Any]:
    """Find a town by name and optional ISO country code (NG for Nigeria).
    Uses Open-Meteo without a key, LocationIQ when configured. Confirm ambiguous results.
    """
    query = place_name.strip()
    code = country_code.strip().upper()
    if len(query) < 2 or (code and not (len(code) == 2 and code.isascii() and code.isalpha())):
        return {"error": "Supply a place and optionally a two-letter country code."}
    provider: Geocoder = (
        LocationIQ(LOCATIONIQ_API_KEY, TIMEOUT) if LOCATIONIQ_API_KEY else OpenMeteoGeocoder(TIMEOUT)
    )
    try:
        matches = [match.model_dump() for match in await provider.search(query, code)]
    except GeocodingUnavailable:
        return {"error": "Geocoding service unavailable or invalid response."}
    if not matches:
        return {"error": "Location not found.", "status": "NOT_FOUND"}
    if len(matches) > 1:
        return {"error": "Confirm a location before proceeding.", "candidates": matches}
    return dict(place_name=query, source=provider.source, **matches[0])


@network_tool
async def reverse_geocode(lat: float, lng: float) -> Dict[str, Any]:
    """
    Converts geographic coordinates into a place name.

    Args:
        lat (float): The latitude in decimal degrees.
        lng (float): The longitude in decimal degrees.

    Returns:
        A dictionary with the 'formatted_address' or an error message.
    """
    if not valid_coordinates(lat, lng):
        return {"error": "Coordinates out of range."}
    if not LOCATIONIQ_API_KEY:
        return {"error": "Geocoding API key not configured on server."}

    try:
        address = await LocationIQ(LOCATIONIQ_API_KEY, TIMEOUT).reverse(lat, lng)
    except GeocodingUnavailable:
        return {"error": "Geocoding service unavailable or invalid response."}
    if address is None:
        return {"error": "Location not found.", "status": "ERROR"}
    return {"lat": lat, "lng": lng, "formatted_address": address, "status": "OK"}


# --- TIME UTILITY TOOLS ---

@mcp.tool()
def get_current_datetime() -> Dict[str, str]:
    """
    Gets the server's current date and time in UTC.

    Returns:
        A dictionary containing the current date, time,
        and full ISO 8601 string, all in UTC.
    """
    logging.info("Getting current UTC datetime")
    now_utc = datetime.datetime.now(pytz.utc)

    return {
        "date": now_utc.strftime("%Y-%m-%d"),
        "time": now_utc.strftime("%H:%M:%S"),
        "timezone": "UTC",
        "full_iso": now_utc.isoformat()
    }


@mcp.tool()
def relative_time(days: int = 0, hours: int = 0, minutes: int = 0) -> Dict[str, Any]:
    """
    Gets a datetime relative to now (in UTC) by applying an offset.

    Args:
        days (int, optional): Number of days to add/subtract. Defaults to 0.
        hours (int, optional): Number of hours to add/subtract. Defaults to 0.
        minutes (int, optional): Number of minutes to add/subtract. Defaults to 0.

    Returns:
        A dictionary with the resulting relative datetime in UTC ISO format.
    """
    try:
        delta = datetime.timedelta(days=days, hours=hours, minutes=minutes)
        now_utc = datetime.datetime.now(pytz.utc)
        relative_dt = now_utc + delta

        return {
            "relative_time_iso": relative_dt.isoformat(),
            "timezone": "UTC",
            "offset_used": {"days": days, "hours": hours, "minutes": minutes}
        }
    except Exception as e:
        logging.error(f"Relative time error: {str(e)}")
        return {"error": f"An unexpected error occurred: {str(e)}"}


@mcp.tool()
def get_timestamp(time_str: str, timezone: str = "UTC") -> Dict[str, Any]:
    """
    Converts a datetime string into a Unix timestamp.

    If the input string is 'naive' (no timezone), it is assumed to be
    in the specified 'timezone' (which defaults to UTC).
    If the input string is 'aware' (has timezone), it is used directly.

    Args:
        time_str (str): The datetime string, preferably in ISO format.
        timezone (str, optional): The timezone to assume if time_str is naive.
                                  Defaults to "UTC".

    Returns:
        A dictionary with the Unix timestamp.
    """
    try:
        dt = datetime.datetime.fromisoformat(time_str)

        if dt.tzinfo is None:
            # Input is naive, localize it
            tz = pytz.timezone(timezone)
            aware_dt = tz.localize(dt, is_dst=None)
        else:
            # Input is already aware
            aware_dt = dt

        timestamp = aware_dt.timestamp()
        return {
            "timestamp": timestamp,
            "unit": "seconds",
            "original_time_str": time_str,
            "interpreted_timezone": str(aware_dt.tzinfo)
        }
    except (pytz.AmbiguousTimeError, pytz.NonExistentTimeError):
        return {"error": "Ambiguous or nonexistent local time. Check the UTC offset."}
    except pytz.UnknownTimeZoneError as e:
        logging.warning(f"Unknown timezone: {str(e)}")
        return {"error": f"Unknown timezone: {str(e)}"}
    except ValueError as e:
        logging.warning(f"Could not parse time_str: {str(e)}")
        return {"error": f"Could not parse time_str. Expected ISO format (e.g., '2025-11-04T15:30:00'). Error: {str(e)}"}
    except Exception as e:
        logging.error(f"Get timestamp error: {str(e)}")
        return {"error": f"An unexpected error occurred: {str(e)}"}


@mcp.tool()
def convert_time(time_str: str, from_timezone: str, to_timezone: str) -> Dict[str, Any]:
    """
    Converts a datetime string from one timezone to another.

    This tool assumes the input 'time_str' is a 'naive' datetime
    (has no timezone info) and represents the time in 'from_timezone'.

    Args:
        time_str (str): The naive datetime string (e.g., '2025-11-04T10:00:00').
        from_timezone (str): The timezone to interpret 'time_str' in (e.g., 'Africa/Lagos').
        to_timezone (str): The target timezone to convert to (e.g., 'Africa/Nairobi').

    Returns:
        A dictionary with the converted time in ISO format.
    """
    try:
        # Get the timezone objects
        from_tz = pytz.timezone(from_timezone)
        to_tz = pytz.timezone(to_timezone)

        # Parse the naive datetime string
        naive_dt = datetime.datetime.fromisoformat(time_str)

        # Localize the naive datetime to the 'from' timezone
        source_dt = from_tz.localize(naive_dt, is_dst=None)

        # Convert to the target timezone
        target_dt = source_dt.astimezone(to_tz)

        return {
            "converted_time": target_dt.isoformat(),
            "timezone": str(to_tz),
            "original_time": time_str,
            "original_timezone": str(from_tz)
        }
    except (pytz.AmbiguousTimeError, pytz.NonExistentTimeError):
        return {"error": "Ambiguous or nonexistent local time. Check the UTC offset."}
    except pytz.UnknownTimeZoneError as e:
        logging.warning(f"Unknown timezone: {str(e)}")
        return {"error": f"Unknown timezone. Use format like 'Africa/Lagos'. Error: {str(e)}"}
    except ValueError as e:
        logging.warning(f"Could not parse time_str: {str(e)}")
        return {"error": f"Could not parse time_str. Expected naive ISO format (e.g., '2025-11-04T15:30:00'). Error: {str(e)}"}
    except Exception as e:
        logging.error(f"Convert time error: {str(e)}")
        return {"error": f"An unexpected error occurred: {str(e)}"}


# ---         PROMPTS           ---


@mcp.prompt()
def get_weather(place_name: str) -> str:
    """
    Get the current temperature and precipitation for a location.

    Args:
        place_name: The city and country, e.g., 'Nairobi, Kenya' or 'Ikorodu, Nigeria'.
    """
    return (
        f"A user wants the current weather for '{place_name}'. "
        "First, you MUST use the `forward_geocode` tool with a town and optional country_code. Stop on errors and ask the user to choose among candidates. "
        "Second, take the 'lat' and 'lng' from the result and use them to call the `get_weather_now` tool. "
        "Finally, present current.temperature_2m and current.precipitation with current_units and current.interval to the user in a simple, readable sentence."
    )


@mcp.prompt()
def calculate_land_area(length: float, width: float, unit: str) -> str:
    """
    Calculate the area of a rectangular piece of land.

    Args:
        length: The length of the land.
        width: The width of the land.
        unit: The unit of measurement, e.g., 'meters', 'feet'.
    """
    return (
        "A user wants to calculate land area. "
        f"Please call the `calculate_agro_metric` tool with "
        f"calculation_type='land_area' and "
        f"inputs={{'length': {length}, 'width': {width}, 'unit': '{unit}'}}. "
        "Present the final 'area' and 'unit' to the user."
    )


@mcp.prompt()
def calculate_plant_density(plant_count: int, area: float, area_unit: str) -> str:
    """
    Calculate the plant density for a given area.

    Args:
        plant_count: The total number of plants.
        area: The total area of the land.
        area_unit: The unit of the area, e.g., 'hectare', 'square meter'.
    """
    return (
        "A user wants to calculate plant density. "
        f"Please call the `calculate_agro_metric` tool with "
        f"calculation_type='plant_density' and "
        f"inputs={{'plant_count': {plant_count}, 'area': {area}, 'area_unit': '{area_unit}'}}. "
        "Present the final 'density' and 'unit' to the user."
    )


@mcp.prompt()
def estimate_yield(area: float, area_unit: str, avg_yield_per_unit: float) -> str:
    """
    Estimate the total crop yield (in kg) for a given area.

    Args:
        area (float): The total area of the land.
        area_unit (str): The unit of the area (e.g., 'hectare'). This is for user clarity.
        avg_yield_per_unit (float): The average yield in kg per that unit (e.g., 1500 kg per hectare).
    """
    return (
        "A user wants to estimate crop yield. "
        f"Please call the `calculate_agro_metric` tool with "
        f"calculation_type='yield_estimate' and "
        f"inputs={{'area': {area}, 'avg_yield_per_unit': {avg_yield_per_unit}}}. "
        f"The user's area unit was '{area_unit}', but the calculation is based on the avg_yield_per_unit."
        "Present the final 'estimated_yield' and 'unit' (kg) to the user."
    )


@mcp.prompt()
def convert_kg_to_lbs(value_kg: float) -> str:
    """
    Convert a weight value from kilograms (kg) to pounds (lbs).

    Args:
        value_kg (float): The weight in kilograms.
    """
    return (
        "A user wants to convert weight from kg to lbs. "
        f"Please call the `calculate_agro_metric` tool with "
        f"calculation_type='convert_weight', "
        f"inputs={{'value': {value_kg}, 'from_unit': 'kg', 'to_unit': 'lbs'}}. "
        "Present the final 'value' and 'unit' (lbs) to the user."
    )


@mcp.prompt()
def convert_meters_to_feet(value_meters: float) -> str:
    """
    Convert a length value from meters (m) to feet (ft).

    Args:
        value_meters (float): The length in meters.
    """
    return (
        "A user wants to convert length from meters to feet. "
        f"Please call the `calculate_agro_metric` tool with "
        f"calculation_type='convert_length', "
        f"inputs={{'value': {value_meters}, 'from_unit': 'meters', 'to_unit': 'feet'}}. "
        "Present the final 'value' and 'unit' (feet) to the user."
    )


@mcp.prompt()
def convert_timezone(time_str: str, from_timezone: str, to_timezone: str) -> str:
    """
    Convert a time from one timezone to another.

    Args:
        time_str: The time to convert, in 'YYYY-MM-DDTHH:MM:SS' format (e.g., '2025-11-04T15:30:00').
        from_timezone: The original timezone (e.g., 'Africa/Lagos').
        to_timezone: The target timezone (e.g., 'Africa/Nairobi').
    """
    return (
        "A user wants to convert a time. "
        f"Please call the `convert_time` tool with "
        f"time_str='{time_str}', from_timezone='{from_timezone}', and to_timezone='{to_timezone}'. "
        "Present the final 'converted_time' and 'timezone' to the user."
    )


@mcp.prompt()
def watering_advice(crop_name: str, place_name: str) -> str:
    """
    Provides a watering recommendation for a crop based on its needs and the weather forecast.

    Args:
        crop_name (str): The name of the crop (e.g., 'maize').
        place_name (str): The location of the crop (e.g., 'Nairobi, Kenya').
    """
    return (
        f"A user needs watering advice for '{crop_name}' in '{place_name}'. To answer this, you must follow these steps in order:\n"
        "1. First, call the `get_crop_info` tool with crop_name and location=place_name. Use only documented crop information.\n"
        "2. Call the `forward_geocode` tool with the town and optional country_code. Stop on errors or ambiguous candidates and ask for clarification.\n"
        "3. Third, take the 'lat' and 'lng' from the geocode result and use them to call the `get_weather_forecast` tool for the next 3 days.\n"
        "4. If any tool fails or the location is unclear, stop and explain. Otherwise report "
        "daily.precipitation_sum by date with units. Ask about soil moisture and growth stage. "
        "Do not infer an irrigation amount from forecasts alone."
    )


def start(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="FarmerConnect local stdio server")
    parser.add_argument("--farm-dir", type=Path, help="Private absolute directory for local profiles")
    args = parser.parse_args(argv)
    if args.farm_dir is not None:
        import sqlite3
        if __package__:
            from . import farms
        else:
            import farms
        try:
            store = farms.FarmStore(args.farm_dir)
        except (OSError, ValueError, RuntimeError, sqlite3.Error):
            parser.error("Use a private absolute farm directory with a compatible database.")
        farms.install(mcp, store)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    start()
