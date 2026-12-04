"""Turn scanner output into Findings.

Supported inputs (auto-detected):
  * SARIF 2.1.0 - Semgrep, CodeQL, Snyk Code, Trivy, Checkov, Bandit, gitleaks, ...
  * Semgrep JSON (``semgrep --json``)
  * Snyk Open Source JSON (``snyk test --json``)
  * Trivy JSON (``trivy fs --format json``)
  * OSV-Scanner JSON (``osv-scanner --format json``)
  * Gitleaks JSON report
  * GitHub code-scanning alerts and Dependabot alerts (REST API export)
  * OpenFix findings JSON (``{"openfix": "findings/v1", "findings": [...]}``)
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from .findings import (
    MAX_TAINT_STEPS,
    Category,
    Epss,
    Finding,
    Location,
    Package,
    Severity,
    Signals,
    TaintStep,
    severity_from,
)
from .redact import redact, redact_text

MAX_INPUT_BYTES = 64 * 1024 * 1024
CWE_RE = re.compile(r"CWE-\d+", re.IGNORECASE)
ADVISORY_RE = re.compile(r"\b(?:CVE-\d{4}-\d{4,}|GHSA(?:-[23456789cfghjmpqrvwx]{4}){3})\b", re.IGNORECASE)

ECOSYSTEM_MANIFESTS = {
    "npm": "package.json",
    "pypi": "requirements.txt",
    "pip": "requirements.txt",
    "go": "go.mod",
    "maven": "pom.xml",
    "rubygems": "Gemfile",
    "cargo": "Cargo.toml",
    "crates.io": "Cargo.toml",
    "nuget": "packages.config",
    "composer": "composer.json",
}


class UnsupportedFormat(ValueError):
    pass


def _cwes(*values: Any) -> list[str]:
    found: list[str] = []
    for v in values:
        for item in v if isinstance(v, list) else [v]:
            if item is None:
                continue
            for m in CWE_RE.findall(str(item)):
                cwe = m.upper()
                if cwe not in found:
                    found.append(cwe)
    return found


def _advisories(*values: Any) -> list[str]:
    found: list[str] = []
    for v in values:
        for item in v if isinstance(v, list) else [v]:
            if item is None:
                continue
            for m in ADVISORY_RE.findall(str(item)):
                adv = m.upper() if m.upper().startswith("CVE") else m
                if adv not in found:
                    found.append(adv)
    return found


def _rel(path: str | None) -> str | None:
    if not path:
        return None
    path = re.sub(r"^file://", "", str(path))
    path = path.replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path


def _category_for(text: str, default: Category = Category.sast) -> Category:
    t = text.lower()
    if re.search(
        r"secret|hard-?coded[-_ ]?(password|credential|key|token)|api[-_ ]?key|private[-_ ]key|gitleaks"
        r"|leaked[-_ ]credential",
        t,
    ):
        return Category.secrets
    if re.search(r"terraform|cloudformation|kubernetes|k8s|helm|dockerfile|iac|checkov|tfsec|kics", t):
        return Category.iac
    if re.search(r"\bcve-|\bghsa-|dependency|vulnerable package|sca\b", t):
        return Category.sca
    return default


# --------------------------------------------------------------------------- signals (shared helpers)


def _num(value: Any) -> float | None:
    """A number from a tool field that may be a string ("0.00328", "0.16001e0") or missing."""
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if n == n and n >= 0 else None  # drop NaN and negatives (SARIF uses rank -1 for "unset")


def _fraction(value: Any, scale: float) -> float | None:
    """Normalise a score on a 0-``scale`` range to 0-1."""
    n = _num(value)
    return None if n is None else min(n / scale, 1.0)


def _epss(probability: Any, percentile: Any, source: str) -> Epss | None:
    """EPSS as 0-1. Tools mostly pass FIRST's raw 0-1 values through; a value above 1 is read as a percentage."""
    prob = _num(probability)
    if prob is None:
        return None
    pct = _num(percentile)
    return Epss(
        probability=min(prob / 100 if prob > 1 else prob, 1.0),
        percentile=None if pct is None else min(pct / 100 if pct > 1 else pct, 1.0),
        source=source,
    )


