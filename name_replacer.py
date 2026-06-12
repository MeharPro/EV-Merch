#!/usr/bin/env python3
"""Simple shirt back name replacer.

Given a target name, composite a new back design by replacing the existing
name area with constructed letters sourced from a sprite/atlas image or
individual letter images.

Current approach:
- Load the provided back design image (e.g. upscaledimg-shirtback-v3.png)
- Define bounding box where the name currently sits (manually measured)
- For each requested name, build a word image by horizontally concatenating
  pre-cropped letter images (loaded from a folder `letters/` expected to contain
  transparent PNGs named A.png, B.png, etc.)
- Scale the concatenated word to match original name box height and (optionally)
  max width, preserving aspect ratio, then center it in the name box.
- Paste onto a copy of the back design and save result.

Setup:
  pip install -r requirements.txt

Usage:
  python name_replacer.py --back upscaledimg-shirtback-v3.png --letters letters --name "SMITH" --out out/SMITH.png

You can batch process with --names-file names.txt (one name per line).

Notes:
- Letter source images must have consistent baseline alignment. If not, you can
  tweak vertical offsets via a JSON metrics file (future enhancement).
- The name bounding box numbers below are placeholders; adjust after measuring.
"""
from __future__ import annotations
import argparse
from pathlib import Path
from typing import List
from PIL import Image, ImageFont, ImageDraw

# Bounding box (left, top, right, bottom) for the name region on
# upscaledimg-shirtback-v3.png selected via bbox_picker.py.
# Original selection metrics: width=1564, height=432
NAME_BOX = (174, 227, 1738, 659)

SUPPORTED = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"  # extend if needed


def load_letter(letter: str, letters_dir: Path) -> Image.Image:
    p = letters_dir / f"{letter.upper()}.png"
    if not p.exists():
        raise FileNotFoundError(f"Missing letter image: {p}")
    return Image.open(p).convert("RGBA")


