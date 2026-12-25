"""Writes the README loop diagram SVGs, light and dark, next to this file:
uv run --no-project --with pillow python docs/assets/make_loop.py

Needs the same tools and fonts as make_banner.py. The colours are the periwinkle tokens of
docs/ui-spec.md.

The motion is CSS inside the SVG and follows one trial: the agent works, its files land in
the trial, the checks pass it, a hidden test is added, and a regrade of the same files
fails it while the agent stays off. Without animation (prefers-reduced-motion, or a renderer
with no CSS animation) the diagram shows the end of that story, so every element is drawn in
its final state and the keyframes only hide it earlier.

GitHub shows the diagram at about 70% of its size, so text under 17 units is too small.
"""

import re
from pathlib import Path

from make_banner import LABEL_FONT, outlined

OUT = Path(__file__).parent
W, H = 1200, 410
LOOP_SECS = 12

THEMES = {
    "light": dict(bg="#FFFFFF", panel="#F6F8FC", edge="#D9DDE8", line="#B4BBCB", ink="#161922",
                  muted="#5A6578", accent="#3F57C9", accent_soft="#ECEEFA",
                  pass_fg="#0F7340", pass_bg="#D3F0DF", fail_fg="#C4261C", fail_bg="#FBDAD7"),
    "dark": dict(bg="#0F1115", panel="#141821", edge="#232733", line="#444B5C", ink="#EEF0F6",
                 muted="#8A90A0", accent="#8FA8FF", accent_soft="#1C2333",
                 pass_fg="#3DDC84", pass_bg="#123322", fail_fg="#FF7A70", fail_bg="#3A1719"),
}

# (x, width) of the three panels.
RUN, TRIAL, GRADE = (56, 320), (464, 272), (824, 320)
PANEL_TOP, PANEL_H = 118, 200
PANEL_BOTTOM = PANEL_TOP + PANEL_H
MIDDLE = PANEL_TOP + PANEL_H / 2
ROWS = [PANEL_TOP + 28 + 48 * i for i in range(4)]
PAD = 24
ARC_Y = 366

STEPS = [("read", "src/parser.py"), ("edit", "src/parser.py"), ("run", "pytest"), ("exit", "0")]
FILES = ["run.json", "output.txt", "diff.patch", "trace.jsonl"]
CHECKS = ["pytest", "diff_guard", "hidden tests"]

# Seconds into the loop.
STEP_AT = [0.4, 0.9, 1.4, 1.9]
FILES_LEAVE = 2.5
FILE_STAGGER = 0.08
FILE_FLIGHT = 0.7
FIRST_GRADE = 3.9
FIRST_MARKS = [4.6, 5.0]
FIRST_VERDICT = 5.5
TEST_ADDED = 7.0
REGRADE = 7.8
SECOND_MARKS = [8.8, 9.1, 9.4]
SECOND_VERDICT = 9.9
RESET = 11.5

ARRIVE = "cubic-bezier(.22,1,.36,1)"
CROSS = "cubic-bezier(.76,0,.24,1)"
POP = "cubic-bezier(.34,1.56,.64,1)"
LEAVE = "cubic-bezier(.7,0,.84,0)"

HIDDEN, SHOWN = "opacity:0", "opacity:1"
SMALL, FULL = "opacity:0;transform:scale(.4)", "opacity:1;transform:scale(1)"


