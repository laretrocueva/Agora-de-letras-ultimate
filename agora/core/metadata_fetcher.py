"""Automatic HD Metadata & Cover Downloader (Google Books + OpenLibrary APIs)."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any


USER_AGENT = "AgoraDeLetrasUltimate/2.0 (Design by Plodi)"


@dataclass
class OnlineMetadataCandidate:
    source: str
    title: str
    author: str
    publisher: str = ""
    description: str = ""
    language: str = ""
    tags: list[str] = field(default_factory=list)
    cover_url: str = ""
    isbn: str = ""


def _http_get_json(url: str, timeout: int = 12) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def download_image_bytes(url: str, timeout: int = 15) -> bytes:
    if not url:
        return b""
    clean_url = url.replace("http://", "https://")
    req = urllib.request.Request(clean_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def search_online_metadata(
    title: str = "",
    author: str = "",
    isbn: str = "",
    max_results: int = 8,
) -> list[OnlineMetadataCandidate]:
    """Search Google Books & OpenLibrary for HD covers and rich book metadata."""
    results: list[OnlineMetadataCandidate] = []
    clean_isbn = "".join(c for c in isbn if c.isalnum())

    # 1. Google Books API (no key required for standard volume queries)
    try:
        if clean_isbn:
            q = f"isbn:{clean_isbn}"
        else:
            parts = []
            if title.strip():
                parts.append(f"intitle:{title.strip()}")
            if author.strip() and author.strip().lower() != "autor desconocido":
                parts.append(f"inauthor:{author.strip()}")
            q = "+".join(parts) or title.strip()
        if q:
            url = (
                "https://www.googleapis.com/books/v1/volumes?q="
                + urllib.parse.quote(q)
                + f"&maxResults={max_results}"
            )
            data = _http_get_json(url)
            for item in data.get("items", []):
                info = item.get("volumeInfo", {})
                imgs = info.get("imageLinks", {})
                cover_url = (
                    imgs.get("extraLarge")
                    or imgs.get("large")
                    or imgs.get("medium")
                    or imgs.get("thumbnail")
                    or ""
                )
                if cover_url and "zoom=1" in cover_url:
                    cover_url = cover_url.replace("zoom=1", "zoom=2")
                ids = info.get("industryIdentifiers", [])
                found_isbn = next(
                    (x.get("identifier", "") for x in ids if "ISBN" in x.get("type", "")),
                    "",
                )
                results.append(
                    OnlineMetadataCandidate(
                        source="Google Books",
                        title=str(info.get("title", "")).strip(),
                        author=", ".join(info.get("authors", []) or []),
                        publisher=str(info.get("publisher", "")).strip(),
                        description=str(info.get("description", "")).strip(),
                        language=str(info.get("language", "")).strip(),
                        tags=list(info.get("categories", []) or []),
                        cover_url=cover_url,
                        isbn=found_isbn,
                    )
                )
    except Exception:
        pass

    # 2. OpenLibrary Search API
    try:
        params: dict[str, str] = {"limit": str(max_results)}
        if clean_isbn:
            params["isbn"] = clean_isbn
        else:
            if title.strip():
                params["title"] = title.strip()
            if author.strip() and author.strip().lower() != "autor desconocido":
                params["author"] = author.strip()
        if len(params) > 1:
            url = "https://openlibrary.org/search.json?" + urllib.parse.urlencode(params)
            data = _http_get_json(url)
            for doc in data.get("docs", [])[:max_results]:
                cover_i = doc.get("cover_i")
                cover_url = f"https://covers.openlibrary.org/b/id/{cover_i}-L.jpg" if cover_i else ""
                isbns = doc.get("isbn") or []
                results.append(
                    OnlineMetadataCandidate(
                        source="OpenLibrary",
                        title=str(doc.get("title", "")).strip(),
                        author=", ".join((doc.get("author_name") or [])[:3]),
                        publisher=", ".join((doc.get("publisher") or [])[:1]),
                        description="",
                        language=", ".join((doc.get("language") or [])[:1]),
                        tags=[str(s) for s in (doc.get("subject") or [])[:6]],
                        cover_url=cover_url,
                        isbn=str(isbns[0]) if isbns else "",
                    )
                )
    except Exception:
        pass

    return [r for r in results if r.title]
