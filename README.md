<div align="center">

<img alt="OpenFix" src="docs/assets/logo-dark.svg" width="480">

**Turn scanner findings into verified fixes, with any model, under your policy.**

[![CI](https://github.com/markusweldon/openfix/actions/workflows/ci.yml/badge.svg)](https://github.com/markusweldon/openfix/actions/workflows/ci.yml) [![Python](https://img.shields.io/badge/python-3.10%2B-3776ab)](pyproject.toml) [![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE) [![Status: alpha](https://img.shields.io/badge/status-alpha-orange)](ROADMAP.md)

[Quick start](#quick-start) · [How it works](#how-it-works) · [Policy](#policy-as-code) · [Models](#bring-any-model) · [GitHub Action](#github-action) · [Docs](#documentation)

</div>

---

OpenFix reads the reports your scanners already produce: Semgrep, CodeQL, Snyk, Trivy, OSV-Scanner, Gitleaks, Dependabot, or anything that writes SARIF. A policy file decides which findings may be fixed. The model you choose writes a minimal patch in a throwaway checkout, and OpenFix then **checks the patch without trusting the model**. A fix only counts when the scanner, your tests and a new regression test all agree.

Before anything is fixed, OpenFix **triages**. Findings exploited in the wild, with a public exploit or a reachable path go first. Code that only lives in tests or docs, dev-only dependencies and packages you never import go last. With exploit tests on, a model can **prove** a finding is real before it's fixed, and that proof becomes the fix's regression test.

Every fix comes with a **receipt**: a signed, re-checkable record of what changed, why it was allowed, which model wrote it and what proved it works.

<br>

<img alt="OpenFix pipeline. Ingest: any scanner report is normalized. Policy: openfix.yaml decides autofix, propose or skip. Agent: any model edits a disposable worktree using policy-checked tools only. Verify: rescan, tests, regression test and optional review, independent of the agent. Ship: receipt.json, patch.diff, SARIF fixes and a draft PR." src="docs/assets/architecture-dark.svg" width="100%">

**Models propose. Code verifies.** The model writes the patch. Your scanner, your tests, a new regression test and OpenFix's own attack variants prove it, or it doesn't ship.

<br>

<img alt="OpenFix implementation. Scanners in: Snyk, Semgrep, GitHub CodeQL and Dependabot, Trivy, or any SARIF, plus openfix.yaml. OpenFix core: ingest.py, policy.py and engine.py hand each finding to a disposable git worktree (gitutil.py), where agent/loop.py talks to Claude, Gemini, OpenAI, Grok or Ollama through providers/ using tool calls only. verify.py then runs rescan, tests, regression test and review, using sandbox.py (Docker, no network) and scanners.py. Results out: receipt.json, patch.diff, openfix.sarif, summary.md and a GitHub draft pull request. Runs as a CLI or GitHub Action on Python 3.10+." src="docs/assets/implementation-dark.svg" width="100%">

<br>

<img alt="Terminal demo. Snyk Code found a command injection in /ping and Semgrep found a path traversal in readUserFile. One openfix fix command takes both reports. For each finding it shows rescan, tests and regression test passed, then verified, with a link to the draft pull request it opened. The demo then shows that pull request on GitHub, with the finding, the change and a table of passed checks. It ends on: 2 scanners in, 2 verified fixes out." src="docs/assets/demo-dark.gif" width="100%">

Demo example from <code>examples/vulnerable-app</code> with <a href="docs/demo/record.py"><code>docs/demo/record.py</code></a>. The model's tool calls are replayed so anyone can rerun it without an API key; Snyk Code, Semgrep, the tests and GitHub are real. The pull request in the demo is live: <a href="https://github.com/markusweldon/openfix-demo/pull/2">markusweldon/openfix-demo#2</a>. Waiting is sped up.

<br>

## Why OpenFix

<table>
<tr>
<td width="50%" valign="top">

### 🔌 Any model
Claude, OpenAI, Gemini, Grok, OpenRouter, Groq, DeepSeek, Mistral, Together, Fireworks, any OpenAI-compatible gateway, or a local model through Ollama, vLLM or LM Studio. Change it with one flag: `--model provider:model`.

</td>
<td width="50%" valign="top">

### ✅ Proof, not prose
Verification is a separate step. It never asks the model whether the fix worked. Findings that a fresh scan can't reproduce are dropped **before** any model is called, so stale results cost nothing.

</td>
</tr>
<tr>
<td valign="top">

### 📜 Policy as code
One YAML file decides what is auto-fixed, what only gets a proposed patch, and what is never sent to a model. It also sets change-size limits, protected paths, budgets, and which code may only be seen by local models.

</td>
<td valign="top">

### 🧱 A contained blast radius
The agent has no shell, no network and no git. It can read, search and edit files, run your tests and re-run the scanner, and every write is checked against the policy. Tests run in a Docker container with networking off. [Security model](docs/security-model.md)

</td>
</tr>
<tr>
<td valign="top">

### ⚙️ Deterministic when it can be
A vulnerable direct dependency is bumped to the lowest fixed version with no model involved. That is cheaper, faster and reproducible.

</td>
<td valign="top">

### 🧾 Fits your pipeline
CLI and GitHub Action. SARIF in and SARIF out (with `fixes[]`). in-toto receipts with optional Sigstore signing. Draft PRs for humans to review. It never merges anything.

</td>
</tr>
<tr>
<td valign="top">

### 🎯 Exploited first
Every CVE gets exploitation evidence (CISA KEV and other exploited lists, public exploits, EPSS) from [CVErdict](https://cverdict.dev)'s open data, without sending a CVE ID anywhere. Reachability and taint paths from your scanners are kept. The most urgent work goes first.

</td>
<td valign="top">

### 🧪 Proof it's real
Opt in and a model writes an exploit test before the fix. OpenFix checks that it fails on the original code for the right reason, marks the finding **proven exploitable**, and makes that test the fix's regression test. No proof never means dismissed.

</td>
</tr>
</table>

<img alt="OpenFix security model. Untrusted inputs: scanner reports, handled as data with secrets redacted; repository code, which may hold prompt injection or malicious tests; and model output, which can only call the listed tools. Inside a disposable git worktree, the model can read and search files, edit files, run tests and rescan, and submit or give up, but has no shell, network or git, no paths outside the checkout, no protected paths and no writes past size limits. Tests run in a Docker sandbox: no network, a fresh container per command, all capabilities dropped, no-new-privileges, memory, CPU and process limits, and your user id rather than root. The only way out: code verifies, then a draft PR for verified autofix findings, then a person merges. Secrets stay outside: API keys never enter the sandbox, the prompts or the receipts." src="docs/assets/security-dark.svg" width="100%">

## Quick start

```bash
pip install "openfix-cli[all]"        # or: uv tool install "openfix-cli[all]"
# from Node instead: npx openfix-cli <command>   (runs it through uvx; see packaging/npm)
export ANTHROPIC_API_KEY=...          # or OPENAI_API_KEY, GEMINI_API_KEY, XAI_API_KEY, ... (openfix providers)

semgrep scan --sarif -o semgrep.sarif # any scanner that writes SARIF or a supported JSON format
openfix plan semgrep.sarif            # what the policy will do with each finding; no model calls
openfix fix  semgrep.sarif            # fix, verify, and write receipts to .openfix/runs/<timestamp>/
```

Use a different model to write fixes than the one that reviews them, and open draft PRs for the fixes that pass:

```bash
openfix fix semgrep.sarif --model openai:gpt-5 --reviewer anthropic:claude-opus-5-5 --open-prs
```

<details>
<summary><b>Try it without an API key</b></summary>

<br>

The repository includes a deliberately vulnerable Node app, real Semgrep rules, and a recorded model session:

```bash
git clone https://github.com/markusweldon/openfix && cd openfix
pip install -e . semgrep
cd examples/vulnerable-app
openfix fix findings/semgrep.sarif --only path-traversal-path-join-var \
  --model scripted:demo/path-traversal.script.yaml --sandbox local
```

```text
→ [high] path-traversal-path-join-var src/files.js:11  [autofix via rule 'code findings']
  verified: all required checks passed (rescan, tests, regression_test)
```

CI runs this same flow on every push.

</details>

## How it works

| # | Stage | What happens |
|:-:|---|---|
| 1 | **Ingest** | Reports are detected and normalized into one finding model. Secret values are redacted and finding ids are sanitized, because reports are untrusted input. |
| 2 | **Triage** | Scanner signals are kept, free checks and exploitation evidence are added, and findings are ordered most urgent first. |
| 3 | **Policy** | The first matching rule in `openfix.yaml` decides `autofix`, `propose` or `skip`, and guards and budgets are applied. |
| 4 | **Reproduce** | A fresh scan of the original code must still report the finding. If it doesn't, the finding is dropped. With exploit tests on, a model also tries to prove it. |
| 5 | **Fix** | The model works in a disposable git worktree through a small set of policy-checked tools. Your checkout is never touched. |
| 6 | **Verify** | The checks below run independently of the agent. |
| 7 | **Ship** | OpenFix writes `patch.diff`, `receipt.json` and SARIF `fixes[]`. A verified `autofix` can become a draft PR. |

### The checks

<img alt="How OpenFix proves a fix. Each check runs on the original code and then on the patched code. Rescan: your scanner reports the finding before, and it is gone with nothing new after, so the fix removed the real finding. Tests: a baseline is recorded before, and the suite does no worse after. Regression test, the key check: the test the model wrote must fail on the original code and pass with the fix, so it really exercises the bug. Review, optional: a second model approves the diff. If every required check passes the fix is verified and can become a draft PR; if any fails you get the patch and evidence only. The model is never asked whether it worked." src="docs/assets/proof-dark.svg" width="100%">

| Check | What it proves |
|---|---|
| **Rescan** | The scanner reports the finding on the original code, **and** doesn't report it (or anything new) on the patched code. |
| **Tests** | Your test suite does no worse on the patched code than on the original. |
| **Regression test** | The test the agent added **fails on the original code and passes with the fix**, so it actually exercises the vulnerability. When an exploit test proved the finding, that test is the regression test, and the fix can't change it. |
| **Attack variants** | OpenFix, not the model, runs the standard bypasses for the weakness through that regression test: `....//` for path traversal, `$(…)` and newlines for command injection, `//host` for open redirects, `2130706433` for SSRF, and more. One that gets through fails the fix. [How it works](docs/receipts.md#attack-variants) |
| **Review** *(optional)* | A second model, ideally from another provider, reads the exact diff, looking for bypasses and behavior changes. |

### Triage

| Signal | Where it comes from |
|---|---|
| **Exploited in the wild**, exploit maturity, EPSS | Your scanner, then [CVErdict](https://cverdict.dev)'s open data for every CVE. Its tables are downloaded whole or by hash shard, so no CVE ID leaves your machine. `--offline` turns it off. |
| **Reachability**, taint path, fix status | Snyk, Semgrep, CodeQL, Trivy and SARIF, as reported. The taint path is handed to the model. |
| **Test, example, docs, generated or vendored code** | The file path. |
| **Dev-only dependency**, **never imported** | Your lockfile and manifests (npm, Python), and a search for imports (npm, Go). |
| **Proven exploitable** | An exploit test that fails on the original code, written by a model and checked by OpenFix (`triage: { exploit_tests: true }`). |

`openfix plan` lists findings most urgent first, with the reasons. Every signal is also a policy key, so you can write rules like `match: { exploited: true }` or `match: { proven: true }`. Signals set the order and feed your policy; they never dismiss a finding. Details: [docs/policy.md](docs/policy.md#triage-signals).

### OpenFix Bench

Verified should mean fixed. [OpenFix Bench](docs/bench.md) checks that it does. Each case is a small vulnerable project (or a known false positive) with hidden tests the model never sees. Exploit tests try several variants of the attack, and behaviour tests check that the project still works. The bench runs `openfix fix` on every case, then grades each outcome against the hidden tests.

```bash
openfix bench --model openai:gpt-5 --triage
openfix bench --compare .openfix/bench/*/results.json   # leaderboard across models
```

| Measure | |
|---|---|
| **Fixed** | Verified fixes the hidden tests agree with |
| **Wrongly accepted** | Verified fixes the hidden tests break |
| **False positives dismissed** | Known false positives the model called out instead of changing |
| **Cost per fix** | Spend per fix the hidden tests agree with |
| **Proved real** (`--triage`) | Real vulnerabilities an exploit test proved |

Built-in baselines (`bench:reference`, `bench:incomplete`, `bench:give-up`) need no API key. The incomplete baseline submits plausible fixes that block only the obvious attack. Before attack variants, 6 of its 8 fixes passed every OpenFix check. Now OpenFix rejects 7 of the 8, and the hidden tests agree. The last one, a blocklist around `pickle`, is why the bench still reports *wrongly accepted* next to *fixed*.

### The receipt

Each receipt is an [in-toto](https://in-toto.io) statement whose subject is the SHA-256 of `patch.diff`. It records the finding, the policy decision, the model and token cost, and the evidence for every check. Sign it with `--sign` (Sigstore cosign), and re-check it at any time:

```bash
openfix receipt verify .openfix/runs/<timestamp>/<finding-id> --repo .
```

<img alt="An OpenFix receipt. receipt.json is an in-toto Statement v1 holding: the subject, sha256 of patch.diff; the finding; the policy decision and the policy's hash; the base commit; the author model, turns and cost; and the checks with their commands, exit codes and output. An optional receipt.sigstore.json signature comes from --sign. openfix receipt verify re-checks that it is a valid statement, that patch.diff matches the digest, that the base commit exists, and that the patch still applies." src="docs/assets/receipt-dark.svg" width="100%">

## Policy as code

```yaml
# openfix.yaml (the first matching rule wins)
rules:
  - match: { category: [secrets] }
    action: skip                       # rotate credentials; don't just delete them from code
  - match: { exploited: true }
    action: autofix                    # exploited in the wild: straight to a draft PR once verified
  - match: { category: [sast], file_class: [test, example, docs] }
    action: propose                    # code that never ships goes to a human
  - match: { path: ["**/auth/**", "**/payment*/**"] }
    action: propose                    # patch + receipt for a human, no PR
  - match: { category: [sast, sca], min_severity: medium }
    action: autofix                    # draft PR when every required check passes
guards:
  max_files_changed: 4
  max_lines_changed: 200
  protected_paths: [".github/workflows/**", "**/.env*"]
models:
  author: anthropic:claude-opus-5-5
  reviewer: openai:gpt-5
  local_only_paths: ["services/payments/**"]   # this code is only ever sent to local models
budgets: { max_turns: 40, max_usd_per_fix: 3.0, max_usd_per_run: 25.0 }
verify:
  require: [rescan, tests, regression_test]
triage:
  exploit_tests: true                  # prove code findings with an exploit test first (off by default)
```

Run `openfix init` to write a starter file. Full reference: [docs/policy.md](docs/policy.md).

## Bring any model

| Provider | Example `--model` | Credential |
|---|---|---|
| Anthropic | `anthropic:claude-opus-5-5` | `ANTHROPIC_API_KEY` |
| OpenAI | `openai:gpt-5` | `OPENAI_API_KEY` |
| Google Gemini | `gemini:gemini-2.5-pro` | `GEMINI_API_KEY` |
| xAI Grok | `xai:grok-4` | `XAI_API_KEY` |
| OpenRouter, Groq, DeepSeek, Mistral, Together, Fireworks | `openrouter:<model>`, `groq:<model>`, … | `<PROVIDER>_API_KEY` |
| Any OpenAI-compatible gateway | `compat:<model>` | `OPENFIX_COMPAT_BASE_URL` |
| Local: Ollama, vLLM, LM Studio | `ollama:qwen2.5-coder:32b` | none |

Run `openfix providers` to see which credentials are set. Details: [docs/providers.md](docs/providers.md).

## GitHub Action

### Run it on a schedule

Put OpenFix on a schedule and it works as a remediation factory: your scanners' findings go in, and verified draft PRs come out. Nothing ships without proof, and a person still merges every fix. The workflow below runs every Monday at 06:00 UTC, and you can also start it by hand from the Actions tab. `max` caps how many findings one run attempts, and `max_usd_per_run` in [`openfix.yaml`](docs/policy.md) caps what a run can spend on the model.

<img alt="OpenFix on a schedule. 1 Schedule: cron every Monday, or run it by hand. 2 Scan: Snyk, Semgrep, CodeQL or Trivy write SARIF. 3 Fix and verify: policy decides, the model patches, code proves it, within max and max_usd_per_run. 4 Draft PRs: one per verified fix, with an evidence table and the receipt digest, never auto-merged. 5 You merge: your CI runs and a person reviews and decides. The next run updates the same PR branch instead of opening a duplicate. Every run uploads receipts, summary.md and openfix.sarif as a workflow artifact." src="docs/assets/schedule-dark.svg" width="100%">

```yaml
name: OpenFix
on:
  workflow_dispatch:
  schedule: [{ cron: "0 6 * * 1" }]
permissions:
  contents: write
  pull-requests: write
jobs:
  fix:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: pip install semgrep && semgrep scan --config p/default --sarif -o semgrep.sarif || true
      - uses: markusweldon/openfix@v0   # the latest 0.x release; pin @vX.Y.Z or a commit SHA if you prefer
        with:
          reports: semgrep.sarif
          model: anthropic:claude-opus-5-5
          reviewer: openai:gpt-5
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
```

Each verified autofix becomes a draft PR with an evidence table and the receipt digest. Receipts, `summary.md` and `openfix.sarif` are uploaded as a workflow artifact. Your CI still runs on the PR, and a person still merges it.

## Supported inputs

| Format | Sources |
|---|---|
| SARIF 2.1.0 | Semgrep, CodeQL, Snyk Code, Trivy, Checkov, Bandit, Gitleaks, … |
| Native JSON | Semgrep, Snyk Open Source, Trivy (vulnerabilities, misconfigurations, secrets), OSV-Scanner, Gitleaks |
| GitHub APIs | Code-scanning alerts, Dependabot alerts |
| OpenFix | [Findings JSON](docs/findings-format.md), for your own tools |

Formats are detected automatically. Pass several reports at once and duplicate findings are merged.

## Commands

| Command | |
|---|---|
| `openfix findings REPORT...` | Normalize and list findings (`--json` for OpenFix findings JSON) |
| `openfix plan REPORT...` | Show the policy decision and priority for each finding, most urgent first (`--offline` skips CVErdict) |
| `openfix fix REPORT...` | Fix, verify and write receipts: `--model`, `--reviewer`, `--only`, `--max`, `--require`, `--sandbox`, `--open-prs`, `--sign`, `--offline` |
| `openfix bench --model X` | [OpenFix Bench](docs/bench.md): fix every case in the corpus, grade each fix with hidden tests, report fixed, wrongly accepted and cost per fix (`--triage`, `--reviewer`, `--compare`, `--check`) |
| `openfix receipt verify DIR` | Re-check a receipt's digests and that its patch still applies |
| `openfix providers` | Supported providers and credential status |
| `openfix init` | Write a starter `openfix.yaml` |

`--repo` can point at a subdirectory of a monorepo. Findings, tests and scans are resolved relative to it, and patches are written relative to the repository root.

## Documentation

- [Policy reference](docs/policy.md)
- [Providers and models](docs/providers.md)
- [Verification and receipts](docs/receipts.md)
- [Security model](docs/security-model.md): what OpenFix protects against, and what it doesn't
- [Findings format](docs/findings-format.md)
- [OpenFix Bench](docs/bench.md): the corpus, the grading, and adding a case
- [Brand and diagrams](docs/brand/README.md): logo, colours, type, and the script that draws the images
- [Roadmap](ROADMAP.md)

## Status

OpenFix is **alpha**. The core pipeline (ingest, triage, policy, agent, verification, receipts and PRs) is implemented and tested end to end against real scanners and test suites. [OpenFix Bench](docs/bench.md) grades OpenFix's own verdicts against hidden tests, and attack variants catch fixes that block only the obvious attack. Next on the [roadmap](ROADMAP.md): published Bench results across models, grouped PRs, and an MCP server.

Issues and pull requests are welcome; start with [CONTRIBUTING.md](CONTRIBUTING.md). To report a vulnerability in OpenFix itself, see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)

<sub>Brand icons in the diagrams come from [Simple Icons](https://simpleicons.org) (CC0) and the [Semgrep repository](https://github.com/semgrep/semgrep). All trademarks belong to their owners, and their use here doesn't imply endorsement.</sub>
