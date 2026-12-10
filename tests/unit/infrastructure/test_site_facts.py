"""Home-page facts read from the pipeline outputs."""

import json
from pathlib import Path

from porphyry_geomodel.infrastructure.site.facts import collect_facts


def test_the_home_page_headline_reads_the_all_class_row(tmp_path: Path) -> None:
    def row(klass: str, rmse: float) -> dict[str, object]:
        m = {"n": 10, "rmse": rmse, "bias": 0.0, "mae": rmse, "correlation": 0.9}
        return {"domain": "ALL", "element": "cu", "resource_class": klass,
                "metrics": {"ok": m, "nn": m, "idw": m}}  # fmt: skip

    est = tmp_path / "outputs" / "estimation"
    est.mkdir(parents=True)
    rows = [row("all", 0.04), row("Indicated", 0.03), row("Inferred", 0.09)]
    (est / "validation.json").write_text(json.dumps({"truth": rows}), encoding="utf-8")
    facts = collect_facts(tmp_path / "raw", tmp_path / "processed", tmp_path / "outputs")
    assert facts.cu_rmse_ok == 0.04
