# Design: the triage stage

Status: **proposal**. Roadmap item: "Validate it's real" (and the policy hooks for prioritisation).

## Why

OpenFix today answers *"is the finding still there?"* (the reproduce rescan) and *"does the fix work?"* (verify).
It doesn't answer *"is the finding real?"*. A false positive reproduces just as reliably as a real bug, so today it
either costs a full fix attempt (and an unnecessary patch) or ends with the agent giving up as `disputed` after
spending its budget.

Security backlogs are mostly noise. A remediation tool that can tell signal from noise, **with evidence a person can
check**, saves more time than one that only fixes faster.

## Goals

1. Before any fix is attempted, decide whether each reproduced finding is real, with cited evidence.
2. Spend no fix tokens on findings that are very likely false positives.
3. Never dismiss a finding silently. A false-positive verdict is a **proposal** with a receipt; a person decides.
4. Feed prioritisation: reachability and exploit signals become inputs to policy.

## Non-goals

- Building a call-graph or taint engine. Scanners already do this better; we consume what they report.
- Runtime reachability (is the code loaded in production). Out of scope for a CI tool.
- Auto-closing or auto-suppressing anything.

## Where it sits

```
Ingest → Decide (policy) → Reproduce → **Triage** → Fix → Prove → Ship
```

Triage runs after reproduce (cheapest first: a stale finding never reaches triage) and before fix (so a false
positive never reaches a model that writes code).

## Verdicts

| Verdict | Meaning | Default next step |
|---|---|---|
| `true_positive` | Evidence shows untrusted input reaches the sink, or the vulnerable function is called | Fix |
| `likely_true_positive` | Partial evidence, nothing contradicts it | Fix |
| `false_positive` | Evidence shows it can't be exploited as reported | **Propose suppression**, no fix |
| `needs_review` | Conflicting or insufficient evidence | Follow `triage.on_unknown` (default: fix) |

A verdict always comes with `confidence` (low, medium, high) and a list of evidence items.

## Evidence (the important part)

Triage follows the same rule as verification: **the model is never trusted on its word.** Every claim must cite
code, and OpenFix checks the citation deterministically before the verdict counts.

```json
{
  "kind": "sanitizer",
  "claim": "The id is cast to int before it reaches the query",
  "path": "api/users.py",
  "line": 41,
  "quote": "user_id = int(request.args[\"id\"])",
  "verified": true
}
```

Kinds:

| Kind | Supports | Example |
|---|---|---|
| `source` | true positive | untrusted input enters here (request param, env, file) |
| `sink` | true positive | the dangerous call the scanner flagged |
| `path` | true positive | a step from source to sink (SARIF `codeFlows` give these for free) |
| `call_site` | true positive (dependencies) | our code calls the vulnerable function of the package |
| `sanitizer` | false positive | validation or escaping on every path to the sink |
| `not_called` | false positive (dependencies) | the vulnerable function is never imported or called |
| `test_only` | false positive | the code is only in tests, fixtures, examples or docs |
| `dead_code` | false positive | the code is unreachable from any entry point |
| `guarded` | false positive | config or feature flag makes the path impossible |

**Evidence checks** (deterministic, before a verdict is accepted):

- The cited file exists at the base commit, and the quoted text is actually at (or within a few lines of) the cited
  line. Evidence that fails this is dropped and recorded as `verified: false`.
- `not_called` claims are re-checked with a plain search for imports and call sites of the package or function.
  If the search finds a call, the claim is dropped.
- A `false_positive` verdict needs **at least one verified evidence item** and no verified evidence for a true
  positive. Otherwise it becomes `needs_review`.

## How it decides: three tiers, cheapest first

**Tier 1: no model (free)**

- Path matches tests, fixtures, examples, vendored or generated code → `test_only` evidence.
- Dependency findings: the package is a dev-only dependency, or is never imported anywhere → `not_called`.
- The scanner already reports reachability (for example a reachability flag in SARIF properties, or `codeFlows`
  with a full source-to-sink path) → `path` / `not_called` evidence, mapped per importer.
