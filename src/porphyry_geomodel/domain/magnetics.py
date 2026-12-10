"""Magnetic anomaly processing valid at low magnetic latitude (numpy only).

A magnetic anomaly is the field of a source magnetised by the Earth's field. Near the pole the
peak lies over the source; at the low magnetic latitude of Kalimantan (WMM-2025 inclination -19 deg)
it is a dipole with a trough on the poleward side, so the raw total-field maximum is displaced
from the body and reduction to the pole is unstable. The analytic signal (Nabighian, 1972) and
the tilt derivative (Miller and Singh, 1994) are computed from the gradients of the field and are
largely independent of the magnetisation direction: their maxima follow the source.

Grids have row 0 at the north edge, so the y axis points up when the row index decreases.
Wavenumbers are in rad/m. ``x`` is east, ``y`` north and ``z`` down.
"""

import math

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.geomagnetic import FieldValue

Array = NDArray[np.float64]
FAR_FIELD_PAD = 0.5  # fraction of the grid size mirrored on each side before the FFT


def induced_direction(inclination_deg: float, declination_deg: float) -> tuple[float, float, float]:
    """Unit vector ``(x east, y north, z down)`` of the induced magnetisation (field direction)."""
    i, d = math.radians(inclination_deg), math.radians(declination_deg)
    return math.cos(i) * math.sin(d), math.cos(i) * math.cos(d), math.sin(i)


def _wavenumbers(ny: int, nx: int, cell: float) -> tuple[Array, Array]:
    kx = 2.0 * np.pi * np.fft.fftfreq(nx, cell)
    ky = -2.0 * np.pi * np.fft.fftfreq(ny, cell)  # rows run north to south
    return np.meshgrid(kx, ky)


def fill_gaps(data: Array) -> Array:
    """Fill NaN cells from their neighbours (repeated four-neighbour averaging).

    FFT filters need a complete grid. Cells deep inside a large gap converge to a smooth surface
    that matches the data at the gap edge; they are not data and are masked after filtering.
    """
    out = np.array(data, dtype=float)
    if not np.isfinite(out).any():
        raise ValueError("grid has no finite value")
    while True:
        bad = ~np.isfinite(out)
        if not bad.any():
            return out
        padded = np.pad(out, 1, constant_values=np.nan)
        stack = np.stack([padded[:-2, 1:-1], padded[2:, 1:-1], padded[1:-1, :-2], padded[1:-1, 2:]])
        count = np.isfinite(stack).sum(axis=0)
        total = np.nansum(stack, axis=0)
        fillable = bad & (count > 0)
        out[fillable] = total[fillable] / count[fillable]


def _spectrum(data: Array) -> tuple[Array, tuple[int, int]]:
    """Filled, mirror-padded grid and the pad widths (rows, columns)."""
    filled = fill_gaps(data)
    py, px = int(filled.shape[0] * FAR_FIELD_PAD), int(filled.shape[1] * FAR_FIELD_PAD)
    return np.pad(filled, ((py, py), (px, px)), mode="symmetric"), (py, px)


def _crop(a: Array, pad: tuple[int, int]) -> Array:
    py, px = pad
    return a[py : a.shape[0] - py, px : a.shape[1] - px]


def forward_induced_tmi(
    susceptibility: Array,
    cell: float,
    depth_m: float,
    inclination_deg: float,
    declination_deg: float,
) -> Array:
    """Total-field anomaly of an induced thin layer ``depth_m`` below the observation plane.

    Blakely (1996, eq. 12.x): ``F[T] = C Theta^2 |k| exp(-|k| h) F[chi]`` with
    ``Theta = f_z + i (f_x k_x + f_y k_y) / |k|`` for induced magnetisation along the field ``f``.
    The result has the units of ``susceptibility`` times an arbitrary constant: scale it to nT.
    """
    ny, nx = susceptibility.shape
    py, px = int(ny * FAR_FIELD_PAD), int(nx * FAR_FIELD_PAD)
    padded = np.pad(np.asarray(susceptibility, dtype=float), ((py, py), (px, px)))
    kx, ky = _wavenumbers(padded.shape[0], padded.shape[1], cell)
    k = np.hypot(kx, ky)
    fx, fy, fz = induced_direction(inclination_deg, declination_deg)
    safe = np.where(k > 0, k, 1.0)
    theta = fz + 1j * (fx * kx + fy * ky) / safe
    theta = np.where(k > 0, theta, fz)
    spectrum = theta * theta * k * np.exp(-k * depth_m) * np.fft.fft2(padded)
    return _crop(np.real(np.fft.ifft2(spectrum)), (py, px))


