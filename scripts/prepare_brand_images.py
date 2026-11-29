"""
Prepare the AfyaScribe / Matibabu brand images for the web app and desktop app.

    python scripts/prepare_brand_images.py <logo.png> <photo.png>

Creates (from your original files):
  frontend/images/logo.png         512 px logo (transparent)      - sidebar, login, patient copy
  frontend/images/logo-192.png     192 px                          - phone home-screen icon
  frontend/images/favicon.png      64 px                           - browser tab icon
  frontend/images/hero.jpg         1600 px wide, compressed photo  - login page (laptop)
  frontend/images/hero-small.jpg   900 px wide                     - login page (phone)
  src-tauri/icons/*                desktop app icons
Needs:  pip install pillow
"""
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "frontend" / "images"
ICONS = ROOT / "src-tauri" / "icons"


def square(img: Image.Image, size: int) -> Image.Image:
    img = img.copy()
    img.thumbnail((size, size), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.paste(img, ((size - img.width) // 2, (size - img.height) // 2), img)
    return canvas


def main(logo_path: str, photo_path: str):
    OUT.mkdir(parents=True, exist_ok=True)
    ICONS.mkdir(parents=True, exist_ok=True)
    logo = Image.open(logo_path).convert("RGBA")
    bbox = logo.getbbox()                       # trim empty transparent border
    if bbox:
        logo = logo.crop(bbox)
    square(logo, 512).save(OUT / "logo.png", optimize=True)
    square(logo, 192).save(OUT / "logo-192.png", optimize=True)
    square(logo, 64).save(OUT / "favicon.png", optimize=True)

    photo = Image.open(photo_path).convert("RGB")
    for name, width, q in (("hero.jpg", 1600, 82), ("hero-small.jpg", 900, 78)):
        p = photo.copy()
        p.thumbnail((width, width), Image.LANCZOS)
        p.save(OUT / name, "JPEG", quality=q, optimize=True, progressive=True)

    # desktop (Tauri) icons
    square(logo, 32).save(ICONS / "32x32.png")
    square(logo, 128).save(ICONS / "128x128.png")
    square(logo, 256).save(ICONS / "128x128@2x.png")
    big = square(logo, 512)
    big.save(ICONS / "icon.png")
    big.save(ICONS / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

    for f in sorted(OUT.iterdir()):
        print(f"  {f.relative_to(ROOT)}  {f.stat().st_size // 1024} KB")
    print("Desktop icons updated in", ICONS.relative_to(ROOT))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    main(sys.argv[1], sys.argv[2])
