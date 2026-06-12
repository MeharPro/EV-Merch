# Shirt Back Name Replacer

Minimal tool to swap the back name on a shirt design using a custom hand-drawn alphabet where each letter is an individual PNG (no real font file required).

## Inputs
- Base back image (`--back`), e.g. `upscaledimg-shirtback-v3.png` (the one that currently contains the name "DAVIAU").
- Directory of letter PNGs (`--letters`): Put `A.png`, `B.png`, ... for every letter you need. Transparent background recommended.
- Target name (`--name`) or a text file containing multiple names (`--names-file`).

## Quick Start
```
pip install -r requirements.txt
# First slice the atlas images into individual letters (run once)
python slice_letters.py --atlas ABCDEFGHI.png --letters ABCDEFGHI --out letters
python slice_letters.py --atlas JKLMNOPQRSTUVWXYZ.png --letters JKLMNOPQRSTUVWXYZ --out letters

# Then generate a name
python name_replacer.py --back upscaledimg-shirtback-v3.png --letters letters --name "SMITH" --out out/SMITH.png
```

Batch:
```
python name_replacer.py --back upscaledimg-shirtback-v3.png --letters letters --names-file names.txt --out-dir out
```

## Adjusting Name Placement
The bounding box used to position the name is defined in `NAME_BOX` inside `name_replacer.py`:
```
NAME_BOX = (150, 60, 950, 260)  # (left, top, right, bottom)
```
Measure and modify these numbers until the replacement name aligns perfectly with the original spot. Or use CLI override:
```
python name_replacer.py ... --box 150 60 950 260
```

## Letter Spacing / Size
Use `--spacing` to tweak spacing (default 10). The script scales the assembled name to fit within the bounding box height, then clamps width if needed, preserving aspect ratio, and centers it in the box.

## Spaces & Unsupported Characters
A space inserts half an average letter width of transparent padding. Supported chars are A-Z, 0-9 by default; extend by adding PNGs and updating `SUPPORTED` in the script.

## Tips for Clean Results
1. Ensure each letter PNG has same vertical baseline (crop tight but consistently). If heights vary, the script normalizes them to the tallest letter.
2. If letters appear vertically jittery, add a simple per-letter vertical offset system (future enhancement suggestion below).
3. Export final PNGs and send to your shirt printer.

## Future Enhancements (Optional)
- JSON metrics file for per-letter offsets / kerning.
- Auto-detect original name bounding box using edge/alpha analysis.
- Simple GUI (Tkinter or web) to preview names before export.

## Quick Bounding Box Picker UI
To get precise coordinates interactively:
```
python bbox_picker.py --image upscaledimg-shirtback-v3.png
```
Steps:
1. Click and drag over the existing name area.
2. Adjust edges with A/D (left/right), W/S (top/bottom). Hold Shift for 10px, Option/Alt for 5px increments.
3. Arrow keys nudge the entire box (same modifiers for step size).
4. Press Enter to print & copy `(L, T, R, B)` to clipboard.
5. Paste those numbers into `NAME_BOX = (L, T, R, B)` or supply them via `--box` when running the replacer script.
6. Press Esc to quit.

If the window is too large, limit display size while still reporting original pixel coordinates:
```
python bbox_picker.py --image upscaledimg-shirtback-v3.png --max-width 1400 --max-height 900
```

## Manual Letter Cropping (for highest precision)
If the automatic/even slicing is too tight or inconsistent, use the interactive manual cropper:
```
python manual_letter_cropper.py \
	--atlas ABCDEFGHI.png --letters ABCDEFGHI \
	--atlas JKLMNOPQRSTUVWXYZ.png --letters JKLMNOPQRSTUVWXYZ \
	--out letters_manual
```
For each letter:
1. Draw a rectangle around the glyph.
2. Press Enter (saves and advances). Repeat: drag, Enter, drag, Enter...
3. Backspace = go back one letter to redo.
4. T toggles auto-trim, P / Shift+P adjust padding, C clears current selection.
5. Arrow keys (or WASD) nudge box (Shift=10px, Option/Alt=5px).

Resulting PNGs (A.png, B.png, ...) can then be used with `--letters` pointing to that output directory.

### Bigger / Upscaled Letters
If the atlases are very small, enlarge the UI and optionally the saved outputs:
```
python manual_letter_cropper.py \
	--atlas ABCDEFGHI.png --letters ABCDEFGHI \
	--atlas JKLMNOPQRSTUVWXYZ.png --letters JKLMNOPQRSTUVWXYZ \
	--out letters_manual_big \
	--zoom 6 --output-scale 4 --max-width 4000 --max-height 3000 --pad 2
```
Flags:
- `--zoom`: UI display enlargement only (improves selection precision).
- `--output-scale`: multiplies the saved letter image size (higher-resolution glyphs for later compositing).
- `--resample`: choose `nearest` to keep a rough hand-drawn pixel look when scaling up, or `lanczos` (default) for smooth.

## License
Your artwork remains yours; this script is MIT for the code portion.
# EV-Shirts
# EV-Shirts
# EV-Shirts
# EV-Shirts
# EV-Shirts
