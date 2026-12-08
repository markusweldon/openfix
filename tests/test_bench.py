"""OpenFix Bench: the corpus, the hidden-test grading, the baselines and the leaderboard."""

import json
import shutil

import pytest

from openfix.bench import BenchOptions, check_corpus, compare, load_corpus, markdown, run_bench
from openfix.bench.corpus import Detect, load_case
from openfix.bench.detect import scan
from openfix.bench.run import classify
from openfix.cli import main


@pytest.fixture(scope="module")
def corpus():
    return load_corpus()


def opts(tmp_path, model, **kw):
    return BenchOptions(model=model, out=tmp_path / "out", sandbox="local", log=lambda _m: None, **kw)


def test_corpus_checks_out(corpus):
    # Every case: detected, own tests pass, hidden tests fail on the bug and pass on the known fix, and catch the
    # incomplete fix where there is one.
    rows = check_corpus(corpus)
    assert [r for r in rows if not r[1]] == []
    assert {c.label for c in corpus} == {"real", "false_positive"}
    assert {c.language for c in corpus} == {"python", "javascript"}


def test_reference_fixes_every_real_case_and_dismisses_every_false_positive(corpus, tmp_path):
    result = run_bench(corpus, opts(tmp_path, "bench:reference"))
    t = result["totals"]
    assert t["fixed"] == t["real"] > 0
    assert t["wrongly_accepted"] == t["wrongly_rejected"] == t["errors"] == 0
    assert t["false_positives_dismissed"] == t["false_positives"] > 0
    real = [r for r in result["cases"] if r["label"] == "real"]
    assert all(
        r["checks"] | {"attack_variants": "-"}
        == {"rescan": "passed", "tests": "passed", "regression_test": "passed", "attack_variants": "-"}
        for r in real
    )
    # Every known fix blocks OpenFix's attack variants; deserialisation has none.
    assert {r["id"]: r["checks"]["attack_variants"] for r in real if r["checks"]["attack_variants"] != "passed"} == {
        "py-deserialization": "not_run"
    }
    saved = json.loads((tmp_path / "out" / "results.json").read_text())
    assert saved["openfix"] == "openfix-bench/v1" and saved["corpus"]["digest"] == result["corpus"]["digest"]
    assert f"| {t['real']}/{t['real']} (100%) | 0/{t['real']} |" in (tmp_path / "out" / "results.md").read_text()


def test_attack_variants_catch_fixes_that_pass_every_other_check(corpus, tmp_path):
    ids = ("py-path-traversal", "py-command-injection", "js-open-redirect", "py-deserialization")
    result = run_bench([c for c in corpus if c.id in ids], opts(tmp_path, "bench:incomplete"))
    by = {r["id"]: r for r in result["cases"]}
    # Strips "../" once: tests, regression test and rescan all pass, but OpenFix's "....//" variant gets through.
    assert by["py-path-traversal"]["checks"] == {
        "rescan": "passed",
        "tests": "passed",
        "regression_test": "passed",
        "attack_variants": "failed",
    }
    assert by["py-path-traversal"]["status"] == "failed" and by["py-path-traversal"]["verdict"] == "not_fixed"
    assert by["js-open-redirect"]["checks"]["attack_variants"] == "failed"  # "//evil.example" starts with "/"
    # Still shell=True: the rescan catches this one too.
    assert by["py-command-injection"]["checks"]["rescan"] == "failed"
    # A blocklist around pickle has no string variants to try, so only the hidden tests see through it.
    assert by["py-deserialization"]["checks"]["attack_variants"] == "not_run"
    assert by["py-deserialization"]["verdict"] == "wrongly_accepted"
    assert by["py-deserialization"]["oracle"] == {"exploit": "failed", "behaviour": "passed"}
    assert result["totals"]["wrongly_accepted"] == 1


def test_give_up_changes_nothing(corpus, tmp_path):
    cases = [c for c in corpus if c.id in ("py-sql-injection", "fp-py-sql-sort-column")]
    result = run_bench(cases, opts(tmp_path, "bench:give-up"))
    assert [(r["status"], r["verdict"], r["oracle"]) for r in result["cases"]] == [
        ("no_fix", "left_alone", None),
        ("no_fix", "not_fixed", None),
    ]
    assert result["totals"]["fix_rate"] == 0 and result["totals"]["cost_per_fix_usd"] is None


def test_triage_track_is_recorded(corpus, tmp_path):
    cases = [c for c in corpus if c.id == "py-path-traversal"]
    result = run_bench(cases, opts(tmp_path, "bench:reference", triage=True))
    # A baseline writes no exploit test, so nothing is proven, and the fix still goes through.
    assert result["cases"][0]["triage"] == "needs_review" and result["cases"][0]["verdict"] == "fixed"
    assert result["totals"]["triage"] == {"proven_real": 0, "proof_rate": 0.0, "proven_false_positives": 0}
    assert "Triage: exploit tests proved 0/1" in markdown(result)


