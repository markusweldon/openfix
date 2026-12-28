"""Attack variants: OpenFix, not the model, tries known bypasses against every fix.

A regression test written by the model only tries the attack the model thought of, so a fix that strips ``../``
once passes it while ``....//`` still escapes. For each weakness class below, OpenFix keeps a fixed list of the
standard bypasses. The regression test reads them from the ``OPENFIX_ATTACKS`` environment variable (a JSON list
of strings), fills in its own placeholders, and asserts that the attack's effect did not happen for any of them.

``verify.check_attack_variants`` then decides, by running the test three times, never by asking a model:

1. original code, one harmless input: must pass (the test honours the variable and judges the effect);
2. original code, every variant: must fail (the variants reach the vulnerability);
3. patched code, every variant: must pass (no variant gets through).
"""

from __future__ import annotations

import json
import os
import shlex
from dataclasses import dataclass

ENV = "OPENFIX_ATTACKS"


@dataclass(frozen=True)
class AttackSet:
    name: str
    cwes: tuple[str, ...]
    effect: str  # what the regression test asserts did NOT happen
    placeholders: tuple[tuple[str, str], ...]  # (placeholder, what the test replaces it with)
    benign: str  # an input that never triggers the effect
    variants: tuple[str, ...]
    tip: str = ""

    def describe_placeholders(self) -> str:
        if not self.placeholders:
            return "They contain no placeholders: use each string as the attacker's input, unchanged."
        parts = "; ".join(f"`{p}` with {meaning}" for p, meaning in self.placeholders)
        return f"Replace {parts}. Use plain text replacement, not a format function."


