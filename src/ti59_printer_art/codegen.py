"""Write a fit as a .ti59 file that prints it with the printer interrupt.

The interrupt sits at step 008 and is made with the fast-mode hack, as in
Calc-U-59 `examples/printer-interrupt.ti59`. The program is listed as it
stands before the Ins; the Ins moves every step from 016 on up by one, so
all addresses below are the ones after it.

Data: every print-buffer chunk (5 characters) that isn't blank takes one
register. Its integer part is the address of a routine, its low ten digits
are the codes, like the month records of calendar-09-dispatch. The routine
moves the value into its chunk with HIR 05-08 and either reads the next
chunk or prints the line.

  R00  1.000000000048, the hack constant (RCL 00 before the hack)
  R01  pointer to the chunk being read
  R02  the chunk, for GTO Ind
  R03- the chunks, line after line, then the address that ends the part

A picture with more chunks than the registers hold prints in parts. The
load holds the first part in R03-R98; each further part comes on a card of
its own, banks 3 and 4 (R00-R59), its chunks in R03-R58. A part ends at
`next`, which stops with 3 in the display: the user reads both sides of the
next card, CLR in between, and presses R/S. That reruns `start`, which
points R01 at R03 again. The last part ends at `stop`.
"""

from pathlib import Path

from .font import COLUMNS

MAGIC = "1.000000000048"
FIRST = 3  # first chunk register
START = 17  # GTO 017 R/S
ROUTINES = 100  # routine addresses need three digits
LOAD_REGS, CARD_REGS = 100, 60  # registers of the load, of a card (banks 3 and 4)
# Chunks of one part; one register after them holds the part's end address.
LOAD_CHUNKS = LOAD_REGS - FIRST - 1  # in the load: 96
CARD_CHUNKS = CARD_REGS - FIRST - 1  # on a card: 56

# Steps 000-015, as in printer-interrupt.ti59.
HEAD = [
    (92, "INV SBR   # the interrupt continues here: return to 009"),
    (0, "0"),
    (0, "0"),
    (76, "Lbl"),
    (11, "A         # A: print the line, interrupted"),
    (0, "0         # display must be 0"),
    (69, "Op"),
    (5, "05        # start printing the line …"),
    (23, "lnx       # … becomes 1F: the interrupt"),
    (53, "(         # becomes 92 RTN"),
    (0, "0"),
    (0, "0"),
    (86, "St flg    # hack trigger (overwritten by the Ins)"),
    (0, "0         # swallowed by the hack"),
    (0, "0         # makes X displayable before the R/S"),
    (91, "R/S       # stops the hack's run (moves to 016)"),
]

# Played after the load: make 1F at 008, then run. One key per line, as
# Calc-U-59 tools/agentic/ti59file.py reads only the first key of a line.
KEYSTROKES = """\
43          # RCL
92          # 0
92          # 0      X = 1.000000000048
61          # GTO
92          # 0
82          # 1
83          # 2      → step 012
41          # SST    St flg executes, operand pending
92          # 0      first operand digit
42          # STO    ends it: Prg Src 8, run stops at 007
31          # LRN    008, buffer loaded from ROM row 17
21 41       # Ins    008 := 1F, 009 := RTN
31          # LRN
25          # CLR
81          # RST    Prg Src 0
61          # GTO
92          # 0
82          # 1
62          # 7      → step 017
ZeroElapseTime:
FullSpeed:
91          # R/S    print the picture
"""


def chunks(lines):
    """Per line, its non-blank chunks as (chunk index 0-3, 10-digit code string).
    A blank line keeps one blank chunk, so it still feeds its rows."""
    out = []
    for codes in lines:
        groups = [codes[i : i + 5] for i in range(0, COLUMNS, 5)]
        used = [(g, "".join(f"{c:02o}" for c in grp)) for g, grp in enumerate(groups) if any(grp)]
        out.append(used or [(0, "0" * 10)])
    return out


def trim(lines):
    """Drop blank lines at the start and the end; the program doesn't print them."""
    while len(lines) > 1 and not any(lines[0]):
        lines = lines[1:]
    while len(lines) > 1 and not any(lines[-1]):
        lines = lines[:-1]
    return lines


