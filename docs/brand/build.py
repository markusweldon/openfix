# ruff: noqa: E501
"""Build the OpenFix brand images in docs/assets/.

Run from the repository root:

    uv run --with fonttools --with brotli python docs/brand/build.py

Writes logo-dark.svg, mark.svg, and the architecture, implementation, proof, receipt, schedule and
security diagrams (*-dark.svg). The README is dark only: every image sits on its own dark card, so it reads on
light and dark GitHub pages.
Pass --png to also render social-preview.png and copy it to site/public/og.png (needs Playwright; set CHROMIUM_PATH to use a specific Chromium).

Every SVG embeds a subset of Space Grotesk and JetBrains Mono (SIL OFL 1.1, see docs/brand/fonts/),
so the images look the same on every platform, including inside GitHub's <img> sandbox.
Brand rules live in docs/brand/README.md.
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import shutil
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets"
SITE_OG = HERE.parents[1] / "site" / "public" / "og.png"
ICONS = json.loads((HERE / "icons.json").read_text())

# --------------------------------------------------------------------------------------------
# Brand tokens
# --------------------------------------------------------------------------------------------

LIME = "#C6F432"  # Signal Lime: the brand colour. "Verified".
INK = "#0A0E16"  # Ink: the brand dark.

THEMES = {
    "dark": dict(
        name="dark",
        bg="#0A0E16",
        frame="#1C2433",
        dot="#182030",
        panel="#0F141F",
        raised="#141B28",
        line="#232D3F",
        text="#F2F5FA",
        muted="#A3ADBF",
        faint="#6C7689",
        glow=LIME,
        glow_opacity=0.10,
        tile=LIME,
        tile_ink=INK,
        icon="#DCE2EC",
        blue="#7DB2FF",
        blue_tint="#132541",
        violet="#BFA2FF",
        violet_tint="#241C40",
        lime=LIME,
        lime_text=LIME,
        lime_tint="#1D2A0B",
        amber="#FFBE5C",
        amber_tint="#33230B",
        neutral_tint="#1A2130",
        red="#FF7B72",
        red_tint="#3A1A1C",
    ),
}

FONTS = {
    ("sans", 400): "space-grotesk-latin-400-normal.woff2",
    ("sans", 500): "space-grotesk-latin-500-normal.woff2",
    ("sans", 700): "space-grotesk-latin-700-normal.woff2",
    ("mono", 500): "jetbrains-mono-latin-500-normal.woff2",
    ("mono", 700): "jetbrains-mono-latin-700-normal.woff2",
}
FAMILY = {
    "sans": "OFSans, 'Space Grotesk', -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif",
    "mono": "OFMono, 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
}
_ttf = {k: TTFont(HERE / "fonts" / v) for k, v in FONTS.items()}
_cmaps = {k: f.getBestCmap() for k, f in _ttf.items()}


def measure(s: str, size: float, font: str = "sans", weight: int = 500, ls: float = 0.0) -> float:
    f, cmap = _ttf[(font, weight)], _cmaps[(font, weight)]
    upm, hmtx = f["head"].unitsPerEm, f["hmtx"]
    w = sum(hmtx[cmap.get(ord(c), "space")][0] for c in s)
    return w * size / upm + ls * size * len(s)


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def f(n: float) -> str:
    return f"{n:.2f}".rstrip("0").rstrip(".")


# --------------------------------------------------------------------------------------------
# A tiny SVG canvas that remembers which glyphs it used, for font subsetting
# --------------------------------------------------------------------------------------------


class Canvas:
    def __init__(self, w: int, h: int, label: str):
        self.w, self.h, self.label = w, h, label
        self.defs: list[str] = []
        self.out: list[str] = []
        self.glyphs: dict[tuple[str, int], set[str]] = {}

    def add(self, s: str) -> None:
        self.out.append(s)

    def text(self, x, y, s, size, fill, font="sans", weight=500, anchor="start", ls=0.0, opacity=None):
        self.glyphs.setdefault((font, weight), set()).update(s)
        extra = f' letter-spacing="{f(ls * size)}"' if ls else ""
        extra += f' opacity="{opacity}"' if opacity is not None else ""
        self.add(
            f'<text x="{f(x)}" y="{f(y)}" font-family="{FAMILY[font]}" font-size="{f(size)}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{extra}>{esc(s)}</text>'
        )

    def spans(self, x, y, parts, size, font="sans", weight=500, anchor="start", ls=0.0):
        """parts: list of (text, fill) or (text, fill, weight). One <text> with coloured <tspan>s."""
        inner = []
        for p in parts:
            t, fill = p[0], p[1]
            w = p[2] if len(p) > 2 else weight
            self.glyphs.setdefault((font, w), set()).update(t)
            inner.append(f'<tspan fill="{fill}" font-weight="{w}">{esc(t)}</tspan>')
        extra = f' letter-spacing="{f(ls * size)}"' if ls else ""
        self.add(
            f'<text x="{f(x)}" y="{f(y)}" font-family="{FAMILY[font]}" font-size="{f(size)}" text-anchor="{anchor}"{extra}>{"".join(inner)}</text>'
        )

    def rect(self, x, y, w, h, rx=0, fill="none", stroke=None, sw=1, extra=""):
        s = f' stroke="{stroke}" stroke-width="{f(sw)}"' if stroke else ""
        self.add(f'<rect x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}" rx="{f(rx)}" fill="{fill}"{s}{extra}/>')

    def line(self, x1, y1, x2, y2, stroke, sw=1.5, extra=""):
        self.add(
            f'<line x1="{f(x1)}" y1="{f(y1)}" x2="{f(x2)}" y2="{f(y2)}" stroke="{stroke}" stroke-width="{f(sw)}"{extra}/>'
        )

    def path(self, d, fill="none", stroke=None, sw=1.5, extra=""):
        s = (
            f' stroke="{stroke}" stroke-width="{f(sw)}" stroke-linecap="round" stroke-linejoin="round"'
            if stroke
            else ""
        )
        self.add(f'<path d="{d}" fill="{fill}"{s}{extra}/>')

    def icon(self, name, x, y, size, fill):
        ic = ICONS[name]
        vb = [float(v) for v in ic["viewBox"].split()]
        h = size * vb[3] / vb[2]
        paths = "".join(f'<path d="{d}"/>' for d in ic["paths"])
        self.add(
            f'<svg x="{f(x)}" y="{f(y + (size - h) / 2)}" width="{f(size)}" height="{f(h)}" viewBox="{ic["viewBox"]}"><g fill="{fill}">{paths}</g></svg>'
        )

    def arrow(self, x1, y1, x2, y2, stroke, sw=1.75, head=6.0, dash=None):
        ang = math.atan2(y2 - y1, x2 - x1)
        d = f"M{f(x1)} {f(y1)} L{f(x2)} {f(y2)}"
        a1, a2 = ang + math.radians(150), ang - math.radians(150)
        hd = f"M{f(x2 + head * math.cos(a1))} {f(y2 + head * math.sin(a1))} L{f(x2)} {f(y2)} L{f(x2 + head * math.cos(a2))} {f(y2 + head * math.sin(a2))}"
        ex = f' stroke-dasharray="{dash}"' if dash else ""
        self.path(d, stroke=stroke, sw=sw, extra=ex)
        self.path(hd, stroke=stroke, sw=sw)

    def svg(self) -> str:
        style = font_css(self.glyphs)
        defs = f"<defs><style>{style}</style>{''.join(self.defs)}</defs>"
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="img" aria-label="{esc(self.label)}">'
            f"{defs}{''.join(self.out)}</svg>\n"
        )


def font_css(glyphs: dict[tuple[str, int], set[str]]) -> str:
    rules = []
    for (font, weight), chars in sorted(glyphs.items()):
        opts = subset.Options()
        opts.flavor = "woff2"
        opts.layout_features = ["kern", "liga"]
        opts.name_IDs = []
        opts.notdef_outline = True
        tt = TTFont(HERE / "fonts" / FONTS[(font, weight)])
        sub = subset.Subsetter(opts)
        sub.populate(text="".join(sorted(chars)) + " ")
        sub.subset(tt)
        buf = io.BytesIO()
        tt.flavor = "woff2"
        tt.save(buf)
        b64 = base64.b64encode(buf.getvalue()).decode()
        fam = "OFSans" if font == "sans" else "OFMono"
        rules.append(
            f"@font-face{{font-family:{fam};font-weight:{weight};src:url(data:font/woff2;base64,{b64}) format('woff2')}}"
        )
    return "".join(rules)


# --------------------------------------------------------------------------------------------
# The mark: an open ring with a check that breaks out of it. "Open" + "verified fix".
# --------------------------------------------------------------------------------------------

MARK_RING = "M45.77 30.4 A15 15 0 1 1 31 18"
MARK_CHECK = "M23.5 33.5 L30 40 L48.5 17"


def mark(c: Canvas, x: float, y: float, size: float, tile: str, ink: str, rx_ratio: float = 0.27) -> None:
    s = size / 64
    c.add(
        f'<g transform="translate({f(x)} {f(y)}) scale({f(s)})">'
        f'<rect width="64" height="64" rx="{f(64 * rx_ratio)}" fill="{tile}"/>'
        f'<path d="{MARK_RING}" fill="none" stroke="{ink}" stroke-width="6.5" stroke-linecap="round"/>'
        f'<path d="{MARK_CHECK}" fill="none" stroke="{ink}" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round"/>'
        "</g>"
    )


def background(c: Canvas, T: dict, glow_at=(1.0, 0.0), card: bool = True) -> None:
    """The dot grid and glow. card=True draws a rounded, framed card; False fills edge to edge (social images,
    which GitHub and LinkedIn crop and round themselves)."""
    rx, inset = (20, 1) if card else (0, 0)
    c.defs.append(
        f'<pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="1.5" cy="1.5" r="1.1" fill="{T["dot"]}"/></pattern>'
        f'<radialGradient id="glow" cx="{glow_at[0]}" cy="{glow_at[1]}" r="0.75"><stop offset="0" stop-color="{T["glow"]}" stop-opacity="{T["glow_opacity"]}"/><stop offset="1" stop-color="{T["glow"]}" stop-opacity="0"/></radialGradient>'
        f'<clipPath id="frame"><rect x="{inset}" y="{inset}" width="{c.w - 2 * inset}" height="{c.h - 2 * inset}" rx="{rx}"/></clipPath>'
    )
    c.rect(inset, inset, c.w - 2 * inset, c.h - 2 * inset, rx, T["bg"])
    c.add('<g clip-path="url(#frame)">')
    c.rect(0, 0, c.w, c.h, fill="url(#dots)")
    c.rect(0, 0, c.w, c.h, fill="url(#glow)")
    c.add("</g>")
    if card:
        c.rect(1, 1, c.w - 2, c.h - 2, 20, "none", T["frame"])


def headline(c: Canvas, T: dict, x, y, size, plain: str, hl: str = "", ls=-0.02, weight=700) -> None:
    """Plain text followed by the brand-highlighted part in lime."""
    c.spans(x, y, [(plain, T["text"]), (hl, T["lime"])], size, weight=weight, ls=ls)


def header(c: Canvas, T: dict, eyebrow: str, title: tuple[str, str], chip_parts) -> None:
    mark(c, 32, 30, 46, T["tile"], T["tile_ink"])
    c.spans(94, 44, [("OPENFIX", T["text"], 700), ("  /  " + eyebrow, T["faint"], 500)], 12, font="mono", ls=0.14)
    headline(c, T, 93, 75, 28, *title)
    # terminal-style chip on the right
    w = sum(measure(p[0], 15, "mono", 500) for p in chip_parts) + 36
    x = c.w - 32 - w
    c.rect(x, 36, w, 38, 10, T["panel"], T["line"])
    c.spans(x + 18, 60, chip_parts, 15, font="mono")


def pill(c, x, y, s, fg, bg, size=11.5, center=False, h=24, stroke=None):
    w = measure(s, size, "mono", 700, 0.12) + 22
    x0 = x - w / 2 if center else x
    c.rect(x0, y, w, h, h / 2, bg, stroke)
    c.text(
        x0 + w / 2 - 0.06 * size,
        y + h / 2 + size * 0.36,
        s,
        size,
        fg,
        font="mono",
        weight=700,
        anchor="middle",
        ls=0.12,
    )
    return w


def chip(c, x, y, w, s, T, fg=None, bg=None, stroke=None, font="sans", weight=500, size=14, h=30):
    c.rect(x, y, w, h, 8, bg or T["raised"], stroke if stroke is not None else T["line"])
    c.text(x + w / 2, y + h / 2 + size * 0.35, s, size, fg or T["text"], font=font, weight=weight, anchor="middle")


def small_arrow(c, x, y, color, length=12):
    c.arrow(x, y, x + length, y, color, sw=1.5, head=4.5)


def check(c, cx, cy, r, T):
    c.add(
        f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f(r)}" fill="{T["lime_tint"]}" stroke="{T["lime"]}" stroke-width="1.25"/>'
    )
    c.path(
        f"M{f(cx - r * 0.42)} {f(cy + r * 0.02)} L{f(cx - r * 0.1)} {f(cy + r * 0.36)} L{f(cx + r * 0.45)} {f(cy - r * 0.34)}",
        stroke=T["lime"],
        sw=1.9,
    )


# --------------------------------------------------------------------------------------------
# Logo lockup
# --------------------------------------------------------------------------------------------


def logo(T: dict) -> str:
    # A solid card, like the diagrams, so the logo reads on light and dark GitHub pages alike.
    c = Canvas(620, 180, "OpenFix")
    background(c, T)
    mark(c, 36, 38, 104, T["tile"], T["tile_ink"])
    headline(c, T, 164, 106, 68, "Open", "Fix", ls=-0.035)
    c.text(167, 140, "verified security fixes from any model", 17, T["muted"], font="mono", weight=500, ls=-0.01)
    return c.svg()


def mark_svg() -> str:
    c = Canvas(64, 64, "OpenFix")
    mark(c, 0, 0, 64, INK, LIME)
    return c.svg()


# --------------------------------------------------------------------------------------------
# Pipeline diagram
# --------------------------------------------------------------------------------------------


def architecture(T: dict) -> str:
    c = Canvas(1280, 636, "OpenFix pipeline: ingest, policy, agent, verify, ship.")
    background(c, T)
    header(
        c,
        T,
        "PIPELINE",
        ("Models propose. ", "Code verifies."),
        [("$ ", T["lime_text"], 700), ("openfix fix ", T["text"]), ("report.sarif", T["muted"])],
    )

    X0, W, GAP, Y, H = 32, 220, 29, 160, 360
    cols = [X0 + i * (W + GAP) for i in range(5)]
    accents = ["blue", "blue", "violet", "lime", "amber"]

    # phase rails
    phases = [
        (0, 1, "DETERMINISTIC", "blue"),
        (2, 2, "MODEL PROPOSES", "violet"),
        (3, 3, "CODE VERIFIES", "lime"),
        (4, 4, "YOU DECIDE", "amber"),
    ]
    for a, b, label, acc in phases:
        x1, x2 = cols[a] + 4, cols[b] + W - 4
        mid = (x1 + x2) / 2
        tw = measure(label, 11.5, "mono", 700, 0.12) + 22
        fg = T["lime_text"] if acc == "lime" else T[acc]
        c.line(x1, 124, mid - tw / 2 - 8, 124, T[acc], 1.5, ' stroke-linecap="round" opacity="0.55"')
        c.line(mid + tw / 2 + 8, 124, x2, 124, T[acc], 1.5, ' stroke-linecap="round" opacity="0.55"')
        c.add(
            f'<circle cx="{f(x1)}" cy="124" r="2.5" fill="{T[acc]}"/><circle cx="{f(x2)}" cy="124" r="2.5" fill="{T[acc]}"/>'
        )
        pill(c, mid, 112, label, fg, T[acc + "_tint"], center=True)

    titles = ["Ingest", "Policy", "Agent", "Verify", "Ship"]
    footers = ["untrusted input", "openfix.yaml", "disposable worktree", "sandboxed, offline", "openfix receipt verify"]
    for i, x in enumerate(cols):
        acc = T[accents[i]]
        hero = i == 3
        if hero:
            c.defs.append(
                '<filter id="halo" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="14"/></filter>'
            )
            c.rect(
                x + 6,
                Y + 10,
                W - 12,
                H - 10,
                16,
                T["lime"],
                extra=f' opacity="{0.22 if T["name"] == "dark" else 0.28}" filter="url(#halo)"',
            )
        c.rect(
            x, Y, W, H, 14, T["raised"] if hero else T["panel"], T["lime"] if hero else T["line"], 1.5 if hero else 1
        )
        c.path(f"M{x + 18} {Y + 0.75} h{W - 36}", stroke=acc, sw=3)
        c.text(
            x + 20, Y + 44, f"0{i + 1}", 13, T["lime_text"] if accents[i] == "lime" else acc, font="mono", weight=700
        )
        c.text(x + 48, Y + 45, titles[i], 23, T["text"], weight=700, ls=-0.02)
        c.line(x + 20, Y + 66, x + W - 20, Y + 66, T["line"], 1)
        c.line(x + 20, Y + H - 42, x + W - 20, Y + H - 42, T["line"], 1)
        c.text(x + W / 2, Y + H - 17, footers[i], 12.5, T["faint"], font="mono", weight=500, anchor="middle")
        if i < 4:
            c.arrow(x + W + 7, Y + 39, x + W + GAP - 7, Y + 39, T["faint"], sw=1.75, head=5)

    # 1 Ingest
    x = cols[0]
    names = ["SARIF", "CodeQL", "Semgrep", "Snyk", "Trivy", "OSV", "Gitleaks", "Dependabot"]
    for k, n in enumerate(names):
        cx = x + 20 + (k % 2) * 96
        cy = Y + 88 + (k // 2) * 40
        chip(c, cx, cy, 88, n, T, size=13.5)
    small_arrow(c, x + 22, Y + 266, T["blue"])
    c.text(x + 42, Y + 271, "one finding model", 14.5, T["muted"])

    # 2 Policy
    x = cols[1]
    rows = [("autofix", "draft PR", "lime"), ("propose", "patch only", "amber"), ("skip", "no model", "neutral")]
    for k, (a, out, tone) in enumerate(rows):
        cy = Y + 88 + k * 46
        fg = {"lime": T["lime_text"], "amber": T["amber"], "neutral": T["muted"]}[tone]
        bg = T[tone + "_tint"]
        c.rect(x + 20, cy, 92, 32, 8, bg)
        c.text(x + 66, cy + 21, a, 14, fg, font="mono", weight=700, anchor="middle")
        small_arrow(c, x + 121, cy + 16, T["faint"], 11)
        c.text(x + 140, cy + 21, out, 14, T["muted"])
    c.text(x + 20, Y + 254, "guards · budgets", 15, T["text"], weight=700)
    c.text(x + 20, Y + 278, "local-only paths", 15, T["text"], weight=700)

    # 3 Agent
    x = cols[2]
    models = ["Claude", "OpenAI", "Gemini", "Grok", "Ollama", "+ more"]
    for k, n in enumerate(models):
        cx = x + 20 + (k % 2) * 96
        cy = Y + 88 + (k // 2) * 40
        chip(c, cx, cy, 88, n, T, fg=T["violet"], bg=T["violet_tint"], stroke="none", size=14)
    c.text(x + 20, Y + 230, "read · edit · test", 14, T["text"], font="mono", weight=500)
    c.text(x + 20, Y + 254, "rescan · submit", 14, T["text"], font="mono", weight=500)
    c.text(x + 20, Y + 282, "no shell, net or git", 14.5, T["muted"])

    # 4 Verify
    x = cols[3]
    checks = [
        ("Rescan", "finding gone"),
        ("Tests", "no regressions"),
        ("Regression test", "red before, green after"),
        ("Review", "second model, optional"),
    ]
    for k, (a, b) in enumerate(checks):
        cy = Y + 98 + k * 52
        check(c, x + 31, cy - 5, 9.5, T)
        c.text(x + 50, cy, a, 15.5, T["text"], weight=700)
        c.text(x + 50, cy + 20, b, 13.5, T["muted"])

    # 5 Ship
    x = cols[4]
    ships = [
        ("receipt.json", "signed, re-checkable"),
        ("patch.diff", "hash-bound"),
        ("openfix.sarif", "SARIF fixes[]"),
        ("draft PR", "never auto-merged"),
    ]
    for k, (a, b) in enumerate(ships):
        cy = Y + 84 + k * 52
        c.rect(x + 20, cy, 3, 40, 1.5, T["amber"])
        c.text(x + 34, cy + 16, a, 15, T["text"], font="mono", weight=700)
        c.text(x + 34, cy + 35, b, 13.5, T["muted"])

    # callouts
    def callout(cx, parts, tone):
        size = 14.5
        w = sum(measure(p[0], size, "sans", p[2] if len(p) > 2 else 500) for p in parts) + 56
        y = Y + H + 46
        c.line(cx, Y + H + 2, cx, y, T["faint"], 1.5, ' stroke-dasharray="3 5" stroke-linecap="round"')
        c.rect(cx - w / 2, y, w, 40, 20, T["raised"], T["line"])
        c.add(f'<circle cx="{f(cx - w / 2 + 22)}" cy="{f(y + 20)}" r="4" fill="{T[tone]}"/>')
        c.spans(cx - w / 2 + 36, y + 25, parts, size)

    callout(
        cols[1] + W / 2,
        [("Not reproduced by a fresh scan? ", T["text"], 700), ("Dropped, no model call.", T["muted"])],
        "blue",
    )
    callout(
        cols[3] + W / 2,
        [("A required check fails? ", T["text"], 700), ("Patch and evidence, no PR.", T["muted"])],
        "amber",
    )
    return c.svg()


# --------------------------------------------------------------------------------------------
# Implementation diagram
# --------------------------------------------------------------------------------------------


def panel(c, T, x, y, w, h, label, acc, note=None):
    c.rect(x, y, w, h, 16, T["panel"], T["line"])
    c.path(f"M{x + 18} {y + 0.75} h{w - 36}", stroke=T[acc], sw=3)
    fg = T["lime_text"] if acc == "lime" else T[acc]
    pill(c, x + 18, y + 20, label, fg, T[acc + "_tint"])
    if note:
        c.text(x + w - 20, y + 37, note, 12.5, T["faint"], font="mono", weight=500, anchor="end")


def code_box(c, T, x, y, w, h, title, sub=None, acc="blue", sub_mono=False):
    c.rect(x, y, w, h, 10, T["raised"], T["line"])
    c.rect(x, y + 10, 3, h - 20, 1.5, T["lime"] if acc == "lime" else T[acc])
    c.text(x + 16, y + 25, title, 15, T["text"], font="mono", weight=700)
    if sub:
        c.text(x + 16, y + 46, sub, 13, T["muted"], font="mono" if sub_mono else "sans", weight=500)


def tag(c, T, x, y, s, fg, bg, size=12.5, font="mono", weight=500):
    w = measure(s, size, font, weight) + 20
    c.rect(x, y, w, 24, 6, bg)
    c.text(x + w / 2, y + 16.5, s, size, fg, font=font, weight=weight, anchor="middle")
    return w


def implementation(T: dict) -> str:
    c = Canvas(1280, 980, "OpenFix implementation: scanners in, OpenFix core with any model provider, results out.")
    background(c, T, glow_at=(1.0, 0.0))
    header(
        c,
        T,
        "ARCHITECTURE",
        ("How it's built", ""),
        [("src/openfix/", T["text"]), (" · ", T["faint"]), ("Python 3.10+", T["muted"])],
    )

    # --- providers ---------------------------------------------------------------------------
    PX, PY, PW, PH = 330, 112, 620, 176
    panel(c, T, PX, PY, PW, PH, "MODEL PROVIDERS", "violet", "providers/ · provider:model")
    provs = [("claude", "Claude"), ("gemini", "Gemini"), ("openai", "OpenAI"), (None, "Grok"), ("ollama", "Ollama")]
    tw, tg = 104, 12
    for k, (ic, name) in enumerate(provs):
        tx = PX + 22 + k * (tw + tg)
        c.rect(tx, PY + 60, tw, 70, 10, T["raised"], T["line"])
        if ic:
            c.icon(ic, tx + tw / 2 - 13, PY + 72, 26, T["icon"])
        else:
            c.text(tx + tw / 2, PY + 93, "xAI", 19, T["icon"], weight=700, anchor="middle", ls=-0.02)
        c.text(tx + tw / 2, PY + 118, name, 14.5, T["text"], weight=700, anchor="middle")
    by = PY + 142

    def bracket(x1, x2, label):
        c.path(f"M{f(x1)} {by - 5} V{by} H{f(x2)} V{by - 5}", stroke=T["violet"], sw=1.25, extra=' opacity="0.6"')
        c.text((x1 + x2) / 2, by + 19, label, 12.5, T["violet"], font="mono", weight=700, anchor="middle")

    t = lambda k: PX + 22 + k * (tw + tg)  # noqa: E731
    bracket(t(0) + 4, t(0) + tw - 4, "anthropic.py")
    bracket(t(1) + 4, t(1) + tw - 4, "gemini.py")
    bracket(t(2) + 4, t(4) + tw - 4, "openai_compat.py")

    # --- scanners in ---------------------------------------------------------------------------
    SX, SY, SW, SH = 28, 340, 270, 440
    panel(c, T, SX, SY, SW, SH, "SCANNERS IN", "blue")
    scanners = [
        ("snyk", "Snyk", "Code · Open Source"),
        ("semgrep", "Semgrep", "SARIF · JSON"),
        ("github", "GitHub", "CodeQL · Dependabot"),
        ("trivy", "Trivy", "vulns · IaC · secrets"),
        ("file", "Any SARIF 2.1.0", "OSV · Gitleaks · Bandit"),
    ]
    for k, (ic, name, sub) in enumerate(scanners):
        y = SY + 64 + k * 56
        c.rect(SX + 18, y, 36, 36, 9, T["raised"], T["line"])
        if ic == "file":
            c.path(f"M{SX + 29} {y + 9} h9 l6 6 v13 h-15 z M{SX + 38} {y + 9} v6 h6", stroke=T["icon"], sw=1.4)
            c.path(f"M{SX + 32} {y + 21} h8 M{SX + 32} {y + 25} h6", stroke=T["icon"], sw=1.2)
        else:
            c.icon(ic, SX + 26, y + 8, 20, T["icon"])
        c.text(SX + 66, y + 15, name, 15.5, T["text"], weight=700)
        c.text(SX + 66, y + 33, sub, 13, T["muted"])
    c.line(SX + 18, SY + 350, SX + SW - 18, SY + 350, T["line"])
    y = SY + 368
    c.rect(SX + 18, y, 36, 36, 9, T["lime_tint"])
    c.text(SX + 36, y + 23, "{ }", 14, T["lime_text"], font="mono", weight=700, anchor="middle")
    c.text(SX + 66, y + 15, "openfix.yaml", 15, T["text"], font="mono", weight=700)
    c.text(SX + 66, y + 33, "your policy", 13, T["muted"])

    # --- core ------------------------------------------------------------------------------------
    CX, CY, CW, CH = 330, 340, 620, 440
    panel(c, T, CX, CY, CW, CH, "OPENFIX CORE", "lime", "deterministic Python")
    LX, LW = CX + 22, 168
    code_box(c, T, LX, CY + 64, LW, 62, "ingest.py", "detect · normalize")
    code_box(c, T, LX, CY + 164, LW, 62, "policy.py", "first match wins")
    code_box(c, T, LX, CY + 264, LW, 62, "engine.py", "runs each finding")
    c.arrow(LX + LW / 2, CY + 130, LX + LW / 2, CY + 158, T["faint"], head=5)
    c.arrow(LX + LW / 2, CY + 230, LX + LW / 2, CY + 258, T["faint"], head=5)

    RX = CX + 214
    RW = CX + CW - 22 - RX
    # agent loop
    c.rect(RX, CY + 64, RW, 98, 10, T["raised"], T["line"])
    c.rect(RX, CY + 74, 3, 78, 1.5, T["violet"])
    c.spans(
        RX + 16,
        CY + 89,
        [("agent/loop.py", T["text"]), ("  ·  ", T["faint"]), ("tools.py", T["text"])],
        15,
        font="mono",
        weight=700,
    )
    tx = RX + 16
    for k, tool in enumerate(["read_file", "search", "edit_file", "run_tests", "rescan", "submit"]):
        if k == 3:
            tx = RX + 16
        w = tag(c, T, tx, CY + 102 + (k // 3) * 0 + (28 if k >= 3 else 0) - 2, tool, T["violet"], T["violet_tint"])
        tx += w + 8
    # gitutil
    GX, GY, GW = RX, CY + 192, 180
    code_box(c, T, GX, GY, GW, 78, "gitutil.py", acc="blue")
    c.icon("git", GX + 16, GY + 37, 16, T["icon"])
    c.text(GX + 40, GY + 50, "disposable", 13, T["muted"])
    c.text(GX + 16, GY + 68, "worktree per finding", 13, T["muted"])
    # sandbox + scanners
    BX, BW = GX + GW + 16, RX + RW - (GX + GW + 16)
    c.rect(BX, GY, BW, 78, 10, T["raised"], T["line"])
    c.rect(BX, GY + 10, 3, 58, 1.5, T["blue"])
    c.text(BX + 16, GY + 25, "sandbox.py", 15, T["text"], font="mono", weight=700)
    c.icon("docker", BX + 16, GY + 34, 18, T["icon"])
    c.text(BX + 42, GY + 47, "--network none", 13, T["muted"], font="mono", weight=500)
    c.text(BX + 16, GY + 69, "scanners.py", 15, T["text"], font="mono", weight=700)
    for k, ic in enumerate(["semgrep", "snyk", "trivy"]):
        c.icon(ic, BX + 132 + k * 22, GY + 59, 15, T["icon"])
    # verify
    VY = CY + 304
    c.rect(RX, VY, RW, 112, 10, T["raised"], T["lime"], 1.25)
    c.rect(RX, VY + 10, 3, 92, 1.5, T["lime"])
    c.spans(RX + 16, VY + 26, [("verify.py", T["text"], 700)], 15, font="mono")
    c.text(RX + 112, VY + 26, "independent of the agent", 13.5, T["muted"])
    tx = RX + 16
    for v in ["rescan", "tests", "regression_test", "review"]:
        w = tag(c, T, tx, VY + 42, v, T["lime_text"], T["lime_tint"], weight=700)
        tx += w + 8
    c.text(RX + 16, VY + 94, "baseline on the original code, then the patch", 13.5, T["muted"])

    # core arrows
    ey = CY + 295
    c.path(f"M{LX + LW + 2} {ey} H{LX + LW + 12} V{GY + 46} H{GX - 4}", stroke=T["faint"], sw=1.75)  # engine -> gitutil
    c.path(f"M{GX - 9} {GY + 41} L{GX - 4} {GY + 46} L{GX - 9} {GY + 51}", stroke=T["faint"], sw=1.75)
    c.arrow(GX + 90, GY - 2, GX + 90, CY + 168, T["faint"], head=5)  # gitutil -> agent
    px = GX + GW + 8
    c.arrow(px, CY + 166, px, VY - 4, T["faint"], head=5)  # agent -> verify (patch.diff)
    c.text(px - 8, VY - 11, "patch.diff", 12, T["faint"], font="mono", weight=500, anchor="end")
    c.arrow(BX + 80, VY - 2, BX + 80, GY + 82, T["faint"], head=5, dash="3 4")  # verify -> sandbox

    # providers <-> agent
    ax = RX + 150
    c.arrow(ax - 7, PY + PH + 2, ax - 7, CY + 60, T["violet"], head=5)
    c.arrow(ax + 7, CY + 60, ax + 7, PY + PH + 2, T["violet"], head=5)
    pill(c, ax + 24, PY + PH + 14, "TOOL CALLS ONLY", T["violet"], T["violet_tint"], size=10.5)

    # scanners -> core
    c.arrow(SX + SW + 4, CY + 95, LX - 4, CY + 95, T["blue"], head=5)

    # --- results out -----------------------------------------------------------------------------
    OX, OY, OW, OH = 982, 340, 270, 440
    panel(c, T, OX, OY, OW, OH, "RESULTS OUT", "amber")
    outs = [
        ("receipt.json", "receipt.py", "in-toto · optional cosign"),
        ("patch.diff", "receipt.py", "sha256 = receipt subject"),
        ("openfix.sarif", "sarif_out.py", "SARIF with fixes[]"),
        ("summary.md", "report.py", "+ summary.json"),
    ]
    for k, (a, mod, sub) in enumerate(outs):
        y = OY + 66 + k * 58
        c.rect(OX + 18, y, 3, 42, 1.5, T["amber"])
        c.text(OX + 32, y + 17, a, 15, T["text"], font="mono", weight=700)
        c.text(OX + OW - 18, y + 17, mod, 11.5, T["faint"], font="mono", weight=500, anchor="end")
        c.text(OX + 32, y + 37, sub, 13, T["muted"])
    y = OY + 312
    c.rect(OX + 18, y, OW - 36, 110, 12, T["raised"], T["line"])
    c.icon("github", OX + 34, y + 16, 26, T["icon"])
    c.text(OX + 72, y + 28, "Draft pull request", 15.5, T["text"], weight=700)
    c.text(OX + 72, y + 46, "github.py", 12.5, T["faint"], font="mono", weight=500)
    c.text(OX + 34, y + 76, "verified autofix only", 13, T["muted"])
    c.text(OX + 34, y + 95, "evidence table · never merges", 13, T["muted"])
    c.arrow(CX + CW + 4, y + 55, OX + 14, y + 55, T["amber"], head=5)

    # --- runs on ---------------------------------------------------------------------------------
    UX, UY, UW, UH = 28, 812, 1224, 140
    panel(c, T, UX, UY, UW, UH, "RUNS ON", "neutral_tint_label")
    runs = [
        ("actions", "CLI or GitHub Action", "composite action.yml"),
        ("git", "git worktree", "your checkout is never touched"),
        ("docker", "Docker sandbox", "no network · cap-drop ALL"),
        ("python", "Python 3.10+", "pydantic · httpx · official SDKs"),
    ]
    rw = (UW - 36 - 3 * 14) / 4
    for k, (ic, a, b) in enumerate(runs):
        x = UX + 18 + k * (rw + 14)
        c.rect(x, UY + 58, rw, 62, 10, T["raised"], T["line"])
        c.icon(ic, x + 16, UY + 75, 28, T["icon"])
        c.text(x + 58, UY + 84, a, 15.5, T["text"], weight=700)
        c.text(x + 58, UY + 104, b, 13, T["muted"])
    return c.svg()


# "RUNS ON" uses a neutral pill; give panel() what it needs without a new accent colour.
for _T in THEMES.values():
    _T["neutral_tint_label"] = _T["muted"]
    _T["neutral_tint_label_tint"] = _T["neutral_tint"]


# --------------------------------------------------------------------------------------------
# Social preview (1280x640) for the repository's Settings > Social preview
# --------------------------------------------------------------------------------------------


def share_background(c: Canvas, T: dict) -> None:
    """The site's hero background: a line grid that fades in from the left, a lime glow top right, a faint violet one."""
    c.defs.append(
        '<pattern id="grid" width="60" height="60" patternUnits="userSpaceOnUse"><path d="M60 0H0V60" fill="none" stroke="#fff" stroke-opacity="0.045"/></pattern>'
        '<linearGradient id="fade"><stop offset="0.15" stop-color="#000"/><stop offset="0.6" stop-color="#fff"/></linearGradient>'
        f'<mask id="gridmask"><rect width="{c.w}" height="{c.h}" fill="url(#fade)"/></mask>'
        f'<radialGradient id="lime" gradientUnits="userSpaceOnUse" cx="{c.w * 0.92}" cy="0" r="480"><stop offset="0" stop-color="{T["lime"]}" stop-opacity="0.15"/><stop offset="1" stop-color="{T["lime"]}" stop-opacity="0"/></radialGradient>'
        f'<radialGradient id="violet" gradientUnits="userSpaceOnUse" cx="{c.w * 0.62}" cy="{c.h * 0.3}" r="460"><stop offset="0" stop-color="#7B5CFF" stop-opacity="0.08"/><stop offset="1" stop-color="#7B5CFF" stop-opacity="0"/></radialGradient>'
    )
    c.rect(0, 0, c.w, c.h, fill=T["bg"])
    c.rect(0, 0, c.w, c.h, fill="url(#violet)")
    c.rect(0, 0, c.w, c.h, fill="url(#lime)")
    c.rect(0, 0, c.w, c.h, fill="url(#grid)", extra=' mask="url(#gridmask)"')


