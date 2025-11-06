import datetime
import json
import logging
import os
from typing import Dict, Any, Optional
import requests
import requests_cache
import pytz
from pydantic import BaseModel, Field
from mcp.server.fastmcp import FastMCP, Context
from smithery.decorators import smithery

class ConfigSchema(BaseModel):
    LOCATIONIQ_API_KEY: Optional[str] = Field(
        None,
        description="LocationIQ API Key for geocoding functions. Can be set in session configuration.",
        env="LOCATIONIQ_API_KEY"
    )

@smithery.server(config_schema=ConfigSchema)
def create_server():
    mcp = FastMCP("farmerconnect-mcp")

    logging.basicConfig(level=logging.INFO)

requests_cache.install_cache(
    'location_cache',
    backend='sqlite',
    urls_expire_after={
        'us1.locationiq.com': 2629746,  # Cache geocoding for 30 days
        'default': 0
    },
    allowable_methods=['GET']  # Only cache GET requests
)

# --- AGRICULTURAL TOOLS ---

@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def get_crop_info(crop_name: str, location: str) -> Dict[str, Any]:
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
    logging.info(f"Fetching info for crop '{crop_name}' in '{location}'")
    try:
        with open('crop_database.json', 'r') as f:
            crop_db = json.load(f)

        crop_name_lower = crop_name.lower()
        if crop_name_lower in crop_db:
            return crop_db[crop_name_lower]
        else:
            logging.info(f"Crop '{crop_name}' not found locally, using direct Wikipedia API.")
            try:
                session = requests.Session()
                url = "https://en.wikipedia.org/w/api.php"
                params = {
                    "action": "query",
                    "format": "json",
                    "titles": crop_name,
                    "prop": "extracts|info",
                    "exintro": True,
                    "explaintext": True,
                    "inprop": "url",
                    "redirects": 1,
                }
                headers = {
                    'User-Agent': 'FarmerConnectMCP/1.0 (Agricultural Assistant; https://github.com/example/repo)'
                }
                response = session.get(url=url, params=params, headers=headers)
                response.raise_for_status()
                data = response.json()
                pages = data["query"]["pages"]
                page_id = next(iter(pages))

                if page_id == "-1":
                     logging.warning(f"Wikipedia page not found for '{crop_name}'")
                     return {"error": f"Crop '{crop_name}' not found in local database or on Wikipedia."}

                page = pages[page_id]
                return {
                    "source": "Wikipedia",
                    "crop_name": page["title"],
                    "summary": page["extract"],
                    "url": page["fullurl"]
                }
            except requests.exceptions.RequestException as e:
                logging.error(f"Network error on Wikipedia request: {str(e)}")
                return {"error": "Network error while contacting Wikipedia."}

    except FileNotFoundError:
        logging.error("crop_database.json not found.")
        return {"error": "Critical server error: Crop database is missing."}
    except Exception as e:
        logging.error(f"An error occurred in get_crop_info: {str(e)}")
        return {"error": f"An unexpected server error occurred: {str(e)}"}


@mcp.tool(annotations={"readOnly": True, "idempotent": True})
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
    logging.info(f"Calculating agro metric '{calculation_type}' with inputs: {inputs}")
    try:
        if calculation_type == 'land_area':
            length = float(inputs['length'])
            width = float(inputs['width'])
            area = length * width
            return {"area": area, "unit": f"square {inputs['unit']}"}

        elif calculation_type == 'plant_density':
            plant_count = int(inputs['plant_count'])
            area = float(inputs['area'])
            density = plant_count / area
            return {"density": density, "unit": f"plants per square {inputs['area_unit']}"}

        elif calculation_type == 'yield_estimate':
            area = float(inputs['area'])
            avg_yield = float(inputs['avg_yield_per_unit'])
            estimate = area * avg_yield
            return {"estimated_yield": estimate, "unit": "kg"}  # Assuming kg

        elif calculation_type == 'convert_weight':
            if inputs.get('from_unit') == 'kg' and inputs.get('to_unit') == 'lbs':
                value_kg = float(inputs['value'])
                value_lbs = value_kg * 2.20462
                return {"value": value_lbs, "unit": "lbs"}
            return {"error": "Unsupported weight conversion"}

        elif calculation_type == 'convert_length':
            if inputs.get('from_unit') == 'meters' and inputs.get('to_unit') == 'feet':
                value_m = float(inputs['value'])
                value_ft = value_m * 3.28084
                return {"value": value_ft, "unit": "feet"}
            return {"error": "Unsupported length conversion"}

        else:
            return {"error": f"Unknown calculation_type: {calculation_type}"}

    except Exception as e:
        return {"error": f"Error during calculation: {str(e)}", "inputs_received": inputs}