class Motion:
    """Collects one keyframe track per animated element."""

    def __init__(self):
        self.rules = []

    def track(self, *keys):
        """Returns the class of a new track.

        A key is (seconds, css) or (seconds, css, easing towards the next key). The first
        and last keys are held to the ends of the loop, and must be equal for it to close.
        """
        assert keys[0][1] == keys[-1][1], "the loop would jump at its seam"
        assert all(a[0] < b[0] for a, b in zip(keys, keys[1:])), "keys out of order"
        name = f"k{len(self.rules)}"
        stops = []
        for seconds, css, *easing in keys:
            timing = f";animation-timing-function:{easing[0]}" if easing else ""
            stops.append(f"{100 * seconds / LOOP_SECS:.2f}%{{{css}{timing}}}")
        first, last = keys[0][1], keys[-1][1]
        self.rules.append(
            f"@keyframes {name}{{0%{{{first}}}{''.join(stops)}100%{{{last}}}}}"
            f".{name}{{animation-name:{name}}}"
        )
        return f"m {name}"

    def shown(self, *spans, hidden=HIDDEN, visible=SHOWN, enter=0.3, leave=0.2, easing=ARRIVE):
        """A track that is visible during each (start, end) span."""
        keys = []
        for start, end in spans:
            keys += [(start, hidden, easing), (start + enter, visible),
                     (end, visible, LEAVE), (end + leave, hidden)]
        return self.track(*keys)

    def css(self):
        return (
            f".m{{animation-duration:{LOOP_SECS}s;animation-iteration-count:infinite;"
            "transform-box:fill-box;transform-origin:center}"
            + "".join(self.rules)
            + "@media (prefers-reduced-motion:reduce){.m{animation:none}}"
        )


def label(x, y, value, size, fill, *, weight=400, anchor="start"):
    """Text centred on the line y, as an outline."""
    # 0.355 em is half the cap height of Geist Mono.
    text = (
        f'<text x="{x}" y="{y + 0.355 * size:.2f}" font-family="{LABEL_FONT}" '
        f'font-weight="{weight}" font-size="{size}" text-anchor="{anchor}">{value}</text>'
    )
    outline = re.search(r'\sd="([^"]*)"', outlined([text], W, H)).group(1)
    return f'<path d="{outline.strip()}" fill="{fill}"/>'


def group(css_class, *parts, opacity=None):
    resting = f' opacity="{opacity}"' if opacity is not None else ""
    return f'<g class="{css_class}"{resting}>{"".join(parts)}</g>'


def panel(t, m, place, title, subtitle, active):
    """A titled panel whose outline takes the accent during the `active` spans."""
    x, width = place
    box = f'x="{x}" y="{PANEL_TOP}" width="{width}" height="{PANEL_H}" rx="10"'
    focus = m.shown(*active, enter=0.35, leave=0.35)
    return [
        label(x, 56, title, 25, t["ink"], weight=600),
        label(x, 88, subtitle, 17, t["muted"]),
        f'<rect {box} fill="{t["panel"]}" stroke="{t["edge"]}" stroke-width="1.5"/>',
        f'<rect class="{focus}" {box} fill="none" stroke="{t["accent"]}" stroke-width="2.5" '
        'opacity="0"/>',
    ]


def document(t, x, y):
    """A page with a folded corner, centred on (x, y)."""
    return (
        f'<path d="M{x - 8} {y - 10}h10l6 6v14h-16z" fill="{t["bg"]}" stroke="{t["accent"]}" '
        f'stroke-width="1.8" stroke-linejoin="round"/>'
        f'<path d="M{x + 2} {y - 10}v6h6" fill="none" stroke="{t["accent"]}" '
        'stroke-width="1.8" stroke-linejoin="round"/>'
    )


def mark(t, x, y, outcome):
    shape = "M-5 .5L-1.5 4L5.5 -3.5" if outcome == "pass" else "M-4 -4L4 4M4 -4L-4 4"
    return (
        f'<circle cx="{x}" cy="{y}" r="13" fill="{t[outcome + "_bg"]}"/>'
        f'<path transform="translate({x} {y})" d="{shape}" fill="none" '
        f'stroke="{t[outcome + "_fg"]}" stroke-width="2.4" stroke-linecap="round" '
        'stroke-linejoin="round"/>'
    )


def verdict(t, right, y, outcome):
    return (
        f'<rect x="{right - 76}" y="{y - 16}" width="76" height="32" rx="16" '
        f'fill="{t[outcome + "_bg"]}"/>'
        + label(right - 38, y, outcome, 18, t[outcome + "_fg"], weight=600, anchor="middle")
    )


