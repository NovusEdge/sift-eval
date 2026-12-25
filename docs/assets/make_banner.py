"""Writes the banner and logo images, light and dark, next to this file:
uv run --no-project --with pillow python docs/assets/make_banner.py

Needs rsvg-convert and the fonts Noto Serif Display, Martian Mono and Geist Mono (Nerd Font
builds).

The colours are the periwinkle tokens of docs/ui-spec.md, and the fill is the ordered
dither of ui/src/components/dither-kit: the same Bayer matrix, dense under a crest and
thinning below it.

The banner is three waves that slosh, saved as an animated WebP. As an SVG it had to be
painted again on every frame and ran at 3 frames per second without a GPU. The WebP cannot
go inside an SVG: GitHub serves raw files with a Content-Security-Policy that blocks
images inside them. The dither grid does not move, only the shape passing over it does.
"""

import io
import math
import re
import subprocess
from pathlib import Path

from PIL import Image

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
COLS, ROWS = W // CELL, H // CELL
# 7 pixels a cell makes the image 1680 wide, twice the width of a README on GitHub.
CELL_PX = 7
SIZE = (COLS * CELL_PX, ROWS * CELL_PX)

LOOP_SECS, FPS = 8, 30
FRAMES = LOOP_SECS * FPS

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
    """Returns the <text> elements as outline paths, one per element.

    An SVG shown through an image tag cannot load fonts, so its text has to be outlines.
    """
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
    return "".join(
        [
            sigma(t, 78, 166, 112),
            f'<text x="166" y="166" font-family="{WORD_FONT}" font-weight="600" font-size="84" '
            f'letter-spacing="-5" fill="{t["ink"]}">sift</text>',
            f'<text x="84" y="218" font-family="{LABEL_FONT}" font-weight="400" font-size="21" '
            f'fill="{t["sub"]}">{TAGLINE}</text>',
        ]
    )


def rasterised(body):
    src = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">{body}</svg>'
    png = subprocess.run(
        ["rsvg-convert", "-w", str(SIZE[0]), "-h", str(SIZE[1])],
        input=src.encode(), capture_output=True, check=True,
    ).stdout
    return Image.open(io.BytesIO(png)).convert("RGBA")


def snap(v):
    return CELL * round(v / CELL)


def mix(bg, fg, alpha):
    """The solid colour of `fg` at `alpha` over `bg`, as an opaque RGBA tuple."""
    channels = [
        round(int(bg[i : i + 2], 16) * (1 - alpha) + int(fg[i : i + 2], 16) * alpha)
        for i in (1, 3, 5)
    ]
    return (*channels, 255)


def crest(wave, x, phase):
    """Crest height at x, `phase` of the way (0 to 1) through the loop."""
    turn = 2 * math.pi * phase
    amplitude, cycles, offset = wave["heave"]
    y = wave["mean"] + amplitude * math.sin(cycles * turn + offset)
    for length, amp, cycles, offset in wave["terms"]:
        y += amp * math.sin(2 * math.pi * x / length - cycles * turn + offset)
    return y


def fade_edge(value):
    """Where a cell of Bayer value `value` starts to show in the top row.

    The ramp empties the lockup's side of the banner. It leans: each row further down
    starts one cell further left.
    """
    start, span = 730, 500
    threshold = (value + 0.5) / 16
    eased = 0.5 - math.sin(math.asin(1 - 2 * threshold) / 3)  # inverse of smoothstep
    return snap(start + span * eased)


FADE_EDGES = [fade_edge(value) for value in range(16)]
# How far below the crest each Bayer value stays on, per wave. Density falls from 1 at the
# crest to 0 at `depth`, faster near the crest.
REACHES = [
    [snap(wave["depth"] * (1 - (value + 0.5) / 16) ** 1.5) for value in range(16)]
    for wave in WAVES
]


def cells(t, theme, phase):
    """The waves with one pixel per dither cell, transparent where the background shows."""
    off, on, line = (mix(t["bg"], t["accent"], alpha) for alpha in ALPHAS[theme])
    image = Image.new("RGBA", (COLS, ROWS), (0, 0, 0, 0))
    for col in range(COLS):
        tops = [snap(crest(wave, (col + 0.5) * CELL, phase)) for wave in WAVES]
        for row in range(ROWS):
            y = row * CELL
            value = BAYER[row % 4][col % 4]
            covering = [i for i, top in enumerate(tops) if y >= top]
            if not covering or col * CELL < FADE_EDGES[value] - y:
                continue
            front = covering[-1]
            depth = y - tops[front]
            if depth == 0:
                colour = line
            else:
                colour = on if depth <= REACHES[front][value] else off
            image.putpixel((col, row), colour)
    return image


def banner_frames(t, theme):
    frame = f'x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="6"'
    base = rasterised(f'<rect {frame} fill="{t["bg"]}"/>{lockup(t)}')
    border = rasterised(f'<rect {frame} fill="none" stroke="{t["edge"]}"/>')
    # Cuts the waves to the rounded corners.
    outline = rasterised(f'<rect {frame} fill="#fff" stroke="#fff"/>').getchannel("A")
    outside = Image.new("L", SIZE, 0)
    for n in range(FRAMES):
        image = base.copy()
        image.alpha_composite(cells(t, theme, n / FRAMES).resize(SIZE, Image.Resampling.NEAREST))
        image.alpha_composite(border)
        image.putalpha(Image.composite(image.getchannel("A"), outside, outline))
        yield image


def write_banner(t, theme):
    first, *rest = banner_frames(t, theme)
    first.save(
        OUT / f"banner-{theme}.webp", save_all=True, append_images=rest,
        duration=round(1000 / FPS), loop=0, lossless=True, quality=60, method=4,
    )
    # Shown under prefers-reduced-motion, which an animated image does not follow by itself.
    first.save(OUT / f"banner-{theme}-still.webp", lossless=True, quality=100, method=6)


if __name__ == "__main__":
    for theme, t in THEMES.items():
        write_banner(t, theme)
        (OUT / f"logo-{theme}.svg").write_text(logo(t), encoding="utf-8")