CONFIDENCE_WORDS = {"very-high": "high", "high": "high", "medium": "medium", "low": "low"}


def _confidence(value: Any) -> Any:
    return CONFIDENCE_WORDS.get(str(value or "").strip().lower())


def _step(path: Any, line: Any = None, column: Any = None, snippet: Any = None, note: Any = None) -> TaintStep | None:
    rel = _rel(path)
    if not rel:
        return None
    return TaintStep(
        path=rel,
        line=line if isinstance(line, int) else None,
        column=column if isinstance(column, int) else None,
        snippet=redact_text(str(snippet))[:500] if snippet else None,
        note=redact_text(str(note))[:200] if note else None,
    )


def _sarif_taint_path(result: dict[str, Any]) -> list[TaintStep]:
    """The first thread flow of the first code flow: the source-to-sink path (CodeQL, Semgrep, Snyk Code)."""
    for flow in result.get("codeFlows") or []:
        for thread in (flow or {}).get("threadFlows") or []:
            steps = []
            for tfl in (thread or {}).get("locations") or []:
                loc = (tfl or {}).get("location") or {}
                phys = loc.get("physicalLocation") or {}
                region = phys.get("region") or {}
                step = _step(
                    (phys.get("artifactLocation") or {}).get("uri"),
                    region.get("startLine"),
                    region.get("startColumn"),
                    (region.get("snippet") or {}).get("text"),
                    (loc.get("message") or {}).get("text"),
                )
                if step:
                    steps.append(step)
            if steps:
                return steps[:MAX_TAINT_STEPS]
    return []


def _sarif_suppressed(result: dict[str, Any]) -> bool | None:
    """SARIF ``suppressions``: absent means the tool didn't say; an empty list means "not suppressed".

    A suppression without a status counts as accepted (SARIF 2.1.0 section 3.35.3); ``underReview`` and
    ``rejected`` don't suppress anything yet.
    """
    sups = result.get("suppressions")
    if not isinstance(sups, list):
        return None
    return any(isinstance(x, dict) and x.get("status", "accepted") == "accepted" for x in sups)


def _semgrep_step(lc: Any) -> TaintStep | None:
    """A Semgrep ``loc_and_content`` ([location, code]) or ``match_intermediate_var`` ({location, content})."""
    if isinstance(lc, dict):
        loc, content = lc.get("location") or {}, lc.get("content")
    elif isinstance(lc, list) and len(lc) == 2 and isinstance(lc[0], dict):
        loc, content = lc
    else:
        return None
    start = loc.get("start") or {}
    return _step(loc.get("path"), start.get("line"), start.get("col"), content)


def _semgrep_trace(trace: Any, sink: bool) -> list[TaintStep]:
    """Flatten a Semgrep ``match_call_trace``: ["CliLoc", lc] or ["CliCall", [lc, vars, inner]].

    For a source, the flow runs from the innermost source out to the call site; for a sink, from the call site in.
    """
    if not (isinstance(trace, list) and len(trace) == 2):
        return []
    tag, body = trace
    if tag == "CliLoc":
        step = _semgrep_step(body)
        return [step] if step else []
    if tag == "CliCall" and isinstance(body, list) and len(body) == 3:
        call = [x for x in [_semgrep_step(body[0])] if x]
        middle = [x for x in map(_semgrep_step, body[1] or []) if x]
        inner = _semgrep_trace(body[2], sink)
        return call + middle + inner if sink else inner + middle + call
    step = _semgrep_step(trace)  # older Semgrep: a bare [location, code]
    return [step] if step else []


def _semgrep_taint_path(trace: Any) -> list[TaintStep]:
    if not isinstance(trace, dict):
        return []
    steps = _semgrep_trace(trace.get("taint_source"), sink=False)
    steps += [x for x in map(_semgrep_step, trace.get("intermediate_vars") or []) if x]
    steps += _semgrep_trace(trace.get("taint_sink"), sink=True)
    return steps[:MAX_TAINT_STEPS]


