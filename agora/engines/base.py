"""Unified abstractions for reflowable and fixed-page reading engines."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class MetadataResult:
    title: str = ""
    author: str = ""
    publisher: str = ""
    description: str = ""
    language: str = ""
    series_name: str = ""
    series_index: float = 0.0
    tags: list[str] = field(default_factory=list)
    page_count: int = 0
    cover_bytes: bytes = b""


@dataclass
class ChapterInfo:
    index: int
    title: str
    page_index: int = 0  # Used by paged documents (PDF/Comics) or spine index
    level: int = 0
    anchor: str = ""     # Optional HTML fragment ID (#id) inside chapter


@dataclass
class SearchHit:
    chapter_index: int
    page_index: int
    label: str
    snippet: str


class BaseEngine:
    """Common interface for all reading engines."""

    mode: str = "reflowable"  # 'reflowable' | 'paged'

    def __init__(self, file_path: Path):
        self.file_path = Path(file_path)
        self.metadata = MetadataResult(title=self.file_path.stem)

    def open(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass

    def get_toc(self) -> list[ChapterInfo]:
        return []

    # --- Reflowable API ---
    def get_chapter_count(self) -> int:
        return 0

    def get_chapter_html(self, chapter_index: int) -> str:
        return ""

    def get_chapter_title(self, chapter_index: int) -> str:
        toc = self.get_toc()
        if 0 <= chapter_index < len(toc):
            return toc[chapter_index].title
        return f"Capítulo {chapter_index + 1}"

    # --- Paged API (PDF, XPS, Comics) ---
    def get_page_count(self) -> int:
        return 0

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
        """Return PNG/JPEG bytes for the requested page."""
        return b""

    def get_page_text(self, page_index: int) -> str:
        return ""

    # --- Search ---
    def search(self, query: str, max_hits: int = 100) -> list[SearchHit]:
        return []

    def get_info_summary(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "chapters": self.get_chapter_count(),
            "pages": self.get_page_count(),
            "title": self.metadata.title,
            "author": self.metadata.author,
        }
