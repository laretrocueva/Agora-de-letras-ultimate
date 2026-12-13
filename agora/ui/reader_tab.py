"""Universal Multi-Tab Reader with Split-View (Notes Studio OR Dual Document) and Comic/Manga Pro Mode."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPixmap, QShortcut, QTransform
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

try:
    from PySide6.QtWebEngineCore import QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
    HAS_WEBENGINE = True
except Exception:
    QWebEngineSettings = None
    QWebEngineView = None
    HAS_WEBENGINE = False

from ..core.database import LibraryDatabase
from ..core.settings import SettingsManager
from ..core.sync_backup import export_book_notes_markdown
from ..engines.base import BaseEngine
from ..engines.epub_engine import apply_bionic_reading_html
from ..engines.factory import create_engine
from .themes import THEMES, build_reader_html_document, get_theme


HIGHLIGHT_COLORS = [
    ("Oro Ágora", "#D4AF37"),
    ("Esmeralda", "#3DA36F"),
    ("Azul Cielo", "#4A90D9"),
    ("Rosa Coral", "#D96B8A"),
]


class DocumentPane(QWidget):
    """Self-contained reader pane capable of rendering ANY reflowable or paged/comic document.

    Can be used as the primary document viewer OR instantiated a second time for side-by-side split view!
    """

    progress_changed = Signal(int, int, int, float)  # chapter_idx, page_idx, total_items, pct
    quote_captured = Signal(str, int, str)           # selected_text, loc_idx, loc_title
    bookmark_requested = Signal(int, str, int, float, str)

    def __init__(
        self,
        file_path: Path,
        settings: SettingsManager,
        *,
        initial_chapter: int = 0,
        initial_page: int = 0,
        is_secondary: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.file_path = Path(file_path)
        self.settings = settings
        self.is_secondary = is_secondary

        # Local reader state initialized from global settings
        self.reader_theme_key = settings.get("reader_theme", "inherit")
        self.font_family = settings.get("reader_font_family", "Georgia")
        self.font_size = int(settings.get("reader_font_size", 18))
        self.line_height = float(settings.get("reader_line_height", 1.65))
        self.margin_h = int(settings.get("reader_margin_h", 64))
        self.max_width = int(settings.get("reader_max_width", 860))
        self.text_align = settings.get("reader_text_align", "justify")
        self.bionic_mode = bool(settings.get("reader_bionic_mode", False))
        self.paginated_mode = bool(settings.get("reader_paginated", True))
        self.warm_filter = int(settings.get("reader_warm_filter", 0))

        # Reflowable pagination & local-file render state
        self._render_dir = tempfile.TemporaryDirectory(prefix="agora_view_")
        self._render_seq = 0
        self._loaded_chapter: int | None = None
        self._page_in_chapter = max(0, initial_page)
        self._pages_in_chapter = 1
        self._pending_page_in_chapter = max(0, initial_page)
        self._pending_anchor = ""

        # Paged / Comic Pro state
        self.comic_layout = settings.get("comic_layout", "single")      # single | double | manga_rtl
        self.fit_mode = settings.get("comic_fit_mode", "fit_page")      # fit_page | fit_width | fit_height | original
        self.zoom = 1.0
        self.rotation = 0
        self.brightness = float(settings.get("comic_brightness", 1.0))
        self.contrast = float(settings.get("comic_contrast", 1.0))
        self.gamma = float(settings.get("comic_gamma", 1.0))
        self.sharpen = bool(settings.get("comic_sharpen", False))
        self.invert_colors = bool(settings.get("comic_invert_colors", False))
        self.pdf_dpi = int(settings.get("pdf_render_dpi", 160))

        self.current_chapter = max(0, initial_chapter)
        self.current_page = max(0, initial_page)

        self.engine: BaseEngine = create_engine(
            self.file_path,
            archive_tool_path=settings.get("archive_tool_path", ""),
            calibre_convert_path=settings.get("calibre_convert_path", ""),
        )
        self._build_ui()
        self._render_current()

    def close_engine(self) -> None:
        try:
            self.engine.close()
        except Exception:
            pass
        try:
            self._render_dir.cleanup()
        except Exception:
            pass

    def _effective_palette(self):
        key = self.reader_theme_key
        if key == "inherit":
            key = self.settings.get("ui_theme", "agora_dark")
        return get_theme(key)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Compact Reader Toolbar ----
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(10, 6, 10, 6)
        bar_lay.setSpacing(6)

        self.btn_toc = QPushButton("☰ Índice")
        self.btn_toc.setObjectName("GhostButton")
        self.btn_toc.setCheckable(True)
        self.btn_toc.setChecked(not self.is_secondary)
        self.btn_toc.clicked.connect(self._toggle_toc)
        bar_lay.addWidget(self.btn_toc)

        if self.engine.mode == "reflowable":
            self.btn_prev_ch = QPushButton("⏮")
            self.btn_prev_ch.setFixedWidth(32)
            self.btn_prev_ch.setToolTip("Capítulo anterior")
            self.btn_prev_ch.clicked.connect(self.go_prev_chapter)
            bar_lay.addWidget(self.btn_prev_ch)

        self.btn_prev = QPushButton("◀")
        self.btn_prev.setFixedWidth(34)
        self.btn_prev.setToolTip("Página anterior (← / RePág)")
        self.btn_prev.clicked.connect(self.go_prev)
        bar_lay.addWidget(self.btn_prev)

        self.cmb_loc = QComboBox()
        self.cmb_loc.setMinimumWidth(140)
        self.cmb_loc.setMaximumWidth(250)
        bar_lay.addWidget(self.cmb_loc)

        self.btn_next = QPushButton("▶")
        self.btn_next.setFixedWidth(34)
        self.btn_next.setToolTip("Página siguiente (→ / AvPág / Espacio)")
        self.btn_next.clicked.connect(self.go_next)
        bar_lay.addWidget(self.btn_next)

        if self.engine.mode == "reflowable":
            self.btn_next_ch = QPushButton("⏭")
            self.btn_next_ch.setFixedWidth(32)
            self.btn_next_ch.setToolTip("Capítulo siguiente")
            self.btn_next_ch.clicked.connect(self.go_next_chapter)
            bar_lay.addWidget(self.btn_next_ch)

        if self.engine.mode == "reflowable":
            self._build_reflowable_controls(bar_lay)
        else:
            self._build_paged_controls(bar_lay)

        bar_lay.addStretch()

        self.btn_bookmark = QPushButton("🔖")
        self.btn_bookmark.setObjectName("GhostButton")
        self.btn_bookmark.setToolTip("Añadir marcador aquí")
        self.btn_bookmark.clicked.connect(self._emit_bookmark)
        bar_lay.addWidget(self.btn_bookmark)

        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("Buscar en texto…")
        self.ed_search.setMaximumWidth(165)
        self.ed_search.returnPressed.connect(self._run_search)
        bar_lay.addWidget(self.ed_search)

        root.addWidget(bar)

        # ---- Main Area: TOC/Search Left + Reader Viewport Right ----
        self.inner_split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(self.inner_split, 1)

        # Left TOC + Search panel
        self.toc_panel = QFrame()
        self.toc_panel.setObjectName("Sidebar")
        self.toc_panel.setMinimumWidth(190)
        self.toc_panel.setMaximumWidth(310)
        toc_lay = QVBoxLayout(self.toc_panel)
        toc_lay.setContentsMargins(6, 6, 6, 6)
        toc_lay.setSpacing(6)

        self.toc_tabs = QTabWidget()
        self.toc_list = QListWidget()
        self.toc_list.itemClicked.connect(self._on_toc_clicked)
        self.toc_tabs.addTab(self.toc_list, "Índice")

        self.search_list = QListWidget()
        self.search_list.itemClicked.connect(self._on_search_hit_clicked)
        self.toc_tabs.addTab(self.search_list, "Buscar")
        toc_lay.addWidget(self.toc_tabs)

        self.inner_split.addWidget(self.toc_panel)
        self.toc_panel.setVisible(not self.is_secondary)

        # Viewport
        if self.engine.mode == "reflowable":
            if HAS_WEBENGINE:
                self.web_view = QWebEngineView()
                if QWebEngineSettings is not None:
                    ws = self.web_view.settings()
                    ws.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
                    ws.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
                self.web_view.titleChanged.connect(self._on_web_title_changed)
                self.web_view.loadFinished.connect(self._on_web_load_finished)
                self.text_browser = None
                self.inner_split.addWidget(self.web_view)
            else:
                self.web_view = None
                self.text_browser = QTextBrowser()
                self.text_browser.setOpenExternalLinks(True)
                self.inner_split.addWidget(self.text_browser)
            self.paged_scroll = None
        else:
            self.web_view = None
            self.text_browser = None
            self.paged_scroll = QScrollArea()
            self.paged_scroll.setWidgetResizable(True)
            self.paged_scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.paged_scroll.setFrameShape(QFrame.Shape.NoFrame)
            self.paged_scroll.viewport().installEventFilter(self)

            self.page_holder = QWidget()
            self.page_holder_lay = QHBoxLayout(self.page_holder)
            self.page_holder_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.page_holder_lay.setContentsMargins(14, 14, 14, 14)
            self.page_holder_lay.setSpacing(8)

            self.lbl_page_left = QLabel()
            self.lbl_page_left.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.lbl_page_right = QLabel()
            self.lbl_page_right.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.lbl_page_right.hide()
            self.page_holder_lay.addWidget(self.lbl_page_left)
            self.page_holder_lay.addWidget(self.lbl_page_right)

            self.paged_scroll.setWidget(self.page_holder)
            self.inner_split.addWidget(self.paged_scroll)

        self.inner_split.setSizes([220, 900])

        # ---- Bottom Reader Status Bar ----
        status = QFrame()
        status.setObjectName("TopBar")
        st_lay = QHBoxLayout(status)
        st_lay.setContentsMargins(12, 4, 12, 4)
        self.lbl_status_left = QLabel(self.engine.metadata.title)
        self.lbl_status_left.setObjectName("SecondaryText")
        self.lbl_status_right = QLabel("0%")
        self.lbl_status_right.setObjectName("SecondaryText")
        st_lay.addWidget(self.lbl_status_left)
        st_lay.addStretch()
        st_lay.addWidget(self.lbl_status_right)
        root.addWidget(status)

        self._populate_toc()

    def _build_reflowable_controls(self, bar_lay: QHBoxLayout) -> None:
        btn_smaller = QPushButton("A-")
        btn_smaller.setFixedWidth(34)
        btn_smaller.clicked.connect(lambda: self._adjust_font(-2))
        btn_bigger = QPushButton("A+")
        btn_bigger.setFixedWidth(34)
        btn_bigger.clicked.connect(lambda: self._adjust_font(2))
        bar_lay.addWidget(btn_smaller)
        bar_lay.addWidget(btn_bigger)

        self.cmb_rtheme = QComboBox()
        self.cmb_rtheme.addItem("Tema: App", "inherit")
        for k, pal in THEMES.items():
            self.cmb_rtheme.addItem(pal.label.split("(")[0].strip(), k)
        idx = self.cmb_rtheme.findData(self.reader_theme_key)
        if idx >= 0:
            self.cmb_rtheme.setCurrentIndex(idx)
        self.cmb_rtheme.currentIndexChanged.connect(self._on_reader_theme_changed)
        bar_lay.addWidget(self.cmb_rtheme)

        self.btn_paginated = QPushButton("📄 Paginado" if self.paginated_mode else "📜 Scroll")
        self.btn_paginated.setObjectName("GhostButton")
        self.btn_paginated.setCheckable(True)
        self.btn_paginated.setChecked(self.paginated_mode)
        self.btn_paginated.setToolTip("Alternar entre lectura paginada (página a página) y scroll continuo")
        self.btn_paginated.clicked.connect(self._toggle_paginated)
        bar_lay.addWidget(self.btn_paginated)

        self.btn_bionic = QPushButton("Biónica")
        self.btn_bionic.setObjectName("GhostButton")
        self.btn_bionic.setCheckable(True)
        self.btn_bionic.setChecked(self.bionic_mode)
        self.btn_bionic.setToolTip("Lectura Biónica: resalta el inicio de cada palabra")
        self.btn_bionic.clicked.connect(self._toggle_bionic)
        bar_lay.addWidget(self.btn_bionic)

        btn_quote = QPushButton("❝ Citar selección")
        btn_quote.setObjectName("GhostButton")
        btn_quote.setToolTip("Guarda el texto seleccionado en el Cuaderno de Citas")
        btn_quote.clicked.connect(self._capture_selected_quote)
        bar_lay.addWidget(btn_quote)

    def _build_paged_controls(self, bar_lay: QHBoxLayout) -> None:
        self.cmb_layout = QComboBox()
        self.cmb_layout.addItem("📄 1 Página", "single")
        self.cmb_layout.addItem("📖 Doble Página", "double")
        self.cmb_layout.addItem("🇯🇵 Manga (RTL)", "manga_rtl")
        idx = self.cmb_layout.findData(self.comic_layout)
        if idx >= 0:
            self.cmb_layout.setCurrentIndex(idx)
        self.cmb_layout.currentIndexChanged.connect(self._on_comic_layout_changed)
        bar_lay.addWidget(self.cmb_layout)

        self.cmb_fit = QComboBox()
        self.cmb_fit.addItem("Ajustar página", "fit_page")
        self.cmb_fit.addItem("Ajustar ancho", "fit_width")
        self.cmb_fit.addItem("Ajustar altura", "fit_height")
        self.cmb_fit.addItem("100% Original", "original")
        fidx = self.cmb_fit.findData(self.fit_mode)
        if fidx >= 0:
            self.cmb_fit.setCurrentIndex(fidx)
        self.cmb_fit.currentIndexChanged.connect(self._on_fit_changed)
        bar_lay.addWidget(self.cmb_fit)

        btn_zo = QPushButton("−")
        btn_zo.setFixedWidth(30)
        btn_zo.clicked.connect(lambda: self._adjust_zoom(-0.15))
        btn_zi = QPushButton("+")
        btn_zi.setFixedWidth(30)
        btn_zi.clicked.connect(lambda: self._adjust_zoom(0.15))
        bar_lay.addWidget(btn_zo)
        bar_lay.addWidget(btn_zi)

        btn_rot = QPushButton("↻")
        btn_rot.setFixedWidth(32)
        btn_rot.setToolTip("Rotar 90°")
        btn_rot.clicked.connect(self._rotate_90)
        bar_lay.addWidget(btn_rot)

        self.btn_invert = QPushButton("🌙 Noche")
        self.btn_invert.setObjectName("GhostButton")
        self.btn_invert.setCheckable(True)
        self.btn_invert.setChecked(self.invert_colors)
        self.btn_invert.setToolTip("Invertir colores para lectura nocturna de PDF/Manga")
        self.btn_invert.clicked.connect(self._toggle_invert)
        bar_lay.addWidget(self.btn_invert)

        btn_txt = QPushButton("📝 Texto")
        btn_txt.setObjectName("GhostButton")
        btn_txt.setToolTip("Ver/citar texto extraído de la página PDF")
        btn_txt.clicked.connect(self._extract_page_text_quote)
        bar_lay.addWidget(btn_txt)

    def _populate_toc(self) -> None:
        self.toc_list.clear()
        self.cmb_loc.blockSignals(True)
        self.cmb_loc.clear()

        toc = self.engine.get_toc()
        for ch in toc:
            indent = "  " * ch.level
            item = QListWidgetItem(f"{indent}{ch.title}")
            item.setData(Qt.ItemDataRole.UserRole, (ch.index, ch.page_index, ch.anchor))
            self.toc_list.addItem(item)

        if self.engine.mode == "reflowable":
            count = self.engine.get_chapter_count()
            for i in range(count):
                lbl = self.engine.get_chapter_title(i)
                self.cmb_loc.addItem(f"{i + 1}/{count} · {lbl[:36]}", i)
            self.current_chapter = min(self.current_chapter, max(0, count - 1))
            self.cmb_loc.setCurrentIndex(self.current_chapter)
        else:
            count = self.engine.get_page_count()
            for i in range(count):
                self.cmb_loc.addItem(f"Página {i + 1} / {count}", i)
            self.current_page = min(self.current_page, max(0, count - 1))
            self.cmb_loc.setCurrentIndex(self.current_page)

        self.cmb_loc.blockSignals(False)
        self.cmb_loc.currentIndexChanged.connect(self._on_combo_loc_changed)

    # ------------------------------------------------------------------
    # Rendering & Navigation
    # ------------------------------------------------------------------
    def apply_global_settings(self) -> None:
        self.reader_theme_key = self.settings.get("reader_theme", "inherit")
        self.font_family = self.settings.get("reader_font_family", "Georgia")
        self.font_size = int(self.settings.get("reader_font_size", 18))
        self.line_height = float(self.settings.get("reader_line_height", 1.65))
        self.margin_h = int(self.settings.get("reader_margin_h", 64))
        self.max_width = int(self.settings.get("reader_max_width", 860))
        self.text_align = self.settings.get("reader_text_align", "justify")
        self.bionic_mode = bool(self.settings.get("reader_bionic_mode", False))
        self.warm_filter = int(self.settings.get("reader_warm_filter", 0))
        self.brightness = float(self.settings.get("comic_brightness", 1.0))
        self.contrast = float(self.settings.get("comic_contrast", 1.0))
        self.gamma = float(self.settings.get("comic_gamma", 1.0))
        self.sharpen = bool(self.settings.get("comic_sharpen", False))
        self.pdf_dpi = int(self.settings.get("pdf_render_dpi", 160))
        self._render_current()

    def _render_current(self) -> None:
        if self.engine.mode == "reflowable":
            self._render_reflowable()
        else:
            self._render_paged()

    def _render_reflowable(self) -> None:
        total = max(1, self.engine.get_chapter_count())
        self.current_chapter = max(0, min(self.current_chapter, total - 1))
        body = self.engine.get_chapter_html(self.current_chapter)
        if self.bionic_mode:
            body = apply_bionic_reading_html(body)

        pal = self._effective_palette()
        cfg = self.settings.all
        cfg.update({
            "reader_font_family": self.font_family,
            "reader_font_size": self.font_size,
            "reader_line_height": self.line_height,
            "reader_margin_h": self.margin_h,
            "reader_max_width": self.max_width,
            "reader_text_align": self.text_align,
            "reader_warm_filter": self.warm_filter,
            "reader_paginated": self.paginated_mode,
        })
        full_html = build_reader_html_document(body, pal, cfg, paginated=self.paginated_mode)
        self._loaded_chapter = self.current_chapter

        if self.web_view is not None:
            # Load via local temp HTML file to completely bypass Chromium's 2MB setHtml() limit!
            self._render_seq += 1
            html_file = Path(self._render_dir.name) / f"chapter_{self._render_seq}.html"
            html_file.write_text(full_html, encoding="utf-8")
            self.web_view.load(QUrl.fromLocalFile(str(html_file)))
        elif self.text_browser is not None:
            self.text_browser.setHtml(full_html)

        self.cmb_loc.blockSignals(True)
        self.cmb_loc.setCurrentIndex(self.current_chapter)
        self.cmb_loc.blockSignals(False)
        self._highlight_active_toc_item()
        self._update_reflowable_status()

    def _update_reflowable_status(self) -> None:
        total_ch = max(1, self.engine.get_chapter_count())
        pages_ch = max(1, self._pages_in_chapter)
        cur_p = max(0, min(self._page_in_chapter, pages_ch - 1))
        frac = (cur_p + 1) / pages_ch
        pct = min(100.0, ((self.current_chapter + frac) / total_ch) * 100.0)
        ch_title = self.engine.get_chapter_title(self.current_chapter)
        mode_tag = "Paginado" if self.paginated_mode else "Scroll"
        self.lbl_status_left.setText(f"{self.engine.metadata.title}  ·  {ch_title}  [{mode_tag}]")
        self.lbl_status_right.setText(
            f"Pág. {cur_p + 1}/{pages_ch}  ·  Cap. {self.current_chapter + 1}/{total_ch}  ({pct:.0f}%)"
        )
        self.progress_changed.emit(self.current_chapter, cur_p, total_ch, pct)

    def _highlight_active_toc_item(self) -> None:
        for row in range(self.toc_list.count()):
            it = self.toc_list.item(row)
            data = it.data(Qt.ItemDataRole.UserRole)
            if data and int(data[0]) == self.current_chapter:
                self.toc_list.blockSignals(True)
                self.toc_list.setCurrentRow(row)
                self.toc_list.blockSignals(False)
                break

    def _on_web_load_finished(self, ok: bool) -> None:
        if not ok or self.web_view is None:
            return
        anchor = self._pending_anchor
        target_page = self._pending_page_in_chapter
        self._pending_anchor = ""
        self._pending_page_in_chapter = 0
        if anchor:
            js_anchor = json.dumps(anchor)
            QTimer.singleShot(
                70,
                lambda a=js_anchor: self.web_view.page().runJavaScript(
                    f"if (window.__agora) {{ window.__agora.recalc(false); window.__agora.goToAnchor({a}); }}"
                ),
            )
        elif target_page != 0:
            QTimer.singleShot(
                70,
                lambda p=target_page: self.web_view.page().runJavaScript(
                    f"if (window.__agora) {{ window.__agora.recalc(false); window.__agora.goToPage({p}); }}"
                ),
            )

    def _on_web_title_changed(self, title: str) -> None:
        if not title:
            return
        if title.startswith("AGORA_STATE:"):
            parts = title.split(":")
            if len(parts) >= 3:
                try:
                    self._page_in_chapter = int(parts[1])
                    self._pages_in_chapter = max(1, int(parts[2]))
                    self._update_reflowable_status()
                except ValueError:
                    pass
        elif title.startswith("AGORA_NEXT:"):
            if self.current_chapter < self.engine.get_chapter_count() - 1:
                self.current_chapter += 1
                self._pending_page_in_chapter = 0
                self._pending_anchor = ""
                self._render_reflowable()
        elif title.startswith("AGORA_PREV:"):
            if self.current_chapter > 0:
                self.current_chapter -= 1
                self._pending_page_in_chapter = -1  # Land on LAST page of previous chapter!
                self._pending_anchor = ""
                self._render_reflowable()

    def _render_paged(self) -> None:
        total = self.engine.get_page_count()
        if total <= 0:
            self.lbl_page_left.setText("Documento sin páginas visibles.")
            return
        self.current_page = max(0, min(self.current_page, total - 1))

        bg_hex = self.settings.get("comic_bg_color", "#0A0E12")
        self.page_holder.setStyleSheet(f"background-color: {bg_hex};")

        is_dual = self.comic_layout in ("double", "manga_rtl") and (self.current_page + 1 < total)
        p1_idx = self.current_page
        p2_idx = self.current_page + 1 if is_dual else -1

        pix1 = self._render_single_pixmap(p1_idx, half_width=is_dual)
        pix2 = self._render_single_pixmap(p2_idx, half_width=True) if is_dual else None

        if is_dual and pix2 is not None:
            if self.comic_layout == "manga_rtl":
                # Manga RTL: right page is first, left page is next!
                self.lbl_page_left.setPixmap(pix2)
                self.lbl_page_right.setPixmap(pix1)
            else:
                self.lbl_page_left.setPixmap(pix1)
                self.lbl_page_right.setPixmap(pix2)
            self.lbl_page_right.show()
        else:
            self.lbl_page_left.setPixmap(pix1)
            self.lbl_page_right.hide()

        self.cmb_loc.blockSignals(True)
        self.cmb_loc.setCurrentIndex(self.current_page)
        self.cmb_loc.blockSignals(False)

        pct = ((self.current_page + (2 if is_dual else 1)) / total) * 100.0
        pct = min(100.0, pct)
        span = f"{self.current_page + 1}-{self.current_page + 2}" if is_dual else f"{self.current_page + 1}"
        mode_lbl = {"single": "Simple", "double": "Doble", "manga_rtl": "Manga RTL"}[self.comic_layout]
        self.lbl_status_left.setText(f"{self.engine.metadata.title}  ·  Vista {mode_lbl}  ·  Zoom {int(self.zoom * 100)}%")
        self.lbl_status_right.setText(f"Pág. {span} / {total}  ({pct:.0f}%)")
        self.progress_changed.emit(0, self.current_page, total, pct)

    def _render_single_pixmap(self, page_index: int, half_width: bool = False) -> QPixmap:
        raw = self.engine.render_page_bytes(
            page_index,
            dpi=self.pdf_dpi,
            zoom=max(1.0, self.zoom),
            brightness=self.brightness,
            contrast=self.contrast,
            gamma=self.gamma,
            sharpen=self.sharpen,
            invert=self.invert_colors,
        )
        if not raw:
            return QPixmap()
        img = QImage.fromData(raw)
        pix = QPixmap.fromImage(img)
        if self.rotation % 360 != 0:
            pix = pix.transformed(QTransform().rotate(self.rotation), Qt.TransformationMode.SmoothTransformation)

        vp = self.paged_scroll.viewport().size()
        avail_w = max(240, (vp.width() - 40) // (2 if half_width else 1))
        avail_h = max(240, vp.height() - 32)

        if self.fit_mode == "fit_page":
            target_w = int(avail_w * self.zoom)
            target_h = int(avail_h * self.zoom)
            return pix.scaled(target_w, target_h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        if self.fit_mode == "fit_width":
            target_w = int(avail_w * self.zoom)
            return pix.scaledToWidth(target_w, Qt.TransformationMode.SmoothTransformation)
        if self.fit_mode == "fit_height":
            target_h = int(avail_h * self.zoom)
            return pix.scaledToHeight(target_h, Qt.TransformationMode.SmoothTransformation)
        # original
        if abs(self.zoom - 1.0) > 0.02:
            return pix.scaled(
                int(pix.width() * self.zoom),
                int(pix.height() * self.zoom),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return pix

    def go_prev_chapter(self) -> None:
        if self.engine.mode == "reflowable" and self.current_chapter > 0:
            self.current_chapter -= 1
            self._pending_page_in_chapter = 0
            self._pending_anchor = ""
            self._render_reflowable()

    def go_next_chapter(self) -> None:
        if self.engine.mode == "reflowable" and self.current_chapter < self.engine.get_chapter_count() - 1:
            self.current_chapter += 1
            self._pending_page_in_chapter = 0
            self._pending_anchor = ""
            self._render_reflowable()

    def go_prev(self) -> None:
        if self.engine.mode == "reflowable":
            if self.web_view is not None:
                self.web_view.page().runJavaScript("if (window.__agora) window.__agora.prevPage();")
            elif self.current_chapter > 0:
                self.current_chapter -= 1
                self._render_current()
        else:
            step = 2 if self.comic_layout in ("double", "manga_rtl") else 1
            if self.current_page > 0:
                self.current_page = max(0, self.current_page - step)
                self._render_current()
                self.paged_scroll.verticalScrollBar().setValue(0)

    def go_next(self) -> None:
        if self.engine.mode == "reflowable":
            if self.web_view is not None:
                self.web_view.page().runJavaScript("if (window.__agora) window.__agora.nextPage();")
            elif self.current_chapter < self.engine.get_chapter_count() - 1:
                self.current_chapter += 1
                self._render_current()
        else:
            step = 2 if self.comic_layout in ("double", "manga_rtl") else 1
            total = self.engine.get_page_count()
            if self.current_page + step < total:
                self.current_page += step
                self._render_current()
                self.paged_scroll.verticalScrollBar().setValue(0)
            elif self.current_page < total - 1:
                self.current_page = total - 1
                self._render_current()

    def jump_to(self, chapter_idx: int, page_idx: int, anchor: str = "") -> None:
        if self.engine.mode == "reflowable":
            if (
                anchor
                and self._loaded_chapter == chapter_idx
                and self.web_view is not None
            ):
                js_anchor = json.dumps(anchor)
                self.web_view.page().runJavaScript(
                    f"if (window.__agora) window.__agora.goToAnchor({js_anchor});"
                )
                return
            self.current_chapter = chapter_idx
            self._pending_anchor = anchor
            self._pending_page_in_chapter = 0
        else:
            self.current_page = page_idx
        self._render_current()

    # ------------------------------------------------------------------
    # Control handlers
    # ------------------------------------------------------------------
    def _toggle_toc(self, checked: bool) -> None:
        self.toc_panel.setVisible(checked)

    def _on_toc_clicked(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        ch_idx = int(data[0])
        pg_idx = int(data[1])
        anchor = str(data[2]) if len(data) > 2 else ""
        self.jump_to(ch_idx, pg_idx, anchor=anchor)

    def _on_combo_loc_changed(self, idx: int) -> None:
        if idx < 0:
            return
        if self.engine.mode == "reflowable":
            self.current_chapter = idx
            self._pending_page_in_chapter = 0
            self._pending_anchor = ""
        else:
            self.current_page = idx
        self._render_current()

    def _toggle_paginated(self, checked: bool) -> None:
        self.paginated_mode = checked
        self.btn_paginated.setText("📄 Paginado" if checked else "📜 Scroll")
        self.settings.set("reader_paginated", checked)
        self._pending_page_in_chapter = 0
        self._render_current()

    def _adjust_font(self, delta: int) -> None:
        self.font_size = max(11, min(40, self.font_size + delta))
        self.settings.set("reader_font_size", self.font_size)
        self._render_current()

    def _on_reader_theme_changed(self) -> None:
        self.reader_theme_key = self.cmb_rtheme.currentData()
        self._render_current()

    def _toggle_bionic(self, checked: bool) -> None:
        self.bionic_mode = checked
        self._render_current()

    def _on_comic_layout_changed(self) -> None:
        self.comic_layout = self.cmb_layout.currentData()
        self._render_current()

    def _on_fit_changed(self) -> None:
        self.fit_mode = self.cmb_fit.currentData()
        self.zoom = 1.0
        self._render_current()

    def _adjust_zoom(self, delta: float) -> None:
        self.zoom = max(0.35, min(3.5, self.zoom + delta))
        self._render_current()

    def _rotate_90(self) -> None:
        self.rotation = (self.rotation + 90) % 360
        self._render_current()

    def _toggle_invert(self, checked: bool) -> None:
        self.invert_colors = checked
        self._render_current()

    def _run_search(self) -> None:
        q = self.ed_search.text().strip()
        self.search_list.clear()
        if not q:
            return
        hits = self.engine.search(q)
        for h in hits:
            it = QListWidgetItem(f"{h.label}\n{h.snippet}")
            it.setData(Qt.ItemDataRole.UserRole, (h.chapter_index, h.page_index))
            self.search_list.addItem(it)
        if not hits:
            self.search_list.addItem("Sin coincidencias.")
        self.toc_panel.setVisible(True)
        self.btn_toc.setChecked(True)
        self.toc_tabs.setCurrentIndex(1)
        if self.web_view is not None:
            self.web_view.findText(q)

    def _on_search_hit_clicked(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        ch_idx, pg_idx = data
        self.jump_to(ch_idx, pg_idx)
        if self.web_view is not None and self.ed_search.text().strip():
            QTimer.singleShot(180, lambda: self.web_view.findText(self.ed_search.text().strip()))

    def _capture_selected_quote(self) -> None:
        loc_idx = self.current_chapter
        loc_title = self.engine.get_chapter_title(loc_idx)
        if self.web_view is not None:
            self.web_view.page().runJavaScript(
                "window.getSelection().toString();",
                lambda sel: self._finish_quote(str(sel or ""), loc_idx, loc_title),
            )
        elif self.text_browser is not None:
            self._finish_quote(self.text_browser.textCursor().selectedText(), loc_idx, loc_title)

    def _finish_quote(self, text: str, loc_idx: int, loc_title: str) -> None:
        clean = text.strip()
        if not clean:
            clean, ok = QInputDialog.getMultiLineText(
                self, "Añadir cita", "No había texto seleccionado. Escribe o pega la cita:"
            )
            if not ok or not clean.strip():
                return
        self.quote_captured.emit(clean.strip(), loc_idx, loc_title)

    def _extract_page_text_quote(self) -> None:
        txt = self.engine.get_page_text(self.current_page).strip()
        if not txt:
            QMessageBox.information(self, "Texto de página", "Esta página es solo imagen (sin capa de texto extraíble).")
            return
        edited, ok = QInputDialog.getMultiLineText(
            self,
            f"Texto extraído — Página {self.current_page + 1}",
            "Edita el fragmento y pulsa Aceptar para guardarlo como cita:",
            txt[:1200],
        )
        if ok and edited.strip():
            self.quote_captured.emit(edited.strip(), self.current_page, f"Página {self.current_page + 1}")

    def _emit_bookmark(self) -> None:
        if self.engine.mode == "reflowable":
            total = max(1, self.engine.get_chapter_count())
            pct = ((self.current_chapter + 1) / total) * 100.0
            title = self.engine.get_chapter_title(self.current_chapter)
            self.bookmark_requested.emit(self.current_chapter, title, 0, pct, "")
        else:
            total = max(1, self.engine.get_page_count())
            pct = ((self.current_page + 1) / total) * 100.0
            self.bookmark_requested.emit(0, f"Página {self.current_page + 1}", self.current_page, pct, "")

    def eventFilter(self, obj, event: QEvent) -> bool:
        if self.paged_scroll is not None and obj is self.paged_scroll.viewport():
            if event.type() == QEvent.Type.Wheel and (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
                delta = 0.12 if event.angleDelta().y() > 0 else -0.12
                self._adjust_zoom(delta)
                return True
            if event.type() == QEvent.Type.Resize:
                QTimer.singleShot(30, self._render_paged)
        return super().eventFilter(obj, event)


# ----------------------------------------------------------------------
# Full Reader Tab with Split-View (Notes Studio OR 2nd Document Side-by-Side)
# ----------------------------------------------------------------------
class ReaderTab(QWidget):
    """Tab widget wrapping primary DocumentPane + toggleable Split Studio (Notes/Quotes OR 2nd Document)."""

    book_updated = Signal(int)

    def __init__(
        self,
        db: LibraryDatabase,
        settings: SettingsManager,
        book: dict[str, Any],
        *,
        open_split_notes: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.db = db
        self.settings = settings
        self.book = dict(book)
        self.book_id = int(book["id"])
        self._secondary_pane: DocumentPane | None = None
        self._split_mode = "notes" if open_split_notes else settings.get("default_split_mode", "none")

        self._build_ui()
        self._setup_shortcuts()
        self._start_reading_timer()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Top Split-View & Studio Strip ----
        strip = QFrame()
        strip.setObjectName("TopBar")
        slay = QHBoxLayout(strip)
        slay.setContentsMargins(12, 5, 12, 5)
        slay.setSpacing(8)

        lbl_title = QLabel(f"📖  {self.book['title']}")
        f = lbl_title.font()
        f.setBold(True)
        lbl_title.setFont(f)
        slay.addWidget(lbl_title)

        lbl_auth = QLabel(f"— {self.book['author']}")
        lbl_auth.setObjectName("SecondaryText")
        slay.addWidget(lbl_auth)
        slay.addStretch()

        self.btn_split_none = QPushButton("▣ Vista Única")
        self.btn_split_none.setObjectName("GhostButton")
        self.btn_split_none.setCheckable(True)
        self.btn_split_none.clicked.connect(lambda: self.set_split_mode("none"))

        self.btn_split_notes = QPushButton("◫ Dividir: Notas y Citas")
        self.btn_split_notes.setObjectName("GhostButton")
        self.btn_split_notes.setCheckable(True)
        self.btn_split_notes.clicked.connect(lambda: self.set_split_mode("notes"))

        self.btn_split_dual = QPushButton("◫ Dividir: 2º Documento")
        self.btn_split_dual.setObjectName("GhostButton")
        self.btn_split_dual.setCheckable(True)
        self.btn_split_dual.clicked.connect(lambda: self.set_split_mode("dual_doc"))

        slay.addWidget(self.btn_split_none)
        slay.addWidget(self.btn_split_notes)
        slay.addWidget(self.btn_split_dual)
        root.addWidget(strip)

        # ---- Main Horizontal Splitter ----
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(self.splitter, 1)

        # Left: Primary DocumentPane
        self.primary_pane = DocumentPane(
            Path(self.book["file_path"]),
            self.settings,
            initial_chapter=int(self.book.get("current_chapter", 0)),
            initial_page=int(self.book.get("current_page", 0)),
            is_secondary=False,
        )
        self.primary_pane.progress_changed.connect(self._on_progress_changed)
        self.primary_pane.quote_captured.connect(self._on_quote_captured)
        self.primary_pane.bookmark_requested.connect(self._on_bookmark_requested)
        self.splitter.addWidget(self.primary_pane)

        # Right: Studio Panel (Notes/Quotes/Bookmarks)
        self.studio_panel = self._build_studio_panel()
        self.splitter.addWidget(self.studio_panel)

        # Right Alternate: Secondary Document container
        self.dual_container = QFrame()
        self.dual_container.setObjectName("StudioPanel")
        self.dual_lay = QVBoxLayout(self.dual_container)
        self.dual_lay.setContentsMargins(0, 0, 0, 0)
        self.dual_lay.setSpacing(0)
        self._build_dual_picker_bar()
        self.splitter.addWidget(self.dual_container)

        self.set_split_mode(self._split_mode)
        self._refresh_studio_lists()

    def _build_studio_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("StudioPanel")
        panel.setMinimumWidth(300)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        head = QHBoxLayout()
        lbl = QLabel("CUADERNO DE ESTUDIO")
        lbl.setObjectName("SectionHeading")
        head.addWidget(lbl)
        head.addStretch()
        btn_exp = QPushButton("Exportar .md")
        btn_exp.clicked.connect(self._export_notes_md)
        head.addWidget(btn_exp)
        lay.addLayout(head)

        tabs = QTabWidget()

        # Tab A: Subrayados y Citas
        hl_tab = QWidget()
        hl_lay = QVBoxLayout(hl_tab)
        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("Color:"))
        self.cmb_hl_color = QComboBox()
        for name, hex_c in HIGHLIGHT_COLORS:
            self.cmb_hl_color.addItem(f"● {name}", hex_c)
        color_row.addWidget(self.cmb_hl_color, 1)
        btn_add_quote = QPushButton("+ Cita")
        btn_add_quote.setObjectName("PrimaryButton")
        btn_add_quote.clicked.connect(self._add_manual_quote)
        color_row.addWidget(btn_add_quote)
        hl_lay.addLayout(color_row)

        self.hl_list = QListWidget()
        self.hl_list.setWordWrap(True)
        self.hl_list.itemDoubleClicked.connect(self._jump_to_highlight)
        hl_lay.addWidget(self.hl_list, 1)

        btn_del_hl = QPushButton("Eliminar cita seleccionada")
        btn_del_hl.clicked.connect(self._delete_selected_highlight)
        hl_lay.addWidget(btn_del_hl)
        tabs.addTab(hl_tab, "❝ Citas")

        # Tab B: Marcadores
        bm_tab = QWidget()
        bm_lay = QVBoxLayout(bm_tab)
        self.bm_list = QListWidget()
        self.bm_list.itemClicked.connect(self._jump_to_bookmark)
        bm_lay.addWidget(self.bm_list, 1)
        btn_del_bm = QPushButton("Eliminar marcador")
        btn_del_bm.clicked.connect(self._delete_selected_bookmark)
        bm_lay.addWidget(btn_del_bm)
        tabs.addTab(bm_tab, "🔖 Marcadores")

        # Tab C: Notas Markdown libres
        notes_tab = QWidget()
        notes_lay = QVBoxLayout(notes_tab)
        self.ed_notes = QPlainTextEdit()
        self.ed_notes.setPlaceholderText(
            "Escribe aquí tus apuntes, resúmenes, ideas o glosario de este libro…\n"
            "(Se guarda automáticamente y se exporta en Markdown)."
        )
        self.ed_notes.setPlainText(self.book.get("studio_notes", ""))
        self._notes_timer = QTimer(self)
        self._notes_timer.setSingleShot(True)
        self._notes_timer.setInterval(700)
        self._notes_timer.timeout.connect(self._save_studio_notes)
        self.ed_notes.textChanged.connect(self._notes_timer.start)
        notes_lay.addWidget(self.ed_notes, 1)
        tabs.addTab(notes_tab, "📝 Notas")

        lay.addWidget(tabs, 1)
        return panel

    def _build_dual_picker_bar(self) -> None:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(8, 6, 8, 6)
        bl.addWidget(QLabel("2º Documento:"))

        self.cmb_second_book = QComboBox()
        self.cmb_second_book.setMinimumWidth(160)
        for b in self.db.list_books(sort_by="recent")[:80]:
            self.cmb_second_book.addItem(f"{b['title']} ({b['format'].upper()})", b["file_path"])
        bl.addWidget(self.cmb_second_book, 1)

        btn_load = QPushButton("Abrir")
        btn_load.setObjectName("PrimaryButton")
        btn_load.clicked.connect(self._load_selected_second_book)
        bl.addWidget(btn_load)

        btn_browse = QPushButton("Archivo…")
        btn_browse.clicked.connect(self._browse_second_file)
        bl.addWidget(btn_browse)

        self.dual_lay.addWidget(bar)
        self.dual_placeholder = QLabel(
            "Elige cualquier libro de tu biblioteca o un archivo de tu PC\n"
            "para leerlo en paralelo lado a lado."
        )
        self.dual_placeholder.setObjectName("SecondaryText")
        self.dual_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dual_lay.addWidget(self.dual_placeholder, 1)

    def set_split_mode(self, mode: str) -> None:
        self._split_mode = mode
        self.btn_split_none.setChecked(mode == "none")
        self.btn_split_notes.setChecked(mode == "notes")
        self.btn_split_dual.setChecked(mode == "dual_doc")

        self.studio_panel.setVisible(mode == "notes")
        self.dual_container.setVisible(mode == "dual_doc")

        if mode == "notes":
            self.splitter.setSizes([860, 360, 0])
        elif mode == "dual_doc":
            self.splitter.setSizes([620, 0, 620])
        else:
            self.splitter.setSizes([1200, 0, 0])

    def _load_selected_second_book(self) -> None:
        fp = self.cmb_second_book.currentData()
        if fp:
            self.open_secondary_document(Path(fp))

    def _browse_second_file(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(
            self, "Abrir segundo documento en vista dividida", self.settings.get("last_import_dir", "")
        )
        if fp:
            self.open_secondary_document(Path(fp))

    def open_secondary_document(self, path: Path) -> None:
        if not path.is_file():
            QMessageBox.warning(self, "Archivo no encontrado", f"No se encontró: {path}")
            return
        if self._secondary_pane is not None:
            self._secondary_pane.close_engine()
            self._secondary_pane.deleteLater()
            self._secondary_pane = None
        if self.dual_placeholder is not None:
            self.dual_placeholder.hide()
        try:
            self._secondary_pane = DocumentPane(path, self.settings, is_secondary=True)
            self.dual_lay.addWidget(self._secondary_pane, 1)
        except Exception as exc:
            QMessageBox.warning(self, "Error al abrir documento", str(exc))

    # ------------------------------------------------------------------
    # Persistence, Quotes, Bookmarks & Reading Timer
    # ------------------------------------------------------------------
    def _on_progress_changed(self, ch_idx: int, pg_idx: int, total: int, pct: float) -> None:
        self.db.update_reading_progress(
            self.book_id,
            current_chapter=ch_idx,
            current_page=pg_idx,
            total_pages_in_chapter=total,
            progress_percent=pct,
            page_count=total,
        )
        self.book_updated.emit(self.book_id)

    def _on_quote_captured(self, text: str, loc_idx: int, loc_title: str) -> None:
        note, _ = QInputDialog.getText(self, "Nota opcional para la cita", "Comentario personal (opcional):")
        color_hex = self.cmb_hl_color.currentData() or "#D4AF37"
        self.db.add_highlight(
            self.book_id,
            selected_text=text,
            chapter_index=loc_idx,
            chapter_title=loc_title,
            note=note or "",
            color_hex=color_hex,
        )
        self.set_split_mode("notes")
        self._refresh_studio_lists()

    def _add_manual_quote(self) -> None:
        txt, ok = QInputDialog.getMultiLineText(self, "Nueva cita", "Texto de la cita:")
        if ok and txt.strip():
            loc_idx = self.primary_pane.current_chapter if self.primary_pane.engine.mode == "reflowable" else self.primary_pane.current_page
            loc_title = (
                self.primary_pane.engine.get_chapter_title(loc_idx)
                if self.primary_pane.engine.mode == "reflowable"
                else f"Página {loc_idx + 1}"
            )
            self._on_quote_captured(txt.strip(), loc_idx, loc_title)

    def _on_bookmark_requested(self, ch_idx: int, title: str, pg_idx: int, pct: float, excerpt: str) -> None:
        note, ok = QInputDialog.getText(self, "Nuevo marcador", f"Etiqueta para {title} (opcional):")
        if not ok:
            return
        self.db.add_bookmark(
            self.book_id,
            chapter_index=ch_idx,
            chapter_title=title,
            page_index=pg_idx,
            progress_percent=pct,
            excerpt=excerpt,
            note=note.strip(),
        )
        self._refresh_studio_lists()

    def _refresh_studio_lists(self) -> None:
        self.hl_list.clear()
        for hl in self.db.list_highlights(self.book_id):
            txt = f"❝ {hl['selected_text']}"
            if hl["chapter_title"]:
                txt += f"\n— {hl['chapter_title']}"
            if hl["note"]:
                txt += f"\n📝 {hl['note']}"
            item = QListWidgetItem(txt)
            item.setData(Qt.ItemDataRole.UserRole, (int(hl["id"]), int(hl["chapter_index"])))
            item.setForeground(QColor(hl["color_hex"]))
            self.hl_list.addItem(item)

        self.bm_list.clear()
        for bm in self.db.list_bookmarks(self.book_id):
            label = f"🔖 {bm['chapter_title']} ({bm['progress_percent']:.0f}%)"
            if bm["note"]:
                label += f"\n{bm['note']}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, (int(bm["id"]), int(bm["chapter_index"]), int(bm["page_index"])))
            self.bm_list.addItem(item)

    def _jump_to_highlight(self, item: QListWidgetItem) -> None:
        _, loc_idx = item.data(Qt.ItemDataRole.UserRole)
        self.primary_pane.jump_to(loc_idx, loc_idx)

    def _jump_to_bookmark(self, item: QListWidgetItem) -> None:
        _, ch_idx, pg_idx = item.data(Qt.ItemDataRole.UserRole)
        self.primary_pane.jump_to(ch_idx, pg_idx)

    def _delete_selected_highlight(self) -> None:
        it = self.hl_list.currentItem()
        if not it:
            return
        hl_id, _ = it.data(Qt.ItemDataRole.UserRole)
        self.db.delete_highlight(hl_id)
        self._refresh_studio_lists()

    def _delete_selected_bookmark(self) -> None:
        it = self.bm_list.currentItem()
        if not it:
            return
        bm_id, _, _ = it.data(Qt.ItemDataRole.UserRole)
        self.db.delete_bookmark(bm_id)
        self._refresh_studio_lists()

    def _save_studio_notes(self) -> None:
        self.db.update_book_metadata(self.book_id, {"studio_notes": self.ed_notes.toPlainText()})

    def _export_notes_md(self) -> None:
        self._save_studio_notes()
        default = str(Path.home() / "Documents" / f"{self.book['title']}_notas.md")
        target, _ = QFileDialog.getSaveFileName(self, "Exportar notas a Markdown", default, "Markdown (*.md)")
        if target:
            export_book_notes_markdown(self.db, self.book_id, Path(target))
            QMessageBox.information(self, "Exportado", f"Notas guardadas en:\n{target}")

    def _safe_nav_next(self) -> None:
        from PySide6.QtWidgets import QApplication
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QPlainTextEdit)):
            return
        self.primary_pane.go_next()

    def _safe_nav_prev(self) -> None:
        from PySide6.QtWidgets import QApplication
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QPlainTextEdit)):
            return
        self.primary_pane.go_prev()

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, self._safe_nav_next)
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, self._safe_nav_prev)
        QShortcut(QKeySequence(Qt.Key.Key_PageDown), self, self._safe_nav_next)
        QShortcut(QKeySequence(Qt.Key.Key_PageUp), self, self._safe_nav_prev)
        QShortcut(QKeySequence("Ctrl+F"), self, lambda: self.primary_pane.ed_search.setFocus())

    def _start_reading_timer(self) -> None:
        self._read_timer = QTimer(self)
        self._read_timer.setInterval(30_000)
        self._read_timer.timeout.connect(self._tick_reading_time)
        self._read_timer.start()

    def _tick_reading_time(self) -> None:
        if self.isVisible() and self.settings.get("track_reading_time", True):
            self.db.add_reading_time(self.book_id, 30)

    def apply_global_settings(self) -> None:
        self.primary_pane.apply_global_settings()
        if self._secondary_pane is not None:
            self._secondary_pane.apply_global_settings()

    def cleanup(self) -> None:
        self._read_timer.stop()
        self._save_studio_notes()
        self.primary_pane.close_engine()
        if self._secondary_pane is not None:
            self._secondary_pane.close_engine()
