"""Robust archive utilities for CBR (RAR), CBZ (ZIP), CB7 (7z), and CBT (TAR).

Automatically inspects magic bytes (handling mislabeled .cbr/.cbz files!) and
supports Windows built-in bsdtar (tar.exe), WinRAR/UnRAR, 7-Zip, rarfile, py7zr,
zipfile, and tarfile seamlessly.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

from ..version import IMAGE_FORMATS


def natural_sort_key(text: str) -> list[object]:
    """Sort 'page2.jpg' before 'page10.jpg'."""
    parts = re.split(r"(\d+)", text.lower())
    return [int(p) if p.isdigit() else p for p in parts]


def is_image_name(name: str) -> bool:
    low = name.replace("\\", "/").lower()
    base = low.rsplit("/", 1)[-1]
    if base.startswith(".") or "__macosx" in low:
        return False
    ext = base.rsplit(".", 1)[-1] if "." in base else ""
    return ext in IMAGE_FORMATS


def detect_archive_kind(path: Path) -> str:
    """Detect real archive type via magic bytes, falling back to extension."""
    try:
        with open(path, "rb") as f:
            head = f.read(16)
    except OSError:
        head = b""

    if head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06"):
        return "zip"
    if head.startswith(b"Rar!\x1a\x07\x00") or head.startswith(b"Rar!\x1a\x07\x01\x00"):
        return "rar"
    if head.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "7z"

    ext = path.suffix.lower().lstrip(".")
    if ext in ("cbz", "zip"):
        return "zip"
    if ext in ("cbr", "rar"):
        return "rar"
    if ext in ("cb7", "7z"):
        return "7z"
    if ext in ("cbt", "tar"):
        return "tar"
    return "zip"


def _find_rar_extractor(preferred_tool: str = "") -> tuple[str, str]:
    """Return (kind, executable_path) where kind in {'unrar', '7z', 'bsdtar'}."""
    candidates: list[tuple[str, str | None]] = []
    if preferred_tool and Path(preferred_tool).is_file():
        low = preferred_tool.lower()
        if "unrar" in low or "winrar" in low:
            candidates.append(("unrar", preferred_tool))
        elif "7z" in low:
            candidates.append(("7z", preferred_tool))
        elif "tar" in low:
            candidates.append(("bsdtar", preferred_tool))

    candidates.extend([
        ("unrar", shutil.which("unrar")),
        ("7z", shutil.which("7z")),
        ("bsdtar", shutil.which("bsdtar")),
        ("unrar", r"C:\Program Files\WinRAR\UnRAR.exe"),
        ("unrar", r"C:\Program Files (x86)\WinRAR\UnRAR.exe"),
        ("unrar", "/opt/homebrew/bin/unrar"),
        ("unrar", "/usr/local/bin/unrar"),
        ("7z", r"C:\Program Files\7-Zip\7z.exe"),
        ("7z", r"C:\Program Files (x86)\7-Zip\7z.exe"),
        ("7z", "/opt/homebrew/bin/7z"),
        ("bsdtar", r"C:\Windows\System32\tar.exe"),
        ("bsdtar", "/usr/bin/tar"),
    ])

    for kind, exe in candidates:
        if exe and Path(exe).is_file():
            return kind, exe
    return "", ""


class ComicArchive:
    """Unified random-access image archive reader for CBR/CBZ/CB7/CBT/folders."""

    def __init__(self, path: Path, preferred_tool: str = ""):
        self.path = Path(path)
        self.preferred_tool = preferred_tool
        self.kind: str = ""
        self.entries: list[str] = []
        self._zip: zipfile.ZipFile | None = None
        self._tar: tarfile.TarFile | None = None
        self._temp_dir: tempfile.TemporaryDirectory[str] | None = None
        self._extracted_map: dict[str, Path] = {}

    def open(self) -> None:
        if self.path.is_dir():
            self.kind = "dir"
            files = [p for p in self.path.rglob("*") if p.is_file() and is_image_name(p.name)]
            files.sort(key=lambda p: natural_sort_key(str(p.relative_to(self.path))))
            self.entries = [str(p.relative_to(self.path)) for p in files]
            self._extracted_map = {str(p.relative_to(self.path)): p for p in files}
            return

        self.kind = detect_archive_kind(self.path)

        if self.kind == "zip":
            self._zip = zipfile.ZipFile(self.path, "r")
            names = [n for n in self._zip.namelist() if not n.endswith("/") and is_image_name(n)]
            names.sort(key=natural_sort_key)
            self.entries = names
            return

        if self.kind == "tar":
            self._tar = tarfile.open(self.path, "r:*")
            names = [
                m.name for m in self._tar.getmembers()
                if m.isfile() and is_image_name(m.name)
            ]
            names.sort(key=natural_sort_key)
            self.entries = names
            return

        if self.kind == "7z":
            self._extract_7z()
            return

        if self.kind == "rar":
            self._extract_rar()
            return

    def _extract_7z(self) -> None:
        import py7zr

        self._temp_dir = tempfile.TemporaryDirectory(prefix="agora_cb7_")
        tmp = Path(self._temp_dir.name)
        with py7zr.SevenZipFile(self.path, mode="r") as archive:
            archive.extractall(path=tmp)
        self._index_extracted_dir(tmp)

    def _extract_rar(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory(prefix="agora_cbr_")
        tmp = Path(self._temp_dir.name)
        kind, exe = _find_rar_extractor(self.preferred_tool)

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        extracted_ok = False

        if kind == "unrar":
            res = subprocess.run(
                [exe, "x", "-y", "-idq", str(self.path), str(tmp) + os.sep],
                capture_output=True,
                creationflags=creationflags,
            )
            extracted_ok = res.returncode == 0
        elif kind == "7z":
            res = subprocess.run(
                [exe, "x", "-y", f"-o{tmp}", str(self.path)],
                capture_output=True,
                creationflags=creationflags,
            )
            extracted_ok = res.returncode == 0
        elif kind == "bsdtar":
            res = subprocess.run(
                [exe, "-xf", str(self.path), "-C", str(tmp)],
                capture_output=True,
                creationflags=creationflags,
            )
            extracted_ok = res.returncode == 0

        if not extracted_ok:
            # Final fallback: rarfile library
            try:
                import rarfile
                if kind == "unrar":
                    rarfile.UNRAR_TOOL = exe
                elif kind == "7z":
                    rarfile.SEVENZIP_TOOL = exe
                elif kind == "bsdtar":
                    rarfile.BSDTAR_TOOL = exe
                with rarfile.RarFile(self.path) as rf:
                    rf.extractall(path=tmp)
                extracted_ok = True
            except Exception as exc:
                raise RuntimeError(
                    f"No se pudo abrir el cómic CBR '{self.path.name}'. "
                    "Instala WinRAR o 7-Zip (o configura su ruta en Ajustes → Biblioteca).\n"
                    f"Detalle: {exc}"
                ) from exc

        self._index_extracted_dir(tmp)

    def _index_extracted_dir(self, tmp: Path) -> None:
        files = [p for p in tmp.rglob("*") if p.is_file() and is_image_name(p.name)]
        files.sort(key=lambda p: natural_sort_key(str(p.relative_to(tmp))))
        self.entries = [str(p.relative_to(tmp)) for p in files]
        self._extracted_map = {str(p.relative_to(tmp)): p for p in files}

    def read_entry(self, index: int) -> bytes:
        if index < 0 or index >= len(self.entries):
            return b""
        name = self.entries[index]
        if self._zip is not None:
            return self._zip.read(name)
        if self._tar is not None:
            member = self._tar.getmember(name)
            f = self._tar.extractfile(member)
            return f.read() if f else b""
        if name in self._extracted_map:
            return self._extracted_map[name].read_bytes()
        return b""

    def close(self) -> None:
        if self._zip is not None:
            try:
                self._zip.close()
            except Exception:
                pass
            self._zip = None
        if self._tar is not None:
            try:
                self._tar.close()
            except Exception:
                pass
            self._tar = None
        if self._temp_dir is not None:
            try:
                self._temp_dir.cleanup()
            except Exception:
                pass
            self._temp_dir = None
        self._extracted_map.clear()
