# Roadmap

## 0.5 (this release, alpha): triage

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

1. **OpenFix Bench.** A public corpus of real vulnerable commits with known fixes, plus known false positives, and
   `openfix bench --model X`. It reports the *verified* fix rate, cost per verified fix, how often a fix was wrongly
   accepted, and a triage track: how often exploit tests prove real bugs, and how often a finding called doubtful
   was real. Published as a leaderboard across providers.
2. **Grouping.** One PR per package or per root cause, and de-duplication of the same root cause across findings.
3. **MCP server.** Expose `plan`, `fix` and `receipt verify` as MCP tools, so any agent host can request a verified
   fix.
4. **More triage**: a read-only evidence review for findings no exploit test could prove; proving a false positive by
   removing the guard that blocks it; verdicts that expire when the code changes; exploit tests for Go and Java.
5. **GitLab and Bitbucket** merge requests; SARIF upload back to GitHub code scanning.
6. **More deterministic fixers**: lockfile-aware upgrades for pnpm/yarn, Go modules, Maven/Gradle, Cargo, and
   transitive overrides.
7. **Stronger isolation**: gVisor or Firecracker runners, and an egress allowlist for the setup step.
8. **Exploit-oriented validation against a running app**: optional dynamic checks (a generated proof-of-concept
   request against a test server) for web vulnerability classes, beyond today's exploit tests in the test suite.
