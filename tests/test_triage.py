"""Tier 0 triage: path classes, dev-only and never-imported dependencies, policy keys, priority order."""

import json
import subprocess

import pytest

from openfix.findings import Category, Epss, Finding, Location, Package, Severity, Signals
from openfix.policy import Action, Match, Policy
from openfix.triage import classify_path, enrich, order, priority_reasons


def code(path: str, severity: Severity = Severity.high, **signals) -> Finding:
    return Finding(
        tool="semgrep",
        rule_id=f"r-{path}",
        title="t",
        severity=severity,
        location=Location(path=path, start_line=1),
        signals=Signals.model_validate(signals),
    )


def dep(name: str, eco: str = "npm", manifest: str = "package.json", version: str = "1.0.0", **signals) -> Finding:
    return Finding(
        tool="snyk",
        rule_id=f"SNYK-{name}",
        title="t",
        severity=Severity.high,
        category=Category.sca,
        location=Location(path=manifest),
        package=Package(name=name, version=version, ecosystem=eco, manifest=manifest),
        signals=Signals.model_validate(signals),
    )


def write(root, files: dict) -> None:
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content if isinstance(content, str) else json.dumps(content))


# --------------------------------------------------------------------------- paths


@pytest.mark.parametrize(
    "path,expected",
    [
        ("src/app.py", None),
        ("src/auth/login.js", None),
        ("tests/test_api.py", "test"),
        ("app/test_views.py", "test"),
        ("pkg/server_test.go", "test"),
        ("web/src/Button.test.tsx", "test"),
        ("web/src/api.spec.ts", "test"),
        ("src/__tests__/a.js", "test"),
        ("src/test/java/com/x/UserTest.java", "test"),
        ("spec/models/user_spec.rb", "test"),
        ("testdata/payload.json", "test"),
        ("examples/demo-app/server.js", "example"),
        ("docs/guide/setup.py", "docs"),
        ("README.md", "docs"),
        ("static/js/jquery.min.js", "generated"),
        ("proto/user_pb2.py", "generated"),
        ("api/user.pb.go", "generated"),
        ("dist/bundle.js", "generated"),
        ("vendor/github.com/x/y/z.go", "library"),
        ("third_party/lib/a.c", "library"),
        ("src/contest.py", None),  # "test" inside a word is not a test file
        ("src/latest/handler.js", None),
    ],
)
def test_classify_path(path, expected):
    assert classify_path(path) == expected


def test_scanner_file_class_wins(tmp_path):
    f = code("tests/test_x.py", file_class="source")
    enrich([f], tmp_path)
    assert f.signals.file_class == "source"


# --------------------------------------------------------------------------- npm


def test_npm_scope_from_lockfile_including_transitive(tmp_path):
    write(
        tmp_path,
        {
            "package.json": {"dependencies": {"express": "^4"}, "devDependencies": {"jest": "^29"}},
            "package-lock.json": {
                "lockfileVersion": 3,
                "packages": {
                    "": {},
                    "node_modules/express": {"version": "4.17.1"},
                    "node_modules/jest": {"version": "29.0.0", "dev": True},
                    "node_modules/braces": {"version": "2.3.2", "dev": True},  # only pulled in by jest
                    "node_modules/qs": {"version": "6.7.0"},
                    "node_modules/express/node_modules/qs": {"version": "6.5.0"},
                    "node_modules/jest/node_modules/qs": {"version": "6.5.0", "dev": True},
                },
            },
        },
    )
    found = [
        dep("express", version="4.17.1"),
        dep("jest", version="29.0.0"),
        dep("braces", version="2.3.2"),
        dep("qs", version="6.5.0"),  # one copy is runtime: runtime wins
        dep("left-pad"),  # not installed at all
    ]
    enrich(found, tmp_path)
    assert [f.signals.dependency_scope for f in found] == [
        "runtime",
        "development",
        "development",
        "runtime",
        "unknown",
    ]
    assert [f.signals.dependency_relationship for f in found] == ["direct", "direct", "unknown", "unknown", "unknown"]


def test_npm_scope_from_package_json_without_lockfile(tmp_path):
    write(tmp_path, {"package.json": {"dependencies": {"a": "1"}, "devDependencies": {"b": "1"}}})
    found = [dep("a"), dep("b")]
    enrich(found, tmp_path)
    assert [f.signals.dependency_scope for f in found] == ["runtime", "development"]


