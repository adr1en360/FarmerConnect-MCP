# havest link team name
import datetime
import json
import logging
import os
from typing import Dict, Any
import requests
import requests_cache
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("farmerconnect-mcp")

load_dotenv()
LOCATIONIQ_API_KEY = os.getenv("LOCATIONIQ_API_KEY")

requests_cache.install_cache(
    'location_cache',
    backend='sqlite',
    urls_expire_after={
        'us1.locationiq.com': 172800,
        'default': 0
    },
    allowable_methods=['GET']  # Only cache GET requests
)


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


@mcp.tool()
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
        response.raise_for_status()  # Raise an exception for bad status codes
        data = response.json()
        logging.info("API Request Successful!")
        logging.debug(json.dumps(data, indent=2))
        return data

    except requests.exceptions.RequestException as e:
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
            return {"error": "Location not found.", "status": "NOT_FOUND"}

        top_result = data[0]
        return {
            "place_name": place_name,
            "formatted_address": top_result.get('display_name'),
            "lat": float(top_result.get('lat')),
            "lng": float(top_result.get('lon')),
        }
    except Exception as e:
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
            return {"error": data['error'], "status": "ERROR"}

        return {
            "lat": lat,
            "lng": lng,
            "formatted_address": data.get('display_name'),
            "status": "OK"
        }
    except Exception as e:
        return {"error": f"Reverse geocoding error: {str(e)}"}


@mcp.tool()
def get_current_datetime() -> Dict[str, str]:
    """
    Gets the server's current date and time.

    Returns:
        A dictionary containing the current date, time,
        timezone, and full ISO 8601 string.
    """
    now = datetime.datetime.now()

    try:
        tz_name = now.astimezone().tzname()
    except Exception:
        tz_name = "local (server default)"

    return {
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M:%S"),
        "timezone": tz_name,
        "full_iso": now.isoformat()
    }


if __name__ == "__main__":
    mcp.run(transport='stdio')
