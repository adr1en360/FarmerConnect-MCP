"""Single-harvest scenarios. All amounts come from the caller."""
import re
from decimal import Context, Decimal, InvalidOperation, ROUND_CEILING, localcontext
from typing import Any, Dict


def _amount(value, minimum=0):
    if type(value) not in (int, float, str):
        raise ValueError
    if isinstance(value, str) and not re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,6})?", value):
        raise ValueError
    number = Decimal(str(value))
    if not number.is_finite() or not minimum <= number < 10**12 or number.as_tuple().exponent < -6:
        raise ValueError
    return number


def _text(value):
    return format(value.normalize(), "f") if value else "0"


def _break_even(cost, divisor):
    if not divisor:
        return None
    return _text((cost / divisor).quantize(Decimal("0.000001"), rounding=ROUND_CEILING))


def simulate_farm_budget(budget: Dict[str, Any]) -> Dict[str, Any]:
    """Supply currency (three letters), costs (named totals), saleable_kg, price_per_kg
    and price_shocks_pct (list, e.g. [-20, 10]). Use decimal strings for precision.
    Each change applies to the original price. No market prices or costs are inferred.
    """
    if set(budget) != {"currency", "costs", "saleable_kg", "price_per_kg", "price_shocks_pct"}:
        return {"error": "Supply only currency, costs, saleable_kg, price_per_kg and price_shocks_pct."}
    currency, costs, shocks = budget["currency"], budget["costs"], budget["price_shocks_pct"]
    if not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency):
        return {"error": "Use a single three-letter uppercase currency label."}
    if not isinstance(costs, dict) or not 1 <= len(costs) <= 100 or any(
        not isinstance(k, str) or not k.strip() or not k.isprintable() or len(k) > 100 for k in costs
    ):
        return {"error": "Supply 1–100 named cost totals with short printable labels."}
    if not isinstance(shocks, list) or len(shocks) > 20:
        return {"error": "Supply a list of up to 20 independent price changes in percent."}

    # At most 18 digits per factor, including the percentage. Keep products exact.
    with localcontext(Context(prec=64)):
        try:
            cost = sum((_amount(v) for v in costs.values()), Decimal(0))
            kg = _amount(budget["saleable_kg"])
            price = _amount(budget["price_per_kg"])
            changes = [_amount(v, -100) for v in shocks]
        except (ValueError, InvalidOperation):
            return {"error": "Use nonnegative amounts and shocks of at least -100%. "
                             "Allow up to 12 integer and 6 fractional digits."}

        def scenario(change):
            adjusted = price * (1 + change / Decimal(100))
            revenue = kg * adjusted
            return {"price_change_pct": _text(change), "price_per_kg": _text(adjusted),
                    "revenue": _text(revenue), "profit": _text(revenue - cost),
                    "break_even_kg": _break_even(cost, adjusted)}

        return {"currency": currency, "total_cost": _text(cost), "saleable_kg": _text(kg),
                "break_even_price_per_kg": _break_even(cost, kg),
                "base": scenario(Decimal(0)), "scenarios": [scenario(v) for v in changes],
                "assumptions": "All saleable kg sold. Costs and kg held constant across price changes. "
                               "Break-even rounds up to six places. Null means a zero divisor."}
