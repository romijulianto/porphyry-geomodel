"""Estimation domains: the geological units whose samples are estimated together.

The Phase 2 block model carries a lithology and a weathering code per block, and every composite
carries the same pair as ``"<LITH>-<WEATH>"`` (for example ``VCL-SUP``). Estimation merges those
pairs into a few stationary-enough units and applies hard boundaries between them:

- ``POR_HYP``   diorite porphyry stock, hypogene: the mineralised core. The late low-grade phase
  (``PO2``) and the breccia pipe (``BRX``) are logged and composited under their own codes but the
  structural model keeps one stock, so they estimate in this domain (see ADR-0014);
- ``HALO_PROX`` proximal halo: host volcanics, hypogene, within a distance of the stock chosen
  from the contact profile (spec 004 AC70; ``domain.halo``), where the grade still decays
  steeply away from the stock;
- ``HALO_HYP``  host volcanics (andesite and volcaniclastics), hypogene: the Cu-Au halo (the
  distal halo when the proximal halo is split off);
- ``SUPERGENE`` supergene enrichment blanket (any host);
- ``OXIDE``     oxide zone;
- ``LEACHED``   leached cap, Cu depleted;
- ``WASTE``     late barren dyke, any weathering: a hard boundary and never estimated.

Weathering overprints the host, so a non-hypogene weathering zone wins over the lithology; the
dyke wins over everything.
"""

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.structural import (
    AIR,
    LITHOLOGY_CODES,
    WEATHERING_CODES,
    modelled_lithology,
)

WASTE = "WASTE"
HALO_PROX = "HALO_PROX"
ESTIMATION_DOMAINS = ("POR_HYP", HALO_PROX, "HALO_HYP", "SUPERGENE", "OXIDE", "LEACHED")
ALL_DOMAINS = (*ESTIMATION_DOMAINS, WASTE)
#: Domains large enough to carry the acceptance checks on their own (the thin weathering sheets
#: are reported but not gated).
MAIN_DOMAINS = ("POR_HYP", HALO_PROX, "HALO_HYP", "SUPERGENE")

_WEATHERED = {"SUP": "SUPERGENE", "OXD": "OXIDE", "LCH": "LEACHED"}


def estimation_domain(lithology: str, weathering: str) -> str:
    """Estimation domain of a lithology code and a weathering code (``WASTE`` for the dyke)."""
    lithology = modelled_lithology(lithology)  # the stock phases are one modelled unit
    if lithology == "DYK":
        return WASTE
    if weathering in _WEATHERED:
        return _WEATHERED[weathering]
    if weathering != "HYP":
        raise ValueError(f"unknown weathering code {weathering!r}")
    return "POR_HYP" if lithology == "POR" else "HALO_HYP"


def composite_estimation_domain(domain: str) -> str:
    """Estimation domain of a composite domain label such as ``VCL-SUP``."""
    lithology, _, weathering = domain.partition("-")
    return estimation_domain(lithology, weathering)


def block_domain_index(
    lithology: NDArray[np.int8],
    weathering: NDArray[np.int8],
    proximal: NDArray[np.bool_] | None = None,
) -> NDArray[np.int8]:
    """Index into ``ALL_DOMAINS`` per block (``-1`` for air).

    ``proximal`` marks the blocks within the proximal-halo distance of the stock: their
    ``HALO_HYP`` becomes ``HALO_PROX``.
    """
    table = np.full((len(LITHOLOGY_CODES), len(WEATHERING_CODES)), -1, dtype=np.int8)
    for i, lith in enumerate(LITHOLOGY_CODES):
        for j, weath in enumerate(WEATHERING_CODES):
            table[i, j] = ALL_DOMAINS.index(estimation_domain(lith, weath))
    in_ground = (lithology != AIR) & (weathering != AIR)
    out = np.full(lithology.shape, -1, dtype=np.int8)
    out[in_ground] = table[lithology[in_ground], weathering[in_ground]]
    if proximal is not None:
        halo = out == ALL_DOMAINS.index("HALO_HYP")
        out[halo & proximal] = ALL_DOMAINS.index(HALO_PROX)
    return out


def model_domain_index(blocks: BlockModel) -> NDArray[np.int8]:
    """Domain index of a block model, with its proximal halo when it carries ``halo_prox``."""
    flag = blocks.extra.get("halo_prox")
    proximal = None if flag is None else np.nan_to_num(flag) > 0.5
    return block_domain_index(blocks.lithology, blocks.weathering, proximal)
