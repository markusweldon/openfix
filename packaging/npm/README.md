# openfix-cli

**Turn scanner findings into verified fixes, with any model, under your policy.**

OpenFix reads the reports your scanners already write (Semgrep, CodeQL, Snyk, Trivy, OSV-Scanner, Gitleaks,
Dependabot or any SARIF), has the model you choose patch each finding in a throwaway checkout, then checks the
patch without trusting the model. A fix only counts when the scanner, your tests and a new regression test all
agree, and every fix ships with a signed receipt.

```bash
npx openfix-cli plan semgrep.sarif     # what your policy will do with each finding; no model calls
npx openfix-cli fix  semgrep.sarif     # fix, verify, and write receipts
```

OpenFix itself is a Python tool, published on PyPI as [`openfix-cli`](https://pypi.org/project/openfix-cli/).
This npm package is a launcher with the same name as the Python package: it runs it through [`uvx`](https://docs.astral.sh/uv/) (or `pipx` if you don't have
uv), so you need one of those installed. Python users can skip it:

```bash
pip install "openfix-cli[all]"
```

Each version of this package runs the same version of OpenFix, so `npx openfix-cli@X.Y.Z` runs OpenFix X.Y.Z.
Set `OPENFIX_SPEC` to run something else, for example `OPENFIX_SPEC="openfix-cli[all]>=0.4"`.

- Site: <https://openfix.dev>
- Docs and source: <https://github.com/markusweldon/openfix>

MIT licensed.
