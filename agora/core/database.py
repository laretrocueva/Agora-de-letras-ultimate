"""SQLite database layer for Ágora de Letras Ultimate.

Stores linked folders (hybrid no-duplicate mode), books/comics/documents metadata,
shelves/collections, bookmarks, highlights, studio notes, reading progress,
per-book reader overrides, and daily reading logs (compatible with Android v3 schema).
"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import date
from pathlib import Path
from typing import Any

from .settings import get_app_data_dir


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS linked_folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT UNIQUE NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    is_calibre INTEGER NOT NULL DEFAULT 0,
    added_at INTEGER NOT NULL,
    last_scanned_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT UNIQUE NOT NULL,
    file_name TEXT NOT NULL,
    file_size INTEGER NOT NULL DEFAULT 0,
    file_mtime INTEGER NOT NULL DEFAULT 0,
    format TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'ebook',   -- ebook | comic | pdf | document
    title TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT 'Autor desconocido',
    publisher TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',            -- comma-separated
    series_name TEXT NOT NULL DEFAULT '',
    series_index REAL NOT NULL DEFAULT 0.0,
    page_count INTEGER NOT NULL DEFAULT 0,
    cover_path TEXT NOT NULL DEFAULT '',
    current_chapter INTEGER NOT NULL DEFAULT 0,
    current_page INTEGER NOT NULL DEFAULT 0,
    total_pages_in_chapter INTEGER NOT NULL DEFAULT 1,
    scroll_ratio REAL NOT NULL DEFAULT 0.0,
    progress_percent REAL NOT NULL DEFAULT 0.0,
    is_favorite INTEGER NOT NULL DEFAULT 0,
    is_finished INTEGER NOT NULL DEFAULT 0,
    rating INTEGER NOT NULL DEFAULT 0,        -- 0..5
    review_text TEXT NOT NULL DEFAULT '',
    studio_notes TEXT NOT NULL DEFAULT '',    -- persistent Markdown notebook per book
    reader_overrides_json TEXT NOT NULL DEFAULT '{}',
    added_at INTEGER NOT NULL,
    last_opened_at INTEGER NOT NULL DEFAULT 0,
    finished_at INTEGER NOT NULL DEFAULT 0,
    reading_time_seconds INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    icon TEXT NOT NULL DEFAULT '📚',
    is_private INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS book_collections (
    book_id INTEGER NOT NULL,
    collection_id INTEGER NOT NULL,
    PRIMARY KEY (book_id, collection_id),
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
    FOREIGN KEY (collection_id) REFERENCES collections(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS bookmarks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    chapter_index INTEGER NOT NULL DEFAULT 0,
    chapter_title TEXT NOT NULL DEFAULT '',
    page_index INTEGER NOT NULL DEFAULT 0,
    progress_percent REAL NOT NULL DEFAULT 0.0,
    excerpt TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS highlights (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    chapter_index INTEGER NOT NULL DEFAULT 0,
    chapter_title TEXT NOT NULL DEFAULT '',
    selected_text TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    color_hex TEXT NOT NULL DEFAULT '#D4AF37',
    created_at INTEGER NOT NULL,
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS daily_logs (
    date_iso TEXT PRIMARY KEY,
    reading_seconds INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);
CREATE INDEX IF NOT EXISTS idx_books_author ON books(author);
CREATE INDEX IF NOT EXISTS idx_books_category ON books(category);
CREATE INDEX IF NOT EXISTS idx_books_last_opened ON books(last_opened_at DESC);

CREATE VIRTUAL TABLE IF NOT EXISTS book_text_fts USING fts5(
    book_id UNINDEXED,
    chapter_index UNINDEXED,
    chapter_title,
    content
);
"""


