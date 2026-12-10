# Publishing checklist

Run these steps once, from the repository root, with the GitHub CLI authenticated as the owner
(`gh auth status`). Nothing here has been run yet: the repository has no remote.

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

## Why the Pages build uses `configs/pages.yaml`

The default configuration (10 m blocks, 1.2 million in-ground blocks) takes about 9.5 minutes on a
developer laptop, mostly kriging (about 5.5 minutes), the block model, the interchange exports and
the synthetic truth grid. A hosted runner is slower and the target is a build well under 20
minutes, so the Pages workflow uses `configs/pages.yaml`: the same 120-hole deposit and seed, with
20 m blocks and a 20 m truth grid. It takes about 3.5 minutes on the same laptop. The numbers on
the hosted home page and in its appendices therefore differ slightly from the default run quoted in
the README and the methodology (for example resource at 0.3 % Cu: 62.5 Mt against 63.3 Mt); the
report page says so.
