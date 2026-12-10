"""Loads the South-East Asian deposits of USGS OFR 2008-1155 as ``ref_porphyry_deposit_pt``."""

import csv
from pathlib import Path

from porphyry_geomodel.application.gis_model import LayerData, wkt_point

SE_ASIA = (
    "Indonesia",
    "Philippines",
    "Papua New Guinea",
    "Malaysia",
    "Myanmar",
    "Thailand",
    "Laos",
    "Vietnam",
)
SOURCE = "USGS OFR 2008-1155, Porphyry copper deposits of the world (PorCuTX2008.txt)"
LICENSE = "USGS-authored, U.S. public domain per USGS policy (to confirm on the landing page)"


def _number(text: str, *, zero_is_missing: bool) -> float | None:
    text = text.strip()
    if not text:
        return None
    value = float(text)
    return None if zero_is_missing and value == 0.0 else value


def read_deposits(path: Path, countries: tuple[str, ...] = SE_ASIA) -> list[dict[str, object]]:
    """Parse the tab-delimited file (Mac Roman); zero grades are missing; first duplicate id wins."""
    with path.open(newline="", encoding="mac_roman") as fh:
        rows = list(csv.reader(fh, delimiter="\t"))
    col = {name.strip(): i for i, name in enumerate(rows[0])}
    seen: set[str] = set()
    out: list[dict[str, object]] = []
    for row in rows[1:]:
        if len(row) <= col["DepositID"]:
            continue
        country = row[col["Country"]].strip()
        deposit_id = row[col["DepositID"]].strip()
        if country not in countries or deposit_id in seen:
            continue
        seen.add(deposit_id)
        out.append(
            {
                "deposit_id": deposit_id,
                "name": row[col["NameDeposit"]].strip(),
                "country": country,
                "province": row[col["StateProvince"]].strip(),
                "subtype": row[col["Subtype"]].strip(),
                "age_my": _number(row[col["AgeMY"]], zero_is_missing=True),
                "tonnage_mt": _number(row[col["Tonnage"]], zero_is_missing=True),
                "cu_pct": _number(row[col["Copper grade"]], zero_is_missing=True),
                "mo_pct": _number(row[col["Molybdenum grade"]], zero_is_missing=True),
                "au_gpt": _number(row[col["Gold grade"]], zero_is_missing=True),
                "ag_gpt": _number(row[col["Silver grade"]], zero_is_missing=True),
                "lon": float(row[col["LongitudeDecimal"]]),
                "lat": float(row[col["LatitudeDecimal"]]),
            }
        )
    return out


def deposit_layer(path: Path) -> LayerData:
    """Regional occurrences as an EPSG:4326 point layer (not synthetic: public data)."""
    deposits = read_deposits(path)
    keys = [
        "deposit_id",
        "name",
        "country",
        "province",
        "subtype",
        "age_my",
        "tonnage_mt",
        "cu_pct",
        "mo_pct",
        "au_gpt",
        "ag_gpt",
    ]
    return LayerData(
        name="ref_porphyry_deposit_pt",
        geometry_type="Point",
        epsg=4326,
        title="Porphyry copper deposits of South-East Asia (USGS OFR 2008-1155)",
        columns={k: [d[k] for d in deposits] for k in keys},
        geometries=[wkt_point(float(d["lon"]), float(d["lat"])) for d in deposits],  # type: ignore[arg-type]
        source=SOURCE,
        license=LICENSE,
        synthetic=False,
    )
