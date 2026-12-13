"""Flagship Calibre-inspired MainWindow for Ágora de Letras Ultimate."""

from __future__ import annotations

import hashlib
import webbrowser
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStatusBar,
    QTabBar,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.database import LibraryDatabase
from ..core.scanner import import_calibre_library, import_single_file, scan_folder_hybrid
from ..core.settings import SettingsManager
from ..core.updater import UpdateInfo, check_github_updates
from ..core.wifi_opds_server import AgoraWifiOpdsServer
from ..version import ALL_SUPPORTED_FORMATS, APP_AUTHOR, APP_NAME, APP_VERSION, FORMAT_LABELS
from .library_widget import LibraryWidget, make_book_cover_pixmap, make_circular_logo
from .metadata_dialog import MetadataDialog
from .reader_tab import ReaderTab
from .settings_dialog import SettingsDialog
from .stats_dialog import StatsDialog
from .themes import THEMES, build_app_qss, get_theme
from .v2_dialogs import BatchToolsDialog, BridgeDialog, CommandPaletteDialog, GlobalSearchDialog


# ----------------------------------------------------------------------
# Background Scanner Thread (keeps UI 60fps during big imports)
# ----------------------------------------------------------------------
class ScanWorker(QThread):
    progress = Signal(int, int, str)
    finished_scan = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        db: LibraryDatabase,
        paths: list[Path],
        *,
        calibre_mode: bool = False,
        recursive: bool = True,
        include_code: bool = False,
    ):
        super().__init__()
        self.db = db
        self.paths = paths
        self.calibre_mode = calibre_mode
        self.recursive = recursive
        self.include_code = include_code

    def run(self) -> None:
        summary = {"total": 0, "imported": 0, "errors": 0, "last_book_id": None}
        try:
            for p in self.paths:
                if self.calibre_mode:
                    res = import_calibre_library(
                        self.db, p, progress_cb=lambda i, t, n: self.progress.emit(i, t, n)
                    )
                    summary["total"] += res["total"]
                    summary["imported"] += res["imported"]
                    summary["errors"] += res["errors"]
                elif p.is_dir():
                    res = scan_folder_hybrid(
                        self.db,
                        p,
                        recursive=self.recursive,
                        include_code=self.include_code,
                        progress_cb=lambda i, t, n: self.progress.emit(i, t, n),
                    )
                    summary["total"] += res["total"]
                    summary["imported"] += res["imported"]
                    summary["errors"] += res["errors"]
                elif p.is_file():
                    self.progress.emit(1, 1, p.name)
                    bid = import_single_file(self.db, p)
                    summary["total"] += 1
                    if bid is not None:
                        summary["imported"] += 1
                        summary["last_book_id"] = bid
            self.finished_scan.emit(summary)
        except Exception as exc:
            self.failed.emit(str(exc))


class _UpdateCheckWorker(QThread):
    result = Signal(object)

    def run(self) -> None:
        self.result.emit(check_github_updates())


