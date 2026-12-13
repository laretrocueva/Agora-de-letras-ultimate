"""High-speed PyMuPDF engine for PDF, XPS, OXPS, and SVG documents."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pymupdf as fitz  # PyMuPDF
from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps

from .base import BaseEngine, ChapterInfo, MetadataResult, SearchHit


def apply_image_filters(
    raw_bytes: bytes,
    *,
    brightness: float = 1.0,
    contrast: float = 1.0,
    gamma: float = 1.0,
    sharpen: bool = False,
    invert: bool = False,
    auto_crop: bool = False,
) -> bytes:
    """Apply optional visual enhancements (auto-crop white margins, brightness, contrast, gamma, sharpen, invert)."""
    needs_fx = (
        abs(brightness - 1.0) > 0.02
        or abs(contrast - 1.0) > 0.02
        or abs(gamma - 1.0) > 0.02
        or sharpen
        or invert
        or auto_crop
    )
    if not needs_fx:
        return raw_bytes

    with Image.open(BytesIO(raw_bytes)) as img:
        img = img.convert("RGB")
        if auto_crop:
            bg = Image.new("RGB", img.size, img.getpixel((2, 2)) if img.width > 4 and img.height > 4 else (255, 255, 255))
            diff = ImageChops.difference(img, bg).convert("L")
            # Ignore faint scanner noise (< 18)
            diff = diff.point(lambda x: 255 if x > 18 else 0)
            bbox = diff.getbbox()
            if bbox:
                pad = 12
                x0 = max(0, bbox[0] - pad)
                y0 = max(0, bbox[1] - pad)
                x1 = min(img.width, bbox[2] + pad)
                y1 = min(img.height, bbox[3] + pad)
                if (x1 - x0) > img.width * 0.25 and (y1 - y0) > img.height * 0.25:
                    img = img.crop((x0, y0, x1, y1))
        if invert:
            img = ImageOps.invert(img)
        if abs(brightness - 1.0) > 0.02:
            img = ImageEnhance.Brightness(img).enhance(brightness)
        if abs(contrast - 1.0) > 0.02:
            img = ImageEnhance.Contrast(img).enhance(contrast)
        if abs(gamma - 1.0) > 0.02:
            inv_g = 1.0 / max(0.2, gamma)
            lut = [int(((i / 255.0) ** inv_g) * 255.0 + 0.5) for i in range(256)]
            img = img.point(lut * 3)
        if sharpen:
            img = img.filter(ImageFilter.SHARPEN)
        out = BytesIO()
        img.save(out, format="PNG")
        return out.getvalue()


class PdfEngine(BaseEngine):
    """PyMuPDF-powered paged engine for PDF, XPS, OXPS, SVG."""

    mode = "paged"

    def __init__(self, file_path: Path):
        super().__init__(file_path)
        self._doc: fitz.Document | None = None
        self._toc: list[ChapterInfo] = []

    def open(self) -> None:
        self._doc = fitz.open(str(self.file_path))
        meta = self._doc.metadata or {}
        self.metadata = MetadataResult(
            title=(meta.get("title") or "").strip() or self.file_path.stem,
            author=(meta.get("author") or "").strip() or "Autor desconocido",
            publisher=(meta.get("producer") or meta.get("creator") or "").strip(),
            description=(meta.get("subject") or "").strip(),
            tags=[t.strip() for t in (meta.get("keywords") or "").split(",") if t.strip()],
            page_count=len(self._doc),
        )
        raw_toc = self._doc.get_toc(simple=True) or []
        self._toc = []
        for idx, item in enumerate(raw_toc):
            level, title, page_1based = item[0], item[1], item[2]
            self._toc.append(
                ChapterInfo(
                    index=idx,
                    title=str(title).strip() or f"Sección {idx + 1}",
                    page_index=max(0, int(page_1based) - 1),
                    level=max(0, int(level) - 1),
                )
            )
        if not self._toc and len(self._doc) > 0:
            # Synthesize page markers every 10 pages for easy jump
            step = 1 if len(self._doc) <= 30 else 10
            for p in range(0, len(self._doc), step):
                self._toc.append(ChapterInfo(index=len(self._toc), title=f"Página {p + 1}", page_index=p))

    def close(self) -> None:
        if self._doc is not None:
            try:
                self._doc.close()
            except Exception:
                pass
            self._doc = None

    def get_toc(self) -> list[ChapterInfo]:
        return self._toc

    def get_page_count(self) -> int:
        return len(self._doc) if self._doc is not None else 0

    def render_page_bytes(
        self,
        page_index: int,
        *,
        dpi: int = 160,
        zoom: float = 1.0,
        brightness: float = 1.0,
        contrast: float = 1.0,
        gamma: float = 1.0,
        sharpen: bool = False,
        invert: bool = False,
        auto_crop: bool = False,
    ) -> bytes:
        if self._doc is None or page_index < 0 or page_index >= len(self._doc):
            return b""
        page = self._doc[page_index]
        scale = max(0.3, min(4.5, (dpi / 72.0) * zoom))
        mat = fitz.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        raw = pix.tobytes("png")
        return apply_image_filters(
            raw,
            brightness=brightness,
            contrast=contrast,
            gamma=gamma,
            sharpen=sharpen,
            invert=invert,
            auto_crop=auto_crop,
        )

    def render_cover_bytes(self) -> bytes:
        if self._doc is None or len(self._doc) == 0:
            return b""
        page = self._doc[0]
        pix = page.get_pixmap(matrix=fitz.Matrix(1.2, 1.2), alpha=False)
        return pix.tobytes("jpeg")

    def get_page_text(self, page_index: int) -> str:
        if self._doc is None or page_index < 0 or page_index >= len(self._doc):
            return ""
        return self._doc[page_index].get_text("text") or ""

    def search(self, query: str, max_hits: int = 120) -> list[SearchHit]:
        hits: list[SearchHit] = []
        q = query.strip()
        if not q or self._doc is None:
            return hits
        q_low = q.lower()
        for pno in range(len(self._doc)):
            if len(hits) >= max_hits:
                break
            text = self._doc[pno].get_text("text") or ""
            idx = text.lower().find(q_low)
            if idx != -1:
                start = max(0, idx - 55)
                end = min(len(text), idx + len(q) + 75)
                snippet = " ".join(text[start:end].split())
                hits.append(
                    SearchHit(
                        chapter_index=0,
                        page_index=pno,
                        label=f"Página {pno + 1}",
                        snippet=f"…{snippet}…",
                    )
                )
        return hits
