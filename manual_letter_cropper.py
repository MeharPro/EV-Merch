#!/usr/bin/env python3
"""Manual letter cropping tool.

Purpose: Precisely crop each letter from one or more atlas images by hand.

Why: Automatic subdivision was too tight / inconsistent. This tool lets you
draw a box for each letter in a defined sequence: click-drag, Enter, repeat.

Workflow (fast):
  1. Run:
     python manual_letter_cropper.py \
        --atlas ABCDEFGHI.png --letters ABCDEFGHI \
        --atlas JKLMNOPQRSTUVWXYZ.png --letters JKLMNOPQRSTUVWXYZ \
        --out letters_manual
  2. Window shows first atlas and first pending letter (e.g. 'A').
  3. Click + drag around that letter. Press Enter to save (letters/A.png).
  4. Immediately the UI advances to next letter. Repeat: drag, Enter...
  5. If you need to redo the previous letter, press Backspace.
  6. Press C to clear current selection before confirming.
  7. Press T to toggle trim mode (auto trim transparent edges after crop).
  8. Press P / Shift+P to adjust padding (adds transparent margin) by +1 / -1.
  9. Press Esc to quit early (already saved letters remain).

Keys summary (while focusing window):
  Enter        Save current letter & advance
  Backspace    Go back one letter (previous crop overwritten after re-save)
  C            Clear current rectangle
  T            Toggle trim (on by default)
  P / Shift+P  Increase / Decrease padding pixels (>=0)
  Arrow/WASD   Nudge current rectangle (Shift=10px, Alt=5px)
  Esc          Quit

Output: PNG per letter named <LETTER>.png in output directory.

Notes:
  - Crops are stored in full atlas coordinate space; scaling only affects display.
  - If you re-enter a letter (Backspace), previous file is overwritten.
  - Transparent background kept; if atlas has non-transparent background,
    you can post-process or add a mask manually.
"""
from __future__ import annotations
import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple
import sys

try:
    import tkinter as tk
    from tkinter import messagebox
except Exception as e:  # pragma: no cover
    print("Tkinter not available:", e, file=sys.stderr)
    sys.exit(1)

try:
    from PIL import Image, ImageTk
except ImportError:
    print("Pillow is required. Install with: pip install Pillow", file=sys.stderr)
    sys.exit(1)


def parse_args():
    ap = argparse.ArgumentParser(description="Manual letter cropping tool")
    ap.add_argument('--atlas', action='append', help='Path to an atlas image (repeatable)')
    ap.add_argument('--letters', action='append', help='Letters in order within the corresponding --atlas (repeatable)')
    ap.add_argument('--out', required=True, help='Output directory for letter PNGs')
    ap.add_argument('--max-width', type=int, default=2400, help='Max display width')
    ap.add_argument('--max-height', type=int, default=1800, help='Max display height')
    ap.add_argument('--no-trim', action='store_true', help='Disable trimming of transparent edges by default')
    ap.add_argument('--pad', type=int, default=0, help='Initial padding (transparent) around saved crops')
    ap.add_argument('--zoom', type=float, default=1.0, help='Display zoom factor (can enlarge small atlases, e.g. 4.0)')
    ap.add_argument('--output-scale', type=float, default=1.0, help='Scale factor applied to saved letter images (e.g. 4.0)')
    ap.add_argument('--resample', choices=['nearest','lanczos'], default='lanczos', help='Resample filter for output scaling')
    return ap.parse_args()


@dataclass
class PendingLetter:
    atlas_path: Path
    letter: str
    index_within_atlas: int  # order for display grouping


