"""Draw printed lines as the paper strip would look, and list their codes.

A printed line is (20 printer codes, rows printed). A complete line (7 rows)
feeds the paper by LINE_PITCH; a cut-off one only by its rows, as the
emulator models it."""

from pathlib import Path

import numpy as np

from .fit import ORIENTATIONS
from .font import CHAR_STEP, DOT_RADIUS, FONT, NAMES, line_width

MARGIN = 2.0  # dp of blank paper around the dots
LINE_PITCH = 10.18  # dp, a complete line
PAPER = "#f7f4ec"
INK = "#1f2a44"
TARGET = "#e8a0a0"


def printed_dots(lines):
    """Paper coordinates of the dots, and the length of paper used."""
    pts, y = [], 0.0
    for codes, rows in lines:
        for c, code in enumerate(codes):
            for r in range(rows):
                for b in range(5):
                    if FONT[code][r] >> (4 - b) & 1:
                        pts.append((c * CHAR_STEP + b, y + r))
        y += LINE_PITCH if rows == 7 else rows
    return np.array(pts, dtype=float).reshape(-1, 2), y


def _view(length, orientation):
    """Size of the view and a function mapping paper coordinates to it:
    the strip turned so the picture is the right way up."""
    w = line_width() + 2 * MARGIN
    h = length - 1 + 2 * MARGIN
    turns = ORIENTATIONS[orientation]

    def view(p):
        x, y = p[:, 0] + MARGIN, p[:, 1] + MARGIN
        return np.column_stack([(x, y), (h - y, x), (w - x, h - y), (y, w - x)][turns])

    return ((w, h) if turns % 2 == 0 else (h, w)), view


def render_png(path, lines, orientation, px=8, samples=None):
    """samples: target points in paper coordinates, drawn under the dots."""
    from PIL import Image, ImageDraw

    dots, length = printed_dots(lines)
    (w, h), view = _view(length, orientation)
    img = Image.new("RGB", (round(w * px), round(h * px)), PAPER)
    draw = ImageDraw.Draw(img)
    if samples is not None:
        r = 0.18 * px
        for x, y in view(samples) * px:
            draw.ellipse((x - r, y - r, x + r, y + r), fill=TARGET)
    r = DOT_RADIUS * px
    for x, y in view(dots) * px:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=INK)
    img.save(path)


def render_svg(path, lines, orientation):
    dots, length = printed_dots(lines)
    (w, h), view = _view(length, orientation)
    circles = "".join(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{DOT_RADIUS}"/>' for x, y in view(dots))
    Path(path).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.3f} {h:.3f}" '
        f'width="{w * 0.43:.1f}mm" height="{h * 0.43:.1f}mm">'
        f'<rect width="100%" height="100%" fill="{PAPER}"/><g fill="{INK}">{circles}</g></svg>\n'
    )


def listing(fit):
    """One line per printed line: its 20 codes in Op 01-04 groups of 5."""
    out = [
        f"orientation {fit.orientation}, scale {fit.scale:.4f} dp/px, "
        f"offset ({fit.tx:.1f}, {fit.ty:.1f}) dp, {fit.bands} lines of {fit.lines[0][1]} rows, cost {fit.cost:.3f}",
        "",
    ]
    for k, (codes, _) in enumerate(fit.lines, 1):
        groups = [" ".join(f"{c:02o}" for c in codes[i : i + 5]) for i in range(0, len(codes), 5)]
        text = " ".join("·" if c == 0 else NAMES[c] if len(NAMES[c]) == 1 else "□" for c in codes)
        out.append(f"{k:3}  {' | '.join(groups)}   {text}")
    return "\n".join(out) + "\n"
