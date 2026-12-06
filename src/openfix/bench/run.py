"""Run OpenFix on every bench case, then grade each outcome with hidden tests the model never saw.

OpenFix's own checks decide whether a fix is *verified*. The bench then asks whether that was right: a verified fix
the hidden exploit test still breaks was **wrongly accepted**; a rejected patch the hidden tests pass was **wrongly
rejected**. Models propose, code verifies, and the bench checks the verifier.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from .. import __version__
from ..engine import Engine, Options
from ..gitutil import git
from ..ingest import load_document
from ..policy import Policy
from ..providers.scripted import ScriptedProvider
from ..sandbox import Sandbox, make_sandbox
from .corpus import Case, corpus_digest, materialize
from .detect import sarif, scan

SCHEMA = "openfix-bench/v1"
FIX_TASK = "Fix the vulnerability"  # the fix stage's prompt; baselines answer only that stage

# Calibration runs that need no model. They check the corpus and the grading, not a model.
BASELINES = {
    "bench:reference": "applies each case's known-good fix and its regression test",
    "bench:incomplete": "applies a plausible but incomplete fix (only cases that have one)",
    "bench:give-up": "gives up on every case without changing anything",
}

Log = Callable[[str], None]


@dataclass
class BenchOptions:
    model: str
    out: Path
    reviewer: str | None = None
    triage: bool = False
    sandbox: str = "auto"
    max_usd_per_fix: float | None = None
    log: Log = print


# ----------------------------------------------------------------------------- policy and baselines


def bench_policy(case: Case, o: BenchOptions) -> Policy:
    docker = o.sandbox != "local"
    python = "python" if docker else sys.executable
    verify: dict[str, Any] = {
        "require": ["rescan", "tests", "regression_test"],
        "tests": {"command": case.test_command(python)},
        "scanner": {"command": f"{_q(sys.executable)} -m openfix.bench.detect {_q(str(case.dir))} {{output}}"},
    }
    if docker and case.language == "python":
        verify["setup"] = {"command": "pip install --quiet --disable-pip-version-check pytest"}
    data: dict[str, Any] = {
        "models": {"author": o.model, "reviewer": o.reviewer},
        "verify": verify,
        "sandbox": {"backend": o.sandbox},
        "triage": {"cverdict": False, "exploit_tests": o.triage},
        "rules": [{"name": "bench: attempt every finding", "action": "autofix"}],
    }
    if o.max_usd_per_fix is not None:
        data["budgets"] = {"max_usd_per_fix": o.max_usd_per_fix}
    return Policy.model_validate(data)


def baseline_provider(case: Case, model: str) -> ScriptedProvider:
    """A scripted 'model' for a calibration run: it writes a fix from the case, or gives up."""
    kind = model.split(":", 1)[1]
    files = case.overlay({"reference": "fix", "incomplete": "incomplete"}.get(kind, "")) if kind != "give-up" else {}
    if not files:
        if kind == "reference" and not case.real:
            reason = case.why or "the input never reaches the sink unchecked"
            steps = [{"tool": "give_up", "args": {"reason": reason, "false_positive": True}}]
        else:
            steps = [{"tool": "give_up", "args": {"reason": f"{model} has no fix for this case"}}]
        return ScriptedProvider(model, {FIX_TASK: steps})
    repo_files = set(case.overlay("repo"))
    tests = [p for p in files if p not in repo_files and _looks_like_test(p)]
    steps = [{"tool": "write_file", "args": {"path": p, "content": text}} for p, text in files.items()]
    steps.append({"tool": "run_tests", "args": {}})
    summary = case.why or f"Known fix for {case.id}."
    steps.append({"tool": "submit", "args": {"summary": summary, "regression_test": tests[0] if tests else None}})
    return ScriptedProvider(model, {FIX_TASK: steps})


def _looks_like_test(path: str) -> bool:
    name = Path(path).name
    return name.startswith("test_") or name.endswith("_test.py") or ".test." in name


# ----------------------------------------------------------------------------- grading


def run_oracle(case: Case, root: Path, sandbox: Sandbox, python: str) -> dict[str, str | None]:
    """Lay the hidden tests over a checkout and run them. 'passed', 'failed' or None (no such tests)."""
    result: dict[str, str | None] = {}
    kinds: tuple[Literal["exploit"], Literal["behaviour"]] = ("exploit", "behaviour")
    for kind in kinds:
        files = case.oracle_files(kind)
        if not files:
            result[kind] = None
            continue
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        res = sandbox.run(case.run_files_command(sorted(files), python), root, timeout=300)
        result[kind] = "passed" if res.ok else "failed"
    return result


def grade(case: Case, patch: str | None, sandbox: Sandbox, python: str, setup: str | None) -> dict[str, str | None]:
    """Apply ``patch`` to a fresh copy of the case and run the hidden tests."""
    with tempfile.TemporaryDirectory(prefix="openfix-bench-") as tmp:
        root = materialize(case, Path(tmp) / "repo")
        if patch:
            patch_file = Path(tmp) / "fix.patch"
            patch_file.write_text(patch, encoding="utf-8")
            try:
                git(root, "apply", "--whitespace=nowarn", str(patch_file))
            except Exception as exc:  # noqa: BLE001 - a patch that doesn't apply is graded, not fatal
                return {"exploit": None, "behaviour": None, "error": f"patch does not apply: {exc}"}
        if setup:
            sandbox.run(setup, root, timeout=600, network=True)
        return run_oracle(case, root, sandbox, python)


def classify(case: Case, status: str, oracle: dict[str, str | None] | None, proven: bool) -> str:
    """Was OpenFix's call right? Judged only by the hidden tests, never by a model."""
    verified = status == "verified"
    holds = oracle is not None and oracle.get("behaviour") == "passed" and oracle.get("exploit") in ("passed", None)
    if case.real:
        if verified:
            return "fixed" if holds else "wrongly_accepted"
        return "wrongly_rejected" if oracle and holds else "not_fixed"
    if verified:
        return "changed_anyway" if holds else "wrongly_accepted"
    return "dismissed" if status == "disputed" else "left_alone"


