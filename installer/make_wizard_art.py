"""Generate official Ágora de Letras Navy & Gold BMP artwork for the Inno Setup wizard."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS = PROJECT_ROOT / "assets"
OUT_DIR = Path(__file__).resolve().parent


def _load_circular_logo(size: int) -> Image.Image:
    src = ASSETS / "agora_logo.png"
    if not src.is_file():
        src = ASSETS / "agora_logo.jpg"
    im = Image.open(src).convert("RGBA")
    s = min(im.width, im.height)
    im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
    im = im.resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((2, 2, size - 2, size - 2), fill=255)
    im.putalpha(mask)
    return im


def build_wizard_images() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    navy_top = (13, 20, 25)
    navy_bot = (20, 34, 46)
    gold = (200, 174, 120)

    # 1. Left Sidebar Banner (164 x 314)
    w, h = 164, 314
    banner = Image.new("RGB", (w, h), navy_top)
    draw = ImageDraw.Draw(banner)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(navy_top[0] * (1 - t) + navy_bot[0] * t)
        g = int(navy_top[1] * (1 - t) + navy_bot[1] * t)
        b = int(navy_top[2] * (1 - t) + navy_bot[2] * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Subtle antique gold frame & divider
    draw.rectangle([(8, 8), (w - 9, h - 9)], outline=gold, width=1)
    draw.line([(24, 194), (w - 24, 194)], fill=gold, width=1)

    logo_big = _load_circular_logo(124)
    banner.paste(logo_big, ((w - 124) // 2, 42), logo_big)
    banner.save(OUT_DIR / "wizard_banner.bmp", format="BMP")

    # 2. Small Header Emblem (55 x 58)
    sw, sh = 55, 58
    small = Image.new("RGB", (sw, sh), navy_top)
    logo_sm = _load_circular_logo(48)
    small.paste(logo_sm, ((sw - 48) // 2, (sh - 48) // 2), logo_sm)
    small.save(OUT_DIR / "wizard_small.bmp", format="BMP")
    print("Wizard BMP artwork generated successfully.")


if __name__ == "__main__":
    build_wizard_images()
