"""Dedicated Comic & Manga Pro engine for CBR, CBZ, CB7, CBT, and image folders."""

from __future__ import annotations

from collections import OrderedDict
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image

from .archive_utils import ComicArchive
from .base import BaseEngine, ChapterInfo, MetadataResult
from .pdf_engine import apply_image_filters


class ComicEngine(BaseEngine):
    """High-performance comic & manga reader engine with LRU cache and ComicInfo.xml support."""

    mode = "paged"

    def __init__(self, file_path: Path, preferred_tool: str = ""):
        super().__init__(file_path)
        self._archive = ComicArchive(file_path, preferred_tool=preferred_tool)
        self._raw_cache: OrderedDict[int, bytes] = OrderedDict()
        self._max_cache = 12

    def open(self) -> None:
        self._archive.open()
        meta = MetadataResult(
            title=self.file_path.stem.replace("_", " "),
            author="Autor desconocido",
            page_count=len(self._archive.entries),
        )
        # Optional ComicInfo.xml inside CBZ archives
        if self._archive._zip is not None:
            for name in self._archive._zip.namelist():
                if name.lower().endswith("comicinfo.xml"):
                    try:
                        self._parse_comic_info(self._archive._zip.read(name), meta)
                    except Exception:
                        pass
                    break
        self.metadata = meta

    def _parse_comic_info(self, xml_bytes: bytes, meta: MetadataResult) -> None:
        root = ET.fromstring(xml_bytes)

        def get_text(tag: str) -> str:
            el = root.find(tag)
            return (el.text or "").strip() if el is not None and el.text else ""

        title = get_text("Title")
        series = get_text("Series")
        number = get_text("Number")
        writer = get_text("Writer") or get_text("Penciller")
        publisher = get_text("Publisher")
        summary = get_text("Summary")
        genre = get_text("Genre")

        if series and number:
            meta.series_name = series
            try:
                meta.series_index = float(number)
            except ValueError:
                pass
            meta.title = title or f"{series} #{number}"
        elif title:
            meta.title = title
        elif series:
            meta.title = series

        if writer:
            meta.author = writer
        if publisher:
            meta.publisher = publisher
        if summary:
            meta.description = summary
        if genre:
            meta.tags = [g.strip() for g in genre.split(",") if g.strip()]

    def close(self) -> None:
        self._raw_cache.clear()
        self._archive.close()

    def get_page_count(self) -> int:
        return len(self._archive.entries)

    def get_toc(self) -> list[ChapterInfo]:
        n = len(self._archive.entries)
        return [
            ChapterInfo(index=i, title=f"Página {i + 1}", page_index=i)
            for i in range(n)
        ]

    def _read_raw(self, page_index: int) -> bytes:
        if page_index in self._raw_cache:
            self._raw_cache.move_to_end(page_index)
            return self._raw_cache[page_index]
        raw = self._archive.read_entry(page_index)
        if raw:
            self._raw_cache[page_index] = raw
            while len(self._raw_cache) > self._max_cache:
                self._raw_cache.popitem(last=False)
        return raw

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
        raw = self._read_raw(page_index)
        if not raw:
            return b""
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
        if not self._archive.entries:
            return b""
        raw = self._archive.read_entry(0)
        if not raw:
            return b""
        try:
            with Image.open(BytesIO(raw)) as img:
                img = img.convert("RGB")
                img.thumbnail((420, 620), Image.Resampling.LANCZOS)
                out = BytesIO()
                img.save(out, format="JPEG", quality=88)
                return out.getvalue()
        except Exception:
            return raw
