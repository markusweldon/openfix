# Roadmap

## 0.4.1 (this release, alpha)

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

1. **OpenFix Bench.** A public corpus of real vulnerable commits with known fixes, plus `openfix bench --model X`,
   reporting the *verified* fix rate, cost per verified fix, and how often a fix was wrongly accepted. Published as
   a leaderboard across providers.
2. **MCP server.** Expose `plan`, `fix` and `receipt verify` as MCP tools, so any agent host can request a verified
   fix.
3. **GitLab and Bitbucket** merge requests; SARIF upload back to GitHub code scanning.
4. **More deterministic fixers**: lockfile-aware upgrades for pnpm/yarn, Go modules, Maven/Gradle, Cargo, and
   transitive overrides.
5. **Grouping.** One PR per rule or per package, and de-duplication of the same root cause across findings.
6. **Stronger isolation**: gVisor or Firecracker runners, and an egress allowlist for the setup step.
7. **Exploit-oriented validation**: optional dynamic checks (a generated proof-of-concept request against a test
   server) for web vulnerability classes.