# Semgrep Supply Chain ``sca_info.kind`` -> (reachability, relationship)
SEMGREP_SCA_KINDS: dict[str, tuple[str, str | None]] = {
    "DirectReachable": ("reachable", "direct"),
    "TransitiveReachable": ("reachable", "transitive"),
    "TransitiveUnreachable": ("unreachable", "transitive"),
    "TransitiveUndetermined": ("unknown", "transitive"),
    "LockfileOnlyMatch": ("unknown", None),  # rule has no code pattern: nothing was checked
}
RELATIONSHIPS = {"direct": "direct", "transitive": "transitive"}

# Snyk / CVSS exploit-maturity words -> exploit_maturity
EXPLOIT_WORDS = {
    "high": "mature",
    "functional": "mature",
    "attacked": "mature",  # CVSS v4
    "proof of concept": "poc",
    "proof-of-concept": "poc",
    "unproven": "none",
    "unreported": "none",  # CVSS v4
    "no known exploit": "none",
    "not defined": "unknown",
}

# Trivy ``Status`` -> fix_status (trivy-db pkg/types/status.go)
TRIVY_FIX_STATUS = {
    "fixed": "available",
    "affected": "no_fix",
    "will_not_fix": "no_fix",
    "fix_deferred": "no_fix",
    "end_of_life": "no_fix",
}

# GitHub code scanning file classifications, most specific first
GITHUB_FILE_CLASSES = ["test", "generated", "library", "source"]


# --------------------------------------------------------------------------- SARIF


def parse_sarif(doc: dict[str, Any]) -> list[Finding]:
    out: list[Finding] = []
    for run in doc.get("runs") or []:
        driver = (run.get("tool") or {}).get("driver") or {}
        tool = driver.get("name") or "sarif"
        rules = {r.get("id"): r for r in driver.get("rules") or [] if isinstance(r, dict)}
        rules_by_index = driver.get("rules") or []
        for result in run.get("results") or []:
            rule_id = result.get("ruleId") or (result.get("rule") or {}).get("id") or "unknown"
            rule = rules.get(rule_id)
            if rule is None and isinstance(result.get("ruleIndex"), int) and result["ruleIndex"] < len(rules_by_index):
                rule = rules_by_index[result["ruleIndex"]]
            rule = rule or {}
            props = {**(rule.get("properties") or {}), **(result.get("properties") or {})}
            tags = props.get("tags") or []
            loc = ((result.get("locations") or [{}])[0] or {}).get("physicalLocation") or {}
            region = loc.get("region") or {}
            path = _rel((loc.get("artifactLocation") or {}).get("uri"))
            snippet = (region.get("snippet") or {}).get("text")
            message = (result.get("message") or {}).get("text") or ""
            title = (rule.get("shortDescription") or {}).get("text") or rule.get("name") or message[:120] or rule_id
            level = result.get("level") or (rule.get("defaultConfiguration") or {}).get("level")
            score = props.get("security-severity") or props.get("security_severity")
            text = " ".join([tool, rule_id, title, " ".join(map(str, tags)), str(props.get("category", ""))])
            category = _category_for(text)
            explicit = str(props.get("category", "")).lower()
            if explicit in Category.__members__:
                category = Category(explicit)
            rank = _fraction(result.get("rank"), 100)
            priority = _fraction(props.get("priorityScore"), 1000)  # Snyk Code
            signals = Signals(
                taint_path=_sarif_taint_path(result),
                vendor_priority=priority if priority is not None else rank,
                vendor_priority_source=(
                    f"{tool} priorityScore" if priority is not None else f"{tool} rank" if rank is not None else None
                ),
                scanner_confidence=_confidence(props.get("precision") or props.get("confidence")),
                suppressed=_sarif_suppressed(result),
            )
            pkg = None
            if category is Category.sca and props.get("packageName"):
                pkg = Package(name=props["packageName"], version=props.get("packageVersion"))
            out.append(
                Finding(
                    tool=tool,
                    rule_id=rule_id,
                    title=title,
                    message=message,
                    severity=severity_from(props.get("severity") or level, score),
                    category=category,
                    cwe=_cwes(props.get("cwe"), tags, rule.get("relationships")),
                    advisories=_advisories(rule_id, message, tags),
                    location=Location(
                        path=path or "",
                        start_line=region.get("startLine"),
                        end_line=region.get("endLine") or region.get("startLine"),
                        snippet=redact_text(snippet) if snippet else None,
                    )
                    if path
                    else None,
                    package=pkg,
                    help_uri=rule.get("helpUri"),
                    signals=signals,
                    source_format="sarif",
                    raw=redact(result),
                )
            )
    return out


