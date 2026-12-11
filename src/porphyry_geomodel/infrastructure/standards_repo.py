"""Loads the data standards (code lists, themes, required fields, primary keys) from the packaged CSV files."""

import csv
from importlib import resources
from io import StringIO

from porphyry_geomodel.domain.standards import CodeEntry, FieldSpec, Standards, Theme

CODE_LIST_FILES = (
    "lithology",
    "weathering",
    "alteration",
    "sample_type",
    "qc_type",
    "hole_type",
    "confidence",
    "forest_function",
    "ppkh_status",
    "plan_zone",
    "parcel_holder",
    "survey_method",
    "north_ref",
    "survey_instrument",
    "result_type",
)


def _rows(name: str) -> list[dict[str, str]]:
    text = (resources.files("porphyry_geomodel.standards") / f"{name}.csv").read_text(
        encoding="utf-8"
    )
    return list(csv.DictReader(StringIO(text)))


class CodeListRepository:
    """Reads ``src/porphyry_geomodel/standards/*.csv`` (shipped inside the package)."""

    def load(self) -> Standards:
        """Build the ``Standards`` value object."""
        lists = {
            name: tuple(CodeEntry(r["code"], r["description"]) for r in _rows(name))
            for name in CODE_LIST_FILES
        }
        themes = {
            r["theme"]: Theme(
                r["theme"],
                r["description"],
                tuple(int(code) for code in r["allowed_epsg"].split(";")),
            )
            for r in _rows("themes")
        }
        fields = tuple(
            FieldSpec(r["layer"], r["field"], r["code_list"] or None) for r in _rows("layer_fields")
        )
        keys = {r["layer"]: tuple(r["key_fields"].split(";")) for r in _rows("layer_keys")}
        return Standards(themes=themes, lists=lists, fields=fields, keys=keys)
