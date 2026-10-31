"""Fit a 1-bit line drawing to printer-interrupt lines.

All fitting happens in paper coordinates (dot-pitch units, x across the
paper, y down the strip). An orientation is a rotation of the input image
before the fit: the printed strip is turned back the other way to view it.

A printed line cut off after `rows` dot rows is a band of 20 cells, each one
of the distinct `rows`-row prefixes of the font (a "tile"). Bands stack with
no gap, so dot row r of band k lies at y = k * rows + r.

Cost, in squared dp, capped at `cap`²:
  stray  - every printed dot: its distance to the nearest ink;
  missed - every ink sample (one per SAMPLE dp of line): its distance to the
           nearest printed dot, weighted by alpha * SAMPLE.
The total is divided by the ink length, so placements at different scales
compare.
"""

import heapq
from dataclasses import dataclass, field

import numpy as np
from scipy.ndimage import distance_transform_edt, map_coordinates
from scipy.spatial import cKDTree

from .font import CHAR_STEP, COLUMNS, FONT, line_width

SAMPLE = 0.5  # spacing of ink samples and of the offset search, dp

# Orientation name -> number of 90° counter-clockwise turns of the input.
# The name says how the printed strip is turned to view the picture.
ORIENTATIONS = {"upright": 0, "cw": 1, "180": 2, "ccw": 3}


@dataclass
class Tiles:
    rows: int
    masks: np.ndarray  # tiles × (rows * 5) bool, bit = r * 5 + column
    codes: list  # per tile: a printer code that prints it

    @property
    def bits(self):
        return self.rows * 5


def make_tiles(rows=2):
    groups = {}
    for code, glyph in enumerate(FONT):
        groups.setdefault(glyph[:rows], []).append(code)
    keys = sorted(groups, key=lambda k: (any(k), k))  # blank tile first
    masks = np.array([[(k[r] >> (4 - b)) & 1 for r in range(rows) for b in range(5)] for k in keys], dtype=bool)
    return Tiles(rows, masks, [groups[k][0] for k in keys])


@dataclass
class Target:
    """The input's ink in one orientation, cropped to its bounding box."""

    ink: np.ndarray  # bool image
    points: np.ndarray  # ink pixel centres (x, y)
    edt: np.ndarray  # distance (pixels) to the nearest ink, padded by `pad`
    pad: int


def load_ink(path, invert=False, threshold=None):
    """Ink is darker (lighter, with `invert`) than `threshold`; by default
    the cut lies halfway between the image's darkest and lightest grey, so
    coloured lines on a plain background count too."""
    from PIL import Image

    img = np.asarray(Image.open(path).convert("L"))
    if threshold is None:
        lo, hi = int(img.min()), int(img.max())
        if lo == hi:
            raise ValueError(f"{path}: no ink found (the image is a single grey)")
        threshold = (lo + hi + 1) / 2
    ink = img >= threshold if invert else img < threshold
    if not ink.any():
        raise ValueError(f"{path}: no ink found")
    return ink


@dataclass
class Fit:
    orientation: str
    scale: float  # dp per input pixel
    tx: float  # paper position of the cropped image's top-left pixel
    ty: float
    choice: np.ndarray  # bands × columns tile indices
    cost: float
    samples: np.ndarray = field(repr=False)  # ink samples in paper coordinates
    lines: list = field(repr=False)  # per band: (COLUMNS printer codes, rows)

    @property
    def bands(self):
        return self.choice.shape[0]