# --------------------------------------------------------------------------- Semgrep JSON


def _semgrep_signals(extra: dict[str, Any]) -> tuple[Signals, Package | None]:
    meta = extra.get("metadata") or {}
    data: dict[str, Any] = {
        "taint_path": _semgrep_taint_path(extra.get("dataflow_trace")),
        "scanner_confidence": _confidence(meta.get("confidence")),
        "suppressed": extra["is_ignored"] if isinstance(extra.get("is_ignored"), bool) else None,
        "secret_validity": {"CONFIRMED_VALID": "valid", "CONFIRMED_INVALID": "invalid"}.get(
            str(extra.get("validation_state")), "unknown"
        ),
    }
    pkg = None
    sca = extra.get("sca_info")
    if isinstance(sca, dict):  # Semgrep Supply Chain
        found = (sca.get("dependency_match") or {}).get("found_dependency") or {}
        kind = sca.get("kind")
        kind_name, payload = (kind[0], kind[1]) if isinstance(kind, list) and len(kind) == 2 else (kind, None)
        rel: str | None
        if kind_name in SEMGREP_SCA_KINDS:
            reach, rel = SEMGREP_SCA_KINDS[kind_name]
            rel = rel or RELATIONSHIPS.get(str(payload))
        else:  # older Semgrep: only the boolean, which means something only for rules with a code pattern
            reach = (
                "reachable" if sca.get("reachable") else "unreachable" if sca.get("reachability_rule") else "unknown"
            )
            rel = None
        data["reachability"] = reach
        data["reachability_source"] = "semgrep" if reach != "unknown" else None
        data["dependency_relationship"] = rel or RELATIONSHIPS.get(str(found.get("transitivity")), "unknown")
        if found.get("package"):
            pkg = Package(
                name=found["package"],
                version=found.get("version"),
                ecosystem=found.get("ecosystem"),
                manifest=_rel(found.get("manifest_path")),
            )
    return Signals.model_validate(data), pkg


def parse_semgrep(doc: dict[str, Any]) -> list[Finding]:
    out = []
    for r in doc.get("results") or []:
        extra = r.get("extra") or {}
        meta = extra.get("metadata") or {}
        rule_id = r.get("check_id") or "semgrep"
        msg = extra.get("message") or ""
        category = _category_for(" ".join([rule_id, str(meta.get("category", ""))]))
        signals, pkg = _semgrep_signals(extra)
        if pkg:
            category = Category.sca
        out.append(
            Finding(
                tool="semgrep",
                rule_id=rule_id,
                title=msg.split("\n")[0][:160] or rule_id,
                message=msg,
                severity=severity_from(meta.get("impact") or extra.get("severity")),
                category=category,
                cwe=_cwes(meta.get("cwe")),
                advisories=_advisories(meta.get("references"), meta.get("sca-vuln-database-identifier")),
                location=Location(
                    path=_rel(r.get("path")) or "",
                    start_line=(r.get("start") or {}).get("line"),
                    end_line=(r.get("end") or {}).get("line"),
                    snippet=redact_text(extra["lines"]) if extra.get("lines") else None,
                ),
                package=pkg,
                help_uri=meta.get("source"),
                signals=signals,
                source_format="semgrep-json",
                raw=redact(r),
            )
        )
    return out


# --------------------------------------------------------------------------- Snyk Open Source


