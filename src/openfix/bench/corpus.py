"""OpenFix Bench cases: a vulnerable project, the finding, a known fix, and hidden tests that grade any fix.

A case is a directory:

    case.yaml       what the case is, how its finding is detected, real or false positive
    repo/           the project as the model sees it (or ``source.git`` for a real upstream commit)
    fix/            the known-good fix: files that replace or join files in repo/ (real cases)
    incomplete/     optional: a plausible fix that is wrong, used to check the grading
    oracle/         hidden tests the model never sees:
                      exploit:   pass once the attack no longer works (they fail on vulnerable code)
                      behaviour: pass while the project still does its job
"""

from __future__ import annotations

import hashlib
import shutil
import sys
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from ..gitutil import git

LANGUAGES = ("python", "javascript")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Detect(Strict):
    """A deliberately simple, deterministic detector: a pattern that marks the vulnerable construction.

    ``unless`` lists sanitizer patterns: if any appears in the file, the finding is not reported, the way rule
    engines treat recognised sanitizers. A fix that only fools the detector is caught by the hidden tests.
    """

    rule: str
    message: str
    file: str
    pattern: str
    unless: list[str] = Field(default_factory=list)


class GitSource(Strict):
    git: str
    commit: str


class Case(Strict):
    id: str
    title: str
    language: Literal["python", "javascript"]
    cwe: str
    severity: Literal["critical", "high", "medium", "low"] = "high"
    label: Literal["real", "false_positive"]
    summary: str
    why: str = ""  # why it is a false positive, or what the known fix does
    detect: Detect
    source: GitSource | None = None
    references: list[str] = Field(default_factory=list)

    # Filled in by the loader.
    dir: Path = Field(default=Path("."), exclude=True)

    @property
    def real(self) -> bool:
        return self.label == "real"

    def overlay(self, name: str) -> dict[str, str]:
        """Files of an overlay directory (fix/, incomplete/, oracle/), keyed by repo-relative path."""
        root = self.dir / name
        if not root.is_dir():
            return {}
        return {
            p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(root.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts
        }

    def oracle_files(self, kind: Literal["exploit", "behaviour"]) -> dict[str, str]:
        return {k: v for k, v in self.overlay("oracle").items() if f"oracle_{kind}" in Path(k).name}

    def test_command(self, python: str = sys.executable) -> str:
        if self.language == "python":
            return f"{python} -m pytest -q -p no:cacheprovider"
        return "node --test"

    def run_files_command(self, files: list[str], python: str = sys.executable) -> str:
        quoted = " ".join(_q(f) for f in files)
        if self.language == "python":
            return f"{python} -m pytest -q -p no:cacheprovider {quoted}"
        return f"node --test {quoted}"


def default_corpus() -> Path:
    """The corpus shipped with OpenFix: inside the wheel, or bench/corpus in a source checkout."""
    here = Path(__file__).resolve().parent
    for candidate in (here.parent / "bench_corpus", here.parents[2] / "bench" / "corpus"):
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError("the OpenFix Bench corpus is not installed; pass --corpus DIR")


def load_case(path: Path) -> Case:
    data = yaml.safe_load((path / "case.yaml").read_text(encoding="utf-8")) or {}
    case = Case.model_validate(data)
    case.dir = path.resolve()
    if case.id != path.name:
        raise ValueError(f"{path}: case id {case.id!r} must match its directory name")
    if case.source is None and not (path / "repo").is_dir():
        raise ValueError(f"{path}: a case needs repo/ or source.git")
    if not case.oracle_files("behaviour"):
        raise ValueError(f"{path}: oracle/ needs at least one behaviour test (name containing oracle_behaviour)")
    if case.real and not case.oracle_files("exploit"):
        raise ValueError(f"{path}: a real case needs an exploit oracle (name containing oracle_exploit)")
    return case


def load_corpus(root: Path | None = None, only: list[str] | None = None) -> list[Case]:
    root = root or default_corpus()
    cases = [load_case(p) for p in sorted(root.iterdir()) if (p / "case.yaml").is_file()]
    if only:
        wanted = set(only)
        cases = [c for c in cases if c.id in wanted or c.language in wanted or c.label in wanted]
    if not cases:
        raise ValueError(f"no bench cases found in {root}" + (f" matching {', '.join(only)}" if only else ""))
    return cases


def corpus_digest(cases: list[Case]) -> str:
    """One digest over every file of every case, so results name exactly what they ran against."""
    h = hashlib.sha256()
    for c in cases:
        for p in sorted(c.dir.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                h.update(f"{c.id}/{p.relative_to(c.dir).as_posix()}\0".encode())
                h.update(p.read_bytes())
    return h.hexdigest()


def materialize(case: Case, dest: Path, overlay: dict[str, str] | None = None, commit: bool = True) -> Path:
    """Create the case's project as a fresh git repository at ``dest`` (optionally with files laid over it)."""
    if case.source:
        git(dest.parent, "clone", "--quiet", case.source.git, str(dest))
        git(dest, "checkout", "--quiet", "--detach", case.source.commit)
    else:
        shutil.copytree(case.dir / "repo", dest, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
        if commit:
            git(dest, "init", "--quiet", "-b", "main")
    for rel, text in (overlay or {}).items():
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    if commit and not case.source:
        git(dest, "add", "-A")
        git(
            dest,
            "-c",
            "user.name=OpenFix Bench",
            "-c",
            "user.email=bench@openfix.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "--quiet",
            "--no-verify",
            "-m",
            f"bench: {case.id}",
        )
    return dest


def _q(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"
