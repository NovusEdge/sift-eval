#!/usr/bin/env python3
"""Writes the README loop diagram SVGs, light and dark, next to this file:
python docs/assets/make_loop.py

The colours are the periwinkle tokens of docs/ui-spec.md and match make_banner.py.
The text uses generic sans and monospace families, so the diagram renders without
embedded fonts.

The motion is CSS inside the SVG: dashed lines move along the arrows, and the four
cards light in turn. It turns off under prefers-reduced-motion, and a renderer without
CSS animation shows the static diagram.
"""

from pathlib import Path

OUT = Path(__file__).parent
W, H = 1200, 350

SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"

THEMES = {
    "light": {
        "bg": "#FFFFFF",
        "surface": "#FFFFFF",
        "surface2": "#F6F8FC",
        "edge": "#D9DDE8",
        "ink": "#161922",
        "muted": "#5A6578",
        "accent": "#3F57C9",
        "accent_bright": "#5C70D1",
        "accent_soft": "#ECEEFA",
        "pass_fg": "#0F7340",
        "pass_bg": "#E7F7EE",
        "fail_fg": "#C4261C",
        "fail_bg": "#FDECEA",
        "uncertain_fg": "#875800",
        "uncertain_bg": "#FFF4DB",
    },
    "dark": {
        "bg": "#0F1115",
        "surface": "#141821",
        "surface2": "#1A1F2B",
        "edge": "#232733",
        "ink": "#EEF0F6",
        "muted": "#8A90A0",
        "accent": "#8FA8FF",
        "accent_bright": "#7388E8",
        "accent_soft": "#1C2333",
        "pass_fg": "#3DDC84",
        "pass_bg": "#123322",
        "fail_fg": "#FF5A4F",
        "fail_bg": "#3A1719",
        "uncertain_fg": "#FFB020",
        "uncertain_bg": "#3A2C0C",
    },
}

CARD_X = (40, 328, 616, 904)
CARD_Y = 64
CARD_W = 254
CARD_H = 180


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text(x: float, y: float, value: str, size: float, fill: str, *, font: str = SANS,
         weight: int | None = None, anchor: str = "start", spacing: float | None = None,
         css_class: str | None = None) -> str:
    attrs = [f'x="{x}"', f'y="{y}"', f'font-family="{font}"', f'font-size="{size}"',
             f'fill="{fill}"']
    if weight is not None:
        attrs.append(f'font-weight="{weight}"')
    if anchor != "start":
        attrs.append(f'text-anchor="{anchor}"')
    if spacing is not None:
        attrs.append(f'letter-spacing="{spacing}"')
    if css_class:
        attrs.append(f'class="{css_class}"')
    return f'<text {" ".join(attrs)}>{esc(value)}</text>'


def card(t: dict, index: int, x: int, title: str, *, title_font: str = SANS) -> list[str]:
    y = CARD_Y
    return [
        f'<rect class="card card{index}" x="{x}" y="{y}" width="{CARD_W}" '
        f'height="{CARD_H}" rx="10" fill="{t["surface"]}" stroke="{t["edge"]}" '
        f'stroke-width="1.2"/>',
        f'<circle cx="{x + 25}" cy="{y + 29}" r="11" fill="{t["accent_soft"]}"/>',
        text(x + 25, y + 33.5, str(index), 12, t["accent"], weight=700, anchor="middle"),
        text(x + 45, y + 35, title, 17, t["ink"], font=title_font, weight=700),
    ]


def pill(t: dict, x: float, y: float, w: float, h: float, label: str, *,
         fill: str | None = None, stroke: str | None = None, colour: str | None = None,
         weight: int | None = None, css_class: str | None = None) -> list[str]:
    cls = f' class="{css_class}"' if css_class else ""
    return [
        f'<rect{cls} x="{x}" y="{y}" width="{w}" height="{h}" rx="{h / 2}" '
        f'fill="{fill or t["surface2"]}" stroke="{stroke or t["edge"]}"/>',
        text(x + w / 2, y + h / 2 + 4.2, label, 11.2, colour or t["ink"], font=MONO,
             weight=weight, anchor="middle"),
    ]


