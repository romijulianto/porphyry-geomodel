"""Stock-only metrics next to the all-domain headline in the resource report (spec 004 AC74)."""

from porphyry_geomodel.infrastructure.estimation.writers import FileResourceWriter


def _m(rmse: float, bias: float, r: float) -> dict[str, float]:
    return {"n": 100, "rmse": rmse, "bias": bias, "correlation": r}


def _truth(domain: str, ok: float, nn: float, idw: float) -> dict[str, object]:
    return {
        "domain": domain,
        "element": "cu",
        "metrics": {"ok": _m(ok, 0.002, 0.91), "nn": _m(nn, 0.001, 0.85), "idw": _m(idw, 0.0, 0.9)},
    }


GEOMETRY = {"POR_precision": 0.7481, "POR_recall": 0.9772, "POR_f1": 0.8475, "POR_iou": 0.7353}


def test_the_stock_row_and_the_stock_geometry_follow_the_headline() -> None:
    v = {"truth": [_truth("ALL", 0.040, 0.050, 0.041), _truth("POR_HYP", 0.090, 0.110, 0.092)]}
    text = "\n".join(FileResourceWriter._quality_section(v, GEOMETRY))
    rows = [line for line in text.splitlines() if line.startswith("| ")]
    assert rows[1].startswith("| All domains | CU")
    assert rows[2].startswith("| Stock (POR_HYP) | CU")
    assert "0.0900" in rows[2]
    assert "0.91" in rows[2]  # r of the stock
    assert "precision 0.75, recall 0.98, F1 0.85, IoU 0.74" in text


def test_the_report_says_when_idw_matches_ok_and_why_ok_is_kept() -> None:
    v = {"truth": [_truth("ALL", 0.0377, 0.0509, 0.0374)]}
    text = " ".join(FileResourceWriter._quality_section(v, None))
    assert "IDW matches OK" in text
    assert "kriging variance" in text
    assert "slope of regression" in text


def test_the_report_says_when_ok_beats_idw() -> None:
    v = {"truth": [_truth("ALL", 0.0300, 0.0509, 0.0374)]}
    text = " ".join(FileResourceWriter._quality_section(v, None))
    assert "IDW matches OK" not in text
    assert "lower than IDW" in text


def _class_row(domain: str, klass: str, bias: float, truth: float) -> dict[str, object]:
    m = {"n": 50, "rmse": 0.05, "bias": bias, "correlation": 0.8}
    return {"domain": domain, "element": "cu", "resource_class": klass, "truth_mean": truth,
            "metrics": {"ok": m, "nn": m, "idw": m}}  # fmt: skip


def test_each_class_is_compared_with_the_truth_and_a_biased_inferred_is_called_out() -> None:
    v = {
        "truth": [
            {**_truth("ALL", 0.040, 0.050, 0.041), "resource_class": "all"},
            _class_row("ALL", "Indicated", 0.002, 0.065),
            _class_row("ALL", "Inferred", 0.005, 0.027),
            _class_row("POR_HYP", "Indicated", 0.005, 0.30),
            _class_row("POR_HYP", "Inferred", 0.090, 0.21),
        ]
    }
    text = "\n".join(FileResourceWriter._quality_section(v, None))
    rows = [line for line in text.splitlines() if line.startswith("| All domains | CU")]
    assert len(rows) == 1  # the class rows do not repeat the headline
    assert "| Stock (POR_HYP) | Inferred | CU (%) |" in text
    assert "+43 %" in text  # 0.090 / 0.21
    assert "overestimated" in text


def test_the_inferred_call_out_names_every_scope_where_it_holds() -> None:
    v = {
        "truth": [
            _class_row("ALL", "Indicated", 0.002, 0.065),
            _class_row("ALL", "Inferred", 0.006, 0.028),
            _class_row("POR_HYP", "Indicated", 0.013, 0.309),
            _class_row("POR_HYP", "Inferred", 0.120, 0.178),
        ]
    }
    text = "\n".join(FileResourceWriter._quality_section(v, None))
    call_out = next(line for line in text.splitlines() if "overestimated" in line)
    assert "all domains" in call_out
    assert "+21 %" in call_out
    assert "the stock (POR_HYP)" in call_out
    assert "+67 %" in call_out  # 0.120 / 0.178
