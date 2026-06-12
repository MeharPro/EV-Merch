#!/usr/bin/env python3
"""Simple one-variable shirt back name generator (hardcoded config).

Edit ONLY the NAME value below to generate a new back image.

Outputs to: out/<NAME>.png

Configuration:
  - BACK_IMAGE: base back design file containing old name (kept constant)
  - FONT_PATH: path to Foxbot font (TTF/OTF)
  - NAME_BOX: (L,T,R,B) region originally containing the name
  - X_OFFSET: positive shifts rendered name to the right (fine-tune alignment)
    - LEFT_LEEWAY: extra transparent pixels added to the left to avoid clipping
  - TRACKING: extra pixels added between characters (kerning tweak)
  - FONT_HEIGHT: if None uses box height; otherwise explicit pixel height
  - COLOR: text color RGBA (black by default)

Usage:
  python simple_generate.py

After changing NAME just re-run.
"""
from __future__ import annotations
import os
from pathlib import Path
from PIL import Image, ImageFont, ImageDraw

# ========= EDIT THIS ONLY (or also tweak X_OFFSET if needed) =========
NAME = "AADIK"  # Change me
# ====================================================================

# Hardcoded configuration
BASE_DIR = Path(__file__).parent
IS_VERCEL = os.environ.get("VERCEL") == "1"
WRITABLE_ROOT = Path("/tmp") if IS_VERCEL else BASE_DIR

BACK_IMAGE = BASE_DIR / "upscaledimg-shirtback-v3.png"
FRONT_IMAGE = BASE_DIR / "upscaled-tshirtv2.png"  # constant front image
FONT_PATH = BASE_DIR / "Foxbot/Foxbot.ttf"  # or Foxbot.otf
NAME_BOX = (174, 227, 1738, 659)  # (L,T,R,B) from earlier selection
X_OFFSET = 50  # shift right by 3 pixels to better match original placement
LEFT_LEEWAY = 0  # extra transparent padding on the left to prevent cutoff
ORIGIN_WIDTH = 3000   # reference original design width (informational)
ORIGIN_HEIGHT = 1000  # reference original design height (informational)
TRACKING = -80  # negative to tighten spacing between glyphs
FONT_HEIGHT = None  # None => use box height
COLOR = (0, 0, 0, 255)  # black
OUT_DIR = WRITABLE_ROOT / "out"
LATEST_DIR = WRITABLE_ROOT / "latest"  # contains only newest back + front images

def render_text(name: str, font_path: Path, target_height: int, tracking: int, color) -> Image.Image:
    # Start with a large size to get good rasterization then scale
    test_size = max(10, target_height * 2)
    font = ImageFont.truetype(str(font_path), test_size)
    ascent, descent = font.getmetrics()
    x = 0
    glyphs = []
    min_left = 0  # track most negative left bearing so we can shift to avoid clipping
    for ch in name:
        bbox = font.getbbox(ch)
        w = bbox[2] - bbox[0]
        glyphs.append((ch, x, bbox))
        if bbox[0] < min_left:
            min_left = bbox[0]
        x += w + tracking
    # If first glyph has negative left bearing (e.g. stylized 'M'), shift everything right
    left_shift = -min_left if min_left < 0 else 0
    total_width = (x + left_shift) if glyphs else 1
    total_height = ascent + descent
    img = Image.new("RGBA", (total_width, total_height), (0,0,0,0))
    draw = ImageDraw.Draw(img)
    for ch, gx, bbox in glyphs:
        y_offset = -bbox[1]
        draw.text((gx + left_shift, y_offset), ch, font=font, fill=color)
    if img.height != target_height:
        scale = target_height / img.height
        new_w = max(1, int(round(img.width * scale)))
        img = img.resize((new_w, target_height), Image.LANCZOS)
    # Add left leeway padding to ensure no glyph edge is clipped
    if LEFT_LEEWAY > 0:
        padded = Image.new("RGBA", (img.width + LEFT_LEEWAY, img.height), (0,0,0,0))
        padded.paste(img, (LEFT_LEEWAY, 0))
        img = padded
    return img