class CropperApp:
    def __init__(self, args, items: List[PendingLetter]):
        # Arguments & configuration
        self.args = args
        self.items = items
        self.out_dir = Path(args.out)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.trim_enabled = not args.no_trim
        self.padding = max(0, args.pad)
        self.zoom = max(0.1, args.zoom)
        self.output_scale = max(0.1, args.output_scale)
        self.resample = Image.NEAREST if args.resample == 'nearest' else Image.LANCZOS

        # UI root
        self.root = tk.Tk()
        self.root.title("Manual Letter Cropper")

        # Header + status
        self.header = tk.StringVar()
        self.status = tk.StringVar()
        self.header_label = tk.Label(self.root, textvariable=self.header, font=("Helvetica", 18, 'bold'))
        self.header_label.pack(fill=tk.X)

        # Main canvas
        self.canvas = tk.Canvas(self.root, cursor='cross')
        self.canvas.pack(fill=tk.BOTH, expand=True)

        # Footer / status line
        self.footer_label = tk.Label(self.root, textvariable=self.status, anchor='w')
        self.footer_label.pack(fill=tk.X)

        # State variables
        self.current_index = 0
        self.start_x = None
        self.start_y = None
        self.rect = None
        self.box = None  # (l,t,r,b) display coords
        self.tk_img = None
        self.display_scale = 1.0
        self.current_atlas_image = None
        self.current_atlas_path = None
        self.cached_images: dict[Path, Image.Image] = {}

        # Event bindings
        self.canvas.bind('<ButtonPress-1>', self.on_press)
        self.canvas.bind('<B1-Motion>', self.on_drag)
        self.canvas.bind('<ButtonRelease-1>', self.on_release)
        self.root.bind('<Return>', self.on_save)
        self.root.bind('<BackSpace>', self.on_back)
        self.root.bind('<Escape>', lambda e: self.root.quit())
        self.root.bind('c', self.on_clear)
        self.root.bind('C', self.on_clear)
        self.root.bind('t', self.toggle_trim)
        self.root.bind('T', self.toggle_trim)
        self.root.bind('p', self.increase_pad)
        self.root.bind('P', self.decrease_pad)
        for key in ['<Up>','<Down>','<Left>','<Right>','w','a','s','d','W','A','S','D']:
            self.root.bind(key, self.on_nudge)

        # Initial load
        self.load_current_atlas()
        self.refresh_labels()

    # Utility
    def load_image(self, path: Path) -> Image.Image:
        if path not in self.cached_images:
            self.cached_images[path] = Image.open(path).convert('RGBA')
        return self.cached_images[path]

    def load_current_atlas(self):
        item = self.items[self.current_index]
        if self.current_atlas_path != item.atlas_path:
            self.current_atlas_path = item.atlas_path
            img = self.load_image(item.atlas_path)
            self.current_atlas_image = img
            # Setup display scale
            # Allow upscale using user zoom but still clamp to max size.
            desired = self.zoom
            max_fit = min(self.args.max_width / img.width, self.args.max_height / img.height)
            if desired > max_fit:
                # clamp but keep aspect
                scale = max_fit
            else:
                scale = desired
            self.display_scale = scale
            if abs(scale - 1.0) > 1e-3:
                disp = img.resize((int(img.width * scale), int(img.height * scale)), Image.NEAREST if scale>1.2 else Image.LANCZOS)
            else:
                disp = img
            self.tk_img = ImageTk.PhotoImage(disp)
            self.canvas.config(width=self.tk_img.width(), height=self.tk_img.height())
            self.canvas.delete('all')
            self.canvas.create_image(0, 0, anchor='nw', image=self.tk_img)
        else:
            # ensure canvas still shows image
            self.canvas.delete('all')
            self.canvas.create_image(0, 0, anchor='nw', image=self.tk_img)
        self.reset_selection()

    def reset_selection(self):
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = None
        self.box = None
        self.start_x = self.start_y = None

    def disp_to_orig(self, x: int, y: int) -> Tuple[int,int]:
        return int(round(x / self.display_scale)), int(round(y / self.display_scale))

    def orig_box(self) -> Tuple[int,int,int,int] | None:
        if not self.box:
            return None
        l,t,r,b = self.box
        lo,to = self.disp_to_orig(l,t)
        ro,bo = self.disp_to_orig(r,b)
        return (lo,to,ro,bo)

    def refresh_labels(self):
        """Update header + status labels with current progress and settings."""
        item = self.items[self.current_index]
        atlas_letters = [pl.letter for pl in self.items if pl.atlas_path == item.atlas_path]
        atlas_progress = sum(1 for pl in self.items[:self.current_index] if pl.atlas_path == item.atlas_path) + 1
        header = (
            f"Atlas: {item.atlas_path.name}  Letter: {item.letter}  "
            f"({self.current_index+1}/{len(self.items)})  In-this-atlas {atlas_progress}/{len(atlas_letters)}"
        )
        self.header.set(header)
        trim_state = 'ON' if self.trim_enabled else 'OFF'
        self.status.set(
            f"Drag box then Enter. Backspace=prev, C=clear, T=trim {trim_state}, "
            f"padding={self.padding}px, zoom={self.display_scale:.2f}x, outScale={self.output_scale}x"
        )

    # Event handlers
    def on_press(self, event):
        self.start_x, self.start_y = event.x, event.y
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = self.canvas.create_rectangle(event.x, event.y, event.x, event.y, outline='red', width=2)
        self.box = (event.x, event.y, event.x, event.y)

    def on_drag(self, event):
        if self.start_x is None:
            return
        l = min(self.start_x, event.x)
        r = max(self.start_x, event.x)
        t = min(self.start_y, event.y)
        b = max(self.start_y, event.y)
        self.canvas.coords(self.rect, l, t, r, b)
        self.box = (l,t,r,b)

    def on_release(self, event):
        # Nothing extra; rectangle already captured
        pass

    def on_clear(self, event=None):
        self.reset_selection()

    def step(self, event):
        step = 1
        if event.state & 0x0001:  # Shift
            step = 10
        elif event.state & 0x0008:  # Alt/Option typical mask
            step = 5
        return step

    def on_nudge(self, event):
        if not self.box:
            return
        l,t,r,b = self.box
        s = self.step(event)
        key = event.keysym.lower()
        move = key in ['up','down','left','right']
        if move:
            if key == 'up':
                t -= s; b -= s
            elif key == 'down':
                t += s; b += s
            elif key == 'left':
                l -= s; r -= s
            elif key == 'right':
                l += s; r += s
        else:  # edge adjust WASD
            if key == 'w':
                t -= s
            elif key == 's':
                b += s
            elif key == 'a':
                l -= s
            elif key == 'd':
                r += s
        # Clamp
        w = self.tk_img.width(); h = self.tk_img.height()
        l = max(0, min(l, w-2)); r = max(2, min(r, w))
        t = max(0, min(t, h-2)); b = max(2, min(b, h))
        self.box = (l,t,r,b)
        if self.rect:
            self.canvas.coords(self.rect, l,t,r,b)

    def toggle_trim(self, event=None):
        self.trim_enabled = not self.trim_enabled
        self.refresh_labels()

    def increase_pad(self, event=None):
        self.padding += 1
        self.refresh_labels()

    def decrease_pad(self, event=None):
        if self.padding > 0:
            self.padding -= 1
        self.refresh_labels()

    def on_back(self, event=None):
        if self.current_index == 0:
            return
        self.current_index -= 1
        self.load_current_atlas()
        self.refresh_labels()

    def crop_and_save(self):
        box = self.orig_box()
        if not box:
            messagebox.showwarning("No box", "Draw a rectangle before saving.")
            return False
        l,t,r,b = box
        img = self.current_atlas_image.crop((l,t,r,b))
        # optional trim
        if self.trim_enabled:
            trimmed = img.getbbox()
            if trimmed:
                img = img.crop(trimmed)
        if self.padding:
            canvas = Image.new("RGBA", (img.width + 2*self.padding, img.height + 2*self.padding), (0,0,0,0))
            canvas.paste(img, (self.padding, self.padding), img)
            img = canvas
        if self.output_scale and abs(self.output_scale - 1.0) > 1e-3:
            new_size = (int(img.width * self.output_scale), int(img.height * self.output_scale))
            img = img.resize(new_size, self.resample)
        letter = self.items[self.current_index].letter.upper()
        out_file = self.out_dir / f"{letter}.png"
        img.save(out_file)
        print(f"Saved {out_file}")
        return True

    def on_save(self, event=None):
        if not self.crop_and_save():
            return
        # Advance
        if self.current_index + 1 >= len(self.items):
            messagebox.showinfo("Done", "All letters saved.")
            self.root.quit()
            return
        self.current_index += 1
        self.load_current_atlas()
        self.refresh_labels()

    def run(self):
        self.root.mainloop()


def main():
    args = parse_args()
    if not args.atlas or not args.letters:
        print("Provide --atlas and matching --letters", file=sys.stderr)
        sys.exit(1)
    if len(args.atlas) != len(args.letters):
        print("--atlas count must match --letters count", file=sys.stderr)
        sys.exit(1)
    items: List[PendingLetter] = []
    for path_str, letters_str in zip(args.atlas, args.letters):
        path = Path(path_str)
        if not path.exists():
            print(f"Atlas not found: {path}", file=sys.stderr)
            sys.exit(1)
        for idx, ch in enumerate(letters_str):
            items.append(PendingLetter(path, ch, idx))
    app = CropperApp(args, items)
    app.run()


if __name__ == '__main__':
    main()