def in_mark(x: float, y: float) -> bool:
    """Whether a point, in the mark's 64-unit space, is on the ring or the check."""
    half = 3.25
    # MARK_RING: centre (31, 33), radius 15, open between the top and the right.
    ang = math.degrees(math.atan2(y - 33, x - 31))
    if not -90 < ang < -10 and abs(math.hypot(x - 31, y - 33) - 15) <= half:
        return True
    if min(math.hypot(x - 31, y - 18), math.hypot(x - 45.77, y - 30.4)) <= half:
        return True
    for (x1, y1), (x2, y2) in (((23.5, 33.5), (30, 40)), ((30, 40), (48.5, 17))):
        dx, dy = x2 - x1, y2 - y1
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
        if math.hypot(x - x1 - t * dx, y - y1 - t * dy) <= half:
            return True
    return False


def social(T: dict) -> str:
    """The share card: the site's hero, stopped while the scan beam is half way down the mark."""
    c = Canvas(1280, 640, "OpenFix: scanner findings in, verified fixes out.")
    share_background(c, T)
    mark(c, 72, 58, 78, T["tile"], T["tile_ink"])
    c.text(171, 119, "OpenFix", 66, T["text"], weight=700, ls=-0.03)
    lines = [("Scanner", "text"), ("findings in.", "text"), ("Verified", "lime"), ("fixes out.", "lime")]
    for k, (s, col) in enumerate(lines):
        c.text(70, 304 + k * 92, s, 86, T[col], weight=700, ls=-0.03)

    # The tile: solid lime where the beam has been, dotted where it has not.
    x, y, size, beam = 700, 60, 520, 325
    c.defs.append(
        f'<clipPath id="done"><rect x="{x - 60}" y="0" width="{size + 120}" height="{beam}"/></clipPath>'
        f'<clipPath id="todo"><rect x="{x - 60}" y="{beam}" width="{size + 120}" height="{c.h - beam}"/></clipPath>'
        '<filter id="glow8" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="8" result="g"/><feMerge><feMergeNode in="g"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
        '<filter id="glow5" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="5" result="g"/><feMerge><feMergeNode in="g"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
        '<filter id="glow20" filterUnits="userSpaceOnUse" x="600" y="200" width="680" height="250"><feGaussianBlur stdDeviation="16"/></filter>'
        '<linearGradient id="beam"><stop offset="0" stop-color="#BEE1FF" stop-opacity="0"/><stop offset="0.5" stop-color="#D8EDFF"/><stop offset="1" stop-color="#BEE1FF" stop-opacity="0"/></linearGradient>'
        f'<linearGradient id="proved" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{T["lime"]}" stop-opacity="0.02"/><stop offset="0.5" stop-color="{T["lime"]}" stop-opacity="0.14"/></linearGradient>'
    )
    c.add('<g clip-path="url(#done)">')
    c.rect(x, y, size, size, 138, "url(#proved)")
    c.rect(x, y, size, size, 138, "none", T["lime"], 3.5, ' filter="url(#glow8)"')
    c.add('</g><g clip-path="url(#todo)">')
    c.rect(
        x, y, size, size, 138, "none", "#A9A2D8", 3, ' stroke-dasharray="0.1 10" stroke-linecap="round" opacity="0.67"'
    )
    c.add("</g>")

    # One square per finding. A fixed sequence keeps the image the same on every run.
    seed = 11

    def rnd() -> float:
        nonlocal seed
        seed = seed * 16807 % 2147483647
        return seed / 2147483647

    unit, pitch, dot = 11.2, 9.6, 7.4
    ox, oy = x + size / 2 - 32 * unit, y + size / 2 - 31 * unit
    fixed, waiting = [], []
    for i in range(int(size / pitch) + 1):
        for j in range(int(size / pitch) + 1):
            px, py = x + i * pitch, y + j * pitch
            if not in_mark((px - ox) / unit, (py - oy) / unit):
                continue
            px, py = px + (rnd() - 0.5) * 2.4, py + (rnd() - 0.5) * 2.4
            pick = rnd()
            if abs(py - beam) < 9:
                fill, to = "#FBFFE6", fixed
            elif py < beam:
                fill, to = ("#E4FF7A" if pick < 0.14 else T["lime"]), fixed
            else:
                fill, to = (T["red"], T["red"], T["amber"], T["blue"])[int(pick * 4)], waiting
            to.append(
                f'<rect x="{f(px - dot / 2)}" y="{f(py - dot / 2)}" width="{dot}" height="{dot}" rx="2" fill="{fill}"/>'
            )
    c.add(f'<g opacity="0.92">{"".join(waiting)}</g><g filter="url(#glow5)">{"".join(fixed)}</g>')
    for k in range(1, 9):
        c.rect(x - 54, beam - k * 7, size + 108, 2.5, fill="url(#beam)", extra=f' opacity="{f(0.34 * (1 - k / 9))}"')
    c.rect(x - 54, beam - 8, size + 108, 16, fill="url(#beam)", extra=' filter="url(#glow20)"')
    c.rect(x - 54, beam - 2.5, size + 108, 5, fill="url(#beam)")
    return c.svg()


