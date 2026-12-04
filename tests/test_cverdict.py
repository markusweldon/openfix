"""CVErdict enrichment: exploited in the wild, exploit maturity and EPSS per CVE, without sending a CVE ID."""

import json
from pathlib import Path

import pytest

from openfix.cverdict import Source, enrich, shard_of
from openfix.engine import Engine, Options
from openfix.findings import Category, Epss, Finding, Package, Signals
from openfix.policy import Match, Policy
from openfix.triage import priority_reasons

BASE = "https://example.test/v1"
COLS = ["id", "pub", "cna", "v", "p", "t", "s", "tier", "x", "w", "k", "ai", "c", "r", "cv", "e", "kd", "b"]


def row(cve, x=0, w=0, k=0, e=None, r=(), tier="quiet"):
    return [cve, "2020-01-01T00:00:00Z", "cna", "", "", "t", 20, tier, x, w, k, 0, [], list(r), None, e, None, None]


def tables():
    recent = {
        "generated_at": "2026-12-04T07:54:45.465Z",
        "cves": {
            "cols": COLS,
            "rows": [
                row("CVE-2021-44228", x=1, w=1, k=1, e=0.99999, tier="exploited"),
                row("CVE-2026-0002", e=0.3, r=["x.poc"], tier="likely"),
                row("CVE-2026-0003", x=1, tier="exploited"),  # exploited per a vendor flag, not in KEV
            ],
        },
    }
    older = {"generated_at": "2026-12-04T07:54:45.465Z", "cves": {"cols": COLS, "rows": [row("CVE-2020-8203", e=0.05)]}}
    return recent, older


def detail(cve, **kw):
    d = {"id": cve, "kev": None, "epss": None, "exploits": {}, "score": {"tier": "quiet"}}
    d.update(kw)
    return d


class FakeWeb:
    def __init__(self, shards=None, fail=False):
        self.calls: list[str] = []
        recent, older = tables()
        self.files = {f"{BASE}/packages.json": recent, f"{BASE}/packages-older.json": older}
        for cve, d in (shards or {}).items():
            self.files.setdefault(f"{BASE}/cve/{shard_of(cve)}.json", {"items": {}})["items"][cve] = d
        self.fail = fail

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        if self.fail:
            raise OSError("network is unreachable")
        if url.startswith(f"{BASE}/cve/"):
            return json.dumps(self.files.get(url, {"items": {}})).encode()  # every shard exists, maybe empty
        return json.dumps(self.files[url]).encode()


def sca(*cves, **signals) -> Finding:
    return Finding(
        tool="trivy",
        rule_id=cves[0] if cves else "x",
        title="t",
        category=Category.sca,
        advisories=list(cves),
        package=Package(name="p", ecosystem="npm"),
        signals=Signals.model_validate(signals),
    )


def test_shard_matches_cverdict():
    assert shard_of("CVE-2026-96951") == "a5"  # the example in CVErdict's docs/DATA.md
    assert shard_of(" cve-2026-96951 ") == "a5"


def test_from_the_package_tables():
    web = FakeWeb()
    found = [sca("CVE-2021-44228"), sca("CVE-2026-0002"), sca("CVE-2026-0003"), sca("CVE-2020-8203")]
    assert enrich(found, Source(BASE, fetch=web)) == 4
    log4shell, poc, vendor, old = (f.signals for f in found)
    assert log4shell.known_exploited is True and log4shell.known_exploited_source == "CISA KEV"
    assert log4shell.exploit_maturity == "mature"
    assert log4shell.epss is not None and log4shell.epss.probability == 0.99999
    assert log4shell.epss.source == "cverdict 2026-12-04"
    assert poc.known_exploited is False and poc.exploit_maturity == "poc"
    assert vendor.known_exploited is True and vendor.known_exploited_source == "cverdict 2026-12-04"
    assert old.known_exploited is False and old.exploit_maturity == "unknown"  # no evidence is not "none"
    assert all("/cve/" not in u for u in web.calls)  # no shard needed


