"""Calibre-style Metadata & Cover Editor + Format Converter Dialog."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..core.database import LibraryDatabase
from ..core.metadata_fetcher import download_image_bytes, search_online_metadata
from ..core.scanner import copy_cover_file, save_cover_image
from ..core.settings import SettingsManager
from ..engines.factory import convert_document_calibre


class MetadataDialog(QDialog):
    """Edit book metadata, cover, shelves, rating, review, or convert format via Calibre."""

    def __init__(
        self,
        db: LibraryDatabase,
        settings: SettingsManager,
        book: dict[str, Any],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.db = db
        self.settings = settings
        self.book = dict(book)
        self.new_cover_path = book.get("cover_path", "")
        self.setWindowTitle(f"Editar ficha — {book.get('title', '')}")
        self.resize(740, 560)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs)

        # ---- Tab 1: Metadatos y Portada ----
        meta_tab = QWidget()
        meta_layout = QHBoxLayout(meta_tab)
        meta_layout.setSpacing(18)

        # Left cover column
        cover_col = QVBoxLayout()
        self.cover_lbl = QLabel()
        self.cover_lbl.setFixedSize(190, 280)
        self.cover_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_lbl.setFrameShape(QFrame.Shape.StyledPanel)
        self._refresh_cover_preview()
        cover_col.addWidget(self.cover_lbl)

        btn_pick_cover = QPushButton("Cambiar portada…")
        btn_pick_cover.clicked.connect(self._pick_cover)
        cover_col.addWidget(btn_pick_cover)

        btn_fetch_online = QPushButton("🌐 Descargar HD online")
        btn_fetch_online.setObjectName("PrimaryButton")
        btn_fetch_online.setToolTip("Busca metadatos y portada HD en Google Books y OpenLibrary")
        btn_fetch_online.clicked.connect(self._fetch_online_metadata)
        cover_col.addWidget(btn_fetch_online)

        btn_clear_cover = QPushButton("Quitar portada")
        btn_clear_cover.clicked.connect(self._clear_cover)
        cover_col.addWidget(btn_clear_cover)
        cover_col.addStretch()
        meta_layout.addLayout(cover_col)

        # Right form column
        form = QFormLayout()
        form.setSpacing(10)

        self.ed_title = QLineEdit(self.book.get("title", ""))
        self.ed_author = QLineEdit(self.book.get("author", ""))
        self.ed_series = QLineEdit(self.book.get("series_name", ""))
        self.sp_series_idx = QDoubleSpinBox()
        self.sp_series_idx.setRange(0.0, 999.0)
        self.sp_series_idx.setDecimals(1)
        self.sp_series_idx.setValue(float(self.book.get("series_index", 0.0)))

        series_row = QHBoxLayout()
        series_row.addWidget(self.ed_series, 3)
        series_row.addWidget(QLabel("#"))
        series_row.addWidget(self.sp_series_idx, 1)

        self.ed_publisher = QLineEdit(self.book.get("publisher", ""))
        self.ed_language = QLineEdit(self.book.get("language", ""))
        self.ed_tags = QLineEdit(self.book.get("tags", ""))
        self.ed_tags.setPlaceholderText("Fantasía, Clásico, Ciencia ficción…")

        self.sp_rating = QSpinBox()
        self.sp_rating.setRange(0, 5)
        self.sp_rating.setSuffix(" ★")
        self.sp_rating.setValue(int(self.book.get("rating", 0)))

        self.chk_fav = QCheckBox("Favorito")
        self.chk_fav.setChecked(bool(self.book.get("is_favorite", 0)))
        self.chk_fin = QCheckBox("Terminado")
        self.chk_fin.setChecked(bool(self.book.get("is_finished", 0)))
        flags_row = QHBoxLayout()
        flags_row.addWidget(self.sp_rating)
        flags_row.addWidget(self.chk_fav)
        flags_row.addWidget(self.chk_fin)
        flags_row.addStretch()

        self.ed_desc = QTextEdit()
        self.ed_desc.setPlainText(self.book.get("description", ""))
        self.ed_desc.setMinimumHeight(100)

        self.ed_review = QTextEdit()
        self.ed_review.setPlainText(self.book.get("review_text", ""))
        self.ed_review.setMaximumHeight(85)

        form.addRow("Título:", self.ed_title)
        form.addRow("Autor(es):", self.ed_author)
        form.addRow("Saga / Serie:", series_row)
        form.addRow("Editorial:", self.ed_publisher)
        form.addRow("Idioma:", self.ed_language)
        form.addRow("Etiquetas:", self.ed_tags)
        form.addRow("Estado:", flags_row)
        form.addRow("Sinopsis:", self.ed_desc)
        form.addRow("Reseña personal:", self.ed_review)
        meta_layout.addLayout(form, 1)

        tabs.addTab(meta_tab, "📝 Metadatos y Portada")

        # ---- Tab 2: Estanterías ----
        shelves_tab = QWidget()
        shelves_layout = QVBoxLayout(shelves_tab)
        shelves_layout.addWidget(QLabel("Marca las estanterías donde quieres mostrar este título:"))
        self._shelf_checks: dict[int, QCheckBox] = {}
        member_ids = self.db.get_book_collection_ids(int(self.book["id"]))
        for col in self.db.list_collections():
            cb = QCheckBox(f"{col['icon']} {col['name']}")
            cb.setChecked(int(col["id"]) in member_ids)
            self._shelf_checks[int(col["id"])] = cb
            shelves_layout.addWidget(cb)
        if not self._shelf_checks:
            shelves_layout.addWidget(QLabel("Aún no has creado estanterías (puedes crearlas en el panel izquierdo)."))
        shelves_layout.addStretch()
        tabs.addTab(shelves_tab, "📚 Estanterías")

        # ---- Tab 3: Conversor multiformato ----
        conv_tab = QWidget()
        conv_layout = QVBoxLayout(conv_tab)
        cal_path = self.settings.get("calibre_convert_path", "")
        conv_layout.addWidget(QLabel(f"<b>Archivo origen:</b> {self.book['file_path']}"))
        conv_layout.addWidget(
            QLabel(
                f"<b>Motor Calibre detectado:</b> {cal_path or 'No configurado (configúralo en Ajustes → Biblioteca)'}"
            )
        )
        fmt_row = QHBoxLayout()
        fmt_row.addWidget(QLabel("Formato de destino:"))
        self.cmb_target_fmt = QComboBox()
        self.cmb_target_fmt.addItems(["EPUB", "PDF", "AZW3", "MOBI", "FB2", "DOCX", "RTF", "TXT", "HTMLZ", "CBZ"])
        fmt_row.addWidget(self.cmb_target_fmt)
        btn_convert = QPushButton("Convertir ahora…")
        btn_convert.setObjectName("PrimaryButton")
        btn_convert.clicked.connect(self._run_convert)
        fmt_row.addWidget(btn_convert)
        fmt_row.addStretch()
        conv_layout.addLayout(fmt_row)
        self.lbl_convert_status = QLabel("")
        self.lbl_convert_status.setWordWrap(True)
        conv_layout.addWidget(self.lbl_convert_status)
        conv_layout.addStretch()
        tabs.addTab(conv_tab, "🔄 Conversor de formatos")

        # Dialog action buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("Guardar cambios")
        btn_save.setObjectName("PrimaryButton")
        btn_save.clicked.connect(self._save)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        root.addLayout(btn_row)

    def _refresh_cover_preview(self) -> None:
        if self.new_cover_path and Path(self.new_cover_path).is_file():
            pix = QPixmap(self.new_cover_path)
            if not pix.isNull():
                self.cover_lbl.setPixmap(
                    pix.scaled(
                        184, 274,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                return
        self.cover_lbl.setPixmap(QPixmap())
        self.cover_lbl.setText("Sin portada")

    def _pick_cover(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar imagen de portada", "", "Imágenes (*.jpg *.jpeg *.png *.webp *.bmp)"
        )
        if fp:
            saved = copy_cover_file(Path(fp), self.book["file_path"])
            if saved:
                self.new_cover_path = saved
                self._refresh_cover_preview()

    def _clear_cover(self) -> None:
        self.new_cover_path = ""
        self._refresh_cover_preview()

    def _fetch_online_metadata(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        query_title = self.ed_title.text().strip()
        query_author = self.ed_author.text().strip()
        isbn, ok = QInputDialog.getText(
            self,
            "Buscar metadatos y portada HD online",
            "Introduce un ISBN opcional (o déjalo vacío para buscar por Título y Autor):",
        )
        if not ok:
            return
        cands = search_online_metadata(title=query_title, author=query_author, isbn=isbn.strip(), max_results=6)
        if not cands:
            QMessageBox.information(self, "Sin resultados", "No se encontraron coincidencias en Google Books ni OpenLibrary.")
            return
        labels = [f"[{c.source}] {c.title} — {c.author or 'Autor desconocido'}" for c in cands]
        chosen_lbl, ok2 = QInputDialog.getItem(self, "Elige la edición correcta", "Resultados encontrados:", labels, 0, False)
        if not ok2:
            return
        c = cands[labels.index(chosen_lbl)]
        if c.title:
            self.ed_title.setText(c.title)
        if c.author:
            self.ed_author.setText(c.author)
        if c.publisher:
            self.ed_publisher.setText(c.publisher)
        if c.language:
            self.ed_language.setText(c.language)
        if c.tags:
            self.ed_tags.setText(", ".join(c.tags[:6]))
        if c.description:
            self.ed_desc.setPlainText(c.description)
        if c.cover_url:
            try:
                raw = download_image_bytes(c.cover_url)
                if raw:
                    saved = save_cover_image(raw, self.book["file_path"])
                    if saved:
                        self.new_cover_path = saved
                        self._refresh_cover_preview()
            except Exception:
                pass
        QMessageBox.information(self, "Metadatos aplicados", f"Ficha actualizada desde {c.source}. Pulsa 'Guardar cambios' para confirmar.")

    def _run_convert(self) -> None:
        cal_path = self.settings.get("calibre_convert_path", "")
        if not cal_path or not Path(cal_path).is_file():
            QMessageBox.warning(
                self,
                "Calibre no encontrado",
                "Configura la ruta de ebook-convert.exe en Ajustes → Biblioteca y Calibre.",
            )
            return
        ext = self.cmb_target_fmt.currentText().lower()
        src = Path(self.book["file_path"])
        default_out = str(src.with_suffix(f".{ext}"))
        target, _ = QFileDialog.getSaveFileName(
            self, "Guardar archivo convertido", default_out, f"Archivo {ext.upper()} (*.{ext})"
        )
        if not target:
            return
        self.lbl_convert_status.setText("Convirtiendo documento, por favor espera…")
        self.repaint()
        ok, msg = convert_document_calibre(src, Path(target), cal_path)
        self.lbl_convert_status.setText(msg)
        if ok:
            QMessageBox.information(self, "Conversión completada", msg)
        else:
            QMessageBox.warning(self, "Error en la conversión", msg)

    def _save(self) -> None:
        bid = int(self.book["id"])
        self.db.update_book_metadata(
            bid,
            {
                "title": self.ed_title.text().strip() or self.book["title"],
                "author": self.ed_author.text().strip() or "Autor desconocido",
                "series_name": self.ed_series.text().strip(),
                "series_index": float(self.sp_series_idx.value()),
                "publisher": self.ed_publisher.text().strip(),
                "language": self.ed_language.text().strip(),
                "tags": self.ed_tags.text().strip(),
                "rating": int(self.sp_rating.value()),
                "is_favorite": 1 if self.chk_fav.isChecked() else 0,
                "is_finished": 1 if self.chk_fin.isChecked() else 0,
                "description": self.ed_desc.toPlainText().strip(),
                "review_text": self.ed_review.toPlainText().strip(),
                "cover_path": self.new_cover_path,
            },
        )
        for cid, cb in self._shelf_checks.items():
            self.db.set_book_collection(bid, cid, cb.isChecked())
        self.accept()
