"""Hybrid non-duplicating library scanner and Calibre metadata.db importer."""

from __future__ import annotations

import hashlib
import os
import sqlite3
from pathlib import Path
from typing import Callable

from PIL import Image

from ..version import (
    ALL_SUPPORTED_FORMATS,
    CODE_FORMATS,
    classify_format,
    get_file_extension,
)
from .database import LibraryDatabase
from .settings import get_app_data_dir


ProgressCallback = Callable[[int, int, str], None]


def save_cover_image(image_bytes: bytes, file_path: str) -> str:
    """Save a resized, crisp JPEG thumbnail in the local covers cache and return its path."""
    if not image_bytes:
        return ""
    covers_dir = get_app_data_dir() / "covers"
    covers_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(file_path.encode("utf-8", errors="ignore")).hexdigest()[:16]
    out_path = covers_dir / f"{digest}.jpg"
    try:
        from io import BytesIO
        with Image.open(BytesIO(image_bytes)) as img:
            img = img.convert("RGB")
            img.thumbnail((420, 620), Image.Resampling.LANCZOS)
            img.save(out_path, format="JPEG", quality=88, optimize=True)
        return str(out_path)
    except Exception:
        return ""


def copy_cover_file(src_cover: Path, file_path: str) -> str:
    """Copy and resize an existing cover file (e.g. Calibre cover.jpg) into covers cache."""
    if not src_cover.is_file():
        return ""
    try:
        return save_cover_image(src_cover.read_bytes(), file_path)
    except Exception:
        return ""


def collect_supported_files(
    folder: Path,
    *,
    recursive: bool = True,
    include_code: bool = False,
) -> list[Path]:
    """Collect all supported ebook, comic, PDF, and document files inside folder."""
    allowed = ALL_SUPPORTED_FORMATS if include_code else (ALL_SUPPORTED_FORMATS - CODE_FORMATS)
    found: list[Path] = []
    if not folder.exists():
        return found

    if folder.is_file():
        ext = get_file_extension(folder)
        return [folder] if ext in allowed else []

    if recursive:
        for root, dirs, files in os.walk(folder):
            # Skip hidden/system/build folders
            dirs[:] = [
                d for d in dirs
                if not d.startswith(".") and d.lower() not in {"__pycache__", "node_modules", ".venv"}
            ]
            for name in files:
                p = Path(root) / name
                if get_file_extension(p) in allowed:
                    found.append(p)
    else:
        for p in folder.iterdir():
            if p.is_file() and get_file_extension(p) in allowed:
                found.append(p)
    return found


def import_single_file(db: LibraryDatabase, file_path: Path) -> int | None:
    """Import or update a single file in place without duplicating it."""
    from ..engines.factory import extract_metadata_and_cover

    p = Path(file_path).resolve()
    if not p.is_file():
        return None
    ext = get_file_extension(p)
    if ext not in ALL_SUPPORTED_FORMATS:
        return None

    stat = p.stat()
    meta_res = extract_metadata_and_cover(p)
    cover_path = ""
    if meta_res.cover_bytes:
        cover_path = save_cover_image(meta_res.cover_bytes, str(p))

    book_id = db.upsert_book(
        {
            "file_path": str(p),
            "file_name": p.name,
            "file_size": stat.st_size,
            "file_mtime": int(stat.st_mtime),
            "format": ext,
            "category": classify_format(ext),
            "title": meta_res.title or p.stem,
            "author": meta_res.author or "Autor desconocido",
            "publisher": meta_res.publisher or "",
            "description": meta_res.description or "",
            "language": meta_res.language or "",
            "tags": ", ".join(meta_res.tags) if meta_res.tags else "",
            "series_name": meta_res.series_name or "",
            "series_index": meta_res.series_index or 0.0,
            "page_count": meta_res.page_count or 0,
            "cover_path": cover_path,
        }
    )
    return book_id


def scan_folder_hybrid(
    db: LibraryDatabase,
    folder: Path,
    *,
    recursive: bool = True,
    include_code: bool = False,
    progress_cb: ProgressCallback | None = None,
) -> dict[str, int]:
    """Link folder and index all supported books/comics/documents without copying files."""
    folder = Path(folder).resolve()
    is_calibre = (folder / "metadata.db").is_file()
    if is_calibre:
        return import_calibre_library(db, folder, progress_cb=progress_cb)

    db.add_linked_folder(str(folder), label=folder.name, is_calibre=False)
    files = collect_supported_files(folder, recursive=recursive, include_code=include_code)
    total = len(files)
    imported = 0
    errors = 0

    for idx, fp in enumerate(files, start=1):
        if progress_cb:
            progress_cb(idx, total, fp.name)
        try:
            if import_single_file(db, fp) is not None:
                imported += 1
        except Exception:
            errors += 1

    db.mark_folder_scanned(str(folder))
    return {"total": total, "imported": imported, "errors": errors, "calibre": 0}