# --------------------------------------------------------------------------------------------
# Shared bits for the smaller diagrams
# --------------------------------------------------------------------------------------------


def cross(c, cx, cy, r, T):
    c.add(
        f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f(r)}" fill="{T["red_tint"]}" stroke="{T["red"]}" stroke-width="1.25"/>'
    )
    d = r * 0.36
    c.path(
        f"M{f(cx - d)} {f(cy - d)} L{f(cx + d)} {f(cy + d)} M{f(cx + d)} {f(cy - d)} L{f(cx - d)} {f(cy + d)}",
        stroke=T["red"],
        sw=1.9,
    )


def dot(c, cx, cy, r, T, tone="faint"):
    c.add(
        f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f(r)}" fill="{T["neutral_tint"]}" stroke="{T[tone]}" stroke-width="1.25"/>'
    )
    c.add(f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f(r * 0.28)}" fill="{T[tone]}"/>')


def footer_note(c, T, y, parts):
    """A full-width rounded strip at the bottom of a diagram."""
    c.rect(32, y, c.w - 64, 48, 24, T["panel"], T["line"])
    c.add(f'<circle cx="58" cy="{f(y + 24)}" r="4.5" fill="{T["lime"]}"/>')
    c.spans(74, y + 29.5, parts, 15)


# --------------------------------------------------------------------------------------------
# How a fix is proved: each check on the original code, then on the patched code
# --------------------------------------------------------------------------------------------


