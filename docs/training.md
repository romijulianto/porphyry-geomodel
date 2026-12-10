# Training module: drillhole data to resource estimate (UC-9)

A one-day workshop for site geologists, database administrators and GIS staff. All data are
**synthetic and the location is fictional**; the workflow is the real one. Both notebooks run on the
small configuration (`configs/ci-small.yaml`, 16 holes) in about one minute each, and the test suite
executes them top to bottom (`tests/integration/test_notebooks.py`), solutions included.

## Prerequisites

- Python 3.12 and [`uv`](https://docs.astral.sh/uv/); `uv sync` installs everything, including Jupyter.
- Start Jupyter from the repository root so the notebooks find `configs/`:
  `uv run jupyter lab notebooks/`. Outputs go to `outputs/notebooks/` (git-ignored).
- No GUI GIS is needed. QGIS is useful for the optional GIS session (see `docs/field-data.md`).

## Learning outcomes

After the workshop a participant can:

1. explain why drillhole data need validation, and name the defect types that reach a model unchecked;
2. read CRM control charts, blank charts and duplicate HARD plots, and identify a biased batch;
3. curate a database with every repair logged, and composite it while conserving metal;
4. describe how an implicit 3D model is built from logs and how its accuracy is measured;
5. explain estimation domains, variograms and ordinary kriging, and read a validation table;
6. read an illustrative tonnage-grade table and say why it is not a reportable resource.

## Agenda

| Time | Session | Material |
|---|---|---|
| 09:00 | Introduction: the case, the synthetic deposit, why synthetic data allow checking | `README.md`, section 1 of `docs/methodology.md` |
| 09:30 | **Notebook 1, parts 1.1 and 1.2**: generate and validate; exercise 1 | `notebooks/01_drillhole_qaqc.ipynb` |
| 10:30 | Break | |
| 10:45 | **Notebook 1, parts 1.3 and 1.4**: QA/QC, curation, compositing; exercises 2 and 3 | same notebook |
| 12:00 | Lunch | |
| 13:00 | Lecture: implicit modelling, domains, hard boundaries (30 min) | sections 4 to 6 of `docs/methodology.md` |
| 13:30 | **Notebook 2, parts 2.1 to 2.3**: model and block model; exercises 1 and 2 | `notebooks/02_geomodel_and_estimation.ipynb` |
| 14:45 | Break | |
| 15:00 | **Notebook 2, parts 2.4 and 2.5**: variograms, kriging, validation, resource table; exercises 3 to 5 | same notebook |
| 16:15 | Optional: open `outputs/gis/porphyry_geomodel.gpkg` in QGIS, apply `gis/styles/*.qml`; field template for QField | `docs/data-standards.md`, `docs/field-data.md` |
| 16:45 | Wrap-up: limitations and what a real project adds | `docs/limitations.md` |

## How the notebooks are organised

Each exercise has three parts: a prompt, an empty answer cell (`my_answer = None`) and a **Solution**
cell that computes the answer and asserts it. Participants fill in the empty cell, then compare with
the solution. Because the solution cells assert, the notebook cannot silently drift from the code: a
change that breaks a result fails CI.

| Notebook | Exercises |
|---|---|
| 1. Drillhole QA/QC | 1 Compare the validator output with the injected defects. 2 Identify the biased CRM batch. 3 Check that compositing conserves metal. |
| 2. Geomodel and estimation | 1 Read the model agreement and the weakest unit. 2 Find the domain with most composites. 3 Compute the nugget fraction. 4 Compare kriging with nearest-neighbour against the truth. 5 Explain the grade-tonnage trade-off from the table. |

## Facilitator notes

- The truth field exists only because the data are synthetic. Stress that on a real project the
  validation against the truth is replaced by cross-validation, reconciliation and independent review.
- The kriged mean gate compares with the nearest-neighbour mean (ADR-0007); ask participants why a
  declustered mean can be a poor reference for thin domains.
- The resource table is illustrative: not JORC 2012 or KCMI 2017, no Competent Person.
- Time to adapt: replace `configs/ci-small.yaml` with `configs/default.yaml` in `small_settings` to run
  the 120-hole deposit (the estimation then takes about six minutes).
