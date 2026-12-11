"""The generator's normalised assay store: sample, dispatch and result tables (ADR-0033).

The generator first builds the flat delivery of the routine laboratory (one row per sample, the
shape of a certificate), injects the delivery defects into it, and only then writes it as three
tables. That keeps the defect catalogue and its manifest unchanged: a defect is a property of the
delivery, not of the database model.

On top of the originals the generator writes what a project does about QA/QC:

* **re-assays** of exactly the samples QA/QC asks for (``domain.qaqc_actions.reassay_requests``,
  the same function the review and the curation use), in new batches with their own CRM inserts;
* an **umpire** check: a share of the pulps, stratified by Cu grade, sent to a second laboratory
  with its own bias and precision;
* the laboratory's own **repeats** of some pulps in the same batch (result type ``duplicate``).

Results are drawn about the true sample value (the value before the batch bias), so a re-assay
corrects a biased batch and an umpire result measures the second laboratory's own bias.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Assay
from porphyry_geomodel.domain.qaqc_actions import QaqcLimits, assess_batches, reassay_requests
from porphyry_geomodel.domain.qc_records import Crm, QcSample, QcType
from porphyry_geomodel.infrastructure.csv_repository import parse_assay_cell
from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig, UmpireConfig

STORE_TABLES = ("sample", "dispatch", "result")
SAMPLE_COLUMNS = ["sample_id", "hole_id", "from_m", "to_m", "sample_status"]
DISPATCH_COLUMNS = ["sample_id", "batch_id", "laboratory", "lab_method", "dispatched_on"]
RESULT_COLUMNS = [
    "result_id",
    "sample_id",
    "element",
    "value",
    "unit",
    "detection_limit",
    "method",
    "batch_id",
    "certificate_no",
    "result_type",
    "received_on",
    "reported_on",
]
ELEMENT_COLUMN = {"cu": "cu_pct", "au": "au_ppm"}
_DECIMALS = {"cu": 4, "au": 3}
_UNIT = {"cu": "pct", "au": "ppm"}
EXCLUDE_DATE = date.min


@dataclass(frozen=True)
class StoreParams:
    """What the store needs to know about the routine laboratory when it is written."""

    detection_limits: Mapping[str, float]
    methods: Mapping[str, str]
    shipping_days: int

    @classmethod
    def from_config(cls, cfg: SyntheticConfig) -> "StoreParams":
        """The generator's own settings."""
        return cls(_dl(cfg), _methods(cfg), cfg.qaqc.shipping_days)

    @classmethod
    def from_tables(cls, tables: Mapping[str, pd.DataFrame]) -> "StoreParams":
        """Read them back from a written store (the blind injector rewrites a store it was given)."""
        original = tables["result"][tables["result"]["result_type"] == "original"]
        first = original.drop_duplicates("element").set_index("element")
        d = tables["dispatch"].iloc[0]["dispatched_on"]
        sent = tables["dispatch"].iloc[0]
        row = original[original["sample_id"] == sent["sample_id"]].iloc[0]
        shipping = (date.fromisoformat(row["received_on"]) - date.fromisoformat(d)).days
        return cls(
            {e: float(first.loc[e, "detection_limit"]) for e in ELEMENT_COLUMN},
            {e: str(first.loc[e, "method"]) for e in ELEMENT_COLUMN},
            shipping,
        )


@dataclass(frozen=True)
class CheckBuild:
    """Dispatch and result rows of one kind of extra analysis (and QC inserts, if it needs any)."""

    dispatch: pd.DataFrame
    result: pd.DataFrame
    qc: pd.DataFrame | None = None


def _iso(d: date) -> str:
    return d.isoformat()


def _methods(cfg: SyntheticConfig) -> dict[str, str]:
    return {"cu": cfg.qaqc.cu_method, "au": cfg.qaqc.au_method}


def _dl(cfg: SyntheticConfig) -> dict[str, float]:
    return {"cu": cfg.grade.cu_dl, "au": cfg.grade.au_dl}


def laboratory_of(certificate_no: str) -> str:
    """The laboratory code before the first dash of a certificate number."""
    return certificate_no.split("-", 1)[0]


