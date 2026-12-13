"""High-Resolution Editorial Quote Card & Ágora Wrapped PNG Generator (1080x1350)."""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from ..version import ASSETS_DIR


def _load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    font_dirs = [
        Path(r"C:\Windows\Fonts"),
        Path("/System/Library/Fonts/Supplemental"),
        Path("/System/Library/Fonts"),
        Path("/Library/Fonts"),
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/usr/share/fonts/truetype/liberation"),
        Path("/usr/share/fonts/truetype/freefont"),
        Path("/usr/share/fonts/TTF"),
    ]
    extra_fallbacks = [
        "Georgia.ttf", "Georgia Bold.ttf", "Georgia Italic.ttf",
        "DejaVuSerif-Bold.ttf", "DejaVuSerif.ttf", "DejaVuSans.ttf",
        "LiberationSerif-Regular.ttf", "LiberationSans-Regular.ttf",
    ]
    for fdir in font_dirs:
        if not fdir.is_dir():
            continue
        for name in candidates + extra_fallbacks:
            fp = fdir / name
            if fp.is_file():
                try:
                    return ImageFont.truetype(str(fp), size=size)
                except Exception:
                    continue
    return ImageFont.load_default()


def _paste_circular_logo(canvas: Image.Image, center_x: int, top_y: int, size: int) -> None:
    src = ASSETS_DIR / "agora_logo.png"
    if not src.is_file():
        src = ASSETS_DIR / "agora_logo.jpg"
    if not src.is_file():
        return
    im = Image.open(src).convert("RGBA")
    s = min(im.width, im.height)
    im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
    im = im.resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((2, 2, size - 2, size - 2), fill=255)
    im.putalpha(mask)
    canvas.paste(im, (center_x - size // 2, top_y), im)


def generate_quote_card_png(
    quote: str,
    book_title: str,
    author: str,
    out_path: Path,
    *,
    accent_hex: str = "#C8AE78",
) -> Path:
    """Render a luxury 1080x1350 Navy & Gold editorial Quote Card PNG."""
    W, H = 1080, 1350
    bg_top = (13, 20, 25)
    bg_bot = (22, 36, 48)
    gold = (200, 174, 120)
    cream = (242, 236, 224)
    muted = (158, 172, 182)

    img = Image.new("RGB", (W, H), bg_top)
    draw = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        r = int(bg_top[0] * (1 - t) + bg_bot[0] * t)
        g = int(bg_top[1] * (1 - t) + bg_bot[1] * t)
        b = int(bg_top[2] * (1 - t) + bg_bot[2] * t)
        draw.line([(0, y), (W, y)], fill=(r, g, b))

    # Double antique gold frame
    draw.rectangle([(48, 48), (W - 48, H - 48)], outline=gold, width=3)
    draw.rectangle([(64, 64), (W - 64, H - 64)], outline=(90, 82, 62), width=1)

    _paste_circular_logo(img, W // 2, 110, 140)

    f_mark = _load_font(["georgiab.ttf", "georgia.ttf"], 120)
    f_quote = _load_font(["georgiai.ttf", "georgia.ttf", "segoeui.ttf"], 42 if len(quote) < 220 else 34)
    f_title = _load_font(["georgiab.ttf", "segoeuib.ttf"], 34)
    f_author = _load_font(["segoeui.ttf"], 28)
    f_foot = _load_font(["segoeui.ttf"], 22)

    draw.text((W // 2, 275), "“", fill=gold, font=f_mark, anchor="mt")

    wrapped = textwrap.wrap(quote.strip()[:460], width=34 if len(quote) < 220 else 42)
    y = 395
    line_h = 56 if len(quote) < 220 else 46
    for line in wrapped[:11]:
        draw.text((W // 2, y), line, fill=cream, font=f_quote, anchor="mt")
        y += line_h

    # Divider line
    div_y = max(y + 52, 970)
    draw.line([(W // 2 - 140, div_y), (W // 2 + 140, div_y)], fill=gold, width=2)

    draw.text((W // 2, div_y + 38), book_title[:52], fill=gold, font=f_title, anchor="mt")
    draw.text((W // 2, div_y + 92), author[:56], fill=muted, font=f_author, anchor="mt")

    draw.text((W // 2, H - 108), "ÁGORA DE LETRAS ULTIMATE · DESIGN BY PLODI", fill=muted, font=f_foot, anchor="mt")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


def generate_wrapped_card_png(counts: dict[str, int], top_books: list[dict[str, Any]], out_path: Path) -> Path:
    """Render a shareable 1080x1350 HD Ágora Wrapped summary PNG."""
    W, H = 1080, 1350
    bg_top = (13, 20, 25)
    bg_bot = (20, 34, 46)
    gold = (200, 174, 120)
    cream = (242, 236, 224)
    muted = (158, 172, 182)
    card_bg = (22, 33, 42)

    img = Image.new("RGB", (W, H), bg_top)
    draw = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        r = int(bg_top[0] * (1 - t) + bg_bot[0] * t)
        g = int(bg_top[1] * (1 - t) + bg_bot[1] * t)
        b = int(bg_top[2] * (1 - t) + bg_bot[2] * t)
        draw.line([(0, y), (W, y)], fill=(r, g, b))

    draw.rectangle([(42, 42), (W - 42, H - 42)], outline=gold, width=3)
    _paste_circular_logo(img, W // 2, 86, 136)

    f_h1 = _load_font(["georgiab.ttf", "segoeuib.ttf"], 48)
    f_sub = _load_font(["segoeui.ttf"], 26)
    f_num = _load_font(["georgiab.ttf", "segoeuib.ttf"], 54)
    f_lbl = _load_font(["segoeui.ttf"], 24)
    f_item = _load_font(["georgia.ttf", "segoeui.ttf"], 28)

    draw.text((W // 2, 246), "ÁGORA WRAPPED", fill=gold, font=f_h1, anchor="mt")
    draw.text((W // 2, 306), "Tu universo lector en PC · Ágora de Letras Ultimate", fill=muted, font=f_sub, anchor="mt")

    mins = int(counts.get("total_seconds", 0)) // 60
    hrs = mins // 60
    time_txt = f"{hrs}h {mins % 60}m" if hrs > 0 else f"{mins} min"

    stats = [
        ("Títulos totales", str(counts.get("total", 0))),
        ("Tiempo de lectura", time_txt),
        ("Terminados", str(counts.get("finished", 0))),
        ("Favoritos ★", str(counts.get("favorites", 0))),
        ("Libros eBooks", str(counts.get("ebooks", 0))),
        ("Cómics & Manga", str(counts.get("comics", 0))),
    ]

    for idx, (label, val) in enumerate(stats):
        col = idx % 2
        row = idx // 2
        x0 = 96 + col * 460
        y0 = 385 + row * 170
        draw.rounded_rectangle([(x0, y0), (x0 + 428, y0 + 146)], radius=18, fill=card_bg, outline=(50, 68, 82), width=2)
        draw.text((x0 + 214, y0 + 30), val, fill=gold, font=f_num, anchor="mt")
        draw.text((x0 + 214, y0 + 98), label, fill=cream, font=f_lbl, anchor="mt")

    # Top books list
    y_list = 925
    draw.text((W // 2, y_list), "LECTURAS DESTACADAS", fill=gold, font=f_sub, anchor="mt")
    y_list += 52
    for b in top_books[:5]:
        stars = " ★" * int(b.get("rating", 0))
        line = f"• {str(b.get('title', ''))[:40]}{stars}"
        draw.text((110, y_list), line, fill=cream, font=f_item, anchor="lt")
        y_list += 48

    draw.text((W // 2, H - 96), "ÁGORA DE LETRAS ULTIMATE v2.0 · DESIGN BY PLODI", fill=muted, font=f_lbl, anchor="mt")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path
