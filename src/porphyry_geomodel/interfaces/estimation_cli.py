"""Phase 3 ``pgm`` sub-commands: estimate and report."""

import shutil
import time
from pathlib import Path
from typing import Annotated

import typer

from porphyry_geomodel.domain.variogram_axes import principal_structures
from porphyry_geomodel.interfaces import estimation_container as ec
from porphyry_geomodel.interfaces.settings import Settings

ConfigOption = Annotated[
    Path, typer.Option("--config", "-c", help="YAML configuration file.", exists=True)
]
DEFAULT_CONFIG = Path("configs/default.yaml")
#: Figures copied to ``docs/figures`` (``est_`` prefix): after ``estimate``, then after ``report``.
CURATED_ESTIMATE = (
    "variograms/variogram_POR_HYP_cu.png",
    "kna.png",
    "contact_profile.png",
    "halo_profile.png",
    "swaths/swath_all_cu.png",
    "visual_check_section.png",
    "truth_scatter.png",
)
CURATED_REPORT = ("grade_tonnage_nsr.png", "grade_tonnage_curve.png", "grade_tonnage_vs_ofr.png")


def _curate(settings: Settings, names: tuple[str, ...]) -> None:
    docs = settings.estimation.docs_dir
    if not docs:
        return
    target = Path(docs)
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        src = ec.estimation_dir(settings) / name
        if src.exists():
            shutil.copy2(src, target / f"est_{Path(name).name}")


