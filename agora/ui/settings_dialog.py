"""Comprehensive multi-category Settings Dialog for Ágora de Letras Ultimate."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFontComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.database import LibraryDatabase
from ..core.settings import SettingsManager, detect_archive_tool, detect_calibre_converter
from ..core.sync_backup import (
    export_agora_backup_json,
    import_agora_backup_json,
    import_kindle_clippings,
)
from .themes import THEMES


class SettingsDialog(QDialog):
    """Full configuration suite covering Appearance, Typography, Comics/PDF, Library/Calibre, and Android Sync."""

    settings_applied = Signal()
    library_changed = Signal()

    def __init__(
        self,
        db: LibraryDatabase,
        settings: SettingsManager,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.db = db
        self.settings = settings
        self.setWindowTitle("Configuración — Ágora de Letras Ultimate")
        self.resize(800, 610)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        tabs.addTab(self._build_appearance_tab(), "🎨 Apariencia y Biblioteca")
        tabs.addTab(self._build_reader_tab(), "📖 Tipografía y Lector")
        tabs.addTab(self._build_comic_pdf_tab(), "💥 Cómic, Manga y PDF")
        tabs.addTab(self._build_folders_calibre_tab(), "📂 Carpetas y Calibre")
        tabs.addTab(self._build_sync_tab(), "📱 Puente Android y Respaldo")

        # Bottom action buttons
        btn_row = QHBoxLayout()
        btn_reset = QPushButton("Restablecer valores de fábrica")
        btn_reset.setObjectName("DangerButton")
        btn_reset.clicked.connect(self._reset_defaults)
        btn_row.addWidget(btn_reset)
        btn_row.addStretch()

        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btn_apply = QPushButton("Aplicar")
        btn_apply.clicked.connect(self._apply_only)
        btn_ok = QPushButton("Guardar y cerrar")
        btn_ok.setObjectName("PrimaryButton")
        btn_ok.clicked.connect(self._save_and_close)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_apply)
        btn_row.addWidget(btn_ok)
        root.addLayout(btn_row)

    # ------------------------------------------------------------------
    # Tab 1: Appearance & Library UI
    # ------------------------------------------------------------------
    def _build_appearance_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        grp_theme = QGroupBox("Tema visual y tipografía de interfaz")
        f = QFormLayout(grp_theme)

        self.cmb_ui_theme = QComboBox()
        for k, pal in THEMES.items():
            self.cmb_ui_theme.addItem(pal.label, k)
        idx = self.cmb_ui_theme.findData(self.settings.get("ui_theme", "agora_dark"))
        if idx >= 0:
            self.cmb_ui_theme.setCurrentIndex(idx)
        f.addRow("Tema principal:", self.cmb_ui_theme)

        self.cmb_ui_font = QFontComboBox()
        self.cmb_ui_font.setCurrentText(self.settings.get("ui_font_family", "Segoe UI"))
        f.addRow("Fuente de interfaz:", self.cmb_ui_font)

        self.sp_ui_size = QSpinBox()
        self.sp_ui_size.setRange(8, 16)
        self.sp_ui_size.setSuffix(" pt")
        self.sp_ui_size.setValue(int(self.settings.get("ui_font_size", 10)))
        f.addRow("Tamaño de interfaz:", self.sp_ui_size)
        lay.addWidget(grp_theme)

        grp_lib = QGroupBox("Estantería y portadas")
        f2 = QFormLayout(grp_lib)

        self.cmb_cover_size = QComboBox()
        self.cmb_cover_size.addItem("Compacto (más portadas en pantalla)", "compact")
        self.cmb_cover_size.addItem("Equilibrado (recomendado)", "comfortable")
        self.cmb_cover_size.addItem("Grande (escaparate editorial)", "large")
        cidx = self.cmb_cover_size.findData(self.settings.get("cover_size", "comfortable"))
        if cidx >= 0:
            self.cmb_cover_size.setCurrentIndex(cidx)
        f2.addRow("Tamaño de portadas:", self.cmb_cover_size)

        self.chk_badges = QCheckBox("Mostrar insignias de formato (EPUB, CBR, PDF, DOCX…)")
        self.chk_badges.setChecked(bool(self.settings.get("show_format_badges", True)))
        f2.addRow(self.chk_badges)

        self.chk_prog = QCheckBox("Mostrar barra dorada de progreso bajo cada portada")
        self.chk_prog.setChecked(bool(self.settings.get("show_progress_bars", True)))
        f2.addRow(self.chk_prog)

        self.chk_restore_tabs = QCheckBox("Restaurar las pestañas abiertas al iniciar la aplicación")
        self.chk_restore_tabs.setChecked(bool(self.settings.get("restore_open_tabs", True)))
        f2.addRow(self.chk_restore_tabs)

        self.cmb_default_split = QComboBox()
        self.cmb_default_split.addItem("Vista única (pantalla completa de lectura)", "none")
        self.cmb_default_split.addItem("Dividida con Cuaderno de Notas y Citas", "notes")
        self.cmb_default_split.addItem("Dividida para 2º Documento en paralelo", "dual_doc")
        sidx = self.cmb_default_split.findData(self.settings.get("default_split_mode", "none"))
        if sidx >= 0:
            self.cmb_default_split.setCurrentIndex(sidx)
        f2.addRow("Vista al abrir un libro:", self.cmb_default_split)

        lay.addWidget(grp_lib)
        lay.addStretch()
        return w

    # ------------------------------------------------------------------
    # Tab 2: Reflowable Reader Typography
    # ------------------------------------------------------------------
    def _build_reader_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        grp = QGroupBox("Tipografía editorial (EPUB, MOBI, AZW3, FB2, DOCX, ODT, MD, TXT)")
        f = QFormLayout(grp)

        self.cmb_reader_theme = QComboBox()
        self.cmb_reader_theme.addItem("Heredar tema de la aplicación", "inherit")
        for k, pal in THEMES.items():
            self.cmb_reader_theme.addItem(pal.label, k)
        ridx = self.cmb_reader_theme.findData(self.settings.get("reader_theme", "inherit"))
        if ridx >= 0:
            self.cmb_reader_theme.setCurrentIndex(ridx)
        f.addRow("Tema del lector:", self.cmb_reader_theme)

        self.cmb_reader_font = QFontComboBox()
        self.cmb_reader_font.setCurrentText(self.settings.get("reader_font_family", "Georgia"))
        f.addRow("Fuente de lectura:", self.cmb_reader_font)

        self.sp_reader_size = QSpinBox()
        self.sp_reader_size.setRange(11, 40)
        self.sp_reader_size.setSuffix(" px")
        self.sp_reader_size.setValue(int(self.settings.get("reader_font_size", 18)))
        f.addRow("Tamaño de letra:", self.sp_reader_size)

        self.sp_line_h = QDoubleSpinBox()
        self.sp_line_h.setRange(1.15, 2.5)
        self.sp_line_h.setSingleStep(0.05)
        self.sp_line_h.setValue(float(self.settings.get("reader_line_height", 1.65)))
        f.addRow("Interlineado:", self.sp_line_h)

        self.sp_margin_h = QSpinBox()
        self.sp_margin_h.setRange(16, 220)
        self.sp_margin_h.setSuffix(" px")
        self.sp_margin_h.setValue(int(self.settings.get("reader_margin_h", 64)))
        f.addRow("Margen lateral:", self.sp_margin_h)

        self.sp_max_w = QSpinBox()
        self.sp_max_w.setRange(520, 1500)
        self.sp_max_w.setSingleStep(20)
        self.sp_max_w.setSuffix(" px")
        self.sp_max_w.setValue(int(self.settings.get("reader_max_width", 860)))
        f.addRow("Ancho máximo de columna:", self.sp_max_w)

        self.cmb_align = QComboBox()
        self.cmb_align.addItem("Justificado editorial", "justify")
        self.cmb_align.addItem("Alineado a la izquierda", "left")
        aidx = self.cmb_align.findData(self.settings.get("reader_text_align", "justify"))
        if aidx >= 0:
            self.cmb_align.setCurrentIndex(aidx)
        f.addRow("Alineación de párrafo:", self.cmb_align)

        self.sp_warm = QSlider(Qt.Orientation.Horizontal)
        self.sp_warm.setRange(0, 40)
        self.sp_warm.setValue(int(self.settings.get("reader_warm_filter", 0)))
        f.addRow("Filtro cálido nocturno:", self.sp_warm)

        self.chk_indent = QCheckBox("Sangría clásica en la primera línea de cada párrafo")
        self.chk_indent.setChecked(bool(self.settings.get("reader_first_line_indent", False)))
        f.addRow(self.chk_indent)

        self.chk_bionic = QCheckBox("Activar Lectura Biónica por defecto")
        self.chk_bionic.setChecked(bool(self.settings.get("reader_bionic_mode", False)))
        f.addRow(self.chk_bionic)

        self.chk_track_time = QCheckBox("Registrar tiempo de lectura y estadísticas diarias")
        self.chk_track_time.setChecked(bool(self.settings.get("track_reading_time", True)))
        f.addRow(self.chk_track_time)

        lay.addWidget(grp)
        lay.addStretch()
        return w

    # ------------------------------------------------------------------
    # Tab 3: Comic, Manga & PDF Pro
    # ------------------------------------------------------------------
    def _build_comic_pdf_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        grp = QGroupBox("Visor de Cómics (CBR, CBZ, CB7, CBT) y PDF / XPS")
        f = QFormLayout(grp)

        self.cmb_comic_layout = QComboBox()
        self.cmb_comic_layout.addItem("1 Página simple", "single")
        self.cmb_comic_layout.addItem("Doble página (Libro abierto / Cómic occidental)", "double")
        self.cmb_comic_layout.addItem("Modo Manga (Doble página Derecha → Izquierda)", "manga_rtl")
        idx = self.cmb_comic_layout.findData(self.settings.get("comic_layout", "single"))
        if idx >= 0:
            self.cmb_comic_layout.setCurrentIndex(idx)
        f.addRow("Disposición por defecto:", self.cmb_comic_layout)

        self.cmb_comic_fit = QComboBox()
        self.cmb_comic_fit.addItem("Ajustar página completa", "fit_page")
        self.cmb_comic_fit.addItem("Ajustar al ancho de ventana", "fit_width")
        self.cmb_comic_fit.addItem("Ajustar a la altura", "fit_height")
        self.cmb_comic_fit.addItem("Tamaño 100% original", "original")
        fidx = self.cmb_comic_fit.findData(self.settings.get("comic_fit_mode", "fit_page"))
        if fidx >= 0:
            self.cmb_comic_fit.setCurrentIndex(fidx)
        f.addRow("Escala inicial:", self.cmb_comic_fit)

        self.sp_pdf_dpi = QSpinBox()
        self.sp_pdf_dpi.setRange(100, 300)
        self.sp_pdf_dpi.setSingleStep(20)
        self.sp_pdf_dpi.setSuffix(" DPI")
        self.sp_pdf_dpi.setValue(int(self.settings.get("pdf_render_dpi", 160)))
        f.addRow("Calidad de renderizado PDF:", self.sp_pdf_dpi)

        self.sp_brightness = QDoubleSpinBox()
        self.sp_brightness.setRange(0.5, 1.6)
        self.sp_brightness.setSingleStep(0.05)
        self.sp_brightness.setValue(float(self.settings.get("comic_brightness", 1.0)))
        f.addRow("Brillo de imagen:", self.sp_brightness)

        self.sp_contrast = QDoubleSpinBox()
        self.sp_contrast.setRange(0.5, 1.8)
        self.sp_contrast.setSingleStep(0.05)
        self.sp_contrast.setValue(float(self.settings.get("comic_contrast", 1.0)))
        f.addRow("Contraste de imagen:", self.sp_contrast)

        self.sp_gamma = QDoubleSpinBox()
        self.sp_gamma.setRange(0.6, 1.8)
        self.sp_gamma.setSingleStep(0.05)
        self.sp_gamma.setValue(float(self.settings.get("comic_gamma", 1.0)))
        f.addRow("Gamma (realce de tintas):", self.sp_gamma)

        self.chk_sharpen = QCheckBox("Aplicar filtro de nitidez (ideal para escaneos antiguos)")
        self.chk_sharpen.setChecked(bool(self.settings.get("comic_sharpen", False)))
        f.addRow(self.chk_sharpen)

        self.chk_invert = QCheckBox("Invertir colores por defecto (modo noche para PDF/Manga)")
        self.chk_invert.setChecked(bool(self.settings.get("comic_invert_colors", False)))
        f.addRow(self.chk_invert)

        lay.addWidget(grp)
        lay.addStretch()
        return w

    # ------------------------------------------------------------------
    # Tab 4: Linked Folders & Calibre / Archive Tools
    # ------------------------------------------------------------------
    def _build_folders_calibre_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        grp_f = QGroupBox("Carpetas vinculadas (Modo Híbrido sin duplicar archivos)")
        fl = QVBoxLayout(grp_f)
        self.folders_list = QListWidget()
        self._refresh_folders_list()
        fl.addWidget(self.folders_list)

        f_btns = QHBoxLayout()
        btn_rm_folder = QPushButton("Desvincular carpeta seleccionada")
        btn_rm_folder.clicked.connect(self._remove_selected_folder)
        f_btns.addWidget(btn_rm_folder)
        f_btns.addStretch()
        fl.addLayout(f_btns)

        self.chk_subfolders = QCheckBox("Escanear subcarpetas recursivamente")
        self.chk_subfolders.setChecked(bool(self.settings.get("scan_subfolders", True)))
        fl.addWidget(self.chk_subfolders)

        self.chk_include_code = QCheckBox("Incluir archivos de código fuente (.py, .js, .kt, .sql…) al escanear")
        self.chk_include_code.setChecked(bool(self.settings.get("include_code_files", False)))
        fl.addWidget(self.chk_include_code)
        lay.addWidget(grp_f)

        grp_tools = QGroupBox("Herramientas externas opcionales (Calibre y descompresor CBR)")
        tf = QFormLayout(grp_tools)

        cal_row = QHBoxLayout()
        self.ed_calibre = QLineEdit(self.settings.get("calibre_convert_path", ""))
        self.ed_calibre.setPlaceholderText(r"C:\Program Files\Calibre2\ebook-convert.exe")
        btn_cal_browse = QPushButton("Buscar…")
        btn_cal_browse.clicked.connect(lambda: self._browse_exe(self.ed_calibre))
        btn_cal_auto = QPushButton("Auto")
        btn_cal_auto.clicked.connect(lambda: self.ed_calibre.setText(detect_calibre_converter()))
        cal_row.addWidget(self.ed_calibre, 1)
        cal_row.addWidget(btn_cal_browse)
        cal_row.addWidget(btn_cal_auto)
        tf.addRow("Calibre ebook-convert:", cal_row)

        rar_row = QHBoxLayout()
        self.ed_archive = QLineEdit(self.settings.get("archive_tool_path", ""))
        self.ed_archive.setPlaceholderText(r"UnRAR.exe / 7z.exe / tar.exe")
        btn_rar_browse = QPushButton("Buscar…")
        btn_rar_browse.clicked.connect(lambda: self._browse_exe(self.ed_archive))
        btn_rar_auto = QPushButton("Auto")
        btn_rar_auto.clicked.connect(lambda: self.ed_archive.setText(detect_archive_tool()))
        rar_row.addWidget(self.ed_archive, 1)
        rar_row.addWidget(btn_rar_browse)
        rar_row.addWidget(btn_rar_auto)
        tf.addRow("Motor CBR (RAR/7z):", rar_row)

        lay.addWidget(grp_tools)
        return w

    # ------------------------------------------------------------------
    # Tab 5: Android Bridge, Backup & Maintenance
    # ------------------------------------------------------------------
    def _build_sync_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        grp_and = QGroupBox("Compatibilidad directa con Ágora de Letras Android (JSON v3)")
        al = QVBoxLayout(grp_and)
        al.addWidget(
            QLabel(
                "Exporta o importa tus copias de seguridad en formato oficial Ágora de Letras v3:\n"
                "sincroniza progreso de lectura, favoritos, valoraciones, reseñas, estanterías, citas y marcadores."
            )
        )
        row1 = QHBoxLayout()
        btn_exp_json = QPushButton("📤 Exportar copia JSON (para Android / PC)…")
        btn_exp_json.setObjectName("PrimaryButton")
        btn_exp_json.clicked.connect(self._export_backup)
        btn_imp_json = QPushButton("📥 Importar copia JSON (desde Android / PC)…")
        btn_imp_json.clicked.connect(self._import_backup)
        row1.addWidget(btn_exp_json)
        row1.addWidget(btn_imp_json)
        al.addLayout(row1)
        lay.addWidget(grp_and)

        grp_ext = QGroupBox("IA sin spoilers (Gemini), Privacidad (PIN) y Actualizaciones")
        ef = QFormLayout(grp_ext)

        self.ed_gemini_key = QLineEdit(self.settings.get("gemini_api_key", ""))
        self.ed_gemini_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_gemini_key.setPlaceholderText("Opcional: clave gratuita de Google AI Studio (Gemini 2.5 Flash)")
        ef.addRow("Clave API Gemini:", self.ed_gemini_key)

        self.cmb_tr_lang = QComboBox()
        for lbl, code in [("Español (ES)", "es"), ("English (EN)", "en"), ("Français (FR)", "fr"), ("Português (PT)", "pt"), ("Italiano (IT)", "it")]:
            self.cmb_tr_lang.addItem(lbl, code)
        tidx = self.cmb_tr_lang.findData(self.settings.get("translate_target_lang", "es"))
        if tidx >= 0:
            self.cmb_tr_lang.setCurrentIndex(tidx)
        ef.addRow("Idioma del traductor:", self.cmb_tr_lang)

        self.chk_updates = QCheckBox("Comprobar nuevas versiones en GitHub Releases al iniciar")
        self.chk_updates.setChecked(bool(self.settings.get("check_updates_on_startup", True)))
        ef.addRow(self.chk_updates)

        pin_row = QHBoxLayout()
        btn_set_pin = QPushButton("🔒 Configurar / Cambiar PIN de estanterías privadas")
        btn_set_pin.clicked.connect(self._configure_private_pin)
        btn_kindle = QPushButton("📑 Importar Kindle Clippings")
        btn_kindle.clicked.connect(self._import_kindle)
        btn_dups = QPushButton("🔍 Buscar duplicados")
        btn_dups.clicked.connect(self._check_duplicates)
        pin_row.addWidget(btn_set_pin)
        pin_row.addWidget(btn_kindle)
        pin_row.addWidget(btn_dups)
        ef.addRow(pin_row)

        lay.addWidget(grp_ext)
        lay.addStretch()
        return w

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _refresh_folders_list(self) -> None:
        self.folders_list.clear()
        for f in self.db.list_linked_folders():
            tag = "🏛️ Calibre" if f["is_calibre"] else "📂 Carpeta"
            it = QListWidgetItem(f"{tag}  —  {f['path']}")
            it.setData(Qt.ItemDataRole.UserRole, int(f["id"]))
            self.folders_list.addItem(it)

    def _remove_selected_folder(self) -> None:
        it = self.folders_list.currentItem()
        if not it:
            return
        fid = int(it.data(Qt.ItemDataRole.UserRole))
        res = QMessageBox.question(
            self,
            "Desvincular carpeta",
            "¿Quieres quitar también de la biblioteca los libros indexados de esta carpeta?\n"
            "(Tus archivos originales en disco NUNCA se borran).",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
        )
        if res == QMessageBox.StandardButton.Cancel:
            return
        self.db.remove_linked_folder(fid, remove_books=(res == QMessageBox.StandardButton.Yes))
        self._refresh_folders_list()
        self.library_changed.emit()

    def _browse_exe(self, edit: QLineEdit) -> None:
        fp, _ = QFileDialog.getOpenFileName(self, "Seleccionar ejecutable", "", "Ejecutables (*.exe);;Todos (*.*)")
        if fp:
            edit.setText(fp)

    def _export_backup(self) -> None:
        default = str(Path.home() / "Documents" / "AgoraDeLetras_Backup_v3.json")
        target, _ = QFileDialog.getSaveFileName(self, "Exportar copia Ágora de Letras", default, "JSON (*.json)")
        if target:
            res = export_agora_backup_json(self.db, Path(target))
            QMessageBox.information(
                self,
                "Copia exportada",
                f"Exportados {res['books']} libros, {res['collections']} estanterías y {res['dailyLogs']} días de registro.",
            )

    def _import_backup(self) -> None:
        src, _ = QFileDialog.getOpenFileName(self, "Importar copia Ágora de Letras", "", "JSON (*.json)")
        if src:
            res = import_agora_backup_json(self.db, Path(src))
            self.library_changed.emit()
            QMessageBox.information(
                self,
                "Copia importada",
                f"Se vincularon {res['matched_books']} libros locales.\n"
                f"Subrayados importados: {res['highlights']}\nMarcadores importados: {res['bookmarks']}",
            )

    def _configure_private_pin(self) -> None:
        import hashlib
        from PySide6.QtWidgets import QInputDialog

        pin, ok = QInputDialog.getText(
            self,
            "PIN de Estanterías Privadas",
            "Introduce un nuevo PIN numérico (déjalo vacío para quitar el PIN):",
            QLineEdit.EchoMode.Password,
        )
        if not ok:
            return
        if not pin.strip():
            self.settings.set("private_shelf_pin_hash", "")
            QMessageBox.information(self, "PIN eliminado", "Las estanterías privadas ya no requieren PIN.")
            return
        h = hashlib.sha256(pin.strip().encode("utf-8")).hexdigest()
        self.settings.set("private_shelf_pin_hash", h)
        QMessageBox.information(self, "PIN guardado", "PIN de estanterías privadas actualizado correctamente.")

    def _import_kindle(self) -> None:
        src, _ = QFileDialog.getOpenFileName(self, "Seleccionar My Clippings.txt", "", "Texto (*.txt)")
        if src:
            n = import_kindle_clippings(self.db, Path(src))
            QMessageBox.information(self, "Kindle Clippings", f"Se importaron {n} citas a libros de tu biblioteca.")

    def _check_duplicates(self) -> None:
        groups = self.db.find_duplicates()
        if not groups:
            QMessageBox.information(self, "Sin duplicados", "¡Tu biblioteca está impecable! No se detectaron duplicados.")
            return
        lines = []
        for g in groups[:20]:
            title = g[0]["title"]
            fmts = ", ".join(x["format"].upper() for x in g)
            lines.append(f"• {title} ({len(g)} copias: {fmts})")
        QMessageBox.information(
            self,
            f"Posibles duplicados ({len(groups)})",
            "\n".join(lines),
        )

    def _collect_and_save(self) -> None:
        self.settings.update({
            "ui_theme": self.cmb_ui_theme.currentData(),
            "ui_font_family": self.cmb_ui_font.currentFont().family(),
            "ui_font_size": int(self.sp_ui_size.value()),
            "cover_size": self.cmb_cover_size.currentData(),
            "show_format_badges": self.chk_badges.isChecked(),
            "show_progress_bars": self.chk_prog.isChecked(),
            "restore_open_tabs": self.chk_restore_tabs.isChecked(),
            "default_split_mode": self.cmb_default_split.currentData(),
            "reader_theme": self.cmb_reader_theme.currentData(),
            "reader_font_family": self.cmb_reader_font.currentFont().family(),
            "reader_font_size": int(self.sp_reader_size.value()),
            "reader_line_height": float(self.sp_line_h.value()),
            "reader_margin_h": int(self.sp_margin_h.value()),
            "reader_max_width": int(self.sp_max_w.value()),
            "reader_text_align": self.cmb_align.currentData(),
            "reader_warm_filter": int(self.sp_warm.value()),
            "reader_first_line_indent": self.chk_indent.isChecked(),
            "reader_bionic_mode": self.chk_bionic.isChecked(),
            "track_reading_time": self.chk_track_time.isChecked(),
            "comic_layout": self.cmb_comic_layout.currentData(),
            "comic_fit_mode": self.cmb_comic_fit.currentData(),
            "pdf_render_dpi": int(self.sp_pdf_dpi.value()),
            "comic_brightness": float(self.sp_brightness.value()),
            "comic_contrast": float(self.sp_contrast.value()),
            "comic_gamma": float(self.sp_gamma.value()),
            "comic_sharpen": self.chk_sharpen.isChecked(),
            "comic_invert_colors": self.chk_invert.isChecked(),
            "scan_subfolders": self.chk_subfolders.isChecked(),
            "include_code_files": self.chk_include_code.isChecked(),
            "calibre_convert_path": self.ed_calibre.text().strip(),
            "archive_tool_path": self.ed_archive.text().strip(),
            "gemini_api_key": self.ed_gemini_key.text().strip(),
            "translate_target_lang": self.cmb_tr_lang.currentData() or "es",
            "check_updates_on_startup": self.chk_updates.isChecked(),
        })
        self.settings_applied.emit()

    def _apply_only(self) -> None:
        self._collect_and_save()

    def _save_and_close(self) -> None:
        self._collect_and_save()
        self.accept()

    def _reset_defaults(self) -> None:
        if QMessageBox.question(
            self, "Restablecer configuración", "¿Restaurar todos los ajustes a sus valores recomendados?"
        ) == QMessageBox.StandardButton.Yes:
            self.settings.reset_defaults()
            self.settings_applied.emit()
            self.accept()
