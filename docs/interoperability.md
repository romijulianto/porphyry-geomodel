# Interoperability with 3D mining packages (UC-5)

`pgm interop` writes the curated drillholes, the model surfaces and the block model in the formats
intended for import into Leapfrog Geo, Micromine, Datamine Studio, Surpac, GOCAD/SKUA and CAD tools
(not verified in those packages), and reads each file back to check the geometry (AC20: every
coordinate within 1e-6 m; a self round trip of the repository's own writers and readers). A
self round trip cannot catch a file that only this package understands, so the DXF and OMF files
are also checked by independent open readers (see "Independent checks" below). All coordinates are in the
local **mine grid** (RL = elevation + 1000 m). The CRS chain to UTM zone 50S and the GeoPackage
publication are separate steps; nothing here transforms coordinates.

**How many formats.** Six distinct formats: drillhole CSV, OMF, DXF, GOCAD TSurf, Surpac-style
string and triangle files, and block CSV with a JSON sidecar. The drillhole CSV comes in four
package-specific header profiles (Leapfrog, Micromine, Datamine, Surpac), so the pipeline writes nine
exporter folders but not nine formats. The count is derived from the registered exporters
(`infrastructure/interop/formats.py`) and a test pins it.

Outputs land in `outputs/interop/<format>/`; the round-trip result of the last run is in
`outputs/interop/interop_report.md` (and `.json`).

Coordinates are written with six decimals (rounding error at most 5e-7 m, inside the 1e-6 m
tolerance and far below survey precision). Files use UTF-8, LF line endings, `.` as decimal point.

## Drillhole CSV sets

One folder per package with `collar.csv`, `survey.csv`, `assay.csv`, `lithology.csv`. The
header names below are this project's choices, modelled on each package's import screens; only
the ones marked "confirmed" in the next section are stated by a vendor page. Every package lets
you map columns on import, so they are defaults, not requirements.

| Table | Leapfrog Geo | Micromine | Datamine Studio | Surpac |
|---|---|---|---|---|
| collar | `Hole ID,Easting,Northing,Elevation,Max Depth` | `HOLEID,EAST,NORTH,RL,DEPTH` | `BHID,XCOLLAR,YCOLLAR,ZCOLLAR,DEPTH` | `hole_id,y,x,z,max_depth` (northing first) |
| survey | `Hole ID,Depth,Azimuth,Dip` | `HOLEID,DEPTH,AZIMUTH,DIP` | `BHID,AT,BRG,DIP` | `hole_id,depth,angle1,angle2` |
| assay | `Hole ID,Sample ID,From,To,Cu_pct,Au_ppm,Batch` | `HOLEID,SAMPLE,FROM,TO,CU_PCT,AU_PPM,BATCH` | `BHID,SAMPLE,FROM,TO,CU,AU,BATCH` | `hole_id,sample_id,depth_from,depth_to,cu_pct,au_ppm,batch` |
| lithology | `Hole ID,From,To,Lithology,Weathering` | `HOLEID,FROM,TO,LITH,WEATH` | `BHID,FROM,TO,LITH,WEATH` | `hole_id,depth_from,depth_to,lith,weath` |

### Verification against vendor documentation (AC79, ADR-0025)

Each profile was checked against the vendor's own help pages on **2026-12-11** (Leapfrog on
2026-12-10). "Confirmed" means a vendor page states it; "unverified" means no official page that
could be reached states it, and the profile keeps its behaviour. Nothing here was tried in a
licensed package.

