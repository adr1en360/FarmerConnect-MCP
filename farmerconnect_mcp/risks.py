"""Group daily forecast crossings of caller-defined operating limits."""
from itertools import groupby
from typing import Annotated, Any, Dict

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, TypeAdapter

if __package__:
    from .weather import DailyWeather
else:
    from weather import DailyWeather


NonNegative = Annotated[FiniteFloat, Field(ge=0)]
WindSeries = TypeAdapter(list[NonNegative])


class Limits(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    source: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    min_air_c: FiniteFloat | None = None
    max_air_c: FiniteFloat | None = None
    max_daily_mm: NonNegative | None = None
    max_wind_kmh: NonNegative | None = None


def assess_weather_risks(forecast: Dict[str, Any], limits: Dict[str, Any]) -> Dict[str, Any]:
    """Compare fresh get_weather_forecast output with sourced limits. Supply source and
    one or more of min_air_c, max_air_c, max_daily_mm and max_wind_kmh. Never invent limits.
    """
    try:
        rule = Limits.model_validate(limits)
        if not rule.model_fields_set - {"source"} or None in limits.values():
            raise ValueError
        if rule.min_air_c is not None and rule.max_air_c is not None and rule.min_air_c > rule.max_air_c:
            raise ValueError
    except ValueError:
        return {"status": "insufficient_evidence", "error": "Supply a source and valid, ordered limits."}

    try:
        data = DailyWeather.from_forecast(forecast)
        days = data.daily
        series = [
            ("min_air_c", days.temperature_2m_min, "°C", "below"),
            ("max_air_c", days.temperature_2m_max, "°C", "above"),
            ("max_daily_mm", days.precipitation_sum, "mm", "above"),
        ]
        if rule.max_wind_kmh is not None:
            wind = WindSeries.validate_python(forecast["daily"]["windspeed_10m_max"], strict=True)
            if len(wind) != len(days.time) or forecast["daily_units"]["windspeed_10m_max"] != "km/h":
                raise ValueError
            series.append(("max_wind_kmh", wind, "km/h", "above"))
    except (KeyError, ValueError):
        return {"status": "insufficient_evidence",
                "error": "Refresh the complete forecast from local today. Check mm, °C and requested wind in km/h."}

    events = []
    for key, values, unit, direction in series:
        limit = getattr(rule, key)
        if limit is None:
            continue
        below = direction == "below"
        flags = [v < limit if below else v > limit for v in values]
        for crossed, group in groupby(range(len(flags)), key=flags.__getitem__):
            if crossed:
                indices = list(group)
                extreme = (min if below else max)(indices, key=values.__getitem__)
                events.append(dict(metric=key, direction=direction, limit=limit, unit=unit,
                                   start=days.time[indices[0]], end=days.time[indices[-1]], days=len(indices),
                                   extreme=values[extreme], extreme_date=days.time[extreme]))

    return {"status": "crossings" if events else "no_crossings",
            "timezone": data.timezone, "start": days.time[0], "end": days.time[-1],
            "limits": rule.model_dump(exclude_none=True), "events": sorted(events, key=lambda e: e["start"]),
            "limitations": "Only supplied limits checked. Verify source, forecast freshness and local conditions. "
                           "Daily values include elapsed hours. No estimate of damage or safety."}
