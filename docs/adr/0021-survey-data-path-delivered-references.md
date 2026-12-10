# ADR-0021: The survey data path: delivered collars on SRGI2013, readings in their own north

Status: Accepted (2026-12-11) · Refines ADR-0011 and ADR-0012 · Spec 004, AC64 and AC65

## Context

Until phase 2 the raw drillhole tables held mine-grid collars (`x_mine`, `y_mine`, `z_rl`) and
mine-grid azimuths. That is what a model needs, not what a mine surveyor or a downhole survey
contractor delivers. A GNSS collar pickup is a position on the national datum with an
ellipsoidal height, an epoch and an accuracy. A downhole reading is in the north of its
instrument: magnetic north for a magnetic tool, true north for a north-seeking gyro. In a
porphyry with a magnetite-bearing potassic core, some magnetic readings are disturbed by the rock.
The geodesy chain of ADR-0011 and ADR-0012 existed, but no raw record passed through it.

## Decision

- **Collars as delivered.** `collar.csv` carries `survey_method` (`RTK_GNSS` or `DGPS`),
  `easting` and `northing` on SRGI2013 / UTM zone 50S (EPSG:9490) as the primary position,
  `ellipsoidal_height_m`, `epoch` (decimal year of the pickup), `accuracy_m` and `accuracy_v_m`.
  `x_mine`, `y_mine` and `z_rl` are no longer raw columns. On load, `CsvDrillholeRepository`
  derives them through the fitted Helmert transformation (`x_mine`, `y_mine`) and the geoid,
  `H = h - N` and `RL = H + 1000 m` (EGM2008, ADR-0011). The repository refuses delivered
  coordinates without a georeference (`GeoreferenceMissingError`); it never guesses.
- **Readings as delivered.** `survey.csv` carries `instrument` (`MAG_SS` magnetic single-shot,
  `MAG_MS` magnetic multishot, `GYRO_NS` north-seeking gyro), `north_ref` (`MAG`, `TRUE`, `GRID`
  or `MINE`), `survey_date`, `declination_applied` (the WMM declination of the survey date, for
  `MAG` readings), and the total field `mag_field_nt` and field dip `mag_dip_deg` the magnetic
  tool saw. On load, every azimuth is converted to the mine grid through `AzimuthChain`
  (`true = magnetic + declination`, `grid = true - convergence`, `mine = grid - rotation`); the
  reading and its reference are kept as `azimuth_raw` and `north_ref_raw`. Desurvey and
  compositing receive mine-grid azimuths, as before.
- **The synthetic delivery** (`infrastructure/synthetic/delivery.py`) writes the same tables a
  surveyor would: 85 % RTK and 15 % DGPS collar fixes (stated 0.02/0.03 m and 0.5/1.0 m), picked
  up three days after the hole ends; 30 % of the holes surveyed by gyro, the rest by magnetic
  single-shot or multishot in equal shares. Readings are rounded as an instrument reports them.
- **Magnetite disturbance.** A magnetic station in potassic alteration is disturbed with
  probability 0.6: a field vector of random direction, 600 to 5000 nT (log-uniform), is added to
  the reference field, and the tool reads from the apparent north and reports the apparent total
  field and dip. Each disturbed station is in the manifest, with its azimuth error and whether
  the QC can see it.
- **QC and fallback: interpolation, not quarantine.** A magnetic station whose total field departs
  from the WMM reference of its date by more than 300 nT, or whose field dip departs by more than
  0.5 deg, raises the curation query `interpolate_disturbed_magnetic_azimuth`: its dip is kept and
  its azimuth is interpolated in depth between the nearest undisturbed stations (the short way
  round north; the nearest one held beyond the last); a gyro re-survey is requested. A hole with no
  undisturbed station uses its planned azimuth with `survey_confidence = LOW`
  (`planned_azimuth_disturbed_survey`). Interpolation is chosen because the dip comes from the
  accelerometers and is not affected by the field, and because quarantining the station would
  throw it away and, in a hole whose deeper stations are all disturbed, leave nothing to
  desurvey. The limits are a judgement, set in `domain/survey_qc.py`.

## Consequences

The data path now exercises the Helmert transformation, the geoid and the azimuth chain on every
record, with tests on hand-computed values and round trips. On the default data: 104 RTK and 18
DGPS collar rows; 36 gyro, 42 multishot and 42 single-shot holes; 47 disturbed magnetic stations,
44 detected and interpolated. The QC cannot see a disturbance at right angles to the field: three
stations pass it, the largest with an azimuth error of 0.96 deg (TD-021). The delivered fixes
carry no position error of their own and no epoch is applied: the accuracy is metadata (TD-020).
The raw collar and survey schemas change: any consumer of `data/raw` that read `x_mine` from
`collar.csv` must go through the repository.
