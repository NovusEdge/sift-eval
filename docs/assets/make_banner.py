"""Writes the banner and logo SVGs, light and dark, next to this file: python docs/assets/make_banner.py

Needs rsvg-convert and the fonts Noto Serif Display, Martian Mono and Geist Mono (Nerd Font
builds). Text is converted to outlines, because an SVG shown through an image tag cannot
load fonts.

The colours are the periwinkle tokens of docs/ui-spec.md, and the fill is the ordered
dither of ui/src/components/dither-kit: one colour at two opacities, dense at the floor
of the chart and thinning toward its line.
"""

import random
import re
import subprocess
from pathlib import Path

OUT = Path(__file__).parent
W, H = 1200, 300
TAGLINE = "Iterative evals for coding agents"
SIGMA_FONT = "Noto Serif Display"
WORD_FONT = "MartianMono Nerd Font"
LABEL_FONT = "GeistMono Nerd Font"

THEMES = {
    "light": dict(bg="#FFFFFF", edge="#D9DDE8", ink="#161922", sub="#555C6E", accent="#3F57C9",
                  ok="#0F7340", bad="#C4261C", unsure="#875800"),
    "dark": dict(bg="#0F1115", edge="#232733", ink="#EEF0F6", sub="#8A90A0", accent="#8FA8FF",
                 ok="#3DDC84", bad="#FF5A4F", unsure="#FFB020"),
}

# The same matrix as BAYER in dither-paint.ts.
BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]
CELL = 5
ON_ALPHA, OFF_ALPHA, LINE_ALPHA = 0.8, 0.32, 0.72

X0, X1 = 560, 1150
FLOOR, CEILING = 222, 44
# Pass rate after each round of revising the eval. Invented, for the shape only.
ROUNDS = [0.16, 0.30, 0.27, 0.46, 0.58, 0.54, 0.73, 0.82, 0.90]
STRIP_Y, STRIP_MARKS = 252, 30
SHIMMER_SECS = 9


def _two_decimals(match):
    return f"{float(match.group()):.2f}".rstrip("0").rstrip(".")


def outlined(texts, width, height):
    """Returns the <text> elements as outline paths, one per element."""
    src = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}">{"".join(texts)}</svg>'
    )
    out = subprocess.run(
        ["rsvg-convert", "-f", "svg"], input=src.encode(), capture_output=True, check=True
    ).stdout.decode()
    paths = re.findall(r"<path[^>]*/>", out)
    assert len(paths) == len(texts), "expected one outline per text element"
    return "\n".join(re.sub(r"-?\d+\.\d{3,}", _two_decimals, p) for p in paths)


def sigma(t, x, y, size):
    """The logo: a sigma, the selection operator of relational algebra."""
    return (
        f'<text x="{x}" y="{y}" font-family="{SIGMA_FONT}" font-style="italic" font-weight="600" '
        f'font-size="{size}" fill="{t["ink"]}">σ</text>'
    )


def logo(t):
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96" width="96" height="96" '
        f'role="img" aria-label="sift">\n{outlined([sigma(t, 9, 77, 104)], 96, 96)}\n</svg>\n'
    )


def lockup(t):
    return outlined(
        [
            sigma(t, 78, 166, 112),
            f'<text x="166" y="166" font-family="{WORD_FONT}" font-weight="600" font-size="84" '
            f'letter-spacing="-5" fill="{t["ink"]}">sift</text>',
            f'<text x="84" y="218" font-family="{LABEL_FONT}" font-weight="400" font-size="21" '
            f'fill="{t["sub"]}">{TAGLINE}</text>',
        ],
        W,
        H,
    )


def line_points():
    step = (X1 - X0) / (len(ROUNDS) - 1)
    return [(X0 + i * step, FLOOR - rate * (FLOOR - CEILING)) for i, rate in enumerate(ROUNDS)]


def under_line(threshold):
    """The part of the area where the dither is denser than `threshold`.

    Density is 0 on the line and 1 on the floor, so the part is what lies under the line
    after it is moved that share of the way down to the floor.
    """
    lowered = [(x, y + threshold * (FLOOR - y)) for x, y in line_points()]
    path = " ".join(f"{x:.0f},{y:.1f}" for x, y in lowered)
    return f"{X0},{FLOOR} {path} {X1},{FLOOR}"


