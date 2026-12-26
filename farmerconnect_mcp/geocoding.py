"""Geocoding transport and validation, independent of MCP registration."""
from typing import Annotated, Protocol

import httpx

if __package__:
    from . import transport
else:
    import transport
from pydantic import BaseModel, Field, StringConstraints, TypeAdapter, field_validator


class GeocodingUnavailable(Exception):
    """The provider request failed or its payload was invalid."""


Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, strict=True)]


class Match(BaseModel):
    formatted_address: Label
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(ge=-180, le=180, allow_inf_nan=False)

    @field_validator("lat", "lng", mode="before")
    @classmethod
    def reject_boolean(cls, value):
        # LocationIQ sends numeric strings. Never coerce JSON booleans to 0 or 1.
        if isinstance(value, bool):
            raise ValueError("Expected a coordinate")
        return value


class Geocoder(Protocol):
    source: str

    async def search(self, query: str, code: str) -> list[Match]: ...


async def _get(url, params, timeout):
    try:
        response = await transport.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise GeocodingUnavailable from exc


class _Town(BaseModel):
    name: Label
    admin1: Label | None = None
    country: Label | None = None
    latitude: float = Field(strict=True)
    longitude: float = Field(strict=True)


class _Search(BaseModel):
    results: list[_Town] = Field(default_factory=list)


class OpenMeteoGeocoder:
    source = "Open-Meteo"

    def __init__(self, timeout: float):
        self.timeout = timeout

    async def search(self, query: str, code: str) -> list[Match]:
        params = dict(name=query, count=3, language="en")
        if code:
            params["countryCode"] = code
        data = await _get("https://geocoding-api.open-meteo.com/v1/search", params, self.timeout)
        try:
            if isinstance(data, dict) and data.get("error"):
                raise GeocodingUnavailable
            return [
                Match(formatted_address=", ".join(filter(None, (row.name, row.admin1, row.country))),
                      lat=row.latitude, lng=row.longitude)
                for row in _Search.model_validate(data).results
            ]
        except ValueError as exc:
            raise GeocodingUnavailable from exc


class _Address(BaseModel):
    display_name: Label


class _Location(Match):
    formatted_address: Label = Field(validation_alias="display_name")
    lng: float = Field(validation_alias="lon", ge=-180, le=180, allow_inf_nan=False)


_locations = TypeAdapter(list[_Location])


class LocationIQ:
    source = "LocationIQ"

    def __init__(self, key: str, timeout: float):
        self._key = key
        self.timeout = timeout

    async def search(self, query: str, code: str) -> list[Match]:
        params = dict(key=self._key, q=query, format="json", limit=3)
        if code:
            params["countrycodes"] = code.lower()
        data = await _get("https://us1.locationiq.com/v1/search", params, self.timeout)
        try:
            return list(_locations.validate_python(data))
        except ValueError as exc:
            raise GeocodingUnavailable from exc

    async def reverse(self, lat: float, lng: float) -> str | None:
        params = dict(key=self._key, lat=lat, lon=lng, format="json")
        data = await _get("https://us1.locationiq.com/v1/reverse", params, self.timeout)
        if isinstance(data, dict) and not data.get("display_name"):
            return None
        try:
            return _Address.model_validate(data).display_name
        except ValueError as exc:
            raise GeocodingUnavailable from exc
