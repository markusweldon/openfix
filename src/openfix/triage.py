"""Tier 0 triage: free, deterministic checks that add evidence to findings. No model, no network.

Everything here is evidence, never a verdict: it fills in signals the scanner left unknown, sets the order findings
are worked on, and feeds policy rules. Nothing is dismissed because of it. Code that isn't called today can be
called after the next commit.

Checks:
  * where the code lives: tests, examples, docs, generated or vendored files (from the path alone)
  * whether a vulnerable dependency is development-only (lockfile or manifest)
  * whether a direct dependency is imported anywhere in the project (npm and Go)
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from .findings import Category, Finding, Signals
from .gitutil import git

MAX_FILES = 20_000
MAX_FILE_BYTES = 1024 * 1024

# --------------------------------------------------------------------------- where the code lives

TEST_DIRS = {
    "test", "tests", "__tests__", "spec", "specs", "testing", "testdata", "test-data", "test_data",
    "fixtures", "__fixtures__", "__mocks__", "e2e", "cypress",
}  # fmt: skip
TEST_FILES = re.compile(
    r"(^test_.*\.py$|_test\.(py|go)$|\.(test|spec)\.[cm]?[jt]sx?$|(Test|Tests|IT)\.(java|kt|cs)$|_spec\.rb$"
    r"|^conftest\.py$)"
)
EXAMPLE_DIRS = {"example", "examples", "sample", "samples", "demo", "demos"}
DOC_DIRS = {"doc", "docs", "documentation"}
DOC_FILES = re.compile(r"\.(md|mdx|rst|adoc)$", re.IGNORECASE)
GENERATED_DIRS = {"generated", "__generated__", "dist"}
GENERATED_FILES = re.compile(
    r"(\.min\.(js|css)$|_pb2(_grpc)?\.pyi?$|\.pb(\.gw)?\.go$|\.generated\.\w+$|\.g\.dart$|\.designer\.cs$)"
)
VENDORED_DIRS = {"vendor", "vendored", "third_party", "third-party", "thirdparty", "node_modules", "bower_components"}


def classify_path(path: str) -> str | None:
    """What kind of file a path is, from the path alone. ``None`` when nothing marks it (not a claim it's source)."""
    p = PurePosixPath(path.replace("\\", "/"))
    dirs = {d.lower() for d in p.parts[:-1]}
    name = p.name
    if dirs & TEST_DIRS or TEST_FILES.search(name):
        return "test"
    if dirs & EXAMPLE_DIRS:
        return "example"
    if dirs & DOC_DIRS or DOC_FILES.search(name):
        return "docs"
    if dirs & GENERATED_DIRS or GENERATED_FILES.search(name):
        return "generated"
    if dirs & VENDORED_DIRS:
        return "library"
    return None


# --------------------------------------------------------------------------- project files


class Project:
    """Read-only view of the project's tracked files."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._files: list[str] | None = None
        self._text: dict[str, str | None] = {}

    def files(self) -> list[str]:
        if self._files is None:
            try:
                out = git(self.root, "ls-files", "-z", "--", ".")
                self._files = [f for f in out.split("\0") if f][:MAX_FILES]
            except Exception:  # noqa: BLE001 - not a git checkout: walk the tree instead
                skip = {".git", "node_modules", ".venv", "venv", "__pycache__", ".openfix"}
                found: list[str] = []
                for p in sorted(self.root.rglob("*")):
                    if len(found) >= MAX_FILES:
                        break
                    rel = p.relative_to(self.root)
                    if p.is_file() and not set(rel.parts) & skip:
                        found.append(rel.as_posix())
                self._files = found
        return self._files

    def read(self, rel: str) -> str | None:
        if rel not in self._text:
            p = self.root / rel
            try:
                self._text[rel] = (
                    p.read_text(encoding="utf-8", errors="replace")
                    if p.is_file() and p.stat().st_size <= MAX_FILE_BYTES
                    else None
                )
            except OSError:
                self._text[rel] = None
        return self._text[rel]

    def json(self, rel: str) -> Any:
        text = self.read(rel)
        if text is None:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None


def _dir_of(manifest: str | None) -> str:
    if not manifest:
        return ""
    parent = PurePosixPath(manifest.replace("\\", "/")).parent.as_posix()
    return "" if parent == "." else parent


def _join(d: str, name: str) -> str:
    return f"{d}/{name}" if d else name


def _under(d: str, rel: str) -> bool:
    return not d or rel.startswith(d + "/")


# --------------------------------------------------------------------------- npm

NPM_DEP_FIELDS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
JS_LIKE = re.compile(r"\.([cm]?[jt]sx?|vue|svelte|astro|json|jsonc|ya?ml|html?)$", re.IGNORECASE)
NPM_SKIP = re.compile(r"(^|/)(package\.json|package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml)$")


def _npm_scope(project: Project, d: str, name: str, version: str | None) -> str:
    """runtime / development / unknown, from the lockfile (exact, includes transitive) or package.json."""
    for lock in ("package-lock.json", "npm-shrinkwrap.json"):
        data = project.json(_join(d, lock))
        packages = (data or {}).get("packages") if isinstance(data, dict) else None
        if isinstance(packages, dict):
            entries = [v for k, v in packages.items() if k.endswith(f"node_modules/{name}") and isinstance(v, dict)]
            if version and any(e.get("version") == version for e in entries):
                entries = [e for e in entries if e.get("version") == version]
            if entries:
                dev = all(e.get("dev") or e.get("devOptional") for e in entries)
                return "development" if dev else "runtime"
    pkg = project.json(_join(d, "package.json"))
    if isinstance(pkg, dict):
        if any(name in (pkg.get(f) or {}) for f in ("dependencies", "optionalDependencies", "peerDependencies")):
            return "runtime"
        if name in (pkg.get("devDependencies") or {}):
            return "development"
    return "unknown"


def _npm_imported(project: Project, d: str, names: Iterable[str]) -> dict[str, bool]:
    """For direct dependencies: does any tracked file refer to the package by name?

    A quoted ``"name"`` or ``"name/..."`` anywhere in code or config counts (imports, requires, dynamic imports,
    plugin names in config files), as does the name in a package.json script. Conservative on purpose: when in
    doubt it says "imported". A package that is only run through a differently named binary can still be reported
    as not imported; that lowers its priority and nothing else.
    """
    names = sorted(set(names))
    if not names:
        return {}
    found = {n: False for n in names}
    pkg = project.json(_join(d, "package.json"))
    scripts = " ".join(str(v) for v in ((pkg or {}).get("scripts") or {}).values()) if isinstance(pkg, dict) else ""
    for n in names:
        if re.search(rf"(^|[\s/'\"]){re.escape(n)}($|[\s/'\"@])", scripts):
            found[n] = True
    pattern = re.compile(r"""['"`](""" + "|".join(re.escape(n) for n in names) + r""")(?:/[^'"`\s]*)?['"`]""")
    for rel in project.files():
        if not _under(d, rel) or not JS_LIKE.search(rel) or NPM_SKIP.search(rel) or "node_modules/" in rel:
            continue
        if all(found.values()):
            break
        text = project.read(rel)
        if text:
            for m in pattern.finditer(text):
                found[m.group(1)] = True
    return found


# --------------------------------------------------------------------------- Go


def _go_direct(project: Project, d: str) -> set[str]:
    text = project.read(_join(d, "go.mod")) or ""
    direct: set[str] = set()
    block = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("require ("):
            block = True
            continue
        if block and s == ")":
            block = False
            continue
        body = s[len("require ") :] if s.startswith("require ") else s if block else ""
        if body and "// indirect" not in body:
            direct.add(body.split()[0])
    return direct


def _go_imported(project: Project, d: str, modules: Iterable[str]) -> dict[str, bool]:
    modules = sorted(set(modules))
    found = {m: False for m in modules}
    if not modules:
        return found
    pattern = re.compile(r'"(' + "|".join(re.escape(m) for m in modules) + r')(?:/[^"\s]*)?"')
    for rel in project.files():
        if not _under(d, rel) or not rel.endswith(".go") or rel.startswith("vendor/") or "/vendor/" in rel:
            continue
        text = project.read(rel)
        if text:
            for m in pattern.finditer(text):
                found[m.group(1)] = True
    return found


# --------------------------------------------------------------------------- Python

PY_DEV_WORDS = re.compile(r"(dev|test|lint|doc|typing)", re.IGNORECASE)
PY_REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _pep503(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _py_requirements(text: str) -> set[str]:
    names = set()
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        m = PY_REQ.match(line)
        if m:
            names.add(_pep503(m.group(1)))
    return names


def _py_scope(project: Project, d: str, name: str) -> str:
    want = _pep503(name)
    runtime = dev = False
    for rel in project.files():
        if PurePosixPath(rel).parent.as_posix() not in (d or ".", _join(d, "requirements")):
            continue
        base = PurePosixPath(rel).name
        if not (base.endswith(".txt") and "requirements" in rel.lower()):
            continue
        if want in _py_requirements(project.read(rel) or ""):
            if PY_DEV_WORDS.search(base):
                dev = True
            else:
                runtime = True
    pyproject = _toml(project.read(_join(d, "pyproject.toml")))
    if pyproject:
        proj = pyproject.get("project") or {}
        if want in _py_requirements("\n".join(proj.get("dependencies") or [])):
            runtime = True
        for group, reqs in (proj.get("optional-dependencies") or {}).items():
            if want in _py_requirements("\n".join(reqs or [])) and PY_DEV_WORDS.search(group):
                dev = True
        for reqs in (pyproject.get("dependency-groups") or {}).values():  # PEP 735: never installed for users
            if want in _py_requirements("\n".join(r for r in reqs or [] if isinstance(r, str))):
                dev = True
        poetry = (pyproject.get("tool") or {}).get("poetry") or {}
        if want in {_pep503(k) for k in poetry.get("dependencies") or {}}:
            runtime = True
        groups = [g.get("dependencies") or {} for g in (poetry.get("group") or {}).values() if isinstance(g, dict)]
        groups.append(poetry.get("dev-dependencies") or {})
        if any(want in {_pep503(k) for k in g} for g in groups):
            dev = True
    return "runtime" if runtime else "development" if dev else "unknown"


def _toml(text: str | None) -> dict[str, Any] | None:
    if not text:
        return None
    try:
        import tomllib  # Python 3.11+
    except ImportError:  # pragma: no cover - Python 3.10 skips pyproject.toml
        return None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    return data if isinstance(data, dict) else None


# --------------------------------------------------------------------------- enrich


NPM_ECOSYSTEMS = {"npm", "yarn", "pnpm", "node", "node-pkg", "javascript"}
GO_ECOSYSTEMS = {"go", "gomod", "gomodules", "golang"}
PY_ECOSYSTEMS = {"pypi", "pip", "poetry", "pipenv", "python", "python-pkg", "uv"}


def enrich(findings: list[Finding], root: Path) -> None:
    """Fill in signals the scanner left unknown. Scanner-reported values always win."""
    project = Project(root)
    npm_direct: dict[str, set[str]] = {}  # project dir -> direct dependencies to look for
    go_direct: dict[str, set[str]] = {}
    for f in findings:
        s = f.signals
        if s.file_class is None and f.location and f.location.path:
            s.file_class = classify_path(f.location.path)  # type: ignore[assignment]
        pkg = f.package
        if f.category is not Category.sca or not pkg or not pkg.name:
            continue
        eco = (pkg.ecosystem or "").lower()
        d = _dir_of(pkg.manifest or (f.location.path if f.location else None))
        if eco in NPM_ECOSYSTEMS:
            if s.dependency_scope == "unknown":
                s.dependency_scope = _npm_scope(project, d, pkg.name, pkg.version)  # type: ignore[assignment]
            manifest = project.json(_join(d, "package.json"))
            if isinstance(manifest, dict) and any(pkg.name in (manifest.get(x) or {}) for x in NPM_DEP_FIELDS):
                npm_direct.setdefault(d, set()).add(pkg.name)
                if s.dependency_relationship == "unknown":
                    s.dependency_relationship = "direct"
        elif eco in GO_ECOSYSTEMS:
            if pkg.name in _go_direct(project, d):
                go_direct.setdefault(d, set()).add(pkg.name)
                if s.dependency_relationship == "unknown":
                    s.dependency_relationship = "direct"
        elif eco in PY_ECOSYSTEMS and s.dependency_scope == "unknown":
            s.dependency_scope = _py_scope(project, d, pkg.name)  # type: ignore[assignment]

    npm_found = {d: _npm_imported(project, d, names) for d, names in npm_direct.items()}
    go_found = {d: _go_imported(project, d, mods) for d, mods in go_direct.items()}
    for f in findings:
        pkg = f.package
        if f.category is not Category.sca or not pkg or f.signals.imported is not None:
            continue
        d = _dir_of(pkg.manifest or (f.location.path if f.location else None))
        found = (npm_found if (pkg.ecosystem or "").lower() in NPM_ECOSYSTEMS else go_found).get(d, {})
        if pkg.name in found:
            f.signals.imported = found[pkg.name]


# --------------------------------------------------------------------------- priority

LOW_VALUE_FILES = {"test", "example", "docs", "generated", "library"}


def deprioritised(s: Signals) -> list[str]:
    """Why a finding goes to the back of the queue (it is still fixed when the policy says so)."""
    why = []
    if s.reachability == "unreachable":
        why.append(f"unreachable ({s.reachability_source})" if s.reachability_source else "unreachable")
    if s.imported is False:
        why.append("never imported")
    if s.dependency_scope == "development":
        why.append("dev-only dependency")
    if s.file_class in LOW_VALUE_FILES:
        why.append(f"{s.file_class} code" if s.file_class != "library" else "vendored code")
    if s.suppressed:
        why.append("suppressed")
    return why


def priority_reasons(f: Finding) -> list[str]:
    s = f.signals
    up = []
    if s.malicious:
        up.append("malicious package")
    if s.known_exploited:
        src = s.known_exploited_source
        up.append(f"exploited in the wild ({src})" if src else "exploited in the wild")
    if s.exploit_maturity in ("mature", "poc"):
        up.append("mature exploit" if s.exploit_maturity == "mature" else "public PoC")
    if s.reachability == "reachable":
        up.append(f"reachable ({s.reachability_source})" if s.reachability_source else "reachable")
    if s.epss and s.epss.probability >= 0.1:
        up.append(f"EPSS {s.epss.probability:.0%}")
    return up + deprioritised(s)


def band(f: Finding) -> int:
    """0 malicious or exploited · 1 exploit available · 2 everything else · 3 deprioritised."""
    s = f.signals
    if s.malicious or s.known_exploited:
        return 0
    if deprioritised(s):
        return 3
    if s.exploit_maturity in ("mature", "poc"):
        return 1
    return 2


def priority_key(f: Finding) -> tuple[Any, ...]:
    s = f.signals
    return (
        band(f),
        -f.severity.rank,
        {"reachable": 0, "unknown": 1, "unreachable": 2}[s.reachability],
        {"mature": 0, "poc": 1}.get(s.exploit_maturity, 2),
        -(s.epss.probability if s.epss else 0.0),
        -(s.vendor_priority or 0.0),
        f.tool.lower(),
        f.rule_id,
    )


def order(findings: list[Finding]) -> list[Finding]:
    """Most urgent first, so budgets go to what matters."""
    return sorted(findings, key=priority_key)
