"""Small geodetic helpers that need no projection library: DMS formatting and planar area."""

import numpy as np
from numpy.typing import ArrayLike


def to_dms(value: float, *, is_latitude: bool, decimals: int = 3) -> str:
    """Format decimal degrees as ``D°MM'SS.sss"H`` (hemisphere letter N/S/E/W).

    Seconds are rounded first, so ``59.9999"`` carries into the minute instead of printing 60.
    """
    hemisphere = ("N" if value >= 0 else "S") if is_latitude else ("E" if value >= 0 else "W")
    scale = 10**decimals
    total = round(abs(value) * 3600.0 * scale)
    degrees, rest = divmod(total, 3600 * scale)
    minutes, seconds = divmod(rest, 60 * scale)
    width = 2 + (decimals + 1 if decimals else 0)
    return f"{degrees}°{minutes:02d}'{seconds / scale:0{width}.{decimals}f}\"{hemisphere}"


def from_dms(text: str) -> float:
    """Parse the output of ``to_dms`` back to signed decimal degrees."""
    body, hemisphere = text[:-1], text[-1].upper()
    degrees, rest = body.split("°")
    minutes, seconds = rest.rstrip('"').split("'")
    value = int(degrees) + int(minutes) / 60.0 + float(seconds) / 3600.0
    return -value if hemisphere in ("S", "W") else value


def planar_area(x: ArrayLike, y: ArrayLike) -> float:
    """Area (shoelace) of a polygon in the units of the coordinates squared; vertex order free."""
    px, py = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    return float(0.5 * abs(np.dot(px, np.roll(py, -1)) - np.dot(py, np.roll(px, -1))))


def square_metres_to_hectares(area_m2: float) -> float:
    """Convert square metres to hectares."""
    return area_m2 / 10_000.0


def round_to_arcsecond(value_deg: float, seconds: float = 1.0) -> float:
    """Round decimal degrees to a whole number of arc-seconds (permit coordinates are quoted so)."""
    step = seconds / 3600.0
    return round(value_deg / step) * step