def test_from_a_detail_shard_and_missing_means_not_listed():
    web = FakeWeb(
        shards={
            "CVE-2023-1111": detail(
                "CVE-2023-1111",
                kev={"date_added": "2023-05-01"},
                epss={"score": 0.7, "percentile": 0.98},
                exploits={"nuclei": [{"path": "x.yaml"}]},
                score={"tier": "exploited"},
            ),
            "CVE-2026-2222": detail("CVE-2026-2222", exploits={"exploitdb": [{"id": "1"}]}),
        }
    )
    kev, edb, missing = sca("CVE-2023-1111"), sca("CVE-2026-2222"), sca("CVE-1999-0001")
    enrich([kev, edb, missing], Source(BASE, fetch=web))
    assert kev.signals.known_exploited is True and kev.signals.known_exploited_source == "CISA KEV"
    assert kev.signals.exploit_maturity == "mature"
    assert kev.signals.epss == Epss(probability=0.7, percentile=0.98, source="cverdict 2026-12-04")
    assert edb.signals.exploit_maturity == "poc" and edb.signals.known_exploited is False
    # Every exploited CVE has a shard, so absence means none of the exploited lists name it.
    assert missing.signals.known_exploited is False


def test_never_sends_a_cve_id():
    web = FakeWeb()
    cves = ["CVE-2021-44228", "CVE-2023-1111", "CVE-1999-0001"]
    enrich([sca(c) for c in cves], Source(BASE, fetch=web))
    assert not [u for u in web.calls if any(c.lower() in u.lower() for c in cves)]
    assert len([u for u in web.calls if "/cve/" in u]) == 2  # one shard per CVE outside the tables, at most


def test_scanner_values_win_and_maturity_only_rises():
    keep = Epss(probability=0.01, source="snyk")
    f = sca("CVE-2021-44228", epss=keep, exploit_maturity="poc")
    g = sca("CVE-2020-8203", exploit_maturity="mature")
    enrich([f, g], Source(BASE, fetch=FakeWeb()))
    assert f.signals.epss == keep  # the scanner's own EPSS stays
    assert f.signals.exploit_maturity == "mature"  # raised by Metasploit / Nuclei evidence
    assert g.signals.exploit_maturity == "mature"  # never lowered


def test_several_cves_take_the_strongest_evidence():
    f = sca("CVE-2020-8203", "CVE-2021-44228")
    enrich([f], Source(BASE, fetch=FakeWeb()))
    assert f.signals.known_exploited is True and f.signals.epss.probability == 0.99999


def test_offline_leaves_signals_unknown():
    notes = []
    f = sca("CVE-2021-44228")
    assert enrich([f], Source(BASE, fetch=FakeWeb(fail=True)), notes.append) == 0
    assert f.signals.known_exploited is None and f.signals.epss is None
    assert "unavailable" in notes[0]


def test_cache_is_used_when_offline(tmp_path):
    enrich([sca("CVE-2021-44228")], Source(BASE, cache_dir=tmp_path, fetch=FakeWeb()))
    notes = []
    f = sca("CVE-2021-44228")
    for p in tmp_path.iterdir():  # make the copy stale, then go offline
        import os

        os.utime(p, (0, 0))
    enrich([f], Source(BASE, cache_dir=tmp_path, fetch=FakeWeb(fail=True), log=notes.append), notes.append)
    assert f.signals.known_exploited is True
    assert any("cached copy" in n for n in notes)


def test_findings_without_a_cve_fetch_nothing():
    web = FakeWeb()
    code = Finding(tool="semgrep", rule_id="r", title="t")
    assert enrich([code, sca()], Source(BASE, fetch=web)) == 0
    assert web.calls == []


def test_policy_exploited_key_and_priority():
    exploited = sca("CVE-2021-44228")
    enrich([exploited], Source(BASE, fetch=FakeWeb()))
    assert Match(exploited=True).matches(exploited)
    assert not Match(exploited=True).matches(sca("CVE-2020-8203"))  # unknown: matches neither
    assert not Match(exploited=False).matches(sca("CVE-2020-8203"))
    assert priority_reasons(exploited)[0] == "exploited in the wild (CISA KEV)"


@pytest.mark.parametrize("offline_env,switch,expect_calls", [("1", True, False), ("", False, False), ("", True, True)])
def test_engine_respects_offline_and_policy(tmp_path, monkeypatch, offline_env, switch, expect_calls):
    import subprocess

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "a.txt").write_text("x")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", "i"],
        cwd=tmp_path,
        check=True,
    )
    monkeypatch.setenv("OPENFIX_OFFLINE", offline_env)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    web = FakeWeb()
    monkeypatch.setattr("openfix.cverdict.http_fetch", web)
    policy = Policy.model_validate({"triage": {"cverdict": switch, "cverdict_url": BASE}})
    engine = Engine(Path(tmp_path), policy, Options(out=tmp_path / "out"), log=lambda _m: None)
    [(f, _d)] = engine.plan([sca("CVE-2021-44228")])
    assert bool(web.calls) is expect_calls
    assert (f.signals.known_exploited is True) is expect_calls
