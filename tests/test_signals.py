"""Finding.signals: the triage evidence each scanner already reports.

Snyk cases use Snyk's own sample reports (tests/fixtures/snyk, from snyk/snyk-to-html, Apache-2.0). The other
scanners use payloads shaped after each vendor's published schema; see docs/design/scanner-signals.md.
"""

from pathlib import Path

from openfix.agent.tools import render_finding
from openfix.findings import Category, Finding, Signals
from openfix.ingest import load_document, load_file

SNYK = Path(__file__).parent / "fixtures" / "snyk"
EXAMPLE_SARIF = Path(__file__).parent.parent / "examples" / "vulnerable-app" / "findings" / "semgrep.sarif"


def by_rule(findings: list[Finding]) -> dict[str, Finding]:
    return {f.rule_id: f for f in findings}


# --------------------------------------------------------------------------- defaults


def test_unknown_stays_unknown():
    s = Finding(tool="x", rule_id="r", title="t").signals
    assert s.reachability == "unknown" and s.exploit_maturity == "unknown"
    assert s.known_exploited is None and s.malicious is None and s.suppressed is None
    assert s.known() == {}


def test_gitleaks_reports_no_signals():
    [f] = load_document([{"RuleID": "aws-access-token", "File": "a.py", "StartLine": 1, "Secret": "AKIA..."}])
    assert f.signals.known() == {}


# --------------------------------------------------------------------------- Snyk Open Source (real samples)


def test_snyk_reachability_exploit_epss_and_risk_score():
    f = by_rule(load_file(SNYK / "test-report-with-reachability.json"))
    reachable = f["npm:sanitize-html:20141024"].signals
    assert reachable.reachability == "reachable" and reachable.reachability_source == "snyk"
    assert reachable.exploit_maturity == "none"  # CVSS v4 primary "unreported" beats v3 "unproven"
    assert reachable.epss is not None and reachable.epss.probability == 0.00328 and reachable.epss.percentile == 0.55188
    assert reachable.vendor_priority is not None and 0 <= reachable.vendor_priority <= 1
    assert reachable.dependency_relationship == "direct"
    assert reachable.fix_status == "available"
    assert reachable.malicious is False

    unreachable = f["SNYK-JS-GRUNT-2635969"].signals
    assert unreachable.reachability == "unreachable"  # "no-path-found": recorded, never a dismissal
    assert unreachable.exploit_maturity == "poc"

    licence = f["snyk:lic:npm:fuzzball:GPL-2.0"].signals
    assert licence.reachability == "unknown" and licence.epss is None and licence.fix_status == "unknown"


def test_snyk_exploit_maturity_variants():
    f = by_rule(load_file(SNYK / "test-exploit-maturity.json"))
    assert f["test-vuln-primary-exploit"].signals.exploit_maturity == "poc"
    assert f["test-vuln-secondary-exploit"].signals.exploit_maturity == "mature"  # "High"
    for unknown in (
        "test-vuln-old-exploit-field",  # "Not Defined"
        "test-vuln-no-exploit",
        "test-vuln-empty-maturity-levels",
        "test-vuln-maturity-levels-no-level",
    ):
        assert f[unknown].signals.exploit_maturity == "unknown", unknown


def test_snyk_risk_score_is_normalised():
    f = by_rule(load_file(SNYK / "test-report-with-risk-scores.json"))
    assert f["npm:brace-expansion:20170302"].signals.vendor_priority == 0.7  # riskScore 700
    assert f["npm:brace-expansion:20170302"].signals.dependency_relationship == "transitive"
    assert f["npm:brace-expansion:20170302D"].signals.vendor_priority is None  # no score: unknown, not zero


def test_snyk_malicious_and_no_fix():
    doc = {
        "packageManager": "npm",
        "vulnerabilities": [
            {"id": "SNYK-JS-EVIL-1", "packageName": "evil", "version": "1.0.0", "malicious": True, "fixedIn": []}
        ],
    }
    [f] = load_document(doc)
    assert f.signals.malicious is True
    assert f.signals.fix_status == "no_fix"


# --------------------------------------------------------------------------- Snyk Code (real samples)


def test_snyk_code_taint_path_and_priority_score():
    f = by_rule(load_file(SNYK / "test-code-altoroj.json"))
    inj = f["javascript/CodeInjection"]
    steps = inj.signals.taint_path
    assert len(steps) == 4
    assert steps[0].path.endswith("serverStatusCheck.html") and steps[0].line == 41 and steps[0].column == 27
    assert steps[-1].column == 17  # the sink: eval(...)
    assert inj.signals.vendor_priority == 0.802 and inj.signals.vendor_priority_source == "SnykCode priorityScore"


