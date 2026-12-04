# Research: what each scanner tells us, and what OpenFix keeps

Status: **implemented** for the eight importers (triage phase 1, step 1). See [`triage.md`](triage.md), "Step 0: keep
every signal we're given". Tests: `tests/test_signals.py`.

Every field below was checked against the vendor's **own schema, source code or sample reports**, not
third-party summaries. Sources are listed per scanner. Field names can change between versions, so each mapping
gets tests against real reports when it's implemented.

## Summary

All eight importers keep the basics (rule, location, severity, CWE, advisories, package, fixed versions) and
**drop the signals triage needs**:

| Scanner | Taint path | Reachability | Exploit / PoC | EPSS | Dev vs runtime | Test / generated file | Vendor priority | Other |
|---|---|---|---|---|---|---|---|---|
| **Snyk Open Source** (JSON) | — | ✅ `reachability` | ✅ `exploit`, `exploitDetails` | ✅ `epssDetails` | — | — | ✅ `riskScore` | `malicious`, `socialTrendAlert` |
| **Snyk Code** (SARIF) | ✅ `codeFlows` | — | — | — | — | — | ✅ `priorityScore` | `priorityScoreFactors` |
| **Semgrep** (JSON) | ✅ `extra.dataflow_trace` | ✅ `extra.sca_info` | — | — | — | — | — | `validation_state` (secrets), `is_ignored`, rule `metadata.confidence` |
| **CodeQL / any SARIF** | ✅ `codeFlows` | — | — | — | — | — | `rank`, `precision` | `suppressions`, `baselineState` |
| **GitHub code scanning** (API) | — (not in alerts API) | — | — | — | — | ✅ `classifications` | `security_severity_level` | |
| **Dependabot** (API) | — | ✅ `reachability.verdict` | — | ✅ `security_advisory.epss` | ✅ `dependency.scope` | — | — | `dependency.relationship` |
| **OSV-Scanner** (JSON) | — | ✅ `groups[].experimental_analysis` | — | — | — | — | `max_severity` | |
| **Trivy** (JSON) | — | — | — | — | — | — | — | `Status` (fix status) |
| **Gitleaks** (JSON) | — | — | — | — | — | — | — | (no live-validity check) |

✅ = the scanner provides it; OpenFix now keeps every ✅ in this table in `Finding.signals`. Gaps (—) are filled
from CVErdict (KEV, EPSS, PoC signals for any CVE) and from OpenFix's own tier 0 checks (next).

## Per scanner

### Snyk Open Source (`snyk test --json`)

Per vulnerability in `vulnerabilities[]`:

| Field | Values seen | Signal |
|---|---|---|
| `reachability` | `"reachable"`, `"no-path-found"` | reachability (`no-path-found` → `unreachable`, never "safe") |
| `exploit` | `"High"`, `"Functional"`, `"Proof of Concept"`, `"Not Defined"` (CVSS exploit-maturity terms) | exploit maturity: High/Functional → `mature`, Proof of Concept → `poc`, Not Defined → `unknown` |
| `exploitDetails.maturityLevels[]` | `{format: CVSSv4 \| CVSSv3, type: primary \| secondary, level}`; levels also include CVSS v4 `attacked`, `unreported` and v3 `unproven` | exploit maturity (prefer `primary`; `attacked` → `mature`, `unreported` / `unproven` → `none`) |
| `from` | `[project, direct dep, ..., package]` | direct (length 2) vs transitive |
| `epssDetails` | `{probability: "0.00328", percentile: "0.55188", modelVersion}` (strings, 0–1) | EPSS |
| `riskScore` | 0–1000 | vendor priority |
| `malicious` | bool | **malicious package**: always top priority, never "propose" |
| `fixedIn`, `isUpgradable`, `upgradePath` | | already used for the deterministic bump |

Today kept: `id`, `from`, `upgradePath`, `isUpgradable`, `isPatchable` (in `raw`).
Source: Snyk's own sample reports in [snyk/snyk-to-html](https://github.com/snyk/snyk-to-html) `test/fixtures/`
(`test-report-with-reachability.json`, `test-exploit-maturity.json`, `test-report-with-risk-scores.json`).

### Snyk Code (`snyk code test --sarif`)

- `results[].codeFlows[].threadFlows[].locations[]`: the full source-to-sink path (file, line, column). **Seeds the
  exploit test.**