def estimate(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Domains, variography, local kriging (OK, NN, IDW), validation and block model grades."""
    s = Settings.from_yaml(config)
    started = time.perf_counter()
    store = ec.build_grade_store(s)
    blocks = store.load()
    domains = ec.build_domain_analysis(s)
    eda = domains.execute()
    halo_use_case = ec.build_halo_definition(s)
    if halo_use_case is not None:
        halo = halo_use_case.execute(blocks, eda)
        typer.echo(f"  proximal halo: {halo.reason}")
        for part, t in halo.trends:
            typer.echo(
                f"    {part}: {t.n} composites, mean {t.mean:.4f}, CV {t.cv:.2f}, trend "
                f"{t.slope_per_100m:+.4f} per 100 m, first/last bin {t.end_ratio:.1f}"
            )
        blocks = halo.apply(blocks)
        if halo.distance_m > 0:
            eda = domains.execute(halo.proximal_at)
    typer.echo(
        "estimate: domains "
        + ", ".join(f"{n} {d.n}" for n, d in eda.domains.items())
        + f" composites; {eda.waste_composites} dyke composites excluded"
    )
    fitting = ec.build_variogram_fit(s)
    fits = fitting.execute(eda)
    orientation = ec.build_orientation_test(s, fitting)
    if orientation is not None:
        fits, test = orientation.execute(eda, fits)
        for row in test.rows:
            weak = f"; no clear minimum: {', '.join(row.weak)}" if row.weak else ""
            flat = (
                f"; angle undetermined (flat fan): {', '.join(row.undetermined)}"
                if row.undetermined
                else ""
            )
            typer.echo(f"  orientation {row.domain}: {row.chosen} ({row.reason}){weak}{flat}")
    for (domain, element), f in sorted(fits.items()):
        m = f.model
        ranges = "; ".join("/".join(f"{r:.0f}" for r in p.ranges) for p in principal_structures(m))
        tag = f" (model of {f.borrowed_from})" if f.borrowed_from else ""
        typer.echo(
            f"  variogram {domain} {element}: nugget {m.nugget:.4g}, sill {m.total_sill:.4g}, "
            f"ranges major/semi-major/minor {ranges} m{tag}"
        )
    split = "HALO_PROX" in eda.samples
    contacts = [r for a in ec.build_contact_analyses(s, split) if (r := a.execute(eda)) is not None]
    for contact in contacts:
        c = contact.choice
        typer.echo(f"  contact {' / '.join(contact.params.pair)}: {c.kind} boundary ({c.reason})")
    kna = ec.build_neighbourhood_analysis(s)
    plan = kna.execute(blocks, eda, fits).plan if kna is not None else None
    if plan is not None:
        typer.echo(
            f"  neighbourhood: parent {'x'.join(f'{v:g}' for v in plan.parent_size)} m, "
            f"discretisation {'x'.join(map(str, plan.discretisation))}, "
            f"{plan.min_samples}-{plan.max_samples} composites"
        )
    outcome = ec.build_estimator(s).execute(blocks, eda, fits, plan, contacts)
    est = outcome.result
    typer.echo(
        f"  kriged {int(est.estimated('cu').sum())} blocks ({time.perf_counter() - started:.0f} s)"
    )
    if est.below_data_limit_m is not None:
        typer.echo(
            f"  {est.n_beyond_limit} sub-blocks more than {est.below_data_limit_m:g} m below the "
            "deepest composite of their domain are left unestimated"
        )
    if est.support_limit_m is not None:
        typer.echo(
            f"  {est.n_unsupported} estimated sub-blocks with no composite of their own domain "
            f"within {est.support_limit_m:g} m are left unclassified (ADR-0026)"
        )
    validation = ec.build_validation(s).execute(outcome.blocks, eda, est)
    for m in validation.mean_checks:
        gate = ("pass" if m.passed else "FAIL") if m.gated else "not gated"
        typer.echo(
            f"  mean check {m.domain} {m.element}: OK {m.ok_mean:.3f} vs NN {m.nn_mean:.3f} "
            f"({100 * m.ok_vs_nn:+.1f} %, {gate}); true {m.truth_mean:.3f}; cell-declustered "
            f"{m.declustered_mean:.3f} (cell {m.cell_size_m:g} m)"
        )
    if any(m.gated and not m.passed for m in validation.mean_checks):
        typer.echo("  warning: a main domain misses the 5 % mean gate against the NN mean")
    for t in validation.truth:
        if t.domain in ("ALL", "POR_HYP") and t.resource_class == "all":  # AC74: stock too
            scope = "" if t.domain == "ALL" else " (stock)"
            typer.echo(
                f"  vs truth{scope} {t.element}: RMSE OK {t.metrics['ok'].rmse:.4f}, NN "
                f"{t.metrics['nn'].rmse:.4f}, IDW {t.metrics['idw'].rmse:.4f}; bias OK "
                f"{t.metrics['ok'].bias:+.4f}, NN {t.metrics['nn'].bias:+.4f}; r OK "
                f"{t.metrics['ok'].correlation:.2f}"
            )
    for t in validation.truth:
        if t.resource_class != "all" and t.element == "cu":  # spec 004 AC69
            ok = t.metrics["ok"]
            rel = 100.0 * ok.bias / t.truth_mean if t.truth_mean > 0 else float("nan")
            typer.echo(
                f"  vs truth {t.domain} {t.resource_class} cu: true mean {t.truth_mean:.3f}, "
                f"OK bias {ok.bias:+.4f} ({rel:+.0f} %), r {ok.correlation:.2f}"
            )
    d = blocks.definition
    notes: dict[str, object] = {"sub_block_size_m": [d.dx, d.dy, d.dz]}
    if plan is not None:
        notes["parent_block_size_m"] = list(plan.parent_size)
        notes["estimation_support"] = (
            "grades estimated per parent cell and domain at parent support; sub-blocks inherit"
        )
    store.save(outcome.blocks, notes)
    _curate(s, CURATED_ESTIMATE)
    typer.echo(f"estimate: done in {time.perf_counter() - started:.0f} s -> {ec.estimation_dir(s)}")
    if validation.truth and not all(validation.ok_beats_nn.values()):
        typer.echo("  warning: kriging RMSE is not below nearest-neighbour RMSE")


def report(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Illustrative resource report: tonnes, grades and metal by domain, class and cut-off."""
    s = Settings.from_yaml(config)
    started = time.perf_counter()
    result = ec.build_resource_report(s).execute()
    for row in result.rows:
        if row.domain == "All" and row.resource_class == "Indicated+Inferred":
            typer.echo(
                f"report: cut-off {row.cutoff_cu_pct:g} % Cu: {row.tonnes / 1e6:.1f} Mt at "
                f"{row.cu_pct:.2f} % Cu, {row.au_gpt:.2f} g/t Au; {row.cu_kt:.0f} kt Cu, "
                f"{row.au_koz:.0f} koz Au"
            )
    for st in result.statement:
        if st.met_domain == "All":
            typer.echo(
                f"report: statement {st.resource_class}: {st.tonnes / 1e6:.1f} Mt at "
                f"{st.cu_pct:.2f} % Cu, {st.au_gpt:.2f} g/t Au, NSR US${st.nsr_usd_t:.1f}/t"
            )
    _curate(s, CURATED_REPORT)
    typer.echo(
        f"report: {ec.estimation_dir(s) / 'resource_report.md'} "
        f"({time.perf_counter() - started:.1f} s)"
    )


def register(app: typer.Typer) -> None:
    """Attach the Phase 3 commands to the main application."""
    app.command()(estimate)
    app.command()(report)


def run_chain(config: Path) -> None:
    """The Phase 3 steps of ``pgm all`` (after the block model, before the views)."""
    estimate(config)
    report(config)
