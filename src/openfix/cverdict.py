"""Exploitation evidence for every CVE, from CVErdict's open data (https://cverdict.dev).

For each CVE a finding names, CVErdict says whether it is exploited in the wild (CISA KEV, ENISA EU KEV, CIRCL,
CISA SSVC, the vendor), whether a Metasploit module or Nuclei template exists, whether there is a public PoC, and
its EPSS score. OpenFix uses it to fill in signals the scanner left unknown.

Privacy: OpenFix never sends a CVE ID anywhere. It downloads CVErdict's package-CVE tables whole, which cover the
CVEs that package advisories name (almost every dependency finding), and only for any other CVE fetches one of 256
detail shards, chosen by a hash of the ID, which also holds about 1/256 of all CVEs.

Like every signal, this is evidence for priority. It never dismisses a finding. Without network access every value
stays unknown and the run goes on.
"""

from __future__ import annotations

import gzip
import json
import os
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import __version__
from .findings import Epss, Finding

BASE_URL = "https://raw.githubusercontent.com/markusweldon/cverdict/data/v1"
TABLES = ("packages.json", "packages-older.json")
MAX_BYTES = 64 * 1024 * 1024
CACHE_SECONDS = 6 * 3600
TIMEOUT = 20

MATURITY_RANK = {"unknown": 0, "none": 1, "poc": 2, "mature": 3}
POC_CHIPS = {"x.poc", "x.exploitdb", "ssvc.poc", "vendor.poc"}
MATURE_CHIPS = {"x.metasploit", "x.nuclei"}

Fetch = Callable[[str], bytes]


def shard_of(cve: str) -> str:
    """CVErdict's shard: FNV-1a 32-bit of the upper-cased ID, modulo 256, as two hex digits."""
    h = 0x811C9DC5
    for ch in cve.strip().upper():
        h = ((h ^ ord(ch)) * 0x01000193) & 0xFFFFFFFF
    return f"{h % 256:02x}"


