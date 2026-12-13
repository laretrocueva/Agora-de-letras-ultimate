"""Global Full-Text Search (SQLite FTS5) indexer across all books & documents."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from bs4 import BeautifulSoup

from ..engines.factory import create_engine
from .database import LibraryDatabase


def index_single_book_fts(
    db: LibraryDatabase,
    book: dict,
    *,
    calibre_convert_path: str = "",
) -> int:
    """Extract plain text from a book/PDF/document and index it into SQLite FTS5."""
    bid = int(book["id"])
    fp = Path(book["file_path"])
    if not fp.is_file() or book.get("category") == "comic":
        return 0

    eng = create_engine(fp, calibre_convert_path=calibre_convert_path)
    chunks: list[tuple[int, str, str]] = []
    try:
        if eng.mode == "reflowable":
            n = eng.get_chapter_count()
            for i in range(n):
                raw_html = eng.get_chapter_html(i)
                plain = BeautifulSoup(raw_html, "html.parser").get_text(" ", strip=True)
                if plain:
                    chunks.append((i, eng.get_chapter_title(i), plain))
        else:
            n = min(eng.get_page_count(), 600)
            for p in range(n):
                txt = eng.get_page_text(p).strip()
                if txt:
                    chunks.append((p, f"Página {p + 1}", txt))
    finally:
        eng.close()

    if chunks:
        db.index_book_fts_chunks(bid, chunks)
    return len(chunks)


def index_library_fts(
    db: LibraryDatabase,
    *,
    only_unindexed: bool = True,
    calibre_convert_path: str = "",
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> dict[str, int]:
    """Index all readable books/PDFs/documents in the library into FTS5."""
    books = [b for b in db.list_books(sort_by="title") if b.get("category") != "comic"]
    already = db.get_fts_indexed_book_ids() if only_unindexed else set()
    targets = [b for b in books if int(b["id"]) not in already]
    total = len(targets)
    indexed = 0
    errors = 0

    for i, b in enumerate(targets, start=1):
        if progress_cb:
            progress_cb(i, total, b["title"])
        try:
            if index_single_book_fts(db, b, calibre_convert_path=calibre_convert_path) > 0:
                indexed += 1
        except Exception:
            errors += 1
    return {"total": total, "indexed": indexed, "errors": errors}
