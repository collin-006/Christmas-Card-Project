#!/usr/bin/env python3
"""Pack card illustrations as WebP. Originals stay local in assets/img/season-4/."""
import argparse
import json
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets/img/season-4"
OUT = ROOT / "assets/img/opt"
MANIFEST = OUT / "manifest.json"
INDEX_LIMIT = 700_000
BACKGROUNDS = [
    "bg-landing-01", "bg-landing-02", "bg-landing-03",
    "bg-alt-grand-01", "bg-alt-grand-02", "bg-alt-macro-01", "bg-alt-macro-02",
    "bg-alt-fantasy-01", "bg-alt-fantasy-02",
]
PRINTS = [
    "theme-cover-aurora", "theme-cover-bouquet", "theme-cover-moon",
    "card-cover-pine-full", "theme-cover-stag", "theme-cover-santa",
    "theme-cover-sakura", "theme-cover-lavender", "theme-cover-frost", "theme-cover-noel",
]
CUTOUTS = [
    "card-inside-corner", "santa-sleigh-team", "wax-seal-snowflake", "wax-seal-star",
    "wax-seal-bell",
]
NAMES = BACKGROUNDS + PRINTS + ["envelope-paper-texture"] + CUTOUTS


def pack(name):
    with Image.open(SRC / (name + ".png")) as original:
        alpha = name in CUTOUTS
        if alpha and "A" not in original.getbands():
            raise ValueError(f"Missing transparent background on {name}")
        image = original.convert("RGBA" if alpha else "RGB")
        limit = 2560 if name in BACKGROUNDS else 900
        if alpha and name != "santa-sleigh-team":
            limit = 512
        image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
        image.save(OUT / (name + ".webp"), quality=88 if alpha else 84, method=6)


def inspect(name):
    path = OUT / (name + ".webp")
    with Image.open(path) as image:
        image.load()
        alpha = "A" in image.getbands()
        if alpha != (name in CUTOUTS) or (alpha and image.getchannel("A").getextrema()[0] != 0):
            raise ValueError(f"Unexpected transparency in {path}")
        size = path.stat().st_size
        if size > (500 if alpha else 900) * 1024:
            raise ValueError(f"{path} exceeds budget ({size} bytes)")
        return dict(file=path.name, w=image.width, h=image.height, bytes=size, alpha=alpha)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--only", help="Rebuild only files with this substring")
    args = parser.parse_args()
    if not args.check:
        OUT.mkdir(parents=True, exist_ok=True)
        targets = [n for n in NAMES if not args.only or args.only in n]
        if not targets or any(not (SRC / (n + ".png")).exists() for n in targets):
            parser.error(f"Missing source PNGs or empty selection in {SRC}")
        for name in targets:
            pack(name)
    rows = [inspect(name) for name in NAMES]
    manifest = {"version": 5, "assets": rows}
    if args.check:
        if json.loads(MANIFEST.read_text(encoding="utf-8")) != manifest:
            parser.error("Regenerate manifest.json with the current images")
    else:
        MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    size = (ROOT / "index.html").stat().st_size
    if size > INDEX_LIMIT:
        parser.error(f"index.html exceeds {INDEX_LIMIT} bytes")
    print(f"{len(rows)} illustrations, {sum(row['bytes'] for row in rows) / 1024:.0f} KiB, index.html {size}/{INDEX_LIMIT} B")


if __name__ == "__main__":
    main()
