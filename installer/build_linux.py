"""Build native Linux .deb installer (Ubuntu/Debian/Mint) and universal .tar.gz bundle (Fedora/Arch/any distro)."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
from agora.version import APP_VERSION, ASSETS_DIR  # noqa: E402


DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=Ágora de Letras Ultimate
Comment=Biblioteca Universal · Libros, Cómics y Documentos (Design by Plodi)
Exec=/usr/bin/agora-de-letras-ultimate %F
Icon=agora-de-letras-ultimate
Terminal=false
Categories=Office;Viewer;Literature;
MimeType=application/epub+zip;application/pdf;application/x-cbr;application/x-cbz;application/x-cb7;application/x-mobipocket-ebook;text/markdown;
StartupWMClass=AgoraDeLetrasUltimate
"""

INSTALL_SH = """#!/usr/bin/env bash
set -e
APP_DIR="$(cd "$(dirname "$0")" && pwd)"
ICON_DST="$HOME/.local/share/icons/hicolor/256x256/apps/agora-de-letras-ultimate.png"
DESKTOP_DST="$HOME/.local/share/applications/agora-de-letras-ultimate.desktop"

mkdir -p "$(dirname "$ICON_DST")" "$(dirname "$DESKTOP_DST")"
cp "$APP_DIR/agora_icon_256.png" "$ICON_DST"

cat > "$DESKTOP_DST" <<EOF
[Desktop Entry]
Type=Application
Name=Ágora de Letras Ultimate
Comment=Biblioteca Universal · Libros, Cómics y Documentos (Design by Plodi)
Exec="$APP_DIR/AgoraDeLetrasUltimate" %F
Icon=$ICON_DST
Terminal=false
Categories=Office;Viewer;Literature;
StartupWMClass=AgoraDeLetrasUltimate
EOF

chmod +x "$APP_DIR/AgoraDeLetrasUltimate" "$DESKTOP_DST"
echo "Acceso directo instalado en tu menú de aplicaciones: $DESKTOP_DST"
echo "También puedes abrirla directamente con: $APP_DIR/AgoraDeLetrasUltimate"
"""


def _make_circular_icon_256(out_path: Path) -> None:
    src = ASSETS_DIR / "agora_logo.png"
    if not src.is_file():
        src = ASSETS_DIR / "agora_logo.jpg"
    im = Image.open(src).convert("RGBA")
    s = min(im.width, im.height)
    im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
    im = im.resize((256, 256), Image.Resampling.LANCZOS)
    mask = Image.new("L", (256, 256), 0)
    ImageDraw.Draw(mask).ellipse((4, 4, 252, 252), fill=255)
    im.putalpha(mask)
    im.save(out_path, format="PNG")


def build_linux_packages() -> tuple[Path, Path]:
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name", "AgoraDeLetrasUltimate",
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

    dist_dir = PROJECT_ROOT / "dist" / "AgoraDeLetrasUltimate"
    if not dist_dir.is_dir():
        raise FileNotFoundError(f"Expected PyInstaller dist directory at {dist_dir}")

    releases_dir = PROJECT_ROOT / "releases"
    releases_dir.mkdir(exist_ok=True)

    # 1. Universal Portable .tar.gz
    tar_path = releases_dir / f"AgoraDeLetrasUltimate-v{APP_VERSION}-Linux-x86_64.tar.gz"
    with tempfile.TemporaryDirectory(prefix="agora_linux_tar_") as tmp:
        stage = Path(tmp) / f"AgoraDeLetrasUltimate-v{APP_VERSION}"
        shutil.copytree(dist_dir, stage, symlinks=True)
        _make_circular_icon_256(stage / "agora_icon_256.png")
        sh_path = stage / "install_desktop_entry.sh"
        sh_path.write_text(INSTALL_SH, encoding="utf-8", newline="\n")
        os.chmod(sh_path, os.stat(sh_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        with tarfile.open(tar_path, "w:gz") as tf:
            tf.add(stage, arcname=stage.name)

    # 2. Debian / Ubuntu / Mint .deb package
    deb_path = releases_dir / f"AgoraDeLetrasUltimate-v{APP_VERSION}-Linux-x86_64.deb"
    with tempfile.TemporaryDirectory(prefix="agora_deb_") as tmp:
        pkg = Path(tmp) / "pkg"
        (pkg / "DEBIAN").mkdir(parents=True)
        opt_dst = pkg / "opt" / "agora-de-letras-ultimate"
        shutil.copytree(dist_dir, opt_dst, symlinks=True)

        bin_dir = pkg / "usr" / "bin"
        bin_dir.mkdir(parents=True)
        launcher = bin_dir / "agora-de-letras-ultimate"
        launcher.write_text(
            "#!/usr/bin/env bash\nexec /opt/agora-de-letras-ultimate/AgoraDeLetrasUltimate \"$@\"\n",
            encoding="utf-8",
            newline="\n",
        )
        os.chmod(launcher, 0o755)

        apps_dir = pkg / "usr" / "share" / "applications"
        apps_dir.mkdir(parents=True)
        (apps_dir / "agora-de-letras-ultimate.desktop").write_text(DESKTOP_ENTRY, encoding="utf-8", newline="\n")

        icon_dir = pkg / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps"
        icon_dir.mkdir(parents=True)
        _make_circular_icon_256(icon_dir / "agora-de-letras-ultimate.png")

        control = (
            f"Package: agora-de-letras-ultimate\n"
            f"Version: {APP_VERSION}\n"
            f"Section: utils\n"
            f"Priority: optional\n"
            f"Architecture: amd64\n"
            f"Depends: libegl1, libgl1, libva2, libva-drm2, libpulse0, libxcb-cursor0, libxkbcommon0, libnss3\n"
            f"Maintainer: Design by Plodi <todosconlaesa@gmail.com>\n"
            f"Description: Ágora de Letras Ultimate - Biblioteca Universal de Libros, Cómics y Documentos\n"
            f" Lector profesional multiformato estilo Calibre (EPUB, MOBI, AZW3, FB2,\n"
            f" CBR, CBZ, CB7, PDF, DOCX, ODT, XLSX, PPTX, MD, TXT) con vista dividida,\n"
            f" modo Libro Abierto, IA sin spoilers, TTS/ambiente offline y servidor Wi-Fi/OPDS.\n"
        )
        (pkg / "DEBIAN" / "control").write_text(control, encoding="utf-8", newline="\n")
        subprocess.run(["dpkg-deb", "--build", "--root-owner-group", str(pkg), str(deb_path)], check=True)

    print(f"Linux .deb created: {deb_path} ({deb_path.stat().st_size / (1024 * 1024):.1f} MB)")
    print(f"Linux .tar.gz created: {tar_path} ({tar_path.stat().st_size / (1024 * 1024):.1f} MB)")
    return deb_path, tar_path


if __name__ == "__main__":
    build_linux_packages()
