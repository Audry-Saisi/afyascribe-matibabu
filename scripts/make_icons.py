"""
Create the AfyaScribe app icons used by the Tauri desktop build (src-tauri/icons/).
Run once if you change the logo:   python scripts/make_icons.py   (needs:  pip install pillow)
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "src-tauri" / "icons"
OUT.mkdir(parents=True, exist_ok=True)
BLUE, LIGHT, WHITE = (20, 86, 200, 255), (127, 178, 255, 255), (255, 255, 255, 255)


def draw(size: int) -> Image.Image:
    s = size / 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(14 * s), fill=BLUE)
    d.rounded_rectangle([26 * s, 12 * s, 38 * s, 52 * s], radius=int(3 * s), fill=WHITE)
    d.rounded_rectangle([12 * s, 26 * s, 52 * s, 38 * s], radius=int(3 * s), fill=WHITE)
    d.arc([20 * s, 40 * s, 32 * s, 52 * s], 200, 340, fill=LIGHT, width=max(1, int(3 * s)))
    d.arc([32 * s, 40 * s, 44 * s, 52 * s], 20, 160, fill=LIGHT, width=max(1, int(3 * s)))
    return img


big = draw(512)
big.save(OUT / "icon.png")
draw(32).save(OUT / "32x32.png")
draw(128).save(OUT / "128x128.png")
draw(256).save(OUT / "128x128@2x.png")
big.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("Icons written to", OUT)
