# Publishing checklist

Run these steps once, from the repository root, with the GitHub CLI authenticated as the owner
(`gh auth status`). The repository already exists on GitHub (`origin`), so steps 2 and 3 are kept
for reference; before each push, run step 1.

## 1. Pre-flight

```bash
unset VIRTUAL_ENV
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports
uv run pytest --cov=porphyry_geomodel.domain --cov=porphyry_geomodel.application --cov-fail-under=85
git status --short                # must be clean
git ls-files | xargs du -ch | tail -1                     # total tracked size, must stay < 50 MB
git grep -nIiE 'password|secret|token|api[_-]?key|@gmail|@pertamina|\+62'   # review every hit
```

Expected hits in the scan: the words `token` in `crs_chain.py` (a PROJ operation token), `asttokens`
in `uv.lock`, and `PGM_PG_PASSWORD` in `docker/compose.postgis.yml` (an environment variable name,
never a value), plus the CI service password `pgm-ci-${{ github.run_id }}` (a throwaway database
password that exists only for one job), the `linkedin` link fields of the site, and
`docs/adr/0004-storage-crs-and-toolchain.md`, which names the author's commit email (an accepted ADR
is never edited; decide with the owner whether to supersede it). The commit author email also sits
in every commit of the git history. Anything else needs a look.

## 2. Create the public repository and push

```bash
gh repo create romijulianto/porphyry-geomodel \
  --public \
  --description "Open, reproducible 3D geological modelling and resource estimation for a synthetic porphyry Cu-Au deposit: QA/QC, GemPy, kriging, GIS, PostGIS, OMF/DXF/TSurf/Surpac, web map and 3D viewer." \
  --homepage "https://romijulianto.github.io/porphyry-geomodel/" \
  --source . --remote origin --push

gh repo edit romijulianto/porphyry-geomodel \
  --add-topic geology --add-topic mining --add-topic gis --add-topic geostatistics \
  --add-topic kriging --add-topic gempy --add-topic 3d-modeling --add-topic porphyry-copper \
  --add-topic qgis --add-topic postgis --add-topic python --add-topic clean-architecture
```

If `--push` is refused because the branch is not `main`, run `git branch -M main` first.

## 3. Enable GitHub Pages from Actions

```bash
gh api -X POST repos/romijulianto/porphyry-geomodel/pages -f build_type=workflow
# if Pages already exists:  gh api -X PUT repos/romijulianto/porphyry-geomodel/pages -f build_type=workflow
gh workflow run pages.yml --ref main
gh run watch "$(gh run list --workflow pages.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
```

The site appears at https://romijulianto.github.io/porphyry-geomodel/ after the first successful
`pages` run. Check `gh run list` for the `ci` workflow too: its `postgis` job is the only place the
live PostGIS tests run.

## 4. After publishing

- Open the site and check the landing page, the map (basemap tiles load), the 3D viewer and the
  report; every page must carry the "Synthetic data - fictional location" label.
- Pin the repository on the GitHub profile and add the link to the LinkedIn profile.
- Optionally tag the release: `git tag -a v0.1.0 -m "0.1.0" && git push origin v0.1.0` and
  `gh release create v0.1.0 --title "0.1.0" --notes-file CHANGELOG.md`.

## Why the Pages build runs the default configuration

The site and its report are built from the same run as the numbers in the README and the
methodology: `pages.yml` runs `pgm all --config configs/default.yaml`, then `pgm site` (spec 004
AC76). Every page names that configuration in its footer, and the report says that the method
text and the appendices come from one run. A report never mixes two runs: a site built from any
other configuration says that its numbers differ from the method text.

Until spec 004 the Pages build used a coarser `configs/pages.yaml` (20 m blocks, a 20 m truth grid)
to keep the hosted build short, so the hosted statement and appendices differed from the README
(83 Mt against 78 Mt at the time). That configuration is removed.

Measured on a developer laptop (2026-12-11, shared with other jobs), step by step:

| Step | Time |
|---|---:|
| `synth` (data and the 10 m truth grid) | 68 s |
| `model` (GemPy model, held-out refit and eight fault-sensitivity rebuilds) | 375 s |
| `blockmodel` | 67 s |
| `estimate` (variography, orientation test, neighbourhood analysis, kriging, validation) | 309 s |
| `interop` | 59 s |
| every other step, `site` included | 139 s |
| `notebooks` (two executed notebooks, ci-small inside) | 65 s |
| **Total** | **about 18 minutes** |

These are the times of the phase-3 integrated run (2026-12-11), every step run separately.

The site is 37 files and 5.7 MB on the integrated default run of phase 4 (2026-12-11), before
the two executed notebook pages the Pages build adds (40 files and 5.5 MB with them on the phase-3
run), well under the GitHub Pages limits. A hosted runner can be
slower than the laptop, so the build job allows 90 minutes (it allowed 45 for the coarser build
of about 7.5 minutes). If the build ever approaches that limit, the fault-sensitivity rebuilds
(`modelling.model.fault.sensitivity`) are the first candidate to move out of the Pages run, and
the report must then say so.
