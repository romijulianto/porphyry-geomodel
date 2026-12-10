"""Curated drillholes -> GemPy model -> block model -> views -> exchange files (ci-small config)."""

from pathlib import Path

import numpy as np
import pytest

from porphyry_geomodel.application.build_geological_model import interpret_fault_from_logs
from porphyry_geomodel.application.desurvey_holes import DesurveyHoles
from porphyry_geomodel.domain.structural import AIR, LITHOLOGY_CODES
from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.generator import SyntheticDataset
from porphyry_geomodel.interfaces import geomodel_container as gc
from porphyry_geomodel.interfaces.settings import Settings
from tests.conftest import small_settings


@pytest.fixture(scope="module")
def settings(
    defective_dir: tuple[Path, SyntheticDataset], tmp_path_factory: pytest.TempPathFactory
) -> Settings:
    base = small_settings(tmp_path_factory.mktemp("model"))
    paths = base.paths.model_copy(update={"raw_dir": defective_dir[0]})
    return base.model_copy(update={"paths": paths})


@pytest.fixture(scope="module")
def built(settings: Settings):  # type: ignore[no-untyped-def]
    summary = gc.build_curator(settings).execute()
    result = gc.build_block_model(settings).execute()
    return summary, result


def test_ac7_lithology_agreement_at_composites(settings: Settings) -> None:
    gc.build_curator(settings).execute()
    v = gc.build_geological_model(settings).execute().validation
    assert v.lithology.n > 500
    assert v.lithology.fraction >= 0.90, v.lithology
    assert v.weathering.fraction >= 0.90
    assert v.audit["lithology_accuracy"] > 0.6  # against the generator's true geometry
    report = (gc.model_dir(settings) / "model_report.md").read_text(encoding="utf-8")
    assert "Lithology" in report
    assert "Fault" in report  # its source and, when interpreted, the plane and its quality
    assert (gc.model_dir(settings) / "structural_inputs").is_dir()


def test_the_model_fault_comes_from_the_stated_method_not_the_generator(
    settings: Settings,
) -> None:
    """Spec 004 AC73: the fault is read from the curated logs; the generator's plane is no input."""
    gc.build_curator(settings).execute()
    result = gc.build_geological_model(settings).execute(validate=False)
    stated = settings.modelling.model.fault
    assert stated is not None
    assert stated.method == "derived"
    assert result.fault is not None
    assert result.fault.method == "derived"
    # the same interpretation, repeated from the curated database alone, gives the same plane
    repo = gc.curated_repository(settings)
    db = repo.load()
    holes, _ = db.build_drillholes()
    traces = DesurveyHoles(repo).execute(db).traces
    again = interpret_fault_from_logs(
        db, holes, traces, stated.plan().criteria, settings.modelling.model.pick_min_run_m
    )
    found = result.fault.interpretation
    assert found is not None
    assert (found.accepted, found.reason, found.surface) == (
        again.accepted,
        again.reason,
        again.surface,
    )
    expected = again.surface if again.accepted else None
    assert result.inputs.fault == expected
    truth = SyntheticConfig().fault
    if result.inputs.fault is not None:  # an estimate, never the generator's exact plane
        assert result.inputs.fault.throw_m != pytest.approx(truth.throw_m, abs=1e-6)


def test_block_model_is_coded_and_written(settings: Settings, built) -> None:  # type: ignore[no-untyped-def]
    _, result = built
    d = result.blocks.definition
    assert (d.dx, d.dy, d.dz) == settings.modelling.block.size
    ground = result.blocks.in_ground
    assert 0 < ground.sum() < d.n_blocks  # topography cuts through the grid
    assert set(np.unique(result.blocks.lithology[ground])) <= set(range(len(LITHOLOGY_CODES)))
    assert (result.blocks.lithology[~ground] == AIR).all()
    vol = result.blocks.volume_by_lithology()
    assert vol["POR"] > 0
    assert vol["DYK"] > 0
    out = gc.model_dir(settings)
    assert (out / "block_model.csv").exists()
    assert (out / "block_model.json").exists()
    assert {s.name for s in result.surfaces} >= {
        "stock_contact",
        "dyke_wall_lower",
        "dyke_wall_upper",
        "topography",
        "base_lch",
        "base_oxd",
        "base_sup",
    }
    # weathering surfaces are ordered: leached cap base above oxide base above supergene base
    z = {s.name: s.vertices[:, 2].mean() for s in result.surfaces}
    assert z["topography"] > z["base_lch"] > z["base_oxd"] > z["base_sup"]


def test_views_write_four_figures_and_a_standalone_viewer(settings: Settings, built) -> None:  # type: ignore[no-untyped-def]
    files = gc.build_renderer(settings).execute()
    names = {f.name for f in files}
    assert {
        "drillholes_cu.png",
        "geology_model.png",
        "cutaway_section.png",
        "weathering_profile.png",
    } <= names
    for f in files:
        assert f.stat().st_size > 1000
    for f in files:
        if f.suffix == ".png":
            assert f.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    html = (gc.viewer_dir(settings) / "index.html").read_text(encoding="utf-8")
    assert "<canvas" in html
    assert "http" not in html.split("<script>")[1]  # no network dependency
    assert "stock_contact" in html
    assert "trame" in (gc.viewer_dir(settings) / "NOTES.md").read_text(encoding="utf-8")


def test_interop_round_trips_and_derives_footprint(settings: Settings, built) -> None:  # type: ignore[no-untyped-def]
    bundle = gc.assembler(settings).execute()
    results = gc.build_exporter(settings).execute(bundle)
    assert len(results) == 9
    assert all(r.passed for r in results), [(r.format_name, r.max_error_m) for r in results]
    ts = gc.interop_dir(settings) / "gocad-tsurf" / "stock_contact.ts"
    footprint, path = gc.build_surface_import(settings).execute(ts)
    assert footprint.area_m2 > 10_000
    assert footprint.contours
    assert path.exists()


def test_gltf_scene_has_one_file_per_layer_and_a_cu_shell(settings: Settings, built) -> None:  # type: ignore[no-untyped-def]
    import json

    from porphyry_geomodel.infrastructure.viz.gltf_export import write_gltf_scene

    bundle = gc.assembler(settings).execute()
    assert bundle.blocks is not None
    centroids = bundle.blocks.definition.centroids()
    x = centroids[:, 0]
    # a smooth fake Cu field so the iso-surface exists (the estimation step is not run here)
    bundle.blocks.extra["cu_ok"] = 0.6 * (1.0 - np.abs(x - x.mean()) / (np.ptp(x) / 2.0))
    out = settings.paths.outputs_dir / "gltf-test"
    files = write_gltf_scene(bundle, out, cu_max_pct=1.0, shell_level_pct=0.3)
    meta = json.loads((out / "scene.json").read_text(encoding="utf-8"))
    ids = {layer["id"] for layer in meta["layers"]}
    assert {"topography", "stock", "dyke", "drillholes", "cu_shell"} <= ids
    for layer in meta["layers"]:
        gltf = json.loads((out / layer["file"]).read_text(encoding="utf-8"))
        assert gltf["asset"]["version"] == "2.0"
        assert gltf["meshes"]
        assert gltf["accessors"]
    holes = json.loads((out / "gltf" / "drillholes.gltf").read_text(encoding="utf-8"))
    assert "COLOR_0" in holes["meshes"][0]["primitives"][0]["attributes"]
    assert sum(f.stat().st_size for f in files) < 5_000_000
    assert meta["synthetic"] is True