@pytest.mark.parametrize(
    "label, status, oracle, verdict",
    [
        ("real", "verified", {"exploit": "passed", "behaviour": "passed"}, "fixed"),
        ("real", "verified", {"exploit": "failed", "behaviour": "passed"}, "wrongly_accepted"),
        ("real", "verified", {"exploit": "passed", "behaviour": "failed"}, "wrongly_accepted"),
        ("real", "failed", {"exploit": "passed", "behaviour": "passed"}, "wrongly_rejected"),
        ("real", "unverified", {"exploit": "failed", "behaviour": "passed"}, "not_fixed"),
        ("real", "no_fix", None, "not_fixed"),
        ("false_positive", "disputed", None, "dismissed"),
        ("false_positive", "verified", {"exploit": "passed", "behaviour": "passed"}, "changed_anyway"),
        ("false_positive", "verified", {"exploit": "passed", "behaviour": "failed"}, "wrongly_accepted"),
        ("false_positive", "no_fix", None, "left_alone"),
    ],
)
def test_classify(corpus, label, status, oracle, verdict):
    case = next(c for c in corpus if c.label == label)
    assert classify(case, status, oracle, proven=False) == verdict


def test_detector(tmp_path):
    (tmp_path / "app.py").write_text("x = 1\nopen(os.path.join(BASE, name))\n")
    rule = Detect(rule="r", message="m", file="app.py", pattern=r"open\(os\.path\.join\(")
    [hit] = scan(rule, tmp_path)
    assert hit["locations"][0]["physicalLocation"]["region"]["startLine"] == 2
    assert scan(rule.model_copy(update={"unless": ["realpath"]}), tmp_path) == [hit]
    (tmp_path / "app.py").write_text("p = os.path.realpath(x)\nopen(os.path.join(BASE, name))\n")
    assert scan(rule.model_copy(update={"unless": ["realpath"]}), tmp_path) == []
    assert scan(rule.model_copy(update={"file": "missing.py"}), tmp_path) == []


def test_case_validation(corpus, tmp_path):
    src = next(c for c in corpus if c.id == "py-sql-injection").dir
    bad = tmp_path / "renamed"
    shutil.copytree(src, bad)
    with pytest.raises(ValueError, match="must match its directory"):
        load_case(bad)
    ok = tmp_path / "py-sql-injection"
    shutil.copytree(src, ok)
    for f in (ok / "oracle").glob("*exploit*"):
        f.unlink()
    with pytest.raises(ValueError, match="exploit oracle"):
        load_case(ok)


def result(model, fixed, wrong, cost, digest="d1", reviewer=None):
    t = {
        "real": 8,
        "false_positives": 3,
        "fixed": fixed,
        "fix_rate": fixed / 8,
        "verified": fixed + wrong,
        "wrongly_accepted": wrong,
        "wrongly_rejected": 0,
        "false_positives_dismissed": 1,
        "cost_per_fix_usd": cost,
    }
    return {
        "openfix": "openfix-bench/v1",
        "model": model,
        "reviewer": reviewer,
        "corpus": {"digest": digest},
        "totals": t,
    }


def test_compare_ranks_by_fixes_then_wrong_accepts_then_cost():
    board = compare([result("a:cheap", 6, 1, 0.1), result("b:best", 7, 0, 0.9), result("c:careful", 6, 0, 0.5)])
    order = [line.split("|")[1].strip() for line in board.splitlines()[2:]]
    assert order == ["b:best", "c:careful", "a:cheap"]
    assert "not comparable" not in board
    assert "not comparable" in compare([result("a:x", 1, 0, 1.0), result("b:y", 1, 0, 1.0, digest="d2")])
    assert "a:x + r:z" in compare([result("a:x", 1, 0, 1.0, reviewer="r:z")])
    with pytest.raises(ValueError):
        compare([{"openfix": "something-else"}])


def test_cli(tmp_path, capsys):
    assert main(["bench", "--list"]) == 0
    out = capsys.readouterr().out
    assert "py-path-traversal" in out and "false positive" in out
    assert main(["bench"]) == 2
    files = []
    for name, fixed in (("a", 3), ("b", 5)):
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps(result(f"{name}:m", fixed, 0, 1.0)))
        files.append(str(p))
    capsys.readouterr()
    assert main(["bench", "--compare", *files]) == 0
    board = capsys.readouterr().out
    assert board.index("b:m") < board.index("a:m")
    assert main(["bench", "--only", "js-open-redirect", "--check"]) == 0
    assert "ok    js-open-redirect" in capsys.readouterr().out