def css(t: dict) -> str:
    return f"""
  .card {{ animation: glow 8s ease-in-out infinite; }}
  .card1 {{ animation-delay: 0s; }}
  .card2 {{ animation-delay: 2s; }}
  .card3 {{ animation-delay: 4s; }}
  .card4 {{ animation-delay: 6s; }}
  @keyframes glow {{
    0%, 100% {{ stroke: {t["edge"]}; stroke-width: 1.2; }}
    4%, 14% {{ stroke: {t["accent"]}; stroke-width: 2.2; }}
    25% {{ stroke: {t["edge"]}; stroke-width: 1.2; }}
  }}
  .flow {{ stroke-dasharray: 5 4; animation: flow 1.1s linear infinite; }}
  .drop {{ stroke-dasharray: 4 4; animation: flow 1.1s linear infinite; }}
  .regrade {{ stroke-dasharray: 6 4; animation: regrade 1.4s linear infinite; }}
  @keyframes flow {{ to {{ stroke-dashoffset: -9; }} }}
  @keyframes regrade {{ to {{ stroke-dashoffset: -10; }} }}
  .chip {{ animation: chip 8s ease-in-out infinite; }}
  .chip2 {{ animation-delay: .22s; }}
  .chip3 {{ animation-delay: .44s; }}
  @keyframes chip {{
    0%, 68%, 100% {{ opacity: 1; }}
    74% {{ opacity: .55; }}
    82% {{ opacity: 1; }}
  }}
  @media (prefers-reduced-motion: reduce) {{
    .card, .flow, .drop, .regrade, .chip {{ animation: none; }}
  }}
"""


