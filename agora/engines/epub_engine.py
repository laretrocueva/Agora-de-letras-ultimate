"""Reflowable eBook engines for EPUB 2/3, MOBI/AZW/AZW3/KF8/PRC, and FB2/FB2.ZIP."""

from __future__ import annotations

import base64
import html
import mimetypes
import posixpath
import re
import shutil
import tempfile
import urllib.parse
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup, NavigableString

from .base import BaseEngine, ChapterInfo, MetadataResult, SearchHit


def apply_bionic_reading_html(body_html: str) -> str:
    """Enhance readability by subtly bolding the opening characters of each word."""
    soup = BeautifulSoup(body_html, "html.parser")
    word_re = re.compile(r"([A-Za-zÀ-ÖØ-öø-ÿ]{3,})")

    def repl(match: re.Match[str]) -> str:
        word = match.group(1)
        cut = max(2, (len(word) + 1) // 2)
        return f"<b class='bionic'>{html.escape(word[:cut])}</b>{html.escape(word[cut:])}"

    skip_tags = {"script", "style", "code", "pre", "b", "strong", "h1", "h2", "h3"}
    for text_node in list(soup.find_all(string=True)):
        if not isinstance(text_node, NavigableString):
            continue
        if text_node.parent and text_node.parent.name in skip_tags:
            continue
        txt = str(text_node)
        if not txt.strip():
            continue
        transformed = word_re.sub(repl, txt)
        if transformed != txt:
            frag = BeautifulSoup(transformed, "html.parser")
            text_node.replace_with(frag)
    return str(soup)


class EpubEngine(BaseEngine):
    """Full EPUB 2 & 3 reflowable engine with real TOC/anchor resolution and fast local asset extraction."""

    mode = "reflowable"

    def __init__(self, file_path: Path):
        super().__init__(file_path)
        self._chapters: list[tuple[str, str]] = []  # (title, body_html)
        self._toc_entries: list[ChapterInfo] = []
        self._resources: dict[str, tuple[str, bytes]] = {}  # normalized_href -> (mime, bytes)
        self._asset_dir: tempfile.TemporaryDirectory[str] | None = None
        self._asset_urls: dict[str, str] = {}  # normalized_href -> local file URI

    @staticmethod
    def _norm_href(href: str) -> str:
        clean = urllib.parse.unquote(href or "").replace("\\", "/")
        clean = clean.split("#", 1)[0].split("?", 1)[0].strip()
        return posixpath.normpath(clean).lstrip("/").lower() if clean else ""

    def open(self) -> None:
        import ebooklib
        from ebooklib import epub

        book = epub.read_epub(str(self.file_path), options={"ignore_ncx": False})
        self._asset_dir = tempfile.TemporaryDirectory(prefix="agora_epub_assets_")
        asset_root = Path(self._asset_dir.name)

        # Extract metadata
        def first_meta(ns: str, key: str) -> str:
            vals = book.get_metadata(ns, key)
            if vals and vals[0]:
                return str(vals[0][0]).strip()
            return ""

        title = first_meta("DC", "title") or self.file_path.stem
        author = first_meta("DC", "creator") or "Autor desconocido"
        publisher = first_meta("DC", "publisher")
        language = first_meta("DC", "language")
        raw_desc = first_meta("DC", "description")
        desc = BeautifulSoup(raw_desc, "html.parser").get_text("\n", strip=True) if raw_desc else ""
        tags = [str(v[0]).strip() for v in book.get_metadata("DC", "subject") if v and v[0]]

        # Extract images to local temp folder (avoids multi-MB base64 HTML bloat!)
        cover_bytes = b""
        cover_id = ""
        for meta_item in book.get_metadata("OPF", "cover"):
            if len(meta_item) > 1 and isinstance(meta_item[1], dict):
                cover_id = meta_item[1].get("content", "")

        img_counter = 0
        for item in book.get_items():
            name = urllib.parse.unquote(item.get_name()).replace("\\", "/")
            norm_name = self._norm_href(name)
            base_name = norm_name.rsplit("/", 1)[-1]
            media_type = getattr(item, "media_type", "") or mimetypes.guess_type(name)[0] or ""
            content = item.get_content() or b""
            if media_type.startswith("image/") and content:
                self._resources[norm_name] = (media_type, content)
                self._resources[base_name] = (media_type, content)
                img_counter += 1
                ext = Path(base_name).suffix or mimetypes.guess_extension(media_type) or ".img"
                out_file = asset_root / f"res_{img_counter}{ext}"
                try:
                    out_file.write_bytes(content)
                    file_uri = out_file.as_uri()
                    self._asset_urls[norm_name] = file_uri
                    self._asset_urls[base_name] = file_uri
                except Exception:
                    pass

                if not cover_bytes:
                    item_id = (item.get_id() or "").lower()
                    if (
                        (cover_id and item_id == cover_id.lower())
                        or "cover" in norm_name
                        or "portada" in norm_name
                        or item.get_type() == ebooklib.ITEM_COVER
                    ):
                        cover_bytes = content

        if not cover_bytes:
            for _, (_, raw) in self._resources.items():
                if len(raw) > 4096:
                    cover_bytes = raw
                    break

        # Flatten raw TOC entries with exact href, anchor, and nesting level
        raw_toc_entries: list[tuple[str, str, str, int]] = []  # (title, norm_href, anchor, level)
        self._flatten_toc_entries(book.toc, raw_toc_entries, level=0)

        toc_title_by_href: dict[str, str] = {}
        for t_title, t_href, _t_anchor, _t_lvl in raw_toc_entries:
            if t_href:
                toc_title_by_href.setdefault(t_href, t_title)
                toc_title_by_href.setdefault(t_href.rsplit("/", 1)[-1], t_title)

        # Build spine chapters in exact reading order + track href -> chapter index mapping
        self._chapters = []
        href_to_chap: dict[str, int] = {}

        spine_items = []
        for idref, _ in book.spine:
            item = book.get_item_with_id(idref)
            if item is not None:
                spine_items.append(item)
        if not spine_items:
            spine_items = list(book.get_items_of_type(ebooklib.ITEM_DOCUMENT))

        for idx, item in enumerate(spine_items):
            raw_html = item.get_content().decode("utf-8", errors="replace")
            item_path = urllib.parse.unquote(item.get_name()).replace("\\", "/")
            norm_path = self._norm_href(item_path)
            base_path = norm_path.rsplit("/", 1)[-1]
            item_dir = posixpath.dirname(norm_path)

            soup = BeautifulSoup(raw_html, "html.parser")
            for tag in soup.find_all(["script", "link", "meta"]):
                tag.decompose()

            # Point images to fast local file:// URIs (fallback to small data URI if needed)
            for img in soup.find_all(["img", "image"]):
                attr = "src" if img.name == "img" else "xlink:href"
                href = img.get(attr) or img.get("href") or ""
                if not href or href.startswith("data:") or href.startswith("http") or href.startswith("file:"):
                    continue
                target_href = urllib.parse.unquote(href.split("#")[0]).replace("\\", "/")
                resolved = posixpath.normpath(posixpath.join(item_dir, target_href)).lstrip("/").lower()
                target_base = resolved.rsplit("/", 1)[-1]

                uri = self._asset_urls.get(resolved) or self._asset_urls.get(target_base)
                if not uri:
                    res = self._resources.get(resolved) or self._resources.get(target_base)
                    if res:
                        mime, data = res
                        uri = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
                if uri:
                    if img.name == "image":
                        new_img = soup.new_tag("img", src=uri)
                        img.replace_with(new_img)
                    else:
                        img["src"] = uri

            # Remove hardcoded text/background colors from inline styles so dark/sepia themes work cleanly
            for el in soup.find_all(style=True):
                cleaned_style = re.sub(
                    r"(?i)(background(-color)?|color)\s*:[^;]+;?", "", el["style"]
                ).strip()
                if cleaned_style:
                    el["style"] = cleaned_style
                else:
                    del el["style"]

            body = soup.body
            body_html = body.decode_contents() if body else str(soup)

            ch_title = toc_title_by_href.get(norm_path) or toc_title_by_href.get(base_path)
            if not ch_title:
                heading = soup.find(["h1", "h2", "h3", "title"])
                if heading and heading.get_text(strip=True):
                    ch_title = heading.get_text(" ", strip=True)[:80]
            if not ch_title:
                ch_title = f"Sección {idx + 1}"

            if body_html.strip():
                chap_idx = len(self._chapters)
                self._chapters.append((ch_title, body_html))
                href_to_chap[norm_path] = chap_idx
                href_to_chap.setdefault(base_path, chap_idx)

        if not self._chapters:
            self._chapters = [("Contenido", "<p>Este archivo EPUB no contiene texto visible.</p>")]

        # Build clean TOC directly from EPUB's real TOC (resolving exact spine index + #anchor!)
        self._toc_entries = []
        for t_title, t_href, t_anchor, t_lvl in raw_toc_entries:
            base = t_href.rsplit("/", 1)[-1] if t_href else ""
            chap_idx = href_to_chap.get(t_href)
            if chap_idx is None and base:
                chap_idx = href_to_chap.get(base)
            if chap_idx is not None:
                self._toc_entries.append(
                    ChapterInfo(
                        index=chap_idx,
                        title=t_title,
                        page_index=chap_idx,
                        level=t_lvl,
                        anchor=t_anchor,
                    )
                )

        if not self._toc_entries:
            self._toc_entries = [
                ChapterInfo(index=i, title=ch_t, page_index=i, level=0, anchor="")
                for i, (ch_t, _) in enumerate(self._chapters)
            ]

        self.metadata = MetadataResult(
            title=title,
            author=author,
            publisher=publisher,
            description=desc,
            language=language,
            tags=tags,
            page_count=len(self._chapters),
            cover_bytes=cover_bytes,
        )

    def _flatten_toc_entries(self, toc_nodes, out: list[tuple[str, str, str, int]], level: int = 0) -> None:
        for node in toc_nodes or []:
            if isinstance(node, tuple) and len(node) == 2:
                section, children = node
                href = getattr(section, "href", "") or ""
                title = (getattr(section, "title", "") or "").strip()
                if href and title:
                    anchor = urllib.parse.unquote(href.split("#", 1)[1]) if "#" in href else ""
                    out.append((title, self._norm_href(href), anchor, level))
                self._flatten_toc_entries(children, out, level=level + 1)
            else:
                href = getattr(node, "href", "") or ""
                title = (getattr(node, "title", "") or "").strip()
                if href and title:
                    anchor = urllib.parse.unquote(href.split("#", 1)[1]) if "#" in href else ""
                    out.append((title, self._norm_href(href), anchor, level))

    def close(self) -> None:
        if self._asset_dir is not None:
            try:
                self._asset_dir.cleanup()
            except Exception:
                pass
            self._asset_dir = None
        self._asset_urls.clear()

    def get_toc(self) -> list[ChapterInfo]:
        return list(self._toc_entries)

    def get_chapter_title(self, chapter_index: int) -> str:
        if 0 <= chapter_index < len(self._chapters):
            return self._chapters[chapter_index][0]
        return f"Capítulo {chapter_index + 1}"

    def get_chapter_count(self) -> int:
        return len(self._chapters)

    def get_chapter_html(self, chapter_index: int) -> str:
        if 0 <= chapter_index < len(self._chapters):
            return self._chapters[chapter_index][1]
        return ""

    def search(self, query: str, max_hits: int = 100) -> list[SearchHit]:
        hits: list[SearchHit] = []
        q = query.strip().lower()
        if not q:
            return hits
        for idx, (title, raw_html) in enumerate(self._chapters):
            if len(hits) >= max_hits:
                break
            plain = BeautifulSoup(raw_html, "html.parser").get_text(" ", strip=True)
            pos = plain.lower().find(q)
            if pos != -1:
                start = max(0, pos - 55)
                end = min(len(plain), pos + len(q) + 75)
                hits.append(
                    SearchHit(
                        chapter_index=idx,
                        page_index=idx,
                        label=title,
                        snippet=f"…{plain[start:end]}…",
                    )
                )
        return hits


class MobiEngine(BaseEngine):
    """Kindle MOBI / AZW / AZW3 / KF8 / PRC reflowable engine."""

    mode = "reflowable"

    def __init__(self, file_path: Path):
        super().__init__(file_path)
        self._temp_dir: str = ""
        self._inner: EpubEngine | None = None
        self._chapters: list[tuple[str, str]] = []

    def open(self) -> None:
        import mobi

        try:
            tempdir, extracted_path = mobi.extract(str(self.file_path))
            self._temp_dir = tempdir
            ep = Path(extracted_path)
            if ep.suffix.lower() == ".epub" and ep.is_file():
                self._inner = EpubEngine(ep)
                self._inner.open()
                self.metadata = self._inner.metadata
                if not self.metadata.title or self.metadata.title == ep.stem:
                    self.metadata.title = self.file_path.stem
                return

            if ep.is_file():
                raw = ep.read_text(encoding="utf-8", errors="replace")
                soup = BeautifulSoup(raw, "html.parser")
                # Inline local images extracted alongside html
                base_dir = ep.parent
                cover_bytes = b""
                for img in soup.find_all("img"):
                    src = img.get("src", "")
                    cand = (base_dir / src).resolve()
                    if cand.is_file():
                        mime = mimetypes.guess_type(str(cand))[0] or "image/jpeg"
                        data = cand.read_bytes()
                        if not cover_bytes and len(data) > 4096:
                            cover_bytes = data
                        img["src"] = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
                body_html = soup.body.decode_contents() if soup.body else str(soup)
                # Chunk long single-file MOBI HTML into readable chapters (~35KB each)
                self._chapters = self._split_html_chapters(body_html)
                title = (soup.title.get_text(strip=True) if soup.title else "") or self.file_path.stem
                self.metadata = MetadataResult(
                    title=title,
                    author="Autor desconocido",
                    page_count=len(self._chapters),
                    cover_bytes=cover_bytes,
                )
                return
        except Exception:
            pass

        # Fallback via PyMuPDF (handles many DRM-free MOBI files directly)
        import pymupdf as fitz

        doc = fitz.open(str(self.file_path))
        try:
            meta = doc.metadata or {}
            chapters: list[tuple[str, str]] = []
            chunk_size = 12
            for start in range(0, len(doc), chunk_size):
                end = min(len(doc), start + chunk_size)
                parts = []
                for p in range(start, end):
                    parts.append(f"<p>{html.escape(doc[p].get_text('text'))}</p>")
                chapters.append((f"Sección {len(chapters) + 1}", "\n".join(parts)))
            self._chapters = chapters or [("Libro", "<p>Sin contenido legible (¿protegido con DRM?).</p>")]
            cover = doc[0].get_pixmap(matrix=fitz.Matrix(1.1, 1.1)).tobytes("jpeg") if len(doc) else b""
            self.metadata = MetadataResult(
                title=(meta.get("title") or "").strip() or self.file_path.stem,
                author=(meta.get("author") or "").strip() or "Autor desconocido",
                page_count=len(self._chapters),
                cover_bytes=cover,
            )
        finally:
            doc.close()

    def _split_html_chapters(self, body_html: str) -> list[tuple[str, str]]:
        # Split on <h1> or <h2> or pagebreak markers if present
        parts = re.split(r"(?i)(?=<h[12]\b|<mbp:pagebreak)", body_html)
        chapters: list[tuple[str, str]] = []
        buf = ""
        for part in parts:
            if len(buf) + len(part) > 40_000 and buf.strip():
                chapters.append((self._guess_heading(buf, len(chapters) + 1), buf))
                buf = part
            else:
                buf += part
        if buf.strip():
            chapters.append((self._guess_heading(buf, len(chapters) + 1), buf))
        return chapters or [("Contenido", body_html)]

    @staticmethod
    def _guess_heading(chunk: str, idx: int) -> str:
        m = re.search(r"(?is)<h[1-3][^>]*>(.*?)</h[1-3]>", chunk)
        if m:
            txt = BeautifulSoup(m.group(1), "html.parser").get_text(" ", strip=True)
            if txt:
                return txt[:70]
        return f"Capítulo {idx}"

    def close(self) -> None:
        if self._inner is not None:
            self._inner.close()
            self._inner = None
        if self._temp_dir:
            shutil.rmtree(self._temp_dir, ignore_errors=True)
            self._temp_dir = ""

    def get_toc(self) -> list[ChapterInfo]:
        if self._inner is not None:
            return self._inner.get_toc()
        return [ChapterInfo(index=i, title=t, page_index=i) for i, (t, _) in enumerate(self._chapters)]

    def get_chapter_count(self) -> int:
        if self._inner is not None:
            return self._inner.get_chapter_count()
        return len(self._chapters)

    def get_chapter_html(self, chapter_index: int) -> str:
        if self._inner is not None:
            return self._inner.get_chapter_html(chapter_index)
        if 0 <= chapter_index < len(self._chapters):
            return self._chapters[chapter_index][1]
        return ""

    def search(self, query: str, max_hits: int = 100) -> list[SearchHit]:
        if self._inner is not None:
            return self._inner.search(query, max_hits=max_hits)
        hits: list[SearchHit] = []
        q = query.strip().lower()
        if not q:
            return hits
        for idx, (title, ch_html) in enumerate(self._chapters):
            if len(hits) >= max_hits:
                break
            plain = BeautifulSoup(ch_html, "html.parser").get_text(" ", strip=True)
            pos = plain.lower().find(q)
            if pos != -1:
                hits.append(
                    SearchHit(idx, idx, title, f"…{plain[max(0, pos - 50):pos + len(q) + 70]}…")
                )
        return hits


class Fb2Engine(BaseEngine):
    """FictionBook 2 (.fb2 and .fb2.zip) native XML engine with binary covers & images."""

    mode = "reflowable"

    def __init__(self, file_path: Path):
        super().__init__(file_path)
        self._chapters: list[tuple[str, str]] = []

    def open(self) -> None:
        raw_xml: bytes
        if self.file_path.name.lower().endswith(".zip"):
            with zipfile.ZipFile(self.file_path, "r") as zf:
                fb2_names = [n for n in zf.namelist() if n.lower().endswith(".fb2")]
                raw_xml = zf.read(fb2_names[0]) if fb2_names else b""
        else:
            raw_xml = self.file_path.read_bytes()

        root = ET.fromstring(raw_xml)

        def strip_ns(tag: str) -> str:
            return tag.split("}", 1)[-1] if "}" in tag else tag

        # Extract binary images
        binaries: dict[str, tuple[str, str]] = {}
        for el in root.iter():
            if strip_ns(el.tag) == "binary":
                bid = el.attrib.get("id", "")
                ctype = el.attrib.get("content-type", "image/jpeg")
                b64 = "".join((el.text or "").split())
                if bid and b64:
                    binaries[bid] = (ctype, b64)

        title = self.file_path.stem
        authors: list[str] = []
        desc = ""
        cover_bytes = b""
        series_name = ""
        series_idx = 0.0

        for el in root.iter():
            name = strip_ns(el.tag)
            if name == "book-title" and el.text:
                title = el.text.strip()
            elif name == "author":
                parts = [
                    (c.text or "").strip()
                    for c in el
                    if strip_ns(c.tag) in ("first-name", "middle-name", "last-name") and c.text
                ]
                if parts:
                    authors.append(" ".join(parts))
            elif name == "annotation":
                desc = "\n".join("".join(p.itertext()).strip() for p in el if strip_ns(p.tag) == "p")
            elif name == "sequence":
                series_name = el.attrib.get("name", "")
                try:
                    series_idx = float(el.attrib.get("number", "0") or 0)
                except ValueError:
                    series_idx = 0.0
            elif name == "coverpage":
                for img_el in el:
                    if strip_ns(img_el.tag) == "image":
                        for k, v in img_el.attrib.items():
                            if k.endswith("href"):
                                bid = v.lstrip("#")
                                if bid in binaries:
                                    cover_bytes = base64.b64decode(binaries[bid][1])

        # Parse body sections
        chapters: list[tuple[str, str]] = []
        for body in root:
            if strip_ns(body.tag) != "body":
                continue
            sections = [c for c in body if strip_ns(c.tag) == "section"]
            if not sections:
                sections = [body]
            for idx, sec in enumerate(sections):
                sec_title = f"Capítulo {idx + 1}"
                html_parts: list[str] = []
                for child in sec:
                    ctag = strip_ns(child.tag)
                    if ctag == "title":
                        t = " ".join("".join(p.itertext()).strip() for p in child)
                        if t:
                            sec_title = t[:80]
                            html_parts.append(f"<h1>{html.escape(t)}</h1>")
                    elif ctag == "subtitle":
                        html_parts.append(f"<h2>{html.escape(''.join(child.itertext()).strip())}</h2>")
                    elif ctag == "epigraph":
                        html_parts.append(f"<blockquote>{html.escape(''.join(child.itertext()).strip())}</blockquote>")
                    elif ctag == "p":
                        html_parts.append(f"<p>{html.escape(''.join(child.itertext()))}</p>")
                    elif ctag == "empty-line":
                        html_parts.append("<br/>")
                    elif ctag == "image":
                        for k, v in child.attrib.items():
                            if k.endswith("href"):
                                bid = v.lstrip("#")
                                if bid in binaries:
                                    mime, b64 = binaries[bid]
                                    html_parts.append(f"<p><img src='data:{mime};base64,{b64}'/></p>")
                    else:
                        txt = "".join(child.itertext()).strip()
                        if txt:
                            html_parts.append(f"<p>{html.escape(txt)}</p>")
                if html_parts:
                    chapters.append((sec_title, "\n".join(html_parts)))

        self._chapters = chapters or [("Contenido", "<p>Libro FB2 vacío.</p>")]
        self.metadata = MetadataResult(
            title=title,
            author=", ".join(authors) if authors else "Autor desconocido",
            description=desc,
            series_name=series_name,
            series_index=series_idx,
            page_count=len(self._chapters),
            cover_bytes=cover_bytes,
        )

    def get_toc(self) -> list[ChapterInfo]:
        return [ChapterInfo(index=i, title=t, page_index=i) for i, (t, _) in enumerate(self._chapters)]

    def get_chapter_count(self) -> int:
        return len(self._chapters)

    def get_chapter_html(self, chapter_index: int) -> str:
        if 0 <= chapter_index < len(self._chapters):
            return self._chapters[chapter_index][1]
        return ""

    def search(self, query: str, max_hits: int = 100) -> list[SearchHit]:
        hits: list[SearchHit] = []
        q = query.strip().lower()
        if not q:
            return hits
        for idx, (title, ch_html) in enumerate(self._chapters):
            if len(hits) >= max_hits:
                break
            plain = BeautifulSoup(ch_html, "html.parser").get_text(" ", strip=True)
            pos = plain.lower().find(q)
            if pos != -1:
                hits.append(SearchHit(idx, idx, title, f"…{plain[max(0, pos - 50):pos + len(q) + 70]}…"))
        return hits
