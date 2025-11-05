import datetime
import json
import logging
import os
from typing import Dict, Any
import requests
import requests_cache
import pytz
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("farmerconnect-mcp")

logging.basicConfig(level=logging.INFO)


load_dotenv()
LOCATIONIQ_API_KEY = os.getenv("LOCATIONIQ_API_KEY")

requests_cache.install_cache(
    'location_cache',
    backend='sqlite',
    urls_expire_after={
        'us1.locationiq.com': 172800,  # Cache geocoding for 2 days
        'default': 0
    },
    allowable_methods=['GET']  # Only cache GET requests
)

# --- AGRICULTURAL TOOLS ---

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

@mcp.tool()
def get_weather_now(lat: float, lng: float) -> Dict[str, Any]:
    """
    Fetches the current weather (temperature, precipitation, and wind speed) from Open-Meteo.

    Args:
        lat (float): Latitude
        lng (float): Longitude

    Returns:
        dict: A dictionary with the current temperature, precipitation, and wind speed, or an error dictionary.
    """
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lng,
        "current": "temperature_2m,precipitation,wind_speed_10m",
    }

    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()
        logging.info("API Request Successful!")
        logging.debug(json.dumps(data, indent=2))

        current_weather = data.get("current", {})
        current_units = data.get("current_units", {})

        temperature = current_weather.get("temperature_2m")
        precipitation = current_weather.get("precipitation")
        wind_speed = current_weather.get("wind_speed_10m")

        temp_unit = current_units.get("temperature_2m", "")
        precip_unit = current_units.get("precipitation", "")
        wind_unit = current_units.get("wind_speed_10m", "")

        return {
            "temperature": f"{temperature}{temp_unit}",
            "precipitation": f"{precipitation}{precip_unit}",
            "wind_speed": f"{wind_speed}{wind_unit}"
        }

    except requests.exceptions.RequestException as e:
        logging.error(f"Network error on weather request: {str(e)}")
        return {"error": "Network error", "message": str(e)}

@mcp.tool()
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


@mcp.tool()
def forward_geocode(place_name: str) -> Dict[str, Any]:
    """
    Converts a place name into geographic coordinates.

    Args:
        place_name (str): The human-readable location name (e.g., a country, a state).

    Returns:
        A dictionary with the 'lat', 'lng', and 'formatted_address'
        or an error message.
    """
    if not LOCATIONIQ_API_KEY:
        return {"error": "Geocoding API key not configured on server."}
    
    logging.info(f"Geocoding place name: '{place_name}'")
    url = "https://us1.locationiq.com/v1/search"
    params = {
        'key': LOCATIONIQ_API_KEY,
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


@mcp.tool()
def reverse_geocode(lat: float, lng: float) -> Dict[str, Any]:
    """
    Converts geographic coordinates into a place name.

    Args:
        lat (float): The latitude in decimal degrees.
        lng (float): The longitude in decimal degrees.

    Returns:
        A dictionary with the 'formatted_address' or an error message.
    """
    if not LOCATIONIQ_API_KEY:
        return {"error": "Geocoding API key not configured on server."}
    
    logging.info(f"Reverse geocoding for lat: {lat}, lng: {lng}")
    url = "https://us1.locationiq.com/v1/reverse"
    params = {
        'key': LOCATIONIQ_API_KEY,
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
    Get the current temperature, precipitation, and wind speed for a location.
    
    Args:
        place_name: The city and country, e.g., 'Nairobi, Kenya' or 'Ikorodu, Nigeria'.
    """
    logging.info(f"Received prompt: /get_weather for '{place_name}'")
    return (
        f"Someone is asking for the weather in '{place_name}'.\n\n"
        "1. First, find the location's coordinates by using the `forward_geocode` tool.\n"
        "2. Next, use the 'lat' (latitude) and 'lng' (longitude) from the first step to call the `get_weather_now` tool.\n"
        "3. Finally, tell the user the weather in a simple sentence, like: 'The current weather in [Location] is [temperature] with [precipitation] of rain and wind speed of [wind_speed].'"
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
        "A user wants to find the area of their land.\n\n"
        f"Use the `calculate_agro_metric` tool to do this. Set the `calculation_type` to 'land_area'.\n"
        f"The user has provided a length of {length}, a width of {width}, and the unit as '{unit}'.\n"
        "After you get the result, tell the user the area in a simple sentence."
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
        "A user wants to know their plant density.\n\n"
        f"Use the `calculate_agro_metric` tool and set `calculation_type` to 'plant_density'.\n"
        f"The user has {plant_count} plants in an area of {area} {area_unit}.\n"
        "Tell the user the plant density in a simple sentence."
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
        "A user wants to estimate their crop yield.\n\n"
        f"Use the `calculate_agro_metric` tool, setting `calculation_type` to 'yield_estimate'.\n"
        f"The user's land is {area} {area_unit}, and the average yield is {avg_yield_per_unit} kg per unit.\n"
        "Tell the user the estimated yield in a simple sentence."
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
        "A user wants to convert kilograms to pounds.\n\n"
        f"Use the `calculate_agro_metric` tool. Set `calculation_type` to 'convert_weight'.\n"
        f"The value to convert is {value_kg} kg.\n"
        "Tell the user the result in pounds."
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
        "A user wants to convert meters to feet.\n\n"
        f"Use the `calculate_agro_metric` tool with `calculation_type` set to 'convert_length'.\n"
        f"The value to convert is {value_meters} meters.\n"
        "Tell the user the result in feet."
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
        "A user wants to convert a time between timezones.\n\n"
        f"Use the `convert_time` tool. The time is '{time_str}' from the '{from_timezone}' timezone, "
        f"and the user wants to know what time that is in the '{to_timezone}' timezone.\n"
        "Tell the user the converted time."
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")