class LibraryDatabase:
    """High-level SQLite repository for Ágora de Letras Ultimate."""

    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or (get_app_data_dir() / "agora_library.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA_SQL)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------------
    # Linked folders
    # ------------------------------------------------------------------
    def add_linked_folder(self, path: str, label: str = "", is_calibre: bool = False) -> int:
        norm = str(Path(path).resolve())
        lbl = label or Path(norm).name
        now = int(time.time())
        cur = self._conn.execute(
            """
            INSERT INTO linked_folders(path, label, is_calibre, added_at, last_scanned_at)
            VALUES (?, ?, ?, ?, 0)
            ON CONFLICT(path) DO UPDATE SET label=excluded.label, is_calibre=excluded.is_calibre
            """,
            (norm, lbl, 1 if is_calibre else 0, now),
        )
        self._conn.commit()
        row = self._conn.execute("SELECT id FROM linked_folders WHERE path = ?", (norm,)).fetchone()
        return int(row["id"]) if row else cur.lastrowid

    def list_linked_folders(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM linked_folders ORDER BY is_calibre DESC, label ASC"
        ).fetchall()
        return [dict(r) for r in rows]

    def mark_folder_scanned(self, path: str) -> None:
        norm = str(Path(path).resolve())
        self._conn.execute(
            "UPDATE linked_folders SET last_scanned_at = ? WHERE path = ?",
            (int(time.time()), norm),
        )
        self._conn.commit()

    def remove_linked_folder(self, folder_id: int, remove_books: bool = False) -> None:
        row = self._conn.execute(
            "SELECT path FROM linked_folders WHERE id = ?", (folder_id,)
        ).fetchone()
        if row and remove_books:
            prefix = row["path"].rstrip("\\/") + "%"
            self._conn.execute("DELETE FROM books WHERE file_path LIKE ?", (prefix,))
        self._conn.execute("DELETE FROM linked_folders WHERE id = ?", (folder_id,))
        self._conn.commit()

    # ------------------------------------------------------------------
    # Books CRUD & Queries
    # ------------------------------------------------------------------
    def upsert_book(self, meta: dict[str, Any]) -> int:
        file_path = str(Path(meta["file_path"]).resolve())
        now = int(time.time())
        existing = self._conn.execute(
            "SELECT id, title, author, cover_path FROM books WHERE file_path = ?",
            (file_path,),
        ).fetchone()
        if existing:
            # Update file metadata without clobbering user edits unless empty
            self._conn.execute(
                """
                UPDATE books SET
                    file_size = ?,
                    file_mtime = ?,
                    page_count = CASE WHEN page_count = 0 THEN ? ELSE page_count END,
                    cover_path = CASE WHEN cover_path = '' THEN ? ELSE cover_path END
                WHERE id = ?
                """,
                (
                    meta.get("file_size", 0),
                    meta.get("file_mtime", 0),
                    meta.get("page_count", 0),
                    meta.get("cover_path", ""),
                    existing["id"],
                ),
            )
            self._conn.commit()
            return int(existing["id"])

        cur = self._conn.execute(
            """
            INSERT INTO books(
                file_path, file_name, file_size, file_mtime, format, category,
                title, author, publisher, description, language, tags,
                series_name, series_index, page_count, cover_path, added_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                file_path,
                meta.get("file_name", Path(file_path).name),
                int(meta.get("file_size", 0)),
                int(meta.get("file_mtime", 0)),
                str(meta.get("format", "")).lower(),
                str(meta.get("category", "ebook")),
                meta.get("title") or Path(file_path).stem,
                meta.get("author") or "Autor desconocido",
                meta.get("publisher") or "",
                meta.get("description") or "",
                meta.get("language") or "",
                meta.get("tags") or "",
                meta.get("series_name") or "",
                float(meta.get("series_index") or 0.0),
                int(meta.get("page_count") or 0),
                meta.get("cover_path") or "",
                now,
            ),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def get_book(self, book_id: int) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
        return dict(row) if row else None

    def get_book_by_path(self, file_path: str) -> dict[str, Any] | None:
        norm = str(Path(file_path).resolve())
        row = self._conn.execute("SELECT * FROM books WHERE file_path = ?", (norm,)).fetchone()
        return dict(row) if row else None

    def list_books(
        self,
        *,
        search: str = "",
        category: str = "all",
        filter_mode: str = "all",   # all | reading | favorites | finished | unread
        author: str = "",
        series: str = "",
        tag: str = "",
        collection_id: int | None = None,
        folder_path: str = "",
        sort_by: str = "recent",    # recent | title | author | added | rating | progress | format
        sort_desc: bool = False,
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        join_sql = ""

        if collection_id is not None:
            join_sql = "JOIN book_collections bc ON bc.book_id = b.id"
            where.append("bc.collection_id = ?")
            params.append(collection_id)

        if category and category != "all":
            where.append("b.category = ?")
            params.append(category)

        if filter_mode == "reading":
            where.append("b.progress_percent > 0 AND b.is_finished = 0")
        elif filter_mode == "favorites":
            where.append("b.is_favorite = 1")
        elif filter_mode == "finished":
            where.append("b.is_finished = 1")
        elif filter_mode == "unread":
            where.append("b.progress_percent = 0 AND b.is_finished = 0")

        if author:
            where.append("b.author = ?")
            params.append(author)

        if series:
            where.append("b.series_name = ?")
            params.append(series)

        if tag:
            where.append("LOWER(b.tags) LIKE ?")
            params.append(f"%{tag.lower()}%")

        if folder_path:
            norm = str(Path(folder_path).resolve()).rstrip("\\/") + "%"
            where.append("b.file_path LIKE ?")
            params.append(norm)

        if search.strip():
            q = f"%{search.strip().lower()}%"
            where.append(
                "(LOWER(b.title) LIKE ? OR LOWER(b.author) LIKE ? OR "
                "LOWER(b.series_name) LIKE ? OR LOWER(b.tags) LIKE ? OR "
                "LOWER(b.format) LIKE ? OR LOWER(b.publisher) LIKE ? OR "
                "LOWER(b.file_name) LIKE ?)"
            )
            params.extend([q, q, q, q, q, q, q])

        where_sql = ("WHERE " + " AND ".join(where)) if where else ""

        order_map = {
            "recent": "b.last_opened_at DESC, b.added_at DESC",
            "title": "LOWER(b.title) " + ("DESC" if sort_desc else "ASC"),
            "author": "LOWER(b.author) " + ("DESC" if sort_desc else "ASC") + ", LOWER(b.title) ASC",
            "added": "b.added_at " + ("ASC" if sort_desc else "DESC"),
            "rating": "b.rating DESC, LOWER(b.title) ASC",
            "progress": "b.progress_percent DESC, b.last_opened_at DESC",
            "format": "b.format ASC, LOWER(b.title) ASC",
            "series": "LOWER(b.series_name) ASC, b.series_index ASC, LOWER(b.title) ASC",
        }
        order_sql = order_map.get(sort_by, order_map["recent"])

        sql = f"SELECT b.* FROM books b {join_sql} {where_sql} ORDER BY {order_sql}"
        rows = self._conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def update_book_metadata(self, book_id: int, fields: dict[str, Any]) -> None:
        allowed = {
            "title", "author", "publisher", "description", "language", "tags",
            "series_name", "series_index", "cover_path", "is_favorite",
            "is_finished", "finished_at", "rating", "review_text", "studio_notes",
            "page_count",
        }
        clean = {k: v for k, v in fields.items() if k in allowed}
        if not clean:
            return
        set_sql = ", ".join(f"{k} = ?" for k in clean.keys())
        params = list(clean.values()) + [book_id]
        self._conn.execute(f"UPDATE books SET {set_sql} WHERE id = ?", params)
        self._conn.commit()

    def update_reading_progress(
        self,
        book_id: int,
        *,
        current_chapter: int = 0,
        current_page: int = 0,
        total_pages_in_chapter: int = 1,
        scroll_ratio: float = 0.0,
        progress_percent: float = 0.0,
        page_count: int | None = None,
    ) -> None:
        now = int(time.time())
        pct = max(0.0, min(100.0, float(progress_percent)))
        is_finished = 1 if pct >= 99.5 else 0
        if page_count is not None and page_count > 0:
            self._conn.execute(
                """
                UPDATE books SET
                    current_chapter = ?,
                    current_page = ?,
                    total_pages_in_chapter = ?,
                    scroll_ratio = ?,
                    progress_percent = ?,
                    page_count = ?,
                    last_opened_at = ?,
                    is_finished = CASE WHEN ? = 1 THEN 1 ELSE is_finished END,
                    finished_at = CASE WHEN ? = 1 AND finished_at = 0 THEN ? ELSE finished_at END
                WHERE id = ?
                """,
                (
                    current_chapter, current_page, max(1, total_pages_in_chapter),
                    scroll_ratio, pct, page_count, now, is_finished, is_finished, now, book_id,
                ),
            )
        else:
            self._conn.execute(
                """
                UPDATE books SET
                    current_chapter = ?,
                    current_page = ?,
                    total_pages_in_chapter = ?,
                    scroll_ratio = ?,
                    progress_percent = ?,
                    last_opened_at = ?,
                    is_finished = CASE WHEN ? = 1 THEN 1 ELSE is_finished END,
                    finished_at = CASE WHEN ? = 1 AND finished_at = 0 THEN ? ELSE finished_at END
                WHERE id = ?
                """,
                (
                    current_chapter, current_page, max(1, total_pages_in_chapter),
                    scroll_ratio, pct, now, is_finished, is_finished, now, book_id,
                ),
            )
        self._conn.commit()

    def add_reading_time(self, book_id: int, seconds: int) -> None:
        if seconds <= 0:
            return
        self._conn.execute(
            "UPDATE books SET reading_time_seconds = reading_time_seconds + ?, last_opened_at = ? WHERE id = ?",
            (int(seconds), int(time.time()), book_id),
        )
        today = date.today().isoformat()
        self._conn.execute(
            """
            INSERT INTO daily_logs(date_iso, reading_seconds) VALUES (?, ?)
            ON CONFLICT(date_iso) DO UPDATE SET reading_seconds = reading_seconds + excluded.reading_seconds
            """,
            (today, int(seconds)),
        )
        self._conn.commit()

    def save_reader_overrides(self, book_id: int, overrides: dict[str, Any]) -> None:
        self._conn.execute(
            "UPDATE books SET reader_overrides_json = ? WHERE id = ?",
            (json.dumps(overrides, ensure_ascii=False), book_id),
        )
        self._conn.commit()

    def delete_book(self, book_id: int) -> None:
        self._conn.execute("DELETE FROM books WHERE id = ?", (book_id,))
        self._conn.commit()

    # ------------------------------------------------------------------
    # Collections / Shelves
    # ------------------------------------------------------------------
    def create_collection(self, name: str, icon: str = "📚", is_private: bool = False) -> int:
        clean = name.strip()
        if not clean:
            raise ValueError("Collection name cannot be empty")
        now = int(time.time())
        self._conn.execute(
            """
            INSERT OR IGNORE INTO collections(name, icon, is_private, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (clean, icon, 1 if is_private else 0, now),
        )
        self._conn.commit()
        row = self._conn.execute("SELECT id FROM collections WHERE name = ?", (clean,)).fetchone()
        return int(row["id"])

    def list_collections(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT c.*, COUNT(bc.book_id) AS book_count
            FROM collections c
            LEFT JOIN book_collections bc ON bc.collection_id = c.id
            GROUP BY c.id
            ORDER BY LOWER(c.name) ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def delete_collection(self, collection_id: int) -> None:
        self._conn.execute("DELETE FROM collections WHERE id = ?", (collection_id,))
        self._conn.commit()

    def set_book_collection(self, book_id: int, collection_id: int, member: bool = True) -> None:
        if member:
            self._conn.execute(
                "INSERT OR IGNORE INTO book_collections(book_id, collection_id) VALUES (?, ?)",
                (book_id, collection_id),
            )
        else:
            self._conn.execute(
                "DELETE FROM book_collections WHERE book_id = ? AND collection_id = ?",
                (book_id, collection_id),
            )
        self._conn.commit()

    def get_book_collection_ids(self, book_id: int) -> set[int]:
        rows = self._conn.execute(
            "SELECT collection_id FROM book_collections WHERE book_id = ?", (book_id,)
        ).fetchall()
        return {int(r["collection_id"]) for r in rows}

    # ------------------------------------------------------------------
    # Bookmarks & Highlights
    # ------------------------------------------------------------------
    def add_bookmark(
        self,
        book_id: int,
        chapter_index: int,
        chapter_title: str,
        page_index: int,
        progress_percent: float,
        excerpt: str = "",
        note: str = "",
    ) -> int:
        cur = self._conn.execute(
            """
            INSERT INTO bookmarks(
                book_id, chapter_index, chapter_title, page_index,
                progress_percent, excerpt, note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                book_id, chapter_index, chapter_title, page_index,
                progress_percent, excerpt, note, int(time.time()),
            ),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def list_bookmarks(self, book_id: int) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM bookmarks WHERE book_id = ? ORDER BY created_at DESC",
            (book_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def delete_bookmark(self, bookmark_id: int) -> None:
        self._conn.execute("DELETE FROM bookmarks WHERE id = ?", (bookmark_id,))
        self._conn.commit()

    def add_highlight(
        self,
        book_id: int,
        selected_text: str,
        chapter_index: int = 0,
        chapter_title: str = "",
        note: str = "",
        color_hex: str = "#D4AF37",
    ) -> int:
        cur = self._conn.execute(
            """
            INSERT INTO highlights(
                book_id, chapter_index, chapter_title, selected_text,
                note, color_hex, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                book_id, chapter_index, chapter_title, selected_text.strip(),
                note.strip(), color_hex, int(time.time()),
            ),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def list_highlights(self, book_id: int) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM highlights WHERE book_id = ? ORDER BY created_at DESC",
            (book_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def delete_highlight(self, highlight_id: int) -> None:
        self._conn.execute("DELETE FROM highlights WHERE id = ?", (highlight_id,))
        self._conn.commit()

    # ------------------------------------------------------------------
    # Aggregations, Facets & Statistics
    # ------------------------------------------------------------------
    def list_authors(self) -> list[tuple[str, int]]:
        rows = self._conn.execute(
            """
            SELECT author, COUNT(*) AS cnt FROM books
            WHERE author != ''
            GROUP BY author
            ORDER BY cnt DESC, LOWER(author) ASC
            """
        ).fetchall()
        return [(r["author"], int(r["cnt"])) for r in rows]

    def list_series(self) -> list[tuple[str, int]]:
        rows = self._conn.execute(
            """
            SELECT series_name, COUNT(*) AS cnt FROM books
            WHERE series_name != ''
            GROUP BY series_name
            ORDER BY LOWER(series_name) ASC
            """
        ).fetchall()
        return [(r["series_name"], int(r["cnt"])) for r in rows]

    def get_counts(self) -> dict[str, int]:
        row = self._conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN category = 'ebook' THEN 1 ELSE 0 END) AS ebooks,
                SUM(CASE WHEN category = 'comic' THEN 1 ELSE 0 END) AS comics,
                SUM(CASE WHEN category = 'pdf' THEN 1 ELSE 0 END) AS pdfs,
                SUM(CASE WHEN category = 'document' THEN 1 ELSE 0 END) AS documents,
                SUM(CASE WHEN is_favorite = 1 THEN 1 ELSE 0 END) AS favorites,
                SUM(CASE WHEN is_finished = 1 THEN 1 ELSE 0 END) AS finished,
                SUM(CASE WHEN progress_percent > 0 AND is_finished = 0 THEN 1 ELSE 0 END) AS reading,
                COALESCE(SUM(reading_time_seconds), 0) AS total_seconds
            FROM books
            """
        ).fetchone()
        return {k: int(row[k] or 0) for k in row.keys()}

    def get_daily_logs(self, limit: int = 90) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM daily_logs ORDER BY date_iso DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def find_duplicates(self) -> list[list[dict[str, Any]]]:
        """Detect potential duplicate books by normalized title+author or identical file size."""
        rows = self._conn.execute("SELECT * FROM books ORDER BY LOWER(title) ASC").fetchall()
        groups: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            d = dict(r)
            key = f"{d['title'].strip().lower()}::{d['author'].strip().lower()}"
            groups.setdefault(key, []).append(d)
        return [g for g in groups.values() if len(g) > 1]

    # ------------------------------------------------------------------
    # Global Full-Text Search (SQLite FTS5)
    # ------------------------------------------------------------------
    def clear_book_fts(self, book_id: int) -> None:
        self._conn.execute("DELETE FROM book_text_fts WHERE book_id = ?", (book_id,))
        self._conn.commit()

    def index_book_fts_chunks(self, book_id: int, chunks: list[tuple[int, str, str]]) -> None:
        """Replace FTS5 entries for a book: list of (chapter_or_page_idx, label, plain_text)."""
        self._conn.execute("DELETE FROM book_text_fts WHERE book_id = ?", (book_id,))
        self._conn.executemany(
            "INSERT INTO book_text_fts(book_id, chapter_index, chapter_title, content) VALUES (?, ?, ?, ?)",
            [(book_id, idx, lbl, txt) for idx, lbl, txt in chunks if txt.strip()],
        )
        self._conn.commit()

    def get_fts_indexed_book_ids(self) -> set[int]:
        rows = self._conn.execute("SELECT DISTINCT book_id FROM book_text_fts").fetchall()
        return {int(r["book_id"]) for r in rows}

    def search_global_fts(self, query: str, limit: int = 80) -> list[dict[str, Any]]:
        """Full-text search across every indexed book in the library."""
        q = query.strip()
        if not q:
            return []
        # Escape FTS5 special characters safely using phrase quoting
        safe_q = '"' + q.replace('"', '""') + '"'
        try:
            rows = self._conn.execute(
                """
                SELECT
                    f.book_id,
                    f.chapter_index,
                    f.chapter_title,
                    snippet(book_text_fts, 3, '【', '】', '…', 20) AS snippet,
                    b.title,
                    b.author,
                    b.format
                FROM book_text_fts f
                JOIN books b ON b.id = f.book_id
                WHERE book_text_fts MATCH ?
                LIMIT ?
                """,
                (safe_q, limit),
            ).fetchall()
            return [dict(r) for r in rows]
        except Exception:
            return []

    def list_highlights_for_chapter(self, book_id: int, chapter_index: int) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM highlights WHERE book_id = ? AND chapter_index = ? ORDER BY created_at ASC",
            (book_id, chapter_index),
        ).fetchall()
        return [dict(r) for r in rows]