def test_snyk_code_ignores_are_suppressions():
    found = load_file(SNYK / "test-code-consistent-ignores.json")
    assert [f.signals.suppressed for f in found] == [True, None]


# --------------------------------------------------------------------------- SARIF (CodeQL and others)


def test_sarif_precision_rank_suppressions_and_code_flow():
    doc = {
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "CodeQL",
                        "rules": [{"id": "py/sql-injection", "properties": {"precision": "high"}}],
                    }
                },
                "results": [
                    {
                        "ruleId": "py/sql-injection",
                        "message": {"text": "SQL built from user input"},
                        "locations": [
                            {"physicalLocation": {"artifactLocation": {"uri": "app/db.py"}, "region": {"startLine": 9}}}
                        ],
                        "rank": 85,
                        "suppressions": [{"kind": "inSource", "status": "underReview"}],
                        "codeFlows": [
                            {
                                "threadFlows": [
                                    {
                                        "locations": [
                                            {
                                                "location": {
                                                    "physicalLocation": {
                                                        "artifactLocation": {"uri": "file://app/views.py"},
                                                        "region": {
                                                            "startLine": 3,
                                                            "startColumn": 12,
                                                            "snippet": {"text": "request.args['q']"},
                                                        },
                                                    },
                                                    "message": {"text": "user input"},
                                                }
                                            },
                                            {
                                                "location": {
                                                    "physicalLocation": {
                                                        "artifactLocation": {"uri": "app/db.py"},
                                                        "region": {"startLine": 9},
                                                    }
                                                }
                                            },
                                        ]
                                    }
                                ]
                            }
                        ],
                    },
                    {
                        "ruleId": "py/sql-injection",
                        "message": {"text": "suppressed"},
                        "locations": [
                            {"physicalLocation": {"artifactLocation": {"uri": "app/x.py"}, "region": {"startLine": 1}}}
                        ],
                        "rank": -1,
                        "suppressions": [{"kind": "inSource"}],
                    },
                ],
            }
        ],
    }
    first, second = load_document(doc)
    s = first.signals
    assert [(x.path, x.line) for x in s.taint_path] == [("app/views.py", 3), ("app/db.py", 9)]
    assert s.taint_path[0].note == "user input" and s.taint_path[0].snippet == "request.args['q']"
    assert s.vendor_priority == 0.85 and s.vendor_priority_source == "CodeQL rank"
    assert s.scanner_confidence == "high"
    assert s.suppressed is False  # under review: not suppressed yet
    assert second.signals.suppressed is True  # no status means accepted
    assert second.signals.vendor_priority is None  # rank -1 means unset


def test_semgrep_sarif_example_keeps_precision():
    assert {f.signals.scanner_confidence for f in load_file(EXAMPLE_SARIF)} <= {"high", "medium", "low", None}
    assert any(f.signals.scanner_confidence == "high" for f in load_file(EXAMPLE_SARIF))


def test_taint_snippets_are_redacted():
    token = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    doc = {
        "version": "2.1.0",
        "runs": [
            {
                "tool": {"driver": {"name": "t"}},
                "results": [
                    {
                        "ruleId": "r",
                        "codeFlows": [
                            {
                                "threadFlows": [
                                    {
                                        "locations": [
                                            {
                                                "location": {
                                                    "physicalLocation": {
                                                        "artifactLocation": {"uri": "a.py"},
                                                        "region": {
                                                            "startLine": 1,
                                                            "snippet": {"text": f"t = '{token}'"},
                                                        },
                                                    }
                                                }
                                            }
                                        ]
                                    }
                                ]
                            }
                        ],
                    }
                ],
            }
        ],
    }
    [f] = load_document(doc)
    assert token not in (f.signals.taint_path[0].snippet or "")


# --------------------------------------------------------------------------- Semgrep JSON


def _loc(path: str, line: int, col: int) -> dict:
    return {
        "path": path,
        "start": {"line": line, "col": col, "offset": 0},
        "end": {"line": line, "col": col + 5, "offset": 0},
    }