def _snyk_signals(v: dict[str, Any], fixed: list[str]) -> Signals:
    levels = [x for x in (v.get("exploitDetails") or {}).get("maturityLevels") or [] if isinstance(x, dict)]
    levels.sort(key=lambda x: x.get("type") != "primary")  # the primary rating wins
    word = next((x["level"] for x in levels if x.get("level")), None) or v.get("exploit")
    reach = {"reachable": "reachable", "no-path-found": "unreachable"}.get(str(v.get("reachability")), "unknown")
    path = v.get("from") or []
    epss = v.get("epssDetails") or {}
    risk = _fraction(v.get("riskScore"), 1000)
    if fixed or v.get("isUpgradable"):
        fix_status = "available"
    elif isinstance(v.get("fixedIn"), list):  # Snyk looked and found no fixed version
        fix_status = "no_fix"
    else:
        fix_status = "unknown"
    return Signals.model_validate(
        {
            "reachability": reach,
            "reachability_source": "snyk" if reach != "unknown" else None,
            "exploit_maturity": EXPLOIT_WORDS.get(str(word or "").strip().lower(), "unknown"),
            "epss": _epss(epss.get("probability"), epss.get("percentile"), "snyk"),
            "vendor_priority": risk,
            "vendor_priority_source": "snyk riskScore" if risk is not None else None,
            # ``from`` is [project, direct dependency, ..., this package]
            "dependency_relationship": "direct" if len(path) == 2 else "transitive" if len(path) > 2 else "unknown",
            "fix_status": fix_status,
            "malicious": v["malicious"] if isinstance(v.get("malicious"), bool) else None,
        }
    )


def parse_snyk(doc: Any) -> list[Finding]:
    projects = doc if isinstance(doc, list) else [doc]
    out = []
    for project in projects:
        manifest = project.get("displayTargetFile") or project.get("targetFile")
        eco = project.get("packageManager")
        for v in project.get("vulnerabilities") or []:
            ids = v.get("identifiers") or {}
            fixed = [str(x) for x in v.get("fixedIn") or []]
            signals = _snyk_signals(v, fixed)
            out.append(
                Finding(
                    tool="snyk",
                    rule_id=v.get("id") or "snyk",
                    title=v.get("title") or v.get("id") or "Vulnerable dependency",
                    message=(v.get("description") or "")[:2000],
                    severity=severity_from(v.get("severity"), v.get("cvssScore")),
                    category=Category.sca,
                    cwe=_cwes(ids.get("CWE")),
                    advisories=_advisories(ids.get("CVE"), ids.get("GHSA")) or [v.get("id")],
                    location=Location(path=_rel(manifest) or manifest) if manifest else None,
                    package=Package(
                        name=v.get("packageName") or v.get("moduleName") or v.get("name"),
                        version=v.get("version"),
                        ecosystem=eco or v.get("packageManager"),
                        fixed_versions=fixed,
                        manifest=_rel(manifest),
                    ),
                    signals=signals,
                    source_format="snyk-json",
                    raw=redact({k: v.get(k) for k in ("id", "from", "upgradePath", "isUpgradable", "isPatchable")}),
                )
            )
    return out


# --------------------------------------------------------------------------- Trivy