| Package | Dip sign the profile writes | Status and source | Field names |
|---|---|---|---|
| Leapfrog Geo | negative down (source sign); tick "Negative survey dip points down" on import | **Confirmed**: the importer assumes negative dip points up and offers that option. <https://help.seequent.com/Geo/5.1/en-GB/Content/drillholes/import-drillholes.htm> (read 2026-12-10) | Defaults only; every column is mapped on import |
| Datamine Studio | **positive down (sign flipped from the source)** | **Confirmed**: HOLES3D/DESURV parameter `DIPMETH`, "Set to 1 to ensure that positive dip values point downwards, or -1 to point upwards", default 1. <https://docs.dataminesoftware.com/StudioUG/Latest/Process_Help_XML/holes3d.htm> (read 2026-12-11). The Studio Drillhole Importer has the same option "Positive dip down", checked by default: <https://docs.dataminesoftware.com/StudioEM/3.1/COMMON/DrillholeImporter-Desurvey.htm> (read 2026-12-11) | **Confirmed** for the HOLES3D collar file (`BHID`, `XCOLLAR`, `YCOLLAR`, `ZCOLLAR`; `BRG`, `DIP` optional) and the survey file (`BHID`, `AT`, `BRG`, `DIP`, with a record at `AT=0`, sorted by `BHID` and `AT`). **Not confirmed:** `DEPTH` as the collar total-depth field, and the assay and lithology field names (`CU`, `AU`, `LITH`, `WEATH` are this project's choice; Datamine tables have user-defined fields) |
| Micromine | negative down (source sign) | **Confirmed**: survey file help, "Inclinations are expressed in decimal degrees from -90 to 90, with negative values representing down holes". <https://webhelp.micromine.com/mm/25.5/English/Content/mmdhole/IDH_DRILLHOLE_DATABASE_PROPERTIES3.htm> (read 2026-12-11) | **Not confirmed** as defaults: the help names the roles (Hole ID, Depth, Azimuth, Inclination; collar Hole ID, Northing, Easting, Z, Total Depth) and the import wizard maps fields, so `HOLEID,EAST,NORTH,RL,DEPTH` are this project's header names, not vendor defaults. <https://webhelp.micromine.com/mm/25.5/English/Content/mmdhole/IDH_DRILLHOLE_DATABASES.htm> (read 2026-12-11) |
| Surpac | negative down (source sign) | **Unverified.** No GEOVIA/Dassault help page stating the dip sign could be reached (only blog posts and third-party tutorials, which describe the survey table as `hole_id`, `depth`, `dip`, `azimuth` and an unsurveyed vertical hole as dip -90; they are not an official source). The profile's `angle1`/`angle2` names are **not** those names | Collar `hole_id,y,x,z,max_depth` matches the third-party descriptions only; **unverified** from an official page |

How to check on import, whatever the package: import **one** hole whose collar, azimuth and dip you
know (the first row of `survey.csv`), look at its trace in a section view, and confirm it points
down and toward the written azimuth before importing the rest. For Surpac, map the survey columns
(`angle1`, `angle2`) to its azimuth and dip fields in the import dialog, and if the hole points up,
change the sign of the dip column.

Conventions that matter on import:

- **Source convention.** Dip is negative downward (-90 is vertical down) in the source database;
  azimuth is degrees clockwise from grid north. The Datamine profile writes the sign flipped
  (positive down); the other three keep the source sign. The reader of each profile restores the
  source sign, and the test suite checks both directions.
- **Surpac orders northing (Y) before easting (X)** in its collar table and strings; the Surpac
  profile writes `y,x,z`.
- Below-detection and missing values are empty cells (curation has already converted BDL strings
  to half the detection limit and sentinels to missing).
- The tables are the **curated** database (see `outputs/curation/curation_report.md`).

## Open Mining Format (OMF v1)

`omf/bukit-hijau.omf` via the `omf` package 1.0.1 (the version the project already has): a line set
for all drillhole traces (hole id as segment data), one surface element per model surface and a
volume element (tensor grid) for the block model with lithology, weathering and domain as cell
data. OMF stores float64 geometry, so the round trip is exact (0 m). The package works with
numpy 2 in this environment; no workaround was needed.

## DXF

`dxf/bukit-hijau.dxf` (AutoCAD R2018 via `ezdxf`): drillhole traces as 3D polylines on layer
`DH_TRACES` (hole id stored as XDATA application `PGM`), every surface as one 3DFACE per triangle on
layer `SURF_<name>`. The export runs the ezdxf auditor and fails if it reports anything.

## GOCAD TSurf (`gocad-tsurf/<surface>.ts`)

ASCII `GOCAD TSurf 1`, one surface per file: `HEADER`, `ZPOSITIVE Elevation`, `TFACE`, `VRTX id x y z`,
`TRGL i j k`, `END`. Vertex ids are 1-based and sequential. The reader accepts `VRTX` and `PVRTX`
records and ignores properties.

## Surpac string and triangle table (`surpac/`)

- `.str` string files: header line, axis record `0, 0, 0, 0, 0, 0, 0`, one record per point as
  `string_no, Y, X, Z, description`, `0, 0.000, 0.000, 0.000,` closing each string and the final
  `0, 0.000, 0.000, 0.000, END`. Drillhole traces are one string per hole (`drillhole_traces.str`).
- **No `.dtm` file is written.** Earlier versions wrote a text triangle table under the `.dtm`
  extension. The layout of a Surpac DTM could not be confirmed from an official GEOVIA/Dassault
  specification (only third-party pages were reachable, and they describe the DTM as a binary file
  that refers to a `.str` of vertices), so a file with that extension would claim a format this
  project cannot vouch for. The repository's own triangle table is now `<surface>.tri`
  (`tri_no, p1, p2, p3`, 1-based) next to `<surface>.str` with the vertices; the pair is a project
  format that reuses the string layout for vertices. The `.str` layout follows public third-party
  documentation (see References) and is labelled string-style text: it was not checked against
  the vendor manual or opened in Surpac, and the round-trip test covers this repository's own
  writer and reader only. To bring a surface into Surpac, import the DXF or TSurf and let the
  package build its own DTM.

