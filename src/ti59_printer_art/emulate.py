"""Run a .ti59 file in the Calc-U-59 emulator (headless) and get its printout.

Needs a Calc-U-59 checkout: $CALC_U_59, or ~/Development/calc-u/Calc-U-59.
Its tools/agentic/ti59file.py loads and runs the file, tools/headless/ the
unmodified emulator core. ti59file.py doesn't know CARD blocks or
InsertCard: yet, so run() takes them out and feeds the cards itself."""

import contextlib
import io
import os
import re
import sys
import tempfile
from pathlib import Path


def calc_u_59_dir():
    return Path(os.environ.get("CALC_U_59", Path(__file__).resolve().parents[5] / "calc-u" / "Calc-U-59"))


def cards_of(text):
    """(text without its CARD blocks, {name: (bank, {register: value})}).
    Only Bank: and REGISTERS: of a block count."""
    cards = {}

    def take(m):
        bank, regs, section = None, {}, None
        for line in m.group(2).splitlines():
            line = line.split("#")[0].strip()
            if k := re.match(r"([A-Za-z-]+):\s*(.*)", line):
                section = k.group(1).upper()
                if section == "BANK":
                    bank = int(k.group(2))
            elif section == "REGISTERS" and (r := re.match(r"(\d\d)\s*=\s*(\S+)", line)):
                regs[int(r.group(1))] = r.group(2)
        cards[m.group(1).lower()] = bank, regs
        return ""

    return re.sub(r"(?ims)^CARD:\s*(\S+)[^\n]*\n(.*?)^END-CARD[^\n]*\n?", take, text), cards


def card_bank(bank, regs, program_regs, regbytes):
    """The 246 bytes of one card side as the ROM writes it, registers only
    (buildCardBank, Calc-U-59 Shared/CardFile.cpp)."""
    first = 30 * (bank - 1)
    raw = [bytes(16)] * 30
    for n, v in regs.items():
        raw[119 - n - first] = regbytes(v)
    partition = program_regs // 10
    d = bytearray(246)
    d[0], d[1], d[2] = 0x10 | partition, 0x10 | (partition >= 3 * bank), 0x10 | 3 * (bank - 1)
    total = sum(x & 0xF for x in d[:3])
    for r, nib in enumerate(raw):
        d[4 + 8 * r : 12 + 8 * r] = bytes((nib[14 - 2 * k] << 4) | nib[15 - 2 * k] for k in range(8))
        total += sum(nib)
    d[244] = d[245] = total & 0xF
    return bytes(d)


def feed(m, ti59file, bank, limit_s=60):
    """InsertCard: wait for idle, slide the card through, wait for idle."""
    ti59file.settle(m)
    m.card_insert(bank)
    start = m.elapsed()
    while m.card_present() and (m.elapsed() - start) / ti59file.INSTR_PER_SEC < limit_s:
        ti59file.LIB.h_stepn(m.h, 20000)
    m.card_eject()
    ti59file.settle(m)


def run(path):
    """(emulated seconds of the R/S runs, finished, [(20 codes, rows printed)])"""
    root = calc_u_59_dir()
    agentic = root / "tools" / "agentic"
    if not (agentic / "ti59file.py").exists():
        raise SystemExit(f"Calc-U-59 not found at {root}; set CALC_U_59")
    sys.path.insert(0, str(agentic))
    import ti59file

    text, cards = cards_of(Path(path).read_text())
    inserts = iter(re.findall(r"(?im)^InsertCard:\s*(\S+)", text))
    with tempfile.TemporaryDirectory() as tmp:
        plain = Path(tmp) / "plain.ti59"
        plain.write_text(text)
        steps = ti59file.parse(plain)[2] or 480
        with contextlib.redirect_stdout(io.StringIO()):  # the library build talks
            m, keys = ti59file.load(plain)
    seconds, finished = 0.0, True
    for k in keys:
        if k == "InsertCard:":
            bank, regs = cards[next(inserts).lower()]
            feed(m, ti59file, card_bank(bank, regs, steps // 8, ti59file.regbytes))
        elif k == "91":  # R/S: a print run, timed by the display
            t, ok, _ = ti59file.dark_time(m, k)
            seconds += t
            finished = finished and ok
        elif not k.endswith(":"):
            ti59file.press(m, k)
            ti59file.settle(m, 120)
    # rows drawn, as PrinterFont::drawnRows: a row cut off part-way still inks
    return seconds, finished, [(codes, rows + (partial > 0)) for codes, rows, partial, _ in m.printer_code_lines()]


def orientation_of(path):
    m = re.search(r"#\s*printer-art: orientation (\S+)", Path(path).read_text())
    return m.group(1) if m else "upright"


def main():
    import argparse

    from .render import render_png

    p = argparse.ArgumentParser(prog="ti59-printer-art-run", description="Run a .ti59 file headless and draw what it printed.")
    p.add_argument("file", type=Path)
    p.add_argument("-o", "--out", type=Path, help="PNG to write (default: <file>-emulated.png)")
    p.add_argument("--px", type=int, default=8)
    a = p.parse_args()
    seconds, finished, lines = run(a.file)
    out = a.out or a.file.with_name(a.file.stem + "-emulated.png")
    render_png(out, lines, orientation_of(a.file), a.px)
    rows = sorted({r for _, r in lines})
    print(f"{seconds:.1f} s emulated, finished={finished}, {len(lines)} lines, rows per line {rows}; wrote {out}")
