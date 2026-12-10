# Technical debt and deferred work

| ID | Item | Why deferred | Trigger to pick up |
|---|---|---|---|
| TD-001 | **Pit optimisation and scheduling (phase 2).** Ultimate pit limit on the estimated block model with economic block values (price, recovery, mining and processing cost, slope angles), solved with pseudoflow or a Lerchs-Grossmann equivalent; optional Pyomo MILP for a simple period schedule; pit shell in the 3D viewer and GIS layers. Open-source counterpart of Datamine Studio OP / Whittle. | Mine planning, not the GIS and geology data work assessed for the Merdeka Copper Gold GIS Senior Engineer application (deadline 2026-12-18); owner decision 2026-12-10 to ship the MVP first | MVP public and the Merdeka application submitted, or an interview asks about mine planning |
| TD-002 | Conditional simulation (SGS) for grade uncertainty and probability-above-cut-off maps | Beyond MVP; kriging plus true-field error already shows estimation quality | After TD-001 |
| TD-003 | PostGIS service container in CI for the optional adapter | Keep the first CI fast and simple | When the PostGIS adapter changes |
