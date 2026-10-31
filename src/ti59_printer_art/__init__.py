"""Fit a 1-bit line drawing to TI-59 printer-interrupt lines and show the result."""

import argparse
from pathlib import Path

from .codegen import LOAD_CHUNKS, count_chunks, trim, write_ti59
from .fit import ORIENTATIONS, Fitter, load_ink, make_tiles
from .font import COLUMNS
from .render import listing, render_png, render_svg


def main():
    p = argparse.ArgumentParser(prog="ti59-printer-art", description=__doc__)
    p.add_argument("image", type=Path, help="line drawing; darker pixels are ink")
    p.add_argument("-o", "--out", type=Path, help="output prefix (default: <image>-print)")
    p.add_argument("--orient", choices=["auto", "all", *ORIENTATIONS], default="auto",
                   help="auto: best orientation; all: write each one")
    p.add_argument("--rows", type=int, default=2, choices=range(1, 8), help="dot rows per line (2 = interrupt right after Op 05)")
    p.add_argument("--columns", type=int, default=COLUMNS, help="characters per line to use")
    p.add_argument("--alpha", type=float, default=1.0, help="weight of missed ink against stray dots")
    p.add_argument("--cap", type=float, default=2.5, help="distance (dp) beyond which a miss costs no more")
    p.add_argument("--scales", type=float, nargs=3, default=(0.8, 1.0, 6), metavar=("LO", "HI", "N"),
                   help="scales tried, as fractions of the full width")
    p.add_argument("--max-chunks", type=int, nargs="?", const=LOAD_CHUNKS, metavar="N",
                   help=f"shrink the picture until the program needs at most N chunks "
                        f"(without N: {LOAD_CHUNKS}, all in the load, no extra cards)")
    p.add_argument("--invert", action="store_true", help="lighter pixels are ink")
    p.add_argument("--threshold", type=float, metavar="GREY",
                   help="grey level (0-255) that separates ink from background (default: halfway between the darkest and lightest pixel)")
    p.add_argument("--overlay", action="store_true", help="draw the target under the dots in the PNG")
    p.add_argument("--px", type=int, default=8, help="PNG pixels per dot pitch")
    p.add_argument("--ti59", action="store_true", help="also write a .ti59 program that prints it (2 rows only)")
    p.add_argument("--emulate", action="store_true", help="run that program in Calc-U-59 and compare (implies --ti59)")
    a = p.parse_args()
    if (a.ti59 or a.emulate) and a.rows != 2:
        p.error("--ti59 needs --rows 2: the program interrupts right after Op 05")

    fitter = Fitter(load_ink(a.image, a.invert, a.threshold), make_tiles(a.rows), a.columns, a.alpha, a.cap, a.scales)
    names = list(ORIENTATIONS) if a.orient in ("auto", "all") else [a.orient]
    fits = []
    for name in names:
        if a.max_chunks is None:
            fit = fitter.fit(name)
        else:
            try:
                fit = fitter.fit_within(name, lambda f: chunks_of(f) <= a.max_chunks)
            except ValueError as e:
                raise SystemExit(f"{e} (all need more than {a.max_chunks} chunks)")
        print(f"{name:8} cost {fit.cost:.3f}  scale {fit.scale:.4f}  {fit.bands} lines  "
              f"{chunks_of(fit)} chunks")
        fits.append(fit)

    prefix = a.out or a.image.with_name(a.image.stem + "-print")
    chosen = fits if a.orient == "all" else [min(fits, key=lambda f: f.cost)]
    for fit in chosen:
        stem = f"{prefix}-{fit.orientation}" if a.orient == "all" else str(prefix)
        render_png(stem + ".png", fit.lines, fit.orientation, a.px, fit.samples if a.overlay else None)
        render_svg(stem + ".svg", fit.lines, fit.orientation)
        Path(stem + ".txt").write_text(listing(fit))
        print(f"wrote {stem}.png/.svg/.txt ({fit.orientation})")
        if a.ti59 or a.emulate:
            n, parts = write_ti59(stem + ".ti59", fit.lines, fit.orientation, Path(stem).name + ".ti59")
            print(f"wrote {stem}.ti59 ({n} chunks" + (f", {parts} parts: {parts - 1} more cards)" if parts > 1 else ")"))
        if a.emulate:
            compare(stem, fit.lines, fit.orientation, a.px)


def chunks_of(fit):
    return count_chunks([codes for codes, _ in fit.lines])


def compare(stem, expected, orientation, px):
    from .emulate import run

    seconds, finished, printed = run(stem + ".ti59")
    render_png(stem + "-emulated.png", printed, orientation, px)
    rows = expected[0][1]
    want = [(list(c), rows) for c in trim([c for c, _ in expected])]
    same = printed == want
    print(f"emulator: {seconds:.1f} s, finished={finished}, {len(printed)} lines, "
          f"{'identical to the fit' if same else 'DIFFERS from the fit'}; wrote {stem}-emulated.png")
    if not same:
        for k, (got, exp) in enumerate(zip(printed, want), 1):
            if got != exp:
                print(f"  first difference at line {k}: got {got}, expected {exp}")
                break
        if len(printed) != len(want):
            print(f"  {len(printed)} lines printed, {len(want)} expected")
