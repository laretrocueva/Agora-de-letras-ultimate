"""v2.0 Power Dialogs: Ecosystem Bridge (Wi-Fi/OPDS/USB/WebDAV), Global FTS5 Search, Batch Tools & Command Palette."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.database import LibraryDatabase
from ..core.device_sync import (
    EReaderDevice,
    detect_ereader_drives,
    send_book_to_ereader,
    webdav_download_backup,
    webdav_upload_backup,
)
from ..core.fts_search import index_library_fts
from ..core.metadata_fetcher import download_image_bytes, search_online_metadata
from ..core.scanner import save_cover_image
from ..core.settings import SettingsManager
from ..core.wifi_opds_server import AgoraWifiOpdsServer, generate_qr_png_bytes
from ..engines.factory import convert_document_calibre


# ----------------------------------------------------------------------
# 1. Ecosystem Bridge Dialog (Wi-Fi/OPDS + USB e-Reader + WebDAV Sync)
# ----------------------------------------------------------------------
class BridgeDialog(QDialog):
    library_changed = Signal()

    def __init__(
        self,
        db: LibraryDatabase,
        settings: SettingsManager,
        server: AgoraWifiOpdsServer,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.db = db
        self.settings = settings
        self.server = server
        self._devices: list[EReaderDevice] = []
        self.setWindowTitle("📡 Puente PC ↔ Móvil / e-Readers — Ágora de Letras Ultimate")
        self.resize(760, 560)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        # ---- Tab 1: Wi-Fi + OPDS 1.2 Server with QR ----
        wifi_tab = QWidget()
        wl = QHBoxLayout(wifi_tab)
        wl.setSpacing(18)

        left = QVBoxLayout()
        left.addWidget(
            QLabel(
                "<b>Servidor local Wi-Fi y Catálogo OPDS 1.2</b><br/>"
                "Conecta tu <b>Ágora de Letras Android</b>, KOReader o cualquier móvil/tablet en la misma red Wi-Fi "
                "para descargar libros, cómics y sincronizar backups JSON sin cables."
            )
        )
        port_row = QHBoxLayout()
        port_row.addWidget(QLabel("Puerto local:"))
        self.sp_port = QSpinBox()
        self.sp_port.setRange(1024, 65535)
        self.sp_port.setValue(int(self.settings.get("wifi_server_port", 8085)))
        port_row.addWidget(self.sp_port)
        self.btn_toggle_srv = QPushButton()
        self.btn_toggle_srv.setObjectName("PrimaryButton")
        self.btn_toggle_srv.clicked.connect(self._toggle_server)
        port_row.addWidget(self.btn_toggle_srv, 1)
        left.addLayout(port_row)

        self.ed_web_url = QLineEdit()
        self.ed_web_url.setReadOnly(True)
        self.ed_opds_url = QLineEdit()
        self.ed_opds_url.setReadOnly(True)

        u_form = QFormLayout()
        row_web = QHBoxLayout()
        row_web.addWidget(self.ed_web_url, 1)
        b_cp1 = QPushButton("Copiar")
        b_cp1.clicked.connect(lambda: QApplication.clipboard().setText(self.ed_web_url.text()))
        row_web.addWidget(b_cp1)

        row_opds = QHBoxLayout()
        row_opds.addWidget(self.ed_opds_url, 1)
        b_cp2 = QPushButton("Copiar")
        b_cp2.clicked.connect(lambda: QApplication.clipboard().setText(self.ed_opds_url.text()))
        row_opds.addWidget(b_cp2)

        u_form.addRow("Panel Web Wi-Fi:", row_web)
        u_form.addRow("URL OPDS (Android):", row_opds)
        left.addLayout(u_form)

        self.lbl_srv_state = QLabel("")
        self.lbl_srv_state.setObjectName("SecondaryText")
        self.lbl_srv_state.setWordWrap(True)
        left.addWidget(self.lbl_srv_state)
        left.addStretch()
        wl.addLayout(left, 1)

        qr_col = QVBoxLayout()
        qr_col.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_qr = QLabel("Inicia el servidor\npara generar el QR")
        self.lbl_qr.setFixedSize(220, 220)
        self.lbl_qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qr_col.addWidget(self.lbl_qr)
        qr_hint = QLabel("Escanea desde tu móvil")
        qr_hint.setObjectName("SecondaryText")
        qr_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qr_col.addWidget(qr_hint)
        wl.addLayout(qr_col)
        tabs.addTab(wifi_tab, "📡 Wi-Fi y OPDS (QR)")

        # ---- Tab 2: USB e-Reader Transfer (Kindle / Kobo / Boox) ----
        usb_tab = QWidget()
        ul = QVBoxLayout(usb_tab)
        dev_row = QHBoxLayout()
        dev_row.addWidget(QLabel("Dispositivo USB detectado:"))
        self.cmb_dev = QComboBox()
        dev_row.addWidget(self.cmb_dev, 1)
        btn_ref_dev = QPushButton("🔄 Detectar")
        btn_ref_dev.clicked.connect(self._refresh_usb_devices)
        dev_row.addWidget(btn_ref_dev)
        ul.addLayout(dev_row)

        self.chk_kindle_conv = QCheckBox("Convertir automáticamente EPUB → AZW3 al enviar a Kindle (si Calibre está instalado)")
        self.chk_kindle_conv.setChecked(True)
        ul.addWidget(self.chk_kindle_conv)

        ul.addWidget(QLabel("Marca los libros que quieres enviar al e-Reader:"))
        self.usb_books_list = QListWidget()
        for b in self.db.list_books(sort_by="recent")[:250]:
            it = QListWidgetItem(f"{b['title']} — {b['author']} [{b['format'].upper()}]")
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked)
            it.setData(Qt.ItemDataRole.UserRole, b)
            self.usb_books_list.addItem(it)
        ul.addWidget(self.usb_books_list, 1)

        btn_send_usb = QPushButton("📤 Enviar seleccionados al e-Reader USB")
        btn_send_usb.setObjectName("PrimaryButton")
        btn_send_usb.clicked.connect(self._send_selected_usb)
        ul.addWidget(btn_send_usb)
        tabs.addTab(usb_tab, "🔌 USB Kindle / Kobo")

        # ---- Tab 3: WebDAV Private Cloud Sync ----
        wd_tab = QWidget()
        wdl = QVBoxLayout(wd_tab)
        grp_wd = QGroupBox("Sincronización WebDAV (Nextcloud, Koofr, Synology, Box — compatible con Ágora Android)")
        wf = QFormLayout(grp_wd)
        self.ed_wd_url = QLineEdit(self.settings.get("webdav_url", ""))
        self.ed_wd_url.setPlaceholderText("https://mi-nube.com/remote.php/dav/files/usuario/Agora")
        self.ed_wd_user = QLineEdit(self.settings.get("webdav_user", ""))
        self.ed_wd_pass = QLineEdit(self.settings.get("webdav_password", ""))
        self.ed_wd_pass.setEchoMode(QLineEdit.EchoMode.Password)
        wf.addRow("URL WebDAV:", self.ed_wd_url)
        wf.addRow("Usuario:", self.ed_wd_user)
        wf.addRow("Contraseña / App Token:", self.ed_wd_pass)
        wdl.addWidget(grp_wd)

        wd_btns = QHBoxLayout()
        btn_wd_up = QPushButton("☁️ Subir progreso y notas a WebDAV")
        btn_wd_up.setObjectName("PrimaryButton")
        btn_wd_up.clicked.connect(self._webdav_push)
        btn_wd_dn = QPushButton("⬇ Descargar y fusionar desde WebDAV")
        btn_wd_dn.clicked.connect(self._webdav_pull)
        wd_btns.addWidget(btn_wd_up)
        wd_btns.addWidget(btn_wd_dn)
        wdl.addLayout(wd_btns)
        wdl.addStretch()
        tabs.addTab(wd_tab, "☁️ WebDAV Sync")

        btn_close = QPushButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        root.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

        self._refresh_server_ui()
        self._refresh_usb_devices()

    def _toggle_server(self) -> None:
        if self.server.is_running:
            self.server.stop()
        else:
            port = int(self.sp_port.value())
            self.settings.set("wifi_server_port", port)
            self.server.port = port
            ok, msg = self.server.start()
            if not ok:
                QMessageBox.warning(self, "Error al iniciar servidor", msg)
        self._refresh_server_ui()

    def _refresh_server_ui(self) -> None:
        if self.server.is_running:
            self.btn_toggle_srv.setText("⏹ Detener servidor Wi-Fi")
            self.ed_web_url.setText(self.server.base_url)
            self.ed_opds_url.setText(self.server.opds_url)
            self.lbl_srv_state.setText("🟢 Servidor activo en tu red Wi-Fi local. Puedes cerrar esta ventana y seguirá funcionando.")
            try:
                raw = generate_qr_png_bytes(self.server.base_url)
                pix = QPixmap.fromImage(QImage.fromData(raw)).scaled(
                    210, 210, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
                self.lbl_qr.setPixmap(pix)
            except Exception:
                self.lbl_qr.setText(self.server.base_url)
        else:
            self.btn_toggle_srv.setText("▶ Iniciar servidor Wi-Fi + OPDS")
            self.ed_web_url.setText("")
            self.ed_opds_url.setText("")
            self.lbl_srv_state.setText("⚪ Servidor detenido.")
            self.lbl_qr.setPixmap(QPixmap())
            self.lbl_qr.setText("Inicia el servidor\npara generar el QR")

    def _refresh_usb_devices(self) -> None:
        self._devices = detect_ereader_drives()
        self.cmb_dev.clear()
        if not self._devices:
            self.cmb_dev.addItem("Ningún Kindle / Kobo / USB detectado", None)
        else:
            for d in self._devices:
                self.cmb_dev.addItem(f"{d.device_type} ({d.drive_letter}:\\ — {d.free_mb} MB libres)", d)

    def _send_selected_usb(self) -> None:
        dev = self.cmb_dev.currentData()
        if not dev:
            QMessageBox.information(self, "Sin dispositivo", "Conecta tu Kindle, Kobo o e-Reader por USB y pulsa Detectar.")
            return
        selected = []
        for i in range(self.usb_books_list.count()):
            it = self.usb_books_list.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                selected.append(it.data(Qt.ItemDataRole.UserRole))
        if not selected:
            QMessageBox.information(self, "Selecciona libros", "Marca al menos un libro de la lista.")
            return

        sent = 0
        errs = []
        cal_path = self.settings.get("calibre_convert_path", "")
        for b in selected:
            ok, msg = send_book_to_ereader(
                b, dev, calibre_convert_path=cal_path, auto_convert_kindle=self.chk_kindle_conv.isChecked()
            )
            if ok:
                sent += 1
            else:
                errs.append(msg)
        QMessageBox.information(
            self,
            "Envío USB completado",
            f"Enviados {sent}/{len(selected)} libros a {dev.device_type} ({dev.drive_letter}:)."
            + (f"\nErrores:\n" + "\n".join(errs[:5]) if errs else ""),
        )

    def _save_webdav_prefs(self) -> None:
        self.settings.update({
            "webdav_url": self.ed_wd_url.text().strip(),
            "webdav_user": self.ed_wd_user.text().strip(),
            "webdav_password": self.ed_wd_pass.text(),
        })

    def _webdav_push(self) -> None:
        self._save_webdav_prefs()
        ok, msg = webdav_upload_backup(
            self.db, self.ed_wd_url.text(), self.ed_wd_user.text(), self.ed_wd_pass.text()
        )
        (QMessageBox.information if ok else QMessageBox.warning)(self, "WebDAV", msg)

    def _webdav_pull(self) -> None:
        self._save_webdav_prefs()
        ok, msg = webdav_download_backup(
            self.db, self.ed_wd_url.text(), self.ed_wd_user.text(), self.ed_wd_pass.text()
        )
        if ok:
            self.library_changed.emit()
        (QMessageBox.information if ok else QMessageBox.warning)(self, "WebDAV", msg)


# ----------------------------------------------------------------------
# 2. Global Full-Text Search Dialog (SQLite FTS5)
# ----------------------------------------------------------------------
class _FtsIndexWorker(QThread):
    progress = Signal(int, int, str)
    done = Signal(dict)

    def __init__(self, db: LibraryDatabase, calibre_path: str):
        super().__init__()
        self.db = db
        self.calibre_path = calibre_path

    def run(self) -> None:
        res = index_library_fts(
            self.db,
            only_unindexed=True,
            calibre_convert_path=self.calibre_path,
            progress_cb=lambda i, t, n: self.progress.emit(i, t, n),
        )
        self.done.emit(res)


class GlobalSearchDialog(QDialog):
    open_match = Signal(int, int)  # book_id, chapter_or_page_idx

    def __init__(self, db: LibraryDatabase, settings: SettingsManager, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self.settings = settings
        self._worker: _FtsIndexWorker | None = None
        self.setWindowTitle("🔍 Búsqueda Global en TODOS los libros (FTS5)")
        self.resize(780, 560)
        self._build_ui()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        self.ed_query = QLineEdit()
        self.ed_query.setPlaceholderText("Escribe una frase, nombre de personaje o concepto y pulsa Enter…")
        self.ed_query.returnPressed.connect(self._run_search)
        btn_go = QPushButton("Buscar")
        btn_go.setObjectName("PrimaryButton")
        btn_go.clicked.connect(self._run_search)
        btn_idx = QPushButton("⚡ Indexar libros nuevos")
        btn_idx.clicked.connect(self._start_indexing)
        top.addWidget(self.ed_query, 1)
        top.addWidget(btn_go)
        top.addWidget(btn_idx)
        lay.addLayout(top)

        self.prog = QProgressBar()
        self.prog.setVisible(False)
        lay.addWidget(self.prog)

        indexed_cnt = len(self.db.get_fts_indexed_book_ids())
        self.lbl_info = QLabel(f"Libros indexados para búsqueda de texto completo: {indexed_cnt}. Doble clic en un resultado para abrirlo justo en ese capítulo.")
        self.lbl_info.setObjectName("SecondaryText")
        lay.addWidget(self.lbl_info)

        self.results = QListWidget()
        self.results.setWordWrap(True)
        self.results.itemDoubleClicked.connect(self._open_selected)
        lay.addWidget(self.results, 1)

        btn_close = QPushButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

    def _start_indexing(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        self.prog.setVisible(True)
        self.prog.setRange(0, 0)
        self.lbl_info.setText("Indexando texto completo en SQLite FTS5…")
        self._worker = _FtsIndexWorker(self.db, self.settings.get("calibre_convert_path", ""))
        self._worker.progress.connect(self._on_idx_prog)
        self._worker.done.connect(self._on_idx_done)
        self._worker.start()

    def _on_idx_prog(self, i: int, t: int, name: str) -> None:
        self.prog.setRange(0, max(1, t))
        self.prog.setValue(i)
        self.lbl_info.setText(f"Indexando ({i}/{t}): {name}")

    def _on_idx_done(self, res: dict) -> None:
        self.prog.setVisible(False)
        cnt = len(self.db.get_fts_indexed_book_ids())
        self.lbl_info.setText(f"Indexación completada (+{res['indexed']} nuevos). Total libros indexados: {cnt}.")
        if self.ed_query.text().strip():
            self._run_search()

    def _run_search(self) -> None:
        q = self.ed_query.text().strip()
        self.results.clear()
        if not q:
            return
        hits = self.db.search_global_fts(q)
        if not hits:
            self.results.addItem("Sin coincidencias. Pulsa '⚡ Indexar libros nuevos' si aún no has indexado tu biblioteca.")
            return
        for h in hits:
            txt = f"📖 {h['title']} — {h['author']} [{h['format'].upper()}]  ·  {h['chapter_title']}\n{h['snippet']}"
            it = QListWidgetItem(txt)
            it.setData(Qt.ItemDataRole.UserRole, (int(h["book_id"]), int(h["chapter_index"])))
            self.results.addItem(it)
        self.lbl_info.setText(f"Encontradas {len(hits)} coincidencias en toda tu biblioteca.")

    def _open_selected(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        self.open_match.emit(int(data[0]), int(data[1]))
        self.accept()


# ----------------------------------------------------------------------
# 3. Batch Tools Dialog (HD Metadata Download + Batch Tag/Series + Batch Convert)
# ----------------------------------------------------------------------
class _BatchMetaWorker(QThread):
    progress = Signal(int, int, str)
    done = Signal(int, int)

    def __init__(self, db: LibraryDatabase, books: list[dict[str, Any]]):
        super().__init__()
        self.db = db
        self.books = books

    def run(self) -> None:
        updated = 0
        total = len(self.books)
        for i, b in enumerate(self.books, start=1):
            self.progress.emit(i, total, b["title"])
            try:
                cands = search_online_metadata(b["title"], b["author"], max_results=3)
                if not cands:
                    continue
                best = cands[0]
                fields: dict[str, Any] = {}
                if best.publisher and not b.get("publisher"):
                    fields["publisher"] = best.publisher
                if best.description and not b.get("description"):
                    fields["description"] = best.description
                if best.language and not b.get("language"):
                    fields["language"] = best.language
                if best.tags and not b.get("tags"):
                    fields["tags"] = ", ".join(best.tags[:6])
                if best.cover_url and not b.get("cover_path"):
                    raw_img = download_image_bytes(best.cover_url)
                    if raw_img:
                        saved = save_cover_image(raw_img, b["file_path"])
                        if saved:
                            fields["cover_path"] = saved
                if fields:
                    self.db.update_book_metadata(int(b["id"]), fields)
                    updated += 1
            except Exception:
                continue
        self.done.emit(updated, total)


class BatchToolsDialog(QDialog):
    library_changed = Signal()

    def __init__(self, db: LibraryDatabase, settings: SettingsManager, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self.settings = settings
        self._worker: _BatchMetaWorker | None = None
        self.setWindowTitle("⚡ Herramientas por Lotes — Metadatos HD, Etiquetas y Conversión")
        self.resize(780, 580)
        self._build_ui()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Selecciona los títulos sobre los que aplicar acciones por lotes:"))
        top.addStretch()
        b_all = QPushButton("Marcar todos")
        b_all.clicked.connect(lambda: self._check_all(True))
        b_none = QPushButton("Desmarcar")
        b_none.clicked.connect(lambda: self._check_all(False))
        top.addWidget(b_all)
        top.addWidget(b_none)
        lay.addLayout(top)

        self.book_list = QListWidget()
        for b in self.db.list_books(sort_by="title"):
            cov_flag = "🖼" if b.get("cover_path") else "⬜"
            it = QListWidgetItem(f"{cov_flag} {b['title']} — {b['author']} [{b['format'].upper()}]")
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked)
            it.setData(Qt.ItemDataRole.UserRole, b)
            self.book_list.addItem(it)
        lay.addWidget(self.book_list, 1)

        # Action 1: Online HD Metadata + Covers
        grp_hd = QGroupBox("1. Descarga automática de portadas HD y metadatos (Google Books + OpenLibrary)")
        hl1 = QHBoxLayout(grp_hd)
        btn_hd = QPushButton("🌐 Completar metadatos y portadas HD en los marcados")
        btn_hd.setObjectName("PrimaryButton")
        btn_hd.clicked.connect(self._run_batch_metadata)
        hl1.addWidget(btn_hd)
        lay.addWidget(grp_hd)

        # Action 2: Batch Series / Tag
        grp_tag = QGroupBox("2. Edición masiva de Saga o Etiqueta")
        hl2 = QHBoxLayout(grp_tag)
        self.ed_batch_series = QLineEdit()
        self.ed_batch_series.setPlaceholderText("Asignar Saga/Serie…")
        self.ed_batch_tag = QLineEdit()
        self.ed_batch_tag.setPlaceholderText("Añadir etiqueta…")
        btn_apply_tag = QPushButton("Aplicar a marcados")
        btn_apply_tag.clicked.connect(self._apply_batch_tags)
        hl2.addWidget(self.ed_batch_series, 1)
        hl2.addWidget(self.ed_batch_tag, 1)
        hl2.addWidget(btn_apply_tag)
        lay.addWidget(grp_tag)

        # Action 3: Batch Format Convert via Calibre
        grp_cv = QGroupBox("3. Conversión de formatos por lotes (Calibre ebook-convert)")
        hl3 = QHBoxLayout(grp_cv)
        self.cmb_fmt = QComboBox()
        self.cmb_fmt.addItems(["EPUB", "PDF", "AZW3", "MOBI", "FB2", "DOCX", "TXT"])
        btn_conv = QPushButton("🔄 Convertir marcados a carpeta…")
        btn_conv.clicked.connect(self._run_batch_convert)
        hl3.addWidget(QLabel("Destino:"))
        hl3.addWidget(self.cmb_fmt)
        hl3.addWidget(btn_conv, 1)
        lay.addWidget(grp_cv)

        self.prog = QProgressBar()
        self.prog.setVisible(False)
        lay.addWidget(self.prog)
        self.lbl_stat = QLabel("")
        self.lbl_stat.setObjectName("SecondaryText")
        lay.addWidget(self.lbl_stat)

        btn_close = QPushButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

    def _check_all(self, state: bool) -> None:
        st = Qt.CheckState.Checked if state else Qt.CheckState.Unchecked
        for i in range(self.book_list.count()):
            self.book_list.item(i).setCheckState(st)

    def _selected_books(self) -> list[dict[str, Any]]:
        out = []
        for i in range(self.book_list.count()):
            it = self.book_list.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                out.append(it.data(Qt.ItemDataRole.UserRole))
        return out

    def _run_batch_metadata(self) -> None:
        books = self._selected_books()
        if not books:
            QMessageBox.information(self, "Sin selección", "Marca al menos un libro.")
            return
        self.prog.setVisible(True)
        self.prog.setRange(0, len(books))
        self._worker = _BatchMetaWorker(self.db, books)
        self._worker.progress.connect(lambda i, t, n: (self.prog.setValue(i), self.lbl_stat.setText(f"Buscando ({i}/{t}): {n}")))
        self._worker.done.connect(self._on_batch_meta_done)
        self._worker.start()

    def _on_batch_meta_done(self, updated: int, total: int) -> None:
        self.prog.setVisible(False)
        self.lbl_stat.setText(f"Completado: {updated} de {total} libros actualizados con metadatos/portadas HD.")
        self.library_changed.emit()

    def _apply_batch_tags(self) -> None:
        books = self._selected_books()
        if not books:
            return
        series = self.ed_batch_series.text().strip()
        tag = self.ed_batch_tag.text().strip()
        for b in books:
            upd: dict[str, Any] = {}
            if series:
                upd["series_name"] = series
            if tag:
                existing = [t.strip() for t in (b.get("tags") or "").split(",") if t.strip()]
                if tag not in existing:
                    existing.append(tag)
                upd["tags"] = ", ".join(existing)
            if upd:
                self.db.update_book_metadata(int(b["id"]), upd)
        self.library_changed.emit()
        self.lbl_stat.setText(f"Metadatos aplicados a {len(books)} títulos.")

    def _run_batch_convert(self) -> None:
        books = self._selected_books()
        cal_path = self.settings.get("calibre_convert_path", "")
        if not books:
            return
        if not cal_path or not Path(cal_path).is_file():
            QMessageBox.warning(self, "Calibre no encontrado", "Configura ebook-convert.exe en Ajustes.")
            return
        out_dir = QFileDialog.getExistingDirectory(self, "Carpeta de destino para archivos convertidos")
        if not out_dir:
            return
        ext = self.cmb_fmt.currentText().lower()
        ok_cnt = 0
        for b in books:
            src = Path(b["file_path"])
            target = Path(out_dir) / f"{src.stem}.{ext}"
            ok, _ = convert_document_calibre(src, target, cal_path)
            if ok:
                ok_cnt += 1
        QMessageBox.information(self, "Conversión por lotes", f"Convertidos {ok_cnt} de {len(books)} archivos a .{ext.upper()}.")


# ----------------------------------------------------------------------
# 4. Command Palette Dialog (Ctrl+P — Quick Launcher for Books & Actions)
# ----------------------------------------------------------------------
class CommandPaletteDialog(QDialog):
    """VS Code / Obsidian-style instant command & book launcher (Ctrl+P)."""

    def __init__(self, entries: list[tuple[str, str, Callable[[], None]]], parent: QWidget | None = None):
        super().__init__(parent)
        self._entries = entries  # (category_badge, label, callback)
        self.setWindowTitle("⌘ Paleta de Comandos — Ágora de Letras Ultimate")
        self.resize(620, 420)
        self._build_ui()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        self.ed = QLineEdit()
        self.ed.setPlaceholderText("Escribe un comando, tema o título de libro… (Enter para ejecutar)")
        self.ed.textChanged.connect(self._filter)
        self.ed.returnPressed.connect(self._run_current)
        lay.addWidget(self.ed)

        self.lst = QListWidget()
        self.lst.itemActivated.connect(self._run_item)
        lay.addWidget(self.lst, 1)

        self._filter("")
        self.ed.setFocus()

    def _filter(self, query: str) -> None:
        q = query.strip().lower()
        self.lst.clear()
        for badge, label, cb in self._entries:
            if not q or q in label.lower() or q in badge.lower():
                it = QListWidgetItem(f"{badge}   {label}")
                it.setData(Qt.ItemDataRole.UserRole, cb)
                self.lst.addItem(it)
                if self.lst.count() >= 60:
                    break
        if self.lst.count() > 0:
            self.lst.setCurrentRow(0)

    def _run_current(self) -> None:
        it = self.lst.currentItem()
        if it:
            self._run_item(it)

    def _run_item(self, item: QListWidgetItem) -> None:
        cb = item.data(Qt.ItemDataRole.UserRole)
        self.accept()
        if callable(cb):
            cb()
