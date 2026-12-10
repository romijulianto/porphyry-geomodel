"""A small synthetic field dataset around the prospect, with deliberately invalid records."""

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from porphyry_geomodel.application.gis_ports import GeographicConverter
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.field_data import FieldRecord

WEATHERING = ("OXD", "LCH", "SUP", "HYP")


@dataclass(frozen=True)
class FieldSampleConfig:
    """Size and date of the sample survey."""

    seed: int = 20260314
    survey_date: date = date(2026, 3, 14)
    n_outcrop: int = 12
    n_rockchip: int = 10
    n_soil_rows: int = 4
    n_soil_cols: int = 5
    half_width_m: float = 400.0


class FieldSampleGenerator:
    """Generates valid records (consistent with the deposit zoning) plus a fixed set of bad ones."""

    def __init__(
        self,
        config: FieldSampleConfig,
        transform: MineGridTransform,
        converter: GeographicConverter,
    ) -> None:
        """Mine-grid positions are converted to WGS 84 through the CRS chain."""
        self._cfg, self._t, self._conv = config, transform, converter

    def _lonlat(self, dx: float, dy: float) -> tuple[float, float]:
        e, n = self._t.to_utm(np.array([self._t.mine_e0 + dx]), np.array([self._t.mine_n0 + dy]))
        lon, lat = self._conv.utm_to_wgs84(e, n)
        return float(lon[0]), float(lat[0])

    def _day(self, k: int) -> str:
        return (self._cfg.survey_date + timedelta(days=k % 5)).isoformat()

    @staticmethod
    def _zone(radius: float) -> tuple[str, str]:
        """Lithology and alteration code for a distance from the stock axis (mine grid)."""
        if radius < 120:
            return "POR", "POT"
        if radius < 220:
            return "POR", "PHY"
        return "AND", "PRO"

    def generate(self) -> list[FieldRecord]:
        """Valid records first, then the invalid ones (the last block of each layer)."""
        cfg = self._cfg
        rng = np.random.default_rng(cfg.seed)
        out: list[FieldRecord] = []
        row = {"field_outcrop_pt": 0, "field_rockchip_pt": 0, "field_soil_pt": 0}

        def add(layer: str, attrs: dict[str, object], lon: float | None, lat: float | None) -> None:
            out.append(FieldRecord(layer, row[layer], attrs, lon, lat))
            row[layer] += 1

        def outcrop(i: int, dx: float, dy: float, **over: object) -> None:
            lith, alt = self._zone(float(np.hypot(dx, dy)))
            attrs: dict[str, object] = {
                "obs_id": f"OC-{i:03d}",
                "observed_on": self._day(i),
                "geologist": "RJ",
                "lith_code": lith,
                "alteration": alt,
                "weathering": WEATHERING[int(rng.integers(0, 3))],
                "strike_deg": int(rng.integers(0, 360)),
                "dip_deg": int(rng.integers(30, 90)),
                "notes": "synthetic observation",
            }
            attrs.update(over)
            lon, lat = self._lonlat(dx, dy)
            add("field_outcrop_pt", attrs, lon, lat)

        def rockchip(i: int, dx: float, dy: float, **over: object) -> None:
            lith, alt = self._zone(float(np.hypot(dx, dy)))
            attrs: dict[str, object] = {
                "sample_id": f"RC-F-{i:03d}",
                "sample_type": "ROCK_CHIP",
                "observed_on": self._day(i),
                "geologist": "RJ",
                "lith_code": lith,
                "alteration": alt,
                "mineralisation": "quartz-magnetite veinlets" if alt == "POT" else "",
                "notes": "synthetic sample",
            }
            attrs.update(over)
            lon, lat = self._lonlat(dx, dy)
            add("field_rockchip_pt", attrs, lon, lat)

        def soil(i: int, dx: float, dy: float, **over: object) -> None:
            attrs: dict[str, object] = {
                "sample_id": f"SO-F-{i:03d}",
                "sample_type": "SOIL",
                "observed_on": self._day(i),
                "geologist": "RJ",
                "depth_cm": float(rng.choice([20, 25, 30, 40])),
                "horizon": "B",
                "notes": "",
            }
            attrs.update(over)
            lon, lat = self._lonlat(dx, dy)
            add("field_soil_pt", attrs, lon, lat)

        half = cfg.half_width_m
        for i in range(1, cfg.n_outcrop + 1):
            outcrop(i, *(rng.uniform(-half, half, 2)))
        for i in range(1, cfg.n_rockchip + 1):
            rockchip(i, *(rng.uniform(-half, half, 2)))
        xs = np.linspace(-half, half, cfg.n_soil_cols)
        ys = np.linspace(-half, half, cfg.n_soil_rows)
        for i, (dx, dy) in enumerate(((x, y) for y in ys for x in xs), start=1):
            soil(i, float(dx), float(dy))

        # Deliberately invalid records (each breaks exactly one rule, one breaks two).
        n = cfg.n_outcrop
        outcrop(n + 1, 50.0, 50.0, lith_code="XYZ")  # not in the lithology list
        outcrop(n + 2, -60.0, 20.0, observed_on="14/03/2026")  # not an ISO date
        outcrop(n + 3, 10.0, -90.0, obs_id="OC-001")  # repeats an id of this file
        outcrop(n + 4, 90.0, 90.0, dip_deg=140)  # dip above 90
        m = cfg.n_rockchip
        rockchip(m + 1, 30.0, 30.0, sample_id="")  # missing id
        rockchip(m + 2, -30.0, 60.0, sample_type="SOIL")  # wrong sample type for this layer
        rockchip(m + 3, 100.0, -20.0, alteration="QSP")  # not in the alteration list
        k = cfg.n_soil_rows * cfg.n_soil_cols
        soil(k + 1, 0.0, 0.0, depth_cm=-5.0)  # negative depth
        soil(k + 2, 20.0, 20.0, depth_cm=400.0)  # deeper than any soil sample
        soil(k + 3, 40.0, -40.0, observed_on="2099-01-01")  # in the future
        out.append(
            FieldRecord("field_soil_pt", row["field_soil_pt"], _bad_position(k + 4), 0.0, 0.0)
        )
        row["field_soil_pt"] += 1
        far_lon, far_lat = self._lonlat(250_000.0, 0.0)  # 250 km away
        soil(k + 5, 0.0, 0.0, sample_id=f"SO-F-{k + 5:03d}")
        out[-1] = FieldRecord(out[-1].layer, out[-1].row, out[-1].attributes, far_lon, far_lat)
        return out


def _bad_position(i: int) -> dict[str, object]:
    return {
        "sample_id": f"SO-F-{i:03d}",
        "sample_type": "SOIL",
        "observed_on": "2026-03-14",
        "depth_cm": 25.0,
    }
