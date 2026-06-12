#!/usr/bin/env python3
"""Interactive bounding box picker for an image.

Lets you visually select (click + drag) a rectangle over the shirt back image
and prints the (left, top, right, bottom) coordinates in original image pixels.

Features:
  - Scales large images to fit screen while preserving aspect ratio; reports
    coordinates in original resolution.
  - Live coordinate + size display while dragging.
  - Press Enter / Return to copy the current box to clipboard & print JSON.
  - Press 'c' to clear current selection.
  - Arrow keys nudge entire box (hold Shift for 10px steps, Alt/Option for 5px).
  - Individual edge adjustment with WASD (Shift = 10px, Alt = 5px) affecting
    left (A), right (D), top (W), bottom (S).
  - Esc quits.

Usage:
  python bbox_picker.py --image upscaledimg-shirtback-v3.png
  python bbox_picker.py --image back.png --max-width 1600 --max-height 1000

After you select and press Enter, copy the tuple into NAME_BOX in
`name_replacer.py` or pass it via --box L T R B.
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
try:
    import tkinter as tk
    from tkinter import messagebox
except Exception as e:  # pragma: no cover - tk may not be available in headless CI
    print("Tkinter not available:", e, file=sys.stderr)
    sys.exit(1)

try:
    from PIL import Image, ImageTk
except ImportError:
    print("Pillow is required. Install with: pip install Pillow", file=sys.stderr)
    sys.exit(1)


def parse_args():
    ap = argparse.ArgumentParser(description="Interactive bounding box picker")
    ap.add_argument('--image', required=True, help='Path to image to annotate')
    ap.add_argument('--max-width', type=int, default=1800, help='Max window width')
    ap.add_argument('--max-height', type=int, default=1100, help='Max window height')
    return ap.parse_args()


class BBoxPicker:
    def __init__(self, root: tk.Tk, image_path: Path, max_w: int, max_h: int):
        self.root = root
        self.image_path = image_path
        self.img = Image.open(image_path).convert('RGBA')
        self.orig_w, self.orig_h = self.img.size
        scale = min(1.0, max_w / self.orig_w, max_h / self.orig_h)
        self.scale = scale
        if scale != 1.0:
            disp = self.img.resize((int(self.orig_w * scale), int(self.orig_h * scale)), Image.LANCZOS)
        else:
            disp = self.img
        self.tk_img = ImageTk.PhotoImage(disp)

        self.canvas = tk.Canvas(root, width=self.tk_img.width(), height=self.tk_img.height(), cursor="cross")
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.create_image(0, 0, anchor='nw', image=self.tk_img)

        self.status = tk.StringVar()
        self.status.set("Click and drag to draw a box. Enter=copy, Esc=quit")
        self.lbl = tk.Label(root, textvariable=self.status, anchor='w')
        self.lbl.pack(fill=tk.X)

        self.start_x = None
        self.start_y = None
        self.rect = None
        self.box = None  # (l,t,r,b) in display coords

        self.canvas.bind('<ButtonPress-1>', self.on_press)
        self.canvas.bind('<B1-Motion>', self.on_drag)
        self.canvas.bind('<ButtonRelease-1>', self.on_release)

        root.bind('<Return>', self.on_return)
        root.bind('<Escape>', lambda e: root.quit())
        root.bind('c', self.on_clear)

        # Edge adjust: WASD
        for key in ['w','a','s','d','W','A','S','D']:
            root.bind(key, self.on_edge_adjust)
        # Nudge entire box with arrows
        for key in ['<Up>','<Down>','<Left>','<Right>']:
            root.bind(key, self.on_nudge)

    def disp_to_orig(self, x, y):
        return int(round(x / self.scale)), int(round(y / self.scale))

    def update_status(self):
        if not self.box:
            return
        l, t, r, b = self.box
        lo, to = self.disp_to_orig(l, t)
        ro, bo = self.disp_to_orig(r, b)
        w = ro - lo
        h = bo - to
        self.status.set(f"Box (display): {l},{t} -> {r},{b}  | (orig): {lo},{to},{ro},{bo}  size={w}x{h}")

    def on_press(self, event):
        self.start_x, self.start_y = event.x, event.y
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = self.canvas.create_rectangle(self.start_x, self.start_y, self.start_x, self.start_y, outline='red', width=2)
        self.box = (self.start_x, self.start_y, self.start_x, self.start_y)
        self.update_status()

    def on_drag(self, event):
        if self.start_x is None:
            return
        x, y = event.x, event.y
        l = min(self.start_x, x)
        r = max(self.start_x, x)
        t = min(self.start_y, y)
        b = max(self.start_y, y)
        self.canvas.coords(self.rect, l, t, r, b)
        self.box = (l, t, r, b)
        self.update_status()

    def on_release(self, event):
        # finalize
        self.on_drag(event)

    def on_return(self, event):
        if not self.box:
            messagebox.showinfo("No selection", "Draw a box first")
            return
        l, t, r, b = self.box
        lo, to = self.disp_to_orig(l, t)
        ro, bo = self.disp_to_orig(r, b)
        out = (lo, to, ro, bo)
        payload = {
            'image': str(self.image_path),
            'box': out,
            'width': ro - lo,
            'height': bo - to
        }
        text = f"{out}  # (L,T,R,B)"\
            f"\nJSON: {json.dumps(payload)}"
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
        except Exception:
            pass
        print(text)
        self.status.set(f"Copied box {out} to clipboard. Press Esc to quit or draw again.")

    def on_clear(self, event):
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = None
        self.box = None
        self.status.set("Cleared. Draw a new box.")

    def adjust_box(self, dl=0, dt=0, dr=0, db=0):
        if not self.box:
            return
        l, t, r, b = self.box
        l += dl; t += dt; r += dr; b += db
        # enforce minimum size
        if r - l < 2: r = l + 2
        if b - t < 2: b = t + 2
        # clamp
        w = self.tk_img.width(); h = self.tk_img.height()
        l = max(0, min(l, w-2)); r = max(2, min(r, w));
        t = max(0, min(t, h-2)); b = max(2, min(b, h));
        self.box = (l, t, r, b)
        if self.rect:
            self.canvas.coords(self.rect, l, t, r, b)
        self.update_status()

    def step(self, event):
        # Determine step size via modifiers
        step = 1
        if event.state & 0x0001:  # Shift
            step = 10
        elif event.state & 0x0008:  # Alt/Option on mac often 0x0008
            step = 5
        return step

    def on_edge_adjust(self, event):
        if not self.box:
            return
        key = event.keysym.lower()
        s = self.step(event)
        if key == 'a':
            self.adjust_box(dl=-s)
        elif key == 'd':
            self.adjust_box(dr=s)
        elif key == 'w':
            self.adjust_box(dt=-s)
        elif key == 's':
            self.adjust_box(db=s)

    def on_nudge(self, event):
        if not self.box:
            return
        s = self.step(event)
        if event.keysym == 'Up':
            self.adjust_box(dl=0, dt=-s, dr=0, db=-s)  # move up preserves size
        elif event.keysym == 'Down':
            self.adjust_box(dl=0, dt=s, dr=0, db=s)
        elif event.keysym == 'Left':
            self.adjust_box(dl=-s, dt=0, dr=-s, db=0)
        elif event.keysym == 'Right':
            self.adjust_box(dl=s, dt=0, dr=s, db=0)


def main():
    args = parse_args()
    path = Path(args.image)
    if not path.exists():
        print(f"Image not found: {path}", file=sys.stderr)
        sys.exit(1)
    root = tk.Tk()
    root.title(f"BBox Picker - {path.name}")
    picker = BBoxPicker(root, path, args.max_width, args.max_height)
    root.mainloop()


if __name__ == '__main__':
    main()
