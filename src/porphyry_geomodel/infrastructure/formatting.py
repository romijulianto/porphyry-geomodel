"""Number formatting shared by the report writers and the site."""

import math


def significant(value: float, digits: int = 3) -> str:
    """``value`` rounded to ``digits`` significant figures, never in scientific notation."""
    if value != value:
        return "n/a"
    if value == 0:
        return "0"
    places = digits - 1 - math.floor(math.log10(abs(value)))
    return f"{round(value, places):.{max(0, places)}f}"
