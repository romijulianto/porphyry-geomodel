"""File writers of the exploratory analysis, validation and resource report."""

import csv
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from porphyry_geomodel.application.estimation_models import (
    ELEMENTS,
    UNITS,
    EdaResult,
    EstimationResult,
    ResourceResult,
    ValidationResult,
)
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.estimation_domains import MAIN_DOMAINS
from porphyry_geomodel.domain.resource import ResourceRow
from porphyry_geomodel.infrastructure.estimation import charts, eda_charts
from porphyry_geomodel.infrastructure.formatting import significant as _sig

DISCLAIMER = (
    "**Synthetic and fictional.** The Bukit Hijau deposit does not exist: every drillhole, assay "
    "and coordinate comes from a seeded generator. This report is illustrative only. It is not a "
    "Mineral Resource estimate under the JORC Code (2012) or the KCMI Code (2017), no Competent "
    "Person has signed it, and the Indicated and Inferred labels follow the simple drill-spacing "
    "rules listed below, not the reporting-code tests."
)


def _w(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _f(v: float, nd: int = 3) -> str:
    return "n/a" if v != v else f"{v:.{nd}f}"


class FileEdaWriter:
    """``domain_statistics.csv``, ``top_cut.csv``, ``eda_report.md`` and the EDA figures."""

    def __init__(self, directory: Path) -> None:
        """Write below ``directory`` (``outputs/estimation``)."""
        self._dir = directory

    def write(self, eda: EdaResult) -> None:
        """Persist tables and charts."""
        header = [
            "domain", "element", "n", "n_holes", "cap", "raw_mean", "capped_mean", "capped_std",
            "capped_cv", "capped_max", "declustered_mean", "naive_mean", "cell_size_m",
        ]  # fmt: skip
        rows = []
        for name, d in eda.domains.items():
            for e in ELEMENTS:
                c, k = d.capped[e], d.decluster[e]
                cap = d.cap[e]
                rows.append(
                    [name, e, d.n, d.n_holes, "" if cap is None else f"{cap:.4f}",
                     f"{d.raw[e].mean:.4f}", f"{c.mean:.4f}", f"{c.std:.4f}", f"{c.cv:.3f}",
                     f"{c.maximum:.4f}", f"{k.declustered_mean:.4f}", f"{k.naive_mean:.4f}",
                     f"{k.cell_size_m:g}"]
                )  # fmt: skip
        self._dir.mkdir(parents=True, exist_ok=True)
        with (self._dir / "domain_statistics.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(header)
            w.writerows(rows)
        self._top_cut_csv(eda)
        _w(self._dir / "eda_report.md", self._markdown(eda))
        charts.plot_declustering(eda, self._dir / "declustering.png")
        for name, d in eda.domains.items():
            eda_charts.plot_top_cut(
                d, eda.samples[name], self._dir / "top_cut" / f"top_cut_{name}.png"
            )
        eda_charts.plot_composite_lengths(
            {n: s.lengths for n, s in eda.samples.items()}, eda.composite_length_m,
            self._dir / "composite_lengths.png",
        )  # fmt: skip

    def _top_cut_csv(self, eda: EdaResult) -> None:
        with (self._dir / "top_cut.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(
                ["domain", "element", "n", "cv_raw", "top_decile_metal", "top_percentile_metal",
                 "log_probability_departure", "cap", "samples_cut", "metal_removed_pct",
                 "cv_capped", "reason"]
            )  # fmt: skip
            for name, d in eda.domains.items():
                for e in ELEMENTS:
                    t = d.top_cut[e]
                    w.writerow(
                        [name, e, t.n, f"{t.cv_raw:.3f}", f"{t.deciles.top_decile_share:.4f}",
                         f"{t.deciles.top_percentile_share:.4f}", "yes" if t.departure else "no",
                         "" if t.cap is None else f"{t.cap:.4f}", t.samples_cut,
                         f"{100 * t.metal_removed:.3f}", f"{t.cv_capped:.3f}", t.reason]
                    )  # fmt: skip

    @staticmethod
    def _markdown(eda: EdaResult) -> str:
        r = eda.top_cut_rules
        lines = [
            "# Estimation domains and composite statistics (synthetic, fictional deposit)",
            "",
            f"{eda.waste_composites} composites in the barren dyke (WASTE) are excluded: the dyke "
            "is a hard boundary and is not estimated. Statistics are length-weighted.",
            "",
            "## 1. Composite lengths (AC26)",
            "",
            f"Nominal length {eda.composite_length_m:g} m: two whole 2 m samples (no sample is "
            "split), at most half the 10 m bench and block height (every bench holds two or "
            "more composites, so the block discretisation in z is informed), and the lag of the "
            "downhole variogram, whose first lags fix the nugget (ADR-0008). Composites shorter "
            f"than {eda.min_length_m:g} m (half the nominal length: slivers between two "
            "contacts) are excluded from estimation; the others carry their length as a weight "
            "in every statistic and in declustering. Distribution: `composite_lengths.png`.",
            "",
            "| Domain | Composites used | Excluded (short) | Min (m) | Median (m) | Max (m) | "
            "Below nominal |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for name, d in eda.domains.items():
            lens = eda.samples[name].lengths
            short = int((lens < eda.composite_length_m - 1e-6).sum())
            lines.append(
                f"| {name} | {d.n} | {d.n_short_excluded} | {lens.min():.1f} | "
                f"{np.median(lens):.1f} | {lens.max():.1f} | {short} |"
            )
        lines += [
            "",
            "## 2. Top-cut per domain and element (AC25)",
            "",
            "The top-cut is chosen from the log-probability plot (a line fitted to the "
            f"P{100 * r.main_lower:g}-P{100 * r.main_upper:g} main population; a cap only where "
            f"the upper tail rises more than {r.departure_log:g} log units above it), the decile "
            f"analysis (cap if the top percentile holds more than {100 * r.percentile_top:g} % of "
            f"the metal, or the top decile more than {100 * r.decile_top:g} % with a top "
            f"percentile above {r.percentile_ratio:g} times the 98-99th) and the cutting curve "
            "(`top_cut/top_cut_<domain>.png`). It is not a fixed percentile.",
            "",
            "| Domain | Element | CV | Top decile metal | Top percentile metal | Tail departure | "
            "Cap | Samples cut | Metal removed |",
            "|---|---|---:|---:|---:|:--:|---:|---:|---:|",
        ]
        for name, d in eda.domains.items():
            for e in ELEMENTS:
                t = d.top_cut[e]
                lines.append(
                    f"| {name} | {e.upper()} ({UNITS[e]}) | {t.cv_raw:.2f} | "
                    f"{100 * t.deciles.top_decile_share:.1f} % | "
                    f"{100 * t.deciles.top_percentile_share:.1f} % | "
                    f"{'yes' if t.departure else 'no'} | "
                    f"{'none' if t.cap is None else f'{t.cap:.3f}'} | {t.samples_cut} | "
                    f"{100 * t.metal_removed:.2f} % |"
                )
        lines += [
            "",
            "## 3. Domain statistics",
            "",
            "| Domain | Composites | Holes | Cu mean | Cu declustered | Cu CV | Au mean | "
            "Au declustered | Au CV | Cell m | Cu-Au r |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for name, d in eda.domains.items():
            cu, au = d.capped["cu"], d.capped["au"]
            lines.append(
                f"| {name} | {d.n} | {d.n_holes} | {cu.mean:.3f} | "
                f"{d.decluster['cu'].declustered_mean:.3f} | {cu.cv:.2f} | {au.mean:.3f} | "
                f"{d.decluster['au'].declustered_mean:.3f} | {au.cv:.2f} | "
                f"{d.decluster['cu'].cell_size_m:g} | {d.correlation:.2f} |"
            )
        lines += [
            "",
            "Declustering: cell declustering with the origin averaged over shifted grids; the cell "
            "size is the one with the minimum declustered mean (figure `declustering.png`).",
            "",
        ]
        return "\n".join(lines)


class FileValidationWriter:
    """``validation.json``, ``validation_report.md`` and the validation figures."""

    def __init__(self, directory: Path, min_swath_count: int = 5) -> None:
        """Write below ``directory`` (``outputs/estimation``)."""
        self._dir = directory
        self._min = min_swath_count

    def write(
        self,
        validation: ValidationResult,
        eda: EdaResult,
        blocks: BlockModel,
        estimation: EstimationResult,
    ) -> None:
        """Persist the validation of the estimate."""
        v = validation
        fig_dir = self._dir / "swaths"
        for (dom, element, _), _prof in v.swaths.items():
            profiles = {a: v.swaths[(dom, element, a)] for a in ("x", "y", "z")}
            charts.plot_swaths(
                profiles, f"{dom} {element.upper()}", element,
                fig_dir / f"swath_{dom.lower()}_{element}.png", self._min,
            )  # fmt: skip
        if v.truth_values:
            charts.plot_truth_scatter(estimation, v.truth_values, self._dir / "truth_scatter.png")
        charts.plot_visual_check(
            blocks, eda, estimation, self._dir / "visual_check_section.png",
            self._dir / "visual_check_plan.png",
        )  # fmt: skip
        summary = {
            "mean_checks": [asdict(m) for m in v.mean_checks],
            "truth": [
                {
                    "domain": t.domain,
                    "element": t.element,
                    "metrics": {k: asdict(m) for k, m in t.metrics.items()},
                }
                for t in v.truth
            ],
            "ok_beats_nn": v.ok_beats_nn,
            "truth_offset_max_m": v.truth_offset_max_m,
            "negative_estimates": {f"{d}:{e}": n for (d, e), n in estimation.n_negative.items()},
        }
        _w(self._dir / "validation.json", json.dumps(summary, indent=2, default=float) + "\n")
        _w(self._dir / "validation_report.md", self._markdown(v, estimation))

    def _markdown(self, v: ValidationResult, est: EstimationResult) -> str:
        lines = [
            "# Estimate validation (synthetic, fictional deposit)",
            "",
            "## 1. Global mean check (AC9, ADR-0007)",
            "",
            "**Gate.** The kriged (OK) mean of the estimated blocks is compared with the "
            "nearest-neighbour (polygonal) declustered mean of the same blocks, within 5 % per "
            "main domain (POR_HYP, HALO_HYP, SUPERGENE) and element. The thin oxide and leached "
            "sheets are reported but not gated. The true mean is read from the synthetic field "
            "and shown to judge the references; it is not part of the gate.",
            "",
            "| Domain | Element | Blocks | OK mean | NN mean | OK vs NN | Gate (<= 5 %) | "
            "True mean | Informed blocks | OK vs NN (informed) |",
            "|---|---|---:|---:|---:|---:|:--:|---:|---:|---:|",
        ]
        for m in v.mean_checks:
            u = UNITS[m.element]
            verdict = ("yes" if m.passed else "NO") if m.gated else "n/a (not gated)"
            lines.append(
                f"| {m.domain} | {m.element.upper()} ({u}) | {m.n_blocks} | {m.ok_mean:.3f} | "
                f"{m.nn_mean:.3f} | {100 * m.ok_vs_nn:+.1f} % | {verdict} | "
                f"{_f(m.truth_mean)} | {m.n_informed} | {100 * m.informed_ok_vs_nn:+.1f} % |"
            )
        lines += [
            "",
            "### Secondary diagnostic: cell-declustered composite mean",
            "",
            "Cell declustering (16 origin offsets, cell size 20-200 m chosen by the minimum "
            "declustered mean) is not resolving the clustering of these thin, trend-dominated "
            "shells: where the table says no interior minimum, the declustered mean fell "
            "monotonically with cell size and the rule picked the largest candidate. It is "
            "therefore a diagnostic, not the gate. Differences are for the blocks classified "
            "Inferred or better.",
            "",
            "| Domain | Element | Naive composite mean | Cell-declustered mean | Cell size (m) | "
            "Interior minimum | OK (informed) | OK vs declustered |",
            "|---|---|---:|---:|---:|:--:|---:|---:|",
        ]
        for m in v.mean_checks:
            lines.append(
                f"| {m.domain} | {m.element.upper()} ({UNITS[m.element]}) | {m.naive_mean:.3f} | "
                f"{m.declustered_mean:.3f} | {m.cell_size_m:g} | "
                f"{'yes' if m.interior_minimum else 'no (largest cell chosen)'} | "
                f"{_f(m.informed_ok_mean)} | {100 * m.informed_relative_difference:+.1f} % |"
            )
        if v.truth:
            lines += [
                "",
                "## 2. Error against the true field at block centres (validation only)",
                "",
                "The true grade is read at the block centroid (point support) from the generator's "
                "grid (largest offset between block centre and truth cell centre: "
                f"{v.truth_offset_max_m:.2f} m). Part of every RMSE is the change of support "
                "(block average against point value) and is shared by all methods.",
                "",
                "| Domain | Element | n | OK RMSE | NN RMSE | IDW RMSE | OK bias | NN bias | IDW bias | OK r | OK < NN |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|:--:|",
            ]
            for t in v.truth:
                o, n, i = t.metrics["ok"], t.metrics["nn"], t.metrics["idw"]
                lines.append(
                    f"| {t.domain} | {t.element.upper()} ({UNITS[t.element]}) | {o.n} | {o.rmse:.4f} | "
                    f"{n.rmse:.4f} | {i.rmse:.4f} | {o.bias:+.4f} | {n.bias:+.4f} | {i.bias:+.4f} | "
                    f"{_f(o.correlation, 2)} | {'yes' if o.rmse < n.rmse else 'no'} |"
                )
        lines += [
            "",
            "## 3. Search and kriging parameters",
            "",
            "| Domain | Element | Search radii major / semi-major / vertical (m) | Negative estimates set to 0 |",
            "|---|---|---|---:|",
        ]
        for (dom, element), s in sorted(est.searches.items()):
            lines.append(
                f"| {dom} | {element.upper()} | {s.radii[0]:.0f} / {s.radii[1]:.0f} / {s.radii[2]:.0f} "
                f"(N{s.azimuth_deg % 360:.0f}) | {est.n_negative.get((dom, element), 0)} |"
            )
        lines += ["", "## 4. Figures", ""]
        for dom in ("all", *[d.lower() for d in MAIN_DOMAINS]):
            for e in ELEMENTS:
                if any(k[0].lower() == dom and k[1] == e for k in v.swaths):
                    lines.append(f"- `swaths/swath_{dom}_{e}.png`")
        lines += ["- `truth_scatter.png`, `visual_check_section.png`, `visual_check_plan.png`", ""]
        return "\n".join(lines)


def _row_md(r: ResourceRow) -> str:
    return (
        f"| {r.domain} | {r.resource_class} | {r.cutoff_cu_pct:g} | {_sig(r.tonnes / 1e6)} | "
        f"{_f(r.cu_pct, 2)} | {_f(r.au_gpt, 2)} | {_f(r.cueq_pct, 2)} | {_sig(r.cu_kt)} | "
        f"{_sig(r.au_koz)} |"
    )


class FileResourceWriter:
    """``resource_report.md``, ``resource_table.csv``, ``grade_tonnage.csv`` and the charts."""

    def __init__(
        self,
        directory: Path,
        validation_json: Path | None = None,
        ofr_file: Path | None = None,
        docs_dir: Path | None = None,
    ) -> None:
        """Write below ``directory``; optional validation summary and OFR deposit file."""
        self._dir = directory
        self._validation = validation_json
        self._ofr = ofr_file
        self._docs = docs_dir

    def write(self, resource: ResourceResult) -> None:
        """Persist the resource report."""
        self._dir.mkdir(parents=True, exist_ok=True)
        with (self._dir / "resource_table.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(
                [
                    "domain",
                    "class",
                    "cutoff_cu_pct",
                    "tonnes",
                    "cu_pct",
                    "au_gpt",
                    "cueq_pct",
                    "cu_kt",
                    "au_koz",
                ]
            )
            for r in resource.rows:
                w.writerow(
                    [
                        r.domain,
                        r.resource_class,
                        r.cutoff_cu_pct,
                        f"{r.tonnes:.0f}",
                        _f(r.cu_pct, 4),
                        _f(r.au_gpt, 4),
                        _f(r.cueq_pct, 4),
                        f"{r.cu_kt:.3f}",
                        f"{r.au_koz:.3f}",
                    ]
                )
        with (self._dir / "grade_tonnage.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["cutoff_cu_pct", "tonnes", "cu_pct", "au_gpt"])
            for c, t, cu, au in zip(
                resource.curve_cutoffs,
                resource.curve_tonnes,
                resource.curve_cu,
                resource.curve_au,
                strict=True,
            ):
                w.writerow([f"{c:.2f}", f"{t:.0f}", _f(float(cu), 4), _f(float(au), 4)])
        charts.plot_grade_tonnage(resource, self._dir / "grade_tonnage_curve.png")
        ofr_note = self._ofr_chart(resource)
        _w(self._dir / "resource_report.md", self._markdown(resource, ofr_note))

    def _ofr_chart(self, resource: ResourceResult) -> str:
        from porphyry_geomodel.infrastructure.estimation.reference_deposits import read_reference

        if self._ofr is None or not self._ofr.exists():
            return (
                "The USGS OFR 2008-1155 file is not present (`data/external/PorCuTX2008.txt`): run "
                "`pgm external` and then `pgm report` again to draw the comparison."
            )
        t, cu, se_asia = read_reference(self._ofr)
        synth = []
        for c in resource.params.cutoffs_cu_pct:
            sel = [
                r
                for r in resource.rows
                if r.domain == "All"
                and r.resource_class == "Indicated+Inferred"
                and r.cutoff_cu_pct == c
            ]
            if sel and sel[0].tonnes > 0:
                synth.append((c, sel[0].cu_pct, sel[0].tonnes))
        out = self._dir / "grade_tonnage_vs_ofr.png"
        charts.plot_ofr_comparison(t, cu, se_asia, synth, out)
        return f"{len(t)} deposits with both tonnage and Cu grade are plotted (`grade_tonnage_vs_ofr.png`)."

    def _markdown(self, res: ResourceResult, ofr_note: str) -> str:
        p = res.params
        rules = p.rules
        lines = [
            "# Illustrative resource report: Bukit Hijau (synthetic, fictional)",
            "",
            f"> {DISCLAIMER}",
            "",
            "## 1. Headline (Indicated + Inferred, all domains)",
            "",
            "| Cu cut-off (%) | Tonnes (Mt) | Cu (%) | Au (g/t) | CuEq (%) | Contained Cu (kt) | Contained Au (koz) |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for c in p.cutoffs_cu_pct:
            r = next(
                (
                    x
                    for x in res.rows
                    if x.domain == "All"
                    and x.resource_class == "Indicated+Inferred"
                    and x.cutoff_cu_pct == c
                ),
                None,
            )
            if r is not None:
                lines.append(
                    f"| {c:g} | {_sig(r.tonnes / 1e6)} | {_f(r.cu_pct, 2)} | {_f(r.au_gpt, 2)} | "
                    f"{_f(r.cueq_pct, 2)} | {_sig(r.cu_kt)} | {_sig(r.au_koz)} |"
                )
        lines += [
            "",
            "Rounded for reading: tonnes and contained metal to three significant figures, grades to "
            "two decimals (`resource_table.csv` keeps the unrounded values). The precision of the "
            "inputs does not support more.",
            "",
            "## 2. By domain, class and Cu cut-off",
            "",
            "| Domain | Class | Cu cut-off (%) | Tonnes (Mt) | Cu (%) | Au (g/t) | CuEq (%) | Cu (kt) | Au (koz) |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        lines += [
            _row_md(r)
            for r in res.rows
            if r.tonnes > 0 and (r.resource_class != "All classes" or r.domain == "All")
        ]
        lines += [
            "",
            "## 3. Method and assumptions",
            "",
            "- Grades: local ordinary kriging of Cu (%) and Au (g/t) from 4 m capped composites, per "
            "estimation domain with hard boundaries; the barren dyke is waste and is not estimated.",
            f"- Tonnage: block volume x in-situ density: leached cap {p.density.weathered['LCH']}, oxide "
            f"{p.density.weathered['OXD']}, supergene {p.density.weathered['SUP']} t/m3; hypogene by "
            f"lithology: andesite {p.density.hypogene['AND']}, volcaniclastics {p.density.hypogene['VCL']}, "
            f"porphyry {p.density.hypogene['POR']} t/m3 (assumed, not measured).",
            f"- Classes: **Indicated** if at least {rules.indicated_min_holes} holes lie within "
            f"{rules.indicated_max_distance_m:g} m on average (mean distance from the block to the nearest "
            f"sample of each of its three nearest holes) and the Cu slope of regression is at least "
            f"{rules.indicated_min_slope:g}; **Inferred** if at least {rules.inferred_min_holes} holes lie "
            f"within {rules.inferred_max_distance_m:g} m; otherwise unclassified and not reported. "
            "**Measured** is not assigned: the drilling (about 90 m pads) does not support it.",
            f"- CuEq % = Cu % + Au g/t x (Au price per g x Au recovery) / (Cu price per % x Cu recovery) "
            f"with Cu US${p.prices.cu_usd_per_t:,.0f}/t, Au US${p.prices.au_usd_per_oz:,.0f}/oz, recoveries "
            f"{p.prices.cu_recovery:.0%} (Cu) and {p.prices.au_recovery:.0%} (Au). Assumed round numbers, "
            "not market quotes.",
            "- Contained Au in koz uses 31.1035 g/oz.",
            "- Reasonable prospects for eventual economic extraction (RPEEE): the illustrative "
            "resource is **not** constrained by a pit shell or any other RPEEE test. Pit "
            "optimisation is deferred (TD-001).",
            "",
            "## 4. Classification and waste",
            "",
            "| Class | Tonnes (Mt) |",
            "|---|---:|",
        ]
        lines += [f"| {k} | {_sig(v / 1e6)} |" for k, v in res.classification.items() if v > 0]
        lines += [f"| Dyke waste (not estimated) | {_sig(res.waste_tonnes / 1e6)} |", ""]
        if self._validation is not None and self._validation.exists():
            lines += self._quality_section(json.loads(self._validation.read_text(encoding="utf-8")))
        lines += [
            "## 6. Grade-tonnage curve and comparison with USGS porphyry deposits",
            "",
            "![Grade-tonnage curve](grade_tonnage_curve.png)",
            "",
            ofr_note,
            "",
            "![Tonnage versus grade](grade_tonnage_vs_ofr.png)",
            "",
            "The USGS points are real public data (Singer, Berger and Moring, OFR 2008-1155); the "
            "synthetic deposit is placed among them only to show that its tonnage-grade combination "
            "is plausible for a porphyry system, not to claim any similarity with a real deposit.",
            "",
        ]
        return "\n".join(lines)

    @staticmethod
    def _quality_section(v: dict[str, object]) -> list[str]:
        lines = ["## 5. Estimate quality (validation against the true synthetic field)", ""]
        truth = [t for t in v["truth"] if t["domain"] == "ALL"]  # type: ignore[attr-defined,union-attr]
        if truth:
            lines += [
                "| Element | OK RMSE | NN RMSE | OK bias | NN bias |",
                "|---|---:|---:|---:|---:|",
            ]
            for t in truth:
                o, n = t["metrics"]["ok"], t["metrics"]["nn"]
                lines.append(
                    f"| {t['element'].upper()} | {o['rmse']:.4f} | {n['rmse']:.4f} | {o['bias']:+.4f} | {n['bias']:+.4f} |"
                )
        lines += ["", "Details: `validation_report.md`.", ""]
        return lines
