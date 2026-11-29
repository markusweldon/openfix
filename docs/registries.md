# Names and registries

Where OpenFix is published, who owns each name, and what is deliberately not ours. Check this before
publishing a new package or renaming anything.

| Thing | Name | Notes |
| --- | --- | --- |
| Brand | **OpenFix** | |
| Command | `openfix` | What people type, whichever way they installed it. |
| PyPI | [`openfix-cli`](https://pypi.org/project/openfix-cli/) | The real package. Published by `release.yml` with trusted publishing (environment `pypi`). |
| npm | [`openfix-cli`](https://www.npmjs.com/package/openfix-cli) | The launcher in `packaging/npm`: runs the PyPI release with the same version through uvx or pipx. Published by `release.yml` after PyPI, with trusted publishing (environment `npm`). |
| npm organization | [`@openfix`](https://www.npmjs.com/org/openfix) | Owned by `markusweldon`, 2FA enforced. Empty for now; new packages such as an MCP server go here (`@openfix/mcp`). |
| Website | [openfix.dev](https://openfix.dev) | Vercel project `openfix`, Root Directory `site/`. Until the domain is attached it is served at <https://openfix.vercel.app>. |
| Source | [github.com/markusweldon/openfix](https://github.com/markusweldon/openfix) | Keep it here: workflows refer to `markusweldon/openfix@vX.Y.Z`, so moving it would break them. |

## Names we can't have, and why that's fine

- **`openfix` on PyPI** is rejected as too similar to `openfl-x` (PyPI treats both as `0penf1x`). The same rule
  stops anyone else registering it or lookalikes such as `open-fix` or `0penfix`.
- **`openfix` on npm** is rejected as too similar to `openai`, which equally stops anyone else from taking it.
- **The `openfix` GitHub organization** belongs to someone else.

## Adding a package

- Python: keep a single package, `openfix-cli`.
- npm: put anything new under `@openfix/`. Scoped names aren't subject to npm's lookalike check. Set up trusted
  publishing for it on npmjs.com (package → Settings → Trusted Publisher → GitHub Actions) and require it, so the
  package can't be published with a token.
- Publish only what will actually ship: both registries reclaim names that are held without use.