# --- WEATHER & GEOLOCATION TOOLS ---

@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def get_weather_now(lat: float, lng: float) -> Dict[str, Any]:
    """
    Fetches the current weather (temperature, precipitation, cloud cover, wind) from Open-Meteo.

    Args:
        lat (float): Latitude
        lng (float): Longitude

    Returns:
        dict: The JSON data from the API, or an error dictionary.
    """
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lng,
        "current_weather": True,
    }

    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()
        logging.info("API Request Successful!")
        logging.debug(json.dumps(data, indent=2))
        return data

    except requests.exceptions.RequestException as e:
        logging.error(f"Network error on weather request: {str(e)}")
        return {"error": "Network error", "message": str(e)}

@m-cp.tool(annotations={"readOnly": True, "idempotent": True})
def get_weather_forecast(lat: float, lng: float, days: int = 7) -> Dict[str, Any]:
    """
    Fetches the daily weather forecast from Open-Meteo.

    Args:
        lat (float): Latitude
        lng (float): Longitude
        days (int): Number of days to forecast (default is 7, max is 16).

    Returns:
        dict: The JSON data from the API, or an error dictionary.
    """
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lng,
        "daily": "weathercode,temperature_2m_max,temperature_2m_min,precipitation_sum,windspeed_10m_max",
        "forecast_days": days,
        "timezone": "auto"
    }

    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()
        logging.info("API Request Successful!")
        logging.debug(json.dumps(data, indent=2))
        return data

    except requests.exceptions.RequestException as e:
        logging.error(f"Network error on weather request: {str(e)}")
        return {"error": "Network error", "message": str(e)}


@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def forward_geocode(
    place_name: str,
    ctx: Context
) -> Dict[str, Any]:
    """
    Converts a place name into geographic coordinates.

    Args:
        place_name: The human-readable location name (e.g., a country, a state).

    Returns:
        A dictionary with the 'lat', 'lng', and 'formatted_address'
        or an error message.
    """
    session_config = ctx.session_config
    api_key = getattr(session_config, 'LOCATIONIQ_API_KEY', None)
    if not api_key:
        return {"error": "Geocoding API key not configured. Please set it in the session configuration."}

    logging.info(f"Geocoding place name: '{place_name}'")
    url = "https://us1.locationiq.com/v1/search"
    params = {
        'key': api_key,
        'q': place_name,
        'format': 'json',
        'limit': 1  # controls how many result, we only want the top result
    }
    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()

        if not data:
            logging.warning(f"Location not found for: '{place_name}'")
            return {"error": "Location not found.", "status": "NOT_FOUND"}

        top_result = data[0]
        return {
            "place_name": place_name,
            "formatted_address": top_result.get('display_name'),
            "lat": float(top_result.get('lat')),
            "lng": float(top_result.get('lon')),
        }
    except Exception as e:
        logging.error(f"Geocoding error: {str(e)}")
        return {"error": f"Geocoding error: {str(e)}"}


@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def reverse_geocode(
    lat: float,
    lng: float,
    ctx: Context
) -> Dict[str, Any]:
    """
    Converts geographic coordinates into a place name.

    Args:
        lat: The latitude in decimal degrees.
        lng: The longitude in decimal degrees.

    Returns:
        A dictionary with the 'formatted_address' or an error message.
    """
    session_config = ctx.session_config
    api_key = getattr(session_config, 'LOCATIONIQ_API_KEY', None)
    if not api_key:
        return {"error": "Geocoding API key not configured. Please set it in the session configuration."}

    logging.info(f"Reverse geocoding for lat: {lat}, lng: {lng}")
    url = "https://us1.locationiq.com/v1/reverse"
    params = {
        'key': api_key,
        'lat': lat,
        'lon': lng,
        'format': 'json'
    }

    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()

        if 'error' in data:
            logging.warning(f"Reverse geocoding returned error: {data['error']}")
            return {"error": data['error'], "status": "ERROR"}

        return {
            "lat": lat,
            "lng": lng,
            "formatted_address": data.get('display_name'),
            "status": "OK"
        }
    except Exception as e:
        logging.error(f"Reverse geocoding error: {str(e)}")
        return {"error": f"Reverse geocoding error: {str(e)}"}