def normalise_assay(flat: pd.DataFrame, params: StoreParams) -> dict[str, pd.DataFrame]:
    """Write the flat delivery as ``sample``, ``dispatch`` and original ``result`` tables.

    Values stay exactly as delivered (strings, sentinels and all). Samples that were not sampled
    (``NS``) are rows of ``sample`` only.
    """
    sample = flat[SAMPLE_COLUMNS].reset_index(drop=True)
    sent = flat[flat["batch_id"] != ""]
    shipping = timedelta(days=params.shipping_days)
    received = pd.to_datetime(sent["received_on"]).dt.date
    dispatch = pd.DataFrame(
        {
            "sample_id": sent["sample_id"],
            "batch_id": sent["batch_id"],
            "laboratory": sent["certificate_no"].map(laboratory_of),
            "lab_method": sent["lab_method"],
            "dispatched_on": [_iso(d - shipping) for d in received],
        }
    ).reset_index(drop=True)
    parts: list[pd.DataFrame] = []
    for element, column in ELEMENT_COLUMN.items():
        parts.append(
            pd.DataFrame(
                {
                    "sample_id": sent["sample_id"].to_numpy(),
                    "element": element,
                    "value": sent[column].to_numpy(),
                    "unit": _UNIT[element],
                    "detection_limit": f"{params.detection_limits[element]:g}",
                    "method": params.methods[element],
                    "batch_id": sent["batch_id"].to_numpy(),
                    "certificate_no": sent["certificate_no"].to_numpy(),
                    "result_type": "original",
                    "received_on": sent["received_on"].to_numpy(),
                    "reported_on": sent["reported_on"].to_numpy(),
                    "_row": np.arange(len(sent)),
                }
            )
        )
    result = pd.concat(parts, ignore_index=True).sort_values("_row", kind="stable")
    result = result.drop(columns="_row").reset_index(drop=True)
    result.insert(0, "result_id", _ids(1, len(result)))
    return {"sample": sample, "dispatch": dispatch, "result": result[RESULT_COLUMNS]}


def _ids(first: int, n: int) -> list[str]:
    return [f"R{first + i:07d}" for i in range(n)]


