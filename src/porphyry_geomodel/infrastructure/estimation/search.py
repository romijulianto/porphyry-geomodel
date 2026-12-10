"""Anisotropic neighbourhood search on a KD-tree (scipy) shared by the three estimators."""

from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.spatial import cKDTree

from porphyry_geomodel.application.estimation_models import EstimationRequest, SearchParams
from porphyry_geomodel.domain.neighbourhood import select_neighbours
from porphyry_geomodel.domain.variography import rotation_axes

Array = NDArray[np.float64]


@dataclass(frozen=True)
class ChunkNeighbours:
    """Neighbours of a chunk of blocks, compacted to the chosen samples."""

    rows: NDArray[np.int64]  # positions of the blocks in the request
    sample_index: NDArray[np.int64]  # (m, k) indices of the samples (padding is 0)
    valid: NDArray[np.bool_]  # (m, k)
    distance: Array  # (m, k) Euclidean metres (inf for padding)
    n_samples: NDArray[np.int64]
    n_holes: NDArray[np.int64]
    hole_distance: Array


def scaled(xyz: Array, search: SearchParams) -> Array:
    """Coordinates in the search ellipsoid frame: the ellipsoid becomes the unit sphere."""
    axes = rotation_axes(search.azimuth_deg, search.plunge_deg, search.rotation_deg)
    return (xyz @ axes.T) / np.asarray(search.radii)


def iter_neighbourhoods(
    request: EstimationRequest, search: SearchParams | None = None, chunk: int = 2000
) -> Iterator[ChunkNeighbours]:
    """Yield the neighbourhoods of the blocks that have enough samples inside the ellipsoid."""
    s = search or request.search
    xyz = request.sample_xyz
    n = len(xyz)
    if n == 0 or len(request.centroids) == 0:
        return
    tree = cKDTree(scaled(xyz, s))
    blocks_scaled = scaled(request.centroids, s)
    nearest, _ = tree.query(blocks_scaled, k=1, distance_upper_bound=1.0)
    in_range = np.isfinite(nearest)
    if s.max_distance_m is not None:
        near_m, _ = cKDTree(xyz).query(
            request.centroids, k=1, distance_upper_bound=s.max_distance_m
        )
        in_range &= np.isfinite(near_m)
    candidates_rows = np.flatnonzero(in_range)
    k = int(min(n, s.candidates))
    for start in range(0, len(candidates_rows), chunk):
        rows = candidates_rows[start : start + chunk]
        d_scaled, idx = tree.query(blocks_scaled[rows], k=k, distance_upper_bound=1.0)
        d_scaled = d_scaled.reshape(len(rows), -1)
        idx = idx.reshape(len(rows), -1)
        valid = np.isfinite(d_scaled)
        safe = np.where(valid, idx, 0)
        euclid = np.linalg.norm(xyz[safe] - request.centroids[rows][:, None, :], axis=2)
        euclid = np.where(valid, euclid, np.inf)
        hood = select_neighbours(
            request.sample_holes[safe], euclid, s.min_samples, s.max_samples, s.max_per_hole
        )
        good = hood.n_samples > 0
        if not good.any():
            continue
        keep = hood.keep[good]
        order = np.argsort(~keep, axis=1, kind="stable")[:, : s.max_samples]
        yield ChunkNeighbours(
            rows=rows[good],
            sample_index=np.take_along_axis(safe[good], order, axis=1),
            valid=np.take_along_axis(keep, order, axis=1),
            distance=np.take_along_axis(np.where(keep, euclid[good], np.inf), order, axis=1),
            n_samples=hood.n_samples[good],
            n_holes=hood.n_holes[good],
            hole_distance=hood.hole_distance[good],
        )
