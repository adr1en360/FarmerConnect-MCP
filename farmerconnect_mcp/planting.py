"""Compare forecast windows with caller-supplied local rules."""
from datetime import datetime, timedelta
from decimal import Decimal
from math import isfinite
from typing import Annotated, Any, Dict

import pytz
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints

if __package__:
    from .weather import DailyWeather
else:
    from weather import DailyWeather


Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class Criteria(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    crop: Label
    region: Label
    source: Label
    days: int = Field(ge=1, le=16)
    min_total_mm: FiniteFloat = Field(ge=0)
    max_total_mm: FiniteFloat = Field(ge=0)
    min_air_c: FiniteFloat
    max_air_c: FiniteFloat


def assess_planting_window(forecast: Dict[str, Any], criteria: Dict[str, Any]) -> Dict[str, Any]:
    """Screen get_weather_forecast output against supplied local guidance. Never invent limits.
    Supply crop, region, source, days, min_total_mm, max_total_mm, min_air_c and max_air_c
    in criteria. A weather match alone cannot establish planting suitability.
    """
    try:
        rule = Criteria.model_validate(criteria)
        if rule.min_total_mm > rule.max_total_mm or rule.min_air_c > rule.max_air_c:
            raise ValueError
    except ValueError:
        return {"status": "insufficient_evidence", "error": "Supply sourced local criteria with ordered limits and 1–16 days."}

    try:
        data = DailyWeather.model_validate(forecast)
        daily = data.daily
        count = len(daily.time)
        if not rule.days <= count <= 16:
            raise ValueError
        today = datetime.now(pytz.timezone(data.timezone)).date()
        data.check(today, today + timedelta(days=count - 1))
    except (ValueError, pytz.UnknownTimeZoneError):
        return {"status": "insufficient_evidence",
                "error": "Refresh get_weather_forecast. Need complete local days from today in mm and °C."}

    windows = []
    for start in range(count - rule.days + 1):
        span = slice(start, start + rule.days)
        total = sum(Decimal(str(mm)) for mm in daily.precipitation_sum[span])
        low = min(daily.temperature_2m_min[span])
        high = max(daily.temperature_2m_max[span])
        if not isfinite(float(total)):
            return {"status": "insufficient_evidence", "error": "Precipitation total out of range."}
        failed = []
        if total < Decimal(str(rule.min_total_mm)):
            failed.append("min_total_mm")
        if total > Decimal(str(rule.max_total_mm)):
            failed.append("max_total_mm")
        if low < rule.min_air_c:
            failed.append("min_air_c")
        if high > rule.max_air_c:
            failed.append("max_air_c")
        windows.append({"start": daily.time[start], "end": daily.time[start + rule.days - 1],
                        "total_mm": float(total), "min_air_c": low, "max_air_c": high,
                        "failed": failed})

    matches = [w["start"] for w in windows if not w["failed"]]
    return {"status": "criteria_met" if matches else "no_match", "matching_starts": matches,
            "windows": windows, "timezone": data.timezone, "criteria": rule.model_dump(),
            "limitations": "Caller-supplied forecast and rules. Verify local applicability, forecast freshness, "
                           "soil moisture and field conditions before deciding. Today includes elapsed hours."}
