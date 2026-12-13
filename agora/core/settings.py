"""Comprehensive persistent settings manager for Ágora de Letras Ultimate."""

from __future__ import annotations

import json
import os
import shutil
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any


def get_app_data_dir() -> Path:
    """Return persistent user data directory on Windows, macOS, or Linux (with portable fallback)."""
    override = os.environ.get("AGORA_DATA_DIR", "").strip()
    candidates = []
    if override:
        candidates.append(Path(override))

    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        candidates.append(base / "AgoraDeLetrasUltimate")
    elif sys.platform == "darwin":
        candidates.append(Path.home() / "Library" / "Application Support" / "AgoraDeLetrasUltimate")
    else:
        xdg = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        candidates.append(xdg / "AgoraDeLetrasUltimate")

    candidates.append(Path(__file__).resolve().parent.parent.parent / "data")

    for data_dir in candidates:
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            (data_dir / "covers").mkdir(exist_ok=True)
            (data_dir / "cache").mkdir(exist_ok=True)
            (data_dir / "backups").mkdir(exist_ok=True)
            return data_dir
        except OSError:
            continue
    return Path(__file__).resolve().parent.parent.parent / "data"


def detect_calibre_converter() -> str:
    """Auto-detect Calibre's ebook-convert binary across Windows, macOS, and Linux."""
    candidates: list[str | None] = [shutil.which("ebook-convert")]
    if sys.platform == "win32":
        candidates.extend([
            r"C:\Program Files\Calibre2\ebook-convert.exe",
            r"C:\Program Files (x86)\Calibre2\ebook-convert.exe",
        ])
    elif sys.platform == "darwin":
        candidates.extend([
            "/Applications/calibre.app/Contents/MacOS/ebook-convert",
            str(Path.home() / "Applications" / "calibre.app" / "Contents" / "MacOS" / "ebook-convert"),
        ])
    else:
        candidates.extend(["/usr/bin/ebook-convert", "/opt/calibre/ebook-convert"])

    for cand in candidates:
        if cand and Path(cand).is_file():
            return str(cand)
    return ""


def detect_archive_tool() -> str:
    """Auto-detect external RAR/7z extraction tool across Windows, macOS, and Linux."""
    candidates: list[str | None] = [shutil.which("unrar"), shutil.which("7z"), shutil.which("bsdtar")]
    if sys.platform == "win32":
        candidates.extend([
            r"C:\Program Files\WinRAR\UnRAR.exe",
            r"C:\Program Files (x86)\WinRAR\UnRAR.exe",
            r"C:\Program Files\7-Zip\7z.exe",
            r"C:\Program Files (x86)\7-Zip\7z.exe",
            r"C:\Windows\System32\tar.exe",
        ])
    elif sys.platform == "darwin":
        candidates.extend([
            "/opt/homebrew/bin/unrar",
            "/usr/local/bin/unrar",
            "/opt/homebrew/bin/7z",
            "/usr/bin/tar",
        ])
    else:
        candidates.extend(["/usr/bin/unrar", "/usr/bin/7z", "/usr/bin/bsdtar", "/usr/bin/tar"])

    for cand in candidates:
        if cand and Path(cand).is_file():
            return str(cand)
    return ""


_DEFAULT_UI_FONT = (
    "Segoe UI"
    if sys.platform == "win32"
    else ("SF Pro Text" if sys.platform == "darwin" else "DejaVu Sans")
)


