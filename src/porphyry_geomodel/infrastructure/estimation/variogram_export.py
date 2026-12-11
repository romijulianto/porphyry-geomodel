"""Variogram models in the forms a resource geologist types into a package (spec 005 AC94).

Two files beside ``variogram_models.csv`` (which carries the ordered principal form of every
structure):

- ``variogram_export.csv``: one row per model in the fields of a Datamine Studio variogram model
  parameter file (one rotation per model, ranges along the rotated X, Y and Z of each structure),
  plus the same rotation as a dip, dip azimuth and pitch;
- ``variogram_export.md``: the conventions, their sources and what is not verified.

The Datamine fields and rotation sense were read from the vendor's online help on the date in
``CHECKED``; the files have not been opened in Datamine, Leapfrog Edge or Isatis (no licence).
"""

import csv
from pathlib import Path

from porphyry_geomodel.application.estimation_models import FittedVariogram
from porphyry_geomodel.domain.variogram_axes import (
    datamine_zxy_angles,
    line_direction,
    plane_orientation,
    principal_structures,
    shared_frame,
)

CHECKED = "2026-12-11"
DATAMINE_VARIOGRAM_URL = "https://docs.dataminesoftware.com/StudioRM/Latest/STUDIO_RM/Grade%20Estimation%20Variograms.htm"
DATAMINE_ROTATION_URL = (
    "https://docs.dataminesoftware.com/StudioRM/2.0/STUDIO_RM/"
    "Grade%20Estimation%20Search%20Volume%20Introduction.htm"
)
LEAPFROG_URLS = (
    "https://help.seequent.com/Geo/5.1/en-GB/Content/estimation/variograms.htm",
    "https://help.seequent.com/Geo/6.0/en-GB/Content/estimation/ellipsoid-widget.htm",
)
#: Datamine structure type codes (STn): 1 spherical, 3 exponential (vendor help).
DATAMINE_KIND = {"spherical": 1, "exponential": 3}
MAX_STRUCTURES = 2


def trend_plunge(v: object) -> str:
    """A line as ``TTT/PP`` (trend / plunge, whole degrees)."""
    t, p = line_direction(v)  # type: ignore[arg-type]
    return f"{round(t) % 360:03d}/{round(p):02d}"


def _num(v: float, digits: int = 0) -> str:
    """``v`` to ``digits`` decimals, with no negative zero (``-0.00`` reads as a sign error)."""
    return f"{round(v, digits) + 0.0:.{digits}f}"


def export_rows(fits: dict[tuple[str, str], FittedVariogram]) -> list[dict[str, str]]:
    """One row per model: Datamine parameter-file fields and the generic dip / pitch form."""
    rows = []
    for ref, ((domain, element), fit) in enumerate(sorted(fits.items()), 1):
        m = fit.model
        frame = shared_frame(m)
        major, semi, minor = frame.axes
        a, b, c = datamine_zxy_angles(semi, major)
        dip, dip_azimuth, pitch = plane_orientation(major, semi, minor)
        row = {
            "domain": domain, "element": element, "unfolded": "yes" if fit.frame else "no",
            "VREFNUM": str(ref), "VANGLE1": _num(a, 2), "VANGLE2": _num(b, 2),
            "VANGLE3": _num(c, 2), "VAXIS1": "3", "VAXIS2": "1", "VAXIS3": "2",
            "NUGGET": f"{m.nugget:.6g}",
        }  # fmt: skip
        for i in range(MAX_STRUCTURES):
            key = f"ST{i + 1}"
            if i < len(m.structures):
                st, r = m.structures[i], frame.ranges[i]
                row[key] = str(DATAMINE_KIND[st.kind])
                # X: semi-major, Y: major, Z: minor (of the dominant structure)
                row[f"{key}PAR1"], row[f"{key}PAR2"] = _num(r[1]), _num(r[0])
                row[f"{key}PAR3"], row[f"{key}PAR4"] = _num(r[2]), f"{st.sill:.6g}"
            else:
                row.update({key: "", **{f"{key}PAR{j}": "" for j in range(1, 5)}})
        own = [str(i + 1) for i, r in enumerate(frame.ranges) if not r[0] >= r[1] >= r[2]]
        row["major_trend_plunge"] = trend_plunge(major)
        row["semi_major_trend_plunge"] = trend_plunge(semi)
        row["minor_trend_plunge"] = trend_plunge(minor)
        row["dip_deg"], row["dip_azimuth_deg"] = _num(dip, 1), _num(dip_azimuth, 1)
        row["pitch_deg"] = _num(pitch, 1)
        row["dominant_structure"] = str(frame.dominant + 1)
        row["own_order_differs"] = ";".join(own)
        rows.append(row)
    return rows


