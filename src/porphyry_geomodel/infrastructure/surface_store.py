"""CSV storage of the synthetic surface surveys (``SurfaceSurveySource``) plus its writer."""

from pathlib import Path

import pandas as pd

from porphyry_geomodel.application.gis_ports import GeochemSample, MagReading
from porphyry_geomodel.infrastructure.synthetic.surface import ELEMENT_COLUMNS, SurfaceDataset


class SurfaceCsvStore:
    """``soil.csv``, ``rockchip.csv`` and ``mag_points.csv`` in one directory."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def write(self, dataset: SurfaceDataset) -> None:
        """Write deterministic CSVs (fixed decimals, LF endings)."""
        self._dir.mkdir(parents=True, exist_ok=True)
        for name, table in (
            ("soil", dataset.soil),
            ("rockchip", dataset.rockchip),
            ("mag_points", dataset.mag),
        ):
            table.to_csv(
                self._dir / f"{name}.csv", index=False, float_format="%.3f", lineterminator="\n"
            )

    def _geochem(self, name: str) -> list[GeochemSample]:
        table = pd.read_csv(self._dir / f"{name}.csv", keep_default_na=False)
        out: list[GeochemSample] = []
        for r in table.to_dict("records"):
            out.append(
                GeochemSample(
                    sample_id=str(r["sample_id"]),
                    sample_type=str(r["sample_type"]),
                    collected_on=str(r["collected_on"]),
                    x=float(r["x_mine"]),
                    y=float(r["y_mine"]),
                    z_rl=float(r["z_rl"]),
                    values={e: float(r[e]) for e in ELEMENT_COLUMNS},
                    lith_code=str(r.get("lith_code", "")),
                    alteration=str(r.get("alteration", "")),
                    weathering=str(r.get("weathering", "")),
                )
            )
        return out

    def soil(self) -> list[GeochemSample]:
        """Soil samples."""
        return self._geochem("soil")

    def rockchip(self) -> list[GeochemSample]:
        """Rock-chip samples."""
        return self._geochem("rockchip")

    def magnetics(self) -> list[MagReading]:
        """Ground magnetic readings."""
        table = pd.read_csv(self._dir / "mag_points.csv")
        return [
            MagReading(
                str(r["line_id"]),
                str(r["station_id"]),
                float(r["x_mine"]),
                float(r["y_mine"]),
                float(r["z_rl"]),
                float(r["tmi_nt"]),
            )
            for r in table.to_dict("records")
        ]
