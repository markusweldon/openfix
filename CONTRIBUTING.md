# Contributing

```bash
uv venv && uv pip install -e '.[all,dev]'     # or: python -m venv .venv && pip install -e '.[all,dev]'
pytest -q && ruff check src tests && ruff format --check src tests && mypy src
```

Good first contributions:

- **A new scanner format**: add a parser in `src/openfix/ingest.py`, register it in `detect()`, and add a sample to
  `tests/test_ingest.py`.
- **A new provider**: see [docs/providers.md](docs/providers.md#adding-a-provider).
- **A scanner preset** for rescans in `src/openfix/scanners.py`.
- **A deterministic fixer** for another ecosystem in `src/openfix/deps.py`.
- **An OpenFix Bench case**: a small vulnerable project with a known fix and hidden tests, in `bench/corpus/`. See
  [docs/bench.md](docs/bench.md#adding-a-case); `openfix bench --check` validates it without a model.
- **An attack variant** for a weakness class in `src/openfix/attacks.py`: a standard bypass, plus a test showing a
  complete fix blocks it and a common incomplete one doesn't.

Keep the separation that makes OpenFix trustworthy: models propose, code verifies. A change that lets model output
affect a verification result, or widens what the agent's tools can touch, needs a test that shows the boundary still
holds.

## Definition of done

A change that adds or changes something users can see is done when all of these are true, in the same pull request
or a follow-up before the release:

- **Tested**: `pytest`, `ruff check`, `ruff format --check` and `mypy` pass, with tests for the new behaviour.
- **Docs**: the reference in `docs/` (policy keys, receipts, security model, findings format) matches the code.
- **README**: features, examples, commands and flags reflect it. No version numbers in prose.
- **Site** (`site/`): the copy and any animation tell the same story. Build it and check it at 360px, 390px and
  desktop width: no sideways scroll, no clipped text, no console errors.
- **ROADMAP**: an entry under the unreleased section, and `Next` updated.
- **Released**: user-facing work ships in a release, so `pip install`, `npx` and `@v0` get it (below). Diagrams in
  `docs/assets` are redrawn with `docs/brand` when the pipeline changes.

## Releasing

1. Bump `__version__` in `src/openfix/__init__.py`, and rename the ROADMAP's unreleased section to the new
   version.
2. Merge to `main` once CI passes. The site rebuilds from `main` and shows the new version.
3. Publish a GitHub release tagged `v<version>`, with notes from the ROADMAP section. The `Release` workflow checks that the tag matches `__version__`,
   builds the package and uploads it to PyPI, then publishes the npm launcher in `packaging/npm` (also
   `openfix-cli`) at the same version. Both use trusted publishing, so no API token is stored. You don't need to
   edit `packaging/npm/package.json`: the workflow sets its version from the tag. It also moves the `v0` tag to
   the release, so `uses: markusweldon/openfix@v0` always gets the latest 0.x.

Where each name is published and who owns it: [docs/registries.md](docs/registries.md).
