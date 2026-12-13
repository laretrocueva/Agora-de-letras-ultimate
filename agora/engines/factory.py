"""Format router, universal metadata/cover extractor, and Calibre format converter."""

from __future__ import annotations

import subprocess
from pathlib import Path

from ..version import COMIC_FORMATS, get_file_extension
from .base import BaseEngine, MetadataResult
from .comic_engine import ComicEngine
from .doc_engine import UniversalDocEngine
from .epub_engine import EpubEngine, Fb2Engine, MobiEngine
from .pdf_engine import PdfEngine


def create_engine(
    file_path: Path | str,
    *,
    archive_tool_path: str = "",
    calibre_convert_path: str = "",
) -> BaseEngine:
    """Instantiate and open the optimal engine for any supported book, comic, or document."""
    p = Path(file_path)
    ext = get_file_extension(p)

    engine: BaseEngine
    if ext in COMIC_FORMATS or p.is_dir():
        engine = ComicEngine(p, preferred_tool=archive_tool_path)
    elif ext in ("pdf", "xps", "oxps", "svg"):
        engine = PdfEngine(p)
    elif ext == "epub":
        engine = EpubEngine(p)
    elif ext in ("mobi", "azw", "azw3", "kf8", "prc"):
        engine = MobiEngine(p)
    elif ext in ("fb2", "fb2.zip"):
        engine = Fb2Engine(p)
    else:
        engine = UniversalDocEngine(p, calibre_convert_path=calibre_convert_path)

    engine.open()
    return engine


def extract_metadata_and_cover(
    file_path: Path | str,
    *,
    archive_tool_path: str = "",
    calibre_convert_path: str = "",
) -> MetadataResult:
    """Fast metadata + cover thumbnail extractor used during library scanning."""
    p = Path(file_path)
    ext = get_file_extension(p)
    fallback = MetadataResult(title=p.stem.replace("_", " "), author="Autor desconocido")

    try:
        if ext in ("pdf", "xps", "oxps", "svg"):
            eng = PdfEngine(p)
            eng.open()
            meta = eng.metadata
            meta.cover_bytes = eng.render_cover_bytes()
            eng.close()
            return meta

        if ext in COMIC_FORMATS:
            eng = ComicEngine(p, preferred_tool=archive_tool_path)
            eng.open()
            meta = eng.metadata
            meta.cover_bytes = eng.render_cover_bytes()
            eng.close()
            return meta

        if ext == "epub":
            eng = EpubEngine(p)
            eng.open()
            meta = eng.metadata
            eng.close()
            return meta

        if ext in ("fb2", "fb2.zip"):
            eng = Fb2Engine(p)
            eng.open()
            meta = eng.metadata
            eng.close()
            return meta

        if ext in ("mobi", "azw", "azw3", "kf8", "prc"):
            eng = MobiEngine(p)
            eng.open()
            meta = eng.metadata
            eng.close()
            return meta

        if ext in ("docx", "pptx"):
            eng = UniversalDocEngine(p, calibre_convert_path=calibre_convert_path)
            eng.open()
            meta = eng.metadata
            eng.close()
            return meta

        return fallback
    except Exception:
        return fallback


def convert_document_calibre(
    source_path: Path | str,
    target_path: Path | str,
    calibre_convert_path: str,
) -> tuple[bool, str]:
    """Convert any book/document format using Calibre's ebook-convert CLI."""
    if not calibre_convert_path or not Path(calibre_convert_path).is_file():
        return False, "No se encontró ebook-convert.exe. Configura Calibre en Ajustes."

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        res = subprocess.run(
            [calibre_convert_path, str(source_path), str(target_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
            timeout=240,
        )
        if res.returncode == 0 and Path(target_path).is_file():
            return True, f"Conversión completada: {Path(target_path).name}"
        return False, (res.stderr or res.stdout or "Error desconocido durante la conversión.")[-600:]
    except Exception as exc:
        return False, str(exc)
