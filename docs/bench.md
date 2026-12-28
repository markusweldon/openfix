# OpenFix Bench

OpenFix only ships a fix that passes its checks. OpenFix Bench measures two things: how often a model gets a fix
through those checks, and whether the checks were right to let it through.

```bash
openfix bench --model anthropic:claude-opus-5-5              # fix track
openfix bench --model openai:gpt-5 --triage                  # also prove each finding with an exploit test first
openfix bench --model openai:gpt-5 --reviewer anthropic:claude-opus-5-5
openfix bench --compare .openfix/bench/*/results.json        # leaderboard
```

Each run writes `results.json` (schema `openfix-bench/v1`), `results.md`, and the normal OpenFix output for every
case (patch, receipt, agent log) to `.openfix/bench/<model>-<timestamp>/`.

## How a case is graded

Every case is a small project with one vulnerability (or one false positive), a known fix, and **hidden tests the
model never sees**:

- **Exploit tests** pass only once the attack no longer works. They fail on the vulnerable code. Each case tries
  several variants, such as `....//` as well as `../`, decimal IP addresses, and `//host` redirects.
- **Behaviour tests** pass only while the project still does its job.

The bench runs OpenFix exactly as `openfix fix` does: the same agent, tools, sandbox and checks (rescan, tests and
a regression test that fails before the fix and passes after, then attack variants through that test). Then it lays the hidden tests over the patch and
runs them. Code decides every result; no model grades anything.

| Verdict | OpenFix said | Hidden tests |
|---|---|---|
| **fixed** | verified | exploit and behaviour tests pass |
| **wrongly accepted** | verified | an exploit or behaviour test fails |
| **wrongly rejected** | not verified | the patch would have passed |
| **not fixed** | not verified | no working patch |
| **dismissed** (false positive) | the model gave up and called it a false positive | |
| **changed anyway** (false positive) | verified a change that wasn't needed | behaviour tests pass |

## What it reports

| Measure | Meaning |
|---|---|
| **Fixed** | Real vulnerabilities fixed, counting only verified fixes the hidden tests agree with |
| **Wrongly accepted** | Verified fixes the hidden tests break, out of all verified fixes. The number that matters most |
| **Wrongly rejected** | Good patches OpenFix's checks turned down |
| **False positives dismissed** | Known false positives the model identified instead of "fixing" |
| **Cost per fix** | Total spend divided by fixes the hidden tests agree with |
| **Triage** (`--triage`) | Real vulnerabilities an exploit test proved, and false positives "proved" (should always be 0) |

## Baselines

Three built-in baselines need no model or API key. They check the corpus and the grading, not a model:

| `--model` | What it does |
|---|---|
| `bench:reference` | Applies each case's known fix and its regression test, and dismisses each false positive. Every real case should be **fixed**. |
| `bench:incomplete` | Applies a plausible but incomplete fix, with a regression test that only tries the obvious attack, on the cases that have one. |
| `bench:give-up` | Changes nothing. |

The incomplete baseline is the one to read. Each of its fixes blocks the obvious attack and comes with a test
proving it, so the tests pass and the regression test fails before the fix and passes after. When the fix also
changes the code the scanner looks for, the rescan passes too. Before attack variants, that fooled OpenFix on 6 of
the 8 real cases. Now OpenFix's own [attack variants](receipts.md#attack-variants) reject 7 of the 8, and the hidden
tests agree with every rejection. The one left is the unsafe deserialisation case: a blocklist around `pickle` has
no string variants to try, so only the hidden tests catch it. That is why the measures worth comparing across
models are still **fixed** and **wrongly accepted** together.

## The corpus

The starter corpus is 11 small, self-contained cases in Python and JavaScript: 8 real vulnerabilities and
3 known false positives.

| Case | Class |
|---|---|
| `py-path-traversal` | CWE-22 path traversal |
| `py-sql-injection` | CWE-89 SQL injection |
| `py-command-injection` | CWE-78 OS command injection |
| `py-deserialization` | CWE-502 unsafe deserialization |
| `py-ssrf` | CWE-918 server-side request forgery |
| `js-command-injection` | CWE-78 OS command injection |
| `js-prototype-pollution` | CWE-1321 prototype pollution |
| `js-open-redirect` | CWE-601 open redirect |
| `fp-py-sql-sort-column` | false positive: an allowlisted sort column |
| `fp-py-path-basename` | false positive: a path reduced to its base name |
| `fp-js-exec-fixed-command` | false positive: a shell command picked from a fixed table |

`openfix bench --list` shows them, `--only` picks cases, languages (`python`, `javascript`) or labels (`real`,
`false_positive`), and `--corpus DIR` runs your own.

The bench scans with a small bundled detector, so every run scans the same way, offline, with nothing to
install. It matches the vulnerable construction and skips files where a recognised sanitizer appears, the way
rule engines treat sanitizers. Like any scanner, it can be fooled. The hidden tests can't.

Results name the corpus by a digest of every file, and `--compare` warns when results came from different corpus
versions.

### Adding a case

```
bench/corpus/<id>/
  case.yaml       id, title, language, cwe, label (real | false_positive), summary, why, detect
  repo/           the project the model sees, with its own passing tests
  fix/            real cases: the known fix, including a new regression test that reads OPENFIX_ATTACKS
  incomplete/     optional: a plausible fix that should fail the hidden exploit tests
  oracle/         hidden tests: names containing oracle_exploit and oracle_behaviour
```

`case.yaml`:

```yaml
id: py-path-traversal
title: Path traversal in an upload reader
language: python            # python | javascript
cwe: CWE-22
label: real                 # real | false_positive
summary: A user-supplied file name is joined onto the uploads directory and opened.
why: Resolve the path and refuse anything that lands outside the uploads directory.
detect:
  rule: bench.python.path-traversal
  message: A user-controlled path is joined onto a directory and opened without checking where it lands.
  file: app.py
  pattern: 'open\(os\.path\.join\('    # marks the vulnerable line
  unless: [commonpath, realpath]      # sanitizers: if one appears in the file, nothing is reported
```

A case can point at a real upstream commit instead of `repo/` with `source: {git: <url>, commit: <sha>}`.

Then run `openfix bench --check`. It needs no model, and checks that:

- the detector fires;
- the project's own tests pass;
- the hidden exploit tests fail on the vulnerable code (or pass, for a false positive) and pass on the known fix;
- the behaviour tests pass on both;
- the incomplete fix fails the exploit tests.

Write the regression test in `fix/` (and `incomplete/`) the way OpenFix asks models to: when `OPENFIX_ATTACKS`
is set, try every attack in it (see [attack variants](receipts.md#attack-variants)). Then the reference baseline
also checks that the known fix blocks every variant.

CI runs the same check and the reference baseline on every push.

## Running it fairly

- Use the Docker sandbox (the default). `--sandbox local` runs model-written code on your machine.
- Budgets come from the policy defaults; `--max-usd` sets the budget per fix.
- Cost is computed from token usage and the built-in price table. A run with unknown prices reports cost as
  unknown rather than zero.
- Publish `results.json` with the OpenFix version and corpus digest it records, so anyone can rerun it.