def parse_trivy(doc: dict[str, Any]) -> list[Finding]:
    out = []
    for res in doc.get("Results") or []:
        target = _rel(res.get("Target"))
        for v in res.get("Vulnerabilities") or []:
            fixed = [x.strip() for x in str(v.get("FixedVersion") or "").split(",") if x.strip()]
            out.append(
                Finding(
                    tool="trivy",
                    rule_id=v.get("VulnerabilityID") or "trivy-vuln",
                    title=v.get("Title") or v.get("VulnerabilityID") or "Vulnerable package",
                    message=(v.get("Description") or "")[:2000],
                    severity=severity_from(v.get("Severity")),
                    category=Category.container if res.get("Class") == "os-pkgs" else Category.sca,
                    cwe=_cwes(v.get("CweIDs")),
                    advisories=_advisories(v.get("VulnerabilityID")) or [v.get("VulnerabilityID")],
                    location=Location(path=target) if target else None,
                    package=Package(
                        name=v.get("PkgName"),
                        version=v.get("InstalledVersion"),
                        ecosystem=res.get("Type"),
                        fixed_versions=fixed,
                        manifest=target,
                    ),
                    help_uri=v.get("PrimaryURL"),
                    signals=Signals.model_validate(
                        {
                            "fix_status": TRIVY_FIX_STATUS.get(
                                str(v.get("Status") or "").lower(), "available" if fixed else "unknown"
                            )
                        }
                    ),
                    source_format="trivy-json",
                    raw=redact(
                        {
                            k: v.get(k)
                            for k in ("VulnerabilityID", "PkgName", "InstalledVersion", "FixedVersion", "Status")
                        }
                    ),
                )
            )
        for m in res.get("Misconfigurations") or []:
            cause = m.get("CauseMetadata") or {}
            out.append(
                Finding(
                    tool="trivy",
                    rule_id=m.get("ID") or m.get("AVDID") or "trivy-misconfig",
                    title=m.get("Title") or "Misconfiguration",
                    message=m.get("Message") or m.get("Description") or "",
                    severity=severity_from(m.get("Severity")),
                    category=Category.iac,
                    location=Location(
                        path=target or "", start_line=cause.get("StartLine"), end_line=cause.get("EndLine")
                    ),
                    help_uri=m.get("PrimaryURL"),
                    source_format="trivy-json",
                    raw=redact(m),
                )
            )
        for s in res.get("Secrets") or []:
            out.append(
                Finding(
                    tool="trivy",
                    rule_id=s.get("RuleID") or "trivy-secret",
                    title=s.get("Title") or "Exposed secret",
                    severity=severity_from(s.get("Severity")),
                    category=Category.secrets,
                    location=Location(path=target or "", start_line=s.get("StartLine"), end_line=s.get("EndLine")),
                    source_format="trivy-json",
                    raw={"RuleID": s.get("RuleID")},  # never keep the secret itself
                )
            )
    return out


# --------------------------------------------------------------------------- OSV-Scanner


def _osv_fixed(vuln: dict[str, Any], name: str) -> list[str]:
    fixed: list[str] = []
    for aff in vuln.get("affected") or []:
        if (aff.get("package") or {}).get("name") not in (None, name):
            continue
        for rng in aff.get("ranges") or []:
            for ev in rng.get("events") or []:
                if ev.get("fixed") and ev["fixed"] not in fixed:
                    fixed.append(ev["fixed"])
    return fixed


def parse_osv(doc: dict[str, Any]) -> list[Finding]:
    out = []
    for res in doc.get("results") or []:
        manifest = _rel((res.get("source") or {}).get("path"))
        for p in res.get("packages") or []:
            pkg = p.get("package") or {}
            groups = p.get("groups") or []
            for v in p.get("vulnerabilities") or []:
                score = None
                reach = "unknown"
                for g in groups:
                    if v.get("id") in (g.get("ids") or []):
                        score = g.get("max_severity")
                        # Call analysis only writes an entry where it ran (Go by default; Rust and JARs opt-in).
                        analysis = g.get("experimental_analysis") or {}
                        calls = [a.get("called") for i, a in analysis.items() if i in g["ids"] and isinstance(a, dict)]
                        if True in calls:
                            reach = "reachable"
                        elif False in calls:
                            reach = "unreachable"
                fixed = _osv_fixed(v, pkg.get("name") or "")
                sev_word = (v.get("database_specific") or {}).get("severity")
                out.append(
                    Finding(
                        tool="osv-scanner",
                        rule_id=v.get("id") or "osv",
                        title=v.get("summary") or v.get("id") or "Vulnerable package",
                        message=(v.get("details") or "")[:2000],
                        severity=severity_from(sev_word, score),
                        category=Category.sca,
                        cwe=_cwes((v.get("database_specific") or {}).get("cwe_ids")),
                        advisories=_advisories(v.get("id"), v.get("aliases")) or [v.get("id")],
                        location=Location(path=manifest) if manifest else None,
                        package=Package(
                            name=pkg.get("name") or "unknown",
                            version=pkg.get("version"),
                            ecosystem=(pkg.get("ecosystem") or "").lower() or None,
                            fixed_versions=fixed,
                            manifest=manifest,
                        ),
                        signals=Signals.model_validate(
                            {
                                "reachability": reach,
                                "reachability_source": "osv-scanner" if reach != "unknown" else None,
                                "fix_status": "available" if fixed else "unknown",
                            }
                        ),
                        source_format="osv-json",
                        raw={"id": v.get("id"), "aliases": v.get("aliases")},
                    )
                )
    return out