def loop(t: dict) -> str:
    p: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" '
        f'height="{H}" role="img" aria-label="sift run saves a trial to disk; sift grade '
        f'scores the saved trial with hidden tests and checks and gives a verdict of pass, '
        f'fail or uncertain; sift report, sift gate and sift serve read the verdict; sift '
        f'grade --regrade scores the same trial again without running the agent.">',
        f"<style>{css(t)}</style>",
        "<defs>",
        f'<marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" '
        f'orient="auto" markerUnits="userSpaceOnUse">'
        f'<path d="M0 0 L7 4 L0 8 Z" fill="{t["muted"]}"/></marker>',
        f'<marker id="arrowAccent" markerWidth="8" markerHeight="8" refX="7" refY="4" '
        f'orient="auto" markerUnits="userSpaceOnUse">'
        f'<path d="M0 0 L7 4 L0 8 Z" fill="{t["accent"]}"/></marker>',
        "</defs>",
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="{t["bg"]}" '
        f'stroke="{t["edge"]}"/>',
        text(40, 38, "THE SIFT LOOP", 12, t["muted"], weight=700, spacing=1.6),
        text(1160, 38, "run once, grade as often as you like", 12, t["muted"], anchor="end"),
    ]

    # 1. sift run
    x = CARD_X[0]
    p += card(t, 1, x, "sift run", title_font=MONO)
    p += [
        f'<rect x="{x + 18}" y="114" width="{CARD_W - 36}" height="30" rx="6" '
        f'fill="{t["surface2"]}" stroke="{t["edge"]}"/>',
        text(x + 28, 133.5, "$ sift run my-eval -g -n 3", 11.2, t["ink"], font=MONO),
        text(x + 18, 174, "runs the agent", 12.5, t["muted"]),
        text(x + 18, 196, "in a fresh workspace copy", 12.5, t["muted"]),
    ]

    # 2. trial on disk: file pills, 2 x 2 and one wide
    x = CARD_X[1]
    p += card(t, 2, x, "trial on disk")
    for row, names in enumerate((("run.json", "output.txt"), ("diff.patch", "trace.jsonl"))):
        y = 116 + row * 34
        for col, name in enumerate(names):
            p += pill(t, x + 18 + col * 119, y, 99, 28, name)
    p += pill(t, x + 18, 184, 218, 28, "trajectory.atif.jsonl")

    # 3. sift grade: two lines and three small pills
    x = CARD_X[2]
    p += card(t, 3, x, "sift grade", title_font=MONO)
    p += [
        text(x + 18, 132, "rebuilds from the baseline,", 12.5, t["muted"]),
        text(x + 18, 153, "adds hidden tests, runs checks", 12.5, t["muted"]),
    ]
    for col, name in enumerate(("diff_guard", "test_truth", "judge")):
        width = (74, 76, 44)[col]
        p += pill(t, x + (18, 100, 184)[col], 178, width, 24, name)

    # 4. verdict chips
    x = CARD_X[3]
    p += card(t, 4, x, "verdict")
    chips = (
        ("pass", 56, t["pass_bg"], t["pass_fg"]),
        ("fail", 56, t["fail_bg"], t["fail_fg"]),
        ("uncertain", 86, t["uncertain_bg"], t["uncertain_fg"]),
    )
    chip_x = x + 18
    for i, (label, width, bg, fg) in enumerate(chips, start=1):
        p.append(
            f'<rect class="chip chip{i}" x="{chip_x}" y="118" width="{width}" height="28" '
            f'rx="14" fill="{bg}"/>'
        )
        p.append(text(chip_x + width / 2, 136.5, label, 12, fg, weight=700, anchor="middle"))
        chip_x += width + 8
    p += [
        text(x + 127, 178, "checked · judged · unobserved", 11.2, t["muted"], font=MONO,
             anchor="middle"),
        text(x + 127, 206, "a pass needs every answer good", 12, t["muted"], anchor="middle"),
    ]

    # Arrows between the cards.
    for left in CARD_X[:-1]:
        x1 = left + CARD_W + 7
        x2 = left + CARD_W + 31
        p.append(
            f'<path class="flow" d="M{x1} 154 L{x2} 154" stroke="{t["muted"]}" '
            f'stroke-width="1.5" marker-end="url(#arrow)"/>'
        )

    # Regrade loop from the saved trial back to grading.
    p += [
        f'<path class="regrade" d="M{CARD_X[1] + CARD_W // 2} 246 '
        f'C{CARD_X[1] + CARD_W // 2} 286 {CARD_X[2] + CARD_W // 2} 286 '
        f'{CARD_X[2] + CARD_W // 2} 246" fill="none" stroke="{t["accent"]}" '
        f'stroke-width="1.6" marker-end="url(#arrowAccent)"/>',
        text(620, 300, "sift grade --regrade: the same trial, no new agent run", 12.5,
             t["accent"], weight=600, anchor="middle"),
    ]

    # Output strip: three command names, each with a small mark.
    p += [
        f'<rect x="40" y="316" width="1120" height="30" rx="8" fill="{t["surface2"]}" '
        f'stroke="{t["edge"]}"/>',
        f'<path d="M413 322 V340 M787 322 V340" stroke="{t["edge"]}"/>',
        # report: three bars
        f'<path d="M62 337 V332 M68 337 V327 M74 337 V323" stroke="{t["accent"]}" '
        f'stroke-width="3" stroke-linecap="round"/>',
        text(86, 335.5, "sift report", 12.5, t["accent"], font=MONO, weight=700),
        # gate: a small check in a rounded square
        f'<rect x="433" y="323" width="14" height="14" rx="3" fill="none" '
        f'stroke="{t["accent"]}" stroke-width="1.6"/>',
        f'<path d="M436.5 330 L439.5 333 L444 326.5" fill="none" stroke="{t["accent"]}" '
        f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>',
        text(457, 335.5, "sift gate", 12.5, t["accent"], font=MONO, weight=700),
        # serve: a small window with a play triangle
        f'<rect x="807" y="323" width="15" height="14" rx="2" fill="none" '
        f'stroke="{t["accent"]}" stroke-width="1.6"/>',
        f'<path d="M812 327 L818 330 L812 333 Z" fill="{t["accent"]}"/>',
        text(832, 335.5, "sift serve", 12.5, t["accent"], font=MONO, weight=700),
        f'<path class="drop" d="M{CARD_X[3] + CARD_W // 2} 244 V309" stroke="{t["muted"]}" '
        f'stroke-width="1.5" marker-end="url(#arrow)"/>',
    ]

    p.append("</svg>")
    return "\n".join(p) + "\n"


if __name__ == "__main__":
    for theme, colours in THEMES.items():
        (OUT / f"loop-{theme}.svg").write_text(loop(colours), encoding="utf-8")