DEFAULT_SETTINGS: dict[str, Any] = {
    # --- Appearance & UI ---
    "ui_theme": "agora_dark",             # agora_dark | paper_light | sepia | amoled | eink
    "ui_font_family": _DEFAULT_UI_FONT,
    "ui_font_size": 10,
    "library_view_mode": "grid",          # grid | table
    "cover_size": "comfortable",          # compact | comfortable | large
    "show_format_badges": True,
    "show_progress_bars": True,
    "show_inspector_panel": True,
    "show_sidebar": True,
    "restore_open_tabs": True,
    "last_open_book_ids": [],

    # --- Reflowable Reader (EPUB / MOBI / FB2 / DOCX / MD / TXT / HTML) ---
    "reader_theme": "inherit",            # inherit | agora_dark | paper_light | sepia | amoled | eink
    "reader_font_family": "Georgia",
    "reader_font_size": 18,
    "reader_line_height": 1.65,
    "reader_margin_h": 64,
    "reader_max_width": 860,
    "reader_text_align": "justify",       # justify | left
    "reader_paragraph_spacing": 12,
    "reader_first_line_indent": False,
    "reader_bionic_mode": False,
    "reader_paginated": True,             # True = page-by-page columns, False = continuous scroll
    "reader_layout_mode": "paginated",    # paginated | two_page | scroll
    "reader_warm_filter": 0,              # 0..40 warm amber tint intensity
    "reader_smooth_scroll": True,
    "reader_show_status_bar": True,

    # --- Fixed-Page & Comic/Manga Pro (PDF / XPS / CBR / CBZ / CB7 / CBT) ---
    "comic_layout": "single",             # single | double | manga_rtl
    "comic_fit_mode": "fit_page",         # fit_page | fit_width | fit_height | original
    "comic_bg_color": "#0A0E12",
    "comic_brightness": 1.0,              # 0.5..1.5
    "comic_contrast": 1.0,                # 0.5..1.8
    "comic_gamma": 1.0,                   # 0.6..1.8
    "comic_sharpen": False,
    "comic_invert_colors": False,
    "comic_auto_crop": False,             # Auto-trim white margins on scanned PDFs/comics
    "comic_show_thumbnails": False,
    "comic_preload_pages": 2,
    "pdf_render_dpi": 160,                # 110..300 DPI

    # --- Split View, Audio TTS, Ambient & AI Studio (v2.0) ---
    "default_split_mode": "none",         # none | notes | dual_doc | ai | audio
    "default_highlight_color": "#D4AF37", # Gold, Emerald, Sky, Rose
    "track_reading_time": True,
    "pomodoro_minutes": 25,
    "tts_engine": "auto",                 # auto | edge | sapi
    "tts_voice": "es-ES-AlvaroNeural",
    "tts_rate": 1.0,
    "gemini_api_key": "",
    "translate_target_lang": "es",

    # --- Ecosystem: Wi-Fi / OPDS, WebDAV / KOReader Sync, Privacy & Updates (v2.0) ---
    "wifi_server_port": 8085,
    "webdav_url": "",
    "webdav_user": "",
    "webdav_password": "",
    "koreader_sync_url": "https://sync.koreader.rocks",
    "koreader_sync_user": "",
    "koreader_sync_pass": "",
    "private_shelf_pin_hash": "",
    "check_updates_on_startup": True,

    # --- Hybrid Library & External Integrations ---
    "hybrid_no_duplicate": True,          # Link folders in place without copying files
    "scan_subfolders": True,
    "auto_scan_on_startup": False,
    "include_code_files": False,
    "calibre_convert_path": "",
    "archive_tool_path": "",
    "custom_fonts_dir": "",
    "last_import_dir": str(Path.home() / "Documents"),
}


class SettingsManager:
    """Thread-safe JSON settings manager with defaults and auto-detection."""

    def __init__(self, path: Path | None = None):
        if path is not None:
            self.path = Path(path)
            self.data_dir = self.path.parent
            self.data_dir.mkdir(parents=True, exist_ok=True)
        else:
            self.data_dir = get_app_data_dir()
            self.path = self.data_dir / "settings.json"
        self._data: dict[str, Any] = deepcopy(DEFAULT_SETTINGS)
        self.load()

    def load(self) -> None:
        if self.path.is_file():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._data.update(loaded)
            except Exception:
                pass
        if not self._data.get("calibre_convert_path"):
            self._data["calibre_convert_path"] = detect_calibre_converter()
        if not self._data.get("archive_tool_path"):
            self._data["archive_tool_path"] = detect_archive_tool()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self._data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, DEFAULT_SETTINGS.get(key, default))

    def set(self, key: str, value: Any, autosave: bool = True) -> None:
        self._data[key] = value
        if autosave:
            self.save()

    def update(self, values: dict[str, Any], autosave: bool = True) -> None:
        self._data.update(values)
        if autosave:
            self.save()

    def reset_defaults(self) -> None:
        self._data = deepcopy(DEFAULT_SETTINGS)
        self._data["calibre_convert_path"] = detect_calibre_converter()
        self._data["archive_tool_path"] = detect_archive_tool()
        self.save()

    @property
    def all(self) -> dict[str, Any]:
        return deepcopy(self._data)