def arrow_head(x, y, direction, colour):
    shape = {"right": "l-9 -5.5v11z", "up": "l-5.5 9h11z"}[direction]
    return f'<path d="M{x} {y}{shape}" fill="{colour}"/>'


def run_panel(t, m):
    x, _ = RUN
    # The agent has exited by the time its files are on disk, and stays dim from then on.
    dim = m.track((FILES_LEAVE + 0.6, SHOWN, CROSS), (FILES_LEAVE + 1.1, "opacity:.4"),
                  (RESET, "opacity:.4", CROSS), (RESET + 0.4, SHOWN))
    rows = []
    for at, y, (verb, target) in zip(STEP_AT, ROWS, STEPS):
        shown = m.shown((at, RESET), hidden="opacity:0;transform:translateX(-10px)",
                        visible="opacity:1;transform:none")
        rows.append(group(shown, label(x + PAD, y, verb, 19, t["muted"]),
                          label(x + PAD + 64, y, target, 19, t["ink"])))
    frame = panel(t, m, RUN, "sift run", "the agent does the task", [(0.1, FILES_LEAVE)])
    return [group(dim, *frame, *rows)]


def trial_panel(t, m):
    x, _ = TRIAL
    icon_x = x + PAD + 8
    flight = icon_x - (RUN[0] + RUN[1] - 40)
    parts = panel(t, m, TRIAL, "trial", "saved on disk",
                  [(FILES_LEAVE + 0.5, FIRST_GRADE + 0.3), (REGRADE - 0.1, REGRADE + 0.7)])
    for i, (y, name) in enumerate(zip(ROWS, FILES)):
        leave = FILES_LEAVE + i * FILE_STAGGER
        land = leave + FILE_FLIGHT
        start = f"transform:translateX(-{flight}px)"
        flying = m.track((leave - 0.15, f"opacity:0;{start}"), (leave, f"opacity:1;{start}", CROSS),
                         (land, "opacity:1;transform:none"),
                         (RESET, "opacity:1;transform:none", LEAVE),
                         (RESET + 0.2, "opacity:0;transform:none"),
                         (RESET + 0.3, f"opacity:0;{start}"))
        parts.append(group(m.shown((land - 0.1, RESET)),
                           label(icon_x + 24, y, name, 19, t["ink"])))
        parts.append(group(flying, document(t, icon_x, y)))
    return parts


def grade_panel(t, m):
    x, width = GRADE
    right = x + width - PAD
    parts = panel(t, m, GRADE, "sift grade", "checks the saved trial",
                  [(FIRST_GRADE + 0.4, FIRST_VERDICT + 0.8), (REGRADE + 0.8, RESET)])

    added = m.shown((TEST_ADDED, RESET), hidden="opacity:0;transform:translateY(-10px)",
                    visible="opacity:1;transform:none", enter=0.4)
    noticed = m.shown((TEST_ADDED + 0.1, REGRADE + 0.4), leave=0.4)
    parts.append(group(noticed,
                       f'<rect x="{x + 12}" y="{ROWS[2] - 18}" width="{width - 24}" height="36" '
                       f'rx="7" fill="{t["accent_soft"]}"/>',
                       label(right, ROWS[2], "added", 17, t["accent"], anchor="end"), opacity=0))
    for i, (y, name) in enumerate(zip(ROWS, CHECKS)):
        text = label(x + PAD, y, name, 19, t["ink"])
        parts.append(group(added, text) if i == 2 else text)
        spans = [(SECOND_MARKS[i], RESET)]
        if i < 2:
            spans.insert(0, (FIRST_MARKS[i], REGRADE))
        popped = m.shown(*spans, hidden=SMALL, visible=FULL, easing=POP)
        parts.append(group(popped, mark(t, right - 13, y, "fail" if i == 2 else "pass")))

    y = ROWS[3]
    parts += [
        f'<path d="M{x} {y - 24}h{width}" stroke="{t["edge"]}" stroke-width="1.5"/>',
        label(x + PAD, y, "verdict", 19, t["muted"]),
        group(m.shown((FIRST_VERDICT, REGRADE), hidden=SMALL, visible=FULL, easing=POP),
              verdict(t, right, y, "pass"), opacity=0),
        group(m.shown((SECOND_VERDICT, RESET), hidden=SMALL, visible=FULL, easing=POP),
              verdict(t, right, y, "fail")),
    ]
    return parts