def induced_layer_tmi(
    susceptibility_si: Array,
    cell: float,
    depth_m: float,
    thickness_m: float,
    field: FieldValue,
    pad_fraction: float = FAR_FIELD_PAD,
) -> Array:
    """Total-field anomaly (nT) of a layer of SI susceptibility contrast in the inducing ``field``.

    The layer runs from ``depth_m`` to ``depth_m + thickness_m`` below the observation plane and
    is magnetised along the field, ``M = chi F / mu0`` (induced only, no remanence). Blakely
    (1996, ch. 11) in SI: ``F[dT] = F / 2 Theta^2 exp(-|k| h) (1 - exp(-|k| t)) F[chi]``, with
    ``Theta = f_z + i (f_x k_x + f_y k_y) / |k|`` and ``F`` the total intensity in nT.

    ``field.declination_deg`` must be the declination in the frame of the grid (for a
    projected grid, the magnetic declination minus the meridian convergence). The grid is
    zero-padded by ``pad_fraction`` on each side: no contrast outside the model.
    """
    ny, nx = susceptibility_si.shape
    py, px = int(ny * pad_fraction), int(nx * pad_fraction)
    padded = np.pad(np.asarray(susceptibility_si, dtype=float), ((py, py), (px, px)))
    kx, ky = _wavenumbers(padded.shape[0], padded.shape[1], cell)
    k = np.hypot(kx, ky)
    fx, fy, fz = induced_direction(field.inclination_deg, field.declination_deg)
    safe = np.where(k > 0, k, 1.0)
    theta = np.where(k > 0, fz + 1j * (fx * kx + fy * ky) / safe, fz)
    layer = np.exp(-k * depth_m) * (1.0 - np.exp(-k * thickness_m))
    spectrum = 0.5 * field.total_field_nt * theta * theta * layer * np.fft.fft2(padded)
    return _crop(np.real(np.fft.ifft2(spectrum)), (py, px))


def _gradients(data: Array, cell: float, continuation_m: float) -> tuple[Array, Array, Array]:
    padded, pad = _spectrum(data)
    kx, ky = _wavenumbers(padded.shape[0], padded.shape[1], cell)
    k = np.hypot(kx, ky)
    f = np.fft.fft2(padded) * np.exp(-k * continuation_m)
    dx = np.real(np.fft.ifft2(1j * kx * f))
    dy = np.real(np.fft.ifft2(1j * ky * f))
    dz = np.real(np.fft.ifft2(k * f))
    return _crop(dx, pad), _crop(dy, pad), _crop(dz, pad)


def analytic_signal(tmi: Array, cell: float, continuation_m: float = 0.0) -> Array:
    """Amplitude of the analytic signal, ``sqrt(Tx^2 + Ty^2 + Tz^2)``, in field units per metre.

    ``continuation_m`` upward-continues the field first to suppress line-interpolation noise.
    Cells that were NaN in ``tmi`` are returned as NaN.
    """
    dx, dy, dz = _gradients(tmi, cell, continuation_m)
    amp = np.sqrt(dx * dx + dy * dy + dz * dz)
    return np.where(np.isfinite(tmi), amp, np.nan)


def tilt_derivative(tmi: Array, cell: float, continuation_m: float = 0.0) -> Array:
    """Tilt angle in degrees, ``atan2(Tz, sqrt(Tx^2 + Ty^2))``, within +-90.

    It is positive over a source and zero near its edge for a vertical-sided body, whatever the
    magnetisation direction; it is amplitude-free, so it shows weak and strong sources alike.
    """
    dx, dy, dz = _gradients(tmi, cell, continuation_m)
    tilt = np.degrees(np.arctan2(dz, np.hypot(dx, dy)))
    return np.where(np.isfinite(tmi), tilt, np.nan)