def build_name_image(name: str, letters_dir: Path, spacing: int = 10) -> Image.Image:
    parts: List[Image.Image] = []
    for ch in name.upper():
        if ch == ' ':
            # space: dynamic width ~ half an average letter
            if parts:
                w_avg = sum(p.width for p in parts) // len(parts)
            else:
                w_avg = 100
            space_img = Image.new("RGBA", (w_avg // 2, max(p.height for p in parts) if parts else 200), (0,0,0,0))
            parts.append(space_img)
            continue
        if ch not in SUPPORTED:
            raise ValueError(f"Unsupported character '{ch}'")
        parts.append(load_letter(ch, letters_dir))
    if not parts:
        raise ValueError("Empty name")
    # Normalize heights by scaling each letter to a common cap height if they differ
    max_h = max(p.height for p in parts)
    normalized = []
    for p in parts:
        if p.height != max_h:
            scale = max_h / p.height
            new_w = int(p.width * scale)
            normalized.append(p.resize((new_w, max_h), Image.LANCZOS))
        else:
            normalized.append(p)
    total_width = sum(p.width for p in normalized) + spacing * (len(normalized)-1)
    canvas = Image.new("RGBA", (total_width, max_h), (0,0,0,0))
    x = 0
    for idx, p in enumerate(normalized):
        canvas.paste(p, (x, 0), p)
        x += p.width + (spacing if idx < len(normalized)-1 else 0)
    return canvas


def build_name_with_font(name: str, font_path: Path, target_height: int, tracking: int = 0) -> Image.Image:
    """Render name using a TrueType/OpenType font.

    target_height: approximate cap height to scale font to.
    tracking: extra pixels added between characters (can be negative).
    """
    # Start with a large font size then scale down to target height.
    test_size = max(10, target_height * 2)
    font = ImageFont.truetype(str(font_path), test_size)
    # Measure text box (single line)
    ascent, descent = font.getmetrics()
    # Build positioned glyphs to account for tracking
    x = 0
    glyphs = []
    max_ascent = ascent
    for ch in name:
        if ch == '\n':
            raise ValueError("Multi-line not supported")
        # Use getbbox for modern Pillow
        bbox = font.getbbox(ch)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        glyphs.append((ch, x, bbox))
        x += w + tracking
    total_width = x if glyphs else 0
    total_height = ascent + descent
    img = Image.new("RGBA", (total_width, total_height), (0,0,0,0))
    draw = ImageDraw.Draw(img)
    for ch, gx, bbox in glyphs:
        # Adjust vertical offset if bbox.ymin < 0
        y_offset = -bbox[1]
        draw.text((gx, y_offset), ch, font=font, fill=(0,0,0,255))
    # Scale to target_height
    if img.height != target_height:
        scale = target_height / img.height
        new_w = max(1, int(round(img.width * scale)))
        img = img.resize((new_w, target_height), Image.LANCZOS)
    return img


def composite_name(back_img: Image.Image, name_img: Image.Image, name_box=NAME_BOX) -> Image.Image:
    l, t, r, b = name_box
    box_w = r - l
    box_h = b - t
    # Scale name to fit height first while respecting width
    scale = box_h / name_img.height
    new_w = int(name_img.width * scale)
    new_h = box_h
    if new_w > box_w:
        # need to shrink further to width
        scale_w = box_w / name_img.width
        new_w = box_w
        new_h = int(name_img.height * scale_w)
    sized = name_img.resize((new_w, new_h), Image.LANCZOS)
    # Center within box
    x = l + (box_w - new_w)//2
    y = t + (box_h - new_h)//2
    result = back_img.copy()
    # Optionally clear area: fill transparent if RGBA else white
    clear = Image.new("RGBA", (box_w, box_h), (0,0,0,0))
    result.paste(clear, (l, t))
    result.paste(sized, (x, y), sized)
    return result


def process(name: str, back_path: Path, letters_dir: Path, out_path: Path):
    back = Image.open(back_path).convert("RGBA")
    name_img = build_name_image(name, letters_dir)
    composed = composite_name(back, name_img)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    composed.save(out_path)
    print(f"Saved {out_path}")


def main():
    ap = argparse.ArgumentParser(description="Shirt back name replacer")
    ap.add_argument('--back', required=True, help='Path to back design base image')
    ap.add_argument('--letters', required=True, help='Directory of letter PNGs (A.png, B.png, etc.)')
    ap.add_argument('--name', help='Single name to render')
    ap.add_argument('--names-file', help='File with one name per line')
    ap.add_argument('--out', help='Output file (if single name)')
    ap.add_argument('--out-dir', default='out', help='Output directory for batch mode')
    ap.add_argument('--spacing', type=int, default=10, help='Pixel spacing between letters')
    ap.add_argument('--box', type=int, nargs=4, metavar=('L','T','R','B'), help='Override name box')
    ap.add_argument('--font', help='Path to a TTF/OTF font to render text instead of letter images')
    ap.add_argument('--tracking', type=int, default=0, help='Extra pixels between font glyphs (rendered mode)')
    ap.add_argument('--font-height', type=int, default=None, help='Override target font render height (defaults to name box height)')
    args = ap.parse_args()

    back_path = Path(args.back)
    letters_dir = Path(args.letters)
    if not letters_dir.is_dir():
        raise SystemExit(f"Letters directory not found: {letters_dir}")

    box = tuple(args.box) if args.box else NAME_BOX

    if args.name and args.names_file:
        raise SystemExit("Provide either --name or --names-file, not both")
    if not args.name and not args.names_file:
        raise SystemExit("Provide --name or --names-file")

    def render_and_save(single_name: str, out_file: Path):
        if args.font:
            font_path = Path(args.font)
            if not font_path.exists():
                raise SystemExit(f"Font not found: {font_path}")
            target_h = args.font_height if args.font_height else (box[3] - box[1])
            name_img = build_name_with_font(single_name, font_path, target_height=target_h, tracking=args.tracking)
        else:
            name_img = build_name_image(single_name, letters_dir, spacing=args.spacing)
        back = Image.open(back_path).convert("RGBA")
        composed = composite_name(back, name_img, name_box=box)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        composed.save(out_file)
        print(f"Saved {out_file}")

    if args.name:
        out_file = Path(args.out) if args.out else Path(args.out_dir)/f"{args.name}.png"
        render_and_save(args.name, out_file)
    else:
        out_dir = Path(args.out_dir)
        with open(args.names_file, 'r', encoding='utf-8') as f:
            for line in f:
                name = line.strip()
                if not name:
                    continue
                out_file = out_dir / f"{name}.png"
                render_and_save(name, out_file)

if __name__ == '__main__':
    main()
