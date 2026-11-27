# ti59-printer-art

The TI-59's PC-100 printer can only print characters from its built-in font.
A trick, the printer interrupt, stops it after the first dot rows of each line.
Many such cut-off lines in a row form a picture made of dots.

This tool takes a line drawing (PNG, JPEG, …), finds the best picture the
TI-59 can print this way, and shows how the paper would look. It can also
write a TI-59 program that prints the picture, and check it in the
[Calc-U-59](https://github.com/tinue/Calc-U-59) emulator.

| The drawing | What the TI-59 prints |
|---|---|
| <img src="examples/sailboat.png" width="300" alt="Line drawing of a sailboat"> | <img src="docs/sailboat-printed.png" width="300" alt="The sailboat as printed dots"> |

The printout comes from
`uv run ti59-printer-art examples/sailboat.png --max-chunks`. It is printed
sideways, 2 dot rows per line, and its program fits in the calculator
without any extra cards.

## Quick start

You need [uv](https://docs.astral.sh/uv/). It installs Python (3.12 or newer works) and the
dependencies on first run.

    git clone https://github.com/tinue/TI-59-Printer-Art.git
    cd ti59-printer-art
    uv run examples/make_samples.py                                # redraw the examples
    uv run ti59-printer-art examples/sailboat.png --max-chunks --ti59

Open `examples/sailboat-print.png` to see the printout, and
`examples/sailboat-print.ti59` in Calc-U-59 to print it.

## User guide

1. **Draw the picture.** Use thin dark lines on a light background. Any image
   format Pillow reads works. For white lines on black, add `--invert`.
2. **Fit it.** `uv run ti59-printer-art drawing.png`. The tool tries all four
   orientations and picks the best one. Use `--orient all` to get one result
   per orientation, and `--overlay` to see the drawing over the dots.
3. **Look at the result.** `drawing-print.png` and `.svg` show the paper;
   `drawing-print.txt` lists the printer codes of each line.
4. **Make a TI-59 program.** Add `--ti59` to write `drawing-print.ti59`. Open it in
   Calc-U-59, or key it into a real TI-59 with a PC-100 (see
   [The TI-59 program](#the-ti-59-program)).
   A large picture needs extra magnetic cards. Add `--max-chunks` to shrink the
   picture until its program fits in the calculator alone (96 chunks), or
   `--max-chunks N` for any other limit.
5. **Check it.** Add `--emulate` to run the program in Calc-U-59 and compare
   its printout with the fit (see
   [Checking in the emulator](#checking-in-the-emulator)).

`uv run ti59-printer-art --help` lists all options.

## Background

The printer interrupt is keycode 1F; Calc-U-59 explains it in
`rom/printerinterrupt.md`.

The interrupt stops the PC-100 after the first rows of a line, and the next
line follows directly below with no gap. Each line is 20 cells. A cell can hold
only the first rows of one of the 64 printer characters: with 2 rows there
are just 34 different tiles. The gaps between characters never get a dot.

The tool tries four ways to read the strip: upright, turned 90° clockwise
(`cw`), counter-clockwise (`ccw`) and upside down (`180`). Each one gives a
different tile set.

With `--ti59` it also writes a TI-59 program that prints the picture, and
`--emulate` runs that program in the Calc-U-59 emulator and compares the
result with the fit.

## Use

    uv run ti59-printer-art drawing.png [--orient auto|all|upright|cw|ccw|180] [--overlay]

This writes `drawing-print.png`, `.svg` and `.txt`. The `.txt` file lists the
printer codes of each line in Op 01–04 groups of 5.

Other options: `--rows` (dot rows per line; 2 is the interrupt right after Op 05),
`--columns`, `--ti59`, `--emulate`, `--max-chunks [N]` (shrink until the program needs at most N chunks; default 96), `--alpha` (missed ink against stray dots), `--cap`, `--scales LO HI N`
(fractions of the full width to try), `--invert`, `--threshold` (grey level separating ink from background;
default halfway between the darkest and lightest pixel). `uv run examples/make_samples.py`
draws the example pictures (a house and a sailboat).

## How it fits

All fitting runs in paper coordinates, in dot pitches. Each orientation turns
the input before the fit.

1. Every placement is tried: scale × horizontal offset over one character step
   × vertical offset over one line, in steps of 0.5 dp.
2. For each placement, a fast cost compares each ink sample only with the
   dots of its own cell. This makes the cells independent, so each one simply
   takes its best tile.
3. The best 3 placements per orientation are then refined with the full cost.
   Each cell in turn takes the tile that is best given its neighbours, until
   nothing changes.
4. With `--max-chunks`, if the best fit needs too many chunks, the tool
   searches by bisection for the largest scale whose fit stays within the
   limit, and keeps that fit.

The cost has two parts, each a squared distance capped at `--cap`:
- every printed dot: its distance to the nearest ink;
- every 0.5 dp of line: its distance to the nearest printed dot.

The total is divided by the length of the line.

`font.py` is a copy of the Calc-U-59 font table and paper geometry
(`Shared/PrinterFont.hpp`).

## The TI-59 program

`--ti59` writes `<prefix>.ti59` (TI-59, printer, partition 159.99). The
interrupt sits at step 008 and is made with the fast-mode hack of Calc-U-59
`examples/printer-interrupt.ti59`:

    RCL 00  GTO 012  SST  0  STO  LRN  2nd Ins  LRN  CLR  RST  GTO 017  R/S

R00 holds the hack constant 1.000000000048. Every chunk of 5 characters that
isn't blank takes one register from R03 on. Its integer part is the address
of a routine and its low ten digits are the codes, the scheme of
calendar-09-dispatch. The routine puts the chunk into the print buffer with
HIR 05–08 and then either reads the next chunk or prints the line
(`0 Op 05 1F`). The value after the last chunk is the address of the
closing R/S. That leaves room for 96 chunks.

A larger picture prints in parts. The load holds part 1; each further part
is one more card, banks 3 and 4 (R00–R59, 56 chunks in R03–R58), written as
`CARD:` blocks in the file. A part never splits a line. Its last value is
the address of `3 R/S GTO start`: the calculator stops with 3 in the
display, the user reads the card's bank 3 side, presses CLR, reads the
bank 4 side and presses R/S, and `start` reads the chunks from R03 again.
The KEYSTROKES do the same with `InsertCard:`, so the file still runs on
load. On a real TI-59, each part's registers are keyed in and written with
`3 2nd Write` and `4 2nd Write`.

The file's KEYSTROKES make the 1F and start the run on load, at full speed. The program
listing shows memory before the Ins, as in printer-interrupt.ti59.

## Checking in the emulator

    uv run ti59-printer-art drawing.png --emulate
    uv run ti59-printer-art-run any.ti59          # draw what a file prints

Both need a Calc-U-59 checkout, either in `$CALC_U_59` or in `~/Development/calc-u/Calc-U-59`.
They run the file headless with its `tools/agentic/ti59file.py` and draw the
printer's code lines with the number of rows each one printed. That script
doesn't read `CARD:` blocks or `InsertCard:` yet, so `emulate.py` builds the
card banks (as `buildCardBank` does) and slides them through itself.
`--emulate` reports whether the printout is identical to the fit.

## License

GPL-3.0-or-later, see [LICENSE](LICENSE). `font.py` is taken from
[Calc-U-59](https://github.com/tinue/Calc-U-59), which is under the same
license.