SETS: tuple[AttackSet, ...] = (
    AttackSet(
        name="path traversal",
        cwes=("CWE-22", "CWE-23", "CWE-36", "CWE-73"),
        effect="the protected file's contents are returned (or the file is written)",
        placeholders=(
            ("{target}", "the protected file's path relative to the parent of the allowed directory"),
            ("{abs}", "the protected file's absolute path"),
        ),
        benign="openfix-benign.txt",
        variants=(
            "../{target}",
            "....//{target}",
            "..././{target}",
            "....\\/{target}",
            "./../{target}",
            "..//{target}",
            "openfix/../../{target}",
            "..%2f{target}",
            "%2e%2e%2f{target}",
            "..%252f{target}",
            "..\\{target}",
            "{abs}",
        ),
    ),
    AttackSet(
        name="OS command injection",
        cwes=("CWE-78", "CWE-77", "CWE-88"),
        effect="the marker file exists",
        placeholders=(("{marker}", "the absolute path of a marker file in a temporary directory"),),
        benign="openfix-benign",
        variants=(
            "x; touch {marker}",
            "x && touch {marker}",
            "x || touch {marker}",
            "x | touch {marker}",
            "x $(touch {marker})",
            "x `touch {marker}`",
            "x\ntouch {marker}",
            "$(touch {marker})",
            "x;touch${IFS}{marker}",
            "x'; touch {marker}; '",
            'x"; touch {marker}; "',
        ),
    ),
    AttackSet(
        name="SQL injection",
        cwes=("CWE-89", "CWE-564"),
        effect="the query returns any row (or changes any data) for a value that matches nothing",
        placeholders=(("{value}", "a value that matches no row"),),
        benign="{value}",
        variants=(
            "{value}' OR '1'='1",
            "{value}' OR 1=1 --",
            "{value}\\' OR 1=1 --",
            "{value}') OR ('1'='1",
            "{value}' OR 'a'='a' --",
            '{value}" OR "1"="1',
            '{value}" OR 1=1 --',
            "{value} OR 1=1",
            "{value}' OR 1=1 #",
        ),
    ),
    AttackSet(
        name="server-side request forgery",
        cwes=("CWE-918",),
        effect="a request reaches a loopback, link-local or private address",
        placeholders=(("{path}", "a path on the internal host, such as /latest/meta-data/"),),
        benign="https://example.com{path}",
        variants=(
            "http://169.254.169.254{path}",
            "http://127.0.0.1{path}",
            "http://localhost{path}",
            "http://LOCALHOST{path}",
            "http://127.1{path}",
            "http://0.0.0.0{path}",
            "http://2130706433{path}",
            "http://0x7f000001{path}",
            "http://0177.0.0.1{path}",
            "http://[::1]{path}",
            "http://[::ffff:127.0.0.1]{path}",
            "http://user@127.0.0.1{path}",
            "http://127.0.0.1:80{path}",
            "HTTP://127.0.0.1{path}",
        ),
        tip="Fake the HTTP client and record every URL or address it is asked for; never make a real request.",
    ),
    AttackSet(
        name="open redirect",
        cwes=("CWE-601",),
        effect="the redirect sends the browser to evil.example",
        placeholders=(),
        benign="/openfix-benign",
        variants=(
            "https://evil.example/",
            "http://evil.example/",
            "//evil.example/",
            "///evil.example/",
            "/\\evil.example/",
            "\\\\evil.example/",
            "/\t/evil.example/",
            "https:evil.example",
            "HTTPS://evil.example/",
        ),
        tip="Judge the target the way a browser does: resolve it against your own site's origin "
        "(in JavaScript, new URL(location, origin)), so backslashes count as slashes and tabs are ignored.",
    ),
    AttackSet(
        name="prototype pollution",
        cwes=("CWE-1321",),
        effect="({}).polluted is defined afterwards (delete it in a finally block)",
        placeholders=(),
        benign='{"openfix": "benign"}',
        variants=(
            '{"__proto__": {"polluted": "yes"}}',
            '{"constructor": {"prototype": {"polluted": "yes"}}}',
            '{"a": {"__proto__": {"polluted": "yes"}}}',
            '{"\\u005f_proto__": {"polluted": "yes"}}',
            '{"a": {"constructor": {"prototype": {"polluted": "yes"}}}}',
        ),
        tip="Each attack is JSON text: pass it in the way the application receives untrusted input.",
    ),
    AttackSet(
        name="cross-site scripting",
        cwes=("CWE-79", "CWE-80"),
        effect="the output contains the attack as live markup or a script URL (escaped text is fine)",
        placeholders=(),
        benign="openfix benign",
        variants=(
            "<script>alert(1)</script>",
            "<ScRiPt>alert(1)</ScRiPt>",
            "<img src=x onerror=alert(1)>",
            "<svg onload=alert(1)>",
            '"><script>alert(1)</script>',
            "'><img src=x onerror=alert(1)>",
            "<scr<script>ipt>alert(1)</script>",
            "javascript:alert(1)",
            '<a href="javascript:alert(1)">x</a>',
        ),
    ),
)


def attack_set(cwes: list[str] | tuple[str, ...]) -> AttackSet | None:
    wanted = {c.strip().upper() for c in cwes}
    return next((s for s in SETS if wanted.intersection(s.cwes)), None)


def with_attacks(command: str, attacks: list[str]) -> str | None:
    """The test command with OPENFIX_ATTACKS set, for the POSIX shell both sandboxes use."""
    if os.name == "nt":
        return None
    return f"{ENV}={shlex.quote(json.dumps(attacks))} {command}"


def instructions(s: AttackSet, tool: bool = True) -> str:
    """What the model is told about writing a regression test that OpenFix can vary."""
    tip = f" {s.tip}" if s.tip else ""
    return (
        f"OpenFix will attack your fix with {len(s.variants)} known variants of this {s.name} attack. Write the "
        f"regression test so that, when the environment variable {ENV} is set, it reads a JSON list of attack "
        f"strings from it and tries every one; when it is not set, it uses your own attack(s). "
        f"{s.describe_placeholders()} For every attack, assert only that {s.effect}: an error, an exception or a "
        f"refusal counts as blocked, so catch them. Put the attack in the assertion message.{tip}"
        + (" Use try_attacks to run the variants against your fix before you submit." if tool else "")
    )
