"""Writes the curated dataset, the curation log and a report (``CurationStore``)."""

import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from porphyry_geomodel.application.results import ValidationReport
from porphyry_geomodel.domain.assay_store import PRIORITY_RULE
from porphyry_geomodel.domain.curation import CurationResult
from porphyry_geomodel.domain.drillhole import Assay
from porphyry_geomodel.domain.store_curation import summarise_changes

EXAMPLES_PER_RULE = 3


def _num(value: float | None, digits: int) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def _pct(value: float) -> str:
    return "n/a" if value != value else f"{value:+.1f} %"


def _reassay_section(result: CurationResult) -> list[str]:
    """The best-value rule and what the accepted re-assays change in the extract."""
    if not result.database.results:
        return []
    by_type: dict[str, int] = defaultdict(int)
    for r in result.database.results:
        by_type[r.result_type.value] += 1
    lines = [
        "",
        "## Assay store and re-assays",
        "",
        "The extract keeps every analysis (`result.csv`) and chooses the value each sample and",
        "element contributes (`best_value.csv`) by this rule; `assay.csv` is the flat view of it.",
        "",
        *[f"- {rule}" for rule in PRIORITY_RULE],
        "",
        "| Result type | Results |",
        "|---|---:|",
        *[f"| {t} | {n} |" for t, n in sorted(by_type.items())],
        "",
    ]
    changes = result.reassay_changes
    if not changes:
        return [*lines, "No re-assay supplies a value of this extract.", ""]
    s = summarise_changes(changes)
    reasons: dict[str, set[str]] = defaultdict(set)
    for c in changes:
        reasons[c.reason].add(c.sample_id)
    lines += [
        f"{s['samples']} samples take a value from an accepted re-assay ({s['values']} values): "
        f"{len(reasons['failed_batch'])} of a failed batch (held out of the extract under the "
        f"default quarantine policy if there were no re-assay) and "
        f"{len(reasons['blank_adjacent'])} next to a contaminated blank. Change against the "
        "original as reported, where there was one (`reassay_effect.csv`):",
        "",
        "| Element | Values | Mean change | Median change | Largest absolute change |",
        "|---|---:|---:|---:|---:|",
        *[
            f"| {e.upper()} | {s[f'{e}_n']} | {_pct(float(s[f'{e}_mean_pct']))} | "
            f"{_pct(float(s[f'{e}_median_pct']))} | {float(s[f'{e}_max_abs_pct']):.1f} % |"
            for e in ("cu", "au")
        ],
        "",
        f"Cu metal (length x grade) of those samples: {float(s['cu_metal_original_pct_m']):.1f} "
        f"% m as reported, {float(s['cu_metal_reassay_pct_m']):.1f} % m after the re-assay.",
        "",
    ]
    return lines