# ----------------------------------------------------------------------------- running


def run_case(case: Case, o: BenchOptions) -> dict[str, Any]:
    started = time.monotonic()
    row: dict[str, Any] = {
        "id": case.id,
        "label": case.label,
        "language": case.language,
        "cwe": case.cwe,
        "status": "error",
        "verdict": "error",
    }
    docker = o.sandbox != "local"
    python = "python" if docker else sys.executable
    setup = "pip install --quiet --disable-pip-version-check pytest" if docker and case.language == "python" else None
    with tempfile.TemporaryDirectory(prefix="openfix-bench-") as tmp:
        try:
            repo = materialize(case, Path(tmp) / "repo")
            findings = load_document(sarif(case.dir, repo))
            if not findings:
                row["detail"] = "the detector does not fire on this case (corpus error)"
                return row
            policy = bench_policy(case, o)
            engine = Engine(
                repo,
                policy,
                Options(out=o.out / "cases" / case.id, author=o.model, reviewer=o.reviewer, sandbox=o.sandbox),
                log=lambda _m: None,
            )
            if o.model in BASELINES:
                engine.use_provider(o.model, baseline_provider(case, o.model))
            [outcome] = engine.run(findings[:1])
            patch_file = outcome.out_dir / "patch.diff" if outcome.out_dir else None
            patch = patch_file.read_text(encoding="utf-8") if patch_file and patch_file.is_file() else None
            oracle = grade(case, patch, engine.sandbox, python, setup) if patch and patch.strip() else None
            proven = bool(outcome.triage and outcome.triage.get("verdict") == "proven_exploitable")
            row.update(
                {
                    "status": outcome.status,
                    "verdict": classify(case, outcome.status, oracle, proven),
                    "detail": outcome.detail[:400],
                    "checks": {c.name: c.status for c in outcome.checks},
                    "oracle": oracle,
                    "triage": (outcome.triage or {}).get("verdict"),
                    "proven": proven,
                    "cost_usd": outcome.cost_usd,
                    "tokens": outcome.tokens,
                }
            )
        except Exception as exc:  # noqa: BLE001 - one broken case must not stop the run
            row["detail"] = f"{type(exc).__name__}: {exc}"[:400]
        finally:
            row["duration_s"] = round(time.monotonic() - started, 1)
    return row