def flatten_originals(tables: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """The flat one-row-per-sample delivery that ``normalise_assay`` was built from.

    Only original results take part. The inverse of ``normalise_assay`` for a clean store; the
    blind injector uses it to corrupt the delivery and writes the store again.
    """
    sample, dispatch, result = tables["sample"], tables["dispatch"], tables["result"]
    original = result[result["result_type"] == "original"]
    wide = {
        element: original[original["element"] == element]
        .drop_duplicates("sample_id")
        .set_index("sample_id")
        for element in ELEMENT_COLUMN
    }
    first_dispatch = dispatch.drop_duplicates("sample_id").set_index("sample_id")
    out = sample.copy()
    ids = out["sample_id"]
    cu, au = wide["cu"], wide["au"]
    out["cu_pct"] = ids.map(cu["value"]).fillna("")
    out["au_ppm"] = ids.map(au["value"]).fillna("")
    out["batch_id"] = ids.map(cu["batch_id"]).fillna("")
    out["lab_method"] = ids.map(first_dispatch["lab_method"]).fillna("")
    for column in ("certificate_no", "received_on", "reported_on"):
        out[column] = ids.map(cu[column]).fillna("")
    return out[
        [
            "sample_id",
            "hole_id",
            "from_m",
            "to_m",
            "cu_pct",
            "au_ppm",
            "batch_id",
            "lab_method",
            "certificate_no",
            "received_on",
            "reported_on",
            "sample_status",
        ]
    ]


def rebuild_store(
    tables: Mapping[str, pd.DataFrame], flat: pd.DataFrame
) -> dict[str, pd.DataFrame]:
    """Write a corrupted flat delivery as a store again, keeping the extra analyses.

    Re-assay, umpire and duplicate results (and their dispatches) stay for the samples that
    are still delivered; the original rows come from ``flat``. Result ids of the extra rows are
    renumbered after the new originals so that they stay unique.
    """
    new = normalise_assay(flat, StoreParams.from_tables(tables))
    keep = set(flat["sample_id"])
    old_r, old_d = tables["result"], tables["dispatch"]
    original = old_r[old_r["result_type"] == "original"]
    original_keys = set(zip(original["sample_id"], original["batch_id"], strict=True))
    extra_r = old_r[(old_r["result_type"] != "original") & old_r["sample_id"].isin(keep)].copy()
    extra_r["result_id"] = _ids(len(new["result"]) + 1, len(extra_r))
    in_original = [
        (a, b) in original_keys for a, b in zip(old_d["sample_id"], old_d["batch_id"], strict=True)
    ]
    extra_d = old_d[~np.array(in_original) & old_d["sample_id"].isin(keep).to_numpy()]
    return {
        "sample": new["sample"],
        "dispatch": pd.concat([new["dispatch"], extra_d], ignore_index=True),
        "result": pd.concat([new["result"], extra_r], ignore_index=True),
    }


def requested_sample_ids(
    flat: pd.DataFrame, qc: pd.DataFrame, crm: pd.DataFrame, cfg: SyntheticConfig
) -> list[str]:
    """The samples QA/QC asks to have assayed again, by the project's own review function."""
    assays = tuple(
        Assay(
            r.hole_id,
            0.0,
            1.0,
            r.sample_id,
            None,
            None,
            r.batch_id,
            sample_status=r.sample_status,
        )
        for r in flat.itertuples()
    )
    qc_samples = tuple(
        QcSample(
            sample_id=r.sample_id,
            batch_id=r.batch_id,
            qc_type=QcType(r.qc_type),
            cu_pct=parse_assay_cell(str(r.cu_pct))[0],
            au_ppm=parse_assay_cell(str(r.au_ppm))[0],
            crm_id=r.crm_id or None,
            parent_sample_id=r.parent_sample_id or None,
            preceding_sample_id=r.preceding_sample_id or None,
            duplicate_type=r.duplicate_type or None,
        )
        for r in qc.itertuples()
    )
    crms = tuple(
        Crm(r.crm_id, float(r.cu_cert), float(r.cu_sd), float(r.au_cert), float(r.au_sd))
        for r in crm.itertuples()
    )
    db = DrillholeDatabase((), (), assays, (), qc_samples, crms)
    limits = QaqcLimits(cu_dl=cfg.grade.cu_dl, au_dl=cfg.grade.au_dl)
    return [r.sample_id for r in reassay_requests(db, assess_batches(db, limits), limits)]


def _format(values: np.ndarray, element: str, dl: float) -> list[str]:
    return [f"{max(float(v), dl):.{_DECIMALS[element]}f}" for v in values]


def _batch_dates(
    reported: pd.Series, chunks: list[np.ndarray], delay: int, shipping: int, turnaround: int
) -> list[tuple[date, date, date]]:
    """(dispatched, received, reported) of each batch, after the latest source batch was reported."""
    out = []
    for idx in chunks:
        latest = max(date.fromisoformat(x) for x in reported.iloc[idx])
        dispatched = latest + timedelta(days=delay)
        received = dispatched + timedelta(days=shipping)
        out.append((dispatched, received, received + timedelta(days=turnaround)))
    return out


def _check_batches(
    truth: pd.DataFrame,
    *,
    prefix: str,
    cert_prefix: str,
    laboratory: str,
    lab_method: str,
    methods: Mapping[str, str],
    bias: Mapping[str, float],
    sd: Mapping[str, float],
    batch_size: int,
    delay: int,
    shipping: int,
    turnaround: int,
    result_type: str,
    cfg: SyntheticConfig,
    rng: np.random.Generator,
    first_result_no: int,
) -> CheckBuild:
    """Dispatch and results of ``truth`` rows (``sample_id``, true values, ``reported_on``)."""
    n = len(truth)
    chunks = [np.arange(i, min(i + batch_size, n)) for i in range(0, n, batch_size)]
    dates = _batch_dates(truth["reported_on"], chunks, delay, shipping, turnaround)
    batch_of = np.empty(n, dtype=object)
    info: dict[str, tuple[date, date, date, str]] = {}
    for k, (idx, (disp, rec, rep)) in enumerate(zip(chunks, dates, strict=True), start=1):
        batch = f"{prefix}{k:04d}"
        batch_of[idx] = batch
        info[batch] = (disp, rec, rep, f"{cert_prefix}-{rep.year}-{k:04d}")
    dispatch = pd.DataFrame(
        {
            "sample_id": truth["sample_id"].to_numpy(),
            "batch_id": batch_of,
            "laboratory": laboratory,
            "lab_method": lab_method,
            "dispatched_on": [_iso(info[b][0]) for b in batch_of],
        }
    )
    parts = []
    for element, column in ELEMENT_COLUMN.items():
        noise = rng.normal(0.0, sd[element], n)
        value = truth[column].to_numpy() * (1.0 + bias[element]) * np.exp(noise)
        parts.append(
            pd.DataFrame(
                {
                    "sample_id": truth["sample_id"].to_numpy(),
                    "element": element,
                    "value": _format(value, element, _dl(cfg)[element]),
                    "unit": _UNIT[element],
                    "detection_limit": f"{_dl(cfg)[element]:g}",
                    "method": methods[element],
                    "batch_id": batch_of,
                    "certificate_no": [info[b][3] for b in batch_of],
                    "result_type": result_type,
                    "received_on": [_iso(info[b][1]) for b in batch_of],
                    "reported_on": [_iso(info[b][2]) for b in batch_of],
                    "_row": np.arange(n),
                }
            )
        )
    result = pd.concat(parts, ignore_index=True).sort_values("_row", kind="stable")
    result = result.drop(columns="_row").reset_index(drop=True)
    result.insert(0, "result_id", _ids(first_result_no, len(result)))
    return CheckBuild(dispatch, result[RESULT_COLUMNS])


def pick_umpire_samples(
    routine: pd.DataFrame, excluded: set[str], umpire: UmpireConfig, rng: np.random.Generator
) -> list[str]:
    """Sample ids sent to the umpire: ``fraction`` of each Cu grade stratum, at least the minimum.

    ``routine`` holds ``sample_id`` and the true ``cu_pct``. Ids in ``excluded`` are never sent.
    """
    pool = routine[~routine["sample_id"].isin(excluded)]
    edges = [-np.inf, *umpire.strata_cu_pct, np.inf]
    stratum = pd.cut(pool["cu_pct"], bins=edges, right=False, labels=False)
    chosen: list[str] = []
    for k in range(len(edges) - 1):
        ids = pool.loc[stratum == k, "sample_id"].to_numpy()
        if not len(ids):
            continue
        take = min(len(ids), max(umpire.min_per_stratum, round(umpire.fraction * len(ids))))
        chosen += [str(s) for s in rng.choice(ids, size=take, replace=False)]
    return sorted(chosen)


def umpire_results(
    truth: pd.DataFrame,
    umpire: UmpireConfig,
    cfg: SyntheticConfig,
    rng: np.random.Generator,
    first_result_no: int,
) -> CheckBuild:
    """Umpire dispatch and results of ``truth`` rows (``sample_id``, ``cu_pct``, ``au_ppm``,
    ``reported_on`` of the routine batch)."""
    return _check_batches(
        truth,
        prefix="U",
        cert_prefix=umpire.laboratory,
        laboratory=umpire.laboratory,
        lab_method=umpire.lab_method,
        methods={"cu": umpire.cu_method, "au": umpire.au_method},
        bias={"cu": umpire.cu_bias, "au": umpire.au_bias},
        sd={"cu": umpire.cu_sd, "au": umpire.au_sd},
        batch_size=umpire.batch_size,
        delay=umpire.delay_days,
        shipping=cfg.qaqc.shipping_days,
        turnaround=umpire.turnaround_days,
        result_type="umpire",
        cfg=cfg,
        rng=rng,
        first_result_no=first_result_no,
    )


def reassay_results(
    truth: pd.DataFrame,
    cfg: SyntheticConfig,
    rng: np.random.Generator,
    first_result_no: int,
    first_ticket_no: int,
    crm: pd.DataFrame,
) -> CheckBuild:
    """Re-assay dispatch, results and the CRM inserts of the re-assay batches.

    The routine laboratory assays the same pulps again in batches of ``qaqc.batch_size``; each
    batch carries ``qaqc.crm_per_batch`` CRM inserts (blind-numbered from the project's ticket
    book), so the re-assay batch is itself under QA/QC control and can fail like any other.
    """
    q = cfg.qaqc
    built = _check_batches(
        truth,
        prefix="R",
        cert_prefix="LFN",
        laboratory="LFN",
        lab_method=q.lab_method,
        methods=_methods(cfg),
        bias={"cu": 0.0, "au": 0.0},
        sd={"cu": q.reassay_sd, "au": q.reassay_sd},
        batch_size=q.batch_size,
        delay=q.reassay_delay_days,
        shipping=q.shipping_days,
        turnaround=q.reassay_turnaround_days,
        result_type="reassay",
        cfg=cfg,
        rng=rng,
        first_result_no=first_result_no,
    )
    # the certificate carries an R so it cannot be mistaken for the routine certificate
    built.result["certificate_no"] = built.result["certificate_no"].str.replace(
        r"^LFN-(\d{4})-", r"LFN-\1-R", regex=True
    )
    crm_rows = crm.reset_index(drop=True)
    rows: list[dict[str, object]] = []
    ticket = first_ticket_no
    for k, batch in enumerate(sorted(built.dispatch["batch_id"].unique())):
        for j in range(q.crm_per_batch):
            spec = crm_rows.iloc[(k * q.crm_per_batch + j) % len(crm_rows)]
            rows.append(
                {
                    "sample_id": f"S{ticket:06d}",
                    "batch_id": batch,
                    "qc_type": "crm",
                    "duplicate_type": "",
                    "crm_id": spec["crm_id"],
                    "parent_sample_id": "",
                    "preceding_sample_id": "",
                    "cu_pct": f"{spec['cu_cert'] + rng.normal(0, q.crm_scatter_fraction * spec['cu_sd']):.4f}",
                    "au_ppm": f"{spec['au_cert'] + rng.normal(0, q.crm_scatter_fraction * spec['au_sd']):.3f}",
                }
            )
            ticket += 1
    return CheckBuild(built.dispatch, built.result, pd.DataFrame(rows))


def lab_repeat_results(
    truth: pd.DataFrame,
    original: pd.DataFrame,
    cfg: SyntheticConfig,
    rng: np.random.Generator,
    first_result_no: int,
) -> pd.DataFrame:
    """The laboratory's own repeat of some pulps: same batch and certificate, new values.

    ``original`` is the original result table; the repeat takes its batch, certificate and dates.
    """
    q = cfg.qaqc
    cu = original[original["element"] == "cu"].drop_duplicates("sample_id").set_index("sample_id")
    parts = []
    n = len(truth)
    for element, column in ELEMENT_COLUMN.items():
        value = truth[column].to_numpy() * np.exp(rng.normal(0.0, q.lab_repeat_sd, n))
        ids = truth["sample_id"]
        parts.append(
            pd.DataFrame(
                {
                    "sample_id": ids.to_numpy(),
                    "element": element,
                    "value": _format(value, element, _dl(cfg)[element]),
                    "unit": _UNIT[element],
                    "detection_limit": f"{_dl(cfg)[element]:g}",
                    "method": _methods(cfg)[element],
                    "batch_id": ids.map(cu["batch_id"]).to_numpy(),
                    "certificate_no": ids.map(cu["certificate_no"]).to_numpy(),
                    "result_type": "duplicate",
                    "received_on": ids.map(cu["received_on"]).to_numpy(),
                    "reported_on": ids.map(cu["reported_on"]).to_numpy(),
                    "_row": np.arange(n),
                }
            )
        )
    result = pd.concat(parts, ignore_index=True).sort_values("_row", kind="stable")
    result = result.drop(columns="_row").reset_index(drop=True)
    result.insert(0, "result_id", _ids(first_result_no, len(result)))
    return result[RESULT_COLUMNS]
