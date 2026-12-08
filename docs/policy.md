# Policy reference

OpenFix reads the first of `openfix.yaml`, `openfix.yml`, `.openfix.yaml` or `.github/openfix.yaml` in the project
directory, or the file passed with `--policy`. Without one, it uses built-in defaults (`openfix init` writes them
out). Unknown keys are rejected so typos don't silently weaken a policy.

The policy is evaluated by code, never by the model. Findings that are skipped are never sent to a model.

## Actions

| Action | Behavior |
|---|---|
| `autofix` | Generate a fix, verify it, write a receipt, and open a draft PR (with `--open-prs`) if every required check passes. |
| `propose` | Generate and verify a fix, then write the patch and receipt for a human to apply. Never opens a PR. |
| `skip` | Do nothing. The reason is recorded in the run summary. |

## Rules

`rules` is an ordered list, and the **first match wins**. If no rule matches, `default_action` applies (default `propose`).

```yaml
rules:
  - name: sql injection goes to a human first
    match: { cwe: [CWE-89] }
    action: propose
  - match: { tool: [semgrep, codeql], category: [sast], min_severity: medium }
    action: autofix
    author: openai:gpt-5              # optional per-rule model
    require: [rescan, tests, review]  # optional per-rule verification
```

Every `match` field is optional, and all given fields must match:

| Field | Matches |
|---|---|
| `tool` | scanner name (case-insensitive) |
| `rule` | glob on the rule id, e.g. `"*sql*"` |
| `category` | `sast`, `sca`, `secrets`, `iac`, `container`, `other` |
| `severity` | exact severities: `critical`, `high`, `medium`, `low`, `info` |
| `min_severity` | this severity or higher |
| `cwe` | any of these CWE ids |
| `path` | glob on the finding's file (or dependency manifest); `**` spans directories |

#### Triage signals

These match the evidence a finding carries: what the scanner reported (see
[`design/scanner-signals.md`](design/scanner-signals.md)) plus OpenFix's own free checks (below). **A signal nobody
could establish matches neither `true` nor `false`**: `reachable: false` only matches findings a scanner actually
reported as unreachable, never ones it didn't analyse.

| Field | Matches |
|---|---|
| `reachable` | `true`: a scanner found a path to the vulnerable code. `false`: it found none |
| `imported` | `false`: a direct dependency the project's code never refers to (npm, Go) |
| `scope` | `runtime`, `development` (dev-only dependencies) |
| `relationship` | `direct`, `transitive` |
| `file_class` | `test`, `example`, `docs`, `generated`, `library` (vendored), `source` |
| `exploit` | `mature`, `poc`, `none`: exploit maturity reported by the scanner |
| `min_epss` | EPSS exploit probability at least this (0–1) |
| `exploited` | `true`: exploited in the wild (CISA KEV, ENISA EU KEV, CIRCL, CISA SSVC, the vendor), from CVErdict |
| `proven` | `true`: an OpenFix exploit test demonstrated it on this code (needs `triage.exploit_tests`, below) |
| `malicious` | `true`: a known malicious package |
| `suppressed` | `true`: already suppressed (`nosemgrep`, a SARIF suppression, a Snyk ignore) |

```yaml
rules:
  - name: test and example code goes to a human
    match: { category: [sast], file_class: [test, example, docs] }
    action: propose
  - name: no path to it, so no PR without a person
    match: { reachable: false }
    action: propose
  - name: exploited in the wild, or likely to be
    match: { exploited: true }
    action: autofix
  - match: { min_epss: 0.1 }
    action: autofix
```

Signals inform what happens; they never dismiss a finding on their own. Use `skip` with care: unreachable code can
become reachable in the next commit.

### Free checks (tier 0)

Before the policy runs, OpenFix fills in signals the scanner left unknown, with no model and no network. A value
the scanner reported always wins.