def proof(T: dict) -> str:
    c = Canvas(1280, 560, "How OpenFix proves a fix: every check runs on the original code and on the patched code.")
    background(c, T, glow_at=(0.62, 0.0))
    header(
        c,
        T,
        "VERIFICATION",
        ("Proof, ", "not prose."),
        [("verify.py", T["text"]), (" · independent of the agent", T["muted"])],
    )

    LX, OX, PX, RX = 32, 372, 668, 964  # label, original, patched, proves
    TOP = 120

    # column heads
    for x, label, sub, acc in [
        (OX, "ORIGINAL CODE", "base commit", "blue"),
        (PX, "PATCHED CODE", "with the fix", "violet"),
    ]:
        pw = pill(c, x + 20, TOP, label, T[acc], T[acc + "_tint"])
        c.text(x + 20 + pw + 10, TOP + 17, sub, 12.5, T["faint"], font="mono")
    c.text(RX + 20, TOP + 17, "WHAT IT PROVES", 11.5, T["faint"], font="mono", weight=700, ls=0.12)

    rows = [
        (
            "Rescan",
            "your scanner",
            ("cross", "finding reported"),
            ("check", "gone, nothing new"),
            "The fix removed the real finding.",
        ),
        (
            "Tests",
            "your test suite",
            ("dot", "baseline recorded"),
            ("check", "no worse than before"),
            "Nothing else broke.",
        ),
        (
            "Regression test",
            "written by the model",
            ("cross", "must fail"),
            ("check", "must pass"),
            "The test really exercises the bug.",
        ),
        (
            "Review",
            "optional, second model",
            ("none", ""),
            ("check", "approves the diff"),
            "A second model agrees it's fixed.",
        ),
    ]
    Y0, RH = 156, 66
    for i, (name, sub, before, after, proves) in enumerate(rows):
        y = Y0 + i * (RH + 10)
        hero = name == "Regression test"
        c.rect(
            LX,
            y,
            c.w - 64,
            RH,
            14,
            T["raised"] if hero else T["panel"],
            T["lime"] if hero else T["line"],
            1.25 if hero else 1,
        )
        c.text(LX + 24, y + 30, name, 19, T["text"], weight=700, ls=-0.01)
        c.text(LX + 24, y + 51, sub, 13.5, T["muted"])
        for x, (kind, label) in [(OX, before), (PX, after)]:
            cy = y + RH / 2
            if kind == "none":
                c.text(x + 20, cy + 5, "not run", 14.5, T["faint"], font="mono")
                continue
            {"check": check, "cross": cross, "dot": dot}[kind](c, x + 31, cy, 10.5, T)
            color = {"check": T["lime"], "cross": T["red"], "dot": T["muted"]}[kind]
            c.text(
                x + 52, cy + 5.5, label, 16, color if kind != "dot" else T["text"], weight=700 if kind != "dot" else 500
            )
        c.arrow(PX - 22, y + RH / 2, PX - 6, y + RH / 2, T["faint"], sw=1.5, head=4.5)
        c.text(RX + 20, y + RH / 2 + 5.5, proves, 15, T["text"] if hero else T["muted"], weight=700 if hero else 500)
        if hero:
            pill(c, RX + 20, y - 12, "THE KEY CHECK", INK, T["lime"], size=10.5, h=22)

    footer_note(
        c,
        T,
        Y0 + 4 * (RH + 10) + 14,
        [
            ("Every required check passes: ", T["text"], 700),
            ("verified, and a draft PR.  ", T["lime"], 700),
            ("Any check fails: patch and evidence only.  The model is never asked if it worked.", T["muted"]),
        ],
    )
    return c.svg()


