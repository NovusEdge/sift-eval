"""Writes the banner and logo SVGs, light and dark, next to this file: python docs/assets/make_banner.py

Needs rsvg-convert and the fonts Noto Serif Display, Martian Mono and Geist Mono (Nerd Font
builds). Text is converted to outlines, because an SVG shown through an image tag cannot
load fonts.

The colours are the periwinkle tokens of docs/ui-spec.md, and the fill is the ordered
dither of ui/src/components/dither-kit: the same Bayer matrix, dense under a crest and
thinning below it.

The banner is three waves that slosh. Each wave is a loop of FRAMES crest shapes, and one
frame is one path, the region under the crest. The crest line and the sixteen dither
layers are that same path drawn again lower down, so a frame costs about half a kilobyte.
The dither grid does not move: only the shape passing over it does.
"""

import itertools
import math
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
    "light": dict(bg="#FFFFFF", edge="#D9DDE8", ink="#161922", sub="#555C6E", accent="#3F57C9"),
    "dark": dict(bg="#0F1115", edge="#232733", ink="#EEF0F6", sub="#8A90A0", accent="#8FA8FF"),
}
# Share of the accent in a cell, over the background: (off cell, on cell, crest line).
ALPHAS = {"dark": (0.13, 0.60, 0.95), "light": (0.10, 0.50, 0.85)}

# The same matrix as BAYER in dither-paint.ts.
BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]
CELL = 5
TILE = CELL * 4

LOOP_SECS, FPS = 6, 10
FRAMES = LOOP_SECS * FPS
X_LEFT = 430  # the fade mask shows nothing left of this

# Back to front. A term is (wavelength, amplitude, whole cycles per loop, phase): a
# positive cycle count travels right, a negative one left. Whole cycles make the loop
# seamless. heave is (amplitude, cycles, phase) of the wave's rise and fall as a whole.
# depth is how far the dither reaches below the crest.
WAVES = [
    dict(mean=118, depth=190, heave=(9, 1, 0.3),
         terms=[(620, 40, -1, 0.6), (270, 13, 2, 1.9), (1400, 16, 1, 4.0)]),
    dict(mean=180, depth=150, heave=(8, -1, 2.2),
         terms=[(470, 33, 1, 3.4), (210, 11, -2, 0.4), (980, 14, -1, 2.6)]),
    dict(mean=238, depth=120, heave=(7, 1, 4.4),
         terms=[(760, 28, -1, 5.1), (330, 10, 2, 3.0), (1700, 12, 1, 1.2)]),
]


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


def snap(v):
    return CELL * round(v / CELL)


def mix(bg, fg, alpha):
    """The solid colour of `fg` at `alpha` over `bg`.

    The waves are opaque so that a dither layer can be cut back by painting over it.
    With real transparency each cut would need a mask, redrawn on every frame.
    """
    channels = [
        round(int(bg[i : i + 2], 16) * (1 - alpha) + int(fg[i : i + 2], 16) * alpha)
        for i in (1, 3, 5)
    ]
    return "#" + "".join(f"{c:02X}" for c in channels)


def crest(wave, x, phase):
    """Crest height at x, `phase` of the way (0 to 1) through the loop."""
    turn = 2 * math.pi * phase
    amplitude, cycles, offset = wave["heave"]
    y = wave["mean"] + amplitude * math.sin(cycles * turn + offset)
    for length, amp, cycles, offset in wave["terms"]:
        y += amp * math.sin(2 * math.pi * x / length - cycles * turn + offset)
    return y


def under_crest(wave, phase):
    """Path of the whole-cell region under the crest, down past the banner's floor."""
    tops = [snap(crest(wave, x + CELL / 2, phase)) for x in range(X_LEFT, W, CELL)]
    cmds, run = [f"M{X_LEFT} {tops[0]}"], 0
    for prev, y in itertools.pairwise(tops):
        run += CELL
        if y != prev:
            cmds.append(f"h{run}v{y - prev}")
            run = 0
    # Far enough down that the lowest copy of the path still covers the floor.
    cmds.append(f"h{run + CELL}V{H + 400}H{X_LEFT}z")
    return "".join(cmds)


def pattern(pattern_id, value, fill, shift=0):
    """One cell of the Bayer tile.

    `shift` undoes the y offset of the <use> that this pattern fills, so that every layer
    stays on the one fixed grid.
    """
    row, col = next(
        (r, c) for r, values in enumerate(BAYER) for c, v in enumerate(values) if v == value
    )
    transform = f' patternTransform="translate(0 {-shift})"' if shift else ""
    return (
        f'<pattern id="{pattern_id}" width="{TILE}" height="{TILE}" '
        f'patternUnits="userSpaceOnUse"{transform}>'
        f'<path d="M{col * CELL} {row * CELL}h{CELL}v{CELL}h-{CELL}z" fill="{fill}"/></pattern>'
    )