def connectors(t, m):
    parts = []
    for (x, width), (next_x, _) in ((RUN, TRIAL), (TRIAL, GRADE)):
        parts.append(f'<path d="M{x + width + 10} {MIDDLE}H{next_x - 16}" stroke="{t["line"]}" '
                     'stroke-width="2"/>' + arrow_head(next_x - 9, MIDDLE, "right", t["line"]))

    start_x = TRIAL[0] + TRIAL[1]
    hop = GRADE[0] - start_x
    away, there = "transform:translateX(0px)", f"transform:translateX({hop}px)"
    sent = m.track((FIRST_GRADE - 0.15, f"opacity:0;{away}"),
                   (FIRST_GRADE, f"opacity:1;{away}", CROSS),
                   (FIRST_GRADE + 0.6, f"opacity:1;{there}"),
                   (FIRST_GRADE + 0.75, f"opacity:0;{there}"),
                   (FIRST_GRADE + 0.85, f"opacity:0;{away}"))
    parts.append(group(sent, document(t, start_x, MIDDLE), opacity=0))

    left, right = TRIAL[0] + TRIAL[1] / 2, GRADE[0] + GRADE[1] / 2
    arc = (f'd="M{left} {PANEL_BOTTOM + 8}V{ARC_Y - 14}q0 14 14 14H{right - 14}'
           f'q14 0 14 -14V{PANEL_BOTTOM + 17}" fill="none" stroke-width="2"')
    # Drawn from the trial to the checks. pathLength lets the dash be one unit long.
    drawn = m.track((REGRADE, "stroke-dashoffset:1", CROSS), (REGRADE + 0.8, "stroke-dashoffset:0"),
                    (RESET + 0.2, "stroke-dashoffset:0"), (RESET + 0.3, "stroke-dashoffset:1"))
    lit = m.shown((REGRADE, RESET))
    pointed = m.shown((REGRADE + 0.7, RESET), enter=0.15)
    middle = (left + right) / 2
    command = "sift grade --regrade"
    parts += [
        f'<path {arc} stroke="{t["line"]}"/>',
        arrow_head(right, PANEL_BOTTOM + 9, "up", t["line"]),
        group(lit, f'<path class="{drawn}" {arc} pathLength="1" stroke-dasharray="1" '
                   f'stroke="{t["accent"]}"/>'),
        group(pointed, arrow_head(right, PANEL_BOTTOM + 9, "up", t["accent"])),
        f'<rect x="{middle - 128}" y="{ARC_Y - 14}" width="256" height="28" fill="{t["bg"]}"/>',
        label(middle, ARC_Y, command, 19, t["muted"], anchor="middle"),
        group(lit, label(middle, ARC_Y, command, 19, t["accent"], anchor="middle")),
        group(m.shown((REGRADE + 0.3, RESET), enter=0.5),
              label(RUN[0], ARC_Y, "the agent is not run again", 17, t["muted"])),
    ]
    return parts


def loop(t):
    m = Motion()
    drawing = [*connectors(t, m), *run_panel(t, m), *trial_panel(t, m), *grade_panel(t, m)]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        'role="img" aria-label="sift run saves a trial to disk, sift grade checks the saved '
        'trial, and sift grade --regrade checks the same trial again without the agent">\n'
        f"<style>{m.css()}</style>\n"
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="6" fill="{t["bg"]}" '
        f'stroke="{t["edge"]}"/>\n' + "\n".join(drawing) + "\n</svg>\n"
    )


if __name__ == "__main__":
    for theme, t in THEMES.items():
        (OUT / f"loop-{theme}.svg").write_text(loop(t), encoding="utf-8")