class CsvCurationStore:
    """The frozen extract (curated tables and ``extract_manifest.json``), the query register, the
    curation log and a report.

    The layout is the raw one, so the CSV repository can read it. Curated tables add what the
    treatments need: value flags (a below-detection value set to half the detection limit can no
    longer be told apart from a measured one), ``qc_status`` (failed batch or blank neighbour),
    ``survey_confidence`` and the ``source`` of each survey station. Collars keep the surveyed fix
    (SRGI2013 / UTM 50S, ellipsoidal height, the undulation used) next to the derived mine-grid
    position; stations keep the reading in its own north reference next to the mine-grid azimuth.
    """

    def __init__(self, data_dir: Path, report_dir: Path) -> None:
        """``data_dir`` receives the extract, ``report_dir`` the register, log and report."""
        self._data = data_dir
        self._report = report_dir

    def save(self, result: CurationResult, residual: ValidationReport) -> None:
        """Write every file (LF endings, fixed decimals, deterministic order)."""
        self._data.mkdir(parents=True, exist_ok=True)
        self._report.mkdir(parents=True, exist_ok=True)
        db = result.database
        self._write(
            "collar.csv",
            [
                "hole_id",
                "x_mine",
                "y_mine",
                "z_rl",
                "max_depth",
                "hole_type",
                "drilled_on",
                "precollar_m",
                "plan_azimuth",
                "plan_dip",
                "survey_confidence",
                "survey_method",
                "easting",
                "northing",
                "ellipsoidal_height_m",
                "geoid_n_m",
                "epoch",
                "accuracy_m",
                "accuracy_v_m",
            ],
            [
                [
                    c.hole_id,
                    _num(c.x, 2),
                    _num(c.y, 2),
                    _num(c.z, 2),
                    _num(c.max_depth, 2),
                    c.hole_type,
                    c.drilled_on.isoformat() if c.drilled_on else "",
                    _num(c.precollar_m, 2),
                    _num(c.plan_azimuth, 1),
                    _num(c.plan_dip, 1),
                    c.survey_confidence,
                    c.survey_method,
                    _num(c.easting, 3),
                    _num(c.northing, 3),
                    _num(c.ellipsoidal_height_m, 3),
                    _num(c.geoid_undulation_m, 3),
                    _num(c.survey_epoch, 4),
                    _num(c.accuracy_m, 3),
                    _num(c.accuracy_v_m, 3),
                ]
                for c in db.collars
            ],
        )
        self._write(
            "survey.csv",
            [
                "hole_id",
                "depth",
                "azimuth",
                "dip",
                "source",
                "instrument",
                "north_ref_raw",
                "azimuth_raw",
                "survey_date",
                "declination_applied",
                "mag_field_nt",
                "mag_dip_deg",
            ],
            [
                [
                    s.hole_id,
                    _num(s.depth, 2),
                    _num(s.azimuth, 2),
                    _num(s.dip, 2),
                    s.source,
                    s.instrument,
                    s.north_ref_raw,
                    _num(s.azimuth_raw, 2),
                    s.survey_date.isoformat() if s.survey_date else "",
                    _num(s.declination_applied, 3),
                    _num(s.mag_field_nt, 0),
                    _num(s.mag_dip_deg, 2),
                ]
                for s in db.surveys
            ],
        )
        self._write(
            "assay.csv",
            [
                "sample_id",
                "hole_id",
                "from_m",
                "to_m",
                "cu_pct",
                "au_ppm",
                "batch_id",
                "cu_flag",
                "au_flag",
                "lab_method",
                "certificate_no",
                "received_on",
                "reported_on",
                "sample_status",
                "qc_status",
                "cu_result_id",
                "au_result_id",
                "cu_source",
                "au_source",
            ],
            [self._assay_row(a) for a in db.assays],
        )
        if db.results:
            self._write_store(result)
        self._write(
            "lithology.csv",
            ["hole_id", "from_m", "to_m", "lith_code", "weathering"],
            [
                [x.hole_id, _num(x.from_m, 2), _num(x.to_m, 2), x.lith_code, x.weathering]
                for x in db.lithologies
            ],
        )
        self._write(
            "alteration.csv",
            ["hole_id", "from_m", "to_m", "alt_code"],
            [[x.hole_id, _num(x.from_m, 2), _num(x.to_m, 2), x.alt_code] for x in db.alterations],
        )
        self._write(
            "recovery.csv",
            ["hole_id", "from_m", "to_m", "recovery_pct", "rqd_pct"],
            [
                [
                    x.hole_id,
                    _num(x.from_m, 2),
                    _num(x.to_m, 2),
                    _num(x.recovery_pct, 2),
                    _num(x.rqd_pct, 2),
                ]
                for x in db.core_runs
            ],
        )
        self._write(
            "density.csv",
            ["hole_id", "from_m", "to_m", "density_t_m3", "method"],
            [
                [x.hole_id, _num(x.from_m, 2), _num(x.to_m, 2), _num(x.density_t_m3, 2), x.method]
                for x in db.densities
            ],
        )
        self._write(
            "seqcu.csv",
            ["sample_id", "cu_t_pct", "cu_as_pct", "cu_cn_pct"],
            [
                [x.sample_id, _num(x.cu_t_pct, 4), _num(x.cu_as_pct, 4), _num(x.cu_cn_pct, 4)]
                for x in db.sequential_cu
            ],
        )
        self._write(
            "multielement.csv",
            ["sample_id", "mo_ppm", "s_pct"],
            [[x.sample_id, _num(x.mo_ppm, 1), _num(x.s_pct, 3)] for x in db.multi_element],
        )
        self._write(
            "qc.csv",
            [
                "sample_id",
                "batch_id",
                "qc_type",
                "duplicate_type",
                "crm_id",
                "parent_sample_id",
                "preceding_sample_id",
                "cu_pct",
                "au_ppm",
            ],
            [
                [
                    q.sample_id,
                    q.batch_id,
                    q.qc_type.value,
                    q.duplicate_type or "",
                    q.crm_id or "",
                    q.parent_sample_id or "",
                    q.preceding_sample_id or "",
                    _num(q.cu_pct, 4),
                    _num(q.au_ppm, 4),
                ]
                for q in db.qc_samples
            ],
        )
        self._write(
            "crm.csv",
            ["crm_id", "cu_cert", "cu_sd", "au_cert", "au_sd"],
            [[c.crm_id, c.cu_cert, c.cu_sd, c.au_cert, c.au_sd] for c in db.crms],
        )
        self._write_manifest(result)
        self._write(
            "curation_log.csv",
            ["rule", "table", "hole_id", "key", "detail"],
            [[a.rule, a.table, a.hole_id, a.key, a.detail] for a in result.actions],
            directory=self._report,
        )
        self._write(
            "queries.csv",
            [
                "query_id",
                "raised_on",
                "rule",
                "table",
                "hole_id",
                "key",
                "description",
                "owner",
                "status",
                "treatment_in_extract",
            ],
            [
                [
                    q.query_id,
                    q.raised_on.isoformat() if q.raised_on else "",
                    q.rule,
                    q.table,
                    q.hole_id,
                    q.key,
                    q.description,
                    q.owner,
                    q.status.value,
                    q.treatment,
                ]
                for q in result.queries
            ],
            directory=self._report,
        )
        self._write(
            "excluded_holes.csv",
            ["hole_id", "reason"],
            [[e.hole_id, e.reason] for e in result.excluded],
            directory=self._report,
        )
        (self._report / "curation_report.md").write_text(
            self._markdown(result, residual), encoding="utf-8", newline="\n"
        )

    def _write_manifest(self, result: CurationResult) -> None:
        """Freeze the extract: name, version, date, a hash per table and one for the whole."""
        files = sorted(p for p in self._data.glob("*.csv"))
        hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
        digest = hashlib.sha256(
            "".join(f"{k}:{v}\n" for k, v in hashes.items()).encode()
        ).hexdigest()
        db = result.database
        manifest = {
            "extract": f"{result.extract.label}-{digest[:8]}",
            "version": result.extract.version,
            "extract_date": result.extract.extract_date.isoformat()
            if result.extract.extract_date
            else None,
            "sha256": digest,
            "tables": hashes,
            "n_holes": len(db.collars),
            "n_assays": len(db.assays),
            "n_low_confidence_holes": len(result.low_confidence_holes),
            "queries_by_status": dict(sorted(result.queries_by_status().items())),
            "note": "frozen modelling extract: read-only; a new cut is a new version",
        }
        (self._data / "extract_manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
        )

    @staticmethod
    def _assay_row(a: Assay) -> list[str]:
        return [
            a.sample_id,
            a.hole_id,
            _num(a.from_m, 2),
            _num(a.to_m, 2),
            _num(a.cu_pct, 5),
            _num(a.au_ppm, 5),
            a.batch_id,
            a.cu_flag.value,
            a.au_flag.value,
            a.lab_method,
            a.certificate_no,
            a.received_on.isoformat() if a.received_on else "",
            a.reported_on.isoformat() if a.reported_on else "",
            a.sample_status,
            a.qc_status,
            a.cu_result_id,
            a.au_result_id,
            a.cu_source,
            a.au_source,
        ]

    def _write_store(self, result: CurationResult) -> None:
        """The curated sample, dispatch and result tables, the best values and the re-assay effect.

        ``result.csv`` keeps the value as a number with its explicit ``value_flag``; the best-value
        table says which result supplies each sample and element, and by which rule.
        """
        db = result.database
        self._write(
            "sample.csv",
            ["sample_id", "hole_id", "from_m", "to_m", "sample_status"],
            [
                [x.sample_id, x.hole_id, _num(x.from_m, 2), _num(x.to_m, 2), x.sample_status]
                for x in db.samples
            ],
        )
        self._write(
            "dispatch.csv",
            ["sample_id", "batch_id", "laboratory", "lab_method", "dispatched_on"],
            [
                [
                    d.sample_id,
                    d.batch_id,
                    d.laboratory,
                    d.lab_method,
                    d.dispatched_on.isoformat() if d.dispatched_on else "",
                ]
                for d in db.dispatches
            ],
        )
        self._write(
            "result.csv",
            [
                "result_id",
                "sample_id",
                "element",
                "value",
                "value_flag",
                "unit",
                "detection_limit",
                "method",
                "batch_id",
                "certificate_no",
                "result_type",
                "received_on",
                "reported_on",
                "qc_status",
            ],
            [
                [
                    r.result_id,
                    r.sample_id,
                    r.element,
                    _num(r.value, 5),
                    r.flag.value,
                    r.unit,
                    f"{r.detection_limit:g}",
                    r.method,
                    r.batch_id,
                    r.certificate_no,
                    r.result_type.value,
                    r.received_on.isoformat() if r.received_on else "",
                    r.reported_on.isoformat() if r.reported_on else "",
                    r.qc_status,
                ]
                for r in db.results
            ],
        )
        self._write(
            "best_value.csv",
            ["sample_id", "element", "value", "value_flag", "result_id", "result_type", "rule"],
            [
                [
                    b.sample_id,
                    b.element,
                    _num(b.value, 5),
                    b.flag.value,
                    b.result_id,
                    b.result_type.value,
                    b.rule,
                ]
                for b in result.best_values
            ],
        )
        self._write(
            "reassay_effect.csv",
            [
                "sample_id",
                "hole_id",
                "from_m",
                "to_m",
                "element",
                "original_batch",
                "reason",
                "original_value",
                "reassay_value",
                "change",
                "change_pct",
                "reassay_batch",
            ],
            [
                [
                    c.sample_id,
                    c.hole_id,
                    _num(c.from_m, 2),
                    _num(c.to_m, 2),
                    c.element,
                    c.batch_id,
                    c.reason,
                    _num(c.original, 5),
                    _num(c.reassay, 5),
                    _num(c.change, 5),
                    _num(c.change_pct, 2),
                    c.reassay_batch_id,
                ]
                for c in result.reassay_changes
            ],
            directory=self._report,
        )

    def _write(
        self,
        name: str,
        header: list[str],
        rows: list[list[object]] | list[list[str]],
        directory: Path | None = None,
    ) -> None:
        with ((directory or self._data) / name).open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(header)
            w.writerows(rows)

    @staticmethod
    def _markdown(result: CurationResult, residual: ValidationReport) -> str:
        n_out = len(result.excluded)
        lines = [
            "# Database curation report",
            "",
            "Synthetic, fictional data (Bukit Hijau). Every change below is a rule applied to a",
            "record and logged in `curation_log.csv`; nothing is changed silently.",
            "",
            f"- Holes in the raw database: {result.n_holes_in}",
            f"- Holes excluded from modelling: {n_out}",
            f"- Holes in the curated database: {len(result.database.collars)}",
            f"- Errors left after curation (re-validated): {residual.error_count}",
            f"- Frozen extract: {result.extract.label} (version {result.extract.version})",
            f"- Holes using a planned orientation (survey confidence LOW): "
            f"{len(result.low_confidence_holes)}",
            f"- Queries raised: {len(result.queries)} "
            f"({', '.join(f'{n} {s}' for s, n in sorted(result.queries_by_status().items())) or 'none'})",
            "",
            "Curation never changes the length of a sampled interval and never interpolates a",
            "value: an interval that cannot be used as reported is held out, and every treatment is",
            "a query with an owner (`queries.csv`).",
            "",
            "## Actions by rule",
            "",
            "| Rule | Count |",
            "|---|---:|",
            *[f"| {r} | {n} |" for r, n in sorted(result.counts_by_rule().items())],
            "",
            "## Queries by owner",
            "",
            "| Owner | Queries |",
            "|---|---:|",
            *[f"| {o} | {n} |" for o, n in sorted(result.queries_by_owner().items())],
            "",
            "## Excluded holes",
            "",
        ]
        if result.excluded:
            lines += ["| Hole | Reason |", "|---|---|"]
            lines += [f"| {e.hole_id} | {e.reason} |" for e in result.excluded]
        else:
            lines.append("None.")
        lines += _reassay_section(result)
        lines += ["", "## Warnings retained after curation", ""]
        counts = residual.counts_by_type()
        if counts:
            lines += ["| Defect type | Count |", "|---|---:|"]
            lines += [
                f"| {t.value} | {n} |" for t, n in sorted(counts.items(), key=lambda k: k[0].value)
            ]
        else:
            lines.append("None.")
        by_rule = defaultdict(list)
        for a in result.actions:
            by_rule[a.rule].append(a)
        lines += ["", "## Examples", ""]
        for rule, items in sorted(by_rule.items()):
            lines.append(f"### {rule}")
            lines += [f"- `{a.hole_id}` {a.key}: {a.detail}" for a in items[:EXAMPLES_PER_RULE]]
            lines.append("")
        return "\n".join(lines)
