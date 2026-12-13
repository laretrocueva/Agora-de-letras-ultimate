"""USB e-Reader Transfer (Kindle, Kobo, PocketBook, Boox) and WebDAV / KOReader Sync."""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import shutil
import string
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..engines.factory import convert_document_calibre
from .database import LibraryDatabase
from .sync_backup import export_agora_backup_json, import_agora_backup_json


@dataclass
class EReaderDevice:
    drive_letter: str
    device_type: str      # Kindle | Kobo | PocketBook / Boox | USB Drive
    target_dir: Path
    free_mb: int


def _classify_ereader_mount(label: str, root: Path) -> EReaderDevice | None:
    try:
        usage = shutil.disk_usage(root)
        free_mb = int(usage.free // (1024 * 1024))
        if (root / "documents").is_dir() and ((root / "system").is_dir() or (root / "audible").is_dir()):
            return EReaderDevice(label, "Kindle", root / "documents", free_mb)
        if (root / ".kobo").is_dir():
            target = root / "Books"
            target.mkdir(exist_ok=True)
            return EReaderDevice(label, "Kobo", target, free_mb)
        if (root / "Books").is_dir():
            return EReaderDevice(label, "E-Reader (Boox / PocketBook)", root / "Books", free_mb)
        if (root / "documents").is_dir():
            return EReaderDevice(label, "E-Reader USB", root / "documents", free_mb)
        return EReaderDevice(label, "Unidad USB Extraíble", root, free_mb)
    except OSError:
        return None


def detect_ereader_drives() -> list[EReaderDevice]:
    """Detect connected Kindle, Kobo, PocketBook, or Boox e-readers on Windows, macOS, and Linux."""
    devices: list[EReaderDevice] = []

    if sys.platform == "win32":
        GetDriveTypeW = ctypes.windll.kernel32.GetDriveTypeW
        DRIVE_REMOVABLE = 2
        for letter in string.ascii_uppercase:
            root = Path(f"{letter}:\\")
            if letter in ("A", "B", "C") or not root.exists():
                continue
            try:
                if GetDriveTypeW(str(root)) != DRIVE_REMOVABLE:
                    continue
                dev = _classify_ereader_mount(letter, root)
                if dev:
                    devices.append(dev)
            except OSError:
                continue
        return devices

    if sys.platform == "darwin":
        vols = Path("/Volumes")
        if vols.is_dir():
            for child in vols.iterdir():
                if not child.is_dir() or child.is_symlink() or child.name.startswith("."):
                    continue
                if child.name.lower() in ("macintosh hd", "macintosh hd - data", "recovery"):
                    continue
                dev = _classify_ereader_mount(child.name, child)
                if dev:
                    devices.append(dev)
        return devices

    # Linux (/media/$USER, /run/media/$USER, /mnt)
    user = os.environ.get("USER", "")
    roots = [Path("/media") / user, Path("/run/media") / user, Path("/mnt")]
    seen: set[Path] = set()
    for base in roots:
        if not base.is_dir():
            continue
        for child in base.iterdir():
            if child.is_dir() and child not in seen and not child.name.startswith("."):
                seen.add(child)
                dev = _classify_ereader_mount(child.name, child)
                if dev:
                    devices.append(dev)
    return devices


def send_book_to_ereader(
    book: dict[str, Any],
    device: EReaderDevice,
    *,
    calibre_convert_path: str = "",
    auto_convert_kindle: bool = True,
) -> tuple[bool, str]:
    """Copy a book to a connected USB e-Reader, auto-converting EPUB->AZW3 for Kindle if configured."""
    src = Path(book["file_path"])
    if not src.is_file():
        return False, f"Archivo origen no encontrado: {src}"

    ext = src.suffix.lower().lstrip(".")
    device.target_dir.mkdir(parents=True, exist_ok=True)

    # Optional auto-conversion for older Kindles when Calibre is available
    if (
        device.device_type == "Kindle"
        and auto_convert_kindle
        and ext in ("epub", "fb2", "docx")
        and calibre_convert_path
        and Path(calibre_convert_path).is_file()
    ):
        dest = device.target_dir / f"{src.stem}.azw3"
        ok, msg = convert_document_calibre(src, dest, calibre_convert_path)
        if ok:
            return True, f"Convertido y enviado a {device.device_type}: {dest.name}"

    dest = device.target_dir / src.name
    try:
        shutil.copy2(src, dest)
        return True, f"Enviado a {device.device_type} ({device.drive_letter}:): {dest.name}"
    except Exception as exc:
        return False, str(exc)


# ----------------------------------------------------------------------
# WebDAV & KOReader Sync (compatible with Ágora Android / Kobo / KOReader)
# ----------------------------------------------------------------------
def _basic_auth_header(user: str, password: str) -> str:
    token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


def webdav_upload_backup(
    db: LibraryDatabase,
    webdav_url: str,
    user: str,
    password: str,
) -> tuple[bool, str]:
    """Upload Ágora de Letras v3 JSON backup to a WebDAV server (Nextcloud, Koofr, Synology, etc.)."""
    url = webdav_url.strip().rstrip("/")
    if not url:
        return False, "Configura primero la URL de WebDAV."
    target_url = url if url.lower().endswith(".json") else f"{url}/AgoraDeLetras_Sync_v3.json"

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        tmp = Path(tf.name)
    try:
        export_agora_backup_json(db, tmp)
        raw = tmp.read_bytes()
        req = urllib.request.Request(
            target_url,
            data=raw,
            method="PUT",
            headers={
                "Authorization": _basic_auth_header(user, password),
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            if resp.status in (200, 201, 204):
                return True, f"Copia subida correctamente a WebDAV ({len(raw) // 1024} KB)."
            return False, f"Respuesta HTTP {resp.status}"
    except Exception as exc:
        return False, f"Error WebDAV: {exc}"
    finally:
        tmp.unlink(missing_ok=True)


def webdav_download_backup(
    db: LibraryDatabase,
    webdav_url: str,
    user: str,
    password: str,
) -> tuple[bool, str]:
    """Download and merge Ágora de Letras v3 JSON backup from WebDAV."""
    url = webdav_url.strip().rstrip("/")
    if not url:
        return False, "Configura primero la URL de WebDAV."
    target_url = url if url.lower().endswith(".json") else f"{url}/AgoraDeLetras_Sync_v3.json"

    try:
        req = urllib.request.Request(
            target_url,
            method="GET",
            headers={"Authorization": _basic_auth_header(user, password)},
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read()
        with tempfile.NamedTemporaryFile("wb", suffix=".json", delete=False) as tf:
            tf.write(raw)
            tmp = Path(tf.name)
        res = import_agora_backup_json(db, tmp)
        tmp.unlink(missing_ok=True)
        return True, (
            f"Sincronizado desde WebDAV: {res['matched_books']} libros vinculados, "
            f"{res['highlights']} citas y {res['bookmarks']} marcadores."
        )
    except Exception as exc:
        return False, f"Error descargando WebDAV: {exc}"


def koreader_book_md5(file_path: Path) -> str:
    """Compute KOReader partial MD5 digest for progress sync compatibility."""
    h = hashlib.md5()
    with open(file_path, "rb") as f:
        for i in range(-1, 11):
            offset = 0 if i < 0 else (1024 << (2 * i))
            f.seek(offset)
            chunk = f.read(1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def koreader_sync_progress(
    book: dict[str, Any],
    *,
    server_url: str,
    username: str,
    password: str,
    push: bool = True,
) -> tuple[bool, str, float | None]:
    """Push or pull reading progress percentage via KOReader Sync Server."""
    base = server_url.strip().rstrip("/") or "https://sync.koreader.rocks"
    if not username or not password:
        return False, "Configura usuario y contraseña de KOReader Sync.", None

    doc_hash = koreader_book_md5(Path(book["file_path"]))
    pass_md5 = hashlib.md5(password.encode("utf-8")).hexdigest()
    headers = {
        "x-auth-user": username,
        "x-auth-key": pass_md5,
        "Content-Type": "application/json",
        "Accept": "application/vnd.koreader.v1+json",
    }

    try:
        if push:
            pct = float(book.get("progress_percent", 0.0)) / 100.0
            body = json.dumps({
                "document": doc_hash,
                "progress": f"chapter:{book.get('current_chapter', 0)}",
                "percentage": max(0.0, min(1.0, pct)),
                "device": "AgoraDeLetrasUltimatePC",
                "device_id": "agora-pc-win",
            }).encode("utf-8")
            req = urllib.request.Request(f"{base}/syncs/progress", data=body, method="PUT", headers=headers)
            with urllib.request.urlopen(req, timeout=15) as resp:
                return True, f"Progreso enviado a KOReader Sync ({pct * 100:.1f}%).", pct * 100.0
        else:
            req = urllib.request.Request(f"{base}/syncs/progress/{doc_hash}", method="GET", headers=headers)
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            remote_pct = float(data.get("percentage", 0.0)) * 100.0
            return True, f"Progreso recibido de KOReader Sync: {remote_pct:.1f}%.", remote_pct
    except Exception as exc:
        return False, f"Error KOReader Sync: {exc}", None