# --------------------------------------------------------------------------- Gitleaks


def parse_gitleaks(doc: list[dict[str, Any]]) -> list[Finding]:
    return [
        Finding(
            tool="gitleaks",
            rule_id=g.get("RuleID") or "gitleaks",
            title=g.get("Description") or "Hardcoded secret",
            severity=Severity.high,
            category=Category.secrets,
            location=Location(path=_rel(g.get("File")) or "", start_line=g.get("StartLine"), end_line=g.get("EndLine")),
            source_format="gitleaks-json",
            raw={"RuleID": g.get("RuleID"), "Fingerprint": g.get("Fingerprint"), "Commit": g.get("Commit")},
        )
        for g in doc
    ]


# --------------------------------------------------------------------------- GitHub


def parse_github_code_scanning(doc: list[dict[str, Any]]) -> list[Finding]:
    out = []
    for a in doc:
        rule = a.get("rule") or {}
        inst = a.get("most_recent_instance") or {}
        loc = inst.get("location") or {}
        tool = (a.get("tool") or {}).get("name") or "github-code-scanning"
        classes = [str(c).lower() for c in inst.get("classifications") or []]
        file_class = next((c for c in GITHUB_FILE_CLASSES if c in classes), None)
        out.append(
            Finding(
                tool=tool,
                rule_id=rule.get("id") or "unknown",
                title=rule.get("description") or (inst.get("message") or {}).get("text") or "Code scanning alert",
                message=(inst.get("message") or {}).get("text") or "",
                severity=severity_from(rule.get("security_severity_level") or rule.get("severity")),
                category=_category_for(" ".join([tool, rule.get("id") or "", " ".join(rule.get("tags") or [])])),
                cwe=_cwes(rule.get("tags")),
                location=Location(
                    path=_rel(loc.get("path")) or "", start_line=loc.get("start_line"), end_line=loc.get("end_line")
                ),
                help_uri=a.get("html_url"),
                signals=Signals.model_validate({"file_class": file_class}),
                source_format="github-code-scanning",
                raw=redact({"number": a.get("number"), "state": a.get("state"), "commit_sha": inst.get("commit_sha")}),
            )
        )
    return out


def parse_dependabot(doc: list[dict[str, Any]]) -> list[Finding]:
    out = []
    for a in doc:
        adv = a.get("security_advisory") or {}
        vuln = a.get("security_vulnerability") or {}
        pkg = vuln.get("package") or {}
        dep = a.get("dependency") or {}
        patched = (vuln.get("first_patched_version") or {}).get("identifier")
        manifest = _rel(dep.get("manifest_path"))
        verdict = str((a.get("reachability") or {}).get("verdict") or "")
        reach = {"reachable": "reachable", "unreachable": "unreachable"}.get(verdict, "unknown")
        epss = adv.get("epss") or {}
        if isinstance(epss, list):  # some advisory payloads wrap it in a list
            epss = epss[0] if epss and isinstance(epss[0], dict) else {}
        signals = Signals.model_validate(
            {
                "reachability": reach,
                "reachability_source": "dependabot" if reach != "unknown" else None,
                "epss": _epss(epss.get("percentage"), epss.get("percentile"), "dependabot"),
                "dependency_scope": {"runtime": "runtime", "development": "development"}.get(
                    str(dep.get("scope")), "unknown"
                ),
                "dependency_relationship": RELATIONSHIPS.get(str(dep.get("relationship")), "unknown"),
                "fix_status": "available" if patched else "unknown",
            }
        )
        out.append(
            Finding(
                tool="dependabot",
                rule_id=adv.get("ghsa_id") or "dependabot",
                title=adv.get("summary") or "Vulnerable dependency",
                message=(adv.get("description") or "")[:2000],
                severity=severity_from(adv.get("severity"), (adv.get("cvss") or {}).get("score")),
                category=Category.sca,
                cwe=_cwes([c.get("cwe_id") for c in adv.get("cwes") or []]),
                advisories=_advisories(adv.get("ghsa_id"), adv.get("cve_id")),
                location=Location(path=manifest) if manifest else None,
                package=Package(
                    name=pkg.get("name") or "unknown",
                    ecosystem=pkg.get("ecosystem"),
                    version=None,
                    fixed_versions=[patched] if patched else [],
                    manifest=manifest,
                ),
                help_uri=a.get("html_url"),
                signals=signals,
                source_format="github-dependabot",
                raw={"number": a.get("number"), "vulnerable_version_range": vuln.get("vulnerable_version_range")},
            )
        )
    return out


