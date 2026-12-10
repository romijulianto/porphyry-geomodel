"""Shared fixtures: the small synthetic configuration generated once per test session."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from porphyry_geomodel.infrastructure.csv_repository import CsvDrillholeRepository
from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.delivery import DeliveryFrame
from porphyry_geomodel.infrastructure.synthetic.generator import (
    SyntheticDataset,
    SyntheticPorphyryGenerator,
)
from porphyry_geomodel.infrastructure.synthetic.writer import write_dataset
from porphyry_geomodel.interfaces.georeference import build_delivery_frame, raw_repository
from porphyry_geomodel.interfaces.settings import Settings

ROOT = Path(__file__).resolve().parent.parent
CI_SMALL = ROOT / "configs" / "ci-small.yaml"


def small_settings(base: Path, seed: int | None = None) -> Settings:
    """ci-small settings with every output redirected below ``base``."""
    data: dict[str, Any] = yaml.safe_load(CI_SMALL.read_text(encoding="utf-8"))
    if seed is not None:
        data["synth"]["seed"] = seed
    data["paths"] = {
        "raw_dir": str(base / "raw"),
        "truth_dir": str(base / "truth"),
        "processed_dir": str(base / "processed"),
        "outputs_dir": str(base / "outputs"),
    }
    return Settings(**data)


def small_config(seed: int | None = None) -> SyntheticConfig:
    """The ci-small generator configuration."""
    data = yaml.safe_load(CI_SMALL.read_text(encoding="utf-8"))["synth"]
    if seed is not None:
        data["seed"] = seed
    return SyntheticConfig(**data)


def small_frame() -> DeliveryFrame:
    """Site georeference and reference field the synthetic surveyors deliver in."""
    return build_delivery_frame(small_settings(ROOT / "outputs" / "ci-small-unused"))


def small_raw_repository(directory: Path) -> CsvDrillholeRepository:
    """Raw tables of ``directory``, converted to the mine grid with the ci-small geodesy."""
    return raw_repository(small_settings(directory), directory)


@pytest.fixture(scope="session")
def defective_dir(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, SyntheticDataset]:
    """Directory with the small dataset including injected defects, plus the dataset."""
    out = tmp_path_factory.mktemp("defective")
    dataset = SyntheticPorphyryGenerator(small_config(), small_frame()).generate(
        defects=True, truth=False
    )
    write_dataset(dataset, out, None)
    return out, dataset


@pytest.fixture(scope="session")
def clean_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Directory with the small defect-free dataset."""
    out = tmp_path_factory.mktemp("clean")
    dataset = SyntheticPorphyryGenerator(small_config(), small_frame()).generate(
        defects=False, truth=False
    )
    write_dataset(dataset, out, None)
    return out