def count_chunks(lines):
    """Chunks (registers) the program needs for these lines of printer codes."""
    return sum(len(c) for c in chunks(trim(lines)))


def assemble(items, origin):
    """items: keycodes, (keycode, comment), ('L', name) for a label,
    ('A', name) for its absolute address (2 steps) or ('ORG', address).
    Returns ({address: (keycode, comment)}, labels)."""

    def kind(it):
        return it[0] if isinstance(it, tuple) and isinstance(it[0], str) else None

    labels, addr = {}, origin
    for it in items:
        if kind(it) == "L":
            labels[it[1]] = addr
        elif kind(it) == "ORG":
            addr = it[1]
        else:
            addr += 2 if kind(it) == "A" else 1
    steps, addr = {}, origin
    for it in items:
        if kind(it) == "L":
            continue
        if kind(it) == "ORG":
            addr = it[1]
        elif kind(it) == "A":
            a = labels[it[1]]
            steps[addr], steps[addr + 1] = (a // 100, f"{a // 100:02}  # → {it[1]} ({a:03})"), (a % 100, f"{a % 100:02}")
            addr += 2
        else:
            steps[addr] = it if isinstance(it, tuple) else (it, f"{it:02}")
            addr += 1
    return steps, labels


def program():
    body = [
        ("L", "start"),
        (69, "Op"), (0, "00        # clear the print buffer"),
        (2, f"{FIRST - 1}"), (42, "STO"), (1, "01        # pointer before the first chunk"),
        ("L", "loop"),
        (69, "Op"), (21, "21        # next chunk"),
        (73, "RC*"), (1, "01"),
        (42, "STO"), (2, "02"),
        (83, "GO*"), (2, "02        # to its routine"),
        ("L", "line"),
        (71, "SBR"), (11, "A         # print the line"),
        (69, "Op"), (0, "00        # clear the print buffer"),
        (61, "GTO"), ("A", "loop"),
        ("ORG", ROUTINES),
    ]
    for last in (False, True):
        for g in range(4):
            body += [
                ("L", f"{'last' if last else 'more'}{g + 1}"),
                (82, "HIR"), (5 + g, f"{5 + g:02}        # into chunk {g + 1}{', last of the line' if last else ''}"),
                (61, "GTO"), ("A", "line" if last else "loop"),
            ]
    body += [
        ("L", "stop"), (91, "R/S       # end of the picture"),
        ("L", "next"), (3, "3         # end of a part: read banks 3 and 4 of the next card"),
        (91, "R/S"),
        (61, "GTO"), ("A", "start"),
    ]
    return assemble(body, START)


def parts(per_line):
    """Whole lines per part: the first fills the load's registers, each
    further one a card's. One register after the chunks ends the part."""
    out, room = [[]], LOAD_CHUNKS
    for line in per_line:
        if len(line) > room:
            out.append([])
            room = CARD_CHUNKS
        out[-1].append(line)
        room -= len(line)
    return out


def part_registers(part, first_line, end, labels):
    """[(register, value, comment)] of one part's chunks and its end address."""
    regs, r = [], FIRST
    for k, line in enumerate(part, first_line):
        for j, (g, digits) in enumerate(line):
            routine = labels[f"{'last' if j == len(line) - 1 else 'more'}{g + 1}"]
            regs.append((r, f"{routine}.{digits}", f"line {k}" if j == 0 else ""))
            r += 1
    regs.append((r, str(labels[end]), "end" if end == "stop" else "next card"))
    return regs


def register_lines(regs):
    return [f"{r:02} = {v}" + (f"   # {c}" if c else "") for r, v, c in regs]


def card_name(part, bank):
    return f"mem:Part{part}-Bank{bank}"


def write_ti59(path, lines, orientation, title):
    """lines: per printed line (its 20 printer codes, rows). Returns (chunks, parts)."""
    if any(rows != 2 for _, rows in lines):
        raise ValueError("the program prints 2 rows per line: it interrupts right after Op 05")
    lines = trim([codes for codes, _ in lines])
    steps, labels = program()
    per_line = chunks(lines)
    n = sum(len(c) for c in per_line)
    split = parts(per_line)
    regs, first_line = [], 1
    for p, part in enumerate(split):
        regs.append(part_registers(part, first_line, "stop" if p == len(split) - 1 else "next", labels))
        first_line += len(part)

    summary = [f"# {len(lines)} lines, {n} chunks."]
    for p, part in enumerate(regs, 1):
        where = "the load" if p == 1 else "a card, banks 3 and 4"
        summary.append(f"# Part {p}: {len(part) - 1} chunks in R{FIRST:02}-R{part[-2][0]:02}, "
                       f"end address in R{part[-1][0]:02} ({where}).")
    summary += [
        "#",
        "# On a real TI-59, before the hack below:",
        "#",
        "#   - 10 2nd Op 17                   partition 159.99, before keying in",
        "#   - key in the program and the registers (part 1)",
        "#   - save it to cards: 1, 2, 3, 4 2nd Write",
        "#                                    two cards, both sides each: banks 1-4",
    ]
    if len(split) > 1:
        summary += [
            "#   - each additional part below: key in its registers, then 3, 4 2nd Write",
            "#                                    one card, both sides: banks 3 and 4",
            "#   - read part 1's registers back:  the 2nd card, banks 3 and 4",
        ]
    by_hand = [
        "#",
        "# In the preset, everything runs automatically. By hand you need to:",
        "#",
        "#   RCL 00  GTO 012  SST  0  STO     fast-mode hack: Prg Src := 8",
        "#   LRN  2nd Ins  LRN                step 008 becomes 1F, 009 RTN",
        "#   CLR  RST",
        f"#   GTO {START:03}  R/S                      print {'part 1' if len(split) > 1 else 'the picture'}",
    ]
    if len(split) > 1:
        by_hand += [
            "#",
            "# Each part but the last stops with 3 in the display. Read the next",
            "# card's bank 3 side, CLR, its bank 4 side, then R/S prints that part.",
        ]

    out = [
        f"# {title}",
        "#",
        "# Written by ti59-printer-art. A picture printed with the printer",
        "# interrupt, 2 dot rows per line (Calc-U-59 rom/printerinterrupt.md).",
        f"# printer-art: orientation {orientation}",
        *summary,
        *by_hand,
        "",
        "MODEL: TI-59",
        "PRINTER: on",
        "PARTITION: 159.99",
        "",
        "PROGRAM:",
    ]
    out += [f"{a:03}  {kc:02}  {text}" for a, (kc, text) in enumerate(HEAD)]
    out.append("# From here on, each step moves up one during the Ins: 016 runs as 017.")
    for a in sorted(steps):
        kc, text = steps[a]
        out.append(f"{a - 1:03}  {kc:02}  {text}")
    out += ["", "REGISTERS:", f"00 = {MAGIC}   # RCL 00 before the hack", *register_lines(regs[0])]
    out += ["", "KEYSTROKES:", KEYSTROKES.rstrip("\n")]
    for p in range(2, len(split) + 1):
        out += [
            f"# Part {p}: 3 in the display, read the next card",
            f"InsertCard: {card_name(p, 3)}",
            "25          # CLR",
            f"InsertCard: {card_name(p, 4)}",
            f"91          # R/S    print part {p}",
        ]
    out.append("ReportElapseTime:   # the print, card reads included")
    for p, part in enumerate(regs[1:], 2):
        for bank in (3, 4):
            lo = 120 - 30 * bank  # bank 3: R30-R59, bank 4: R00-R29
            out += [
                "",
                f"CARD: {card_name(p, bank)}",
                f"Bank: {bank}",
                "REGISTERS:",
                *register_lines([g for g in part if lo <= g[0] < lo + 30]),
                "CUECARD:",
                "Template: MagnetCard",
                f"Title: {title} part {p}",
                "Banks: 3, 4",
                "END-CARD",
            ]
    Path(path).write_text("\n".join(out) + "\n")
    return n, len(split)
