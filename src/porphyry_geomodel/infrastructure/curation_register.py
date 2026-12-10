"""``CurationRegisterSource`` reading the files ``pgm curate`` writes.

The query register (``queries.csv``) is in the curation report folder; the extract manifest
(``extract_manifest.json``, with one SHA-256 per table file) is next to the curated tables.
"""

import csv
import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from porphyry_geomodel.application.gis_ports import ExtractRecord
from porphyry_geomodel.domain.curation import Query, QueryStatus


def _date(text: str) -> date | None:
    return date.fromisoformat(text) if text else None


class CsvCurationRegister:
    """Reads ``<report_dir>/queries.csv`` and ``<curated_dir>/extract_manifest.json``."""

    def __init__(self, curated_dir: Path, report_dir: Path) -> None:
        """Locate the two folders written by the curation step."""
        self._curated = curated_dir
        self._report = report_dir

    def queries(self) -> Sequence[Query]:
        """Every query of the register (none when the file is absent)."""
        path = self._report / "queries.csv"
        if not path.exists():
            return ()
        with path.open(encoding="utf-8", newline="") as f:
            return tuple(
                Query(
                    query_id=r["query_id"],
                    rule=r["rule"],
                    table=r["table"],
                    hole_id=r["hole_id"],
                    key=r["key"],
                    description=r["description"],
                    owner=r["owner"],
                    status=QueryStatus(r["status"]),
                    treatment=r["treatment_in_extract"],
                    raised_on=_date(r["raised_on"]),
                )
                for r in csv.DictReader(f)
            )

    def extracts(self) -> Sequence[ExtractRecord]:
        """The frozen extract of the curated folder (none when it has no manifest)."""
        path = self._curated / "extract_manifest.json"
        if not path.exists():
            return ()
        m = json.loads(path.read_text(encoding="utf-8"))
        return (
            ExtractRecord(
                name=m["extract"],
                version=int(m["version"]),
                extract_date=_date(m.get("extract_date") or ""),
                sha256=m["sha256"],
                n_holes=int(m["n_holes"]),
                n_assays=int(m["n_assays"]),
                n_low_confidence_holes=int(m["n_low_confidence_holes"]),
                tables=dict(m["tables"]),
            ),
        )