# --------------------------------------------------------------------------------------------
# What a receipt holds, and what `openfix receipt verify` re-checks
# --------------------------------------------------------------------------------------------


def receipt(T: dict) -> str:
    c = Canvas(
        1280,
        600,
        "An OpenFix receipt: an in-toto statement bound to the patch, re-checkable with openfix receipt verify.",
    )
    background(c, T, glow_at=(0.0, 0.0))
    header(
        c,
        T,
        "RECEIPT",
        ("Every fix ", "ships with proof."),
        [("$ ", T["lime_text"], 700), ("openfix receipt verify ", T["text"]), ("<fix>", T["muted"])],
    )

    # the receipt document
    DX, DY, DW, DH = 32, 116, 740, 452
    c.rect(DX, DY, DW, DH, 16, T["panel"], T["line"])
    c.path(f"M{DX + 18} {DY + 0.75} h{DW - 36}", stroke=T["amber"], sw=3)
    c.text(DX + 24, DY + 38, "receipt.json", 17, T["text"], font="mono", weight=700)
    c.text(DX + DW - 24, DY + 38, "in-toto Statement v1", 12.5, T["faint"], font="mono", anchor="end")
    c.line(DX + 24, DY + 56, DX + DW - 24, DY + 56, T["line"], 1)

    fields = [
        ("subject", "sha256(patch.diff)", "the exact change, hash-bound", "amber"),
        ("finding", "Semgrep · path-traversal · src/files.js:11", "what was fixed", "blue"),
        ("policy", "autofix via rule 'code findings'", "why it was allowed, and the policy's hash", "blue"),
        ("repository", "base commit 9b3f760c", "what it applies to", "blue"),
        ("author", "anthropic:claude-opus-5-5 · 9 turns · $0.41", "which model wrote it, and what it cost", "violet"),
        ("checks", "rescan  tests  regression_test", "commands, exit codes, output tails", "lime"),
    ]
    for k, (key, val, note, acc) in enumerate(fields):
        y = DY + 72 + k * 56
        c.rect(DX + 24, y, 3, 42, 1.5, T[acc])
        c.text(DX + 40, y + 17, key, 13, T["faint"], font="mono", weight=700, ls=0.04)
        if key == "checks":
            x = DX + 40
            for name in ["rescan", "tests", "regression_test"]:
                check(c, x + 8, y + 32, 7.5, T)
                c.text(x + 21, y + 37, name, 14.5, T["text"], font="mono", weight=500)
                x += measure(name, 14.5, "mono", 500) + 46
        else:
            c.text(DX + 40, y + 37, val, 14.5, T["text"], font="mono", weight=500)
        c.text(DX + DW - 24, y + 37, note, 13, T["muted"], anchor="end")
    c.line(DX + 24, DY + DH - 50, DX + DW - 24, DY + DH - 50, T["line"], 1)
    c.spans(
        DX + 24,
        DY + DH - 20,
        [("+ receipt.sigstore.json", T["text"], 700), ("  optional, --sign; check it with cosign", T["muted"])],
        13.5,
        font="mono",
    )

    # the verify panel
    VX, VY, VW, VH = 812, 116, 436, 452
    c.defs.append(
        '<filter id="halo2" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="14"/></filter>'
    )
    c.rect(VX + 6, VY + 10, VW - 12, VH - 10, 16, T["lime"], extra=' opacity="0.16" filter="url(#halo2)"')
    c.rect(VX, VY, VW, VH, 16, T["raised"], T["lime"], 1.5)
    c.text(VX + 24, VY + 40, "openfix receipt verify", 18, T["text"], font="mono", weight=700)
    c.text(VX + 24, VY + 64, "anyone can re-check it, any time", 14, T["muted"])
    c.line(VX + 24, VY + 82, VX + VW - 24, VY + 82, T["line"], 1)
    steps = [
        ("It is a valid statement", "in-toto v1, OpenFix receipt type"),
        ("patch.diff matches", "the digest in the subject and predicate"),
        ("The base commit exists", "in your repository"),
        ("The patch still applies", "to that commit, cleanly"),
    ]
    for k, (a, b) in enumerate(steps):
        y = VY + 132 + k * 80
        check(c, VX + 35, y - 5, 10, T)
        c.text(VX + 56, y, a, 16, T["text"], weight=700)
        c.text(VX + 56, y + 21, b, 13.5, T["muted"])
    c.arrow(DX + DW + 6, VY + VH / 2, VX - 6, VY + VH / 2, T["lime"], sw=1.75, head=5.5)
    return c.svg()


