"""Downhole records beyond the assay and lithology tables: alteration, core runs, density, ...

All are plain frozen records. Intervals keep the ``Interval`` contract (``from_m`` below ``to_m``).
"""

from dataclasses import dataclass

from porphyry_geomodel.domain.drillhole import Interval


@dataclass(frozen=True)
class AlterationInterval(Interval):
    """Logged alteration type over an interval (potassic, phyllic, argillic, propylitic, ...)."""

    alt_code: str


@dataclass(frozen=True)
class CoreRun(Interval):
    """One core run: recovery (% of the run length) and RQD (% of the run length)."""

    recovery_pct: float
    rqd_pct: float


@dataclass(frozen=True)
class DensityMeasurement(Interval):
    """Bulk density (t/m3) of a core piece by the Archimedes method; porous rock is wax-coated."""

    density_t_m3: float
    method: str  # ``ARCH`` or ``ARCH-WAX``


@dataclass(frozen=True)
class SequentialCopper:
    """Sequential Cu of a sample: total, acid-soluble and cyanide-soluble copper (%)."""

    sample_id: str
    cu_t_pct: float
    cu_as_pct: float
    cu_cn_pct: float

    @property
    def cu_residual_pct(self) -> float:
        """Copper left after both leaches (primary sulphide)."""
        return self.cu_t_pct - self.cu_as_pct - self.cu_cn_pct


@dataclass(frozen=True)
class MultiElement:
    """Mo (ppm) and S (%) of a sample."""

    sample_id: str
    mo_ppm: float
    s_pct: float