def test_dependabot_scope_wins(tmp_path):
    write(tmp_path, {"package.json": {"devDependencies": {"a": "1"}}})
    f = dep("a", dependency_scope="runtime")
    enrich([f], tmp_path)
    assert f.signals.dependency_scope == "runtime"


def test_npm_imported(tmp_path):
    write(
        tmp_path,
        {
            "package.json": {
                "dependencies": {
                    "lodash": "1",
                    "@scope/pkg": "1",
                    "unused": "1",
                    "prettier": "1",
                    "babel-plugin-x": "1",
                },
                "scripts": {"fmt": "prettier --write ."},
            },
            "src/a.js": "const _ = require('lodash/fp');\n",
            "src/b.ts": 'import { x } from "@scope/pkg";\n',
            ".babelrc.json": {"plugins": ["babel-plugin-x"]},
            "README.md": "We used to depend on `unused` and 'unused'.",  # docs are not code
            "node_modules/unused/index.js": "require('unused')",  # not tracked anyway
        },
    )
    found = [dep(n) for n in ("lodash", "@scope/pkg", "unused", "prettier", "babel-plugin-x", "transitive-only")]
    enrich(found, tmp_path)
    assert [f.signals.imported for f in found] == [True, True, False, True, True, None]
    assert "never imported" in priority_reasons(found[2])


def test_monorepo_manifest_scopes_the_search(tmp_path):
    write(
        tmp_path,
        {
            "packages/api/package.json": {"dependencies": {"axios": "1"}},
            "packages/web/package.json": {"dependencies": {"axios": "1"}},
            "packages/web/src/x.js": "import axios from 'axios'",
        },
    )
    api, web = dep("axios", manifest="packages/api/package.json"), dep("axios", manifest="packages/web/package.json")
    enrich([api, web], tmp_path)
    assert (api.signals.imported, web.signals.imported) == (False, True)


