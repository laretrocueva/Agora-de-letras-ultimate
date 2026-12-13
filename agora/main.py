"""Application entrypoint for Ágora de Letras Ultimate (Windows Desktop)."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QSplashScreen

from .core.database import LibraryDatabase
from .core.scanner import import_single_file
from .core.settings import SettingsManager
from .ui.library_widget import make_circular_logo
from .ui.main_window import MainWindow
from .version import APP_ID, APP_NAME, ASSETS_DIR


def ensure_windows_ico() -> Path:
    """Ensure a crisp multi-size circular Windows .ico icon exists in assets/."""
    ico_path = ASSETS_DIR / "agora_logo.ico"
    if ico_path.is_file():
        return ico_path

    src_path = ASSETS_DIR / "agora_logo.png"
    if not src_path.is_file():
        src_path = ASSETS_DIR / "agora_logo.jpg"
    if not src_path.is_file():
        return ico_path

    try:
        with Image.open(src_path) as im:
            im = im.convert("RGBA")
            size = min(im.width, im.height)
            left = (im.width - size) // 2
            top = (im.height - size) // 2
            im = im.crop((left, top, left + size, top + size)).resize((512, 512), Image.Resampling.LANCZOS)

            # Circular alpha mask
            mask = Image.new("L", (512, 512), 0)
            draw = ImageDraw.Draw(mask)
            draw.ellipse((6, 6, 506, 506), fill=255)
            im.putalpha(mask)
            im.save(
                ico_path,
                format="ICO",
                sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
            )
    except Exception:
        pass
    return ico_path


def run_app(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv

    # Ensure proper Windows taskbar grouping & custom icon
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass

    app = QApplication(args)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("Design by Plodi")

    ico_path = ensure_windows_ico() if sys.platform == "win32" else (ASSETS_DIR / "agora_logo.png")
    if ico_path.is_file():
        app.setWindowIcon(QIcon(str(ico_path)))

    # Brief luxury splash screen with circular emblem
    splash_pix = make_circular_logo(220)
    splash = QSplashScreen(splash_pix, Qt.WindowType.WindowStaysOnTopHint)
    splash.show()
    app.processEvents()

    settings = SettingsManager()
    db = LibraryDatabase()
    window = MainWindow(db, settings)
    if ico_path.is_file():
        window.setWindowIcon(QIcon(str(ico_path)))

    # If launched with file path arguments ("Open With" / drag onto exe)
    cli_files = [Path(a) for a in args[1:] if Path(a).is_file()]
    for fp in cli_files:
        bid = import_single_file(db, fp)
        if bid is not None:
            window.refresh_all()
            window.open_book_in_tab(bid)

    window.show()
    QTimer.singleShot(350, splash.close)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(run_app())