## Block model CSV (`block-csv/bukit-hijau_blocks.csv`)

One row per in-ground parent block: `xc,yc,zc` (centroid), `dx,dy,dz` (block size), `lith`, `weath`,
`lith_code`, `weath_code`, `domain_code`. `pgm estimate` appends the grade, variance and class columns (see the data dictionary). The layout is the
centroid-plus-size form intended for block model import into Leapfrog, Micromine, Datamine and
Surpac (not verified in the packages).

A CSV cannot say where its grid starts or what its codes mean, so the exporter writes a sidecar
`bukit-hijau_blocks.json` next to it with the **origin** (lower corner, mine grid), the
**rotation** (0: the grid is axis-aligned in the mine grid), the **parent block size**, the
**sub-block size**, the grid shape, the coordinate system, the statement that air blocks are
omitted, and the **code definitions**. A model without grades is a regular grid (parent = block
size, not sub-blocked). A graded model was estimated once per parent cell and domain, with the
parent size chosen by the kriging neighbourhood analysis (ADR-0009; 20 x 20 x 10 m on the default
data, read from `outputs/model/block_model.json`): the sidecar then gives that parent size, the
10 m sub-block size and an
`estimation_support` note, because every row is a sub-block carrying its parent's estimate in its
own domain. The code definitions are lithology 0 AND, 1 VCL,
2 POR, 3 DYK; weathering 0 LCH, 1 OXD, 2 SUP, 3 HYP; `domain_code = lith_code * 4 + weath_code`.
The late phase `PO2` and the breccia `BRX` exist in the drillhole logs but are modelled as `POR`
in the block model (ADR-0014); the sidecar says so. The origin and sizes are also in
`outputs/model/block_model.json`.

## Independent checks (AC53)

After writing, `pgm interop` runs readers that are not this repository's:

| File | Checker | What must hold |
|---|---|---|
| DXF | `ezdxf` auditor | no errors or fixed problems (the export fails otherwise) |
| DXF | GDAL/OGR through `pyogrio` (already installed as a geopandas dependency) | the traces come back as line features and the surfaces as polygon features, on their layers, with Z |
| OMF | the `omf` package: re-read the saved file and run its own `validate` | the project and every element validate (a truncated file is reported as a problem) |

None of these is a commercial package. Passing them says the files are well formed for open
readers; it does not say Leapfrog, Micromine, Datamine or Surpac will import them (that remains
unverified). The results are in `outputs/interop/interop_report.md`. OGR reads the DXF
polylines and 3DFACEs; it does not read XDATA, so the hole id of a trace is not checked there.

## Import back: footprint and contours

`pgm interop` also reads `gocad-tsurf/stock_contact.ts` back (any TSurf or DXF surface works through
the `SurfaceImporter` port) and writes to `outputs/interop/footprints/`:

- `<surface>_footprint.geojson`: plan-view footprint polygon(s) of the surface (union of the
  triangles projected to plan, shapely).
- `<surface>_contours.geojson`: elevation contours at the configured interval
  (`modelling.interop.contour_interval_m`, default 20 m), merged into polylines, with the RL in the
  `elevation_rl` property.

Both are GeoJSON-like FeatureCollections in **mine-grid coordinates** (the `crs` member says so);
the transformation to UTM and the GeoPackage layers happen in the GIS publication step.

## References used

- GOCAD/SKUA ASCII object files (`TSurf`): Paradigm/Emerson SKUA-GOCAD file format documentation;
  the format is also described in the GemPy and Leapfrog import documentation.
- Surpac string files: the Kirra documentation page on Surpac DTM/STR import
  (brentbuffham.github.io/kirra-docs/importing/surpac-dtm-str.html) for the record layout and the
  Y/X/Z order; Datamine Studio process help for `SUSTPE`/`SUPEST`
  (docs.dataminesoftware.com) for the string/point record structure.
- DXF: the `ezdxf` documentation (POLYLINE3D, 3DFACE, XDATA, auditor).
- OMF: the Open Mining Format v1 specification and the `omf` Python package documentation.
- Package column defaults: the public import documentation of Leapfrog Geo, Micromine, Datamine
  Studio and Surpac (collar/survey/interval table headers). Header names vary by site template;
  they are defaults that every package lets you remap.