# --------------------------------------------------------------------------- OpenFix native


def parse_openfix(doc: dict[str, Any]) -> list[Finding]:
    return [Finding.model_validate({**f, "source_format": "openfix"}) for f in doc.get("findings") or []]


# --------------------------------------------------------------------------- dispatch


def detect(doc: Any) -> tuple[str, Callable[[Any], list[Finding]]]:
    if isinstance(doc, dict):
        if str(doc.get("openfix", "")).startswith("findings/"):
            return "openfix", parse_openfix
        if isinstance(doc.get("runs"), list) and ("version" in doc or "$schema" in doc):
            return "sarif", parse_sarif
        if (
            isinstance(doc.get("results"), list)
            and (not doc["results"] or "check_id" in (doc["results"][0] or {}))
            and "errors" in doc
        ):
            return "semgrep-json", parse_semgrep
        if isinstance(doc.get("results"), list) and doc["results"] and "packages" in doc["results"][0]:
            return "osv-json", parse_osv
        if isinstance(doc.get("Results"), list) or doc.get("ArtifactName"):
            return "trivy-json", parse_trivy
        if isinstance(doc.get("vulnerabilities"), list):
            return "snyk-json", parse_snyk
    if isinstance(doc, list):
        if not doc:
            return "empty", lambda _d: []
        first = doc[0] if isinstance(doc[0], dict) else {}
        if "vulnerabilities" in first and ("packageManager" in first or "projectName" in first):
            return "snyk-json", parse_snyk
        if "RuleID" in first and ("File" in first or "Secret" in first):
            return "gitleaks-json", parse_gitleaks
        if "most_recent_instance" in first:
            return "github-code-scanning", parse_github_code_scanning
        if "security_advisory" in first and "security_vulnerability" in first:
            return "github-dependabot", parse_dependabot
    raise UnsupportedFormat(
        "Unrecognised findings format. Supported: SARIF 2.1, Semgrep JSON, Snyk JSON, Trivy JSON, "
        "OSV-Scanner JSON, Gitleaks JSON, GitHub code-scanning/Dependabot alerts, OpenFix findings JSON."
    )


SECRET_CWES = {"CWE-798", "CWE-259", "CWE-321", "CWE-522"}


def load_document(doc: Any) -> list[Finding]:
    _, parser = detect(doc)
    findings = parser(doc)
    for f in findings:
        if f.category is Category.sast and SECRET_CWES & set(f.cwe):
            f.category = Category.secrets
    return findings


def load_file(path: str | Path) -> list[Finding]:
    p = Path(path)
    size = p.stat().st_size
    if size > MAX_INPUT_BYTES:
        raise ValueError(f"{p} is {size} bytes; the limit is {MAX_INPUT_BYTES}")
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{p} is not valid JSON ({exc.msg} at line {exc.lineno})") from None
    return load_document(doc)


def load_files(paths: Iterable[str | Path]) -> list[Finding]:
    """Load and de-duplicate findings from several reports (same fingerprint -> one finding)."""
    seen: dict[str, Finding] = {}
    for path in paths:
        for f in load_file(path):
            if f.id not in seen or f.severity.rank > seen[f.id].severity.rank:
                seen[f.id] = f
    return list(seen.values())