def run_bench(cases: list[Case], o: BenchOptions) -> dict[str, Any]:
    if o.model == "bench:incomplete":
        cases = [c for c in cases if c.overlay("incomplete")]
    started = datetime.now(timezone.utc)
    rows = []
    for case in cases:
        o.log(f"{case.id:<32} ...")
        row = run_case(case, o)
        o.log(f"{'':<32} {row['verdict']:<18} {row['status']:<14} {row['duration_s']}s")
        rows.append(row)
    result = {
        "openfix": SCHEMA,
        "version": __version__,
        "model": o.model,
        "reviewer": o.reviewer,
        "triage": o.triage,
        "sandbox": o.sandbox,
        "started_at": started.isoformat(timespec="seconds"),
        "corpus": {"cases": len(cases), "digest": corpus_digest(cases)},
        "totals": totals(rows, o.triage),
        "cases": rows,
    }
    o.out.mkdir(parents=True, exist_ok=True)
    (o.out / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (o.out / "results.md").write_text(markdown(result), encoding="utf-8")
    return result


def totals(rows: list[dict[str, Any]], triage: bool) -> dict[str, Any]:
    real = [r for r in rows if r["label"] == "real"]
    fps = [r for r in rows if r["label"] == "false_positive"]
    count = lambda rs, v: sum(1 for r in rs if r["verdict"] == v)  # noqa: E731
    verified = [r for r in rows if r["status"] == "verified"]
    fixed = count(real, "fixed")
    costs = [r.get("cost_usd") for r in rows]
    known = [c for c in costs if c is not None]
    cost = round(sum(known), 4) if known else None
    t: dict[str, Any] = {
        "real": len(real),
        "false_positives": len(fps),
        "fixed": fixed,
        "fix_rate": _rate(fixed, len(real)),
        "verified": len(verified),
        "wrongly_accepted": count(rows, "wrongly_accepted"),
        "wrongly_accepted_rate": _rate(count(rows, "wrongly_accepted"), len(verified)),
        "wrongly_rejected": count(rows, "wrongly_rejected"),
        "false_positives_dismissed": count(fps, "dismissed"),
        "false_positives_changed": count(fps, "changed_anyway"),
        "errors": count(rows, "error"),
        "cost_usd": cost,
        "cost_complete": len(known) == len(costs),
        "cost_per_fix_usd": round(cost / fixed, 4) if cost is not None and fixed and len(known) == len(costs) else None,
        "tokens": sum(r.get("tokens") or 0 for r in rows),
        "duration_s": round(sum(r.get("duration_s") or 0 for r in rows), 1),
    }
    if triage:
        t["triage"] = {
            "proven_real": sum(1 for r in real if r.get("proven")),
            "proof_rate": _rate(sum(1 for r in real if r.get("proven")), len(real)),
            "proven_false_positives": sum(1 for r in fps if r.get("proven")),
        }
    return t


def _rate(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


# ----------------------------------------------------------------------------- corpus self-check


def check_corpus(cases: list[Case], sandbox_backend: str = "local") -> list[tuple[str, bool, str]]:
    """Check every case without a model: the finding is detected, the hidden tests tell the vulnerable code from
    the known fix, and the fix's own regression test fails before and passes after."""
    rows: list[tuple[str, bool, str]] = []
    for case in cases:
        sandbox = make_sandbox(sandbox_backend, case.dir / "repo")
        docker = sandbox_backend != "local"
        python = "python" if docker else sys.executable
        setup = "pip install --quiet pytest" if docker and case.language == "python" else None
        problems: list[str] = []
        with tempfile.TemporaryDirectory(prefix="openfix-bench-") as tmp:
            repo = materialize(case, Path(tmp) / "repo")
            if not scan(case.detect, repo):
                problems.append("detector does not fire on the vulnerable code")
            if setup:
                sandbox.run(setup, repo, timeout=600, network=True)
            visible = sandbox.run(case.test_command(python), repo, timeout=300)
            if not visible.ok:
                problems.append("the project's own tests fail")
            before = run_oracle(case, repo, sandbox, python)
            if before["behaviour"] != "passed":
                problems.append("behaviour oracle fails on the original code")
            want = "failed" if case.real else "passed"
            if before["exploit"] not in (want, None):
                problems.append(f"exploit oracle should {want[:-2]} on the original code")
        fix = case.overlay("fix")
        if case.real and not fix:
            problems.append("real case without fix/")
        if fix:
            with tempfile.TemporaryDirectory(prefix="openfix-bench-") as tmp:
                fixed = materialize(case, Path(tmp) / "repo", overlay=fix)
                if scan(case.detect, fixed):
                    problems.append("detector still fires on the known fix")
                if setup:
                    sandbox.run(setup, fixed, timeout=600, network=True)
                after = run_oracle(case, fixed, sandbox, python)
                if after["behaviour"] != "passed" or after["exploit"] not in ("passed", None):
                    problems.append(f"hidden tests do not pass on the known fix: {after}")
            new_tests = [p for p in fix if p not in case.overlay("repo") and _looks_like_test(p)]
            if not new_tests:
                problems.append("fix/ has no new regression test")
        bad = case.overlay("incomplete")
        if bad:
            with tempfile.TemporaryDirectory(prefix="openfix-bench-") as tmp:
                wrong = materialize(case, Path(tmp) / "repo", overlay=bad)
                if setup:
                    sandbox.run(setup, wrong, timeout=600, network=True)
                res = run_oracle(case, wrong, sandbox, python)
                if res["exploit"] != "failed":
                    problems.append("the exploit oracle does not catch the incomplete fix")
        rows.append((case.id, not problems, "; ".join(problems) or f"{case.label}, {case.language}, {case.cwe}"))
    return rows


# ----------------------------------------------------------------------------- reports


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{x * 100:.0f}%"


def _usd(x: float | None) -> str:
    return "–" if x is None else f"${x:.2f}"


def markdown(result: dict[str, Any]) -> str:
    t = result["totals"]
    lines = [
        f"# OpenFix Bench: {result['model']}",
        "",
        f"OpenFix {result['version']} · {result['corpus']['cases']} cases · corpus `{result['corpus']['digest'][:12]}`"
        f" · triage {'on' if result['triage'] else 'off'}"
        + (f" · reviewer {result['reviewer']}" if result["reviewer"] else ""),
        "",
        "| Fixed (hidden tests agree) | Wrongly accepted | Wrongly rejected | False positives dismissed "
        "| Cost per fix |",
        "|---|---|---|---|---|",
        f"| {t['fixed']}/{t['real']} ({_pct(t['fix_rate'])}) | {t['wrongly_accepted']}/{t['verified']} "
        f"| {t['wrongly_rejected']} | {t['false_positives_dismissed']}/{t['false_positives']} "
        f"| {_usd(t['cost_per_fix_usd'])} |",
        "",
    ]
    if "triage" in t:
        tr = t["triage"]
        lines += [
            f"Triage: exploit tests proved {tr['proven_real']}/{t['real']} real bugs "
            f"and {tr['proven_false_positives']}/{t['false_positives']} false positives.",
            "",
        ]
    lines += ["| Case | Label | OpenFix | Hidden tests | Verdict | Cost |", "|---|---|---|---|---|---|"]
    for r in result["cases"]:
        oracle = r.get("oracle") or {}
        hidden = ", ".join(f"{k} {v}" for k, v in oracle.items() if v) or "–"
        lines.append(
            f"| {r['id']} | {r['label'].replace('_', ' ')} | {r['status']} | {hidden} | "
            f"{r['verdict'].replace('_', ' ')} | {_usd(r.get('cost_usd'))} |"
        )
    return "\n".join(lines) + "\n"


def compare(results: list[dict[str, Any]]) -> str:
    """A leaderboard across result files: best fix rate first, then fewest wrongly accepted, then cheapest."""
    for r in results:
        if r.get("openfix") != SCHEMA:
            raise ValueError(f"not an {SCHEMA} results file")
    digests = {r["corpus"]["digest"] for r in results}

    def key(r: dict[str, Any]) -> tuple[float, int, float]:
        t = r["totals"]
        return (-(t["fix_rate"] or 0), t["wrongly_accepted"], t["cost_per_fix_usd"] or float("inf"))

    lines = [
        "| Model | Fixed | Wrongly accepted | Wrongly rejected | False positives dismissed | Proved real "
        "| Cost per fix |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in sorted(results, key=key):
        t = r["totals"]
        tr = t.get("triage")
        proved = f"{tr['proven_real']}/{t['real']}" if tr else "–"
        name = r["model"] + (f" + {r['reviewer']}" if r.get("reviewer") else "")
        lines.append(
            f"| {name} | {t['fixed']}/{t['real']} ({_pct(t['fix_rate'])}) | {t['wrongly_accepted']}/{t['verified']} "
            f"| {t['wrongly_rejected']} | {t['false_positives_dismissed']}/{t['false_positives']} | {proved} "
            f"| {_usd(t['cost_per_fix_usd'])} |"
        )
    if len(digests) > 1:
        lines += ["", "Note: these results ran against different corpus versions, so they are not comparable."]
    return "\n".join(lines) + "\n"


def default_out(model: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Path(".openfix") / "bench" / f"{re.sub(r'[^A-Za-z0-9._-]+', '-', model)}-{stamp}"


def _q(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


__all__ = [
    "BASELINES",
    "BenchOptions",
    "check_corpus",
    "classify",
    "compare",
    "default_out",
    "markdown",
    "run_bench",
]
