# Snyk sample reports

These are Snyk's own sample reports from [snyk/snyk-to-html](https://github.com/snyk/snyk-to-html)
(`test/fixtures/`), licensed under the Apache License 2.0. OpenFix uses them to test that the Snyk importers read
the fields Snyk really emits.

- `test-report-with-reachability.json`, `test-exploit-maturity.json`, `test-report-with-risk-scores.json`: copied
  unchanged.
- `test-code-altoroj.json`, `test-code-consistent-ignores.json`: trimmed to two results each and the rules they
  reference, with each rule's `exampleCommitFixes` cut to one entry. In the ignores file, the ignoring user's name
  and email are replaced with placeholders.