def http_fetch(url: str) -> bytes:
    req = urllib.request.Request(  # noqa: S310 - a fixed https URL
        url, headers={"Accept-Encoding": "gzip", "User-Agent": f"openfix/{__version__}"}
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310
        body = resp.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError(f"{url} is larger than {MAX_BYTES} bytes")
        if resp.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        return body


def default_cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "openfix" / "cverdict"


class Source:
    """CVErdict's data, fetched once per run and cached on disk for a few hours."""

    def __init__(
        self,
        base_url: str = BASE_URL,
        cache_dir: Path | None = None,
        fetch: Fetch | None = None,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.cache_dir = cache_dir
        self.fetch = fetch or http_fetch
        self.log = log or (lambda _m: None)
        self.generated_at: str | None = None
        self._rows: dict[str, dict[str, Any]] | None = None
        self._shards: dict[str, dict[str, Any] | None] = {}

    def _get(self, name: str) -> Any:
        cached = self.cache_dir / name.replace("/", "_") if self.cache_dir else None
        if cached and cached.is_file() and time.time() - cached.stat().st_mtime < CACHE_SECONDS:
            try:
                return json.loads(cached.read_bytes())
            except (OSError, json.JSONDecodeError):
                pass
        try:
            body = self.fetch(f"{self.base_url}/{name}")
            data = json.loads(body)
        except Exception as exc:  # noqa: BLE001 - offline or blocked: fall back to a stale copy, else unknown
            if cached and cached.is_file():
                self.log(f"note: CVErdict data unavailable ({type(exc).__name__}); using the cached copy")
                return json.loads(cached.read_bytes())
            raise
        if cached:
            try:
                cached.parent.mkdir(parents=True, exist_ok=True)
                cached.write_bytes(body)
            except OSError:
                pass
        return data

    def rows(self) -> dict[str, dict[str, Any]]:
        """CVE ID -> row (x: exploited, k: CISA KEV, w: weaponized, e: EPSS, r: chips, tier, s: score)."""
        if self._rows is None:
            rows: dict[str, dict[str, Any]] = {}
            for name in TABLES:
                data = self._get(name)
                table = (data or {}).get("cves") or {}
                cols = table.get("cols") or []
                for r in table.get("rows") or []:
                    row = dict(zip(cols, r, strict=False))
                    if isinstance(row.get("id"), str):
                        rows[row["id"].upper()] = row
                self.generated_at = self.generated_at or (data or {}).get("generated_at")
            self._rows = rows
        return self._rows

    def detail(self, cve: str) -> dict[str, Any] | None:
        """The CVE's detail record, or None when it isn't in any shard (not recent, not exploited, not woken)."""
        shard = shard_of(cve)
        if shard not in self._shards:
            data = self._get(f"cve/{shard}.json")
            self._shards[shard] = (data or {}).get("items") or {}
            self.generated_at = self.generated_at or (data or {}).get("generated_at")
        items = self._shards[shard] or {}
        return items.get(cve.upper())


def _cves(f: Finding) -> list[str]:
    return [a.upper() for a in f.advisories if a.upper().startswith("CVE-")]


def _evidence(cve: str, source: Source) -> dict[str, Any] | None:
    """What CVErdict knows about one CVE, normalised. None when it couldn't be looked up."""
    row = source.rows().get(cve)
    if row is not None:
        chips = set(row.get("r") or [])
        return {
            "exploited": bool(row.get("x")),
            "kev": bool(row.get("k")),
            "maturity": "mature" if row.get("w") or chips & MATURE_CHIPS else "poc" if chips & POC_CHIPS else None,
            "epss": row.get("e"),
            "percentile": None,
        }
    d = source.detail(cve)
    if d is None:
        # Every CVE in CISA KEV, ENISA EU KEV or CIRCL's exploited list has a detail shard, so "not exploited" here is
        # what the catalogs say, as of the data's date.
        return {"exploited": False, "kev": False, "maturity": None, "epss": None, "percentile": None}
    x = d.get("exploits") or {}
    poc = x.get("poc") or {}
    if x.get("metasploit") or x.get("nuclei"):
        maturity: str | None = "mature"
    elif x.get("exploitdb") or poc.get("vetted"):
        maturity = "poc"
    else:
        maturity = None
    epss = d.get("epss") or {}
    return {
        "exploited": (d.get("score") or {}).get("tier") == "exploited" or bool(d.get("kev")),
        "kev": bool(d.get("kev")),
        "maturity": maturity,
        "epss": epss.get("score"),
        "percentile": epss.get("percentile"),
    }


def enrich(findings: list[Finding], source: Source, log: Callable[[str], None] = lambda _m: None) -> int:
    """Fill in exploitation signals from CVErdict. Returns how many findings it had data for.

    Scanner-reported values win, except that evidence only ever raises exploit maturity, never lowers it.
    """
    wanted = [f for f in findings if _cves(f)]
    if not wanted:
        return 0
    try:
        source.rows()
    except Exception as exc:  # noqa: BLE001
        log(f"note: CVErdict data unavailable ({type(exc).__name__}: {exc}); exploitation signals stay unknown")
        return 0
    when = (source.generated_at or "")[:10]
    label = f"cverdict {when}".strip()
    enriched = 0
    for f in wanted:
        found = []
        for cve in _cves(f):
            try:
                ev = _evidence(cve, source)
            except Exception as exc:  # noqa: BLE001 - one missing shard must not stop the rest
                log(f"note: CVErdict lookup for {cve} failed ({type(exc).__name__})")
                ev = None
            if ev is not None:
                found.append(ev)
        if not found:
            continue
        enriched += 1
        s = f.signals
        if s.known_exploited is None or (s.known_exploited is False and any(e["exploited"] for e in found)):
            s.known_exploited = any(e["exploited"] for e in found)
            s.known_exploited_source = (
                ("CISA KEV" if any(e["kev"] for e in found) else label) if s.known_exploited else label
            )
        best = max((e["maturity"] for e in found if e["maturity"]), key=MATURITY_RANK.__getitem__, default=None)
        if best and MATURITY_RANK[best] > MATURITY_RANK[s.exploit_maturity]:
            s.exploit_maturity = best
        if s.epss is None:
            scored = [e for e in found if isinstance(e["epss"], (int, float))]
            if scored:
                top = max(scored, key=lambda e: e["epss"])
                s.epss = Epss(
                    probability=min(float(top["epss"]), 1.0),
                    percentile=top["percentile"] if isinstance(top["percentile"], (int, float)) else None,
                    source=label,
                )
    return enriched
