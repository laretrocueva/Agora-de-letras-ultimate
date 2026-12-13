"""Library browser widget: Editorial Cover Grid, Calibre Table View, Drag & Drop, and Welcome Hero."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.settings import SettingsManager
from ..version import ASSETS_DIR, FORMAT_LABELS


# ----------------------------------------------------------------------
# Responsive FlowLayout for Cover Grid
# ----------------------------------------------------------------------
class FlowLayout(QLayout):
    def __init__(self, parent: QWidget | None = None, margin: int = 16, h_spacing: int = 16, v_spacing: int = 18):
        super().__init__(parent)
        self._items = []
        self._h_space = h_spacing
        self._v_space = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        effective = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = effective.x()
        y = effective.y()
        line_h = 0

        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + self._h_space
            if next_x - self._h_space > effective.right() and line_h > 0:
                x = effective.x()
                y = y + line_h + self._v_space
                next_x = x + hint.width() + self._h_space
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y() + m.bottom()


# ----------------------------------------------------------------------
# Editorial Fallback Cover Renderer (Navy & Antique Gold)
# ----------------------------------------------------------------------
_SPINE_PALETTES = [
    ("#0F2333", "#1A3B52", "#C8AE78"),
    ("#1E2430", "#2F3A4C", "#D4B982"),
    ("#261C1A", "#3D2B27", "#D0A96B"),
    ("#162924", "#234038", "#C8AE78"),
    ("#231D2E", "#362C47", "#D6BC84"),
    ("#1A232B", "#293845", "#C5A86E"),
]


def make_book_cover_pixmap(book: dict[str, Any], width: int, height: int) -> QPixmap:
    """Return crisp cover QPixmap or a bespoke Ágora hardcover illustration."""
    cover_path = book.get("cover_path", "")
    if cover_path and Path(cover_path).is_file():
        pix = QPixmap(cover_path)
        if not pix.isNull():
            return pix.scaled(
                width, height,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            ).copy(
                max(0, (pix.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatioByExpanding).width() - width) // 2),
                0,
                width,
                height,
            )

    # Procedural Ágora Hardcover
    pix = QPixmap(width, height)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    h = int(hashlib.md5(str(book.get("title", "")).encode("utf-8")).hexdigest()[:6], 16)
    c1, c2, gold = _SPINE_PALETTES[h % len(_SPINE_PALETTES)]

    grad = QLinearGradient(0, 0, width, height)
    grad.setColorAt(0.0, QColor(c1))
    grad.setColorAt(1.0, QColor(c2))

    path = QPainterPath()
    path.addRoundedRect(0, 0, width, height, 8, 8)
    painter.fillPath(path, grad)

    # Spine highlight on left
    painter.fillRect(0, 0, 10, height, QColor(0, 0, 0, 75))
    painter.fillRect(10, 0, 2, height, QColor(255, 255, 255, 28))

    # Antique gold inner frame
    pen = QPen(QColor(gold))
    pen.setWidthF(1.3)
    painter.setPen(pen)
    painter.drawRoundedRect(14, 12, width - 22, height - 24, 5, 5)

    # Format tag top
    fmt = FORMAT_LABELS.get(str(book.get("format", "")).lower(), str(book.get("format", "")).upper())
    painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
    painter.setPen(QColor(gold))
    painter.drawText(QRect(20, 20, width - 34, 18), Qt.AlignmentFlag.AlignRight, fmt)

    # Title centered
    painter.setFont(QFont("Georgia", max(9, width // 15), QFont.Weight.Bold))
    painter.setPen(QColor("#F3EDE0"))
    title_rect = QRect(22, 46, width - 38, height - 108)
    painter.drawText(
        title_rect,
        Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
        str(book.get("title", "Sin título"))[:72],
    )

    # Author bottom
    painter.setFont(QFont("Segoe UI", 8))
    painter.setPen(QColor(gold))
    author_rect = QRect(22, height - 54, width - 38, 34)
    painter.drawText(
        author_rect,
        Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
        str(book.get("author", ""))[:42],
    )

    painter.end()
    return pix


def make_circular_logo(size: int = 110) -> QPixmap:
    """Return the official Ágora de Letras emblem masked cleanly into a gold-rimmed circle."""
    logo_path = ASSETS_DIR / "agora_logo.png"
    if not logo_path.is_file():
        logo_path = ASSETS_DIR / "agora_logo.jpg"
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    if not logo_path.is_file():
        return out

    src = QPixmap(str(logo_path)).scaled(
        size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation
    )
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    clip.addEllipse(2, 2, size - 4, size - 4)
    painter.setClipPath(clip)
    painter.drawPixmap(0, 0, src)
    painter.setClipping(False)
    pen = QPen(QColor("#C8AE78"))
    pen.setWidthF(2.0)
    painter.setPen(pen)
    painter.drawEllipse(2, 2, size - 4, size - 4)
    painter.end()
    return out


# ----------------------------------------------------------------------
# Individual Cover Card
# ----------------------------------------------------------------------
class BookCard(QFrame):
    clicked = Signal(int)
    double_clicked = Signal(int)
    context_requested = Signal(int, QPoint)

    def __init__(
        self,
        book: dict[str, Any],
        cover_w: int,
        cover_h: int,
        show_badge: bool = True,
        show_progress: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.book = book
        self.book_id = int(book["id"])
        self.setObjectName("BookCard")
        self.setProperty("selected", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedWidth(cover_w + 20)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)

        # Cover image container
        cover_lbl = QLabel()
        cover_lbl.setFixedSize(cover_w, cover_h)
        cover_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix = make_book_cover_pixmap(book, cover_w, cover_h)
        # Round corners of cover pixmap
        rounded = QPixmap(cover_w, cover_h)
        rounded.fill(Qt.GlobalColor.transparent)
        p = QPainter(rounded)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(0, 0, cover_w, cover_h, 7, 7)
        p.setClipPath(clip)
        p.drawPixmap(0, 0, pix)
        p.end()
        cover_lbl.setPixmap(rounded)
        lay.addWidget(cover_lbl, alignment=Qt.AlignmentFlag.AlignCenter)

        # Progress bar
        pct = float(book.get("progress_percent", 0.0))
        if show_progress:
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(int(round(pct)))
            bar.setTextVisible(False)
            bar.setFixedHeight(5)
            lay.addWidget(bar)

        # Title
        title_lbl = QLabel(str(book.get("title", "Sin título")))
        title_lbl.setWordWrap(True)
        title_lbl.setMaximumHeight(38)
        f = title_lbl.font()
        f.setBold(True)
        title_lbl.setFont(f)
        lay.addWidget(title_lbl)

        # Author
        author_lbl = QLabel(str(book.get("author", "")))
        author_lbl.setObjectName("SecondaryText")
        author_lbl.setMaximumHeight(18)
        lay.addWidget(author_lbl)

        # Footer row: format badge + favorite/rating
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        foot.setSpacing(4)
        if show_badge:
            fmt = FORMAT_LABELS.get(str(book.get("format", "")).lower(), str(book.get("format", "")).upper())
            badge = QLabel(fmt)
            badge.setObjectName("FormatBadge")
            foot.addWidget(badge)
        foot.addStretch()
        rating = int(book.get("rating", 0))
        fav = bool(book.get("is_favorite", 0))
        status_txt = ""
        if fav:
            status_txt += "★ "
        if rating > 0:
            status_txt += f"{rating}/5"
        elif pct > 0:
            status_txt += f"{pct:.0f}%"
        if status_txt:
            st_lbl = QLabel(status_txt.strip())
            st_lbl.setObjectName("SecondaryText")
            foot.addWidget(st_lbl)
        lay.addLayout(foot)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.book_id)
        elif event.button() == Qt.MouseButton.RightButton:
            self.clicked.emit(self.book_id)
            self.context_requested.emit(self.book_id, self.mapToGlobal(event.position().toPoint()))
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit(self.book_id)
        super().mouseDoubleClickEvent(event)


# ----------------------------------------------------------------------
# Library Browser Widget (Grid + Table + Welcome Hero + Drag&Drop)
# ----------------------------------------------------------------------
class LibraryWidget(QWidget):
    book_selected = Signal(int)
    book_activated = Signal(int)
    book_open_split = Signal(int)
    book_edit_requested = Signal(int)
    book_toggle_favorite = Signal(int)
    book_toggle_finished = Signal(int)
    book_delete_requested = Signal(int)
    files_dropped = Signal(list)
    request_link_folder = Signal()
    request_import_calibre = Signal()
    request_open_file = Signal()

    def __init__(self, settings: SettingsManager, parent: QWidget | None = None):
        super().__init__(parent)
        self.settings = settings
        self.setAcceptDrops(True)
        self._books: list[dict[str, Any]] = []
        self._cards: dict[int, BookCard] = {}
        self._selected_id: int | None = None
        self._view_mode = settings.get("library_view_mode", "grid")
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        # Page 0: Welcome Hero (empty state)
        self.welcome = self._build_welcome_page()
        self.stack.addWidget(self.welcome)

        # Page 1: Cover Grid
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.grid_container = QWidget()
        self.flow = FlowLayout(self.grid_container, margin=18, h_spacing=16, v_spacing=18)
        self.scroll.setWidget(self.grid_container)
        self.stack.addWidget(self.scroll)

        # Page 2: Calibre Table View
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels([
            "Título", "Autor", "Saga", "Formato", "Progreso", "★", "Págs/Cap", "Tamaño", "Archivo",
        ])
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSortingEnabled(False)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(1, 180)
        self.table.setColumnWidth(2, 130)
        self.table.setColumnWidth(3, 72)
        self.table.setColumnWidth(4, 78)
        self.table.setColumnWidth(5, 62)
        self.table.setColumnWidth(6, 74)
        self.table.setColumnWidth(7, 78)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_table_context_menu)
        self.table.itemSelectionChanged.connect(self._on_table_selection)
        self.table.itemDoubleClicked.connect(self._on_table_double_click)
        self.stack.addWidget(self.table)

    def _build_welcome_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(14)

        logo = QLabel()
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setPixmap(make_circular_logo(136))
        lay.addWidget(logo)

        title = QLabel("ÁGORA DE LETRAS ULTIMATE")
        title.setObjectName("BrandTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        f = title.font()
        f.setPointSize(20)
        title.setFont(f)
        lay.addWidget(title)

        sub = QLabel(
            "Tu biblioteca universal para Windows · Libros (EPUB, MOBI, AZW3, FB2), "
            "Cómics & Manga (CBR, CBZ, CB7, CBT), PDF y Documentos (DOCX, ODT, XLSX, PPTX, MD, RTF, TXT).\n"
            "Modo Híbrido sin duplicar archivos · Arrastra carpetas o archivos aquí en cualquier momento."
        )
        sub.setObjectName("SecondaryText")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setWordWrap(True)
        sub.setMaximumWidth(640)
        lay.addWidget(sub)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)
        btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        b1 = QPushButton("📂  Vincular carpeta (sin duplicar)")
        b1.setObjectName("PrimaryButton")
        b1.setMinimumHeight(40)
        b1.clicked.connect(self.request_link_folder.emit)

        b2 = QPushButton("🏛️  Importar biblioteca de Calibre")
        b2.setMinimumHeight(40)
        b2.clicked.connect(self.request_import_calibre.emit)

        b3 = QPushButton("📖  Abrir libro, cómic o documento")
        b3.setMinimumHeight(40)
        b3.clicked.connect(self.request_open_file.emit)

        btn_row.addWidget(b1)
        btn_row.addWidget(b2)
        btn_row.addWidget(b3)
        lay.addLayout(btn_row)

        sig = QLabel("Design by Plodi · Compatible con Ágora de Letras Android")
        sig.setObjectName("SecondaryText")
        sig.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(sig)
        return page

    # ------------------------------------------------------------------
    # Data binding & Views
    # ------------------------------------------------------------------
    def set_view_mode(self, mode: str) -> None:
        self._view_mode = mode
        self._sync_stack()

    def set_books(self, books: list[dict[str, Any]], has_any_in_db: bool = True) -> None:
        self._books = books
        if not books and not has_any_in_db:
            self.stack.setCurrentIndex(0)
            return
        self._rebuild_grid()
        self._rebuild_table()
        self._sync_stack()

    def _sync_stack(self) -> None:
        if not self._books and self.stack.currentIndex() == 0:
            return
        self.stack.setCurrentIndex(2 if self._view_mode == "table" else 1)

    def _cover_dimensions(self) -> tuple[int, int]:
        density = self.settings.get("cover_size", "comfortable")
        if density == "compact":
            return (124, 182)
        if density == "large":
            return (184, 270)
        return (152, 224)

    def _rebuild_grid(self) -> None:
        while self.flow.count():
            item = self.flow.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        self._cards.clear()

        cw, ch = self._cover_dimensions()
        show_badge = bool(self.settings.get("show_format_badges", True))
        show_prog = bool(self.settings.get("show_progress_bars", True))

        if not self._books:
            empty = QLabel("No se encontraron títulos con los filtros actuales.")
            empty.setObjectName("SecondaryText")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.flow.addWidget(empty)
            return

        for b in self._books:
            card = BookCard(b, cw, ch, show_badge=show_badge, show_progress=show_prog)
            if self._selected_id == card.book_id:
                card.set_selected(True)
            card.clicked.connect(self._select_book)
            card.double_clicked.connect(self.book_activated.emit)
            card.context_requested.connect(self._show_book_context_menu)
            self.flow.addWidget(card)
            self._cards[card.book_id] = card

    def _rebuild_table(self) -> None:
        self.table.setRowCount(len(self._books))
        for row, b in enumerate(self._books):
            bid = int(b["id"])
            title_item = QTableWidgetItem(str(b.get("title", "")))
            title_item.setData(Qt.ItemDataRole.UserRole, bid)
            series_txt = b.get("series_name", "")
            if series_txt and float(b.get("series_index", 0) or 0) > 0:
                series_txt = f"{series_txt} #{b['series_index']:g}"
            fmt = FORMAT_LABELS.get(str(b.get("format", "")).lower(), str(b.get("format", "")).upper())
            pct = f"{float(b.get('progress_percent', 0.0)):.0f}%"
            stars = "★" * int(b.get("rating", 0)) if int(b.get("rating", 0)) > 0 else "—"
            if b.get("is_favorite"):
                stars = "♥ " + stars
            pages = str(int(b.get("page_count", 0)) or "—")
            size_mb = float(b.get("file_size", 0)) / (1024 * 1024)
            size_txt = f"{size_mb:.1f} MB" if size_mb >= 0.1 else f"{int(b.get('file_size', 0)) // 1024} KB"

            vals = [
                title_item,
                QTableWidgetItem(str(b.get("author", ""))),
                QTableWidgetItem(series_txt),
                QTableWidgetItem(fmt),
                QTableWidgetItem(pct),
                QTableWidgetItem(stars),
                QTableWidgetItem(pages),
                QTableWidgetItem(size_txt),
                QTableWidgetItem(str(b.get("file_name", ""))),
            ]
            for col, item in enumerate(vals):
                self.table.setItem(row, col, item)
            self.table.setRowHeight(row, 32)

    def _select_book(self, book_id: int) -> None:
        if self._selected_id is not None and self._selected_id in self._cards:
            self._cards[self._selected_id].set_selected(False)
        self._selected_id = book_id
        if book_id in self._cards:
            self._cards[book_id].set_selected(True)
        self.book_selected.emit(book_id)

    def _on_table_selection(self) -> None:
        items = self.table.selectedItems()
        if not items:
            return
        row = items[0].row()
        first = self.table.item(row, 0)
        if first:
            bid = int(first.data(Qt.ItemDataRole.UserRole))
            self._selected_id = bid
            self.book_selected.emit(bid)

    def _on_table_double_click(self, item: QTableWidgetItem) -> None:
        first = self.table.item(item.row(), 0)
        if first:
            self.book_activated.emit(int(first.data(Qt.ItemDataRole.UserRole)))

    def _on_table_context_menu(self, pos: QPoint) -> None:
        item = self.table.itemAt(pos)
        if not item:
            return
        first = self.table.item(item.row(), 0)
        if first:
            bid = int(first.data(Qt.ItemDataRole.UserRole))
            self._show_book_context_menu(bid, self.table.viewport().mapToGlobal(pos))

    def _show_book_context_menu(self, book_id: int, global_pos: QPoint) -> None:
        book = next((b for b in self._books if int(b["id"]) == book_id), None)
        if not book:
            return
        menu = QMenu(self)
        act_open = menu.addAction("📖  Abrir en pestaña")
        act_split = menu.addAction("◫  Abrir con vista dividida (Notas/Estudio)")
        menu.addSeparator()
        act_edit = menu.addAction("📝  Editar ficha, portada y convertir…")
        act_fav = menu.addAction("★  Quitar de favoritos" if book.get("is_favorite") else "☆  Añadir a favoritos")
        act_fin = menu.addAction("✓  Marcar como no terminado" if book.get("is_finished") else "✓  Marcar como terminado")
        menu.addSeparator()
        act_loc = menu.addAction("📁  Mostrar archivo en la carpeta del sistema")
        act_del = menu.addAction("🗑  Quitar de la biblioteca (no borra el archivo)")

        chosen = menu.exec(global_pos)
        if chosen == act_open:
            self.book_activated.emit(book_id)
        elif chosen == act_split:
            self.book_open_split.emit(book_id)
        elif chosen == act_edit:
            self.book_edit_requested.emit(book_id)
        elif chosen == act_fav:
            self.book_toggle_favorite.emit(book_id)
        elif chosen == act_fin:
            self.book_toggle_finished.emit(book_id)
        elif chosen == act_loc:
            fp = book.get("file_path", "")
            if fp and os.path.exists(fp):
                resolved = Path(fp).resolve()
                if sys.platform == "win32":
                    subprocess.Popen(["explorer", "/select,", str(resolved)])
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", "-R", str(resolved)])
                else:
                    subprocess.Popen(["xdg-open", str(resolved.parent)])
        elif chosen == act_del:
            self.book_delete_requested.emit(book_id)

    # ------------------------------------------------------------------
    # Drag & Drop files or folders directly into the library
    # ------------------------------------------------------------------
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()
