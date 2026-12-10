"""Vertical datum arithmetic: ellipsoidal vs orthometric height, elevation and combined factor.

``h = H + N``: ellipsoidal height (above the GRS80/WGS 84 ellipsoid, what GNSS measures) equals
orthometric height (above the geoid, what a level or a map calls "elevation") plus the geoid
undulation ``N``. Horizontal distances on the ground shrink by the elevation factor
``R / (R + h)`` when reduced to the ellipsoid, and grow or shrink by the projection scale ``k``
when drawn on the grid; the product is the combined factor (ground to grid).
"""


def orthometric_to_ellipsoidal(orthometric_m: float, undulation_m: float) -> float:
    """``h = H + N``."""
    return orthometric_m + undulation_m


def ellipsoidal_to_orthometric(ellipsoidal_m: float, undulation_m: float) -> float:
    """``H = h - N``."""
    return ellipsoidal_m - undulation_m


def elevation_factor(ellipsoidal_height_m: float, radius_m: float) -> float:
    """Ground-to-ellipsoid factor ``R / (R + h)`` (``R`` = local Gaussian mean radius)."""
    if radius_m <= 0.0:
        raise ValueError("radius must be positive")
    return radius_m / (radius_m + ellipsoidal_height_m)


def combined_scale_factor(grid_scale: float, elev_factor: float) -> float:
    """Combined factor: ground distance x factor = grid distance."""
    return grid_scale * elev_factor


def ground_to_grid_effect_m(combined_factor: float, ground_distance_m: float) -> float:
    """Grid distance minus ground distance for a ground line of the given length."""
    return (combined_factor - 1.0) * ground_distance_m