- `results[].properties.priorityScore` (0–1000) and `priorityScoreFactors[]` (e.g. `hotFileSource`, `fixExamples`).
- Rule `properties.exampleCommitFixes[]`: real fix commits for the rule. Useful context for the fix agent.

Source: `test-code-altoroj.json` in snyk/snyk-to-html.

### Semgrep (`semgrep scan --json`)

On each result's `extra`:

| Field | Values | Signal |
|---|---|---|
| `dataflow_trace` | `{taint_source, intermediate_vars[], taint_sink}` with locations and code (taint rules; needs `--dataflow-traces`) | taint path |
| `sca_info.reachable` | bool (being replaced by `kind`) | reachability |
| `sca_info.kind` | `DirectReachable`, `TransitiveReachable`, `TransitiveUnreachable`, `TransitiveUndetermined`, `LockfileOnlyMatch` | reachability + direct/transitive |
| `validation_state` | secrets only: whether the secret was confirmed live | secret validity (never re-tested by OpenFix) |
| `is_ignored` | bool (`nosemgrep`) | already suppressed in source |
| `metadata.confidence`, `likelihood`, `impact` | rule metadata (`HIGH`/`MEDIUM`/`LOW`) | scanner confidence |

Today kept: the whole result in `raw` (redacted) but **none of it is read**.
Source: Semgrep's output schema,
[semgrep-interfaces `semgrep_output_v1.atd`](https://github.com/semgrep/semgrep-interfaces/blob/main/semgrep_output_v1.atd).
With `--sarif --dataflow-traces`, traces appear as SARIF `codeFlows` instead.

### CodeQL and generic SARIF 2.1.0

- `results[].codeFlows`: present for path-problem queries (most CodeQL security queries). **Taint path.**
- Rule `properties.precision` (`very-high`, `high`, `medium`, `low`): scanner confidence.
- Rule `properties["security-severity"]`: already used for severity.
- `results[].rank` (0–100): relevance, where tools set it.
- `results[].suppressions[]`: **already suppressed in source**. Should be honoured, not re-triaged.
- `results[].baselineState` (`new`, `unchanged`, `updated`, `absent`): `absent` means the tool thinks it's gone.

Source: [GitHub: SARIF output of the CodeQL CLI](https://docs.github.com/en/code-security/reference/code-scanning/codeql/codeql-cli/sarif-output)
and [SARIF support for code scanning](https://docs.github.com/en/code-security/reference/code-scanning/sarif-files/sarif-support).

### GitHub code scanning alerts (REST)

- `most_recent_instance.classifications[]`: GitHub's own file classification: `source`, `generated`, `test`,
  `library`. **Free tier 0 `test_only` signal.**
- No taint path in the alerts API; for paths, ingest the SARIF instead (or fetch it from the analyses API).

Source: GitHub REST API description,
[github/rest-api-description](https://github.com/github/rest-api-description) (`code-scanning-alert-instance`).

### Dependabot alerts (REST)

| Field | Values | Signal |
|---|---|---|
| `reachability.verdict` | `reachable`, `unreachable`, `potentially_reachable`, `unavailable` | reachability |
| `dependency.scope` | `development`, `runtime` | **dev-only dependency** (tier 0) |
| `dependency.relationship` | `direct`, `transitive`, `unknown`, `inconclusive` | direct vs transitive |
| `security_advisory.epss` | `{percentage, percentile}`. The schema allows 0–100, but GitHub's own examples carry FIRST's raw 0–1 values (`0.00045`, `"0.16001e0"`) | EPSS (values above 1 are read as percentages) |
| `security_advisory.cvss_severities` | CVSS v3/v4 | severity |

Today kept: number, vulnerable range. Source: GitHub REST API description (`dependabot-alert`,
`dependency`, `security-advisory-epss`).

### OSV-Scanner (`--format json`)

- `results[].packages[].groups[].experimental_analysis`: map of vulnerability id →
  `{called: bool, unimportant: bool}`. Call analysis is on by default for Go (govulncheck), experimental for Rust
  and JARs. `called: false` → `unreachable` **only when analysis ran for that ecosystem**; otherwise `unknown`.
- `groups[].max_severity`: already used.

Source: OSV-Scanner models,
[google/osv-scanner `pkg/models/results.go`](https://github.com/google/osv-scanner/blob/main/pkg/models/results.go).

### Trivy (`--format json`)

- No reachability, exploit maturity or EPSS. Fill from CVErdict.
- `Status`: `fixed`, `affected`, `will_not_fix`, `fix_deferred`, `end_of_life`, `under_investigation`,
  `not_affected`, `unknown`. `will_not_fix` / `end_of_life` mean there's no version to bump to, so route to
  "propose" with that reason instead of failing the bump.
- `CVSS` per source (`nvd`, `ghsa`, `redhat`), `VendorSeverity`, `CweIDs`, `References`.

Source: [aquasecurity/trivy `pkg/types/vulnerability.go`](https://github.com/aquasecurity/trivy/blob/main/pkg/types/vulnerability.go),
[trivy-db `pkg/types/status.go`](https://github.com/aquasecurity/trivy-db/blob/main/pkg/types/status.go).

### Gitleaks

- `RuleID`, `File`, `StartLine`, `Commit`, `Fingerprint`, `Entropy`, `Tags`. No live-validity check.
- Policy default stays: secrets go to "rotate", never a model fix. OpenFix never tests a credential.

Source: [gitleaks `report/finding.go`](https://github.com/gitleaks/gitleaks/blob/master/report/finding.go).

## Normalised signals (what `Finding.signals` holds)

| Signal | Values | From |
|---|---|---|
| `taint_path` | ordered steps `{path, line, column?, snippet?}` | SARIF `codeFlows`, Semgrep `dataflow_trace` |
| `reachability` | `reachable` / `unreachable` / `unknown`, plus `source` | Snyk, Semgrep, Dependabot, OSV, tier 0 |
| `exploit_maturity` | `mature` / `poc` / `none` / `unknown` | Snyk, CVErdict `x.poc` |
| `known_exploited` | bool, plus source | CISA KEV, EU KEV, CIRCL, SSVC, vendor, via CVErdict |
| `epss` | `{probability 0–1, percentile 0–1, source}` (normalised) | Snyk, Dependabot, CVErdict |
| `vendor_priority` | 0–1 (normalised from 0–1000 or 0–100) + source | Snyk `riskScore` / `priorityScore`, SARIF `rank` (`-1` = unset) |
| `scanner_confidence` | `high` / `medium` / `low` | SARIF `precision`, Semgrep `metadata.confidence` |
| `dependency_scope` | `runtime` / `development` / `unknown` | Dependabot |
| `dependency_relationship` | `direct` / `transitive` / `unknown` | Dependabot, Semgrep `sca_info`, Snyk `from` |
| `file_class` | `source` / `test` / `example` / `docs` / `generated` / `library` | GitHub classifications, tier 0 paths |
| `imported` | bool: a direct dependency the project's code refers to | tier 0 (npm, Go) |
| `fix_status` | `available` / `no_fix` / `unknown` | Trivy `Status`, Snyk `fixedIn`, OSV ranges, Dependabot patched version |
| `secret_validity` | `valid` / `invalid` / `unknown` | Semgrep `validation_state` |
| `malicious` | bool | Snyk |
| `suppressed` | bool | SARIF `suppressions` (accepted only; Snyk Code ignores arrive here), Semgrep `is_ignored` |

Rules: unknown stays `unknown`, never `false`. Signals are **untrusted input** like the rest of the report, so they
inform priority and seed tests, but never dismiss a finding on their own.

## Gaps worth noting

- **Reachability is mostly for dependencies.** For first-party code, the taint path is the useful signal.
- **EPSS arrives as strings or numbers**, and Dependabot's schema allows 0–100 although real values are 0–1.
  OpenFix normalises to 0–1 on ingest.
- **Trivy and Gitleaks carry no priority signals**; CVErdict fills KEV, EPSS and PoC for any CVE.
- **TruffleHog** (not supported yet) reports whether a secret is verified live. Worth adding as an importer.

## Phase 1 build

1. ✅ `Finding.signals`, filled in all eight importers. Snyk mappings are tested against Snyk's own sample reports
   (`tests/fixtures/snyk`, Apache-2.0); the others against payloads shaped after each vendor's published schema.
   The taint path is also shown to the fix agent.
2. ✅ CVErdict data (exploited in the wild, exploit maturity, EPSS) by CVE, without sending a CVE ID. See
   [`../policy.md`](../policy.md#exploitation-evidence-cverdict).
3. ✅ Tier 0 checks (file class, dev-only, never imported), the new policy match keys and priority ordering.
   See [`../policy.md`](../policy.md#triage-signals), including `exploited`. `exposure` and `proven` follow with
   tiers 1 and 2.