def test_tracked_files_only_in_a_git_checkout(tmp_path):
    write(
        tmp_path,
        {"package.json": {"dependencies": {"a": "1"}}, "src/keep.js": "// nothing", "build/out.js": "require('a')"},
    )
    (tmp_path / ".gitignore").write_text("build/\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    f = dep("a")
    enrich([f], tmp_path)
    assert f.signals.imported is False  # the ignored build output doesn't count


# --------------------------------------------------------------------------- Go and Python


def test_go_direct_and_imported(tmp_path):
    write(
        tmp_path,
        {
            "go.mod": "module example.com/app\n\nrequire (\n\tgithub.com/gin-gonic/gin v1.9.0\n"
            "\tgithub.com/unused/mod v1.0.0\n\tgolang.org/x/net v0.1.0 // indirect\n)\n"
            "require github.com/single/line v1.0.0\n",
            "main.go": 'package main\nimport (\n\t"github.com/gin-gonic/gin/binding"\n\t"github.com/single/line"\n)\n',
        },
    )
    found = [
        dep(m, eco="Go", manifest="go.mod")
        for m in ("github.com/gin-gonic/gin", "github.com/unused/mod", "golang.org/x/net", "github.com/single/line")
    ]
    enrich(found, tmp_path)
    assert [f.signals.imported for f in found] == [True, False, None, True]


def test_python_scope(tmp_path):
    write(
        tmp_path,
        {
            "requirements.txt": "Django==4.2\nrequests>=2  # http\n",
            "requirements-dev.txt": "-r requirements.txt\npytest==7\nblack\n",
            "pyproject.toml": '[project]\ndependencies = ["PyYAML>=6"]\n'
            '[project.optional-dependencies]\ntest = ["coverage"]\n'
            '[dependency-groups]\nlint = ["ruff"]\n',
        },
    )
    names = ["django", "Requests", "pytest", "black", "pyyaml", "coverage", "ruff", "unknown-pkg"]
    found = [dep(n, eco="pip", manifest="requirements.txt") for n in names]
    enrich(found, tmp_path)
    scopes = [f.signals.dependency_scope for f in found]
    assert scopes[:4] == ["runtime", "runtime", "development", "development"]
    assert scopes[-1] == "unknown"
    try:
        import tomllib  # noqa: F401
    except ImportError:  # Python 3.10 doesn't read pyproject.toml
        return
    assert scopes[4:7] == ["runtime", "development", "development"]


# --------------------------------------------------------------------------- priority


def test_priority_order():
    low_exploited = dep("a", known_exploited=True)
    low_exploited.severity = Severity.low
    malicious = dep("m", malicious=True)
    poc = code("src/p.py", Severity.medium, exploit_maturity="poc")
    critical = code("src/c.py", Severity.critical)
    high_reachable = code("src/r.py", Severity.high, reachability="reachable", reachability_source="snyk")
    high_epss = code("src/e.py", Severity.high, epss=Epss(probability=0.4, source="snyk"))
    high_plain = code("src/h.py", Severity.high)
    critical_in_test = code("tests/test_c.py", Severity.critical, file_class="test")
    unreachable = code("src/u.py", Severity.critical, reachability="unreachable")
    dev_only = dep("d", dependency_scope="development")

    shuffled = [dev_only, high_plain, critical_in_test, unreachable, high_epss, poc, critical, high_reachable,
                low_exploited, malicious]  # fmt: skip
    assert order(shuffled) == [
        malicious,  # band 0: malicious or exploited in the wild, then by severity
        low_exploited,  # exploited beats any severity
        poc,  # band 1: a public exploit exists
        critical,  # band 2: by severity, then reachable, then EPSS
        high_reachable,
        high_epss,
        high_plain,
        critical_in_test,  # band 3: deprioritised (still fixed when the policy says so)
        unreachable,
        dev_only,
    ]


def test_priority_reasons_explain_the_order():
    f = dep("a", malicious=True, reachability="reachable", reachability_source="snyk", dependency_scope="development")
    f.signals.epss = Epss(probability=0.25, source="dependabot")
    assert priority_reasons(f) == ["malicious package", "reachable (snyk)", "EPSS 25%", "dev-only dependency"]
    assert priority_reasons(code("src/x.py")) == []


# --------------------------------------------------------------------------- policy keys


def test_policy_signal_keys():
    def m(**kw):
        return Match.model_validate(kw)

    unreachable = code("src/a.py", reachability="unreachable")
    unknown = code("src/b.py")
    assert m(reachable=False).matches(unreachable)
    assert not m(reachable=False).matches(unknown)  # unknown never matches false
    assert not m(reachable=True).matches(unknown)
    assert m(file_class=["test", "example"]).matches(code("t.py", file_class="test"))
    assert not m(file_class=["test"]).matches(unknown)
    assert m(scope=["development"]).matches(dep("x", dependency_scope="development"))
    assert not m(scope=["development"]).matches(dep("x"))
    assert m(imported=False).matches(dep("x", imported=False))
    assert not m(imported=False).matches(dep("x"))
    assert m(exploit=["mature", "poc"]).matches(dep("x", exploit_maturity="poc"))
    assert m(min_epss=0.1).matches(dep("x", epss={"probability": 0.2, "source": "snyk"}))
    assert not m(min_epss=0.1).matches(dep("x"))
    assert m(malicious=True).matches(dep("x", malicious=True))
    assert m(suppressed=True).matches(code("a.py", suppressed=True))
    assert m(relationship=["transitive"]).matches(dep("x", dependency_relationship="transitive"))
    with pytest.raises(ValueError):
        m(reachable="maybe-ish")
    with pytest.raises(ValueError):
        m(min_epss=5)


def test_policy_rule_uses_signals():
    policy = Policy.model_validate(
        {
            "rules": [
                {"match": {"file_class": ["test", "example", "docs"]}, "action": "propose"},
                {"match": {"category": ["sast"]}, "action": "autofix"},
            ]
        }
    )
    assert policy.decide(code("tests/test_a.py", file_class="test")).action is Action.propose
    assert policy.decide(code("src/a.py")).action is Action.autofix


def test_snyk_sample_end_to_end(tmp_path):
    """Snyk's own sample report against a project where sanitize-html is a dev dependency and grunt is unused."""
    from pathlib import Path

    from openfix.ingest import load_file

    write(
        tmp_path,
        {
            "package.json": {"dependencies": {"grunt": "1.4.1"}, "devDependencies": {"sanitize-html": "1.4.2"}},
            "src/a.js": "const s = require('sanitize-html')",
        },
    )
    found = {
        f.package.name: f for f in load_file(Path(__file__).parent / "fixtures/snyk/test-report-with-reachability.json")
    }
    enrich(list(found.values()), tmp_path)
    assert priority_reasons(found["sanitize-html"]) == ["reachable (snyk)", "dev-only dependency"]
    assert priority_reasons(found["grunt"]) == ["public PoC", "unreachable (snyk)", "never imported"]
