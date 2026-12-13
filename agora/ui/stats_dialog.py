"""Ágora Wrapped & Reading Statistics Dashboard."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.card_generator import generate_wrapped_card_png
from ..core.database import LibraryDatabase
from .library_widget import make_circular_logo


def _format_duration(seconds: int) -> str:
    mins = seconds // 60
    hours = mins // 60
    rem_m = mins % 60
    if hours > 0:
        return f"{hours} h {rem_m} min"
    return f"{mins} min"


class StatsDialog(QDialog):
    """Visual summary card of library counts, format distribution, and daily reading habits."""

    def __init__(self, db: LibraryDatabase, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Ágora Wrapped · Estadísticas de Lectura")
        self.resize(620, 480)
        self._build_ui()

    def _build_ui(self) -> None:
        counts = self.db.get_counts()
        logs = self.db.get_daily_logs(limit=14)

        root = QVBoxLayout(self)
        root.setSpacing(14)

        # Header with circular logo
        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(make_circular_logo(64))
        head.addWidget(logo)

        title_col = QVBoxLayout()
        t = QLabel("ÁGORA WRAPPED · TU BIBLIOTECA")
        t.setObjectName("BrandTitle")
        s = QLabel("Resumen de lectura, formatos y actividad diaria · Design by Plodi")
        s.setObjectName("SecondaryText")
        title_col.addWidget(t)
        title_col.addWidget(s)
        head.addLayout(title_col, 1)
        root.addLayout(head)

        # Stat cards grid
        grid = QGridLayout()
        grid.setSpacing(10)
        cards_data = [
            ("Total en biblioteca", str(counts["total"]), "títulos indexados"),
            ("Tiempo de lectura", _format_duration(counts["total_seconds"]), "registrados"),
            ("Terminados", str(counts["finished"]), f"{counts['reading']} en lectura"),
            ("Favoritos", str(counts["favorites"]), "destacados ★"),
            ("Libros (eBooks)", str(counts["ebooks"]), "EPUB · MOBI · FB2"),
            ("Cómics & Manga", str(counts["comics"]), "CBR · CBZ · CB7"),
            ("PDF y XPS", str(counts["pdfs"]), "maquetación fija"),
            ("Documentos", str(counts["documents"]), "DOCX · ODT · MD · TXT"),
        ]
        for idx, (label, val, sub) in enumerate(cards_data):
            card = QFrame()
            card.setObjectName("BookCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 10, 12, 10)
            lbl_v = QLabel(val)
            lbl_v.setObjectName("BrandTitle")
            lbl_k = QLabel(label)
            lbl_s = QLabel(sub)
            lbl_s.setObjectName("SecondaryText")
            cl.addWidget(lbl_v)
            cl.addWidget(lbl_k)
            cl.addWidget(lbl_s)
            grid.addWidget(card, idx // 4, idx % 4)
        root.addLayout(grid)

        # Recent daily logs
        lbl_log = QLabel("ACTIVIDAD DIARIA RECIENTE")
        lbl_log.setObjectName("SectionHeading")
        root.addWidget(lbl_log)

        lst = QListWidget()
        if logs:
            for lg in logs:
                lst.addItem(f"📅  {lg['date_iso']}   —   {_format_duration(int(lg['reading_seconds']))}")
        else:
            lst.addItem("Empieza a leer un libro o cómic para ver tu registro diario aquí.")
        root.addWidget(lst, 1)

        btn_row = QHBoxLayout()
        btn_png = QPushButton("🖼️ Exportar Tarjeta Ágora Wrapped HD (.png)")
        btn_png.clicked.connect(self._export_wrapped_png)
        btn_close = QPushButton("Cerrar")
        btn_close.setObjectName("PrimaryButton")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_png)
        btn_row.addStretch()
        btn_row.addWidget(btn_close)
        root.addLayout(btn_row)

    def _export_wrapped_png(self) -> None:
        default = str(Path.home() / "Pictures" / "Agora_Wrapped_HD.png")
        target, _ = QFileDialog.getSaveFileName(self, "Guardar Tarjeta Ágora Wrapped HD", default, "Imagen PNG (*.png)")
        if target:
            counts = self.db.get_counts()
            top = self.db.list_books(sort_by="rating")[:5]
            generate_wrapped_card_png(counts, top, Path(target))
            QMessageBox.information(self, "Tarjeta creada", f"Ágora Wrapped guardado en:\n{target}")
