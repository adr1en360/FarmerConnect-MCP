import os
from typing import Dict, Any

import requests
from dotenv import load_dotenv


load_dotenv()
LOCATIONIQ_API_KEY = os.getenv("LOCATIONIQ_API_KEY")


def forward_geocode(place_name: str) -> Dict[str, Any]:
    """
    Converts a place name into geographic coordinates using LocationIQ.
    """
    # 1. Check if the API key is loaded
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
            "status": "OK"
        }
    except Exception as e:
        return {"error": f"Geocoding error: {str(e)}"}


def reverse_geocode(lat: float, lng: float) -> Dict[str, Any]:
    """
    Converts geographic coordinates into a place name using LocationIQ.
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


usr = input("Enter your location")
a = forward_geocode(usr)
print(a)
b = input("enter a float: ")
c = input("enter a float: ")
d = reverse_geocode(float(b), float(c))

print(d)
