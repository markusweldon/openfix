# OpenFix

Before calling any user-facing change done, follow the **Definition of done** and **Releasing** sections in
[CONTRIBUTING.md](CONTRIBUTING.md): tests and checks, `docs/`, README, the site in `site/` (checked on phone widths),
the ROADMAP, and a release. A feature isn't finished while users can't see it.

Checks: `pytest -q && ruff check src tests && ruff format --check src tests && mypy src`.
Site: `cd site && npm run build`.

House rules: models propose, code verifies (never let model output decide a verification result); no hardcoded
version numbers in prose; no model identifiers in commit messages or PR text.
