#!/usr/bin/env python3
"""Writes the README loop diagram SVGs, light and dark, next to this file:
python docs/assets/make_loop.py

The colours are the periwinkle tokens of docs/ui-spec.md and match make_banner.py.
The text uses generic sans and monospace families, so the diagram renders without
embedded fonts.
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
         weight: int | None = None, anchor: str = "start", spacing: float | None = None) -> str:
    attrs = [f'x="{x}"', f'y="{y}"', f'font-family="{font}"', f'font-size="{size}"',
             f'fill="{fill}"']
    if weight is not None:
        attrs.append(f'font-weight="{weight}"')
    if anchor != "start":
        attrs.append(f'text-anchor="{anchor}"')
    if spacing is not None:
        attrs.append(f'letter-spacing="{spacing}"')
    return f'<text {" ".join(attrs)}>{esc(value)}</text>'


def card(t: dict, index: int, x: int, title: str, *, title_font: str = SANS) -> list[str]:
    y = CARD_Y
    parts = [
        f'<rect x="{x}" y="{y}" width="{CARD_W}" height="{CARD_H}" rx="10" '
        f'fill="{t["surface"]}" stroke="{t["edge"]}"/>',
        f'<circle cx="{x + 25}" cy="{y + 30}" r="11" fill="{t["accent_soft"]}"/>',
        text(x + 25, y + 34.5, str(index), 12, t["accent"], weight=700, anchor="middle"),
        text(x + 45, y + 36, title, 17, t["ink"], font=title_font, weight=700),
    ]
    return parts


def loop(t: dict) -> str:
    p: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" '
        f'height="{H}" role="img" aria-label="sift run saves a trial to disk, sift grade '
        f'scores the saved trial with hidden tests and checks, and gives a verdict of '
        f'pass, fail or uncertain; sift report, sift gate and sift serve read the verdict; '
        f'sift grade --regrade scores the same trial again without running the agent.">',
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

    # Card 1: sift run
    x = CARD_X[0]
    p += card(t, 1, x, "sift run", title_font=MONO)
    p += [
        f'<rect x="{x + 18}" y="114" width="{CARD_W - 36}" height="30" rx="6" '
        f'fill="{t["surface2"]}" stroke="{t["edge"]}"/>',
        text(x + 28, 133.5, "$ sift run my-eval -g -n 3", 11.2, t["ink"], font=MONO),
        text(x + 18, 170, "runs the agent on every task", 12.5, t["muted"]),
        text(x + 18, 191, "in a fresh copy of its workspace,", 12.5, t["muted"]),
        text(x + 18, 212, "then saves the trial to disk", 12.5, t["muted"]),
    ]

    # Card 2: trial on disk
    x = CARD_X[1]
    p += card(t, 2, x, "trial on disk")
    files = ("run.json", "output.txt", "diff.patch", "trace.jsonl", "trajectory.atif.jsonl")
    for i, name in enumerate(files):
        y = 133 + i * 21
        p.append(f'<rect x="{x + 20}" y="{y - 8}" width="5" height="5" rx="1" '
                 f'fill="{t["accent_bright"]}"/>')
        p.append(text(x + 33, y, name, 12, t["ink"], font=MONO))

    # Card 3: sift grade
    x = CARD_X[2]
    p += card(t, 3, x, "sift grade", title_font=MONO)
    p += [
        text(x + 18, 134, "rebuilds the workspace,", 12.5, t["muted"]),
        text(x + 18, 155, "applies the diff, adds hidden", 12.5, t["muted"]),
        text(x + 18, 176, "tests after the agent exits,", 12.5, t["muted"]),
        text(x + 18, 197, "and runs the grader's checks", 12.5, t["muted"]),
    ]

    # Card 4: verdict
    x = CARD_X[3]
    p += card(t, 4, x, "verdict")
    chips = (
        ("pass", 56, t["pass_bg"], t["pass_fg"]),
        ("fail", 56, t["fail_bg"], t["fail_fg"]),
        ("uncertain", 86, t["uncertain_bg"], t["uncertain_fg"]),
    )
    chip_x = x + 18
    for label, width, bg, fg in chips:
        p.append(f'<rect x="{chip_x}" y="122" width="{width}" height="28" rx="14" '
                 f'fill="{bg}"/>')
        p.append(text(chip_x + width / 2, 140.5, label, 12, fg, weight=700, anchor="middle"))
        chip_x += width + 8
    p += [
        text(x + 127, 174, "checked · judged · unobserved", 11.2, t["muted"], font=MONO,
             anchor="middle"),
        text(x + 127, 201, "fails on any bad answer;", 12.5, t["muted"], anchor="middle"),
        text(x + 127, 221, "a pass needs every answer good", 12.5, t["muted"], anchor="middle"),
    ]

    # Arrows between the cards.
    for left in CARD_X[:-1]:
        x1 = left + CARD_W + 7
        x2 = left + CARD_W + 31
        p.append(f'<path d="M{x1} 154 L{x2} 154" stroke="{t["muted"]}" stroke-width="1.5" '
                 f'marker-end="url(#arrow)"/>')

    # Regrade loop from the saved trial back to grading.
    p += [
        f'<path d="M{CARD_X[1] + CARD_W // 2} 246 C{CARD_X[1] + CARD_W // 2} 286 '
        f'{CARD_X[2] + CARD_W // 2} 286 {CARD_X[2] + CARD_W // 2} 246" fill="none" '
        f'stroke="{t["accent"]}" stroke-width="1.6" stroke-dasharray="5 4" '
        f'marker-end="url(#arrowAccent)"/>',
        text(620, 300, "sift grade --regrade: the same trial, no new agent run", 12.5,
             t["accent"], weight=600, anchor="middle"),
    ]

    # Output strip.
    p += [
        f'<rect x="40" y="316" width="1120" height="30" rx="8" fill="{t["surface2"]}" '
        f'stroke="{t["edge"]}"/>',
        f'<path d="M413 322 V340 M787 322 V340" stroke="{t["edge"]}"/>',
        text(60, 335.5, "sift report", 12.5, t["accent"], font=MONO, weight=700),
        text(160, 335.5, "rates · CI · Range", 12, t["muted"], font=MONO),
        text(433, 335.5, "sift gate", 12.5, t["accent"], font=MONO, weight=700),
        text(512, 335.5, "CI thresholds", 12, t["muted"], font=MONO),
        text(807, 335.5, "sift serve", 12.5, t["accent"], font=MONO, weight=700),
        text(894, 335.5, "review UI and API", 12, t["muted"], font=MONO),
        f'<path d="M{CARD_X[3] + CARD_W // 2} 244 V309" stroke="{t["muted"]}" '
        f'stroke-width="1.5" marker-end="url(#arrow)"/>',
    ]

    p.append("</svg>")
    return "\n".join(p) + "\n"


if __name__ == "__main__":
    for theme, colours in THEMES.items():
        (OUT / f"loop-{theme}.svg").write_text(loop(colours), encoding="utf-8")
