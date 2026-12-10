# Contributing

Thanks for your interest. This is a portfolio and teaching project; small, focused changes are
welcome.

## Ground rules

- All data stay **synthetic and the location fictional**. Do not add real company, mine or
  concession data, and nothing behind a login or without a redistributable license
  (`data/external/SOURCES.md` records source, license and retrieval date).
- No secrets or connection strings in the repository.
- Keep the layer rules (`docs/adr/0002-clean-architecture-ports-and-adapters.md`): `domain` uses the
  standard library and numpy; `application` imports `domain` only; adapters live in
  `infrastructure`; the CLI lives in `interfaces`. `uv run lint-imports` enforces this.
- A new architectural decision needs a new ADR in `docs/adr/`; accepted ADRs are superseded, not
  edited. A new behaviour needs a spec or acceptance criterion and a test written first.
- Do not add a dependency without discussing it in an issue.

## Setup and checks

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run mypy && uv run lint-imports
uv run pytest --cov=porphyry_geomodel.domain --cov=porphyry_geomodel.application --cov-fail-under=85
uv run pgm all --config configs/ci-small.yaml
```

Commits follow Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`), in English,
with a body that says why. Open a pull request against `main`; CI must pass.
