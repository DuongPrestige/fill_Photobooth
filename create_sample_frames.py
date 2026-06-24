"""
Script tạo 50 khung mẫu để test.
Chạy một lần: python create_sample_frames.py
Sau đó thay bằng khung thật của bạn vào thư mục frames/
"""
import os
from PIL import Image, ImageDraw, ImageFont

FRAMES_DIR = os.path.join(os.path.dirname(__file__), "frames")
os.makedirs(FRAMES_DIR, exist_ok=True)

COLORS = [
    "#FF6B6B", "#4ECDC4", "#45B7D1", "#96CEB4", "#FFEAA7",
    "#DDA0DD", "#98D8C8", "#F7DC6F", "#BB8FCE", "#82E0AA",
]

W, H = 1200, 900
BORDER = 60

print(f"Tao 50 khung mau trong {FRAMES_DIR} ...")

for i in range(1, 51):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    color = COLORS[(i - 1) % len(COLORS)]
    r, g, b = int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)

    # outer border
    draw.rectangle([0, 0, W - 1, H - 1], outline=(r, g, b, 255), width=BORDER)

    # decorative corners
    corner_size = 100
    for cx, cy in [(0, 0), (W - corner_size, 0), (0, H - corner_size), (W - corner_size, H - corner_size)]:
        draw.rectangle([cx, cy, cx + corner_size, cy + corner_size],
                       fill=(r, g, b, 200))

    # frame number text
    font_size = 48
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", font_size)
        small_font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 28)
    except Exception:
        font = ImageFont.load_default()
        small_font = font

    text = f"FRAME {i:02d}"
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    # draw at bottom center
    draw.text(((W - tw) // 2, H - BORDER - 10 - font_size),
              text, fill=(r, g, b, 255), font=font)

    # top label
    label = "PHOTOBOOTH"
    bbox2 = draw.textbbox((0, 0), label, font=small_font)
    lw = bbox2[2] - bbox2[0]
    draw.text(((W - lw) // 2, 15), label, fill=(r, g, b, 200), font=small_font)

    out_path = os.path.join(FRAMES_DIR, f"frame_{i:02d}.png")
    img.save(out_path, "PNG")
    print(f"  [{i:2d}/50] {os.path.basename(out_path)}", flush=True)

print("Xong! Chay app.py de su dung.")