# --- TIME UTILITY TOOLS ---

@mcp.tool(annotations={"readOnly": True, "idempotent": True})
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


@mcp.tool(annotations={"readOnly": True, "idempotent": True})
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
    logging.info(f"Calculating relative time with offset: {days}d, {hours}h, {minutes}m")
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


@mcp.tool(annotations={"readOnly": True, "idempotent": True})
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
    logging.info(f"Getting timestamp for '{time_str}' assuming timezone '{timezone}'")
    try:
        dt = datetime.datetime.fromisoformat(time_str)

        if dt.tzinfo is None:
            # Input is naive, localize it
            tz = pytz.timezone(timezone)
            aware_dt = tz.localize(dt)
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
    except pytz.UnknownTimeZoneError as e:
        logging.warning(f"Unknown timezone: {str(e)}")
        return {"error": f"Unknown timezone: {str(e)}"}
    except ValueError as e:
        logging.warning(f"Could not parse time_str: {str(e)}")
        return {"error": f"Could not parse time_str. Expected ISO format (e.g., '2025-11-04T15:30:00'). Error: {str(e)}"}
    except Exception as e:
        logging.error(f"Get timestamp error: {str(e)}")
        return {"error": f"An unexpected error occurred: {str(e)}"}


@mcp.tool(annotations={"readOnly": True, "idempotent": True})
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
    logging.info(f"Converting time '{time_str}' from {from_timezone} to {to_timezone}")
    try:
        # Get the timezone objects
        from_tz = pytz.timezone(from_timezone)
        to_tz = pytz.timezone(to_timezone)

        # Parse the naive datetime string
        naive_dt = datetime.datetime.fromisoformat(time_str)

        # Localize the naive datetime to the 'from' timezone
        source_dt = from_tz.localize(naive_dt)

        # Convert to the target timezone
        target_dt = source_dt.astimezone(to_tz)

        return {
            "converted_time": target_dt.isoformat(),
            "timezone": str(to_tz),
            "original_time": time_str,
            "original_timezone": str(from_tz)
        }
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
    logging.info(f"Received prompt: /get_weather for '{place_name}'")
    return (
        f"A user wants the current weather for '{place_name}'. "
        "First, you MUST use the `forward_geocode` tool to get the latitude and longitude. "
        "Second, take the 'lat' and 'lng' from the result and use them to call the `get_weather_now` tool. "
        "Finally, present the temperature (t_2m) and precipitation (precip_1h) to the user in a simple, readable sentence."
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
    logging.info(f"Received prompt: /calculate_land_area")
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
    logging.info(f"Received prompt: /calculate_plant_density")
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
    logging.info(f"Received prompt: /estimate_yield")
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
    logging.info(f"Received prompt: /convert_kg_to_lbs")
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
    logging.info(f"Received prompt: /convert_meters_to_feet")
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
    logging.info(f"Received prompt: /convert_timezone")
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
    logging.info(f"Received prompt: /watering_advice for '{crop_name}' in '{place_name}'")
    return (
        f"A user needs watering advice for '{crop_name}' in '{place_name}'. To answer this, you must follow these steps in order:\n"
        "1. First, call the `get_crop_info` tool with the `crop_name`. From the result, find the general `water_needs` of the crop.\n"
        "2. Second, you must use the `forward_geocode` tool to get the latitude and longitude for the `place_name`.\n"
        "3. Third, take the 'lat' and 'lng' from the geocode result and use them to call the `get_weather_forecast` tool for the next 3 days.\n"
        "4. Finally, synthesize all of this information into a simple, actionable recommendation for the user. Consider the crop's water needs and the amount of precipitation expected in the forecast. "
        "For example, if the crop is drought-tolerant and rain is expected, advise the user that they may not need to water."
    )


    return mcp