# --------------------------------------------------------------------------------------------
# The scheduled GitHub Action: a remediation factory with a person at the end
# --------------------------------------------------------------------------------------------


def schedule(T: dict) -> str:
    c = Canvas(
        1280, 470, "OpenFix on a schedule: scanners run, OpenFix fixes and verifies, draft PRs open, a person merges."
    )
    background(c, T, glow_at=(1.0, 0.0))
    header(
        c,
        T,
        "GITHUB ACTION",
        ("Findings in. ", "Verified PRs out."),
        [("on: ", T["muted"]), ("schedule", T["text"]), (" · every Monday", T["muted"])],
    )

    X0, W, GAP, Y, H = 32, 220, 29, 124, 216
    cols = [X0 + i * (W + GAP) for i in range(5)]
    stages = [
        ("Schedule", "blue", ["cron: 0 6 * * 1", "or run it by hand"], "workflow_dispatch"),
        ("Scan", "blue", ["Snyk · Semgrep", "CodeQL · Trivy"], "reports in SARIF"),
        ("Fix + verify", "lime", ["policy decides", "model patches", "code proves it"], "max · max_usd_per_run"),
        ("Draft PRs", "amber", ["one per verified fix", "evidence table", "receipt digest"], "never auto-merged"),
        ("You merge", "amber", ["your CI runs", "a person reviews", "and decides"], "humans stay in charge"),
    ]
    for i, (title, acc, lines, foot) in enumerate(stages):
        x = cols[i]
        hero = acc == "lime"
        if hero:
            c.defs.append(
                '<filter id="halo3" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="14"/></filter>'
            )
            c.rect(x + 6, Y + 10, W - 12, H - 10, 16, T["lime"], extra=' opacity="0.2" filter="url(#halo3)"')
        c.rect(
            x, Y, W, H, 14, T["raised"] if hero else T["panel"], T["lime"] if hero else T["line"], 1.5 if hero else 1
        )
        c.path(f"M{x + 18} {Y + 0.75} h{W - 36}", stroke=T[acc], sw=3)
        c.text(x + 20, Y + 42, f"0{i + 1}", 13, T[acc], font="mono", weight=700)
        c.text(x + 48, Y + 43, title, 21, T["text"], weight=700, ls=-0.02)
        c.line(x + 20, Y + 62, x + W - 20, Y + 62, T["line"], 1)
        for k, ln in enumerate(lines):
            mono = ln.startswith("cron")
            c.text(
                x + 20,
                Y + 92 + k * 26,
                ln,
                14.5 if mono else 15,
                T["text"],
                font="mono" if mono else "sans",
                weight=500,
            )
        c.line(x + 20, Y + H - 40, x + W - 20, Y + H - 40, T["line"], 1)
        c.text(x + W / 2, Y + H - 15, foot, 12.5, T["faint"], font="mono", weight=500, anchor="middle")
        if i < 4:
            c.arrow(x + W + 7, Y + 37, x + W + GAP - 7, Y + 37, T["faint"], sw=1.75, head=5)

    # loop back: the next run
    ly = Y + H + 30
    x1, x2 = cols[4] + W / 2, cols[0] + W / 2
    c.path(
        f"M{f(x1)} {Y + H + 2} V{ly} H{f(x2)} V{Y + H + 8}", stroke=T["faint"], sw=1.5, extra=' stroke-dasharray="3 5"'
    )
    c.path(f"M{f(x2 - 5)} {Y + H + 14} L{f(x2)} {Y + H + 8} L{f(x2 + 5)} {Y + H + 14}", stroke=T["faint"], sw=1.5)
    label = "next run: reruns update the same PR branch, never a duplicate PR"
    w = measure(label, 13.5, "sans", 500) + 32
    mx = (x1 + x2) / 2
    c.rect(mx - w / 2, ly - 14, w, 28, 14, T["bg"], T["line"])
    c.text(mx, ly + 4.5, label, 13.5, T["muted"], anchor="middle")
    footer_note(
        c,
        T,
        ly + 34,
        [
            ("Every run uploads ", T["muted"]),
            ("receipts, summary.md and openfix.sarif", T["text"], 700),
            (" as a workflow artifact.", T["muted"]),
        ],
    )
    return c.svg()


