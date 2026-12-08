# Roadmap

## 0.7 (this release, alpha): attack variants

- **OpenFix attacks every fix itself.** For path traversal, command injection, SQL injection, SSRF, open redirect,
  prototype pollution and XSS, OpenFix keeps a fixed list of the standard bypasses (`....//`, `$(…)`, `//host`,
  `2130706433`, `constructor.prototype`, …) and runs them through the fix's regression test via `OPENFIX_ATTACKS`
- New check **`attack_variants`**, decided in code by three runs: a harmless input passes on the original code, the
  variants fail on the original code, and they all pass on the patched code. A variant that gets through fails the
  fix whatever `verify.require` says; add it to `require` to insist on it
- Models are told how to write a regression test OpenFix can vary, and get a **`try_attacks`** tool to test their fix
  against the variants before submitting. Exploit tests (tier 1) use the same format
- **Bench**: the incomplete baseline's fixes are now rejected on 7 of 8 real cases (6 of 8 were wrongly accepted
  before), with the hidden tests agreeing every time. The reference fixes block every variant. Unsafe
  deserialisation has no variants yet
- Receipts record the output of all three runs, so they show which variant got through

## 0.6 (alpha): OpenFix Bench

- **`openfix bench --model X`** runs `openfix fix` on every case of a corpus and grades each outcome with hidden
  exploit and behaviour tests the model never sees. It reports **fixed** (verified, and the hidden tests agree),
  **wrongly accepted** (verified, but the hidden tests break it), wrongly rejected, false positives dismissed, cost
  per fix and, with `--triage`, how many real bugs an exploit test proved
- A starter corpus of 11 cases in Python and JavaScript: 8 real vulnerabilities (path traversal, SQL injection,
  command injection, unsafe deserialization, SSRF, prototype pollution, open redirect) and 3 known false positives.
  Cases can also point at a real upstream commit
- Baselines that need no API key: `bench:reference` (the known fixes), `bench:incomplete` (plausible fixes that
  block only the obvious attack) and `bench:give-up`
- `--compare` builds a leaderboard from results files; `--check` validates a corpus without a model

## 0.5 (alpha): triage

- **Signals kept from every scanner**: reachability, taint paths, exploit maturity, EPSS, fix status, dependency
  scope, suppressions. The taint path is handed to the model
- **Free checks**, no model or network: test, example, docs, generated and vendored code; dev-only dependencies
  (npm, Python); direct dependencies the code never imports (npm, Go)
- **Exploitation evidence for every CVE** from CVErdict's open data (exploited in the wild, public exploits, EPSS),
  without sending a CVE ID; `--offline` to skip
- **Most urgent first**: `plan` and `fix` order findings by exploitation, severity and reachability, with reasons in
  `plan`, the summary and receipts
- **Exploit tests** (`triage.exploit_tests`, off by default): a model writes a test that proves the finding on the
  original code, OpenFix checks it, and it becomes the fix's locked regression test. Python and JavaScript/TypeScript
- New policy keys: `reachable`, `imported`, `scope`, `relationship`, `file_class`, `exploit`, `min_epss`,
  `exploited`, `proven`, `malicious`, `suppressed`
- New default rule: code findings only in tests, examples or docs are proposed, not auto-fixed
- Receipts and PR bodies get a triage section

## 0.4.1 (alpha)

- Also on npm as `openfix-cli`: `npx openfix-cli fix report.sarif` runs OpenFix through uvx or pipx, and each npm
  version runs the matching PyPI version
- One GitHub release publishes to PyPI and npm, both with trusted publishing
- Website at [openfix.dev](https://openfix.dev)
- No changes to the `openfix` command itself

## 0.4 (alpha)

- Published on PyPI as `openfix-cli`: `pip install openfix-cli` (the command is still `openfix`)
- One run can rescan with a different scanner per tool (`verify.scanner` as a mapping), e.g. Snyk Code and Semgrep
- Coloured terminal output: one line per finding, then its checks and outcome
- `--open-prs` reruns reuse the PR branch instead of failing

## 0.3 (alpha)

- Ingest SARIF, Semgrep, Snyk, Trivy, OSV-Scanner, Gitleaks, GitHub code scanning and Dependabot
- Policy as code: actions, guards, budgets, per-rule models, local-only paths
- Providers: Anthropic, OpenAI and every OpenAI-compatible API (xAI, OpenRouter, Groq, DeepSeek, Mistral, Together,
  Fireworks, Ollama, vLLM, LM Studio), Gemini, and a scripted provider
- Agent with policy-checked tools; Docker or local sandbox
- Verification: rescan before and after, tests, differential regression test, cross-model review
- Deterministic dependency upgrades (npm, pip)
- In-toto receipts, Sigstore signing, `receipt verify`, SARIF output with `fixes[]`
- GitHub draft PRs and a composite GitHub Action; monorepo project directories

## Next

1. **Bench results and a bigger corpus.** Publish runs across providers as a leaderboard on openfix.dev. Grow the
   corpus with real upstream vulnerable commits and their published fixes, and with Go and Java cases.
2. **Grouping.** One PR per package or per root cause, and de-duplication of the same root cause across findings.
3. **MCP server.** Expose `plan`, `fix` and `receipt verify` as MCP tools, so any agent host can request a verified
   fix.
4. **More attack variants**: deserialisation, XXE, SSTI and header injection; variants a second model writes for the
   specific code, kept only when they fail on the original; Go and Java test formats.
5. **More triage**: a read-only evidence review for findings no exploit test could prove; proving a false positive by
   removing the guard that blocks it; verdicts that expire when the code changes; exploit tests for Go and Java.
6. **GitLab and Bitbucket** merge requests; SARIF upload back to GitHub code scanning.
7. **More deterministic fixers**: lockfile-aware upgrades for pnpm/yarn, Go modules, Maven/Gradle, Cargo, and
   transitive overrides.
8. **Stronger isolation**: gVisor or Firecracker runners, and an egress allowlist for the setup step.
9. **Exploit-oriented validation against a running app**: optional dynamic checks (a generated proof-of-concept
   request against a test server) for web vulnerability classes, beyond today's exploit tests in the test suite.
