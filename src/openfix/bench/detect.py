"""The bench's bundled detector: ``python -m openfix.bench.detect CASE_DIR OUTPUT.sarif``.

Deterministic and dependency-free, so every run of the bench scans the same way. It reports the case's rule at each
line matching ``detect.pattern``, unless a sanitizer pattern (``detect.unless``) appears in the file.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from .corpus import Detect, load_case


def scan(rule: Detect, root: Path) -> list[dict[str, Any]]:
    target = root / rule.file
    if not target.is_file():
        return []
    text = target.read_text(encoding="utf-8", errors="replace")
    if any(re.search(u, text) for u in rule.unless):
        return []
    pattern = re.compile(rule.pattern)
    return [
        {
            "ruleId": rule.rule,
            "level": "error",
            "message": {"text": rule.message},
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": rule.file}, "region": {"startLine": n}}}],
        }
        for n, line in enumerate(text.splitlines(), 1)
        if pattern.search(line)
    ]


def sarif(case_dir: Path, root: Path) -> dict[str, Any]:
    case = load_case(case_dir)
    driver = {"name": "openfix-bench", "rules": [{"id": case.detect.rule, "properties": {"tags": [case.cwe]}}]}
    return {"version": "2.1.0", "runs": [{"tool": {"driver": driver}, "results": scan(case.detect, root)}]}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("usage: python -m openfix.bench.detect CASE_DIR OUTPUT.sarif", file=sys.stderr)
        return 2
    out = Path(args[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(sarif(Path(args[0]), Path.cwd())), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