# ----------------------------------------------------------------------
# Main Window
# ----------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self, db: LibraryDatabase, settings: SettingsManager):
        super().__init__()
        self.db = db
        self.settings = settings
        self._scan_worker: ScanWorker | None = None
        self._upd_worker: _UpdateCheckWorker | None = None
        self._open_tabs: dict[int, ReaderTab] = {}  # book_id -> ReaderTab
        self._selected_book_id: int | None = None
        self._unlocked_private_shelves: set[int] = set()
        self.wifi_server = AgoraWifiOpdsServer(self.db, port=int(self.settings.get("wifi_server_port", 8085)))

        # Active library filter state
        self._filter_state: dict[str, Any] = {
            "category": "all",
            "filter_mode": "all",
            "author": "",
            "series": "",
            "collection_id": None,
            "folder_path": "",
        }

        self.setWindowTitle(f"{APP_NAME} · {APP_AUTHOR}")
        self.resize(1380, 860)
        self.setMinimumSize(1020, 660)

        self._build_menubar()
        self._build_ui()
        self._setup_shortcuts()
        self.apply_theme()
        self.refresh_all()
        self._restore_saved_tabs()
        if self.settings.get("check_updates_on_startup", True):
            QTimer.singleShot(3500, lambda: self._check_updates(silent=True))

    # ------------------------------------------------------------------
    # Menu Bar
    # ------------------------------------------------------------------
    def _build_menubar(self) -> None:
        mb = self.menuBar()

        m_file = mb.addMenu("Archivo")
        act_open = QAction("📖 Abrir libro, cómic o documento…", self)
        act_open.setShortcut("Ctrl+O")
        act_open.triggered.connect(self._open_files_dialog)
        m_file.addAction(act_open)

        act_link = QAction("📂 Vincular carpeta (sin duplicar)…", self)
        act_link.setShortcut("Ctrl+Shift+O")
        act_link.triggered.connect(self._link_folder_dialog)
        m_file.addAction(act_link)

        act_cal = QAction("🏛️ Importar biblioteca de Calibre…", self)
        act_cal.triggered.connect(self._import_calibre_dialog)
        m_file.addAction(act_cal)

        m_file.addSeparator()
        act_rescan = QAction("🔄 Re-escanear carpetas vinculadas", self)
        act_rescan.setShortcut("F5")
        act_rescan.triggered.connect(self._rescan_all_folders)
        m_file.addAction(act_rescan)

        m_file.addSeparator()
        act_exit = QAction("Salir", self)
        act_exit.setShortcut("Ctrl+Q")
        act_exit.triggered.connect(self.close)
        m_file.addAction(act_exit)

        m_view = mb.addMenu("Ver")
        act_grid = QAction("⊞ Vista Cuadrícula de Portadas", self)
        act_grid.triggered.connect(lambda: self._set_library_view("grid"))
        m_view.addAction(act_grid)

        act_tbl = QAction("☰ Vista Tabla estilo Calibre", self)
        act_tbl.triggered.connect(lambda: self._set_library_view("table"))
        m_view.addAction(act_tbl)

        m_view.addSeparator()
        act_zen = QAction("⛶ Pantalla completa / Modo Zen", self)
        act_zen.setShortcut("F11")
        act_zen.triggered.connect(self._toggle_fullscreen)
        m_view.addAction(act_zen)

        m_tools = mb.addMenu("Herramientas")
        act_fts = QAction("🔍 Búsqueda global en TODOS los libros (FTS5)…", self)
        act_fts.setShortcut("Ctrl+Shift+F")
        act_fts.triggered.connect(self._open_global_search)
        m_tools.addAction(act_fts)

        act_bridge = QAction("📡 Puente Wi-Fi / OPDS + USB Kindle/Kobo + WebDAV…", self)
        act_bridge.triggered.connect(self._open_bridge_dialog)
        m_tools.addAction(act_bridge)

        act_batch = QAction("⚡ Herramientas por Lotes (Metadatos HD y Conversión)…", self)
        act_batch.triggered.connect(self._open_batch_dialog)
        m_tools.addAction(act_batch)

        act_pal = QAction("⌘ Paleta de Comandos rápida…", self)
        act_pal.setShortcut("Ctrl+P")
        act_pal.triggered.connect(self._open_command_palette)
        m_tools.addAction(act_pal)

        m_tools.addSeparator()
        act_stats = QAction("📊 Ágora Wrapped y Estadísticas…", self)
        act_stats.triggered.connect(self._open_stats_dialog)
        m_tools.addAction(act_stats)

        act_settings = QAction("⚙ Configuración completa…", self)
        act_settings.setShortcut("Ctrl+,")
        act_settings.triggered.connect(self._open_settings_dialog)
        m_tools.addAction(act_settings)

        m_help = mb.addMenu("Ayuda")
        act_upd = QAction("🔄 Comprobar actualizaciones en GitHub…", self)
        act_upd.triggered.connect(lambda: self._check_updates(silent=False))
        m_help.addAction(act_upd)

        act_about = QAction("Acerca de Ágora de Letras Ultimate", self)
        act_about.triggered.connect(self._show_about)
        m_help.addAction(act_about)

    # ------------------------------------------------------------------
    # Main Layout
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Top Brand & Command Ribbon ----
        topbar = QFrame()
        topbar.setObjectName("TopBar")
        tlay = QHBoxLayout(topbar)
        tlay.setContentsMargins(14, 8, 14, 8)
        tlay.setSpacing(10)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(make_circular_logo(42))
        tlay.addWidget(logo_lbl)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        lbl_brand = QLabel("ÁGORA DE LETRAS ULTIMATE")
        lbl_brand.setObjectName("BrandTitle")
        lbl_sub = QLabel(f"v{APP_VERSION} · {APP_AUTHOR}")
        lbl_sub.setObjectName("BrandSubtitle")
        brand_col.addWidget(lbl_brand)
        brand_col.addWidget(lbl_sub)
        tlay.addLayout(brand_col)

        tlay.addSpacing(12)

        # Instant Search
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("🔍 Buscar por título, autor, saga, etiqueta o formato… (Ctrl+K)")
        self.ed_search.setMinimumWidth(260)
        self.ed_search.setMaximumWidth(420)
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(self.refresh_library)
        tlay.addWidget(self.ed_search, 1)

        # Quick Actions
        btn_open = QPushButton("📖 Abrir")
        btn_open.setObjectName("PrimaryButton")
        btn_open.setToolTip("Abrir cualquier libro, cómic o documento (Ctrl+O)")
        btn_open.clicked.connect(self._open_files_dialog)
        tlay.addWidget(btn_open)

        btn_folder = QPushButton("📂 Carpeta")
        btn_folder.setToolTip("Vincular carpeta sin duplicar archivos")
        btn_folder.clicked.connect(self._link_folder_dialog)
        tlay.addWidget(btn_folder)

        btn_cal = QPushButton("🏛️ Calibre")
        btn_cal.setToolTip("Importar una biblioteca de Calibre existente")
        btn_cal.clicked.connect(self._import_calibre_dialog)
        tlay.addWidget(btn_cal)

        # Sort selector
        self.cmb_sort = QComboBox()
        self.cmb_sort.addItem("Orden: Recientes", "recent")
        self.cmb_sort.addItem("Orden: Título A-Z", "title")
        self.cmb_sort.addItem("Orden: Autor A-Z", "author")
        self.cmb_sort.addItem("Orden: Saga", "series")
        self.cmb_sort.addItem("Orden: Progreso", "progress")
        self.cmb_sort.addItem("Orden: Valoración ★", "rating")
        self.cmb_sort.addItem("Orden: Formato", "format")
        self.cmb_sort.currentIndexChanged.connect(self.refresh_library)
        tlay.addWidget(self.cmb_sort)

        # View Mode Toggle
        self.btn_grid = QPushButton("⊞")
        self.btn_grid.setObjectName("GhostButton")
        self.btn_grid.setCheckable(True)
        self.btn_grid.setToolTip("Vista Cuadrícula de Portadas")
        self.btn_grid.clicked.connect(lambda: self._set_library_view("grid"))

        self.btn_table = QPushButton("☰")
        self.btn_table.setObjectName("GhostButton")
        self.btn_table.setCheckable(True)
        self.btn_table.setToolTip("Vista Tabla estilo Calibre")
        self.btn_table.clicked.connect(lambda: self._set_library_view("table"))
        tlay.addWidget(self.btn_grid)
        tlay.addWidget(self.btn_table)

        btn_theme = QPushButton("🌓")
        btn_theme.setObjectName("GhostButton")
        btn_theme.setToolTip("Cambiar rápidamente entre temas de Ágora de Letras")
        btn_theme.clicked.connect(self._cycle_theme)
        tlay.addWidget(btn_theme)

        self.btn_inspector = QPushButton("ℹ")
        self.btn_inspector.setObjectName("GhostButton")
        self.btn_inspector.setCheckable(True)
        self.btn_inspector.setChecked(bool(self.settings.get("show_inspector_panel", True)))
        self.btn_inspector.setToolTip("Mostrar/ocultar panel inspector derecho")
        self.btn_inspector.clicked.connect(self._toggle_inspector)
        tlay.addWidget(self.btn_inspector)

        btn_stats = QPushButton("📊")
        btn_stats.setObjectName("GhostButton")
        btn_stats.setToolTip("Ágora Wrapped y Estadísticas")
        btn_stats.clicked.connect(self._open_stats_dialog)
        tlay.addWidget(btn_stats)

        btn_fts = QPushButton("🔎")
        btn_fts.setObjectName("GhostButton")
        btn_fts.setToolTip("Búsqueda Global dentro de TODOS tus libros (Ctrl+Shift+F)")
        btn_fts.clicked.connect(self._open_global_search)
        tlay.addWidget(btn_fts)

        btn_bridge = QPushButton("📡")
        btn_bridge.setObjectName("GhostButton")
        btn_bridge.setToolTip("Puente Wi-Fi/OPDS (QR Android), USB Kindle/Kobo y WebDAV")
        btn_bridge.clicked.connect(self._open_bridge_dialog)
        tlay.addWidget(btn_bridge)

        btn_batch = QPushButton("⚡")
        btn_batch.setObjectName("GhostButton")
        btn_batch.setToolTip("Herramientas por lotes: Portadas HD, etiquetas y conversión")
        btn_batch.clicked.connect(self._open_batch_dialog)
        tlay.addWidget(btn_batch)

        btn_pal = QPushButton("⌘")
        btn_pal.setObjectName("GhostButton")
        btn_pal.setToolTip("Paleta de Comandos rápida (Ctrl+P)")
        btn_pal.clicked.connect(self._open_command_palette)
        tlay.addWidget(btn_pal)

        btn_cfg = QPushButton("⚙ Ajustes")
        btn_cfg.clicked.connect(self._open_settings_dialog)
        tlay.addWidget(btn_cfg)

        root.addWidget(topbar)

        # ---- Central Multi-Tab Workspace ----
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self._close_reader_tab)
        root.addWidget(self.tabs, 1)

        # Tab 0: Library Workspace (Sidebar + LibraryWidget + Inspector)
        self.library_tab_widget = self._build_library_workspace()
        self.tabs.addTab(self.library_tab_widget, "🏛️  Biblioteca")
        # Make Tab 0 non-closable!
        self.tabs.tabBar().setTabButton(0, QTabBar.ButtonPosition.RightSide, None)
        self.tabs.tabBar().setTabButton(0, QTabBar.ButtonPosition.LeftSide, None)

        # ---- Status Bar ----
        sb = QStatusBar()
        self.setStatusBar(sb)
        self.lbl_status = QLabel("Listo · Ágora de Letras Ultimate")
        sb.addWidget(self.lbl_status, 1)

        self.scan_progress = QProgressBar()
        self.scan_progress.setFixedWidth(220)
        self.scan_progress.setVisible(False)
        sb.addPermanentWidget(self.scan_progress)

    def _build_library_workspace(self) -> QWidget:
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # 1. Left Navigation Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setMinimumWidth(210)
        sidebar.setMaximumWidth(310)
        slay = QVBoxLayout(sidebar)
        slay.setContentsMargins(8, 10, 8, 10)
        slay.setSpacing(8)

        self.nav_tree = QTreeWidget()
        self.nav_tree.setHeaderHidden(True)
        self.nav_tree.setIndentation(14)
        self.nav_tree.itemClicked.connect(self._on_nav_clicked)
        slay.addWidget(self.nav_tree, 1)

        side_btns = QHBoxLayout()
        btn_new_shelf = QPushButton("+ Estantería")
        btn_new_shelf.clicked.connect(self._create_shelf_dialog)
        btn_rescan = QPushButton("🔄 Escanear")
        btn_rescan.clicked.connect(self._rescan_all_folders)
        side_btns.addWidget(btn_new_shelf)
        side_btns.addWidget(btn_rescan)
        slay.addLayout(side_btns)
        splitter.addWidget(sidebar)

        # 2. Center Library Widget
        self.library_widget = LibraryWidget(self.settings)
        self.library_widget.book_selected.connect(self._on_book_selected)
        self.library_widget.book_activated.connect(lambda bid: self.open_book_in_tab(bid, open_split_notes=False))
        self.library_widget.book_open_split.connect(lambda bid: self.open_book_in_tab(bid, open_split_notes=True))
        self.library_widget.book_edit_requested.connect(self._edit_book_metadata)
        self.library_widget.book_toggle_favorite.connect(self._toggle_favorite)
        self.library_widget.book_toggle_finished.connect(self._toggle_finished)
        self.library_widget.book_delete_requested.connect(self._remove_book_from_library)
        self.library_widget.files_dropped.connect(self._on_files_dropped)
        self.library_widget.request_link_folder.connect(self._link_folder_dialog)
        self.library_widget.request_import_calibre.connect(self._import_calibre_dialog)
        self.library_widget.request_open_file.connect(self._open_files_dialog)
        splitter.addWidget(self.library_widget)

        # 3. Right Inspector Panel (Calibre-style Book Details)
        self.inspector_panel = self._build_inspector_panel()
        self.inspector_panel.setVisible(bool(self.settings.get("show_inspector_panel", True)))
        splitter.addWidget(self.inspector_panel)

        splitter.setSizes([235, 860, 290])
        return splitter

    def _build_inspector_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("InspectorPanel")
        panel.setMinimumWidth(260)
        panel.setMaximumWidth(370)
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        lbl_head = QLabel("FICHA DEL TÍTULO")
        lbl_head.setObjectName("SectionHeading")
        lay.addWidget(lbl_head)

        self.insp_cover = QLabel()
        self.insp_cover.setFixedSize(186, 272)
        self.insp_cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.insp_cover, alignment=Qt.AlignmentFlag.AlignCenter)

        self.insp_title = QLabel("Selecciona un libro, cómic o documento")
        self.insp_title.setWordWrap(True)
        f = self.insp_title.font()
        f.setPointSize(12)
        f.setBold(True)
        self.insp_title.setFont(f)
        self.insp_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.insp_title)

        self.insp_author = QLabel("")
        self.insp_author.setObjectName("SecondaryText")
        self.insp_author.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.insp_author.setWordWrap(True)
        lay.addWidget(self.insp_author)

        self.insp_meta_badges = QLabel("")
        self.insp_meta_badges.setObjectName("SecondaryText")
        self.insp_meta_badges.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.insp_meta_badges.setWordWrap(True)
        lay.addWidget(self.insp_meta_badges)

        # Interactive quick star rating
        stars_row = QHBoxLayout()
        stars_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._star_buttons: list[QPushButton] = []
        for s in range(1, 6):
            btn = QPushButton("☆")
            btn.setObjectName("GhostButton")
            btn.setFixedWidth(30)
            btn.clicked.connect(lambda _=False, val=s: self._set_selected_rating(val))
            self._star_buttons.append(btn)
            stars_row.addWidget(btn)
        lay.addLayout(stars_row)

        self.insp_prog = QProgressBar()
        self.insp_prog.setRange(0, 100)
        self.insp_prog.setValue(0)
        self.insp_prog.setFixedHeight(7)
        self.insp_prog.setTextVisible(False)
        lay.addWidget(self.insp_prog)

        # Primary Read Actions
        self.btn_insp_read = QPushButton("📖  Leer ahora")
        self.btn_insp_read.setObjectName("PrimaryButton")
        self.btn_insp_read.setMinimumHeight(36)
        self.btn_insp_read.clicked.connect(self._open_selected_book)
        lay.addWidget(self.btn_insp_read)

        sub_btns = QHBoxLayout()
        self.btn_insp_split = QPushButton("◫ Leer + Notas")
        self.btn_insp_split.clicked.connect(self._open_selected_book_split)
        self.btn_insp_edit = QPushButton("📝 Editar / Conv.")
        self.btn_insp_edit.clicked.connect(self._edit_selected_book)
        sub_btns.addWidget(self.btn_insp_split)
        sub_btns.addWidget(self.btn_insp_edit)
        lay.addLayout(sub_btns)

        self.insp_desc = QLabel("")
        self.insp_desc.setWordWrap(True)
        self.insp_desc.setObjectName("SecondaryText")
        lay.addWidget(self.insp_desc)

        self.insp_path = QLabel("")
        self.insp_path.setWordWrap(True)
        self.insp_path.setObjectName("SecondaryText")
        lay.addWidget(self.insp_path)

        lay.addStretch()
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        self._update_inspector(None)
        return panel

    # ------------------------------------------------------------------
    # Refreshing Navigation, Library & Inspector
    # ------------------------------------------------------------------
    def refresh_all(self) -> None:
        self._rebuild_sidebar()
        self.refresh_library()
        if self._selected_book_id is not None:
            self._update_inspector(self.db.get_book(self._selected_book_id))

    def _rebuild_sidebar(self) -> None:
        self.nav_tree.clear()
        counts = self.db.get_counts()

        def add_group(title: str) -> QTreeWidgetItem:
            grp = QTreeWidgetItem([title])
            f = grp.font(0)
            f.setBold(True)
            grp.setFont(0, f)
            grp.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.nav_tree.addTopLevelItem(grp)
            grp.setExpanded(True)
            return grp

        def add_leaf(parent: QTreeWidgetItem, label: str, payload: dict[str, Any]) -> None:
            it = QTreeWidgetItem([label])
            it.setData(0, Qt.ItemDataRole.UserRole, payload)
            parent.addChild(it)

        g_lib = add_group("BIBLIOTECA")
        add_leaf(g_lib, f"🏛️  Todos los títulos ({counts['total']})", {"reset": True})
        add_leaf(g_lib, f"📖  Leyendo ahora ({counts['reading']})", {"filter_mode": "reading"})
        add_leaf(g_lib, f"★  Favoritos ({counts['favorites']})", {"filter_mode": "favorites"})
        add_leaf(g_lib, f"✓  Terminados ({counts['finished']})", {"filter_mode": "finished"})
        add_leaf(g_lib, "○  Sin empezar", {"filter_mode": "unread"})

        g_fmt = add_group("FORMATOS")
        add_leaf(g_fmt, f"📚  Libros eBooks ({counts['ebooks']})", {"category": "ebook"})
        add_leaf(g_fmt, f"💥  Cómics & Manga ({counts['comics']})", {"category": "comic"})
        add_leaf(g_fmt, f"📄  PDF y XPS ({counts['pdfs']})", {"category": "pdf"})
        add_leaf(g_fmt, f"📝  Documentos ({counts['documents']})", {"category": "document"})

        cols = self.db.list_collections()
        g_col = add_group("ESTANTERÍAS")
        for c in cols:
            lock = "🔒 " if c.get("is_private") else ""
            add_leaf(
                g_col,
                f"{lock}{c['icon']}  {c['name']} ({c['book_count']})",
                {"collection_id": int(c["id"]), "is_private": bool(c.get("is_private"))},
            )
        if not cols:
            empty = QTreeWidgetItem(["(Crea una con + Estantería)"])
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            g_col.addChild(empty)

        series_list = self.db.list_series()
        if series_list:
            g_ser = add_group("SAGAS / SERIES")
            for sname, cnt in series_list[:30]:
                add_leaf(g_ser, f"🔖  {sname} ({cnt})", {"series": sname})

        authors = self.db.list_authors()
        if authors:
            g_auth = add_group("AUTORES")
            for aname, cnt in authors[:25]:
                add_leaf(g_auth, f"✍  {aname} ({cnt})", {"author": aname})

        folders = self.db.list_linked_folders()
        if folders:
            g_fld = add_group("CARPETAS VINCULADAS")
            for f in folders:
                icon = "🏛️" if f["is_calibre"] else "📂"
                add_leaf(g_fld, f"{icon}  {f['label']}", {"folder_path": f["path"]})

    def _on_nav_clicked(self, item: QTreeWidgetItem) -> None:
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if not payload:
            return
        if payload.get("is_private") and payload.get("collection_id") is not None:
            cid = int(payload["collection_id"])
            pin_hash = self.settings.get("private_shelf_pin_hash", "")
            if pin_hash and cid not in self._unlocked_private_shelves:
                entered, ok = QInputDialog.getText(
                    self, "🔒 Estantería privada", "Introduce tu PIN para abrir esta estantería:", QLineEdit.EchoMode.Password
                )
                if not ok:
                    return
                if hashlib.sha256(entered.strip().encode("utf-8")).hexdigest() != pin_hash:
                    QMessageBox.warning(self, "PIN incorrecto", "El PIN introducido no coincide.")
                    return
                self._unlocked_private_shelves.add(cid)
        self._filter_state = {
            "category": "all",
            "filter_mode": "all",
            "author": "",
            "series": "",
            "collection_id": None,
            "folder_path": "",
        }
        if not payload.get("reset"):
            self._filter_state.update({k: v for k, v in payload.items() if k in self._filter_state})
        self.tabs.setCurrentIndex(0)
        self.refresh_library()

    def refresh_library(self) -> None:
        counts = self.db.get_counts()
        books = self.db.list_books(
            search=self.ed_search.text(),
            category=self._filter_state["category"],
            filter_mode=self._filter_state["filter_mode"],
            author=self._filter_state["author"],
            series=self._filter_state["series"],
            collection_id=self._filter_state["collection_id"],
            folder_path=self._filter_state["folder_path"],
            sort_by=self.cmb_sort.currentData() or "recent",
        )
        mode = self.settings.get("library_view_mode", "grid")
        self.btn_grid.setChecked(mode == "grid")
        self.btn_table.setChecked(mode == "table")
        self.library_widget.set_view_mode(mode)
        self.library_widget.set_books(books, has_any_in_db=(counts["total"] > 0))
        self.lbl_status.setText(
            f"Mostrando {len(books)} de {counts['total']} títulos  ·  "
            f"Libros: {counts['ebooks']}  |  Cómics: {counts['comics']}  |  "
            f"PDF: {counts['pdfs']}  |  Documentos: {counts['documents']}"
        )

    def _on_book_selected(self, book_id: int) -> None:
        self._selected_book_id = book_id
        self._update_inspector(self.db.get_book(book_id))

    def _update_inspector(self, book: dict[str, Any] | None) -> None:
        has_book = book is not None
        self.btn_insp_read.setEnabled(has_book)
        self.btn_insp_split.setEnabled(has_book)
        self.btn_insp_edit.setEnabled(has_book)

        if not book:
            self.insp_cover.setPixmap(make_circular_logo(132))
            self.insp_title.setText("Ágora de Letras Ultimate")
            self.insp_author.setText("Selecciona cualquier título para ver su ficha completa.")
            self.insp_meta_badges.setText("")
            self.insp_prog.setValue(0)
            self.insp_desc.setText("")
            self.insp_path.setText("")
            for btn in self._star_buttons:
                btn.setText("☆")
                btn.setEnabled(False)
            return

        self.insp_cover.setPixmap(make_book_cover_pixmap(book, 184, 268))
        self.insp_title.setText(book["title"])
        author_line = book["author"]
        if book.get("series_name"):
            idx_txt = f" #{book['series_index']:g}" if float(book.get("series_index") or 0) > 0 else ""
            author_line += f"\n{book['series_name']}{idx_txt}"
        self.insp_author.setText(author_line)

        fmt = FORMAT_LABELS.get(book["format"].lower(), book["format"].upper())
        size_mb = float(book.get("file_size", 0)) / (1024 * 1024)
        size_txt = f"{size_mb:.1f} MB" if size_mb >= 0.1 else f"{int(book.get('file_size', 0)) // 1024} KB"
        pages = f" · {book['page_count']} págs/caps" if int(book.get("page_count", 0)) > 0 else ""
        pct = float(book.get("progress_percent", 0.0))
        self.insp_meta_badges.setText(f"{fmt} · {size_txt}{pages} · {pct:.0f}% leído")
        self.insp_prog.setValue(int(round(pct)))

        rating = int(book.get("rating", 0))
        for i, btn in enumerate(self._star_buttons, start=1):
            btn.setEnabled(True)
            btn.setText("★" if i <= rating else "☆")

        desc = (book.get("description") or "").strip()
        self.insp_desc.setText(desc[:420] + ("…" if len(desc) > 420 else "") if desc else "Sin sinopsis registrada.")
        self.insp_path.setText(f"Archivo: {book['file_path']}")

    # ------------------------------------------------------------------
    # Multi-Tab Reader Management
    # ------------------------------------------------------------------
    def open_book_in_tab(self, book_id: int, *, open_split_notes: bool = False) -> None:
        if book_id in self._open_tabs:
            tab = self._open_tabs[book_id]
            idx = self.tabs.indexOf(tab)
            if idx >= 0:
                self.tabs.setCurrentIndex(idx)
                if open_split_notes:
                    tab.set_split_mode("notes")
                return

        book = self.db.get_book(book_id)
        if not book:
            return
        if not Path(book["file_path"]).is_file():
            QMessageBox.warning(
                self,
                "Archivo no encontrado",
                f"El archivo ya no existe en su ubicación original:\n{book['file_path']}",
            )
            return

        try:
            tab = ReaderTab(self.db, self.settings, book, open_split_notes=open_split_notes)
            tab.book_updated.connect(self._on_reader_book_updated)
            label = book["title"]
            if len(label) > 26:
                label = label[:24] + "…"
            fmt = FORMAT_LABELS.get(book["format"].lower(), book["format"].upper())
            idx = self.tabs.addTab(tab, f"{label} [{fmt}]")
            self._open_tabs[book_id] = tab
            self.tabs.setCurrentIndex(idx)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Error al abrir documento",
                f"No se pudo abrir '{book['title']}':\n\n{exc}",
            )

    def _close_reader_tab(self, index: int) -> None:
        if index == 0:
            return  # Library tab stays pinned
        widget = self.tabs.widget(index)
        if isinstance(widget, ReaderTab):
            widget.cleanup()
            self._open_tabs.pop(widget.book_id, None)
        self.tabs.removeTab(index)
        if widget:
            widget.deleteLater()

    def _on_reader_book_updated(self, book_id: int) -> None:
        if self._selected_book_id == book_id:
            self._update_inspector(self.db.get_book(book_id))

    def _restore_saved_tabs(self) -> None:
        if not self.settings.get("restore_open_tabs", True):
            return
        ids = self.settings.get("last_open_book_ids", []) or []
        for bid in ids[:6]:
            if self.db.get_book(int(bid)):
                try:
                    self.open_book_in_tab(int(bid))
                except Exception:
                    pass
        if ids:
            self.tabs.setCurrentIndex(0)

    # ------------------------------------------------------------------
    # Import / Scan Actions
    # ------------------------------------------------------------------
    def _open_files_dialog(self) -> None:
        exts = " ".join(f"*.{e}" for e in sorted(ALL_SUPPORTED_FORMATS))
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Abrir libros, cómics o documentos",
            self.settings.get("last_import_dir", ""),
            f"Todos los formatos soportados ({exts});;Libros (*.epub *.mobi *.azw *.azw3 *.fb2);;Cómics (*.cbr *.cbz *.cb7 *.cbt);;PDF/XPS (*.pdf *.xps);;Documentos (*.docx *.odt *.rtf *.md *.txt *.xlsx *.pptx *.html);;Todos (*.*)",
        )
        if not files:
            return
        self.settings.set("last_import_dir", str(Path(files[0]).parent))
        paths = [Path(f) for f in files]
        if len(paths) == 1:
            bid = import_single_file(self.db, paths[0])
            self.refresh_all()
            if bid is not None:
                self.open_book_in_tab(bid)
        else:
            self._start_scan(paths, calibre_mode=False)

    def _link_folder_dialog(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Vincular carpeta de libros, cómics o documentos (sin duplicar)",
            self.settings.get("last_import_dir", ""),
        )
        if not folder:
            return
        self.settings.set("last_import_dir", folder)
        self._start_scan([Path(folder)], calibre_mode=False)

    def _import_calibre_dialog(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Selecciona la carpeta raíz de tu biblioteca Calibre (contiene metadata.db)",
            str(Path.home()),
        )
        if not folder:
            return
        p = Path(folder)
        if not (p / "metadata.db").is_file():
            QMessageBox.warning(
                self,
                "No es una biblioteca de Calibre",
                "No se encontró 'metadata.db' en esa carpeta. Puedes vincularla como carpeta normal con '📂 Carpeta'.",
            )
            return
        self._start_scan([p], calibre_mode=True)

    def _rescan_all_folders(self) -> None:
        folders = self.db.list_linked_folders()
        if not folders:
            self._link_folder_dialog()
            return
        paths = [Path(f["path"]) for f in folders if Path(f["path"]).exists()]
        if paths:
            self._start_scan(paths, calibre_mode=False)

    def _on_files_dropped(self, paths: list[Path]) -> None:
        if len(paths) == 1 and paths[0].is_file():
            bid = import_single_file(self.db, paths[0])
            self.refresh_all()
            if bid is not None:
                self.open_book_in_tab(bid)
        else:
            self._start_scan(paths, calibre_mode=False)

    def _start_scan(self, paths: list[Path], *, calibre_mode: bool = False) -> None:
        if self._scan_worker is not None and self._scan_worker.isRunning():
            QMessageBox.information(self, "Escaneo en curso", "Ya hay una importación en curso. Espera unos segundos.")
            return
        self.scan_progress.setRange(0, 0)
        self.scan_progress.setVisible(True)
        self.lbl_status.setText("Indexando biblioteca en segundo plano (sin duplicar archivos)…")

        self._scan_worker = ScanWorker(
            self.db,
            paths,
            calibre_mode=calibre_mode,
            recursive=bool(self.settings.get("scan_subfolders", True)),
            include_code=bool(self.settings.get("include_code_files", False)),
        )
        self._scan_worker.progress.connect(self._on_scan_progress)
        self._scan_worker.finished_scan.connect(self._on_scan_finished)
        self._scan_worker.failed.connect(self._on_scan_failed)
        self._scan_worker.start()

    def _on_scan_progress(self, idx: int, total: int, name: str) -> None:
        if total > 0:
            self.scan_progress.setRange(0, total)
            self.scan_progress.setValue(idx)
        self.lbl_status.setText(f"Indexando ({idx}/{total}): {name}")

    def _on_scan_finished(self, summary: dict) -> None:
        self.scan_progress.setVisible(False)
        self.refresh_all()
        self.lbl_status.setText(
            f"Importación completada: {summary['imported']} títulos añadidos/actualizados "
            f"({summary['errors']} errores)."
        )
        if summary.get("last_book_id"):
            self.open_book_in_tab(int(summary["last_book_id"]))

    def _on_scan_failed(self, msg: str) -> None:
        self.scan_progress.setVisible(False)
        QMessageBox.warning(self, "Error durante el escaneo", msg)

    # ------------------------------------------------------------------
    # Book / Shelf / Settings Actions
    # ------------------------------------------------------------------
    def _create_shelf_dialog(self) -> None:
        name, ok = QInputDialog.getText(self, "Nueva estantería", "Nombre de la estantería:")
        if ok and name.strip():
            is_priv = (
                QMessageBox.question(
                    self,
                    "¿Estantería privada?",
                    f"¿Quieres proteger '{name.strip()}' como estantería privada 🔒 (con PIN)?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                == QMessageBox.StandardButton.Yes
            )
            if is_priv and not self.settings.get("private_shelf_pin_hash", ""):
                pin, ok2 = QInputDialog.getText(
                    self, "Configurar PIN", "Crea un PIN para tus estanterías privadas:", QLineEdit.EchoMode.Password
                )
                if ok2 and pin.strip():
                    self.settings.set("private_shelf_pin_hash", hashlib.sha256(pin.strip().encode("utf-8")).hexdigest())
            self.db.create_collection(name.strip(), is_private=is_priv)
            self._rebuild_sidebar()

    def _open_selected_book(self) -> None:
        if self._selected_book_id is not None:
            self.open_book_in_tab(self._selected_book_id, open_split_notes=False)

    def _open_selected_book_split(self) -> None:
        if self._selected_book_id is not None:
            self.open_book_in_tab(self._selected_book_id, open_split_notes=True)

    def _edit_selected_book(self) -> None:
        if self._selected_book_id is not None:
            self._edit_book_metadata(self._selected_book_id)

    def _edit_book_metadata(self, book_id: int) -> None:
        book = self.db.get_book(book_id)
        if not book:
            return
        dlg = MetadataDialog(self.db, self.settings, book, self)
        if dlg.exec():
            self.refresh_all()

    def _set_selected_rating(self, stars: int) -> None:
        if self._selected_book_id is None:
            return
        book = self.db.get_book(self._selected_book_id)
        if not book:
            return
        new_val = 0 if int(book.get("rating", 0)) == stars else stars
        self.db.update_book_metadata(self._selected_book_id, {"rating": new_val})
        self.refresh_all()

    def _toggle_favorite(self, book_id: int) -> None:
        book = self.db.get_book(book_id)
        if book:
            self.db.update_book_metadata(book_id, {"is_favorite": 0 if book["is_favorite"] else 1})
            self.refresh_all()

    def _toggle_finished(self, book_id: int) -> None:
        book = self.db.get_book(book_id)
        if book:
            self.db.update_book_metadata(book_id, {"is_finished": 0 if book["is_finished"] else 1})
            self.refresh_all()

    def _remove_book_from_library(self, book_id: int) -> None:
        book = self.db.get_book(book_id)
        if not book:
            return
        if QMessageBox.question(
            self,
            "Quitar de la biblioteca",
            f"¿Quitar '{book['title']}' del índice de Ágora de Letras Ultimate?\n"
            "(El archivo original en tu disco duro NO se borrará).",
        ) == QMessageBox.StandardButton.Yes:
            if book_id in self._open_tabs:
                idx = self.tabs.indexOf(self._open_tabs[book_id])
                if idx >= 0:
                    self._close_reader_tab(idx)
            self.db.delete_book(book_id)
            if self._selected_book_id == book_id:
                self._selected_book_id = None
            self.refresh_all()

    def _set_library_view(self, mode: str) -> None:
        self.settings.set("library_view_mode", mode)
        self.refresh_library()

    def _toggle_inspector(self, checked: bool) -> None:
        self.inspector_panel.setVisible(checked)
        self.settings.set("show_inspector_panel", checked)

    def _cycle_theme(self) -> None:
        keys = list(THEMES.keys())
        cur = self.settings.get("ui_theme", "agora_dark")
        nxt = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else keys[0]
        self.settings.set("ui_theme", nxt)
        self.apply_theme()
        self.lbl_status.setText(f"Tema cambiado a: {THEMES[nxt].label}")

    def apply_theme(self) -> None:
        pal = get_theme(self.settings.get("ui_theme", "agora_dark"))
        qss = build_app_qss(
            pal,
            font_family=self.settings.get("ui_font_family", "Segoe UI"),
            font_size=int(self.settings.get("ui_font_size", 10)),
        )
        app = QApplication.instance()
        if app:
            app.setStyleSheet(qss)
        for tab in self._open_tabs.values():
            tab.apply_global_settings()

    def _open_settings_dialog(self) -> None:
        dlg = SettingsDialog(self.db, self.settings, self)
        dlg.settings_applied.connect(self._on_settings_applied)
        dlg.library_changed.connect(self.refresh_all)
        dlg.exec()

    def _on_settings_applied(self) -> None:
        self.apply_theme()
        self.refresh_library()

    def _open_stats_dialog(self) -> None:
        StatsDialog(self.db, self).exec()

    def _open_bridge_dialog(self) -> None:
        dlg = BridgeDialog(self.db, self.settings, self.wifi_server, self)
        dlg.library_changed.connect(self.refresh_all)
        dlg.exec()

    def _open_global_search(self) -> None:
        dlg = GlobalSearchDialog(self.db, self.settings, self)
        dlg.open_match.connect(self._open_book_at_location)
        dlg.exec()

    def _open_book_at_location(self, book_id: int, loc_idx: int) -> None:
        self.open_book_in_tab(book_id)
        if book_id in self._open_tabs:
            self._open_tabs[book_id].primary_pane.jump_to(loc_idx, loc_idx)

    def _open_batch_dialog(self) -> None:
        dlg = BatchToolsDialog(self.db, self.settings, self)
        dlg.library_changed.connect(self.refresh_all)
        dlg.exec()

    def _open_command_palette(self) -> None:
        entries = [
            ("⚡ Acción", "Abrir libro, cómic o documento…", self._open_files_dialog),
            ("⚡ Acción", "Vincular carpeta (sin duplicar)…", self._link_folder_dialog),
            ("⚡ Acción", "Importar biblioteca de Calibre…", self._import_calibre_dialog),
            ("🔍 Buscar", "Búsqueda global en TODOS los libros (FTS5)…", self._open_global_search),
            ("📡 Puente", "Servidor Wi-Fi / OPDS (QR Android) y USB Kindle/Kobo…", self._open_bridge_dialog),
            ("⚡ Lotes", "Descargar portadas HD y herramientas por lotes…", self._open_batch_dialog),
            ("📊 Stats", "Ágora Wrapped y Estadísticas HD…", self._open_stats_dialog),
            ("⚙ Ajustes", "Configuración completa…", self._open_settings_dialog),
            ("⛶ Vista", "Alternar Pantalla Completa / Modo Zen (F11)", self._toggle_fullscreen),
            ("🔄 App", "Comprobar actualizaciones en GitHub…", lambda: self._check_updates(silent=False)),
        ]
        for key, pal in THEMES.items():
            entries.append(("🎨 Tema", f"Cambiar tema a {pal.label}", lambda k=key: (self.settings.set("ui_theme", k), self.apply_theme())))
        for b in self.db.list_books(sort_by="recent")[:120]:
            bid = int(b["id"])
            entries.append((f"📖 {b['format'].upper()}", f"{b['title']} — {b['author']}", lambda i=bid: self.open_book_in_tab(i)))
        CommandPaletteDialog(entries, self).exec()

    def _check_updates(self, *, silent: bool = False) -> None:
        self._upd_worker = _UpdateCheckWorker()
        self._upd_worker.result.connect(lambda info: self._on_update_result(info, silent=silent))
        self._upd_worker.start()

    def _on_update_result(self, info: UpdateInfo | None, *, silent: bool) -> None:
        if info is None:
            if not silent:
                QMessageBox.information(self, "Actualizaciones", "No se pudo conectar con GitHub Releases en este momento.")
            return
        if info.has_update:
            ans = QMessageBox.question(
                self,
                "Nueva versión disponible",
                f"Hay una nueva versión de {APP_NAME}: v{info.latest_version} (actual: v{info.current_version}).\n\n"
                "¿Quieres abrir la página de descarga en GitHub Releases?",
            )
            if ans == QMessageBox.StandardButton.Yes:
                webbrowser.open(info.download_url or info.release_url)
        elif not silent:
            QMessageBox.information(
                self,
                "Aplicación actualizada",
                f"Ya tienes la última versión de {APP_NAME} (v{info.current_version}).",
            )

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            f"Acerca de {APP_NAME}",
            f"<h3>{APP_NAME} v{APP_VERSION}</h3>"
            f"<p><b>{APP_AUTHOR}</b></p>"
            "<p>Software de biblioteca universal y lector profesional para Windows estilo Calibre.<br/>"
            "Soporta eBooks (EPUB, MOBI, AZW3, FB2), Cómics & Manga (CBR, CBZ, CB7, CBT), "
            "PDF/XPS y Documentos (DOCX, ODT, RTF, XLSX, PPTX, MD, HTML, TXT, Código).</p>"
            "<p>100% local · Sin duplicar archivos · Compatible con <b>Ágora de Letras Android</b>.</p>",
        )

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+K"), self, lambda: self.ed_search.setFocus())
        QShortcut(QKeySequence("Ctrl+P"), self, self._open_command_palette)
        QShortcut(QKeySequence("Ctrl+Shift+F"), self, self._open_global_search)
        QShortcut(QKeySequence("Ctrl+W"), self, lambda: self._close_reader_tab(self.tabs.currentIndex()))

    def closeEvent(self, event) -> None:
        self.wifi_server.stop()
        # Save open tab book IDs for session restore
        self.settings.set("last_open_book_ids", list(self._open_tabs.keys()))
        for tab in list(self._open_tabs.values()):
            tab.cleanup()
        self.db.close()
        super().closeEvent(event)