| Check | How |
|---|---|
| File class | From the path alone: test directories and files (`tests/`, `*_test.go`, `*.spec.ts`, ...), `examples/`, `docs/` and Markdown, generated files (`dist/`, `*.min.js`, `*_pb2.py`, ...), vendored code (`vendor/`, `third_party/`) |
| Dev-only dependency | npm: `package-lock.json` (covers transitive dependencies), else `package.json`. Python: `requirements*.txt` files with dev, test, lint or docs in the name, `pyproject.toml` optional groups and dependency groups, Poetry groups |
| Never imported | npm and Go, direct dependencies only: no tracked file in the project refers to the package (imports, requires, config files, package.json scripts). It errs towards "imported" |

### Exploitation evidence (CVErdict)

For every CVE a finding names, OpenFix reads [CVErdict](https://cverdict.dev)'s open data: whether it is
**exploited in the wild** (CISA KEV, ENISA EU KEV, CIRCL, CISA SSVC, the vendor's own flag), whether a **Metasploit
module or Nuclei template** (`mature`) or a **public PoC or Exploit-DB entry** (`poc`) exists, and its **EPSS**
score. This fills the gap for scanners that report none of it (Trivy, OSV-Scanner, Semgrep, Gitleaks, any SARIF).

- **No CVE ID leaves your machine.** OpenFix downloads CVErdict's package tables whole (about 3 MB compressed,
  covering the CVEs package advisories name). Only for a CVE outside them does it fetch one of 256 shards, chosen by
  a hash of the ID; each shard holds about 1/256 of all CVEs.
- **Scanner values win.** CVErdict fills unknowns, and exploit maturity only ever goes up.
- **Dated.** The source reads `cverdict YYYY-MM-DD` (or `CISA KEV`), and `summary.json` records the data's time.
  Every CVE on an exploited list has a CVErdict record, so a CVE without one is reported as not exploited, as of
  that date.
- **Optional.** Cached for six hours under `~/.cache/openfix/cverdict`. Turn it off with `triage: { cverdict: false }`,
  `--offline`, or `OPENFIX_OFFLINE=1`; without network access every value stays unknown and the run goes on.

```yaml
triage:
  cverdict: true
```

### Exploit tests (tier 1)

With `exploit_tests` on, OpenFix tries to **prove** a code finding before fixing it. A model writes one test that
attacks the vulnerable code through its real entry point and asserts the safe behaviour, so it fails while the
vulnerability exists. OpenFix, not the model, decides whether that proves anything:

- The suite must pass on the original code without the new test.
- With the test, it must fail in that test, **on an assertion**: an import, syntax or collection error proves nothing,
  and so does a test that never touches the vulnerable file or asserts something false regardless of the code.
- The model can only **create new test files**, at most two. It cannot change the code under test or existing tests.
  It works in the same sandbox as fixes, with no shell and no network, and the exploit must be harmless: markers in
  a temporary directory, never real damage.

If the test proves the finding, its verdict is `proven_exploitable` and the `proven` key matches it; the policy is
decided again, so a rule like `match: { proven: true }` can send it straight to a pull request. **The same test then
becomes the fix's regression test**: the fix agent can read it but not change it, and must make it pass. When the
`regression_test` check passes on that test, the receipt records the proof as confirmed by the fix. For the weakness
classes with [attack variants](receipts.md#attack-variants), the exploit model is asked to read them from
`OPENFIX_ATTACKS` too, so the fix is later tested against every variant.

If no exploit can be built, the test is deleted and **nothing is dismissed**: the finding is fixed exactly as
without tier 1, and the receipt says why there was no proof. For now this runs for Python and JavaScript/TypeScript
code findings in projects with a test command; dependency findings keep their deterministic upgrade.

```yaml
triage:
  exploit_tests: true
  model: anthropic:claude-haiku-5-5   # optional: a cheaper model for the exploit stage; defaults to the fix author
  max_turns: 15
  max_usd: 0.75                       # per finding, on top of the fix budget
```

It is off by default until OpenFix Bench measures how often it builds exploits for real bugs.

### Order

`plan` and `fix` work through findings most urgent first, so budgets go to what matters:

1. Malicious packages and vulnerabilities exploited in the wild.
2. Findings with a public exploit or PoC.
3. Everything else.
4. Last: unreachable, never imported, dev-only, or only in test, example, docs, generated or vendored files.

Within each group: severity, then reachable before unknown, then EPSS, then the scanner's own priority score.
`openfix plan` shows the reasons in its `priority` column, and the run summary and receipts record them.

### Built-in defaults

1. `secrets` → **skip**. A leaked credential must be rotated, and deleting it from code doesn't revoke it.
2. `info` → **skip**
3. `iac`, `container` → **propose**
4. `**/auth/**`, `**/crypto/**`, `**/*crypt*`, `**/iam/**`, `**/payment*/**` → **propose**
5. `sast` only in test, example or docs files → **propose**
6. `sca` → **autofix**
7. `sast` at `low` or above → **autofix**

## Guards

Checked on every write the agent attempts, and again on the final patch.

| Key | Default | |
|---|---|---|
| `max_files_changed` | 4 | |
| `max_lines_changed` | 200 | added + removed |
| `protected_paths` | `.git/**`, `.github/workflows/**`, `**/.env`, `**/.env.*`, `openfix.yaml` | never writable |
| `allow_new_dependencies` | `false` | a patch that adds a dependency to `package.json` fails |

## Models

| Key | Default | |
|---|---|---|
| `author` | `anthropic:claude-opus-5-5` | writes the fix; `--model` overrides |
| `reviewer` | none | reviews the diff; `--reviewer` overrides. Prefer a different provider. |
| `effort` | `high` | reasoning effort, where the provider supports it |
| `local_only_paths` | `[]` | findings in these paths are only sent to local providers (`ollama`, `vllm`, `lmstudio`, or a `compat` endpoint on localhost) |

## Budgets

| Key | Default |
|---|---|
| `max_turns` | 40 |
| `max_tokens_per_fix` | 600000 |
| `max_usd_per_fix` | 3.0 |
| `max_usd_per_run` | 25.0 |

Dollar limits apply when the price is known. Claude prices are built in, and you can add others:

```yaml
pricing:
  "openai:gpt-5": [1.25, 10.0]       # USD per million input, output tokens
```

## Verify

| Key | Default | |
|---|---|---|
| `require` | `[rescan, tests]` | checks that must **pass** for `verified`; also `regression_test`, `attack_variants`, `review`. Any check that **fails** fails the fix |
| `tests` | auto-detected | `{command, timeout}`: npm test, pytest, go test, cargo test, mvn, gradle |
| `setup` | auto-detected | `{command, timeout}` run once with network access, e.g. `npm ci --ignore-scripts` |
| `scanner` | from the finding's tool | a preset name (`semgrep`, `snyk-code`, `snyk`, `trivy`, `osv-scanner`, `gitleaks`, `bandit`), a `{command}` that writes SARIF to `{output}`, or a mapping from preset name to either (below) |

A fix is `verified` only when every required check passed, `failed` when any check failed, and `unverified`
otherwise (for example, the scanner isn't installed, or the tests already failed before the change).

When one run mixes scanners, map each preset to how it should rescan. Tools without an entry use their own preset:

```yaml
verify:
  scanner:
    semgrep: { command: "semgrep scan --config .semgrep.yml --sarif --output {output} src" }
    snyk-code: snyk-code
```

## Sandbox and pull requests

```yaml
sandbox:
  backend: auto        # docker when available, else refuse; "local" runs commands on this machine
  image: null          # default chosen from the project (node, python, go, rust, java)
  network: false
  memory: 2g
  cpus: "2"
pull_requests:
  draft: true
  labels: [security, openfix]
  branch_prefix: openfix/
```