def fade_mask():
    """A dithered ramp that empties the lockup's side: nothing left of a slanted line,
    everything at the bottom right."""
    start, span = 730, 500
    layers = []
    for value in range(16):
        threshold = (value + 0.5) / 16
        eased = 0.5 - math.sin(math.asin(1 - 2 * threshold) / 3)  # inverse of smoothstep
        # A staircase of whole cells: a straight slanted edge would cut cells into triangles.
        stairs = f"v{CELL}h-{CELL}" * (H // CELL)
        layers.append(
            f'<path d="M{W} 0H{snap(start + span * eased)}{stairs}H{W}z" fill="url(#m{value})"/>'
        )
    return (
        f'<mask id="fade" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}">'
        f'<g shape-rendering="crispEdges">{"".join(layers)}</g></mask>'
    )


def wave_parts(i, wave, t, theme):
    """Returns (defs, drawing) for wave i."""
    off_alpha, on_alpha, line_alpha = ALPHAS[theme]
    off = mix(t["bg"], t["accent"], off_alpha)
    on = mix(t["bg"], t["accent"], on_alpha)
    line = mix(t["bg"], t["accent"], line_alpha)

    # A negative delay puts frame n at n / FPS seconds into the loop from the start.
    frames = "".join(
        f'<path class="f{" f0" if n == 0 else ""}" d="{under_crest(wave, n / FRAMES)}" '
        f'style="animation-delay:{(n - FRAMES) / FPS:.1f}s"/>'
        for n in range(FRAMES)
    )
    defs = [f'<g id="w{i}">{frames}</g>']
    # The crest line is the top row of cells: the region in the line colour, then the
    # same region one cell lower in the off colour.
    drawing = [
        f'<use href="#w{i}" fill="{line}"/>',
        f'<use href="#w{i}" y="{CELL}" fill="{off}"/>',
    ]
    for value in range(16):
        # Density falls from 1 at the crest to 0 at `depth`, faster near the crest.
        reach = snap(wave["depth"] * (1 - (value + 0.5) / 16) ** 1.5)
        if not reach:
            continue
        # This layer's cells are on from the crest down to `reach`: paint them on
        # everywhere under the crest, then paint them off again below `reach`.
        defs.append(pattern(f"n{i}_{value}", value, on, shift=CELL))
        defs.append(pattern(f"x{i}_{value}", value, off, shift=CELL + reach))
        drawing.append(f'<use href="#w{i}" y="{CELL}" fill="url(#n{i}_{value})"/>')
        drawing.append(f'<use href="#w{i}" y="{CELL + reach}" fill="url(#x{i}_{value})"/>')
    return "".join(defs), "".join(drawing)


# Frame 0 is the one shown where the animation does not run: reduced motion, and
# renderers without CSS animation.
CSS = (
    f".f{{opacity:0;animation:show {LOOP_SECS}s steps(1) infinite}}.f0{{opacity:1}}"
    f"@keyframes show{{0%{{opacity:1}}{100 / FRAMES:.4f}%,100%{{opacity:0}}}}"
    "@media (prefers-reduced-motion:reduce){.f{animation:none}}"
)


def banner(t, theme):
    frame = f'x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="6"'
    parts = [wave_parts(i, wave, t, theme) for i, wave in enumerate(WAVES)]
    mask_patterns = "".join(pattern(f"m{value}", value, "#fff") for value in range(16))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        f'role="img" aria-label="sift: {TAGLINE}">\n'
        f"<style>{CSS}</style>\n"
        f"<defs>{mask_patterns}{fade_mask()}{''.join(d for d, _ in parts)}"
        f'<clipPath id="frame"><rect {frame}/></clipPath></defs>\n'
        f'<rect {frame} fill="{t["bg"]}"/>\n'
        f'<g clip-path="url(#frame)"><g mask="url(#fade)" shape-rendering="crispEdges">\n'
        + "\n".join(drawing for _, drawing in parts)
        + f'\n</g></g>\n<rect {frame} fill="none" stroke="{t["edge"]}"/>\n{lockup(t)}\n</svg>\n'
    )


if __name__ == "__main__":
    for theme, t in THEMES.items():
        (OUT / f"banner-{theme}.svg").write_text(banner(t, theme), encoding="utf-8")
        (OUT / f"logo-{theme}.svg").write_text(logo(t), encoding="utf-8")