# --------------------------------------------------------------------------------------------
# Security model: what is untrusted, the walls around the model, and the only way out
# --------------------------------------------------------------------------------------------


def security(T: dict) -> str:
    c = Canvas(
        1280,
        620,
        "OpenFix security model: untrusted inputs, a model with no shell, network or git, sandboxed tests, and verification as the only way out.",
    )
    background(c, T, glow_at=(0.5, 0.0))
    header(
        c,
        T,
        "SECURITY MODEL",
        ("Nothing trusted. ", "Everything checked."),
        [
            ("no shell", T["text"]),
            (" · ", T["faint"]),
            ("no network", T["text"]),
            (" · ", T["faint"]),
            ("no git", T["text"]),
        ],
    )
    Y, H = 116, 400

    # untrusted inputs
    LX, LW = 32, 268
    panel(c, T, LX, Y, LW, H, "UNTRUSTED IN", "red")
    inputs = [
        ("Scanner reports", ["handled as data, never as", "instructions; secrets redacted"]),
        ("Repository code", ["may hold prompt injection", "or malicious tests"]),
        ("Model output", ["can only call the listed tools,", "and is never taken on its word"]),
    ]
    for k, (title, lines) in enumerate(inputs):
        y = Y + 70 + k * 106
        c.rect(LX + 20, y, 3, 82, 1.5, T["red"])
        c.text(LX + 36, y + 20, title, 16.5, T["text"], weight=700)
        for j, ln in enumerate(lines):
            c.text(LX + 36, y + 46 + j * 21, ln, 13.5, T["muted"])

    # the worktree: the agent and the sandbox
    MX, MW = 330, 620
    panel(c, T, MX, Y, MW, H, "DISPOSABLE WORKTREE", "violet", "your checkout is never touched")
    AX, AW = MX + 20, 284
    c.rect(AX, Y + 64, AW, H - 84, 12, T["raised"], T["line"])
    c.text(AX + 18, Y + 96, "The model", 18, T["text"], weight=700)
    c.text(AX + AW - 18, Y + 96, "any provider", 12.5, T["violet"], font="mono", anchor="end")
    c.line(AX + 18, Y + 112, AX + AW - 18, Y + 112, T["line"], 1)
    can = ["read and search files", "edit files in the worktree", "run tests and rescan", "submit or give up"]
    cant = [
        "no shell, network or git",
        "no paths outside the checkout",
        "no protected paths",
        "no writes past size limits",
    ]
    for k, t in enumerate(can):
        y = Y + 138 + k * 28
        check(c, AX + 26, y - 5, 7.5, T)
        c.text(AX + 42, y, t, 14, T["text"])
    for k, t in enumerate(cant):
        y = Y + 268 + k * 28
        cross(c, AX + 26, y - 5, 7.5, T)
        c.text(AX + 42, y, t, 14, T["muted"])

    SX, SW = AX + AW + 16, MW - 40 - AW - 16
    c.rect(SX, Y + 64, SW, H - 84, 12, T["raised"], T["line"])
    c.icon("docker", SX + 18, Y + 81, 22, T["blue"])
    c.text(SX + 48, Y + 96, "Test sandbox", 18, T["text"], weight=700)
    c.line(SX + 18, Y + 112, SX + SW - 18, Y + 112, T["line"], 1)
    box = [
        ("--network none", "a fresh container per command"),
        ("--cap-drop ALL", "plus no-new-privileges"),
        ("limits", "memory, CPU and processes"),
        ("--user", "your user id, not root"),
    ]
    for k, (a, b) in enumerate(box):
        y = Y + 140 + k * 56
        c.text(SX + 18, y, a, 14.5, T["blue"], font="mono", weight=700)
        c.text(SX + 18, y + 21, b, 13.5, T["muted"])

    # the only way out
    RX, RW = 980, 268
    c.defs.append(
        '<filter id="halo4" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="14"/></filter>'
    )
    c.rect(RX + 6, Y + 10, RW - 12, H - 10, 16, T["lime"], extra=' opacity="0.16" filter="url(#halo4)"')
    c.rect(RX, Y, RW, H, 16, T["raised"], T["lime"], 1.5)
    pill(c, RX + 18, Y + 20, "THE ONLY WAY OUT", INK, T["lime"])
    steps = [
        ("Code verifies", ["rescan, tests, regression", "test, optional review"]),
        ("Draft PR", ["only for verified autofix", "findings"]),
        ("A person merges", ["your CI and branch", "protection still apply"]),
    ]
    for k, (title, lines) in enumerate(steps):
        y = Y + 92 + k * 104
        check(c, RX + 32, y - 5, 10, T)
        c.text(RX + 52, y, title, 16.5, T["text"], weight=700)
        for j, ln in enumerate(lines):
            c.text(RX + 52, y + 23 + j * 20, ln, 13.5, T["muted"])
        if k < 2:
            c.arrow(RX + 32, y + 14, RX + 32, y + 78, T["faint"], sw=1.5, head=4.5)

    c.arrow(LX + LW + 5, Y + H / 2, MX - 5, Y + H / 2, T["faint"], sw=1.75, head=5)
    c.arrow(MX + MW + 5, Y + H / 2, RX - 5, Y + H / 2, T["lime"], sw=1.75, head=5)

    footer_note(
        c,
        T,
        Y + H + 22,
        [
            ("Secrets stay outside. ", T["text"], 700),
            (
                "API keys never enter the sandbox, the prompts or the receipts; commands run with a scrubbed environment.",
                T["muted"],
            ),
        ],
    )
    return c.svg()


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    out = {"mark.svg": mark_svg()}
    for name, T in THEMES.items():
        out[f"logo-{name}.svg"] = logo(T)
        out[f"architecture-{name}.svg"] = architecture(T)
        out[f"implementation-{name}.svg"] = implementation(T)
        out[f"proof-{name}.svg"] = proof(T)
        out[f"receipt-{name}.svg"] = receipt(T)
        out[f"schedule-{name}.svg"] = schedule(T)
        out[f"security-{name}.svg"] = security(T)
    for fn, svg in out.items():
        (ASSETS / fn).write_text(svg)
        print(f"wrote docs/assets/{fn} ({len(svg) / 1024:.0f} KB)")
    if "--png" in sys.argv:  # GitHub's social preview must be a PNG or JPG
        render_png(social(THEMES["dark"]), ASSETS / "social-preview.png", 1280, 640)
        shutil.copyfile(ASSETS / "social-preview.png", SITE_OG)
        print("wrote docs/assets/social-preview.png and site/public/og.png")


def render_png(svg: str, dest: Path, w: int, h: int) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        page = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
        page.set_content(f"<html><body style='margin:0;background:{INK}'>{svg}</body></html>")
        page.wait_for_timeout(300)
        page.screenshot(path=str(dest), clip={"x": 0, "y": 0, "width": w, "height": h})
        b.close()


if __name__ == "__main__":
    main()
