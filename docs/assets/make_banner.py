"""Writes the banner and logo SVGs, light and dark, next to this file: python docs/assets/make_banner.py

Needs rsvg-convert and the fonts Noto Serif Display, Martian Mono (Nerd Font build)
and IBM Plex Sans. Text is converted to outlines,
because an SVG shown through an image tag cannot load fonts.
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

THEMES = {
    "light": dict(bg="#f6f7f4", edge="#e1e4dd", ink="#101815", sub="#5c6660", faint="#c9cec6",
                  ok="#1f9d6b", bad="#e2553d", unsure="#e2a72e"),
    "dark": dict(bg="#0e1412", edge="#232c28", ink="#eef2ee", sub="#98a39c", faint="#4a5750",
                 ok="#4cc995", bad="#f0705a", unsure="#f0c050"),
}

X0, X1 = 500, 1150
MESHES = [640, 820, 1000]
ROWS, PER_ROW = 9, 27
ROW_PITCH = 24
Y0 = (H - (ROWS - 1) * ROW_PITCH) / 2
LOOP_SECS = 36
# Share of dots stopped by each mesh; the rest reach the right edge.
STOPPED = [0.45, 0.29, 0.15]


def pct(x):
    return 100 * (x - X0) / (X1 - X0)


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
            f'<text x="84" y="220" font-family="IBM Plex Sans" font-weight="500" font-size="25" '
            f'fill="{t["sub"]}">{TAGLINE}</text>',
        ],
        W,
        H,
    )


def css(t):
    m1, m2, m3 = (pct(m) for m in MESHES)
    fade_in = pct(X0 + 130)

    def opacity(stop):
        if stop is None:
            return f"0%{{opacity:0}}{fade_in:.1f}%{{opacity:1}}96%{{opacity:1}}100%{{opacity:0}}"
        return (
            f"0%{{opacity:0}}{fade_in:.1f}%{{opacity:1}}{stop - 0.4:.1f}%{{opacity:1}}"
            f"{stop + 1.4:.1f}%,100%{{opacity:0}}"
        )

    def tint(colour):
        return f"0%,{m2 - 0.8:.1f}%{{fill:{t['faint']}}}{m2 + 0.8:.1f}%,100%{{fill:{colour}}}"

    travel = X1 - X0
    return f"""
.d{{fill:{t['faint']};transform-box:fill-box;transform-origin:center;animation-duration:{LOOP_SECS}s;animation-timing-function:linear;animation-iteration-count:infinite}}
.s1{{animation-name:move,stop1}}.s2{{animation-name:move,stop2}}
.s3.ok{{animation-name:move,stop3,ok}}.s3.bad{{animation-name:move,stop3,bad}}.s3.un{{animation-name:move,stop3,un}}
.s4.ok{{animation-name:move,pass,ok}}.s4.un{{animation-name:move,pass,un}}
@keyframes move{{0%{{transform:translateX(0) scale(1)}}{m1:.1f}%{{transform:translateX({travel * m1 / 100:.0f}px) scale(1)}}{m1 + 2:.1f}%{{transform:translateX({travel * (m1 + 2) / 100:.0f}px) scale(1.12)}}{m2:.1f}%{{transform:translateX({travel * m2 / 100:.0f}px) scale(1.12)}}{m2 + 2:.1f}%{{transform:translateX({travel * (m2 + 2) / 100:.0f}px) scale(1.25)}}{m3:.1f}%{{transform:translateX({travel * m3 / 100:.0f}px) scale(1.25)}}{m3 + 2:.1f}%{{transform:translateX({travel * (m3 + 2) / 100:.0f}px) scale(1.45)}}100%{{transform:translateX({travel}px) scale(1.45)}}}}
@keyframes stop1{{{opacity(m1)}}}@keyframes stop2{{{opacity(m2)}}}@keyframes stop3{{{opacity(m3)}}}@keyframes pass{{{opacity(None)}}}
@keyframes ok{{{tint(t['ok'])}}}@keyframes bad{{{tint(t['bad'])}}}@keyframes un{{{tint(t['unsure'])}}}
@media (prefers-reduced-motion:reduce){{.d{{animation-play-state:paused}}}}
"""


def dots():
    rng = random.Random(7)
    parts = []
    for row in range(ROWS):
        y = Y0 + row * ROW_PITCH
        for i in range(PER_ROW):
            roll = rng.random()
            if roll < STOPPED[0]:
                cls = "s1"
            elif roll < STOPPED[0] + STOPPED[1]:
                cls = "s2"
            elif roll < sum(STOPPED):
                cls = "s3 " + rng.choice(["bad", "bad", "un", "ok"])
            else:
                cls = "s4 " + rng.choice(["ok", "ok", "ok", "ok", "un"])
            # A negative delay starts each dot part-way along, so the field is full at t = 0.
            phase = (i + (0.5 if row % 2 else 0)) / PER_ROW
            parts.append(
                f'<circle class="d {cls}" cx="{X0}" cy="{y:.0f}" r="3.6" '
                f'style="animation-delay:-{phase * LOOP_SECS:.2f}s"/>'
            )
    return "\n".join(parts)


def banner(t):
    meshes = "\n".join(
        f'<line x1="{m}" y1="34" x2="{m}" y2="266" stroke="{t["sub"]}" stroke-width="1.5" '
        f'stroke-dasharray="2 7" stroke-linecap="round"/>'
        for m in MESHES
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        f'role="img" aria-label="sift: {TAGLINE}">\n'
        f"<style>{css(t)}</style>\n"
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="16" fill="{t["bg"]}" stroke="{t["edge"]}"/>\n'
        f"{dots()}\n{meshes}\n{lockup(t)}\n</svg>\n"
    )


if __name__ == "__main__":
    for theme, t in THEMES.items():
        (OUT / f"banner-{theme}.svg").write_text(banner(t))
        (OUT / f"logo-{theme}.svg").write_text(logo(t))
