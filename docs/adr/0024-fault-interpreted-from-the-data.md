# ADR-0024: The fault is interpreted from the drillhole data, never taken from the generator

Status: Accepted (2026-12-11) · Spec 004 AC73 · Adds to ADR-0014 (how the fault is modelled is unchanged; where its plane comes from is new)

## Context

The geological model unfaults and refaults the contact picks across one normal fault (ADR-0014,
TD-011). Until now the plane it used was the generator's own plane, copied into the
configuration. A modeller never has the true fault, so every agreement figure near the fault
was flattered, and the docs and the settings described an input that no real project can have.
The true geology of the synthetic deposit may be used to measure the model, never to build it.

Two ways to avoid the copy were considered:

- **A deliberately perturbed plane** (for example dip +-10 deg, position +-25 m, throw +-15 m,
  seeded). Honest about the uncertainty, but it is still the true plane with noise added: it
  says nothing about whether the data can find the fault.
- **A plane interpreted from the data.** The generator logs what a geologist would use: broken
  core (low recovery and RQD) in the fault zone, and the host contact offset across it.

## Decision

**Interpret the fault from the logs (`modelling.model.fault.method: derived`, the default).**

- **Plane.** Core runs of fresh (hypogene) rock with recovery below 75 % and RQD below 30 % are
  fault rock: fresh core elsewhere recovers about 97 % with an RQD of about 84 %. A
  least-median-of-squares plane through their midpoints picks the inliers (every hole carries
  equal weight), runs farther than three robust sigma from it are dropped, and the plane is
  refitted.
- **Throw.** One plane with a step on the hanging-wall side, `z = a + b x + c y + t H`, is fitted
  to all host-contact picks; `-t` is the vertical throw, with its standard error.
- **Acceptance.** The interpretation needs broken runs in at least 4 holes, a plane RMS of 10 m or
  less, at least 3 host picks on each side, and a throw of at least 5 m and twice its standard
  error. If it fails, a stated plane is used when the configuration gives one (`method: plane`,
  optionally perturbed with seeded signs); otherwise the model has no fault. The model report
  says which.
- **Sensitivity.** `pgm model` rebuilds the model with the interpreted fault shifted one parameter
  at a time (dip +-10 deg, position +-25 m along the normal, throw +-15 m) and without a fault,
  and writes the agreement of each variant to `outputs/model/fault_sensitivity.md`.
- The test that pinned the model's fault to the generator's plane is replaced by a test that the
  model's fault is the one the stated method returns from the logs.

## Consequences

On the default data (integrated run of 2026-12-11) the interpretation is accepted: 382 broken runs in 26 holes (plane RMS
4.6 m), a dip of 70.5 deg toward N045, a throw of 34.4 m (standard error 0.2 m) from 92 host
picks (82 in the footwall, 10 in the hanging wall). Against the generator's plane, used only for
the audit, the dip direction is within 0.6 deg, the position within 0.8 m and the throw within
0.7 m: the synthetic logs make the fault easy to find, more so than real core would.

| Variant (default data) | Lithology vs logs | vs truth | Accuracy near the fault | Host F1 near the fault |
|---|---:|---:|---:|---:|
| Interpreted | 97.35 % | 98.41 % | 99.62 % | 0.997 |
| Dip -10 / +10 deg | 97.21 / 97.13 % | 98.26 / 98.14 % | 98.48 / 98.37 % | 0.986 / 0.986 |
| Position -25 / +25 m | 97.07 / 97.11 % | 98.08 / 98.16 % | 97.73 / 97.87 % | 0.978 / 0.978 |
| Throw -15 / +15 m | 96.84 / 96.95 % | 97.30 / 97.82 % | 97.98 / 97.83 % | 0.980 / 0.979 |
| No fault | 96.25 % | 96.73 % | 96.00 % | 0.957 |

The headline agreement moves by at most 1.1 points for any perturbation, but the accuracy within
50 m of the fault loses 1-2 points for a plausible error of position or throw, and almost 4
points without a fault. The stock F1 (0.849) does not move, because the fault does not displace
the stock (TD-011). On the ci-small configuration (16 holes) the broken core is too sparse, the
interpretation is rejected and that model has no fault; its report says so.
