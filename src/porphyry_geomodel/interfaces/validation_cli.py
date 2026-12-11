"""``pgm blind``: validate a blind defect set and report recall and false positives (AC62)."""

import json
import tempfile
from pathlib import Path
from typing import Annotated, Any

import typer

from porphyry_geomodel.application.score_blind_defects import BlindScore, InjectedDefect, score
from porphyry_geomodel.infrastructure.synthetic.blind_defects import (
    BY_NAME,
    CATALOGUE,
    default_counts,
    inject_blind_defects,
)
from porphyry_geomodel.infrastructure.synthetic.generator import SyntheticDataset
from porphyry_geomodel.infrastructure.synthetic.writer import write_dataset
from porphyry_geomodel.interfaces import container
from porphyry_geomodel.interfaces.georeference import build_site_georeference
from porphyry_geomodel.interfaces.settings import Settings

ConfigOption = Annotated[
    Path, typer.Option("--config", "-c", help="YAML configuration file.", exists=True)
]
DEFAULT_CONFIG = Path("configs/default.yaml")


def run_blind(settings: Settings) -> tuple[BlindScore, int, list[InjectedDefect]]:
    """Generate the blind set, validate it and score the validator.

    Returns the score, the number of issues the validator raises on the same data before any
    defect is injected (the baseline), and the injected defects. The rules are not changed
    here or afterwards: whatever recall comes out is the result.
    """
    b = settings.validation.blind
    generator = container.build_generator(settings)
    clean = generator.generate(defects=False, truth=False)
    with tempfile.TemporaryDirectory() as tmp:
        write_dataset(clean, Path(tmp) / "raw", None)
        baseline = container.build_validator(settings, Path(tmp) / "raw", Path(tmp) / "report")
        n_baseline = len(baseline.execute().issues)

    tables = {k: v.copy() for k, v in clean.tables.items()}
    georef = build_site_georeference(settings)
    found = inject_blind_defects(
        tables,
        b.counts or default_counts(),
        b.seed,
        lambda e, n: georef.undulations([e], [n])[0],
    )
    blind = SyntheticDataset(
        tables,
        {
            "blind": {"seed": b.seed, "defects": [d.to_dict() for d in found]},
            "base_seed": settings.synth.seed,
        },
    )
    write_dataset(blind, b.out_dir / "raw", None)
    report = container.build_validator(
        settings, b.out_dir / "raw", settings.paths.outputs_dir / "blind"
    ).execute()
    return score(found, report.issues), n_baseline, found


def _write(settings: Settings, result: BlindScore, n_baseline: int, run: Path) -> Path:
    out = settings.paths.outputs_dir / "blind"
    out.mkdir(parents=True, exist_ok=True)
    descriptions = {c.name: c.description for c in CATALOGUE}
    text = result.to_markdown(descriptions)
    (out / "blind_recall.md").write_text(text, encoding="utf-8", newline="\n")
    summary: dict[str, Any] = {
        "run": run.as_posix(),  # the configuration it was run with: the site checks it
        "seed": settings.validation.blind.seed,
        "baseline_issues_on_clean_data": n_baseline,
        "recall": result.recall,
        "n_injected": result.n_injected,
        "n_detected": result.n_detected,
        "n_issues": result.n_issues,
        "false_positives": len(result.false_positives),
        "false_positives_by_rule": result.false_positives_by_rule,
        "by_type": {
            t.defect_type: {
                "injected": t.injected,
                "detected": t.detected,
                "recall": t.recall,
                "detected_by": t.detected_by,
                "overlaps_original": BY_NAME[t.defect_type].overlaps,
                "rule_exists": BY_NAME[t.defect_type].rule_exists,
            }
            for t in result.by_type
        },
    }
    (out / "blind_recall.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    return out / "blind_recall.md"


def register(app: typer.Typer) -> None:
    """Add the ``blind`` command."""

    @app.command()
    def blind(
        config: ConfigOption = DEFAULT_CONFIG,
        seed: Annotated[int | None, typer.Option(help="Override validation.blind.seed.")] = None,
    ) -> None:
        """Inject the blind defect catalogue, validate, and report recall as measured."""
        s = Settings.from_yaml(config)
        if seed is not None:
            s = s.model_copy(
                update={
                    "validation": s.validation.model_copy(
                        update={"blind": s.validation.blind.model_copy(update={"seed": seed})}
                    )
                }
            )
        result, n_baseline, _ = run_blind(s)
        path = _write(s, result, n_baseline, config)
        typer.echo(
            f"blind: {result.n_injected} defects of {len(result.by_type)} types, "
            f"recall {result.recall * 100:.0f} %, {len(result.false_positives)} false positives "
            f"(baseline on the clean data: {n_baseline} issues) -> {path}"
        )
        for t in result.by_type:
            typer.echo(f"  {t.defect_type}: {t.detected}/{t.injected}")