def test_semgrep_dataflow_trace_confidence_and_ignore():
    doc = {
        "errors": [],
        "results": [
            {
                "check_id": "python.flask.security.injection.tainted-sql-string",
                "path": "app/db.py",
                "start": {"line": 20, "col": 5},
                "end": {"line": 20, "col": 40},
                "extra": {
                    "message": "Tainted SQL",
                    "severity": "ERROR",
                    "metadata": {"confidence": "MEDIUM", "cwe": ["CWE-89"]},
                    "is_ignored": False,
                    "dataflow_trace": {
                        "taint_source": [
                            "CliCall",
                            [
                                [_loc("app/views.py", 10, 9), "get_query(request)"],
                                [{"location": _loc("app/views.py", 11, 5), "content": "q"}],
                                ["CliLoc", [_loc("app/util.py", 3, 12), "request.args"]],
                            ],
                        ],
                        "intermediate_vars": [{"location": _loc("app/db.py", 18, 5), "content": "sql"}],
                        "taint_sink": ["CliLoc", [_loc("app/db.py", 20, 5), "cursor.execute(sql)"]],
                    },
                },
            }
        ],
    }
    [f] = load_document(doc)
    steps = f.signals.taint_path
    # source first (innermost call out to the call site), then the variables, then the sink
    assert [(s.path, s.line) for s in steps] == [
        ("app/util.py", 3),
        ("app/views.py", 11),
        ("app/views.py", 10),
        ("app/db.py", 18),
        ("app/db.py", 20),
    ]
    assert steps[-1].snippet == "cursor.execute(sql)"
    assert f.signals.scanner_confidence == "medium"
    assert f.signals.suppressed is False


def test_semgrep_supply_chain_reachability():
    def sca(kind, reachable=False, rule=True, transitivity="direct"):
        info = {
            "reachability_rule": rule,
            "sca_finding_schema": 20220913,
            "reachable": reachable,
            "dependency_match": {
                "dependency_pattern": {"ecosystem": "npm", "package": "lodash", "semver_range": "< 4.17.21"},
                "found_dependency": {
                    "package": "lodash",
                    "version": "4.17.15",
                    "ecosystem": "npm",
                    "allowed_hashes": {},
                    "transitivity": transitivity,
                    "manifest_path": "package.json",
                },
                "lockfile": "package-lock.json",
            },
        }
        if kind is not None:
            info["kind"] = kind
        return {
            "check_id": "ssc-lodash",
            "path": "package-lock.json",
            "start": {"line": 1, "col": 1},
            "end": {"line": 1, "col": 1},
            "extra": {
                "message": "lodash prototype pollution",
                "metadata": {"sca-vuln-database-identifier": "CVE-2021-23337"},
                "sca_info": info,
            },
        }

    results = [
        sca("DirectReachable", reachable=True),
        sca(["TransitiveReachable", {"explanation": "via a"}], reachable=True, transitivity="transitive"),
        sca("TransitiveUnreachable", transitivity="transitive"),
        sca(["LockfileOnlyMatch", "transitive"], rule=False, transitivity="transitive"),
        sca(None, reachable=False, rule=True),  # older Semgrep: boolean only
        sca(None, reachable=False, rule=False),  # upgrade-only rule: nothing was checked
    ]
    found = load_document({"errors": [], "results": results})
    assert [(f.signals.reachability, f.signals.dependency_relationship) for f in found] == [
        ("reachable", "direct"),
        ("reachable", "transitive"),
        ("unreachable", "transitive"),
        ("unknown", "transitive"),
        ("unreachable", "direct"),
        ("unknown", "direct"),
    ]
    assert found[0].category is Category.sca
    assert found[0].package is not None and found[0].package.name == "lodash" and found[0].package.version == "4.17.15"
    assert found[0].package.manifest == "package.json"
    assert found[0].advisories == ["CVE-2021-23337"]


def test_semgrep_secret_validation_state():
    def secret(state):
        extra = {"message": "Leaked token", "metadata": {}}
        if state:
            extra["validation_state"] = state
        return {
            "check_id": "secrets.github-token",
            "path": "a.py",
            "start": {"line": 1},
            "end": {"line": 1},
            "extra": extra,
        }

    found = load_document(
        {
            "errors": [],
            "results": [secret("CONFIRMED_VALID"), secret("CONFIRMED_INVALID"), secret("NO_VALIDATOR"), secret(None)],
        }
    )
    assert [f.signals.secret_validity for f in found] == ["valid", "invalid", "unknown", "unknown"]


# --------------------------------------------------------------------------- Trivy, OSV-Scanner


def test_trivy_fix_status():
    def vuln(status, fixed=""):
        v = {"VulnerabilityID": "CVE-2023-0001", "PkgName": "openssl", "InstalledVersion": "1.0", "Severity": "HIGH"}
        if status:
            v["Status"] = status
        if fixed:
            v["FixedVersion"] = fixed
        return v

    doc = {
        "ArtifactName": ".",
        "Results": [
            {
                "Target": "Dockerfile",
                "Class": "os-pkgs",
                "Vulnerabilities": [
                    vuln("fixed", "1.1"),
                    vuln("affected"),
                    vuln("will_not_fix"),
                    vuln("end_of_life"),
                    vuln("under_investigation"),
                    vuln(None, "1.2"),
                ],
            }
        ],
    }
    assert [f.signals.fix_status for f in load_document(doc)] == [
        "available",
        "no_fix",
        "no_fix",
        "no_fix",
        "unknown",
        "available",
    ]


