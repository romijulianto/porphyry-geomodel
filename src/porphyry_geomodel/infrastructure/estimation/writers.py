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
    ResourceParams,
    ResourceResult,
    ValidationResult,
)
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.density import DENSITY_DOMAINS
from porphyry_geomodel.domain.estimation_domains import HALO_PROX, MAIN_DOMAINS
from porphyry_geomodel.domain.resource import ResourceRow
from porphyry_geomodel.infrastructure.estimation import charts, eda_charts
from porphyry_geomodel.infrastructure.estimation.pit_shell_writer import (
    pit_shell_section,
    write_pit_shells,
)
from porphyry_geomodel.infrastructure.formatting import significant as _sig

STOCK = "POR_HYP"  # the stock estimation domain quoted next to the all-domain headline

DISCLAIMER = (
    "**Synthetic and fictional.** The Bukit Hijau deposit does not exist: every drillhole, assay "
    "and coordinate comes from a seeded generator. This report is illustrative only. It is not a "
    "Mineral Resource estimate under the JORC Code (2012) or the KCMI Code (2017), no Competent "
    "Person has signed it, and the Indicated and Inferred labels follow the illustrative rules "
    "listed below (drilling, variogram range and kriging efficiency), not the reporting-code "
    "tests."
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
                    "support": t.support,
                    "resource_class": t.resource_class,
                    "truth_mean": t.truth_mean,
                    "metrics": {k: asdict(m) for k, m in t.metrics.items()},
                }
                for t in v.truth
            ],
            "cross_validation": [
                {"domain": c.domain, "element": c.element, "slope": c.slope, **asdict(c.metrics)}
                for c in v.cross_validation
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
            f"main domain ({', '.join(MAIN_DOMAINS)}) and element. The thin oxide and leached "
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
                "## 2. Error against the true field at block support (validation only)",
                "",
                "The generator's 10 m true grade is read for every estimated sub-block (largest "
                "offset between sub-block centre and truth cell centre: "
                f"{v.truth_offset_max_m:.2f} m) and averaged over the sub-blocks of each parent "
                "cell and domain, the volume that inherits one estimate; each estimate is "
                "compared with that average (like-for-like support, ADR-0009).",
                "",
                "| Domain | Element | n | OK RMSE | NN RMSE | IDW RMSE | OK bias | NN bias | IDW bias | OK r | OK < NN |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|:--:|",
            ]
            for t in (t for t in v.truth if t.resource_class == "all"):
                o, n, i = t.metrics["ok"], t.metrics["nn"], t.metrics["idw"]
                lines.append(
                    f"| {t.domain} | {t.element.upper()} ({UNITS[t.element]}) | {o.n} | {o.rmse:.4f} | "
                    f"{n.rmse:.4f} | {i.rmse:.4f} | {o.bias:+.4f} | {n.bias:+.4f} | {i.bias:+.4f} | "
                    f"{_f(o.correlation, 2)} | {'yes' if o.rmse < n.rmse else 'no'} |"
                )
        classes = [t for t in v.truth if t.resource_class != "all"]
        if classes:
            lines += [
                "",
                "### 2.1 By class (spec 004 AC69)",
                "",
                "Does a class that grades higher hold better material, or a worse estimate? The "
                "same comparison over the blocks of each class.",
                "",
                "| Scope | Class | Element | n | True mean | OK bias | OK bias (relative) | OK RMSE | OK r |",
                "|---|---|---|---:|---:|---:|---:|---:|---:|",
            ]
            for t in classes:
                o = t.metrics["ok"]
                lines.append(
                    f"| {t.domain} | {t.resource_class} | {t.element.upper()} ({UNITS[t.element]}) "
                    f"| {o.n} | {t.truth_mean:.4f} | {o.bias:+.4f} | {_rel(o.bias, t.truth_mean)} | "
                    f"{o.rmse:.4f} | {_f(o.correlation, 2)} |"
                )
        if v.cross_validation:
            lines += [
                "",
                "## 3. Leave-one-hole-out cross-validation",
                "",
                "Each hole is removed in turn and its composites are re-estimated by ordinary "
                "kriging (point support, same model and search) from the other holes of the "
                "domain. Slope: regression of the composite grade on its estimate (1 = no "
                "conditional bias).",
                "",
                "| Domain | Element | n | Mean error | RMSE | r | Slope |",
                "|---|---|---:|---:|---:|---:|---:|",
            ]
            for c in v.cross_validation:
                m = c.metrics
                lines.append(
                    f"| {c.domain} | {c.element.upper()} ({UNITS[c.element]}) | {m.n} | "
                    f"{m.bias:+.4f} | {m.rmse:.4f} | {_f(m.correlation, 2)} | {_f(c.slope, 2)} |"
                )
        if est.plan is not None:
            pl = est.plan
            lines += [
                "",
                f"Estimation support: parent cells {'x'.join(f'{v:g}' for v in pl.parent_size)} m "
                f"(discretisation {'x'.join(map(str, pl.discretisation))}, {pl.min_samples} to "
                f"{pl.max_samples} composites, `kna_report.md`); sub-blocks inherit the estimate "
                "of their parent cell and domain.",
            ]
        if est.boundary is not None:
            lines += ["", f"Contact {est.boundary.kind} boundary: {est.boundary.reason}."]
        lines += [
            "",
            "## 4. Search and kriging parameters",
            "",
            "| Domain | Element | Search radii major / semi-major / vertical (m) | Negative estimates set to 0 |",
            "|---|---|---|---:|",
        ]
        for (dom, element), s in sorted(est.searches.items()):
            lines.append(
                f"| {dom} | {element.upper()} | {s.radii[0]:.0f} / {s.radii[1]:.0f} / {s.radii[2]:.0f} "
                f"(N{s.azimuth_deg % 360:.0f}) | {est.n_negative.get((dom, element), 0)} |"
            )
        lines += [
            "",
            "## 5. Figures",
            "",
            "Swath plots show informed blocks only (Inferred or better), the nearest-neighbour "
            "(polygonal, declustered) reference and the composite counts per slice as bars.",
            "",
        ]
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
        model_validation_json: Path | None = None,
    ) -> None:
        """Write below ``directory``; optional validation summary and OFR deposit file.

        ``model_validation_json`` (written by ``pgm model``) supplies the stock geometry metrics
        quoted next to the estimate quality (spec 004 AC74).
        """
        self._dir = directory
        self._validation = validation_json
        self._ofr = ofr_file
        self._docs = docs_dir
        self._model_validation = model_validation_json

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
        with (self._dir / "resource_statement.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(
                ["met_domain", "class", "tonnes", "cu_pct", "au_gpt", "cueq_pct", "nsr_usd_t",
                 "cu_kt", "au_koz"]
            )  # fmt: skip
            for st in resource.statement:
                w.writerow(
                    [st.met_domain, st.resource_class, f"{st.tonnes:.0f}", _f(st.cu_pct, 4),
                     _f(st.au_gpt, 4), _f(st.cueq_pct, 4), _f(st.nsr_usd_t, 2),
                     f"{st.cu_kt:.3f}", f"{st.au_koz:.3f}"]
                )  # fmt: skip
        if resource.shells is not None:
            write_pit_shells(self._dir, resource.shells)
        charts.plot_grade_tonnage(resource, self._dir / "grade_tonnage_curve.png")
        if resource.nsr_curve is not None:
            c = resource.nsr_curve
            with (self._dir / "grade_tonnage_nsr.csv").open(
                "w", newline="", encoding="utf-8"
            ) as fh:
                w = csv.writer(fh, lineterminator="\n")
                w.writerow(
                    ["nsr_cutoff_usd_t", "tonnes", "cu_pct", "au_gpt", "cueq_pct", "nsr_usd_t"]
                )
                for row in zip(c.cutoffs, c.tonnes, c.cu, c.au, c.cueq, c.nsr, strict=True):
                    w.writerow(
                        [f"{row[0]:.2f}", f"{row[1]:.0f}", *(_f(float(v), 4) for v in row[2:])]
                    )
            charts.plot_nsr_grade_tonnage(resource, self._dir / "grade_tonnage_nsr.png")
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
            *self._statement_section(res),
            "## 2. Unconstrained sensitivity by Cu cut-off (Indicated + Inferred, all domains)",
            "",
            "Every classified block, without the pit shell or the NSR cut-off: a sensitivity, not "
            "the statement.",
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
            "### By domain, class and Cu cut-off (unconstrained)",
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
            "- Grades: local ordinary kriging of Cu (%) and Au (g/t) from 4 m composites (top-cut "
            "where the log-probability plot shows an outlier population), per estimation domain, "
            "once per parent cell (size from the kriging neighbourhood analysis, `kna_report.md`); "
            "sub-blocks inherit the parent estimate of their domain, so the volume at contacts is "
            "resolved at sub-block size. The POR / HALO boundary is hard or soft as the contact "
            "analysis decides (`contact_report.md`); the barren dyke is waste and is not estimated.",
            "- Tonnage: block volume x in-situ dry bulk density. An estimation domain with enough "
            "core measurements (Archimedes, wax-coated where porous; curated density table) takes "
            "their mean; any other domain keeps the assumed density: leached cap "
            f"{p.density.weathered['LCH']}, oxide {p.density.weathered['OXD']}, supergene "
            f"{p.density.weathered['SUP']} t/m3; hypogene by lithology: andesite "
            f"{p.density.hypogene['AND']}, volcaniclastics {p.density.hypogene['VCL']}, porphyry "
            f"{p.density.hypogene['POR']}, dyke {p.density.hypogene['DYK']} t/m3. The table "
            "below says which applies.",
            f"- Classes (ADR-0030): **Indicated** where at least {rules.indicated_min_holes} holes "
            "inform the block, the nearest composite lies inside the first-structure Cu variogram "
            "ellipsoid of its domain (a single-structure model takes "
            f"{rules.single_structure_fraction:.2f} of its ranges; reduced distance at most "
            f"{rules.indicated_max_range_ratio:g}), the Cu kriging efficiency is at least "
            f"{rules.indicated_min_efficiency:g} and the Cu slope of regression at least "
            f"{rules.indicated_min_slope:g}; **Inferred** where at least {rules.inferred_min_holes} "
            f"holes inform it and the nearest composite lies within {rules.inferred_max_nearest_m:g} m "
            "(3D), a limit Indicated blocks meet as well; otherwise unclassified and not reported. "
            "The thresholds come from the variograms "
            "and the kriging neighbourhood analysis (half the kriging efficiency of a well-informed "
            "block, the slope of regression at typical positions between the holes, one nominal "
            "drill spacing), not from the known truth; the truth only measures the bias of each "
            "class afterwards (section 5). **Measured** is not assigned: the drilling (about 90 m "
            "pads) does not support it. The classes are then smoothed by a majority filter over "
            "three parent cells per bench, so they form contiguous volumes instead of isolated "
            "blocks.",
            f"- CuEq % = Cu % + Au g/t x (Au price per g x Au recovery) / (Cu price per % x Cu recovery) "
            f"with Cu US${p.prices.cu_usd_per_t:,.0f}/t, Au US${p.prices.au_usd_per_oz:,.0f}/oz, recoveries "
            f"{p.prices.cu_recovery:.0%} (Cu) and {p.prices.au_recovery:.0%} (Au). Assumed round numbers, "
            "not market quotes.",
            "- Contained Au in koz uses 31.1035 g/oz.",
            "- RPEEE: the statement in section 1 is the classified material inside an illustrative "
            "ultimate pit shell (maximum-value closure, ADR-0010) above the marginal NSR cut-off. "
            "The shell is a test of reasonable prospects, not a mine plan: no schedule, no "
            "discounting, no dilution or mining recovery.",
            "",
            "## 4. Classification and waste",
            "",
            "| Class | Tonnes (Mt) |",
            "|---|---:|",
        ]
        lines += [f"| {k} | {_sig(v / 1e6)} |" for k, v in res.classification.items() if v > 0]
        lines += [f"| Dyke waste (not estimated) | {_sig(res.waste_tonnes / 1e6)} |", ""]
        lines += _density_section(p)
        if self._validation is not None and self._validation.exists():
            geometry = None
            if self._model_validation is not None and self._model_validation.exists():
                audit = json.loads(self._model_validation.read_text(encoding="utf-8"))
                geometry = audit.get("audit")
            lines += self._quality_section(
                json.loads(self._validation.read_text(encoding="utf-8")), geometry
            )
        lines += [
            "## 6. Grade-tonnage curves and comparison with USGS porphyry deposits",
            "",
            "On the statement basis (classified blocks inside the pit shell, by NSR, with the "
            "recovery of each block; `grade_tonnage_nsr.csv`); the dashed line is the statement "
            "cut-off:",
            "",
            "![Grade-tonnage curve by NSR](grade_tonnage_nsr.png)",
            "",
            "By Cu cut-off, every classified block without the shell (the sensitivity of section "
            "2):",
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
    def _statement_section(res: ResourceResult) -> list[str]:
        econ = res.params.pit
        constrained = res.shells is not None and bool(res.shells.order)
        shell = "illustrative pit shell"
        if constrained:
            shell += ", constrained by the permit and the land status,"
        lines = [f"## 1. Statement: inside the {shell} above the NSR cut-off", ""]
        if (res.pit is None or not res.statement) and res.shells is not None:
            return [
                *lines,
                "The shell holds no reportable material: every ore column is forbidden by a "
                "constraint or needs one that is (section 1.3).",
                "",
                *pit_shell_section(res.shells),
            ]
        if res.pit is None or not res.statement:
            return [*lines, "No pit shell was computed (no solver wired).", ""]
        pit = res.pit
        lines += [
            "| Metallurgical domain | Class | Tonnes (Mt) | Cu (%) | Au (g/t) | CuEq (%) | NSR (US$/t) | Cu (kt) | Au (koz) |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for r in res.statement:
            lines.append(
                f"| {r.met_domain} | {r.resource_class} | {_sig(r.tonnes / 1e6, 2)} | "
                f"{_f(r.cu_pct, 2)} | {_f(r.au_gpt, 2)} | {_f(r.cueq_pct, 2)} | "
                f"{_sig(r.nsr_usd_t, 2)} | {_sig(r.cu_kt, 2)} | {_sig(r.au_koz, 2)} |"
            )
        if res.metallurgy and res.params.sequential is not None:
            sr = res.params.sequential.recovery
            rec = (
                "per block from sequential copper (section 1.1): residual (primary sulphide) "
                f"copper {sr.primary_cu:.0%}, cyanide-soluble (secondary sulphide) copper "
                f"{sr.secondary_cu:.0%}, acid-soluble copper {sr.soluble_cu:.0%}; gold "
                f"{sr.primary_au:.0%} in primary and {sr.secondary_au:.0%} in secondary sulphide "
                f"blocks; a block with CuAS/CuT of {sr.soluble_limit:g} or more is oxide copper "
                "with no route"
            )
        else:
            rec = "by weathering zone: " + "; ".join(
                f"{name} Cu {r.cu:.0%}, Au {r.au:.0%}" for name, r in econ.recoveries.items()
            )
        lines += [
            "",
            "Rounded to two significant figures (tonnes, NSR, metal) and two decimals (grades): "
            "the precision of an illustrative estimate on synthetic data supports no more. "
            "Unrounded values: `resource_statement.csv`.",
            "",
            f"{'Constrained pit' if constrained else 'Pit'} shell: "
            f"{_sig(pit.total_tonnes / 1e6, 2)} Mt in-ground inside the shell, of which "
            f"{_sig(pit.ore_tonnes / 1e6, 2)} Mt is reported (strip ratio "
            f"{_sig(pit.strip_ratio, 2)}); {pit.n_cells} cells of "
            f"{'x'.join(f'{v:g}' for v in pit.cell_size_m)} m; undiscounted value "
            f"US${_sig(pit.value_usd / 1e6, 2)} M (illustrative).",
            "",
            "**Illustrative economics (assumed round numbers, not a study):** "
            f"Cu US${econ.cu_usd_per_t:,.0f}/t, Au US${econ.au_usd_per_oz:,.0f}/oz, payable "
            f"{econ.payable:.0%} after treatment, refining and freight; mining "
            f"US${econ.mining_usd_per_t:g}/t, processing US${econ.processing_usd_per_t:g}/t, "
            f"G&A US${econ.ga_usd_per_t:g}/t; overall slope {econ.slope_deg:g} degrees. "
            f"Flotation recoveries (illustrative, not test work) {rec}. NSR cut-off "
            f"US${econ.cutoff_nsr:g}/t (processing + G&A). Oxide copper and the leached cap get "
            "no flotation recovery, so they carry no NSR and are not reported (a heap-leach route "
            "would need its own test work). Unclassified material is treated as waste by the "
            "shell.",
            "",
            *_metallurgy_section(res),
            *_depth_section(res),
            *(pit_shell_section(res.shells) if res.shells is not None else []),
        ]
        return lines

    @staticmethod
    def _quality_section(
        v: dict[str, object], geometry: dict[str, float] | None = None
    ) -> list[str]:
        """All-domain errors, the stock beside them, the stock geometry and the IDW comparison."""
        lines = ["## 5. Estimate quality (validation against the true synthetic field)", ""]
        lines += ["Errors at block support (parent cells), `validation_report.md`.", ""]
        scopes = {"ALL": "All domains", STOCK: f"Stock ({STOCK})"}
        rows = list(v["truth"])  # type: ignore[call-overload]
        truth = [
            t for t in rows if t["domain"] in scopes and t.get("resource_class", "all") == "all"
        ]
        classes = [
            t for t in rows if t["domain"] in scopes and t.get("resource_class", "all") != "all"
        ]
        truth.sort(key=lambda t: (list(scopes).index(t["domain"]), t["element"]))
        if truth:
            lines += [
                "| Scope | Element | OK RMSE | NN RMSE | IDW RMSE | OK bias | NN bias | OK r |",
                "|---|---|---:|---:|---:|---:|---:|---:|",
            ]
            for t in truth:
                o, n, i = t["metrics"]["ok"], t["metrics"]["nn"], t["metrics"]["idw"]
                lines.append(
                    f"| {scopes[t['domain']]} | {t['element'].upper()} ({UNITS[t['element']]}) | "
                    f"{o['rmse']:.4f} | {n['rmse']:.4f} | {i['rmse']:.4f} | {o['bias']:+.4f} | "
                    f"{n['bias']:+.4f} | {_f(o['correlation'], 2)} |"
                )
        if geometry and "POR_f1" in geometry:
            lines += [
                "",
                "Stock geometry, modelled against true stock (`model_validation.json`, synthetic "
                f"data only): precision {geometry['POR_precision']:.2f}, recall "
                f"{geometry['POR_recall']:.2f}, F1 {geometry['POR_f1']:.2f}, IoU "
                f"{geometry['POR_iou']:.2f}. A stock larger than the true one (precision below "
                "recall) dilutes the stock estimate and lowers its r.",
            ]
        headline = [t for t in truth if t["domain"] == "ALL" and t["element"] == "cu"]
        if headline:
            lines += ["", _idw_sentence(headline[0]["metrics"])]
        lines += _class_quality(classes, scopes)
        lines += ["", "Details: `validation_report.md`.", ""]
        return lines


def _rel(bias: float, truth_mean: float) -> str:
    return f"{100.0 * bias / truth_mean:+.0f} %" if truth_mean and truth_mean > 0 else "n/a"


def _class_quality(classes: list[dict], scopes: dict[str, str]) -> list[str]:  # type: ignore[type-arg]
    """Cu estimate against the true field per class: better material or a worse estimate?"""
    cu = [t for t in classes if t["element"] == "cu"]
    if not cu:
        return []
    lines = [
        "",
        "By class (Cu, the classified blocks of each class, synthetic data only):",
        "",
        "| Scope | Class | Element | True mean | OK bias | OK bias (relative) | OK r |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for t in cu:
        o = t["metrics"]["ok"]
        lines.append(
            f"| {scopes[t['domain']]} | {t['resource_class']} | CU (%) | {t['truth_mean']:.3f} "
            f"| {o['bias']:+.4f} | {_rel(o['bias'], t['truth_mean'])} | {_f(o['correlation'], 2)} |"
        )
    rel = {
        (t["domain"], t["resource_class"]): t["metrics"]["ok"]["bias"] / t["truth_mean"]
        for t in cu
        if t["truth_mean"] and t["truth_mean"] > 0
    }
    names = {"ALL": "all domains", STOCK: f"the stock ({STOCK})"}
    biased = []
    for dom in scopes:
        ind, inf = rel.get((dom, "Indicated")), rel.get((dom, "Inferred"))
        if ind is not None and inf is not None and inf > ind + 0.05:
            biased.append(
                f"in {names.get(dom, dom)} the Inferred blocks are overestimated by "
                f"{100 * inf:+.0f} % against the true field, the Indicated by {100 * ind:+.0f} %"
            )
    if biased:
        text = "; ".join(biased)
        lines += [
            "",
            text[0].upper() + text[1:] + ": where Inferred grades above Indicated, the "
            "difference is largely estimation bias in sparsely drilled ground, not better "
            "material.",
        ]
    return lines


IDW_TIE = 0.03  # IDW within 3 % of the OK RMSE counts as a match


def _idw_sentence(metrics: dict[str, dict[str, float]]) -> str:
    """Say plainly how IDW compares with OK, and why OK is kept (spec 004 AC74)."""
    ok, idw = metrics["ok"]["rmse"], metrics["idw"]["rmse"]
    why = (
        "OK is kept because it also gives what IDW cannot: a kriging variance, the slope of "
        "regression and the kriging efficiency per block, which drive the classification, and "
        "weights that account for the clustering and redundancy of the composites."
    )
    change = 100.0 * (idw - ok) / ok if ok > 0 else 0.0
    if abs(change) <= 100.0 * IDW_TIE:
        return (
            f"IDW matches OK on the Cu error against the true field over all domains (RMSE "
            f"{idw:.4f} against {ok:.4f}, {change:+.1f} %). {why}"
        )
    if change > 0:
        return (
            f"The OK error is {change:.1f} % lower than IDW over all domains (RMSE {ok:.4f} "
            f"against {idw:.4f}). {why}"
        )
    return (
        f"IDW beats OK on the Cu error against the true field over all domains (RMSE {idw:.4f} "
        f"against {ok:.4f}, {change:+.1f} %). {why}"
    )


def _metallurgy_section(res: ResourceResult) -> list[str]:
    """Where the copper species of each domain come from (spec 004 AC72)."""
    if not res.metallurgy:
        return []
    lines = [
        "### 1.1 Metallurgical classes from sequential copper",
        "",
        "Sequential copper (CuT, acid-soluble CuAS, cyanide-soluble CuCN) splits the copper of "
        "a block into oxide, secondary-sulphide and residual primary-sulphide copper. A block is "
        "oxide copper when half or more is acid-soluble, secondary sulphide when cyanide-soluble "
        "copper exceeds the residual, primary sulphide otherwise. Its copper recovery weights "
        "each species by its flotation recovery. Tonnage-weighted means over the classified "
        "blocks of each domain:",
        "",
        "| Domain | Source of the ratios | Samples | Blocks (interpolated) | CuAS/CuT | CuCN/CuT "
        "| Cu recovery | Au recovery |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for m in res.metallurgy:
        lines.append(
            f"| {m.domain} | {m.source} | {m.n_samples} | {m.n_blocks:,} ({m.n_interpolated:,}) "
            f"| {_f(m.f_as, 2)} | {_f(m.f_cn, 2)} | {m.cu_recovery:.0%} | {m.au_recovery:.0%} |"
        )
    lines += [
        "",
        "Sequential copper was run only on oxide and supergene samples with measurable copper; "
        "the hypogene is assumed primary sulphide, which no assay confirms. The recoveries are "
        "illustrative round numbers, not metallurgical test results.",
        "",
    ]
    return lines


def _depth_section(res: ResourceResult) -> list[str]:
    """Statement by class and elevation band, and why the classes grade as they do (AC69)."""
    if not res.depth_bands:
        return []
    limit = res.below_data_limit_m
    lines = [
        "### 1.2 Statement by elevation band and class",
        "",
        (
            f"No block is estimated more than {limit:g} m below the deepest composite of its "
            "domain within the search reach horizontally (half the nominal 90 m drill spacing; "
            "the block model attribute `below_data_m`). Ordinary kriging would otherwise carry "
            "the bottom-of-hole grade downward."
            if limit is not None
            else "No limit below the drilling is applied (`max_below_data_m: null`)."
        ),
        "",
        *_support_note(res),
        "| Elevation band | Class | Tonnes (Mt) | Cu (%) | Au (g/t) | NSR (US$/t) "
        "| Mean distance below data (m) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in res.depth_bands:
        lines.append(
            f"| {r.band} | {r.resource_class} | {_sig(r.tonnes / 1e6, 2)} | {_f(r.cu_pct, 2)} "
            f"| {_f(r.au_gpt, 2)} | {_sig(r.nsr_usd_t, 2)} | {_f(r.below_data_m, 1)} |"
        )
    lines += ["", *_class_explanation(res), ""]
    return lines


def _support_note(res: ResourceResult) -> list[str]:
    """The intercept-support rule of the classification (ADR-0026), when it applies."""
    limit, domains = res.params.support_max_distance_m, res.params.support_domains
    if limit is None or not domains:
        return []
    return [
        f"Blocks of {', '.join(domains)} with no composite of their own domain within {limit:g} m "
        "(3D, half the nominal drill spacing) keep their grade but carry no class: there the "
        "modelled outline runs beyond the drilled intercepts, and the block would take the "
        "domain grade into ground the drilling has not shown to belong to it (ADR-0026).",
        "",
    ]


def _class_explanation(res: ResourceResult) -> list[str]:
    """Say why Inferred grades above Indicated, when it does."""
    prof = {p.resource_class: p for p in res.class_profiles}
    ind, inf = prof.get("Indicated"), prof.get("Inferred")
    if ind is None or inf is None:
        return []
    head = (
        f"Indicated: {_sig(ind.tonnes / 1e6, 2)} Mt at {_f(ind.cu_pct, 2)} % Cu, "
        f"{ind.stock_share:.0%} of it in the porphyry stock, mean RL {ind.mean_rl:.0f} m, "
        f"{_f(ind.hole_distance_m, 0)} m mean distance to the holes, nearest composite "
        f"{_f(ind.nearest_m, 0)} m, Cu kriging efficiency {_f(ind.kriging_efficiency, 2)}. "
        f"Inferred: {_sig(inf.tonnes / 1e6, 2)} Mt at {_f(inf.cu_pct, 2)} % Cu, "
        f"{inf.stock_share:.0%} in the stock, mean RL {inf.mean_rl:.0f} m, "
        f"{_f(inf.hole_distance_m, 0)} m to the holes, nearest composite {_f(inf.nearest_m, 0)} m, "
        f"Cu kriging efficiency {_f(inf.kriging_efficiency, 2)}, "
        f"{_f(inf.below_data_m, 1)} m below the data on average."
    )
    if inf.cu_pct <= ind.cu_pct:
        return [head + " Inferred does not grade above Indicated."]
    why = []
    if inf.stock_share > ind.stock_share:
        why.append(
            "Inferred holds a larger share of stock material, which carries the high grade, "
            "while Indicated includes the well-drilled but lower-grade halo near the stock"
        )
    ke_gap = inf.kriging_efficiency < ind.kriging_efficiency - 0.2  # False when either is nan
    if ke_gap and inf.nearest_m <= ind.nearest_m + 15.0:
        why.append(
            "the Inferred blocks lie about as close to the composites as the Indicated ones "
            f"(nearest composite {_f(inf.nearest_m, 0)} m against {_f(ind.nearest_m, 0)} m) but "
            f"carry a lower kriging efficiency ({_f(inf.kriging_efficiency, 2)} against "
            f"{_f(ind.kriging_efficiency, 2)}): the short first structure and the nugget of the "
            "domain they lie in leave their grade less certain at the same distance (ADR-0030)"
        )
    if inf.mean_rl < ind.mean_rl and inf.below_data_m > ind.below_data_m + 1.0:
        why.append(
            "Inferred lies deeper, where the drilling is sparser: its grade is the grade of the "
            f"deepest stock intersections, carried up to {res.below_data_limit_m:g} m below them "
            "and sideways, where the modelled stock outline is least constrained"
            if res.below_data_limit_m is not None
            else "Inferred lies deeper, where the grade is carried below the deepest holes"
        )
    if not why:
        why.append("the difference is within the spread expected from sparser drilling")
    return [
        head
        + " **Inferred grades above Indicated** because "
        + "; and ".join(why)
        + ". It is a lower-confidence tonnage, not a better one: its grade is the least certain "
        "number in the table and needs infill drilling before it can be relied on. Section 5 "
        "compares each class with the true synthetic field."
    ]


def _density_section(p: ResourceParams) -> list[str]:
    """Measured or assumed density per estimation domain (the tonnage of section 1)."""
    measured = {m.domain: m for m in p.density.measured}
    lines = [
        "### Density by estimation domain",
        "",
        "| Domain | Measurements | Mean (t/m3) | Used |",
        "|---|---:|---:|---|",
    ]
    for name in DENSITY_DOMAINS:
        m = measured.get(name)
        n = m.n if m is not None else 0
        mean = _f(m.mean, 2) if m is not None and m.n else "n/a"
        lines.append(f"| {name} | {n} | {mean} | {p.density.source(name)} |")
    lines += [
        "",
        f"{HALO_PROX} takes the density of HALO_HYP: density is a property of the rock, and the "
        "proximal halo is a grade sub-domain of the same rock.",
    ]
    assumed = [n for n in DENSITY_DOMAINS if p.density.source(n) == "assumed"]
    if not p.density.measured:
        lines += ["", "No curated density table was found: every domain uses the assumed density."]
    elif assumed:
        lines += [
            "",
            f"Fewer than {p.density.min_measurements} measurements in {', '.join(assumed)}: "
            "these domains use the assumed density above.",
        ]
    return [*lines, ""]