def chart(t):
    tile = CELL * 4
    patterns, layers = [], []
    for row, values in enumerate(BAYER):
        for col, value in enumerate(values):
            patterns.append(
                f'<pattern id="b{value}" width="{tile}" height="{tile}" patternUnits="userSpaceOnUse">'
                # A pattern takes its fill from its own ancestors, not from the shape it fills.
                f'<rect x="{col * CELL}" y="{row * CELL}" width="{CELL}" height="{CELL}" '
                f'fill="{t["accent"]}"/></pattern>'
            )
            # A negative delay spreads the layers over the loop, so the shimmer is under way at t = 0.
            layers.append(
                f'<polygon class="l" points="{under_line((value + 0.5) / 16)}" fill="url(#b{value})" '
                f'style="animation-delay:-{value / 16 * SHIMMER_SECS:.2f}s"/>'
            )
    line = " ".join(f"{x:.0f},{y:.1f}" for x, y in line_points())
    return (
        f"<defs>{''.join(patterns)}</defs>\n"
        f'<g fill="{t["accent"]}" shape-rendering="crispEdges">\n'
        f'<polygon points="{under_line(0)}" fill-opacity="{OFF_ALPHA}"/>\n'
        f'<g fill-opacity="{ON_ALPHA - OFF_ALPHA:.2f}">\n' + "\n".join(layers) + "\n</g>\n</g>\n"
        f'<polyline points="{line}" fill="none" stroke="{t["accent"]}" stroke-opacity="{LINE_ALPHA}" '
        f'stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>\n'
        f'<line x1="{X0}" y1="{FLOOR + 0.5}" x2="{X1}" y2="{FLOOR + 0.5}" stroke="{t["edge"]}"/>'
    )


def trial_strip(t):
    """One mark per trial, in the shapes the UI gives a verdict: a filled square failed,
    a hollow square is undecided, a small dot passed."""
    rng = random.Random(7)
    pitch = (X1 - X0) / (STRIP_MARKS - 1)
    marks = []
    for i in range(STRIP_MARKS):
        x = X0 + i * pitch
        position = i / (STRIP_MARKS - 1) * (len(ROUNDS) - 1)
        left = int(position)
        right = min(left + 1, len(ROUNDS) - 1)
        pass_rate = ROUNDS[left] + (ROUNDS[right] - ROUNDS[left]) * (position - left)
        roll = rng.random()
        if roll < pass_rate:
            marks.append(f'<circle cx="{x:.1f}" cy="{STRIP_Y}" r="2.6" fill="{t["ok"]}"/>')
        elif roll < pass_rate + 0.08:
            marks.append(
                f'<rect x="{x - 4:.1f}" y="{STRIP_Y - 4}" width="8" height="8" fill="none" '
                f'stroke="{t["unsure"]}" stroke-width="1.8"/>'
            )
        else:
            marks.append(
                f'<rect x="{x - 4.5:.1f}" y="{STRIP_Y - 4.5}" width="9" height="9" fill="{t["bad"]}"/>'
            )
    return "\n".join(marks)


CSS = f"""
.l{{animation:shimmer {SHIMMER_SECS}s ease-in-out infinite}}
@keyframes shimmer{{0%,100%{{opacity:1}}50%{{opacity:.25}}}}
@media (prefers-reduced-motion:reduce){{.l{{animation:none}}}}
"""


def banner(t):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        f'role="img" aria-label="sift: {TAGLINE}">\n'
        f"<style>{CSS}</style>\n"
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="6" fill="{t["bg"]}" stroke="{t["edge"]}"/>\n'
        f"{chart(t)}\n{trial_strip(t)}\n{lockup(t)}\n</svg>\n"
    )


if __name__ == "__main__":
    for theme, t in THEMES.items():
        (OUT / f"banner-{theme}.svg").write_text(banner(t), encoding="utf-8")
        (OUT / f"logo-{theme}.svg").write_text(logo(t), encoding="utf-8")
