"""GitHub Releases auto-update checker for Ágora de Letras Ultimate."""

from __future__ import annotations

import json
import sys
import urllib.request
from dataclasses import dataclass

from ..version import APP_VERSION, GITHUB_REPO


@dataclass
class UpdateInfo:
    has_update: bool
    current_version: str
    latest_version: str
    release_url: str
    download_url: str
    notes: str


def _parse_ver(v: str) -> tuple[int, ...]:
    clean = v.strip().lstrip("vV").split("-", 1)[0]
    parts = []
    for p in clean.split("."):
        try:
            parts.append(int(p))
        except ValueError:
            parts.append(0)
    return tuple(parts or [0])


def check_github_updates(timeout: int = 8) -> UpdateInfo | None:
    """Query GitHub Releases API for newer versions of Ágora de Letras Ultimate."""
    url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    try:
        req = urllib.request.Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"AgoraDeLetrasUltimate/{APP_VERSION}",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        tag = str(data.get("tag_name", "")).strip()
        if not tag:
            return None
        latest_clean = tag.lstrip("vV")
        has_upd = _parse_ver(latest_clean) > _parse_ver(APP_VERSION)
        dl_url = str(data.get("html_url", ""))
        preferred_exts = (
            (".exe",)
            if sys.platform == "win32"
            else ((".dmg",) if sys.platform == "darwin" else (".deb", ".tar.gz", ".appimage"))
        )
        for asset in data.get("assets", []):
            name = str(asset.get("name", "")).lower()
            if any(name.endswith(ext) for ext in preferred_exts):
                dl_url = str(asset.get("browser_download_url", dl_url))
                break
        return UpdateInfo(
            has_update=has_upd,
            current_version=APP_VERSION,
            latest_version=latest_clean,
            release_url=str(data.get("html_url", "")),
            download_url=dl_url,
            notes=str(data.get("body", ""))[:1200],
        )
    except Exception:
        return None
