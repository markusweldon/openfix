# Verification and receipts

## How a fix is verified

For every finding the policy doesn't skip, OpenFix creates a disposable `git worktree` of the current commit. Your
working tree is never modified. Then:

1. **Baseline.** The scanner runs on the original code. If it doesn't reproduce the finding and `rescan` is required,
   the finding is marked `not_reproduced` and **no model is called**. The test suite runs on the original code to
   record whether it was already failing.
   With [exploit tests](policy.md#exploit-tests-tier-1) on, a model first tries to write a test that proves a code
   finding on the original code. A proven test is handed to the fix as its regression test, which the fix may not
   change.
2. **Fix.** A direct dependency upgrade is applied deterministically when possible. Otherwise the agent works through
   a small set of tools: `list_files`, `read_file`, `search`, `edit_file`, `write_file`, `run_tests`, `try_attacks`,
   `rescan`, `submit` and `give_up`.
3. **Guards.** The exact patch is re-checked against the policy limits.
4. **Checks** on the patched code:

| Check | `passed` | `failed` | `inconclusive` / `not_run` |
|---|---|---|---|
| `rescan` | reproduced before, absent after | still reported after the patch | not reproduced before, or scanner unavailable |
| `tests` | suite passes after the patch | fails after, passed before | already failed before, or no test command |
| `regression_test` | the new test fails on the original code and the suite passes with the fix | the test passes on the original code (it proves nothing) | no new test, or the suite already failed |
| `attack_variants` | every known variant of the attack is blocked by the patched code | a variant still gets through | no variants for this weakness, no passing regression test, or the test doesn't read `OPENFIX_ATTACKS` |
| `review` | the reviewer approves and says the root cause is fixed | the reviewer requests changes | no reviewer, or no valid verdict |

### Attack variants

A regression test written by the model only tries the attack the model thought of. A fix that strips `../` once
passes it, while `....//` still escapes. So OpenFix tries the standard bypasses itself, through the model's test.

For each weakness class it covers, OpenFix keeps a fixed list of variants:

| Class | CWE | Variants include |
|---|---|---|
| Path traversal | 22, 23, 36, 73 | `....//`, `..././`, encoded `..%2f`, backslashes, an absolute path |
| OS command injection | 77, 78, 88 | `;`, `&&`, `\|\|`, `\|`, `$(…)`, backticks, a newline, `${IFS}`, quote breaking |
| SQL injection | 89, 564 | `' OR '1'='1`, comments, backslash-escaped quotes, double quotes, parentheses |
| SSRF | 918 | `127.1`, `2130706433`, `0x7f000001`, octal, `[::1]`, IPv4-mapped IPv6, `localhost`, link-local |
| Open redirect | 601 | `//host`, `///host`, `/\host`, `\\host`, a tab inside `//` |
| Prototype pollution | 1321 | `__proto__`, `constructor.prototype`, nested, a `\u005f`-escaped key |
| Cross-site scripting | 79, 80 | event handlers, mixed case, nested tags, `javascript:` URLs |

The model is asked to write its regression test so that, when the `OPENFIX_ATTACKS` environment variable is set, it
reads a JSON list of attack strings from it, fills in its own placeholders (such as `{target}` or `{marker}`) and
asserts, for every one, that the attack's effect did not happen. It can run them with the `try_attacks` tool. For
example:

```python
ATTACKS = json.loads(os.environ.get("OPENFIX_ATTACKS") or '["../secret.txt"]')

@pytest.mark.parametrize("attack", [a.replace("{target}", "secret.txt") for a in ATTACKS])
def test_files_outside_uploads_are_never_read(attack):
    try:
        leaked = read_upload(attack)
    except OSError:
        leaked = ""
    assert SECRET not in leaked, attack
```

Then three runs decide, in code:

1. **Original code, one harmless input:** the test must pass. Otherwise it doesn't judge the attack's effect (for
   example, it demands an error for every input), and the result is `inconclusive`.
2. **Original code, every variant:** the test must fail. Otherwise the variants don't reach the vulnerability
   through this test, and the result is `inconclusive`.
3. **Patched code, every variant:** the test must pass. If it fails, a known bypass still works: `failed`.

A failed `attack_variants` check fails the fix whether or not it is in `verify.require`. Add it to `require` to also
refuse fixes whose test doesn't take part. The receipt keeps the output of all three runs, so it shows which
variant got through. Classes without string payloads, such as unsafe deserialisation, have no variants yet: the
check reports `not_run` and OpenFix Bench's hidden tests remain the backstop.

Matching a finding across the patch follows line moves: the original line number is mapped through the diff, so a
finding is still recognized after code around it changes.

5. **Status.** `verified` if every required check passed, `failed` if any check failed, otherwise `unverified`.

## Output

```
.openfix/runs/20261104T175402Z/
  summary.json  summary.md  openfix.sarif        # whole run; SARIF includes fixes[] for each patch
  of-d648afa68ad0/
    patch.diff        # exact change, relative to the repository root
    receipt.json      # in-toto Statement v1, subject = sha256(patch.diff)
    pr-body.md        # the pull request description
    agent-log.json    # every tool call (arguments truncated), refusals, token usage
    exploit-log.json  # the exploit stage's tool calls, when tier 1 ran
    exploit/          # the exploit test that proved the finding, when one did
```

## Receipt format

```json
{
  "_type": "https://in-toto.io/Statement/v1",
  "subject": [{ "name": "patch.diff", "digest": { "sha256": "36cd2f68..." } }],
  "predicateType": "https://github.com/markusweldon/openfix/receipt/v1",
  "predicate": {
    "status": "verified",
    "finding": { "tool": "Semgrep OSS", "rule_id": "path-traversal-path-join-var", "...": "..." },
    "policy": { "decision": { "action": "autofix", "rule": "code findings", "...": "..." }, "policy_sha256": "..." },
    "repository": { "base_commit": "9b3f760c..." },
    "patch": { "sha256": "36cd2f68...", "files": [{ "path": "src/files.js", "added": 5, "removed": 2 }] },
    "fixer": "agent",
    "author": { "model": "anthropic:claude-opus-5-5", "turns": 9, "usage": { "...": "..." }, "cost_usd": 0.41 },
    "triage": {
      "verdict": "proven_exploitable",
      "exploit": { "test": "test/files.exploit.test.js", "attack": "GET /files?name=../../etc/passwd", "...": "..." },
      "confirmed_by_fix": true
    },
    "checks": [{ "name": "rescan", "status": "passed", "detail": "...", "evidence": { "...": "..." } }]
  }
}
```

`triage` is present when tier 1 ran. `verdict` is `proven_exploitable` or `needs_review`; `exploit` records the
model, turns, cost, the test and OpenFix's own check of it (`evidence`, `reason`); `confirmed_by_fix` is true when
the fix made that same test pass; `policy` appears when the proof changed the policy decision.

Evidence includes the commands that were run, their exit codes and durations, and the tail of their output, with
credentials redacted.

## Verifying and signing

```bash
openfix receipt verify .openfix/runs/<run>/<finding> --repo .
```

This checks the statement type, that `patch.diff` matches the subject digest and the predicate, that the base commit
exists, and that the patch still applies.

With `--sign`, OpenFix calls `cosign sign-blob --bundle` on the receipt (keyless Sigstore in CI) and writes
`receipt.sigstore.json`. Verify it with `cosign verify-blob --bundle ...` and the identity of the workflow that
signed it.
