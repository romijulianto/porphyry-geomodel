"""Grade estimators behind the ``GradeEstimator`` port: local ordinary kriging, NN and IDW."""

from dataclasses import replace

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import (
    EstimationOutput,
    EstimationRequest,
    NeighbourhoodMetrics,
)
from porphyry_geomodel.domain.kriging import (
    block_variance,
    discretisation_offsets,
    krige_batch,
    kriging_efficiency,
    simple_kriging_mean_weight,
)
from porphyry_geomodel.infrastructure.estimation.search import iter_neighbourhoods

Array = NDArray[np.float64]


def _empty(n: int) -> dict[str, Array]:
    return {k: np.full(n, np.nan) for k in ("estimate", "variance", "slope", "hole_distance")}


class LocalOrdinaryKriging:
    """Ordinary kriging in a local anisotropic neighbourhood with block discretisation.

    Blocks are estimated at block support: the sample-to-block covariance is averaged over a
    regular ``discretisation`` sub-grid of the block (3 x 3 x 3 by default). A block with fewer
    than ``min_samples`` samples in the search ellipsoid stays unestimated. Negative estimates
    (negative weights) are set to zero and counted.
    """

    name = "ok"

    def __init__(self, chunk: int = 1500) -> None:
        """``chunk`` is the number of blocks solved together."""
        self._chunk = chunk

    def estimate(self, request: EstimationRequest) -> EstimationOutput:
        """Estimate, kriging variance and slope of regression for the request blocks."""
        if request.model is None:
            raise ValueError("ordinary kriging needs a variogram model")
        nb = len(request.centroids)
        out = _empty(nb)
        efficiency = np.full(nb, np.nan)
        n_samples = np.zeros(nb, dtype=np.int64)
        n_holes = np.zeros(nb, dtype=np.int64)
        offsets = discretisation_offsets(request.block_size, request.discretisation)
        bvar = block_variance(request.model, offsets)
        negative = 0
        for hood in iter_neighbourhoods(request, chunk=self._chunk):
            r = hood.rows
            batch = krige_batch(
                request.model,
                request.centroids[r],
                request.sample_xyz[hood.sample_index],
                request.sample_values[hood.sample_index],
                hood.valid,
                offsets,
                bvar,
            )
            negative += int((batch.estimate < 0).sum())
            out["estimate"][r] = np.maximum(batch.estimate, 0.0)
            out["variance"][r] = batch.variance
            out["slope"][r] = batch.slope
            efficiency[r] = kriging_efficiency(bvar, batch.variance)
            out["hole_distance"][r] = hood.hole_distance
            n_samples[r], n_holes[r] = hood.n_samples, hood.n_holes
        return EstimationOutput(
            out["estimate"], out["variance"], out["slope"], n_samples, n_holes,
            out["hole_distance"], negative, efficiency,
        )  # fmt: skip


class KrigingNeighbourhoodProbe:
    """Kriging-neighbourhood analysis metrics of test blocks (same search and kriging as OK)."""

    def __init__(self, chunk: int = 1500) -> None:
        """``chunk`` is the number of blocks solved together."""
        self._chunk = chunk

    def evaluate(self, request: EstimationRequest) -> NeighbourhoodMetrics:
        """Slope, kriging efficiency, weight of the mean and negative weights per block."""
        if request.model is None:
            raise ValueError("the neighbourhood analysis needs a variogram model")
        nb = len(request.centroids)
        slope, ke, mean_w, neg = (np.full(nb, np.nan) for _ in range(4))
        n_samples = np.zeros(nb, dtype=np.int64)
        offsets = discretisation_offsets(request.block_size, request.discretisation)
        bvar = block_variance(request.model, offsets)
        for hood in iter_neighbourhoods(request, chunk=self._chunk):
            r = hood.rows
            xyz = request.sample_xyz[hood.sample_index]
            batch = krige_batch(
                request.model, request.centroids[r], xyz,
                request.sample_values[hood.sample_index], hood.valid, offsets, bvar,
            )  # fmt: skip
            slope[r] = batch.slope
            ke[r] = kriging_efficiency(bvar, batch.variance)
            mean_w[r] = simple_kriging_mean_weight(
                request.model, request.centroids[r], xyz, hood.valid, offsets
            )
            neg[r] = np.sum(np.where(hood.valid, np.minimum(batch.weights, 0.0), 0.0), axis=1)
            n_samples[r] = hood.n_samples
        return NeighbourhoodMetrics(slope, ke, mean_w, neg, n_samples)


class NearestNeighbourEstimator:
    """Value of the nearest sample in the anisotropic metric (polygonal estimate)."""

    name = "nn"

    def estimate(self, request: EstimationRequest) -> EstimationOutput:
        """Nearest-neighbour estimates inside the search ellipsoid."""
        nb = len(request.centroids)
        out = _empty(nb)
        one = replace(request.search, min_samples=1, max_samples=1, max_per_hole=1, candidates=4)
        for hood in iter_neighbourhoods(request, search=one):
            out["estimate"][hood.rows] = request.sample_values[hood.sample_index[:, 0]]
        z = np.zeros(nb, dtype=np.int64)
        return EstimationOutput(
            out["estimate"], out["variance"], out["slope"], z, z, out["hole_distance"]
        )


class InverseDistanceEstimator:
    """Inverse-distance weighting (power from the request) of the same neighbourhood as OK."""

    name = "idw"

    def estimate(self, request: EstimationRequest) -> EstimationOutput:
        """IDW estimates; distances are floored at 1 m so a sample at the centre dominates."""
        nb = len(request.centroids)
        out = _empty(nb)
        n_samples = np.zeros(nb, dtype=np.int64)
        n_holes = np.zeros(nb, dtype=np.int64)
        for hood in iter_neighbourhoods(request):
            w = np.where(hood.valid, 1.0 / np.maximum(hood.distance, 1.0) ** request.idw_power, 0.0)
            vals = request.sample_values[hood.sample_index]
            out["estimate"][hood.rows] = (w * vals).sum(axis=1) / w.sum(axis=1)
            n_samples[hood.rows], n_holes[hood.rows] = hood.n_samples, hood.n_holes
        return EstimationOutput(
            out["estimate"], out["variance"], out["slope"], n_samples, n_holes, out["hole_distance"]
        )
