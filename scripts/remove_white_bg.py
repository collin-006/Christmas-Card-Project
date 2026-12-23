#!/usr/bin/env python3
"""Remove a plain white / near-white background from product-cutout images.

Designed for the red wax-seal assets generated on a pure white background:
flood-fills the near-white / low-saturation area connected to the image border
(which also clears the soft grey contact shadow), keeps the coloured subject
and any internal relief, then applies a small feather for clean anti-aliased
edges. Output is a transparent PNG.

Usage:
    python3 scripts/remove_white_bg.py INPUT.jpg [INPUT2.jpg ...] \
        [--outdir assets/img] [--min-channel 150] [--chroma 60]
"""

from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path

from PIL import Image, ImageFilter


def make_alpha(im: Image.Image, min_channel: int, chroma: int) -> Image.Image:
    """Build an alpha mask by flood-filling border-connected near-white pixels."""
    rgb = im.convert("RGB")
    w, h = rgb.size
    px = rgb.load()

    def is_bg(r: int, g: int, b: int) -> bool:
        # near-white / light-grey (background + contact shadow): high brightness
        # and low colourfulness. Saturated red wax never satisfies this.
        return min(r, g, b) >= min_channel and (max(r, g, b) - min(r, g, b)) <= chroma

    visited = bytearray(w * h)
    q: deque[int] = deque()

    # Seed from all border pixels that look like background.
    for x in range(w):
        for y in (0, h - 1):
            i = y * w + x
            if not visited[i] and is_bg(*px[x, y]):
                visited[i] = 1
                q.append(i)
    for y in range(h):
        for x in (0, w - 1):
            i = y * w + x
            if not visited[i] and is_bg(*px[x, y]):
                visited[i] = 1
                q.append(i)

    # 4-connected flood fill.
    while q:
        i = q.popleft()
        x, y = i % w, i // w
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                ni = ny * w + nx
                if not visited[ni] and is_bg(*px[nx, ny]):
                    visited[ni] = 1
                    q.append(ni)

    mask = Image.new("L", (w, h), 255)
    mpx = mask.load()
    for i in range(w * h):
        if visited[i]:
            mpx[i % w, i // w] = 0

    # Feather ~1px so the cutout edge is not jagged.
    mask = mask.filter(ImageFilter.GaussianBlur(0.8))
    return mask


def _is_magenta(r: int, g: int, b: int) -> bool:
    # magenta family: red clearly dominant, green low, blue mid-high.
    # The model renders the key anywhere from (161,7,93) to (214,7,186),
    # so use broad hue-based thresholds rather than distance to one sample.
    return r > 120 and g < 100 and b > 70 and r > g + 70 and b > g + 40


def make_chroma_alpha(im: Image.Image, target=(214, 7, 186), tol=70,
                      global_key: bool = False) -> Image.Image:
    """Remove a magenta chroma-key background by colour distance.

    Default: flood-fills border-connected key pixels, preserving similarly
    coloured details inside the subject. With ``global_key``: removes every
    key-coloured pixel anywhere (needed for hollow frames whose interior is
    enclosed and not border-connected).
    """
    rgb = im.convert("RGB")
    w, h = rgb.size
    px = rgb.load()

    mask = Image.new("L", (w, h), 255)
    mpx = mask.load()

    if global_key:
        for y in range(h):
            for x in range(w):
                if _is_magenta(*px[x, y]):
                    mpx[x, y] = 0
        return mask.filter(ImageFilter.GaussianBlur(0.8))

    visited = bytearray(w * h)
    q: deque[int] = deque()
    for x in range(w):
        for y in (0, h - 1):
            i = y * w + x
            if not visited[i] and _is_magenta(*px[x, y]):
                visited[i] = 1
                q.append(i)
    for y in range(h):
        for x in (0, w - 1):
            i = y * w + x
            if not visited[i] and _is_magenta(*px[x, y]):
                visited[i] = 1
                q.append(i)
    while q:
        i = q.popleft()
        x, y = i % w, i // w
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                ni = ny * w + nx
                if not visited[ni] and _is_magenta(*px[nx, ny]):
                    visited[ni] = 1
                    q.append(ni)

    for i in range(w * h):
        if visited[i]:
            mpx[i % w, i // w] = 0
    return mask.filter(ImageFilter.GaussianBlur(0.8))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("inputs", nargs="+", type=Path, help="input JPG/PNG files")
    ap.add_argument("--outdir", type=Path, default=None, help="output directory")
    ap.add_argument("--min-channel", type=int, default=150)
    ap.add_argument("--chroma", type=int, default=60)
    ap.add_argument("--mode", choices=["white", "magenta"], default="white",
                    help="background removal mode")
    ap.add_argument("--global-key", action="store_true",
                    help="remove key colour everywhere, not just border-connected (for hollow frames)")
    args = ap.parse_args()

    for src in args.inputs:
        im = Image.open(src).convert("RGBA")
        if args.mode == "magenta":
            alpha = make_chroma_alpha(im, global_key=args.global_key)
        else:
            alpha = make_alpha(im, args.min_channel, args.chroma)
        im.putalpha(alpha)
        out = (args.outdir or src.parent) / f"{src.stem}.png"
        if out.resolve() == src.resolve():
            out = (args.outdir or src.parent) / f"{src.stem}-cutout.png"
        im.save(out, "PNG")
        transparent = alpha.histogram()[0]
        print(f"{src.name} -> {out.name} (transparent px: {transparent})")


if __name__ == "__main__":
    main()
