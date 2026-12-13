"""End-to-end verification tests for Ágora de Letras Ultimate engines, DB, Android sync, and Qt6 UI."""

from __future__ import annotations

import os
import sys
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")

from PIL import Image

from agora.core.database import LibraryDatabase
from agora.core.scanner import scan_folder_hybrid
from agora.core.settings import SettingsManager
from agora.core.sync_backup import (
    export_agora_backup_json,
    export_book_notes_markdown,
    import_agora_backup_json,
)
from agora.engines.factory import create_engine, extract_metadata_and_cover
from agora.main import ensure_windows_ico


def _make_sample_png(color=(20, 40, 60)) -> bytes:
    im = Image.new("RGB", (300, 420), color)
    buf = BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _create_sample_files(root: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}

    # 1. EPUB (multi-chapter with real TOC + #anchor fragment)
    from ebooklib import epub

    book = epub.EpubBook()
    book.set_identifier("agora-test-001")
    book.set_title("El Jardín del Ágora")
    book.set_language("es")
    book.add_author("Plodi")
    c0 = epub.EpubHtml(title="Dedicatoria", file_name="dedicatoria.xhtml", lang="es")
    c0.content = "<h1>Dedicatoria</h1><p>A todos los lectores.</p>"
    c1 = epub.EpubHtml(title="Prólogo y Cap 1", file_name="chap_01.xhtml", lang="es")
    c1.content = (
        "<h1 id='prologo'>Prólogo</h1><p>En la biblioteca clásica brillaba el oro antiguo sobre el azul marino.</p>"
        "<h1 id='cap1'>Capítulo 1</h1><p>Comienza la aventura principal en el Ágora.</p>"
    )
    c2 = epub.EpubHtml(title="Capítulo 2", file_name="chap_02.xhtml", lang="es")
    c2.content = "<h1>Capítulo 2</h1><p>Segundo capítulo completo del libro de prueba.</p>"
    book.add_item(c0)
    book.add_item(c1)
    book.add_item(c2)
    book.toc = (
        epub.Link("dedicatoria.xhtml", "Dedicatoria", "ded"),
        epub.Link("chap_01.xhtml#prologo", "Prólogo", "pro"),
        epub.Link("chap_01.xhtml#cap1", "Capítulo 1", "c1"),
        epub.Link("chap_02.xhtml", "Capítulo 2", "c2"),
    )
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = [c0, c1, c2]
    p_epub = root / "jardin_agora.epub"
    epub.write_epub(str(p_epub), book)
    files["epub"] = p_epub

    # 2. CBZ comic (with 3 pages + ComicInfo.xml)
    p_cbz = root / "aventuras_01.cbz"
    with zipfile.ZipFile(p_cbz, "w") as zf:
        zf.writestr("001.png", _make_sample_png((15, 33, 43)))
        zf.writestr("002.png", _make_sample_png((158, 127, 71)))
        zf.writestr("003.png", _make_sample_png((43, 106, 74)))
        zf.writestr(
            "ComicInfo.xml",
            "<ComicInfo><Series>Crónicas de Ágora</Series><Number>1</Number><Writer>Plodi</Writer></ComicInfo>",
        )
    files["cbz"] = p_cbz

    # 3. PDF (2 pages via PyMuPDF)
    import pymupdf as fitz

    pdf = fitz.open()
    page1 = pdf.new_page()
    page1.insert_text((72, 72), "Ágora de Letras Ultimate — Documento PDF de prueba")
    page2 = pdf.new_page()
    page2.insert_text((72, 72), "Segunda página con búsqueda de texto nativa.")
    p_pdf = root / "manual_agora.pdf"
    pdf.save(str(p_pdf))
    pdf.close()
    files["pdf"] = p_pdf

    # 4. DOCX
    import docx

    d = docx.Document()
    d.core_properties.title = "Guía Editorial"
    d.core_properties.author = "Equipo Ágora"
    d.add_heading("Introducción", level=1)
    d.add_paragraph("Este documento Word demuestra soporte nativo en Ágora de Letras Ultimate.")
    p_docx = root / "guia_editorial.docx"
    d.save(str(p_docx))
    files["docx"] = p_docx

    # 5. Markdown
    p_md = root / "notas_proyecto.md"
    p_md.write_text("# Notas del Proyecto\n\n- Lectura biónica\n- Vista dividida\n", encoding="utf-8")
    files["md"] = p_md

    # 6. XLSX
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Catálogo"
    ws.append(["Título", "Formato", "Estado"])
    ws.append(["Don Quijote", "EPUB", "Leído"])
    p_xlsx = root / "catalogo.xlsx"
    wb.save(str(p_xlsx))
    files["xlsx"] = p_xlsx

    # 7. PPTX
    from pptx import Presentation

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Ágora de Letras Ultimate"
    p_pptx = root / "presentacion.pptx"
    prs.save(str(p_pptx))
    files["pptx"] = p_pptx

    # 8. FB2
    p_fb2 = root / "relato.fb2"
    p_fb2.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
        <FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">
          <description><title-info><book-title>Relato Breve</book-title>
          <author><first-name>Ana</first-name><last-name>Lectora</last-name></author>
          </title-info></description>
          <body><section><title><p>Inicio</p></title><p>Un texto en formato FictionBook 2.</p></section></body>
        </FictionBook>""",
        encoding="utf-8",
    )
    files["fb2"] = p_fb2

    return files


def run_all_tests() -> None:
    ico = ensure_windows_ico()
    assert ico.is_file(), "Failed to generate Windows .ico"
    print(f"[OK] Windows .ico generated: {ico} ({ico.stat().st_size} bytes)")

    with tempfile.TemporaryDirectory(prefix="agora_test_") as tmp_str:
        tmp = Path(tmp_str)
        lib_dir = tmp / "sample_library"
        lib_dir.mkdir()
        files = _create_sample_files(lib_dir)

        # Test every engine individually
        for kind, fp in files.items():
            meta = extract_metadata_and_cover(fp)
            assert meta.title, f"Empty title for {kind}"
            eng = create_engine(fp)
            if eng.mode == "reflowable":
                assert eng.get_chapter_count() >= 1, f"No chapters for {kind}"
                assert len(eng.get_chapter_html(0)) > 10, f"Empty HTML for {kind}"
            else:
                assert eng.get_page_count() >= 1, f"No pages for {kind}"
                raw = eng.render_page_bytes(0, invert=True)
                assert len(raw) > 100, f"Empty rendered page for {kind}"
            eng.close()
            print(f"[OK] Engine verified: {kind.upper()} -> '{meta.title}' (mode={eng.mode})")

        # Test EPUB real TOC + #anchor resolution + pagination transitions
        ep_eng = create_engine(files["epub"])
        toc = ep_eng.get_toc()
        assert len(toc) == 4, f"Expected 4 TOC entries, got {toc}"
        assert toc[0].title == "Dedicatoria" and toc[0].index == 0
        assert toc[1].title == "Prólogo" and toc[1].index == 1 and toc[1].anchor == "prologo"
        assert toc[2].title == "Capítulo 1" and toc[2].index == 1 and toc[2].anchor == "cap1"
        assert toc[3].title == "Capítulo 2" and toc[3].index == 2
        ep_eng.close()
        print("[OK] EPUB real TOC & #anchor mapping verified")

        # Test PDF search & text extraction
        pdf_eng = create_engine(files["pdf"])
        hits = pdf_eng.search("nativa")
        assert len(hits) == 1 and hits[0].page_index == 1
        pdf_eng.close()
        print("[OK] PDF full-text search verified")

        # Test Hybrid Scanner + SQLite DB + Android v3 Backup round-trip
        os.environ["AGORA_DATA_DIR"] = str(tmp / "app_data")
        db = LibraryDatabase(tmp / "test.db")
        try:
            settings = SettingsManager(tmp / "settings.json")
            res = scan_folder_hybrid(db, lib_dir)
            assert res["imported"] == len(files), f"Expected {len(files)} imported, got {res}"
            counts = db.get_counts()
            assert counts["total"] == len(files)
            print(f"[OK] Hybrid folder scanner indexed {counts['total']} multi-format titles")

            books = db.list_books()
            b0_id = int(books[0]["id"])
            db.add_highlight(b0_id, "Brillaba el oro antiguo", chapter_title="Capítulo I", note="Gran frase")
            db.add_bookmark(b0_id, 0, "Capítulo I", 0, 50.0, note="Retomar aquí")
            cid = db.create_collection("Clásicos Favoritos")
            db.set_book_collection(b0_id, cid, True)

            backup_file = tmp / "agora_v3_backup.json"
            exp = export_agora_backup_json(db, backup_file)
            assert exp["books"] == len(files) and exp["collections"] == 1
            imp = import_agora_backup_json(db, backup_file)
            assert imp["matched_books"] == len(files)
            md_notes = tmp / "notes.md"
            export_book_notes_markdown(db, b0_id, md_notes)
            assert "Gran frase" in md_notes.read_text(encoding="utf-8")
            print("[OK] Android v3 JSON backup sync & Markdown notes export verified")

            # Test Qt6 GUI instantiation (MainWindow + Multi-Tab Reader + Split View + Dialogs)
            from PySide6.QtWidgets import QApplication
            from agora.ui.main_window import MainWindow
            from agora.ui.metadata_dialog import MetadataDialog
            from agora.ui.settings_dialog import SettingsDialog
            from agora.ui.stats_dialog import StatsDialog

            app = QApplication.instance() or QApplication(sys.argv)
            win = MainWindow(db, settings)
            epub_book = db.get_book_by_path(str(files["epub"]))
            assert epub_book is not None
            win.open_book_in_tab(int(epub_book["id"]), open_split_notes=True)
            assert len(win._open_tabs) == 1
            tab = win._open_tabs[int(epub_book["id"])]
            # Verify TOC jump, chapter boundary NEXT/PREV, and paginated <-> scroll toggle
            tab.primary_pane.jump_to(2, 0)
            assert tab.primary_pane.current_chapter == 2
            tab.primary_pane._on_web_title_changed("AGORA_PREV:123")
            assert tab.primary_pane.current_chapter == 1
            tab.primary_pane._on_web_title_changed("AGORA_NEXT:124")
            assert tab.primary_pane.current_chapter == 2
            tab.primary_pane._toggle_paginated(False)
            assert tab.primary_pane.paginated_mode is False
            tab.primary_pane._toggle_paginated(True)
            assert tab.primary_pane.paginated_mode is True
            tab.set_split_mode("dual_doc")
            tab.open_secondary_document(files["cbz"])
            assert tab._secondary_pane is not None

            # Open a second tab (PDF) simultaneously
            pdf_book = db.get_book_by_path(str(files["pdf"]))
            assert pdf_book is not None
            win.open_book_in_tab(int(pdf_book["id"]))
            assert len(win._open_tabs) == 2

            # Instantiate dialogs
            SettingsDialog(db, settings, win)
            MetadataDialog(db, settings, books[0], win)
            StatsDialog(db, win)

            win.close()
            print("[OK] Qt6 MainWindow, Multi-Tab Split Reader (Notes + Dual Doc), and all Dialogs verified!")
        finally:
            try:
                db.close()
            except Exception:
                pass


if __name__ == "__main__":
    run_all_tests()
