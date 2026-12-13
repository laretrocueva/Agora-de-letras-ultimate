"""Universal Multi-Tab Reader v2.0 with Open Book 2-Page, Persistent Visual Highlights,
Floating Selection Bar, Comic Loupe & Auto-Crop, Thumbnail Strip, Spoiler-Free AI Studio,
Audiobook TTS + Offline Ambient Mixer + Pomodoro, and Dual-Document Split View!
"""

from __future__ import annotations

import base64
import json
import tempfile
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
    QTransform,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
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

from ..core.ai_studio import (
    generate_hasta_aqui_summary,
    generate_podcast_script,
    generate_xray_characters,
    translate_text_instant,
)
from ..core.audio_ambient import AMBIENT_CHANNELS, TTS_VOICES, AmbientSoundMixer, AudiobookTtsController
from ..core.card_generator import generate_quote_card_png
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


# ----------------------------------------------------------------------
# Interactive Magnifying Loupe Label for Comics & PDFs
# ----------------------------------------------------------------------
class LoupePageLabel(QLabel):
    """QLabel with an optional circular gold-rimmed 2.4x magnifying loupe on hover/drag."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMouseTracking(True)
        self._loupe_enabled = False
        self._mouse_pos: QPoint | None = None
        self._source_pixmap: QPixmap | None = None

    def set_loupe_enabled(self, enabled: bool) -> None:
        self._loupe_enabled = enabled
        self.setCursor(Qt.CursorShape.CrossCursor if enabled else Qt.CursorShape.ArrowCursor)
        self.update()

    def set_page_pixmap(self, display_pix: QPixmap, source_pix: QPixmap | None = None) -> None:
        self._source_pixmap = source_pix or display_pix
        self.setPixmap(display_pix)
        self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._loupe_enabled:
            self._mouse_pos = event.position().toPoint()
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._mouse_pos = None
        if self._loupe_enabled:
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self._loupe_enabled or self._mouse_pos is None or self._source_pixmap is None:
            return
        disp = self.pixmap()
        if disp is None or disp.isNull():
            return

        # Compute displayed pixmap rect inside label
        ox = (self.width() - disp.width()) // 2
        oy = (self.height() - disp.height()) // 2
        mx, my = self._mouse_pos.x(), self._mouse_pos.y()
        if not (ox <= mx <= ox + disp.width() and oy <= my <= oy + disp.height()):
            return

        rel_x = (mx - ox) / max(1, disp.width())
        rel_y = (my - oy) / max(1, disp.height())

        radius = 95
        zoom_factor = 2.35
        src = self._source_pixmap
        crop_w = max(24, int((radius * 2) / zoom_factor * (src.width() / max(1, disp.width()))))
        crop_h = max(24, int((radius * 2) / zoom_factor * (src.height() / max(1, disp.height()))))
        sx = int(rel_x * src.width()) - crop_w // 2
        sy = int(rel_y * src.height()) - crop_h // 2
        sx = max(0, min(src.width() - crop_w, sx))
        sy = max(0, min(src.height() - crop_h, sy))

        patch = src.copy(QRect(sx, sy, crop_w, crop_h)).scaled(
            radius * 2, radius * 2,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        lens_rect = QRect(mx - radius, my - radius, radius * 2, radius * 2)
        clip = QPainterPath()
        clip.addEllipse(lens_rect)
        painter.setClipPath(clip)
        painter.drawPixmap(lens_rect.topLeft(), patch)
        painter.setClipping(False)
        pen = QPen(QColor("#C8AE78"))
        pen.setWidth(3)
        painter.setPen(pen)
        painter.drawEllipse(lens_rect)
        painter.end()


# ----------------------------------------------------------------------
# Background Worker for AI Studio & Translation
# ----------------------------------------------------------------------
class _AiTaskWorker(QThread):
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        try:
            res = self._fn()
            self.done.emit(str(res or ""))
        except Exception as exc:
            self.failed.emit(str(exc))


# ----------------------------------------------------------------------
# Universal Document Pane v2.0
# ----------------------------------------------------------------------
class DocumentPane(QWidget):
    """Self-contained v2 reader pane for ANY reflowable or paged/comic document."""

    progress_changed = Signal(int, int, int, float)          # chapter_idx, page_idx, total_items, pct
    quote_captured = Signal(str, int, str, str)              # text, loc_idx, loc_title, color_hex
    bookmark_requested = Signal(int, str, int, float, str)
    quote_card_requested = Signal(str)

    def __init__(
        self,
        file_path: Path,
        settings: SettingsManager,
        *,
        db: LibraryDatabase | None = None,
        book_id: int | None = None,
        initial_chapter: int = 0,
        initial_page: int = 0,
        is_secondary: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.file_path = Path(file_path)
        self.settings = settings
        self.db = db
        self.book_id = book_id
        self.is_secondary = is_secondary

        # Reflowable settings
        self.reader_theme_key = settings.get("reader_theme", "inherit")
        self.font_family = settings.get("reader_font_family", "Georgia")
        self.font_size = int(settings.get("reader_font_size", 18))
        self.line_height = float(settings.get("reader_line_height", 1.65))
        self.margin_h = int(settings.get("reader_margin_h", 64))
        self.max_width = int(settings.get("reader_max_width", 860))
        self.text_align = settings.get("reader_text_align", "justify")
        self.bionic_mode = bool(settings.get("reader_bionic_mode", False))
        self.layout_mode = str(settings.get("reader_layout_mode", "paginated"))  # paginated | two_page | scroll
        self.paginated_mode = self.layout_mode != "scroll"
        self.warm_filter = int(settings.get("reader_warm_filter", 0))

        # Local-file render & pagination state
        self._render_dir = tempfile.TemporaryDirectory(prefix="agora_view_")
        self._render_seq = 0
        self._loaded_chapter: int | None = None
        self._page_in_chapter = max(0, initial_page)
        self._pages_in_chapter = 1
        self._pending_page_in_chapter = max(0, initial_page)
        self._pending_anchor = ""
        self._translate_worker: _AiTaskWorker | None = None

        # Paged / Comic Pro settings
        self.comic_layout = settings.get("comic_layout", "single")      # single | double | manga_rtl
        self.fit_mode = settings.get("comic_fit_mode", "fit_page")
        self.zoom = 1.0
        self.rotation = 0
        self.brightness = float(settings.get("comic_brightness", 1.0))
        self.contrast = float(settings.get("comic_contrast", 1.0))
        self.gamma = float(settings.get("comic_gamma", 1.0))
        self.sharpen = bool(settings.get("comic_sharpen", False))
        self.invert_colors = bool(settings.get("comic_invert_colors", False))
        self.auto_crop = bool(settings.get("comic_auto_crop", False))
        self.loupe_enabled = False
        self.pdf_dpi = int(settings.get("pdf_render_dpi", 160))
        self._thumbs_loaded = False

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
        bar_lay.setSpacing(5)

        self.btn_toc = QPushButton("☰ Índice")
        self.btn_toc.setObjectName("GhostButton")
        self.btn_toc.setCheckable(True)
        self.btn_toc.setChecked(not self.is_secondary)
        self.btn_toc.clicked.connect(self._toggle_toc)
        bar_lay.addWidget(self.btn_toc)

        if self.engine.mode == "reflowable":
            self.btn_prev_ch = QPushButton("⏮")
            self.btn_prev_ch.setFixedWidth(30)
            self.btn_prev_ch.setToolTip("Capítulo anterior")
            self.btn_prev_ch.clicked.connect(self.go_prev_chapter)
            bar_lay.addWidget(self.btn_prev_ch)

        self.btn_prev = QPushButton("◀")
        self.btn_prev.setFixedWidth(32)
        self.btn_prev.setToolTip("Página anterior (← / RePág)")
        self.btn_prev.clicked.connect(self.go_prev)
        bar_lay.addWidget(self.btn_prev)

        self.cmb_loc = QComboBox()
        self.cmb_loc.setMinimumWidth(130)
        self.cmb_loc.setMaximumWidth(230)
        bar_lay.addWidget(self.cmb_loc)

        self.btn_next = QPushButton("▶")
        self.btn_next.setFixedWidth(32)
        self.btn_next.setToolTip("Página siguiente (→ / AvPág / Espacio)")
        self.btn_next.clicked.connect(self.go_next)
        bar_lay.addWidget(self.btn_next)

        if self.engine.mode == "reflowable":
            self.btn_next_ch = QPushButton("⏭")
            self.btn_next_ch.setFixedWidth(30)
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
        self.ed_search.setPlaceholderText("Buscar…")
        self.ed_search.setMaximumWidth(145)
        self.ed_search.returnPressed.connect(self._run_search)
        bar_lay.addWidget(self.ed_search)

        root.addWidget(bar)

        # ---- Main Area: TOC/Search Left + Reader Viewport Right ----
        self.inner_split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(self.inner_split, 1)

        self.toc_panel = QFrame()
        self.toc_panel.setObjectName("Sidebar")
        self.toc_panel.setMinimumWidth(185)
        self.toc_panel.setMaximumWidth(300)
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
            self.thumb_strip = None
        else:
            self.web_view = None
            self.text_browser = None
            paged_wrap = QWidget()
            pw_lay = QVBoxLayout(paged_wrap)
            pw_lay.setContentsMargins(0, 0, 0, 0)
            pw_lay.setSpacing(0)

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

            self.lbl_page_left = LoupePageLabel()
            self.lbl_page_right = LoupePageLabel()
            self.lbl_page_right.hide()
            self.page_holder_lay.addWidget(self.lbl_page_left)
            self.page_holder_lay.addWidget(self.lbl_page_right)

            self.paged_scroll.setWidget(self.page_holder)
            pw_lay.addWidget(self.paged_scroll, 1)

            # Bottom horizontal Thumbnail Strip (toggleable!)
            self.thumb_strip = QListWidget()
            self.thumb_strip.setViewMode(QListView.ViewMode.IconMode)
            self.thumb_strip.setFlow(QListView.Flow.LeftToRight)
            self.thumb_strip.setWrapping(False)
            self.thumb_strip.setIconSize(QSize(68, 96))
            self.thumb_strip.setGridSize(QSize(84, 118))
            self.thumb_strip.setFixedHeight(130)
            self.thumb_strip.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.thumb_strip.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.thumb_strip.itemClicked.connect(self._on_thumb_clicked)
            self.thumb_strip.setVisible(False)
            pw_lay.addWidget(self.thumb_strip)

            self.inner_split.addWidget(paged_wrap)

        self.inner_split.setSizes([215, 920])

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
        btn_smaller.setFixedWidth(32)
        btn_smaller.clicked.connect(lambda: self._adjust_font(-2))
        btn_bigger = QPushButton("A+")
        btn_bigger.setFixedWidth(32)
        btn_bigger.clicked.connect(lambda: self._adjust_font(2))
        bar_lay.addWidget(btn_smaller)
        bar_lay.addWidget(btn_bigger)

        self.cmb_read_layout = QComboBox()
        self.cmb_read_layout.addItem("📄 1 Página", "paginated")
        self.cmb_read_layout.addItem("📖 Libro Abierto (2 Pág.)", "two_page")
        self.cmb_read_layout.addItem("📜 Scroll Continuo", "scroll")
        lidx = self.cmb_read_layout.findData(self.layout_mode)
        if lidx >= 0:
            self.cmb_read_layout.setCurrentIndex(lidx)
        self.cmb_read_layout.currentIndexChanged.connect(self._on_read_layout_changed)
        bar_lay.addWidget(self.cmb_read_layout)

        self.cmb_rtheme = QComboBox()
        self.cmb_rtheme.addItem("Tema: App", "inherit")
        for k, pal in THEMES.items():
            self.cmb_rtheme.addItem(pal.label.split("(")[0].strip(), k)
        idx = self.cmb_rtheme.findData(self.reader_theme_key)
        if idx >= 0:
            self.cmb_rtheme.setCurrentIndex(idx)
        self.cmb_rtheme.currentIndexChanged.connect(self._on_reader_theme_changed)
        bar_lay.addWidget(self.cmb_rtheme)

        self.btn_bionic = QPushButton("Biónica")
        self.btn_bionic.setObjectName("GhostButton")
        self.btn_bionic.setCheckable(True)
        self.btn_bionic.setChecked(self.bionic_mode)
        self.btn_bionic.setToolTip("Lectura Biónica: resalta el inicio de cada palabra")
        self.btn_bionic.clicked.connect(self._toggle_bionic)
        bar_lay.addWidget(self.btn_bionic)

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
        btn_zo.setFixedWidth(28)
        btn_zo.clicked.connect(lambda: self._adjust_zoom(-0.15))
        btn_zi = QPushButton("+")
        btn_zi.setFixedWidth(28)
        btn_zi.clicked.connect(lambda: self._adjust_zoom(0.15))
        bar_lay.addWidget(btn_zo)
        bar_lay.addWidget(btn_zi)

        btn_rot = QPushButton("↻")
        btn_rot.setFixedWidth(30)
        btn_rot.setToolTip("Rotar 90°")
        btn_rot.clicked.connect(self._rotate_90)
        bar_lay.addWidget(btn_rot)

        self.btn_loupe = QPushButton("🔍 Lupa")
        self.btn_loupe.setObjectName("GhostButton")
        self.btn_loupe.setCheckable(True)
        self.btn_loupe.setToolTip("Lupa circular interactiva 2.4x sobre el cómic/PDF")
        self.btn_loupe.clicked.connect(self._toggle_loupe)
        bar_lay.addWidget(self.btn_loupe)

        self.btn_crop = QPushButton("✂ Recorte")
        self.btn_crop.setObjectName("GhostButton")
        self.btn_crop.setCheckable(True)
        self.btn_crop.setChecked(self.auto_crop)
        self.btn_crop.setToolTip("Recortar automáticamente márgenes blancos de escaneos")
        self.btn_crop.clicked.connect(self._toggle_auto_crop)
        bar_lay.addWidget(self.btn_crop)

        self.btn_thumbs = QPushButton("🎞️")
        self.btn_thumbs.setObjectName("GhostButton")
        self.btn_thumbs.setCheckable(True)
        self.btn_thumbs.setToolTip("Mostrar tira inferior de miniaturas")
        self.btn_thumbs.clicked.connect(self._toggle_thumbs)
        bar_lay.addWidget(self.btn_thumbs)

        self.btn_invert = QPushButton("🌙")
        self.btn_invert.setObjectName("GhostButton")
        self.btn_invert.setCheckable(True)
        self.btn_invert.setChecked(self.invert_colors)
        self.btn_invert.setToolTip("Invertir colores para lectura nocturna")
        self.btn_invert.clicked.connect(self._toggle_invert)
        bar_lay.addWidget(self.btn_invert)

        btn_txt = QPushButton("📝")
        btn_txt.setObjectName("GhostButton")
        btn_txt.setToolTip("Extraer texto / citar de esta página PDF")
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

    def get_current_plain_text(self) -> str:
        """Extract plain text of the currently visible chapter or PDF page (for TTS)."""
        if self.engine.mode == "reflowable":
            raw = self.engine.get_chapter_html(self.current_chapter)
            return BeautifulSoup(raw, "html.parser").get_text(" ", strip=True)
        return self.engine.get_page_text(self.current_page).strip()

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
        self.auto_crop = bool(self.settings.get("comic_auto_crop", False))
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
            "reader_layout_mode": self.layout_mode,
        })

        chapter_hls = (
            self.db.list_highlights_for_chapter(self.book_id, self.current_chapter)
            if (self.db is not None and self.book_id is not None)
            else []
        )
        full_html = build_reader_html_document(
            body, pal, cfg, layout_mode=self.layout_mode, highlights=chapter_hls
        )
        self._loaded_chapter = self.current_chapter

        if self.web_view is not None:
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
        mode_tag = {"paginated": "Paginado", "two_page": "Libro Abierto", "scroll": "Scroll"}.get(
            self.layout_mode, "Paginado"
        )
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
                75,
                lambda a=js_anchor: self.web_view.page().runJavaScript(
                    f"if (window.__agora) {{ window.__agora.recalc(false); window.__agora.goToAnchor({a}); }}"
                ),
            )
        elif target_page != 0:
            QTimer.singleShot(
                75,
                lambda p=target_page: self.web_view.page().runJavaScript(
                    f"if (window.__agora) {{ window.__agora.recalc(false); window.__agora.goToPage({p}); }}"
                ),
            )

    @staticmethod
    def _decode_b64(b64_str: str) -> str:
        try:
            return base64.b64decode(b64_str).decode("utf-8", errors="replace").strip()
        except Exception:
            return ""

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
                self._pending_page_in_chapter = -1
                self._pending_anchor = ""
                self._render_reflowable()
        elif title.startswith("AGORA_HL:"):
            parts = title.split(":")
            if len(parts) >= 3:
                color = parts[1]
                txt = self._decode_b64(parts[2])
                if txt:
                    self.quote_captured.emit(
                        txt, self.current_chapter, self.engine.get_chapter_title(self.current_chapter), color
                    )
        elif title.startswith("AGORA_TR:"):
            parts = title.split(":")
            if len(parts) >= 2:
                txt = self._decode_b64(parts[1])
                if txt:
                    self._show_instant_translation(txt)
        elif title.startswith("AGORA_RAE:"):
            parts = title.split(":")
            if len(parts) >= 2:
                txt = self._decode_b64(parts[1]).split()[0] if self._decode_b64(parts[1]) else ""
                if txt:
                    webbrowser.open(f"https://dle.rae.es/{urllib.parse.quote(txt)}")
        elif title.startswith("AGORA_WIKI:"):
            parts = title.split(":")
            if len(parts) >= 2:
                txt = self._decode_b64(parts[1])
                if txt:
                    webbrowser.open(f"https://es.wikipedia.org/wiki/Special:Search?search={urllib.parse.quote(txt)}")
        elif title.startswith("AGORA_CARD:"):
            parts = title.split(":")
            if len(parts) >= 2:
                txt = self._decode_b64(parts[1])
                if txt:
                    self.quote_card_requested.emit(txt)

    def _show_instant_translation(self, text: str) -> None:
        target = self.settings.get("translate_target_lang", "es")
        self.lbl_status_left.setText("🌐 Traduciendo selección…")
        self._translate_worker = _AiTaskWorker(lambda: translate_text_instant(text, target_lang=target))
        self._translate_worker.done.connect(
            lambda res: QMessageBox.information(
                self, "🌐 Traductor instantáneo", f"<b>Original:</b><br/>{text[:260]}<br/><br/><b>Traducción ({target.upper()}):</b><br/>{res}"
            )
        )
        self._translate_worker.start()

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

        disp1, src1 = self._render_single_pixmap(p1_idx, half_width=is_dual)
        disp2, src2 = self._render_single_pixmap(p2_idx, half_width=True) if is_dual else (None, None)

        if is_dual and disp2 is not None:
            if self.comic_layout == "manga_rtl":
                self.lbl_page_left.set_page_pixmap(disp2, src2)
                self.lbl_page_right.set_page_pixmap(disp1, src1)
            else:
                self.lbl_page_left.set_page_pixmap(disp1, src1)
                self.lbl_page_right.set_page_pixmap(disp2, src2)
            self.lbl_page_right.show()
        else:
            self.lbl_page_left.set_page_pixmap(disp1, src1)
            self.lbl_page_right.hide()

        self.cmb_loc.blockSignals(True)
        self.cmb_loc.setCurrentIndex(self.current_page)
        self.cmb_loc.blockSignals(False)

        pct = min(100.0, ((self.current_page + (2 if is_dual else 1)) / total) * 100.0)
        span = f"{self.current_page + 1}-{self.current_page + 2}" if is_dual else f"{self.current_page + 1}"
        mode_lbl = {"single": "Simple", "double": "Doble", "manga_rtl": "Manga RTL"}[self.comic_layout]
        crop_lbl = " · Recorte" if self.auto_crop else ""
        self.lbl_status_left.setText(
            f"{self.engine.metadata.title}  ·  {mode_lbl}{crop_lbl}  ·  Zoom {int(self.zoom * 100)}%"
        )
        self.lbl_status_right.setText(f"Pág. {span} / {total}  ({pct:.0f}%)")
        self.progress_changed.emit(0, self.current_page, total, pct)

    def _render_single_pixmap(self, page_index: int, half_width: bool = False) -> tuple[QPixmap, QPixmap]:
        raw = self.engine.render_page_bytes(
            page_index,
            dpi=self.pdf_dpi,
            zoom=max(1.0, self.zoom),
            brightness=self.brightness,
            contrast=self.contrast,
            gamma=self.gamma,
            sharpen=self.sharpen,
            invert=self.invert_colors,
            auto_crop=self.auto_crop,
        )
        if not raw:
            return QPixmap(), QPixmap()
        img = QImage.fromData(raw)
        src_pix = QPixmap.fromImage(img)
        if self.rotation % 360 != 0:
            src_pix = src_pix.transformed(QTransform().rotate(self.rotation), Qt.TransformationMode.SmoothTransformation)

        vp = self.paged_scroll.viewport().size()
        avail_w = max(240, (vp.width() - 40) // (2 if half_width else 1))
        avail_h = max(240, vp.height() - 32)

        if self.fit_mode == "fit_page":
            disp = src_pix.scaled(
                int(avail_w * self.zoom), int(avail_h * self.zoom),
                Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
            )
        elif self.fit_mode == "fit_width":
            disp = src_pix.scaledToWidth(int(avail_w * self.zoom), Qt.TransformationMode.SmoothTransformation)
        elif self.fit_mode == "fit_height":
            disp = src_pix.scaledToHeight(int(avail_h * self.zoom), Qt.TransformationMode.SmoothTransformation)
        else:
            disp = (
                src_pix.scaled(
                    int(src_pix.width() * self.zoom), int(src_pix.height() * self.zoom),
                    Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
                )
                if abs(self.zoom - 1.0) > 0.02
                else src_pix
            )
        return disp, src_pix

    def _populate_thumbnails(self) -> None:
        if self._thumbs_loaded or self.thumb_strip is None:
            return
        self._thumbs_loaded = True
        total = min(self.engine.get_page_count(), 120)
        self.thumb_strip.clear()
        for p in range(total):
            raw = self.engine.render_page_bytes(p, dpi=60, zoom=0.5)
            icon = QIcon()
            if raw:
                pix = QPixmap.fromImage(QImage.fromData(raw)).scaled(
                    68, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
                icon = QIcon(pix)
            it = QListWidgetItem(icon, f"{p + 1}")
            it.setData(Qt.ItemDataRole.UserRole, p)
            self.thumb_strip.addItem(it)

    def _on_thumb_clicked(self, item: QListWidgetItem) -> None:
        p = int(item.data(Qt.ItemDataRole.UserRole))
        self.current_page = p
        self._render_paged()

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
            if anchor and self._loaded_chapter == chapter_idx and self.web_view is not None:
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
        self.jump_to(int(data[0]), int(data[1]), anchor=str(data[2]) if len(data) > 2 else "")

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

    def _on_read_layout_changed(self) -> None:
        self.layout_mode = self.cmb_read_layout.currentData() or "paginated"
        self.paginated_mode = self.layout_mode != "scroll"
        self.settings.set("reader_layout_mode", self.layout_mode)
        self.settings.set("reader_paginated", self.paginated_mode)
        self._pending_page_in_chapter = 0
        self._render_current()

    def _toggle_paginated(self, checked: bool) -> None:
        self.layout_mode = "paginated" if checked else "scroll"
        self.paginated_mode = checked
        if hasattr(self, "cmb_read_layout"):
            i = self.cmb_read_layout.findData(self.layout_mode)
            if i >= 0:
                self.cmb_read_layout.blockSignals(True)
                self.cmb_read_layout.setCurrentIndex(i)
                self.cmb_read_layout.blockSignals(False)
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

    def _toggle_loupe(self, checked: bool) -> None:
        self.loupe_enabled = checked
        self.lbl_page_left.set_loupe_enabled(checked)
        self.lbl_page_right.set_loupe_enabled(checked)

    def _toggle_auto_crop(self, checked: bool) -> None:
        self.auto_crop = checked
        self._render_current()

    def _toggle_thumbs(self, checked: bool) -> None:
        if self.thumb_strip is None:
            return
        if checked:
            self._populate_thumbnails()
        self.thumb_strip.setVisible(checked)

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
        self.jump_to(int(data[0]), int(data[1]))
        if self.web_view is not None and self.ed_search.text().strip():
            QTimer.singleShot(200, lambda: self.web_view.findText(self.ed_search.text().strip()))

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
            self.quote_captured.emit(edited.strip(), self.current_page, f"Página {self.current_page + 1}", "#D4AF37")

    def _emit_bookmark(self) -> None:
        if self.engine.mode == "reflowable":
            total = max(1, self.engine.get_chapter_count())
            pct = ((self.current_chapter + 1) / total) * 100.0
            title = self.engine.get_chapter_title(self.current_chapter)
            self.bookmark_requested.emit(self.current_chapter, title, self._page_in_chapter, pct, "")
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
# Full Reader Tab v2.0 (Notes + AI Sin Spoilers + Audio/Ambiente/Pomodoro + Dual Doc)
# ----------------------------------------------------------------------
class ReaderTab(QWidget):
    """Multi-tab reader with toggleable Studio Panel (Notes/Quotes/AI/Audio) OR 2nd Document."""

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

        self._ambient = AmbientSoundMixer(self)
        self._tts = AudiobookTtsController(self)
        self._ai_worker: _AiTaskWorker | None = None

        # Pomodoro timer state
        self._pomo_total_sec = int(settings.get("pomodoro_minutes", 25)) * 60
        self._pomo_rem_sec = self._pomo_total_sec
        self._pomo_timer = QTimer(self)
        self._pomo_timer.setInterval(1000)
        self._pomo_timer.timeout.connect(self._tick_pomodoro)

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
        slay.setSpacing(6)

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

        self.btn_split_notes = QPushButton("◫ Notas y Citas")
        self.btn_split_notes.setObjectName("GhostButton")
        self.btn_split_notes.setCheckable(True)
        self.btn_split_notes.clicked.connect(lambda: self.set_split_mode("notes"))

        self.btn_split_ai = QPushButton("✨ IA Sin Spoilers")
        self.btn_split_ai.setObjectName("GhostButton")
        self.btn_split_ai.setCheckable(True)
        self.btn_split_ai.clicked.connect(lambda: self.set_split_mode("ai"))

        self.btn_split_audio = QPushButton("🎧 Audio & Ambiente")
        self.btn_split_audio.setObjectName("GhostButton")
        self.btn_split_audio.setCheckable(True)
        self.btn_split_audio.clicked.connect(lambda: self.set_split_mode("audio"))

        self.btn_split_dual = QPushButton("◫ 2º Documento")
        self.btn_split_dual.setObjectName("GhostButton")
        self.btn_split_dual.setCheckable(True)
        self.btn_split_dual.clicked.connect(lambda: self.set_split_mode("dual_doc"))

        for b in (self.btn_split_none, self.btn_split_notes, self.btn_split_ai, self.btn_split_audio, self.btn_split_dual):
            slay.addWidget(b)
        root.addWidget(strip)

        # ---- Main Horizontal Splitter ----
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(self.splitter, 1)

        self.primary_pane = DocumentPane(
            Path(self.book["file_path"]),
            self.settings,
            db=self.db,
            book_id=self.book_id,
            initial_chapter=int(self.book.get("current_chapter", 0)),
            initial_page=int(self.book.get("current_page", 0)),
            is_secondary=False,
        )
        self.primary_pane.progress_changed.connect(self._on_progress_changed)
        self.primary_pane.quote_captured.connect(self._on_quote_captured)
        self.primary_pane.bookmark_requested.connect(self._on_bookmark_requested)
        self.primary_pane.quote_card_requested.connect(self._export_quote_card_png)
        self.splitter.addWidget(self.primary_pane)

        self.studio_panel = self._build_studio_panel()
        self.splitter.addWidget(self.studio_panel)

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
        panel.setMinimumWidth(330)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        head = QHBoxLayout()
        lbl = QLabel("ESTUDIO ÁGORA v2")
        lbl.setObjectName("SectionHeading")
        head.addWidget(lbl)
        head.addStretch()
        btn_exp = QPushButton("Exportar .md")
        btn_exp.clicked.connect(self._export_notes_md)
        head.addWidget(btn_exp)
        lay.addLayout(head)

        self.studio_tabs = QTabWidget()

        # Tab 0: Citas y Subrayados (+ Tarjeta PNG!)
        hl_tab = QWidget()
        hl_lay = QVBoxLayout(hl_tab)
        color_row = QHBoxLayout()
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

        hl_actions = QHBoxLayout()
        btn_card = QPushButton("🖼️ Tarjeta PNG")
        btn_card.setObjectName("PrimaryButton")
        btn_card.clicked.connect(self._export_selected_quote_card)
        btn_del_hl = QPushButton("🗑 Eliminar")
        btn_del_hl.clicked.connect(self._delete_selected_highlight)
        hl_actions.addWidget(btn_card)
        hl_actions.addWidget(btn_del_hl)
        hl_lay.addLayout(hl_actions)
        self.studio_tabs.addTab(hl_tab, "❝ Citas")

        # Tab 1: Marcadores
        bm_tab = QWidget()
        bm_lay = QVBoxLayout(bm_tab)
        self.bm_list = QListWidget()
        self.bm_list.itemClicked.connect(self._jump_to_bookmark)
        bm_lay.addWidget(self.bm_list, 1)
        btn_del_bm = QPushButton("Eliminar marcador")
        btn_del_bm.clicked.connect(self._delete_selected_bookmark)
        bm_lay.addWidget(btn_del_bm)
        self.studio_tabs.addTab(bm_tab, "🔖")

        # Tab 2: Notas Markdown
        notes_tab = QWidget()
        notes_lay = QVBoxLayout(notes_tab)
        self.ed_notes = QPlainTextEdit()
        self.ed_notes.setPlaceholderText("Apuntes, ideas y glosario de este libro (guardado automático)…")
        self.ed_notes.setPlainText(self.book.get("studio_notes", ""))
        self._notes_timer = QTimer(self)
        self._notes_timer.setSingleShot(True)
        self._notes_timer.setInterval(700)
        self._notes_timer.timeout.connect(self._save_studio_notes)
        self.ed_notes.textChanged.connect(self._notes_timer.start)
        notes_lay.addWidget(self.ed_notes, 1)
        self.studio_tabs.addTab(notes_tab, "📝 Notas")

        # Tab 3: IA Sin Spoilers («Hasta aquí», «X-Ray», Podcast Sofía & Mateo)
        ai_tab = QWidget()
        ai_lay = QVBoxLayout(ai_tab)
        ai_lay.setSpacing(8)
        ai_info = QLabel("Analiza EXCLUSIVAMENTE hasta tu capítulo actual (cero spoilers). Funciona 100% offline o con Gemini 2.5 Flash.")
        ai_info.setObjectName("SecondaryText")
        ai_info.setWordWrap(True)
        ai_lay.addWidget(ai_info)

        ai_btns = QHBoxLayout()
        btn_hasta = QPushButton("📖 Hasta aquí")
        btn_hasta.setObjectName("PrimaryButton")
        btn_hasta.clicked.connect(lambda: self._run_ai_mode("hasta_aqui"))
        btn_xray = QPushButton("🔎 X-Ray")
        btn_xray.clicked.connect(lambda: self._run_ai_mode("xray"))
        btn_pod = QPushButton("🎙️ Podcast")
        btn_pod.clicked.connect(lambda: self._run_ai_mode("podcast"))
        ai_btns.addWidget(btn_hasta)
        ai_btns.addWidget(btn_xray)
        ai_btns.addWidget(btn_pod)
        ai_lay.addLayout(ai_btns)

        self.ed_ai_out = QPlainTextEdit()
        self.ed_ai_out.setReadOnly(True)
        self.ed_ai_out.setPlaceholderText("Pulsa «Hasta aquí», «X-Ray» o «Podcast» para generar tu análisis sin spoilers…")
        ai_lay.addWidget(self.ed_ai_out, 1)

        btn_speak_ai = QPushButton("🔊 Escuchar resultado en voz alta")
        btn_speak_ai.clicked.connect(self._speak_ai_output)
        ai_lay.addWidget(btn_speak_ai)
        self.studio_tabs.addTab(ai_tab, "✨ IA")

        # Tab 4: Audio TTS + Mezclador Ambiente Offline + Pomodoro
        aud_tab = QWidget()
        aud_lay = QVBoxLayout(aud_tab)
        aud_lay.setSpacing(10)

        lbl_tts = QLabel("AUDIOLIBRO TTS (NEURAL / OFFLINE)")
        lbl_tts.setObjectName("SectionHeading")
        aud_lay.addWidget(lbl_tts)

        self.cmb_tts_voice = QComboBox()
        for label, vid in TTS_VOICES:
            self.cmb_tts_voice.addItem(label, vid)
        vidx = self.cmb_tts_voice.findData(self.settings.get("tts_voice", "es-ES-AlvaroNeural"))
        if vidx >= 0:
            self.cmb_tts_voice.setCurrentIndex(vidx)
        aud_lay.addWidget(self.cmb_tts_voice)

        rate_row = QHBoxLayout()
        rate_row.addWidget(QLabel("Velocidad:"))
        self.sl_tts_rate = QSlider(Qt.Orientation.Horizontal)
        self.sl_tts_rate.setRange(75, 200)
        self.sl_tts_rate.setValue(int(float(self.settings.get("tts_rate", 1.0)) * 100))
        self.lbl_tts_rate = QLabel(f"{self.sl_tts_rate.value() / 100:.2f}x")
        self.sl_tts_rate.valueChanged.connect(lambda v: self.lbl_tts_rate.setText(f"{v / 100:.2f}x"))
        rate_row.addWidget(self.sl_tts_rate, 1)
        rate_row.addWidget(self.lbl_tts_rate)
        aud_lay.addLayout(rate_row)

        tts_btns = QHBoxLayout()
        btn_play_tts = QPushButton("▶ Leer capítulo")
        btn_play_tts.setObjectName("PrimaryButton")
        btn_play_tts.clicked.connect(self._speak_current_chapter)
        btn_pause_tts = QPushButton("⏸")
        btn_pause_tts.setFixedWidth(38)
        btn_pause_tts.clicked.connect(self._tts.toggle_pause)
        btn_stop_tts = QPushButton("⏹")
        btn_stop_tts.setFixedWidth(38)
        btn_stop_tts.clicked.connect(self._tts.stop)
        tts_btns.addWidget(btn_play_tts, 1)
        tts_btns.addWidget(btn_pause_tts)
        tts_btns.addWidget(btn_stop_tts)
        aud_lay.addLayout(tts_btns)

        self.lbl_tts_status = QLabel("Listo")
        self.lbl_tts_status.setObjectName("SecondaryText")
        self._tts.status_changed.connect(self.lbl_tts_status.setText)
        aud_lay.addWidget(self.lbl_tts_status)

        # Offline Ambient Sound Mixer
        lbl_amb = QLabel("SONIDOS AMBIENTE (100% OFFLINE)")
        lbl_amb.setObjectName("SectionHeading")
        aud_lay.addWidget(lbl_amb)

        self._amb_sliders: dict[str, QSlider] = {}
        for key, label in AMBIENT_CHANNELS:
            row = QHBoxLayout()
            l_ch = QLabel(label)
            l_ch.setFixedWidth(105)
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(0, 100)
            sl.setValue(0)
            sl.valueChanged.connect(lambda val, k=key: self._ambient.set_channel_volume(k, val))
            self._amb_sliders[key] = sl
            row.addWidget(l_ch)
            row.addWidget(sl, 1)
            aud_lay.addLayout(row)

        btn_mute_amb = QPushButton("🔇 Silenciar ambiente")
        btn_mute_amb.clicked.connect(self._mute_all_ambient)
        aud_lay.addWidget(btn_mute_amb)

        # Pomodoro Timer
        lbl_pomo = QLabel("RELOJ POMODORO DE LECTURA")
        lbl_pomo.setObjectName("SectionHeading")
        aud_lay.addWidget(lbl_pomo)

        pomo_row = QHBoxLayout()
        self.lbl_pomo = QLabel(self._format_pomo())
        self.lbl_pomo.setObjectName("BrandTitle")
        btn_pomo_start = QPushButton("▶ / ⏸")
        btn_pomo_start.clicked.connect(self._toggle_pomodoro)
        btn_pomo_rst = QPushButton("↺")
        btn_pomo_rst.setFixedWidth(36)
        btn_pomo_rst.clicked.connect(self._reset_pomodoro)
        pomo_row.addWidget(self.lbl_pomo)
        pomo_row.addStretch()
        pomo_row.addWidget(btn_pomo_start)
        pomo_row.addWidget(btn_pomo_rst)
        aud_lay.addLayout(pomo_row)
        aud_lay.addStretch()

        self.studio_tabs.addTab(aud_tab, "🎧 Audio")

        lay.addWidget(self.studio_tabs, 1)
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
        self.btn_split_ai.setChecked(mode == "ai")
        self.btn_split_audio.setChecked(mode == "audio")
        self.btn_split_dual.setChecked(mode == "dual_doc")

        show_studio = mode in ("notes", "ai", "audio")
        self.studio_panel.setVisible(show_studio)
        self.dual_container.setVisible(mode == "dual_doc")

        if mode == "notes":
            self.studio_tabs.setCurrentIndex(0)
            self.splitter.setSizes([860, 370, 0])
        elif mode == "ai":
            self.studio_tabs.setCurrentIndex(3)
            self.splitter.setSizes([840, 390, 0])
        elif mode == "audio":
            self.studio_tabs.setCurrentIndex(4)
            self.splitter.setSizes([860, 360, 0])
        elif mode == "dual_doc":
            self.splitter.setSizes([620, 0, 620])
        else:
            self.splitter.setSizes([1220, 0, 0])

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
    # AI Studio, Audio TTS, Ambient & Pomodoro
    # ------------------------------------------------------------------
    def _run_ai_mode(self, kind: str) -> None:
        api_key = self.settings.get("gemini_api_key", "")
        idx = (
            self.primary_pane.current_chapter
            if self.primary_pane.engine.mode == "reflowable"
            else self.primary_pane.current_page
        )
        self.ed_ai_out.setPlainText("Analizando lectura hasta tu punto actual (sin spoilers)…")
        eng = self.primary_pane.engine

        if kind == "hasta_aqui":
            fn = lambda: generate_hasta_aqui_summary(eng, idx, gemini_api_key=api_key)
        elif kind == "xray":
            fn = lambda: generate_xray_characters(eng, idx, gemini_api_key=api_key)
        else:
            fn = lambda: generate_podcast_script(eng, idx, gemini_api_key=api_key)

        self._ai_worker = _AiTaskWorker(fn)
        self._ai_worker.done.connect(self.ed_ai_out.setPlainText)
        self._ai_worker.failed.connect(lambda err: self.ed_ai_out.setPlainText(f"Error: {err}"))
        self._ai_worker.start()

    def _speak_current_chapter(self) -> None:
        txt = self.primary_pane.get_current_plain_text()
        voice = self.cmb_tts_voice.currentData() or "es-ES-AlvaroNeural"
        rate = self.sl_tts_rate.value() / 100.0
        self.settings.set("tts_voice", voice)
        self.settings.set("tts_rate", rate)
        self._tts.speak(txt, voice=voice, rate=rate)

    def _speak_ai_output(self) -> None:
        txt = self.ed_ai_out.toPlainText().strip()
        if not txt:
            return
        voice = self.cmb_tts_voice.currentData() or "es-ES-ElviraNeural"
        rate = self.sl_tts_rate.value() / 100.0
        self._tts.speak(txt, voice=voice, rate=rate)

    def _mute_all_ambient(self) -> None:
        for sl in self._amb_sliders.values():
            sl.setValue(0)
        self._ambient.stop_all()

    def _format_pomo(self) -> str:
        m, s = divmod(max(0, self._pomo_rem_sec), 60)
        return f"{m:02d}:{s:02d}"

    def _toggle_pomodoro(self) -> None:
        if self._pomo_timer.isActive():
            self._pomo_timer.stop()
        else:
            self._pomo_timer.start()

    def _reset_pomodoro(self) -> None:
        self._pomo_timer.stop()
        self._pomo_rem_sec = self._pomo_total_sec
        self.lbl_pomo.setText(self._format_pomo())

    def _tick_pomodoro(self) -> None:
        self._pomo_rem_sec -= 1
        self.lbl_pomo.setText(self._format_pomo())
        if self._pomo_rem_sec <= 0:
            self._pomo_timer.stop()
            QMessageBox.information(
                self, "🍅 Pomodoro completado", "¡Excelente sesión de lectura! Tómate 5 minutos para descansar la vista."
            )
            self._reset_pomodoro()

    # ------------------------------------------------------------------
    # Quotes, Quote Card PNG, Bookmarks & Persistence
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

    def _on_quote_captured(self, text: str, loc_idx: int, loc_title: str, color_hex: str) -> None:
        self.db.add_highlight(
            self.book_id,
            selected_text=text,
            chapter_index=loc_idx,
            chapter_title=loc_title,
            note="",
            color_hex=color_hex or "#D4AF37",
        )
        self._refresh_studio_lists()

    def _add_manual_quote(self) -> None:
        txt, ok = QInputDialog.getMultiLineText(self, "Nueva cita", "Texto de la cita:")
        if ok and txt.strip():
            note, _ = QInputDialog.getText(self, "Nota opcional", "Comentario personal (opcional):")
            loc_idx = (
                self.primary_pane.current_chapter
                if self.primary_pane.engine.mode == "reflowable"
                else self.primary_pane.current_page
            )
            loc_title = (
                self.primary_pane.engine.get_chapter_title(loc_idx)
                if self.primary_pane.engine.mode == "reflowable"
                else f"Página {loc_idx + 1}"
            )
            color_hex = self.cmb_hl_color.currentData() or "#D4AF37"
            self.db.add_highlight(
                self.book_id,
                selected_text=txt.strip(),
                chapter_index=loc_idx,
                chapter_title=loc_title,
                note=(note or "").strip(),
                color_hex=color_hex,
            )
            self._refresh_studio_lists()

    def _export_selected_quote_card(self) -> None:
        it = self.hl_list.currentItem()
        if not it:
            QMessageBox.information(self, "Tarjeta de cita", "Selecciona primero una cita de la lista.")
            return
        data = it.data(Qt.ItemDataRole.UserRole)
        quote_text = data[2] if len(data) > 2 else it.text()
        self._export_quote_card_png(quote_text)

    def _export_quote_card_png(self, quote_text: str) -> None:
        default = str(Path.home() / "Pictures" / f"Cita_{self.book['title'][:24]}.png")
        target, _ = QFileDialog.getSaveFileName(self, "Guardar Tarjeta de Cita HD (PNG)", default, "Imagen PNG (*.png)")
        if target:
            generate_quote_card_png(quote_text, self.book["title"], self.book["author"], Path(target))
            QMessageBox.information(self, "Tarjeta PNG creada", f"Tarjeta editorial guardada en:\n{target}")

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
            item.setData(Qt.ItemDataRole.UserRole, (int(hl["id"]), int(hl["chapter_index"]), hl["selected_text"]))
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
        data = item.data(Qt.ItemDataRole.UserRole)
        self.primary_pane.jump_to(int(data[1]), int(data[1]))

    def _jump_to_bookmark(self, item: QListWidgetItem) -> None:
        _, ch_idx, pg_idx = item.data(Qt.ItemDataRole.UserRole)
        self.primary_pane.jump_to(ch_idx, pg_idx)

    def _delete_selected_highlight(self) -> None:
        it = self.hl_list.currentItem()
        if not it:
            return
        hl_id = int(it.data(Qt.ItemDataRole.UserRole)[0])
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
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QPlainTextEdit)):
            return
        self.primary_pane.go_next()

    def _safe_nav_prev(self) -> None:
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
        self._pomo_timer.stop()
        self._ambient.stop_all()
        self._tts.cleanup()
        self._save_studio_notes()
        self.primary_pane.close_engine()
        if self._secondary_pane is not None:
            self._secondary_pane.close_engine()