class Fitter:
    def __init__(self, ink, tiles, columns=COLUMNS, alpha=1.0, cap=2.5, scales=(0.8, 1.0, 6)):
        self.tiles = tiles
        self.columns = columns
        self.alpha = alpha
        self.cap = cap
        self.cap2 = cap * cap
        self.scale_range = scales
        self.ink = ink
        self.span = line_width(columns)
        r, b = np.divmod(np.arange(tiles.bits), 5)
        self.bit_x = b.astype(float)
        self.bit_y = r.astype(float)

    # --- geometry -------------------------------------------------------

    def dots(self, bands):
        """Paper coordinates of every possible dot: bands × columns × bits."""
        k = np.arange(bands)[:, None, None]
        c = np.arange(self.columns)[None, :, None]
        return np.broadcast_arrays(c * CHAR_STEP + self.bit_x, k * self.tiles.rows + self.bit_y)

    def samples(self, target, scale):
        q = np.unique(np.round(target.points * scale / SAMPLE).astype(int), axis=0)
        return q * SAMPLE

    def stray(self, target, scale, tx, ty, bands):
        """Per cell and tile: the stray cost of its dots."""
        x, y = self.dots(bands)
        coords = [(y - ty) / scale + target.pad, (x - tx) / scale + target.pad]
        d = map_coordinates(target.edt, coords, order=1, mode="constant", cval=1e6) * scale
        g = np.minimum(d, self.cap) ** 2
        return g.reshape(-1, self.tiles.bits).astype(float) @ self.tiles.masks.T

    # --- search -----------------------------------------------------------

    def coarse(self, target, scale, tx, ty, base):
        """Cost with each ink sample matched only to its home cell, which
        makes the cells independent. Returns (cost, choice)."""
        rows, w = self.tiles.rows, self.alpha * SAMPLE
        q = base + (tx, ty)
        bands = int((ty + scale * (target.ink.shape[0] - 1)) // rows) + 1
        stray = self.stray(target, scale, tx, ty, bands)

        k = np.clip(np.round(q[:, 1]), 0, bands * rows - 1).astype(int) // rows
        c = np.clip(np.round((q[:, 0] - 2) / CHAR_STEP), 0, self.columns - 1).astype(int)
        dx = q[:, :1] - (c[:, None] * CHAR_STEP + self.bit_x)
        dy = q[:, 1:] - (k[:, None] * rows + self.bit_y)
        d2 = np.minimum(dx * dx + dy * dy, self.cap2)
        per_tile = np.where(self.tiles.masks[None], d2[:, None, :], self.cap2).min(-1)

        missed = np.zeros_like(stray)
        cell = k * self.columns + c
        order = np.argsort(cell, kind="stable")
        cs = cell[order]
        starts = np.flatnonzero(np.r_[True, cs[1:] != cs[:-1]])
        missed[cs[starts]] = np.add.reduceat(per_tile[order], starts, axis=0)

        total = stray + w * missed
        cost = total.min(1).sum() / (len(q) * SAMPLE)
        return cost, total.argmin(1).reshape(bands, self.columns)

    def placements(self, target, scales):
        w = target.ink.shape[1]
        lo, hi, n = scales
        for scale in self.max_scale(target.ink) * np.linspace(lo, hi, int(n)):
            base = self.samples(target, scale)
            slack = self.span - scale * (w - 1)
            for tx in np.arange(0, min(slack, CHAR_STEP) + 1e-9, SAMPLE):
                for ty in np.arange(0, self.tiles.rows, SAMPLE):
                    yield scale, tx, ty, base

    def max_scale(self, ink):
        """dp per pixel that makes the ink exactly as wide as the line."""
        return self.span / max(ink.shape[1] - 1, 1)

    def target(self, orientation, lo):
        """The ink turned for `orientation` and cropped, its distance map
        padded for scales down to `lo` times the full width."""
        ink = np.rot90(self.ink, ORIENTATIONS[orientation])
        ys, xs = np.nonzero(ink)
        ink = ink[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
        ys, xs = np.nonzero(ink)
        pad = int(np.ceil(self.cap / (self.max_scale(ink) * lo))) + 2
        edt = distance_transform_edt(~np.pad(ink, pad))
        return Target(ink, np.column_stack([xs, ys]).astype(float), edt, pad)

    def fit(self, orientation, keep=3, scales=None):
        """Best fit over `scales` (LO, HI, N), default the Fitter's range."""
        scales = scales or self.scale_range
        target = self.target(orientation, scales[0])
        found = ((*self.coarse(target, *p), *p) for p in self.placements(target, scales))
        best = heapq.nsmallest(keep, found, key=lambda f: f[0])
        return min((self.refine(target, orientation, *p, choice) for _, choice, *p in best), key=lambda f: f.cost)

    def fit_within(self, orientation, fits, steps=8, floor=0.1):
        """The best fit, or if `fits(fit)` is false for it, the largest
        scale (found by bisection) whose fit passes."""
        fit = self.fit(orientation)
        if fits(fit):
            return fit
        lo, hi, best = floor, self.scale_range[1], None
        for _ in range(steps):
            mid = (lo + hi) / 2
            trial = self.fit(orientation, scales=(mid, mid, 1))
            if fits(trial):
                lo, best = mid, trial
            else:
                hi = mid
        if best is None:
            best = self.fit(orientation, scales=(floor, floor, 1))
            if not fits(best):
                raise ValueError(f"{orientation}: no fit passes, even at {floor:.0%} of the width")
        return best

    # --- refinement -------------------------------------------------------

    def refine(self, target, orientation, scale, tx, ty, base, choice, passes=8):
        """Iterated conditional modes with the full cost: each cell in turn
        takes the tile that is best given its neighbours' current tiles."""
        nb, masks, w = self.tiles.bits, self.tiles.masks, self.alpha * SAMPLE
        q, bands = base + (tx, ty), choice.shape[0]
        stray = self.stray(target, scale, tx, ty, bands)
        x, y = self.dots(bands)
        dots = np.column_stack([x.ravel(), y.ravel()])
        pairs = cKDTree(q).sparse_distance_matrix(cKDTree(dots), self.cap, output_type="ndarray")
        si, dj, d2 = pairs["i"], pairs["j"], pairs["v"] ** 2

        by_sample = np.argsort(si, kind="stable")
        si, dj, d2 = si[by_sample], dj[by_sample], d2[by_sample]
        start = np.searchsorted(si, np.arange(len(q) + 1))
        cells = []
        dot_cell = dj // nb
        for cell in range(bands * self.columns):
            affected = np.unique(si[dot_cell == cell])
            if len(affected) == 0:
                cells.append(None)
                continue
            sel = np.concatenate([np.arange(start[s], start[s + 1]) for s in affected])
            loc = np.repeat(np.arange(len(affected)), start[affected + 1] - start[affected])
            cells.append((len(affected), sel, loc, dot_cell[sel] == cell))

        flat = choice.ravel().copy()
        for _ in range(passes):
            changed = False
            for cell, info in enumerate(cells):
                if info is None:
                    new = int(stray[cell].argmin())
                else:
                    n, sel, loc, inside = info
                    pj, pd = dj[sel], d2[sel]
                    on = masks[flat[pj // nb], pj % nb] & ~inside
                    other = np.full(n, self.cap2)
                    np.minimum.at(other, loc[on], pd[on])
                    mine = np.full((n, nb), self.cap2)
                    mine[loc[inside], pj[inside] % nb] = pd[inside]
                    per_tile = np.where(masks[None], mine[:, None, :], self.cap2).min(-1)
                    cost = stray[cell] + w * np.minimum(per_tile, other[:, None]).sum(0)
                    new = int(cost.argmin())
                    if cost[new] >= cost[flat[cell]]:
                        new = flat[cell]
                if new != flat[cell]:
                    flat[cell] = new
                    changed = True
            if not changed:
                break

        # Full cost of the final choice.
        on = masks[flat[dj // nb], dj % nb]
        nearest = np.full(len(q), self.cap2)
        np.minimum.at(nearest, si[on], d2[on])
        cost = (stray[np.arange(len(flat)), flat].sum() + w * nearest.sum()) / (len(q) * SAMPLE)
        choice = flat.reshape(bands, self.columns)
        pad = [0] * (COLUMNS - self.columns)
        lines = [([self.tiles.codes[t] for t in band] + pad, self.tiles.rows) for band in choice]
        return Fit(orientation, scale, tx, ty, choice, cost, q, lines)
