"""Universal Document engine for Office, OpenDocument, RTF, Markdown, HTML, CSV, Code & Legacy formats."""

from __future__ import annotations

import base64
import csv
import html
import io
import json
import mimetypes
import re
import subprocess
import tempfile
from pathlib import Path

from bs4 import BeautifulSoup

from ..version import CODE_FORMATS, get_file_extension
from .base import BaseEngine, ChapterInfo, MetadataResult, SearchHit


class UniversalDocEngine(BaseEngine):
    """Handles DOCX, ODT/ODS/ODP, RTF, MD, HTML, XLSX, CSV, PPTX, TXT, XML, JSON, Code & Calibre-converted legacy docs."""

    mode = "reflowable"

    def __init__(self, file_path: Path, calibre_convert_path: str = ""):
        super().__init__(file_path)
        self.calibre_convert_path = calibre_convert_path
        self._chapters: list[tuple[str, str]] = []
        self._temp_dir: tempfile.TemporaryDirectory[str] | None = None
        self._fallback_epub = None

    def open(self) -> None:
        ext = get_file_extension(self.file_path)
        self.metadata = MetadataResult(title=self.file_path.stem, author="Autor desconocido")

        if ext == "docx":
            self._load_docx()
        elif ext in ("odt", "ods", "odp"):
            self._load_odf(ext)
        elif ext == "rtf":
            self._load_rtf()
        elif ext in ("md", "markdown"):
            self._load_markdown()
        elif ext in ("html", "htm", "xhtml", "mht", "mhtml"):
            self._load_html()
        elif ext == "xlsx":
            self._load_xlsx()
        elif ext in ("csv", "tsv"):
            self._load_csv(delimiter="\t" if ext == "tsv" else ",")
        elif ext == "pptx":
            self._load_pptx()
        elif ext in ("txt", "rst", "log", "tex"):
            self._load_plain_text()
        elif ext in ("json", "xml", "yaml", "yml", "ini", "toml") or ext in CODE_FORMATS:
            self._load_code(ext)
        elif ext in ("chm", "djvu", "djv", "lit", "pdb", "lrf", "doc", "xls", "ppt"):
            self._load_via_calibre_or_fallback(ext)
        else:
            self._load_plain_text()

        if not self._chapters and self._fallback_epub is None:
            self._chapters = [("Documento", "<p>Documento vacío o sin contenido visible.</p>")]
        if self._fallback_epub is None:
            self.metadata.page_count = len(self._chapters)

    # ------------------------------------------------------------------
    # Format loaders
    # ------------------------------------------------------------------
    def _load_docx(self) -> None:
        import docx

        doc = docx.Document(str(self.file_path))
        props = doc.core_properties
        self.metadata.title = (props.title or "").strip() or self.file_path.stem
        self.metadata.author = (props.author or "").strip() or "Autor desconocido"
        self.metadata.description = (props.comments or props.subject or "").strip()

        # Extract embedded images mapped by rId
        rels_img: dict[str, str] = {}
        cover_bytes = b""
        for rid, rel in doc.part.rels.items():
            if "image" in rel.reltype:
                try:
                    blob = rel.target_part.blob
                    mime = rel.target_part.content_type or "image/png"
                    if not cover_bytes and len(blob) > 4096:
                        cover_bytes = blob
                    rels_img[rid] = f"data:{mime};base64,{base64.b64encode(blob).decode('ascii')}"
                except Exception:
                    pass
        self.metadata.cover_bytes = cover_bytes

        chapters: list[tuple[str, list[str]]] = []
        current_title = self.metadata.title
        current_parts: list[str] = []

        # Walk body elements in document order (paragraphs + tables)
        from docx.oxml.table import CT_Tbl
        from docx.oxml.text.paragraph import CT_P
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        for child in doc.element.body.iterchildren():
            if isinstance(child, CT_P):
                p = Paragraph(child, doc)
                style_name = (p.style.name if p.style else "") or ""
                text = p.text.strip()

                # Check inline images inside paragraph XML
                img_html = ""
                for blip in child.iter():
                    if blip.tag.endswith("}blip"):
                        for k, v in blip.attrib.items():
                            if k.endswith("}embed") and v in rels_img:
                                img_html += f"<p style='text-align:center'><img src='{rels_img[v]}'/></p>"

                if style_name.startswith("Heading 1") and text:
                    if current_parts:
                        chapters.append((current_title, current_parts))
                    current_title = text[:80]
                    current_parts = [f"<h1>{html.escape(text)}</h1>"]
                elif style_name.startswith("Heading 2") and text:
                    current_parts.append(f"<h2>{html.escape(text)}</h2>")
                elif style_name.startswith("Heading 3") and text:
                    current_parts.append(f"<h3>{html.escape(text)}</h3>")
                elif text:
                    runs_html = []
                    for r in p.runs:
                        t = html.escape(r.text)
                        if not t:
                            continue
                        if r.bold:
                            t = f"<strong>{t}</strong>"
                        if r.italic:
                            t = f"<em>{t}</em>"
                        if r.underline:
                            t = f"<u>{t}</u>"
                        runs_html.append(t)
                    inner = "".join(runs_html) or html.escape(text)
                    current_parts.append(f"<p>{inner}</p>")
                if img_html:
                    current_parts.append(img_html)

            elif isinstance(child, CT_Tbl):
                tbl = Table(child, doc)
                rows_html = []
                for r_idx, row in enumerate(tbl.rows):
                    tag = "th" if r_idx == 0 else "td"
                    cells = "".join(f"<{tag}>{html.escape(c.text.strip())}</{tag}>" for c in row.cells)
                    rows_html.append(f"<tr>{cells}</tr>")
                if rows_html:
                    current_parts.append(f"<table class='agora-table'>{''.join(rows_html)}</table>")

        if current_parts:
            chapters.append((current_title, current_parts))

        self._chapters = [(t, "\n".join(parts)) for t, parts in chapters]

    def _load_odf(self, ext: str) -> None:
        from odf import opendocument, text as odf_text, teletype
        from odf.table import Table, TableRow, TableCell

        doc = opendocument.load(str(self.file_path))
        parts: list[str] = []

        if ext == "ods":
            for tbl in doc.spreadsheet.getElementsByType(Table):
                name = tbl.getAttribute("name") or "Hoja"
                rows_html = []
                for r_idx, row in enumerate(tbl.getElementsByType(TableRow)):
                    cells = []
                    for cell in row.getElementsByType(TableCell):
                        val = teletype.extractText(cell).strip()
                        tag = "th" if r_idx == 0 else "td"
                        cells.append(f"<{tag}>{html.escape(val)}</{tag}>")
                    if any(cells):
                        rows_html.append(f"<tr>{''.join(cells)}</tr>")
                self._chapters.append((name, f"<h1>{html.escape(name)}</h1><table class='agora-table'>{''.join(rows_html)}</table>"))
            return

        for elem in doc.getElementsByType(odf_text.H):
            txt = teletype.extractText(elem).strip()
            if txt:
                lvl = min(3, max(1, int(elem.getAttribute("outlinelevel") or 1)))
                parts.append(f"<h{lvl}>{html.escape(txt)}</h{lvl}>")
        # Full ordered text walk
        ordered_parts: list[str] = []
        for node in doc.body.childNodes:
            self._walk_odf_node(node, ordered_parts, teletype)
        body_html = "\n".join(ordered_parts or parts)
        self._chapters = [(self.metadata.title, body_html)]

    def _walk_odf_node(self, node, out: list[str], teletype) -> None:
        qname = getattr(node, "qname", None)
        tag = qname[1] if isinstance(qname, tuple) and len(qname) > 1 else ""
        if tag == "h":
            txt = teletype.extractText(node).strip()
            if txt:
                out.append(f"<h2>{html.escape(txt)}</h2>")
            return
        if tag == "p":
            txt = teletype.extractText(node).strip()
            if txt:
                out.append(f"<p>{html.escape(txt)}</p>")
            return
        for child in getattr(node, "childNodes", []):
            self._walk_odf_node(child, out, teletype)

    def _load_rtf(self) -> None:
        from striprtf.striprtf import rtf_to_text

        raw = self.file_path.read_text(encoding="utf-8", errors="replace")
        plain = rtf_to_text(raw)
        self._chunk_plain_text(plain)

    def _load_markdown(self) -> None:
        import markdown

        raw = self.file_path.read_text(encoding="utf-8", errors="replace")
        rendered = markdown.markdown(
            raw,
            extensions=["extra", "tables", "fenced_code", "toc", "sane_lists", "nl2br"],
        )
        # Split on top-level <h1> if multiple
        sections = re.split(r"(?i)(?=<h1\b)", rendered)
        chapters: list[tuple[str, str]] = []
        for idx, sec in enumerate(sections):
            if not sec.strip():
                continue
            m = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", sec)
            title = BeautifulSoup(m.group(1), "html.parser").get_text(" ", strip=True) if m else (
                self.metadata.title if idx == 0 else f"Sección {idx + 1}"
            )
            chapters.append((title[:80], sec))
        self._chapters = chapters or [(self.metadata.title, rendered)]

    def _load_html(self) -> None:
        raw = self.file_path.read_text(encoding="utf-8", errors="replace")
        soup = BeautifulSoup(raw, "html.parser")
        if soup.title and soup.title.string:
            self.metadata.title = soup.title.string.strip()
        for t in soup.find_all(["script", "style", "meta", "link"]):
            t.decompose()
        body = soup.body.decode_contents() if soup.body else str(soup)
        self._chapters = [(self.metadata.title, body)]

    def _load_xlsx(self) -> None:
        import openpyxl

        wb = openpyxl.load_workbook(str(self.file_path), data_only=True, read_only=True)
        try:
            for name in wb.sheetnames:
                ws = wb[name]
                rows_html = []
                for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                    if r_idx > 1500:
                        rows_html.append("<tr><td colspan='20'><em>… Vista limitada a 1500 filas …</em></td></tr>")
                        break
                    if all(v is None for v in row):
                        continue
                    tag = "th" if r_idx == 0 else "td"
                    cells = "".join(
                        f"<{tag}>{html.escape('' if v is None else str(v))}</{tag}>" for v in row
                    )
                    rows_html.append(f"<tr>{cells}</tr>")
                tbl = f"<h1>{html.escape(name)}</h1><div class='table-wrap'><table class='agora-table'>{''.join(rows_html)}</table></div>"
                self._chapters.append((name, tbl))
        finally:
            wb.close()

    def _load_csv(self, delimiter: str = ",") -> None:
        raw = self.file_path.read_text(encoding="utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(raw), delimiter=delimiter)
        rows_html = []
        for r_idx, row in enumerate(reader):
            if r_idx > 2000:
                rows_html.append("<tr><td colspan='20'><em>… Vista limitada a 2000 filas …</em></td></tr>")
                break
            tag = "th" if r_idx == 0 else "td"
            cells = "".join(f"<{tag}>{html.escape(c)}</{tag}>" for c in row)
            rows_html.append(f"<tr>{cells}</tr>")
        self._chapters = [
            (self.metadata.title, f"<h1>{html.escape(self.file_path.name)}</h1><div class='table-wrap'><table class='agora-table'>{''.join(rows_html)}</table></div>")
        ]

    def _load_pptx(self) -> None:
        from pptx import Presentation

        prs = Presentation(str(self.file_path))
        if prs.core_properties.title:
            self.metadata.title = prs.core_properties.title
        if prs.core_properties.author:
            self.metadata.author = prs.core_properties.author

        for idx, slide in enumerate(prs.slides, start=1):
            slide_title = f"Diapositiva {idx}"
            parts: list[str] = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    txt = shape.text_frame.text.strip()
                    if not txt:
                        continue
                    if shape == slide.shapes.title:
                        slide_title = f"{idx}. {txt[:60]}"
                        parts.append(f"<h1>{html.escape(txt)}</h1>")
                    else:
                        for para in shape.text_frame.paragraphs:
                            ptxt = para.text.strip()
                            if ptxt:
                                parts.append(f"<p>{html.escape(ptxt)}</p>")
                elif shape.has_table:
                    rows_html = []
                    for r_idx, row in enumerate(shape.table.rows):
                        tag = "th" if r_idx == 0 else "td"
                        cells = "".join(f"<{tag}>{html.escape(c.text.strip())}</{tag}>" for c in row.cells)
                        rows_html.append(f"<tr>{cells}</tr>")
                    parts.append(f"<table class='agora-table'>{''.join(rows_html)}</table>")
                elif getattr(shape, "shape_type", None) == 13:  # PICTURE
                    try:
                        img = shape.image
                        b64 = base64.b64encode(img.blob).decode("ascii")
                        parts.append(f"<p style='text-align:center'><img src='data:{img.content_type};base64,{b64}'/></p>")
                    except Exception:
                        pass
            card = f"<div class='slide-card'>{''.join(parts) or '<p><em>Diapositiva sin texto</em></p>'}</div>"
            self._chapters.append((slide_title, card))

    def _load_plain_text(self) -> None:
        raw = self._read_text_auto()
        self._chunk_plain_text(raw)

    def _chunk_plain_text(self, text: str) -> None:
        paragraphs = [p.strip() for p in re.split(r"\r?\n\s*\r?\n", text) if p.strip()]
        if not paragraphs:
            paragraphs = [ln for ln in text.splitlines() if ln.strip()]

        # Chunk into comfortable ~25,000 char chapters
        chapters: list[tuple[str, str]] = []
        buf: list[str] = []
        char_count = 0
        for p in paragraphs:
            p_html = f"<p>{html.escape(p).replace(chr(10), '<br/>')}</p>"
            buf.append(p_html)
            char_count += len(p)
            if char_count >= 25_000:
                idx = len(chapters) + 1
                chapters.append((f"Parte {idx}", "\n".join(buf)))
                buf = []
                char_count = 0
        if buf:
            title = self.metadata.title if not chapters else f"Parte {len(chapters) + 1}"
            chapters.append((title, "\n".join(buf)))
        self._chapters = chapters or [(self.metadata.title, "<p></p>")]

    def _load_code(self, ext: str) -> None:
        from pygments import highlight
        from pygments.formatters import HtmlFormatter
        from pygments.lexers import TextLexer, get_lexer_for_filename

        raw = self._read_text_auto()
        if ext == "json":
            try:
                raw = json.dumps(json.loads(raw), indent=2, ensure_ascii=False)
            except Exception:
                pass
        try:
            lexer = get_lexer_for_filename(self.file_path.name)
        except Exception:
            lexer = TextLexer()

        formatter = HtmlFormatter(nowrap=False, noclasses=True, style="monokai")
        highlighted = highlight(raw, lexer, formatter)
        self._chapters = [(self.file_path.name, f"<h1>{html.escape(self.file_path.name)}</h1>{highlighted}")]

    def _load_via_calibre_or_fallback(self, ext: str) -> None:
        """Convert legacy formats (CHM, DJVU, LIT, PDB, LRF, DOC) on the fly if Calibre is installed."""
        if self.calibre_convert_path and Path(self.calibre_convert_path).is_file():
            self._temp_dir = tempfile.TemporaryDirectory(prefix="agora_cal_")
            out_epub = Path(self._temp_dir.name) / f"{self.file_path.stem}.epub"
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            res = subprocess.run(
                [self.calibre_convert_path, str(self.file_path), str(out_epub)],
                capture_output=True,
                creationflags=creationflags,
                timeout=90,
            )
            if res.returncode == 0 and out_epub.is_file():
                from .epub_engine import EpubEngine

                self._fallback_epub = EpubEngine(out_epub)
                self._fallback_epub.open()
                self.metadata = self._fallback_epub.metadata
                if not self.metadata.title or self.metadata.title == out_epub.stem:
                    self.metadata.title = self.file_path.stem
                return

        self._chapters = [
            (
                self.file_path.name,
                f"<h1>Formato heredado (.{html.escape(ext.upper())})</h1>"
                "<p>Para abrir archivos heredados como <strong>CHM, DJVU, LIT, PDB o DOC clásico</strong>, "
                "Ágora de Letras Ultimate utiliza automáticamente el motor de conversión de Calibre "
                "(<code>ebook-convert.exe</code>).</p>"
                "<p>Configura la ruta de Calibre en <strong>Ajustes → Biblioteca y Calibre</strong> "
                "para habilitar la lectura instantánea de este formato.</p>",
            )
        ]

    def _read_text_auto(self) -> str:
        raw_bytes = self.file_path.read_bytes()
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                return raw_bytes.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw_bytes.decode("utf-8", errors="replace")

    # ------------------------------------------------------------------
    # BaseEngine API
    # ------------------------------------------------------------------
    def close(self) -> None:
        if self._fallback_epub is not None:
            self._fallback_epub.close()
            self._fallback_epub = None
        if self._temp_dir is not None:
            self._temp_dir.cleanup()
            self._temp_dir = None

    def get_toc(self) -> list[ChapterInfo]:
        if self._fallback_epub is not None:
            return self._fallback_epub.get_toc()
        return [ChapterInfo(index=i, title=t, page_index=i) for i, (t, _) in enumerate(self._chapters)]

    def get_chapter_count(self) -> int:
        if self._fallback_epub is not None:
            return self._fallback_epub.get_chapter_count()
        return len(self._chapters)

    def get_chapter_html(self, chapter_index: int) -> str:
        if self._fallback_epub is not None:
            return self._fallback_epub.get_chapter_html(chapter_index)
        if 0 <= chapter_index < len(self._chapters):
            return self._chapters[chapter_index][1]
        return ""

    def search(self, query: str, max_hits: int = 100) -> list[SearchHit]:
        if self._fallback_epub is not None:
            return self._fallback_epub.search(query, max_hits=max_hits)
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