- CVErdict says the CVE is in CISA KEV or has a public exploit → recorded as a priority signal (not a verdict).

If tier 1 is conclusive (e.g. test-only code with high confidence), stop here.

**Tier 2: a triage model (cheap, read-only)**

- A separate, usually cheaper model (`triage.model`) with **read-only tools only**: `read_file`, `search`,
  `list_files`. No edits, no commands, no network.
- Small budget (default 15 turns, $0.30 per finding).
- It must answer in a fixed schema: verdict, confidence, evidence list. Free-text reasoning is kept in the log but
  never decides anything.

**Tier 3: a second opinion for false positives**

- A `false_positive` verdict on a high or critical finding is only accepted if a model from a **different provider**
  (`triage.confirm_with`) independently agrees from the same evidence. Disagreement → `needs_review`.

## Policy

New `triage` block, all optional:

```yaml
triage:
  enabled: true
  model: anthropic:claude-haiku-5-5      # defaults to models.author
  confirm_with: openai:gpt-5             # second opinion for high/critical false positives
  on_false_positive: propose_suppression # or: fix_anyway
  on_unknown: fix                        # or: propose, skip
  budgets: { max_turns: 15, max_usd_per_finding: 0.30 }
```

New `match` keys, so rules can use triage and priority signals (this is the "prioritisation in policy" item):

```yaml
rules:
  - match: { exploited: true }                 # CISA KEV, or CVErdict tier "exploited"
    action: autofix
  - match: { triage: [false_positive] }
    action: skip
  - match: { reachable: false, min_severity: high }
    action: propose
```

`reachable` is `true`, `false` or unknown, from tier 1 and tier 2 evidence. Unknown never matches `false`.

## Outputs

- **New outcome statuses:** `false_positive_proposed` and `needs_review`, next to the existing `not_reproduced`,
  `verified`, etc. The run summary and the site's counters get a matching column.
- **Receipt:** a `triage` section with the verdict, confidence, every evidence item (with `verified`), the triage
  model, its cost and the second opinion if any. Signed like the rest of the receipt.
- **SARIF out:** a false-positive proposal is written as a SARIF `suppressions` entry with `status: underReview`
  and the evidence as justification, so code-scanning UIs show it as *proposed*, not dismissed.
- **PR or issue comment (optional):** for teams that want a person to confirm in GitHub.

## Safety

Triage reads attacker-controllable text (code, comments, scanner messages). The main risk is **prompt injection
arguing a real bug is safe**, e.g. a comment saying `// this input is already sanitized`.

- Evidence must be code that exists and does what it claims; comments are never accepted as evidence.
- `false_positive` needs verified evidence and, for high/critical, a second provider's agreement.
- Nothing is ever dismissed automatically; the worst case is a wrong *proposal* that a person reviews.
- The triage model has no write or execute tools.

## How we'll know it works

OpenFix Bench (roadmap) gets a triage track: a labelled set of true and false positives. We report precision of
`false_positive` (how often a proposed suppression was wrong, which must be very low) and how many fix attempts it
saved.

## Rollout

1. **Phase 1, no model:** tier 1 heuristics, SARIF `codeFlows` and reachability flags, import/call-site search,
   `reachable` and `exploited` match keys, receipt section. Useful on its own and free.
2. **Phase 2:** the tier 2 triage model with the evidence schema and deterministic evidence checks.
3. **Phase 3:** second opinion, SARIF suppressions, PR/issue comments, Bench triage track.

## Open questions

- Should `needs_review` default to fixing (current proposal) or proposing? Fixing keeps today's behaviour.
- Which scanner fields carry reachability today, per importer? To be mapped and tested against real reports.
- Do we merge the fix agent's existing `disputed` status into `false_positive_proposed`? Proposed: yes, with the
  agent's reason recorded as unverified evidence.
