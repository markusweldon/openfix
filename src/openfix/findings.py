"""Normalized finding model shared by every importer, the policy engine and the agent."""

from __future__ import annotations

import hashlib
import json
import re
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field

SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


class Severity(str, Enum):
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"
    info = "info"

    @property
    def rank(self) -> int:
        return ["info", "low", "medium", "high", "critical"].index(self.value)


class Category(str, Enum):
    sast = "sast"  # first-party code
    sca = "sca"  # vulnerable dependency
    secrets = "secrets"
    iac = "iac"
    container = "container"
    other = "other"


class Location(BaseModel):
    path: str
    start_line: int | None = None
    end_line: int | None = None
    snippet: str | None = None


class Package(BaseModel):
    name: str
    version: str | None = None
    ecosystem: str | None = None  # npm, pypi, go, maven, ...
    fixed_versions: list[str] = Field(default_factory=list)
    manifest: str | None = None  # e.g. package.json


Reachability = Literal["reachable", "unreachable", "unknown"]
ExploitMaturity = Literal["mature", "poc", "none", "unknown"]
Confidence = Literal["high", "medium", "low"]
DependencyScope = Literal["runtime", "development", "unknown"]
DependencyRelationship = Literal["direct", "transitive", "unknown"]
FileClass = Literal["source", "test", "example", "docs", "generated", "library"]
FixStatus = Literal["available", "no_fix", "unknown"]
SecretValidity = Literal["valid", "invalid", "unknown"]

MAX_TAINT_STEPS = 50


class TaintStep(BaseModel):
    """One step of the scanner's source-to-sink path."""

    path: str
    line: int | None = None
    column: int | None = None
    snippet: str | None = None  # redacted
    note: str | None = None  # the scanner's label for the step, e.g. "user input"


class Epss(BaseModel):
    probability: float  # 0-1
    percentile: float | None = None  # 0-1
    source: str


class Signals(BaseModel):
    """Evidence the scanner (or OpenFix) already has about a finding, normalised across tools.

    Signals are untrusted input like the rest of the report: they set priority and seed tests, but never dismiss a
    finding on their own. Anything a tool didn't say stays ``unknown`` / ``None``, never a negative.
    """

    taint_path: list[TaintStep] = Field(default_factory=list)
    reachability: Reachability = "unknown"
    reachability_source: str | None = None
    exploit_maturity: ExploitMaturity = "unknown"
    known_exploited: bool | None = None  # exploited in the wild (CISA KEV, EU KEV, CIRCL, CISA SSVC, vendor)
    known_exploited_source: str | None = None
    epss: Epss | None = None
    vendor_priority: float | None = None  # 0-1, normalised from the tool's own scale
    vendor_priority_source: str | None = None
    scanner_confidence: Confidence | None = None
    dependency_scope: DependencyScope = "unknown"
    dependency_relationship: DependencyRelationship = "unknown"
    imported: bool | None = None  # a direct dependency the project's own code refers to (OpenFix tier 0)
    file_class: FileClass | None = None
    fix_status: FixStatus = "unknown"
    secret_validity: SecretValidity = "unknown"  # noqa: S105 - a status word, not a secret
    proven: bool | None = None  # an exploit test written by OpenFix fails on the current code (tier 1)
    malicious: bool | None = None
    suppressed: bool | None = None  # a nosemgrep comment, SARIF suppression or platform ignore

    def known(self) -> dict[str, Any]:
        """Only the signals a tool actually reported (for receipts, summaries and prompts)."""
        default = Signals().model_dump(mode="json")
        return {k: v for k, v in self.model_dump(mode="json", exclude_none=True).items() if v != default[k]}


class Finding(BaseModel):
    """One security result, independent of the tool that produced it.

    Everything here except ``id`` is copied from scanner output and must be
    treated as untrusted data when it is shown to a model.
    """

    id: str = ""
    tool: str
    rule_id: str
    title: str
    message: str = ""
    severity: Severity = Severity.medium
    category: Category = Category.sast
    cwe: list[str] = Field(default_factory=list)
    advisories: list[str] = Field(default_factory=list)  # CVE / GHSA / tool ids
    location: Location | None = None
    package: Package | None = None
    help_uri: str | None = None
    signals: Signals = Field(default_factory=Signals)
    source_format: str = "unknown"
    raw: dict[str, Any] = Field(default_factory=dict, repr=False)

    def model_post_init(self, __context: Any) -> None:
        # Ids become directory and branch names, and reports are untrusted: only allow a safe charset.
        if not self.id or not SAFE_ID.fullmatch(self.id):
            self.id = self.fingerprint()

    def fingerprint(self) -> str:
        """Stable id: same tool + rule + place (or package) -> same id across runs."""
        place: Any
        if self.package:
            place = [self.package.name, self.package.version, sorted(self.advisories)]
        elif self.location:
            place = [self.location.path, self.location.start_line]
        else:
            place = [self.title]
        blob = json.dumps([self.tool.lower(), self.rule_id, place], sort_keys=True)
        return "of-" + hashlib.sha256(blob.encode()).hexdigest()[:12]

    def display_title(self) -> str:
        """The title, unless the scanner only filled in a placeholder (Semgrep: "Semgrep Finding: <rule>")."""
        generic = f"{self.tool.split()[0].lower()} finding" if self.tool else ""
        if not self.title or (generic and self.title.lower().startswith(generic)):
            return self.rule_id
        return self.title

    def short(self) -> str:
        where = ""
        if self.location:
            where = self.location.path + (f":{self.location.start_line}" if self.location.start_line else "")
        elif self.package:
            where = f"{self.package.name}@{self.package.version or '?'}"
        return f"[{self.severity.value}] {self.rule_id} {where}".strip()


SEVERITY_WORDS = {
    "critical": Severity.critical,
    "high": Severity.high,
    "error": Severity.high,
    "medium": Severity.medium,
    "moderate": Severity.medium,
    "warning": Severity.medium,
    "low": Severity.low,
    "note": Severity.low,
    "info": Severity.info,
    "informational": Severity.info,
    "none": Severity.info,
    "unknown": Severity.medium,
}


def severity_from(value: Any = None, score: Any = None) -> Severity:
    """Map a CVSS-like score or a tool's severity word onto Severity."""
    if score not in (None, ""):
        try:
            s = float(score)
        except (TypeError, ValueError):
            s = -1
        if s >= 9:
            return Severity.critical
        if s >= 7:
            return Severity.high
        if s >= 4:
            return Severity.medium
        if s > 0:
            return Severity.low
        if s == 0:
            return Severity.info
    return SEVERITY_WORDS.get(str(value or "unknown").strip().lower(), Severity.medium)
