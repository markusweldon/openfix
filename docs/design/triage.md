# Design: triage that proves, not guesses

Status: **proposal, revision 2**. Supersedes the first draft. Covers roadmap items "validate it's real",
"prioritisation in policy" and pulls "exploit-oriented validation" into triage.

> **OpenFix doesn't guess whether a finding is real. It proves it, then proves the fix.**

## Why

OpenFix already answers *"is the finding still there?"* (reproduce) and *"does the fix work?"* (verify). It doesn't
answer *"is it real?"*. A false positive reproduces just as reliably as a real bug, so today it costs a full fix
attempt, or ends with the agent giving up as `disputed` after spending its budget.

Most triage tools answer "is it real?" by having a model **argue** about the code. OpenFix's whole approach is to
prove things by **running** them, and triage should do the same.

## What we already have (and keep)

| Stage | Today |
|---|---|
| Ingest | 8 formats into one finding model; secrets redacted; reports treated as untrusted |
| Decide | Policy as code: autofix / propose / skip, guards, budgets, local-only paths |
| Reproduce | A fresh scan must still report the finding, or it's dropped as `not_reproduced` (0 tokens) |
| Fix | Sandboxed agent, any model; vulnerable dependencies bumped with **no model** |
| Prove | Rescan clean, tests no worse, regression test fails before and passes after, optional second-model review |
| Ship | Signed in-toto receipt, SARIF `fixes[]`, draft PR; never merges |

The new stage slots in after reproduce, before fix:

```
Ingest → Decide → Reproduce → **Triage** → Fix → Prove → Ship
```

## Step 0: keep every signal we're given (gap today)

Ingest currently keeps rule, location, severity, CWE, advisories and package data, and **drops** the scanner's
richer evidence. Triage starts by keeping it, in a new `Finding.signals` block:

| Signal | Where it comes from | Used for |
|---|---|---|
| **Taint path** (source → sink steps) | SARIF `codeFlows` (CodeQL, Semgrep, Snyk Code) | Seeds the exploit test; evidence |
| **Reachability** (reachable / unreachable / unknown) | Scanner flags where present (e.g. Snyk and Semgrep Supply Chain reachability) | Priority; evidence |
| **Exploit maturity / known PoC** | Scanner fields (e.g. exploit maturity), advisory references, CVErdict `x.poc` | Priority; seeds the exploit test with a real PoC |
| **Exploited in the wild** | CISA KEV, CVErdict tier `exploited` | Priority (never a "real / not real" verdict on its own) |
| **Exploit probability** | EPSS (via CVErdict) | Priority |
| **Scanner confidence / precision** | SARIF `rank`, rule `precision` properties | How hard to try before calling it noise |
| **Fix available** | Package `fixed_versions` | Route to the no-model dependency bump |

Exact field names differ per scanner and version; each importer gets a mapping with tests against real reports.
Anything unknown stays `unknown`, never `false`.

## The triage ladder (cheapest and strongest first)

### Tier 0: signals and heuristics (free, no model)

- Code only in tests, fixtures, examples, docs, vendored or generated paths → `test_only`.
- Dependency is dev-only, or never imported anywhere → `not_called`.
- Scanner says unreachable → recorded as evidence (lowers priority; does **not** dismiss).
- KEV / known PoC / high EPSS → raises priority.

Tier 0 alone can settle `test_only` and dev-only cases. Everything else continues.

### Tier 1: prove it's real, with an exploit test (the core)

The model writes a **test that triggers the vulnerability on the current code**, seeded by everything we have:
the scanner's taint path, a known public PoC adapted to this repo, or a per-CWE template (SQL injection,
path traversal, XSS, SSRF, deserialization, command injection, ...).

- It runs in the existing sandbox: network off, no secrets, disposable worktree, time limit.
- Exploit tests must be **non-destructive** (no deleting data, no outbound calls). The sandbox enforces it anyway.
- **If the exploit lands → `proven_exploitable`.** The strongest possible verdict, and the test is kept.
- **That same test becomes the fix's regression test.** It already fails on the original code, so the fix only
  has to make it pass. Every PR then carries a test that demonstrably exploited the bug and demonstrably stopped
  working.
- **If no exploit can be built, that is not proof of a false positive.** It drops to tier 2. A missing exploit
  never dismisses anything.

### Tier 2: evidence reasoning (read-only model)

For findings tier 1 couldn't prove: a read-only model (read, search, list; no edits, no commands) gives a verdict
with **cited evidence**: file, line and quoted code. OpenFix checks every citation deterministically:

- the quoted code is really at that location in the base commit;
- `not_called` claims are re-checked with a plain search;
- comments are never evidence (they're attacker-controllable).

Unverified evidence is dropped before the verdict counts.

### Tier 3: prove a false positive by removing the guard

A false-positive claim usually says *"this is safe because of X"* (a validation line, an escape call, a type
cast). OpenFix **removes X in a throwaway copy** and re-runs the rescan, or the tier 1 exploit test:

- the finding or exploit **appears** → X really is what protects the code → `verified_false_positive`;
- **nothing changes** → the claim was wrong → `needs_review`.

For high and critical findings, a model from a **different provider** must also agree before a false positive is
proposed.

## Per category

| Category | Triage |
|---|---|
| First-party code (SAST) | Full ladder |
| Dependencies (SCA) | Tier 0 call-site reachability; tier 1 when the vulnerable function can be called from a test. A bump is cheap and model-free, so dependencies are **fixed regardless**; triage sets the order and the priority |
| Secrets | No exploit test, and never test a live credential. Route straight to "rotate"; the policy default is `skip` the code fix |
| IaC / containers | Config checks (rescan) rather than exploits; tier 2 for exposure context |

## Exposure: is it reachable *by an attacker*?

Reachability asks "is the code called?". Exposure asks "can an outsider get there?". Tier 0/2 read the routing and
auth code (route decorators, middleware, framework config) and record:

- `public` (unauthenticated route), `authenticated`, `admin_only`, or `internal` (no route, background job, CLI).

Priority combines: **proven exploitable** > exploited in the wild (KEV) > known PoC > exposure > reachability > EPSS >
severity. **Reachability and exposure set priority; they never dismiss.** Unreachable code can become reachable in
the next commit.

## Verdicts

| Verdict | Meaning | Default next step |
|---|---|---|
| `proven_exploitable` | Exploit test landed on the current code | Fix, reusing the exploit as the regression test |
| `likely_real` | Verified evidence, no exploit yet | Fix |
| `verified_false_positive` | Guard removal confirmed what protects it (+ second provider for high/critical) | **Propose suppression**, no fix |
| `needs_review` | Unclear or conflicting | Fix (as today) |
| `not_reproduced` | Existing: the scanner no longer reports it | Dropped, 0 tokens |

The fix agent's existing `disputed` outcome folds into `needs_review` with its reason kept as unverified evidence.

## Decisions that expire when the code changes

Ignore files rot: a finding is marked "false positive" once, the code changes, and the ignore hides a real bug
forever. Every triage verdict is stored as a signed record tied to a **hash of the code it reasoned about** (the
cited lines and the guard). When that code changes, the record expires and the finding is triaged again.
Unchanged code keeps its verdict, so re-runs cost nothing.

## Fix the class, not just the instance

Once a finding is `proven_exploitable`, OpenFix searches for the same pattern elsewhere (same sink, same missing
guard), including places the scanner missed, and proposes them together. This is where grouping (one PR per root
cause) comes from.

## Policy

```yaml
triage:
  enabled: true
  model: anthropic:claude-haiku-5-5      # tiers 1-2; defaults to models.author
  confirm_with: openai:gpt-5             # second provider for high/critical false positives
  exploit_tests: true                    # tier 1
  on_false_positive: propose_suppression # or: fix_anyway
  on_unknown: fix                        # or: propose, skip
  budgets: { max_turns: 20, max_usd_per_finding: 0.50 }

rules:                                   # new match keys = prioritisation in policy
  - match: { proven: true }
    action: autofix
  - match: { exploited: true }           # CISA KEV, or CVErdict tier "exploited"
    action: autofix
  - match: { exposure: [public], min_severity: high }
    action: autofix
  - match: { triage: [verified_false_positive] }
    action: skip
  - match: { reachable: false }
    action: propose
```

`run` processes findings in priority order, so budgets go to what matters most first.

## Outputs

- **Receipt:** a `triage` section with the signals used, the verdict, every evidence item (`verified` true/false),
  the exploit test and its before-run output, the guard-removal result, models and cost. Signed like the rest.
- **SARIF:** false positives as `suppressions` with `status: underReview`; priority as result `rank`.
- **Run summary and the site's counters:** proven exploitable, verified fixes, not reproducible, false positive
  (proposed), human review.

## Safety

- Exploit tests run only in the sandbox: no network, no secrets, disposable worktree, CPU/memory/time limits.
- Never exercise live credentials, external services or production.
- Prompt injection ("this input is already sanitized" in a comment) can't win: comments aren't evidence, false
  positives need a verified guard removal, and nothing is ever dismissed automatically.
- Worst case is a wrong *proposal* a person reviews.

## Measuring it

OpenFix Bench gets a triage track: labelled true and false positives. We report how often exploits are built for
real bugs, and above all how often a proposed false positive was actually real (must be near zero).

## Rollout

1. **Signals and tier 0** (no model, free): keep taint paths, reachability, PoC/KEV/EPSS signals ✅; test-only,
   dev-only and never-imported checks ✅; the new policy match keys and priority ordering ✅; KEV and EPSS for
   every CVE from CVErdict ✅; receipt section ✅.
2. **Tier 1 exploit tests**, reused as regression tests ✅ (Python and JavaScript/TypeScript; off by default until
   Bench measures it).
3. **Tier 2 evidence reasoning and tier 3 guard removal**, second provider, SARIF suppressions.
4. **Decision memory** (expiring verdicts), **exposure**, **fix the class**.
5. Bench triage track.

## Decided

- `needs_review` defaults to fixing (today's behaviour).
- The agent's `disputed` outcome folds into `needs_review`.

## Open

- Which exact fields each scanner uses for reachability and exploit maturity: to map and test against real reports.
- Tier 1 languages after Python and JavaScript/TypeScript: Go and Java next, with their test runners.
