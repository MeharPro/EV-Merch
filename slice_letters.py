#!/usr/bin/env python3
"""Slice letter atlas PNGs into individual letter images.

Designed for the provided files like "ABCDEFGHI.png" and
"JKLMNOPQRSTUVWXYZ.png" that contain multiple letters on a transparent
background. The script detects vertical separator columns that are fully
transparent and splits on them, trimming extra transparent padding around
each glyph.

Usage:
  python slice_letters.py --atlas ABCDEFGHI.png --letters ABCDEFGHI --out letters
  python slice_letters.py --atlas JKLMNOPQRSTUVWXYZ.png --letters JKLMNOPQRSTUVWXYZ --out letters

If you pass multiple --atlas/--letters pairs they are processed in order.

After running, you will have letters/A.png, letters/B.png, ... etc.

Detection heuristic:
  - Finds columns whose all pixels have alpha == 0; treats runs of such
    columns as separators between glyphs.
  - For each slice, trims fully-transparent rows/columns.

Adjustments:
  If letters are touching (no transparent spacer), automatic splitting
  will fail; in that case manually crop or insert transparent guides.
"""
from __future__ import annotations
from pathlib import Path
from typing import List, Tuple
from PIL import Image
import argparse


def find_slices(im: Image.Image) -> List[tuple[int,int]]:
    im = im.convert("RGBA")
    w, h = im.size
    alpha = im.split()[3]
    def col_is_clear(x: int) -> bool:
        # Use getdata for speed minimal; direct pixel is fine for modest sizes
        for y in range(h):
            if alpha.getpixel((x, y)) != 0:
                return False
        return True
    # Identify clear columns
    clear = [col_is_clear(x) for x in range(w)]
    slices: List[tuple[int,int]] = []
    x = 0
    while x < w:
        # skip clears
        while x < w and clear[x]:
            x += 1
        if x >= w:
            break
        start = x
        while x < w and not clear[x]:
            x += 1
        end = x  # non-inclusive
        slices.append((start, end))
    return slices


def trim(im: Image.Image) -> Image.Image:
    bbox = im.getbbox()  # uses non-zero alpha/any channel
    if bbox:
        return im.crop(bbox)
    return im


def equal_subdivide(span: Tuple[int,int], count: int) -> List[Tuple[int,int]]:
    """Evenly subdivide a single span into count sub-spans."""
    l, r = span
    total = r - l
    base = total / count
    res: List[Tuple[int,int]] = []
    for i in range(count):
        a = int(l + round(i * base))
        b = int(l + round((i+1) * base))
        res.append((a, b))
    return res


def process_atlas(atlas_path: Path, letters: str, out_dir: Path, pad: int = 0, force: bool = False):
    im = Image.open(atlas_path).convert("RGBA")
    spans = find_slices(im)
    if len(spans) != len(letters):
        if len(spans) == 1 and len(letters) > 1:
            print(f"Info: single contiguous run detected in {atlas_path}; subdividing evenly into {len(letters)} slices.")
            spans = equal_subdivide(spans[0], len(letters))
        else:
            print(f"Warning: detected {len(spans)} glyphs but {len(letters)} letters provided for {atlas_path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    for (span, ch) in zip(spans, letters):
        l, r = span
        glyph = im.crop((l, 0, r, im.height))
        glyph = trim(glyph)
        if pad:
            canvas = Image.new("RGBA", (glyph.width + 2*pad, glyph.height + 2*pad), (0,0,0,0))
            canvas.paste(glyph, (pad, pad), glyph)
            glyph = canvas
        out_file = out_dir / f"{ch.upper()}.png"
        if out_file.exists() and not force:
            print(f"Skip existing {out_file} (use --force to overwrite)")
            continue
        glyph.save(out_file)
        print(f"Saved {out_file}")


def parse_args():
    ap = argparse.ArgumentParser(description="Slice letter atlas images into individual letter PNGs")
    ap.add_argument('--atlas', action='append', help='Path to an atlas PNG (repeatable)')
    ap.add_argument('--letters', action='append', help='String of letters in order matching the atlas (repeatable)')
    ap.add_argument('--out', required=True, help='Output directory for letter PNGs')
    ap.add_argument('--pad', type=int, default=0, help='Optional transparent padding around each glyph (pixels)')
    ap.add_argument('--force', action='store_true', help='Overwrite existing letter PNGs')
    args = ap.parse_args()
    if not args.atlas or not args.letters:
        ap.error('Provide at least one --atlas and matching --letters string')
    if len(args.atlas) != len(args.letters):
        ap.error('--atlas count must match --letters count')
    return args


def main():
    args = parse_args()
    out_dir = Path(args.out)
    for atlas_path, letters in zip(args.atlas, args.letters):
        process_atlas(Path(atlas_path), letters, out_dir, pad=args.pad, force=args.force)


if __name__ == '__main__':
    main()
