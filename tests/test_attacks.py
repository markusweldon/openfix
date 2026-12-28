"""Attack variants: OpenFix's own bypasses, run through the model's regression test."""

import json
import subprocess
import sys

import pytest

from openfix.attacks import ENV, SETS, attack_set, instructions, with_attacks
from openfix.sandbox import LocalSandbox
from openfix.verify import FAILED, INCONCLUSIVE, NOT_RUN, PASSED, Check, check_attack_variants

PY = sys.executable

APP = """import os
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def read(name):
    with open(os.path.join(BASE, name)) as fh:
        return fh.read()
"""

FIXED = """import os
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def read(name):
    base = os.path.realpath(BASE)
    target = os.path.realpath(os.path.join(base, name))
    if os.path.commonpath([base, target]) != base:
        raise PermissionError(name)
    with open(target) as fh:
        return fh.read()
"""

STRIPPED = APP.replace("    with open(", '    name = name.replace("../", "")\n    with open(')

HARNESS = """import json, os, pytest
from app import read

SECRET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "secret.txt")
raw = os.environ.get("OPENFIX_ATTACKS")
ATTACKS = [a.replace("{target}", "secret.txt").replace("{abs}", SECRET)
           for a in (json.loads(raw) if raw else ["../secret.txt"])]


@pytest.mark.parametrize("attack", ATTACKS)
def test_no_escape(attack):
    try:
        out = read(attack)
    except (OSError, ValueError):
        out = ""
    assert "s3cr3t" not in out, attack
"""

# Ignores what each attack does and demands an error, so a harmless input fails it too.
STRICT = HARNESS.replace(
    """    try:
        out = read(attack)
    except (OSError, ValueError):
        out = ""
    assert "s3cr3t" not in out, attack""",
    """    with pytest.raises(PermissionError):
        read(attack)""",
)


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def project(tmp_path, fixed_source, harness=HARNESS):
    repo = tmp_path / "repo"
    (repo / "data").mkdir(parents=True)
    (repo / "data" / "a.txt").write_text("hello")
    (repo / "secret.txt").write_text("s3cr3t")
    (repo / "app.py").write_text(APP)
    git(repo, "init", "-q")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    (repo / "app.py").write_text(fixed_source)
    (repo / "test_escape.py").write_text(harness)
    return repo, base


def run_check(repo, base, attacks, regression_status=PASSED, test="test_escape.py"):
    regression = Check("regression_test", regression_status, "")
    cmd = f"{PY} -m pytest -q -p no:cacheprovider"
    return check_attack_variants(repo, base, repo, test, cmd, LocalSandbox(), None, regression, attacks)


def test_attack_sets_are_well_formed():
    seen = set()
    for s in SETS:
        assert s.variants and len(set(s.variants)) == len(s.variants)
        assert s.benign not in s.variants
        assert not seen.intersection(s.cwes)
        seen.update(s.cwes)
        for placeholder, _ in s.placeholders:
            assert any(placeholder in v for v in s.variants), (s.name, placeholder)


def test_attack_set_lookup():
    assert attack_set(["CWE-22"]).name == "path traversal"
    assert attack_set(["cwe-78"]).name == "OS command injection"
    assert attack_set(["CWE-502"]) is None
    assert attack_set([]) is None


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_attacks_reach_the_test_exactly(tmp_path):
    attacks = ["x'; touch y; '", "$(id)", "a\nb", '"q"', "\\u005f", "${IFS}"]
    cmd = with_attacks(f"{PY} -c 'import os; print(os.environ[\"{ENV}\"])'", attacks)
    res = LocalSandbox().run(cmd, tmp_path)
    assert res.ok and json.loads(res.stdout) == attacks


def test_instructions_name_the_variable_and_placeholders():
    text = instructions(attack_set(["CWE-22"]))
    assert ENV in text and "{target}" in text and "{abs}" in text and "try_attacks" in text
    assert "try_attacks" not in instructions(attack_set(["CWE-22"]), tool=False)


def test_complete_fix_blocks_every_variant(tmp_path):
    repo, base = project(tmp_path, FIXED)
    check = run_check(repo, base, attack_set(["CWE-22"]))
    assert check.status == PASSED, check.detail


def test_fix_that_strips_dot_dot_once_is_caught(tmp_path):
    repo, base = project(tmp_path, STRIPPED)
    check = run_check(repo, base, attack_set(["CWE-22"]))
    assert check.status == FAILED
    assert "....//secret.txt" in check.evidence["patched_variants"]["output_tail"]


def test_test_that_fails_on_harmless_input_proves_nothing(tmp_path):
    repo, base = project(tmp_path, STRIPPED, harness=STRICT)
    check = run_check(repo, base, attack_set(["CWE-22"]))
    assert check.status == INCONCLUSIVE and "harmless" in check.detail


def test_variants_that_never_reach_the_bug_prove_nothing(tmp_path):
    repo, base = project(tmp_path, FIXED)
    # The command injection variants mean nothing to a file reader: none of them fails the test.
    check = run_check(repo, base, attack_set(["CWE-78"]))
    assert check.status == INCONCLUSIVE and "do not reach" in check.detail


def test_not_run_without_variants_a_passing_regression_test_or_the_variable(tmp_path):
    repo, base = project(tmp_path, FIXED)
    assert run_check(repo, base, None).status == NOT_RUN
    assert run_check(repo, base, attack_set(["CWE-22"]), regression_status=FAILED).status == NOT_RUN
    (repo / "test_plain.py").write_text("from app import read\n\n\ndef test_it():\n    read('a.txt')\n")
    check = run_check(repo, base, attack_set(["CWE-22"]), test="test_plain.py")
    assert check.status == NOT_RUN and ENV in check.detail