def import_calibre_library(
    db: LibraryDatabase,
    calibre_dir: Path,
    *,
    progress_cb: ProgressCallback | None = None,
) -> dict[str, int]:
    """Import an existing Calibre library directly via its `metadata.db` without copying files."""
    calibre_dir = Path(calibre_dir).resolve()
    meta_db = calibre_dir / "metadata.db"
    if not meta_db.is_file():
        raise FileNotFoundError(f"No se encontró metadata.db en {calibre_dir}")

    db.add_linked_folder(str(calibre_dir), label=f"Calibre · {calibre_dir.name}", is_calibre=True)

    # Open Calibre DB read-only
    conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT
                b.id,
                b.title,
                b.path,
                b.series_index,
                COALESCE(c.text, '') AS description,
                (SELECT GROUP_CONCAT(a.name, ', ')
                 FROM authors a JOIN books_authors_link bal ON bal.author = a.id
                 WHERE bal.book = b.id) AS authors,
                (SELECT s.name
                 FROM series s JOIN books_series_link bsl ON bsl.series = s.id
                 WHERE bsl.book = b.id LIMIT 1) AS series_name,
                (SELECT p.name
                 FROM publishers p JOIN books_publishers_link bpl ON bpl.publisher = p.id
                 WHERE bpl.book = b.id LIMIT 1) AS publisher,
                (SELECT GROUP_CONCAT(t.name, ', ')
                 FROM tags t JOIN books_tags_link btl ON btl.tag = t.id
                 WHERE btl.book = b.id) AS tags,
                (SELECT r.rating
                 FROM ratings r JOIN books_ratings_link brl ON brl.rating = r.id
                 WHERE brl.book = b.id LIMIT 1) AS rating,
                (SELECT d.name || '.' || LOWER(d.format)
                 FROM data d WHERE d.book = b.id
                 ORDER BY CASE LOWER(d.format)
                    WHEN 'epub' THEN 1
                    WHEN 'cbz' THEN 2
                    WHEN 'cbr' THEN 3
                    WHEN 'pdf' THEN 4
                    WHEN 'azw3' THEN 5
                    WHEN 'mobi' THEN 6
                    WHEN 'fb2' THEN 7
                    ELSE 9 END
                 LIMIT 1) AS best_file
            FROM books b
            LEFT JOIN comments c ON c.book = b.id
            """
        ).fetchall()

        total = len(rows)
        imported = 0
        errors = 0

        for idx, r in enumerate(rows, start=1):
            title = r["title"] or "Sin título"
            if progress_cb:
                progress_cb(idx, total, title)
            try:
                rel_dir = Path(r["path"])
                book_folder = calibre_dir / rel_dir
                best_file = r["best_file"]
                if not best_file:
                    continue
                target_file = (book_folder / best_file).resolve()
                if not target_file.is_file():
                    continue
                ext = get_file_extension(target_file)
                if ext not in ALL_SUPPORTED_FORMATS:
                    continue

                stat = target_file.stat()
                cover_path = copy_cover_file(book_folder / "cover.jpg", str(target_file))
                # Calibre stores ratings as 0..10 (2 per star)
                cal_rating = int(r["rating"] or 0)
                stars = max(0, min(5, round(cal_rating / 2)))

                # Strip HTML tags from Calibre comments lightly
                desc = r["description"] or ""
                if "<" in desc and ">" in desc:
                    from bs4 import BeautifulSoup
                    desc = BeautifulSoup(desc, "html.parser").get_text("\n", strip=True)

                bid = db.upsert_book(
                    {
                        "file_path": str(target_file),
                        "file_name": target_file.name,
                        "file_size": stat.st_size,
                        "file_mtime": int(stat.st_mtime),
                        "format": ext,
                        "category": classify_format(ext),
                        "title": title,
                        "author": r["authors"] or "Autor desconocido",
                        "publisher": r["publisher"] or "",
                        "description": desc,
                        "tags": r["tags"] or "",
                        "series_name": r["series_name"] or "",
                        "series_index": float(r["series_index"] or 0.0),
                        "cover_path": cover_path,
                    }
                )
                if stars > 0:
                    db.update_book_metadata(bid, {"rating": stars})
                imported += 1
            except Exception:
                errors += 1

        db.mark_folder_scanned(str(calibre_dir))
        return {"total": total, "imported": imported, "errors": errors, "calibre": 1}
    finally:
        conn.close()