def write_exports(directory: Path, fits: dict[tuple[str, str], FittedVariogram]) -> None:
    """Write ``variogram_export.csv`` and ``variogram_export.md``."""
    rows = export_rows(fits)
    if not rows:
        return
    with (directory / "variogram_export.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    cap = next(
        (
            float(f.model.meta.get("zonal_range_m", 0.0))
            for f in fits.values()
            if f.model.meta.get("zonal_range_m")
        ),
        None,
    )
    (directory / "variogram_export.md").write_text(
        "\n".join(_markdown(rows, fits, cap)) + "\n", encoding="utf-8", newline="\n"
    )


def _markdown(
    rows: list[dict[str, str]],
    fits: dict[tuple[str, str], FittedVariogram],
    cap: float | None,
) -> list[str]:
    zonal = (
        f"A zonal axis (no range resolved within the lags) carries the declared range "
        f"**{cap:,.0f} m**, flagged in `variogram_models.csv` (`zonal_axes`)."
        if cap
        else "No model has a zonal axis."
    )
    lines = [
        "# Variogram models for typing into a package",
        "",
        "Synthetic, fictional deposit: illustrative only, not JORC 2012 / KCMI 2017 compliant, "
        "no Competent Person.",
        "",
        "## Conventions",
        "",
        "- **Coordinates.** Mine grid: X east, Y north, Z the RL, metres; trends are mine-grid "
        "azimuths. A model marked `unfolded` (a thin sheet) is in the frame `z' = z - base(x, y)` "
        "(methodology Section 7): a package must estimate it in the same frame, or replace the "
        "unfolding with its own trend surface.",
        "- **Structures.** Spherical, with the true range; sills and the nugget in absolute "
        "units (Cu %^2, Au (g/t)^2). " + zonal + " It is finite so that every package takes it "
        "as typed; within the 300 m search reach a spherical structure of that range keeps at "
        "least 95.5 % of its covariance, so it behaves as zonal there.",
        "- **Principal form, per structure** (`variogram_models.csv`): ranges ordered major >= "
        "semi-major >= minor, the trend / plunge of each axis, and, for packages that rotate "
        "each structure on its own, the dip and dip azimuth of the plane of the major and "
        "semi-major axes with the pitch of the major axis (definition below). The structures of "
        "one model share the same three lines; each orders them by its own ranges.",
        "- **One rotation per model** (`variogram_export.csv`): the axes ordered by the "
        "dominant structure (largest sill); every structure gives its ranges along those same "
        "axes, so a structure listed in `own_order_differs` has, for example, a longer range on "
        "Z than on Y. This is the form of a package that takes one rotation per model.",
        "",
        "## Package conventions and their sources (checked " + CHECKED + ")",
        "",
        "| Package | Fields written | Convention | Verified against |",
        "|---|---|---|---|",
        "| Datamine Studio RM (variogram model parameter file) | `VANGLE1-3`, `VAXIS1-3` = 3, 1, "
        "2, `NUGGET`, `STn` (1 spherical), `STnPAR1-3` = ranges along the rotated X, Y, Z, "
        "`STnPAR4` = sill | One rotation for all structures. First a rotation about Z (azimuth), "
        "then about the new X (dip), then about the new Y, each **clockwise when viewed along "
        "the positive axis towards the origin** (the opposite of the right-hand rule in the X "
        "east, Y north, Z up frame). After them Y is the major axis (trend `VANGLE1`, plunge "
        "`VANGLE2`), X the semi-major, Z the minor axis of the dominant structure | Vendor "
        f"help, variogram model fields and the zonal example with a 10000 m range: "
        f"<{DATAMINE_VARIOGRAM_URL}>; rotation sense: <{DATAMINE_ROTATION_URL}>. A test "
        "rebuilds the axes from the angles with that definition. Not tested in Datamine |",
        "| Leapfrog Edge | `dip_deg`, `dip_azimuth_deg`, `pitch_deg` and the ranges per "
        "structure | Generic: dip and dip azimuth of the plane of the major and semi-major axes "
        "(pole = minor axis), pitch of the major axis in that plane measured from the strike "
        "(dip azimuth - 90) towards the down-dip line, 0 to 180 | The help names Dip, Dip "
        "Azimuth and Pitch for the variogram ellipsoid and Major, Semi-major, Minor ranges per "
        "structure. It does not define the pitch reference or sense, does not say whether each "
        "structure may take its own direction, nor whether a structure may have a minor range "
        f"longer than its major: <{LEAPFROG_URLS[0]}>, "
        f"<{LEAPFROG_URLS[1]}>. **Unverified for Leapfrog Edge** |",
        "| Isatis | the principal form and the one-rotation form | Generic, as above | No "
        "official documentation reached. **Unverified for Isatis** |",
        "",
        "## Models",
        "",
        "| Domain | Element | Datamine VANGLE1 / 2 / 3 (VAXIS 3, 1, 2) | Axes Y / X / Z "
        "(trend/plunge) | Dip / dip azimuth / pitch | Nugget | Structures: sill, ranges along "
        "Y / X / Z (m) |",
        "|---|---|---|---|---|---:|---|",
    ]
    for r in rows:
        fit = fits[(r["domain"], r["element"])]
        structs = []
        for i, st in enumerate(fit.model.structures, 1):
            p = f"ST{i}"
            flag = " (own order differs)" if str(i) in r["own_order_differs"].split(";") else ""
            structs.append(
                f"{st.sill:.4g}: {r[p + 'PAR2']} / {r[p + 'PAR1']} / {r[p + 'PAR3']}{flag}"
            )
        lines.append(
            f"| {r['domain']} | {r['element']}{' (unfolded)' if r['unfolded'] == 'yes' else ''} "
            f"| {r['VANGLE1']} / {r['VANGLE2']} / {r['VANGLE3']} "
            f"| {r['major_trend_plunge']} / {r['semi_major_trend_plunge']} / "
            f"{r['minor_trend_plunge']} | {r['dip_deg']} / {r['dip_azimuth_deg']} / "
            f"{r['pitch_deg']} | {float(r['NUGGET']):.4g} | {'; '.join(structs)} |"
        )
    lines += [
        "",
        "Per-structure principal form (each structure with its own order and rotation): "
        "`variogram_models.csv`.",
    ]
    return lines


def principal_columns(fit: FittedVariogram) -> list[list[str]]:
    """Per structure: ordered ranges, axis directions, zonal axes, angles and plane / pitch."""
    names = ("major", "semi-major", "minor")
    out = []
    for p in principal_structures(fit.model):
        dip, dip_azimuth, pitch = plane_orientation(*p.axes)
        out.append(
            [
                *(_num(r) for r in p.ranges),
                *(trend_plunge(v) for v in p.axes),
                ";".join(n for n, z in zip(names, p.zonal, strict=True) if z),
                _num(p.azimuth_deg, 1), _num(p.plunge_deg, 1), _num(p.rotation_deg, 1),
                _num(dip, 1), _num(dip_azimuth, 1), _num(pitch, 1),
            ]
        )  # fmt: skip
    return out


PRINCIPAL_HEADER = [
    "range_major_m", "range_semi_major_m", "range_minor_m", "major_trend_plunge",
    "semi_major_trend_plunge", "minor_trend_plunge", "zonal_axes", "azimuth_deg", "plunge_deg",
    "rotation_deg", "dip_deg", "dip_azimuth_deg", "pitch_deg",
]  # fmt: skip
