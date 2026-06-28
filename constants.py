import sys
import os

if getattr(sys, "frozen", False):
    BASE = os.path.dirname(sys.executable)
else:
    BASE = os.path.dirname(os.path.abspath(__file__))

FRAMES_DIR = os.path.join(BASE, "frames")
OUTPUT_DIR = os.path.join(BASE, "output")

SLOTS_PER_PTB = 4
ACCENT = "#0078d4"
GREEN = "#107c41"

# zoom multiplier relative to cover scale. 1.0 = exactly fills window (minimum)
ZOOM_MIN = 1.0
ZOOM_MAX = 4.0

# photobooth strip aspect (height / width) ≈ 2650/880
STRIP_ASPECT = 3.011
OV_COLS = 5           # PTBs per row in the overview grid
OV_MASTER_W = 320     # thumbnail width for overview tiles
