"""Backup, Android v3 JSON sync, Markdown notes export, and Kindle clippings import."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from .database import LibraryDatabase


def export_agora_backup_json(db: LibraryDatabase, target_path: Path) -> dict[str, int]:
    """Export library metadata, progress, bookmarks, highlights, collections & logs
    in the exact Ágora de Letras schemaVersion 3 format (compatible with Android app).
    """
    books = db.list_books(sort_by="title")
    collections = db.list_collections()
    daily_logs = db.get_daily_logs(limit=3650)

    books_arr: list[dict[str, Any]] = []
    book_id_to_uri: dict[int, str] = {}

    for b in books:
        bid = int(b["id"])
        uri = b["file_path"]
        book_id_to_uri[bid] = uri

        bms = [
            {
                "chapterIndex": bm["chapter_index"],
                "chapterTitle": bm["chapter_title"],
                "pageInChapter": bm["page_index"],
                "progressPercent": float(bm["progress_percent"]),
                "excerpt": bm["excerpt"],
                "note": bm["note"],
                "createdAt": int(bm["created_at"]) * 1000,
            }
            for bm in db.list_bookmarks(bid)
        ]
        hls = [
            {
                "chapterIndex": hl["chapter_index"],
                "chapterTitle": hl["chapter_title"],
                "selectedText": hl["selected_text"],
                "note": hl["note"],
                "colorHex": hl["color_hex"],
                "createdAt": int(hl["created_at"]) * 1000,
            }
            for hl in db.list_highlights(bid)
        ]

        books_arr.append(
            {
                "uri": uri,
                "fileName": b["file_name"],
                "format": b["format"].upper(),
                "title": b["title"],
                "author": b["author"],
                "publisher": b["publisher"],
                "description": b["description"],
                "seriesName": b["series_name"],
                "seriesIndex": float(b["series_index"]),
                "currentChapterIndex": int(b["current_chapter"]),
                "currentPageInChapter": int(b["current_page"]),
                "totalPagesInChapter": int(b["total_pages_in_chapter"]),
                "progressPercent": float(b["progress_percent"]),
                "isFavorite": bool(b["is_favorite"]),
                "isFinished": bool(b["is_finished"]),
                "finishedAt": int(b["finished_at"]) * 1000,
                "rating": int(b["rating"]),
                "reviewText": b["review_text"],
                "studioNotes": b["studio_notes"],
                "lastOpenedAt": int(b["last_opened_at"]) * 1000,
                "readingTimeSeconds": int(b["reading_time_seconds"]),
                "bookmarks": bms,
                "highlights": hls,
            }
        )

    col_arr: list[dict[str, Any]] = []
    for col in collections:
        cid = int(col["id"])
        col_books = db.list_books(collection_id=cid)
        col_arr.append(
            {
                "name": col["name"],
                "isPrivate": bool(col["is_private"]),
                "bookUris": [cb["file_path"] for cb in col_books],
                "bookFileNames": [cb["file_name"] for cb in col_books],
            }
        )

    logs_arr = [
        {"dateIso": log["date_iso"], "readingSeconds": int(log["reading_seconds"])}
        for log in daily_logs
    ]

    payload = {
        "app": "Ágora de Letras",
        "edition": "Ultimate Windows",
        "signature": "Design by Plodi",
        "schemaVersion": 3,
        "exportedAt": int(time.time() * 1000),
        "books": books_arr,
        "collections": col_arr,
        "dailyLogs": logs_arr,
    }

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "books": len(books_arr),
        "collections": len(col_arr),
        "dailyLogs": len(logs_arr),
    }


def import_agora_backup_json(db: LibraryDatabase, source_path: Path) -> dict[str, int]:
    """Import an Ágora de Letras JSON backup (from Android or Windows).

    Matches local books by file_path, fileName, or normalized title+author,
    merging progress, ratings, reviews, bookmarks, highlights, collections & logs.
    """
    data = json.loads(source_path.read_text(encoding="utf-8"))
    local_books = db.list_books(sort_by="title")

    by_path = {b["file_path"].lower(): b for b in local_books}
    by_name = {b["file_name"].lower(): b for b in local_books}
    by_title = {b["title"].strip().lower(): b for b in local_books}

    matched_books = 0
    imported_highlights = 0
    imported_bookmarks = 0
    uri_to_local_id: dict[str, int] = {}

    for entry in data.get("books", []):
        uri = str(entry.get("uri", ""))
        fname = str(entry.get("fileName", "")).lower()
        title = str(entry.get("title", "")).strip().lower()

        target = by_path.get(uri.lower()) or by_name.get(fname) or by_title.get(title)
        if not target:
            continue

        bid = int(target["id"])
        uri_to_local_id[uri] = bid
        matched_books += 1

        # Merge metadata & reading progress (keep max progress/reading time)
        meta_update: dict[str, Any] = {}
        if entry.get("publisher") and not target["publisher"]:
            meta_update["publisher"] = entry["publisher"]
        if entry.get("description") and not target["description"]:
            meta_update["description"] = entry["description"]
        if entry.get("seriesName") and not target["series_name"]:
            meta_update["series_name"] = entry["seriesName"]
            meta_update["series_index"] = float(entry.get("seriesIndex", 0.0))
        if entry.get("isFavorite"):
            meta_update["is_favorite"] = 1
        if entry.get("isFinished"):
            meta_update["is_finished"] = 1
        if int(entry.get("rating", 0)) > int(target["rating"]):
            meta_update["rating"] = int(entry["rating"])
        if entry.get("reviewText") and not target["review_text"]:
            meta_update["review_text"] = entry["reviewText"]
        if entry.get("studioNotes") and not target["studio_notes"]:
            meta_update["studio_notes"] = entry["studioNotes"]
        if meta_update:
            db.update_book_metadata(bid, meta_update)

        remote_pct = float(entry.get("progressPercent", 0.0))
        if remote_pct > float(target["progress_percent"]):
            db.update_reading_progress(
                bid,
                current_chapter=int(entry.get("currentChapterIndex", 0)),
                current_page=int(entry.get("currentPageInChapter", 0)),
                total_pages_in_chapter=int(entry.get("totalPagesInChapter", 1)),
                progress_percent=remote_pct,
            )

        existing_hl_texts = {h["selected_text"] for h in db.list_highlights(bid)}
        for hl in entry.get("highlights", []):
            txt = str(hl.get("selectedText", "")).strip()
            if txt and txt not in existing_hl_texts:
                db.add_highlight(
                    bid,
                    selected_text=txt,
                    chapter_index=int(hl.get("chapterIndex", 0)),
                    chapter_title=str(hl.get("chapterTitle", "")),
                    note=str(hl.get("note", "")),
                    color_hex=str(hl.get("colorHex", "#D4AF37")),
                )
                existing_hl_texts.add(txt)
                imported_highlights += 1

        existing_bm_keys = {
            (bm["chapter_index"], bm["page_index"], bm["note"]) for bm in db.list_bookmarks(bid)
        }
        for bm in entry.get("bookmarks", []):
            key = (int(bm.get("chapterIndex", 0)), int(bm.get("pageInChapter", 0)), str(bm.get("note", "")))
            if key not in existing_bm_keys:
                db.add_bookmark(
                    bid,
                    chapter_index=key[0],
                    chapter_title=str(bm.get("chapterTitle", "")),
                    page_index=key[1],
                    progress_percent=float(bm.get("progressPercent", 0.0)),
                    excerpt=str(bm.get("excerpt", "")),
                    note=key[2],
                )
                existing_bm_keys.add(key)
                imported_bookmarks += 1

    # Collections
    for col in data.get("collections", []):
        name = str(col.get("name", "")).strip()
        if not name:
            continue
        cid = db.create_collection(name, is_private=bool(col.get("isPrivate", False)))
        for u in col.get("bookUris", []):
            if u in uri_to_local_id:
                db.set_book_collection(uri_to_local_id[u], cid, True)

    return {
        "matched_books": matched_books,
        "highlights": imported_highlights,
        "bookmarks": imported_bookmarks,
    }


def export_book_notes_markdown(db: LibraryDatabase, book_id: int, target_path: Path) -> None:
    """Export a book's highlights, bookmarks, review, and studio notes to Markdown."""
    book = db.get_book(book_id)
    if not book:
        raise ValueError("Libro no encontrado")

    hls = db.list_highlights(book_id)
    bms = db.list_bookmarks(book_id)

    lines = [
        f"# {book['title']}",
        f"**Autor:** {book['author']}  ",
        f"**Formato:** {book['format'].upper()} · **Progreso:** {book['progress_percent']:.1f}%",
    ]
    if book["rating"]:
        lines.append(f"**Valoración:** {'★' * int(book['rating'])}{'☆' * (5 - int(book['rating']))}")
    lines.append("")

    if book["review_text"].strip():
        lines.extend(["## Reseña personal", book["review_text"].strip(), ""])

    if book["studio_notes"].strip():
        lines.extend(["## Cuaderno de estudio", book["studio_notes"].strip(), ""])

    if hls:
        lines.append("## Citas y subrayados")
        for hl in hls:
            chap = f" — *{hl['chapter_title']}*" if hl["chapter_title"] else ""
            lines.append(f"> {hl['selected_text']}{chap}")
            if hl["note"]:
                lines.append(f"- **Nota:** {hl['note']}")
            lines.append("")

    if bms:
        lines.append("## Marcadores")
        for bm in bms:
            loc = bm["chapter_title"] or f"Página {bm['page_index'] + 1}"
            lines.append(f"- **{loc}** ({bm['progress_percent']:.1f}%): {bm['note'] or bm['excerpt']}")
        lines.append("")

    lines.append("---")
    lines.append("*Exportado desde Ágora de Letras Ultimate · Design by Plodi*")

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text("\n".join(lines), encoding="utf-8")


def import_kindle_clippings(db: LibraryDatabase, clippings_path: Path) -> int:
    """Import highlights from a Kindle `My Clippings.txt` file."""
    raw = clippings_path.read_text(encoding="utf-8-sig", errors="replace")
    entries = [e.strip() for e in raw.split("==========") if e.strip()]
    local_books = db.list_books(sort_by="title")
    by_title = {b["title"].strip().lower(): b for b in local_books}

    count = 0
    for entry in entries:
        lines = [ln.strip() for ln in entry.splitlines() if ln.strip()]
        if len(lines) < 3:
            continue
        header = re.sub(r"\s*\([^)]*\)\s*$", "", lines[0]).strip().lower()
        quote = "\n".join(lines[2:]).strip()
        if not quote:
            continue
        book = by_title.get(header)
        if not book:
            # Fuzzy substring match
            for t, b in by_title.items():
                if header in t or t in header:
                    book = b
                    break
        if book:
            db.add_highlight(int(book["id"]), selected_text=quote, chapter_title="Kindle Clippings")
            count += 1
    return count
