"""Build native macOS .app bundle and drag-to-Applications .dmg installer."""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
from agora.version import APP_VERSION, ASSETS_DIR  # noqa: E402


def build_icns() -> Path:
    """Create a crisp circular macOS .icns icon using Pillow + iconutil."""
    icns_out = ASSETS_DIR / "agora_logo.icns"
    src = ASSETS_DIR / "agora_logo.png"
    if not src.is_file():
        src = ASSETS_DIR / "agora_logo.jpg"

    with tempfile.TemporaryDirectory(prefix="agora_icns_") as tmp:
        iconset = Path(tmp) / "agora.iconset"
        iconset.mkdir()

        im = Image.open(src).convert("RGBA")
        s = min(im.width, im.height)
        im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
        base = im.resize((1024, 1024), Image.Resampling.LANCZOS)
        mask = Image.new("L", (1024, 1024), 0)
        ImageDraw.Draw(mask).ellipse((12, 12, 1012, 1012), fill=255)
        base.putalpha(mask)

        sizes = [
            (16, "icon_16x16.png"),
            (32, "icon_16x16@2x.png"),
            (32, "icon_32x32.png"),
            (64, "icon_32x32@2x.png"),
            (128, "icon_128x128.png"),
            (256, "icon_128x128@2x.png"),
            (256, "icon_256x256.png"),
            (512, "icon_256x256@2x.png"),
            (512, "icon_512x512.png"),
            (1024, "icon_512x512@2x.png"),
        ]
        for px, fname in sizes:
            base.resize((px, px), Image.Resampling.LANCZOS).save(iconset / fname, format="PNG")

        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(icns_out)], check=True)
    return icns_out


def build_macos_dmg() -> Path:
    icns = build_icns()
    app_display = "Ágora de Letras Ultimate"

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name", app_display,
        f"--icon={icns}",
        "--osx-bundle-identifier", "com.plodi.agoradeletras.ultimate",
        f"--add-data={ASSETS_DIR}:assets",
        "--hidden-import=PySide6.QtWebEngineWidgets",
        "--hidden-import=PySide6.QtWebEngineCore",
        "--hidden-import=PySide6.QtSvg",
        "--hidden-import=PySide6.QtMultimedia",
        "--hidden-import=qrcode",
        "--hidden-import=edge_tts",
        "--hidden-import=aiohttp",
        "--hidden-import=pymupdf",
        "--hidden-import=ebooklib.epub",
        "--hidden-import=docx",
        "--hidden-import=odf.opendocument",
        "--hidden-import=striprtf.striprtf",
        "--hidden-import=openpyxl",
        "--hidden-import=pptx",
        "--hidden-import=markdown",
        "--hidden-import=pygments.lexers",
        "--hidden-import=pygments.formatters.html",
        "--hidden-import=mobi",
        "--hidden-import=py7zr",
        "--hidden-import=rarfile",
        "--hidden-import=lxml.etree",
        "--hidden-import=lxml._elementpath",
        str(PROJECT_ROOT / "run_agora.py"),
    ]
    subprocess.run(cmd, cwd=str(PROJECT_ROOT), check=True)

    app_bundle = PROJECT_ROOT / "dist" / f"{app_display}.app"
    if not app_bundle.is_dir():
        raise FileNotFoundError(f"Expected macOS app bundle at {app_bundle}")

    arch_label = "AppleSilicon" if platform.machine().lower() in ("arm64", "aarch64") else "Intel"
    releases_dir = PROJECT_ROOT / "releases"
    releases_dir.mkdir(exist_ok=True)
    dmg_path = releases_dir / f"AgoraDeLetrasUltimate-v{APP_VERSION}-macOS-{arch_label}.dmg"
    if dmg_path.exists():
        dmg_path.unlink()

    with tempfile.TemporaryDirectory(prefix="agora_dmg_") as stage:
        stage_dir = Path(stage)
        shutil.copytree(app_bundle, stage_dir / app_bundle.name, symlinks=True)
        (stage_dir / "Applications").symlink_to("/Applications")
        subprocess.run(
            [
                "hdiutil", "create",
                "-volname", app_display,
                "-srcfolder", str(stage_dir),
                "-ov",
                "-format", "UDZO",
                str(dmg_path),
            ],
            check=True,
        )

    print(f"macOS DMG created: {dmg_path} ({dmg_path.stat().st_size / (1024 * 1024):.1f} MB)")
    return dmg_path


if __name__ == "__main__":
    build_macos_dmg()