def composite(back: Image.Image, name_img: Image.Image, box, x_offset: int) -> Image.Image:
    l, t, r, b = box
    box_w = r - l
    box_h = b - t
    # Fit width/height while preserving aspect ratio
    scale = box_h / name_img.height
    new_w = int(name_img.width * scale)
    new_h = box_h
    if new_w > box_w:
        scale = box_w / name_img.width
        new_w = box_w
        new_h = int(name_img.height * scale)
    sized = name_img.resize((new_w, new_h), Image.LANCZOS)
    x = l + (box_w - new_w)//2 + x_offset
    y = t + (box_h - new_h)//2
    result = back.copy()
    # Clear area to fully remove prior name (transparent fill)
    clear = Image.new("RGBA", (box_w, box_h), (0,0,0,0))
    result.paste(clear, (l, t))
    result.paste(sized, (x, y), sized)
    return result

def generate_latest(name: str) -> Path:
    """
    Generate a new back image for the given name and refresh the latest/ folder.
    Returns the path to latest/0_back.png.
    """
    if not BACK_IMAGE.exists():
        raise FileNotFoundError(f"Back image not found: {BACK_IMAGE}")
    if not FONT_PATH.exists():
        raise FileNotFoundError(f"Font not found: {FONT_PATH}")

    l, t, r, b = NAME_BOX
    target_h = FONT_HEIGHT if FONT_HEIGHT else (b - t)
    text_img = render_text(name, FONT_PATH, target_height=target_h, tracking=TRACKING, color=COLOR)
    back = Image.open(BACK_IMAGE).convert("RGBA")
    composed = composite(back, text_img, NAME_BOX, X_OFFSET)

    # Save to out/<name>.png
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUT_DIR / f"{name}.png"
    composed.save(out_file)

    # Refresh latest/ folder with 0_back.png and 1_front.png
    LATEST_DIR.mkdir(parents=True, exist_ok=True)
    for existing in LATEST_DIR.glob('*.png'):
        try:
            existing.unlink()
        except Exception:
            pass
    latest_back = LATEST_DIR / '0_back.png'
    composed.save(latest_back)
    latest_front = LATEST_DIR / '1_front.png'
    if FRONT_IMAGE.exists():
        try:
            front_img = Image.open(FRONT_IMAGE).convert('RGBA')
            front_img.save(latest_front)
        except Exception:
            pass
    return latest_back

def main():
    if not BACK_IMAGE.exists():
        raise SystemExit(f"Back image not found: {BACK_IMAGE}")
    if not FONT_PATH.exists():
        raise SystemExit(f"Font not found: {FONT_PATH}")
    l, t, r, b = NAME_BOX
    target_h = FONT_HEIGHT if FONT_HEIGHT else (b - t)
    text_img = render_text(NAME, FONT_PATH, target_height=target_h, tracking=TRACKING, color=COLOR)
    back = Image.open(BACK_IMAGE).convert("RGBA")
    composed = composite(back, text_img, NAME_BOX, X_OFFSET)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUT_DIR / f"{NAME}.png"
    composed.save(out_file)
    print(f"Saved {out_file}")

    # Maintain latest folder with exactly two images: 0_back.png and 1_front.png
    LATEST_DIR.mkdir(parents=True, exist_ok=True)
    for existing in LATEST_DIR.glob('*.png'):
        try:
            existing.unlink()
        except Exception:
            pass
    latest_back = LATEST_DIR / '0_back.png'
    composed.save(latest_back)
    latest_front = LATEST_DIR / '1_front.png'
    if FRONT_IMAGE.exists():
        try:
            front_img = Image.open(FRONT_IMAGE).convert('RGBA')
            front_img.save(latest_front)
        except Exception as e:
            print(f"Warning: could not save front image: {e}")
    else:
        print(f"Warning: front image not found: {FRONT_IMAGE}")
    print(f"Updated latest folder: {latest_back.name}, {latest_front.name if latest_front.exists() else '(front missing)'}")

if __name__ == "__main__":
    main()
