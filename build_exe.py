"""Generate official Windows .ico and build standalone .exe / Desktop shortcut for Ágora de Letras Ultimate."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from agora.main import ensure_windows_ico
from agora.version import PROJECT_ROOT


def create_windows_shortcut(target_exe: Path, arguments: str = "", working_dir: Path | None = None) -> Path:
    """Create a Windows Desktop shortcut with the official Ágora de Letras icon."""
    ico = ensure_windows_ico()
    desktop = Path.home() / "Desktop"
    lnk = desktop / "Ágora de Letras Ultimate.lnk"
    wd = str(working_dir or PROJECT_ROOT)
    ps = (
        f'$ws = New-Object -ComObject WScript.Shell; '
        f'$s = $ws.CreateShortcut("{lnk}"); '
        f'$s.TargetPath = "{target_exe}"; '
        f'$s.Arguments = "{arguments}"; '
        f'$s.WorkingDirectory = "{wd}"; '
        f'$s.IconLocation = "{ico}"; '
        f'$s.Description = "Ágora de Letras Ultimate · Design by Plodi"; '
        f'$s.Save()'
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
    return lnk


def build_standalone_exe() -> Path:
    """Package Ágora de Letras Ultimate as a standalone Windows .exe via PyInstaller."""
    ico = ensure_windows_ico()
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name", "AgoraDeLetrasUltimate",
        f"--icon={ico}",
        f"--add-data={PROJECT_ROOT / 'assets'};assets",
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
    print("Ejecutando:", " ".join(cmd))
    subprocess.run(cmd, cwd=str(PROJECT_ROOT), check=True)
    exe_path = PROJECT_ROOT / "dist" / "AgoraDeLetrasUltimate" / "AgoraDeLetrasUltimate.exe"
    print(f"\n¡Compilado! Ejecutable en: {exe_path}")
    return exe_path


if __name__ == "__main__":
    ico = ensure_windows_ico()
    print(f"Icono generado: {ico}")
    if "--exe" in sys.argv:
        exe_path = build_standalone_exe()
        if "--shortcut" in sys.argv and exe_path.is_file():
            lnk = create_windows_shortcut(exe_path, "", exe_path.parent)
            print(f"Acceso directo creado en: {lnk}")
    elif "--shortcut" in sys.argv:
        exe_path = PROJECT_ROOT / "dist" / "AgoraDeLetrasUltimate" / "AgoraDeLetrasUltimate.exe"
        if exe_path.is_file():
            lnk = create_windows_shortcut(exe_path, "", exe_path.parent)
        else:
            pyw = PROJECT_ROOT / ".venv" / "Scripts" / "pythonw.exe"
            lnk = create_windows_shortcut(pyw, f'"{PROJECT_ROOT / "run_agora.py"}"', PROJECT_ROOT)
        print(f"Acceso directo creado en: {lnk}")