def test_osv_call_analysis():
    def pkg(name, vid, analysis):
        group = {"ids": [vid], "max_severity": "7.5"}
        if analysis is not None:
            group["experimental_analysis"] = analysis
        return {
            "package": {"name": name, "version": "1.0.0", "ecosystem": "Go"},
            "vulnerabilities": [{"id": vid, "affected": [{"ranges": [{"events": [{"fixed": "1.0.1"}]}]}]}],
            "groups": [group],
        }

    doc = {
        "results": [
            {
                "source": {"path": "go.mod"},
                "packages": [
                    pkg("a", "GO-2024-0001", {"GO-2024-0001": {"called": True, "unimportant": False}}),
                    pkg("b", "GO-2024-0002", {"GO-2024-0002": {"called": False, "unimportant": False}}),
                    pkg("c", "GO-2024-0003", None),  # analysis didn't run for this ecosystem
                ],
            }
        ]
    }
    found = load_document(doc)
    assert [f.signals.reachability for f in found] == ["reachable", "unreachable", "unknown"]
    assert found[0].signals.reachability_source == "osv-scanner"
    assert found[0].signals.fix_status == "available"


# --------------------------------------------------------------------------- GitHub


def test_github_code_scanning_classifications():
    def alert(n, classes):
        return {
            "number": n,
            "rule": {"id": "js/xss", "security_severity_level": "high"},
            "tool": {"name": "CodeQL"},
            "most_recent_instance": {
                "location": {"path": f"src/{n}.js", "start_line": 1},
                "message": {"text": "xss"},
                "classifications": classes,
            },
        }

    found = load_document([alert(1, ["test"]), alert(2, ["generated"]), alert(3, ["source"]), alert(4, [])])
    assert [f.signals.file_class for f in found] == ["test", "generated", "source", None]


def test_dependabot_reachability_scope_and_epss():
    def alert(n, verdict, scope, relationship, epss):
        a = {
            "number": n,
            "dependency": {
                "package": {"ecosystem": "npm", "name": "lodash"},
                "manifest_path": "package-lock.json",
                "scope": scope,
                "relationship": relationship,
            },
            "security_advisory": {
                "ghsa_id": f"GHSA-aaaa-bbbb-ccc{n}",
                "summary": "x",
                "severity": "high",
                "epss": epss,
            },
            "security_vulnerability": {
                "package": {"ecosystem": "npm", "name": "lodash"},
                "first_patched_version": {"identifier": "4.17.21"},
            },
        }
        if verdict:
            a["reachability"] = {"verdict": verdict}
        return a

    found = load_document(
        [
            # GitHub's own example values: FIRST's raw 0-1 numbers, percentile as a string
            alert(2, "reachable", "runtime", "direct", {"percentage": 0.00045, "percentile": "0.16001e0"}),
            alert(3, "unreachable", "development", "transitive", {"percentage": 12.5, "percentile": 97}),
            alert(4, "potentially_reachable", None, "inconclusive", None),
            alert(5, None, "runtime", "unknown", [{"percentage": 0.2, "percentile": 0.9}]),
        ]
    )
    s = [f.signals for f in found]
    assert [x.reachability for x in s] == ["reachable", "unreachable", "unknown", "unknown"]
    assert [x.dependency_scope for x in s] == ["runtime", "development", "unknown", "runtime"]
    assert [x.dependency_relationship for x in s] == ["direct", "transitive", "unknown", "unknown"]
    assert s[0].epss is not None and s[0].epss.probability == 0.00045 and s[0].epss.percentile == 0.16001
    assert s[1].epss is not None and s[1].epss.probability == 0.125 and s[1].epss.percentile == 0.97  # a percentage
    assert s[2].epss is None
    assert s[3].epss is not None and s[3].epss.probability == 0.2
    assert all(x.fix_status == "available" for x in s)


# --------------------------------------------------------------------------- round trip and prompt


def test_signals_round_trip_through_openfix_json():
    [f] = load_file(SNYK / "test-code-altoroj.json")[:1]
    doc = {"openfix": "findings/v1", "findings": [f.model_dump(mode="json", exclude={"raw"})]}
    [back] = load_document(doc)
    assert back.signals == f.signals


def test_agent_sees_the_taint_path():
    [f] = load_file(SNYK / "test-code-altoroj.json")[:1]
    assert '"taint_path"' in render_finding(f)
    assert '"taint_path"' not in render_finding(Finding(tool="x", rule_id="r", title="t"))


def test_signals_model_rejects_unknown_values():
    try:
        Signals.model_validate({"reachability": "definitely-safe"})
    except ValueError:
        return
    raise AssertionError("an unexpected reachability value must be rejected")
