"""Local Wi-Fi Web Companion & OPDS 1.2 Catalog Server for Ágora de Letras Ultimate.

Connects seamlessly with Ágora de Letras Android, KOReader, Moon+ Reader, or any phone/tablet browser
over local Wi-Fi — zero cloud, zero cables, QR code pairing!
"""

from __future__ import annotations

import html
import io
import json
import mimetypes
import socket
import tempfile
import threading
import urllib.parse
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .database import LibraryDatabase
from .sync_backup import export_agora_backup_json, import_agora_backup_json


def get_local_lan_ip() -> str:
    """Detect primary LAN IPv4 address for Wi-Fi pairing."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def generate_qr_png_bytes(url: str) -> bytes:
    """Generate a crisp Navy & Gold QR code PNG for instant phone scanning."""
    import qrcode

    qr = qrcode.QRCode(version=1, box_size=8, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0F212B", back_color="#F6F3EC")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class AgoraWifiOpdsServer:
    """Threaded HTTP server serving Web Companion UI, OPDS 1.2 Atom XML, and Android JSON v3 sync."""

    def __init__(self, db: LibraryDatabase, port: int = 8085):
        self.db = db
        self.port = int(port)
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.is_running = False

    @property
    def base_url(self) -> str:
        return f"http://{get_local_lan_ip()}:{self.port}"

    @property
    def opds_url(self) -> str:
        return f"{self.base_url}/opds"

    def start(self) -> tuple[bool, str]:
        if self.is_running:
            return True, self.base_url
        db_ref = self.db

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                pass  # Silence stdout HTTP noise

            def _send(self, body: bytes, content_type: str, status: int = 200, extra_headers: dict[str, str] | None = None) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                qs = urllib.parse.parse_qs(parsed.query)

                if path == "/" or path == "/index.html":
                    q = (qs.get("q") or [""])[0]
                    self._serve_web_home(q)
                elif path == "/opds" or path == "/opds/":
                    q = (qs.get("q") or [""])[0]
                    self._serve_opds_feed(q)
                elif path.startswith("/book/"):
                    self._serve_book_download(path.split("/book/", 1)[1])
                elif path.startswith("/cover/"):
                    self._serve_cover(path.split("/cover/", 1)[1])
                elif path == "/api/backup.json":
                    self._serve_backup_json()
                else:
                    self._send(b"404 Not Found", "text/plain; charset=utf-8", status=404)

            def do_POST(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path == "/api/sync":
                    length = int(self.headers.get("Content-Length", "0") or 0)
                    raw = self.rfile.read(length) if length > 0 else b""
                    try:
                        with tempfile.NamedTemporaryFile("wb", suffix=".json", delete=False) as tf:
                            tf.write(raw)
                            tmp_path = Path(tf.name)
                        res = import_agora_backup_json(db_ref, tmp_path)
                        tmp_path.unlink(missing_ok=True)
                        payload = json.dumps({"ok": True, **res}, ensure_ascii=False).encode("utf-8")
                        self._send(payload, "application/json; charset=utf-8", status=200)
                    except Exception as exc:
                        err = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
                        self._send(err, "application/json; charset=utf-8", status=400)
                else:
                    self._send(b"404 Not Found", "text/plain; charset=utf-8", status=404)

            def _serve_web_home(self, query: str) -> None:
                books = db_ref.list_books(search=query, sort_by="recent")[:200]
                cards = []
                for b in books:
                    bid = int(b["id"])
                    cover_html = (
                        f"<img src='/cover/{bid}' alt='' class='cov'/>"
                        if b.get("cover_path")
                        else "<div class='cov placeholder'>📖</div>"
                    )
                    cards.append(
                        f"<div class='card'>{cover_html}"
                        f"<div class='meta'><div class='t'>{html.escape(b['title'])}</div>"
                        f"<div class='a'>{html.escape(b['author'])} · <b>{html.escape(b['format'].upper())}</b></div>"
                        f"<a class='btn' href='/book/{bid}'>⬇ Descargar</a></div></div>"
                    )
                page = f"""<!DOCTYPE html>
<html lang='es'><head><meta charset='utf-8'/>
<meta name='viewport' content='width=device-width, initial-scale=1'/>
<title>Ágora de Letras Ultimate · Puente Wi-Fi</title>
<style>
  body {{ margin:0; background:#0D1419; color:#ECE6DA; font-family:Segoe UI,system-ui,sans-serif; }}
  header {{ background:#141E26; border-bottom:1px solid #273743; padding:16px 20px; display:flex; flex-wrap:wrap; gap:12px; align-items:center; justify-content:space-between; }}
  h1 {{ margin:0; font-size:1.2rem; color:#C8AE78; letter-spacing:.5px; }}
  .bar {{ display:flex; gap:8px; flex-wrap:wrap; align-items:center; }}
  input[type=search] {{ background:#1B2832; color:#ECE6DA; border:1px solid #273743; border-radius:8px; padding:8px 12px; min-width:210px; }}
  .btn {{ display:inline-block; background:#C8AE78; color:#0D1419; text-decoration:none; font-weight:700; padding:7px 12px; border-radius:8px; font-size:.88rem; border:none; cursor:pointer; }}
  .btn-alt {{ background:#1B2832; color:#C8AE78; border:1px solid #C8AE78; }}
  main {{ max-width:1100px; margin:20px auto; padding:0 16px; display:grid; grid-template-columns:repeat(auto-fill,minmax(260px,1fr)); gap:14px; }}
  .card {{ background:#141E26; border:1px solid #273743; border-radius:12px; padding:12px; display:flex; gap:12px; }}
  .cov {{ width:64px; height:94px; object-fit:cover; border-radius:6px; flex-shrink:0; background:#1B2832; display:flex; align-items:center; justify-content:center; font-size:1.6rem; }}
  .meta {{ display:flex; flex-direction:column; gap:6px; min-width:0; }}
  .t {{ font-weight:700; font-size:.95rem; overflow:hidden; text-overflow:ellipsis; }}
  .a {{ color:#98A5AE; font-size:.82rem; }}
</style></head><body>
<header>
  <div><h1>🏛️ ÁGORA DE LETRAS ULTIMATE · Wi-Fi</h1><small style='color:#98A5AE'>Design by Plodi · OPDS en <code>/opds</code></small></div>
  <div class='bar'>
    <form method='get' action='/'><input type='search' name='q' value='{html.escape(query)}' placeholder='Buscar libro o cómic…'/></form>
    <a class='btn btn-alt' href='/api/backup.json' download='AgoraDeLetras_PC_Backup.json'>📦 Backup JSON (Android)</a>
    <a class='btn btn-alt' href='/opds'>📡 Catálogo OPDS</a>
  </div>
</header>
<main>{''.join(cards) or '<p style="color:#98A5AE">No hay libros que coincidan con tu búsqueda.</p>'}</main>
</body></html>"""
                self._send(page.encode("utf-8"), "text/html; charset=utf-8")

            def _serve_opds_feed(self, query: str) -> None:
                books = db_ref.list_books(search=query, sort_by="recent")[:300]
                now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                entries = []
                for b in books:
                    bid = int(b["id"])
                    mime = mimetypes.guess_type(b["file_name"])[0] or "application/octet-stream"
                    if b["format"].lower() == "epub":
                        mime = "application/epub+zip"
                    elif b["format"].lower() == "pdf":
                        mime = "application/pdf"
                    entries.append(
                        f"""  <entry>
    <title>{html.escape(b['title'])}</title>
    <id>urn:agora:book:{bid}</id>
    <updated>{now_iso}</updated>
    <author><name>{html.escape(b['author'])}</name></author>
    <summary type="text">{html.escape((b.get('description') or '')[:400])}</summary>
    <link rel="http://opds-spec.org/image/thumbnail" href="/cover/{bid}" type="image/jpeg"/>
    <link rel="http://opds-spec.org/acquisition" href="/book/{bid}" type="{mime}"/>
  </entry>"""
                    )
                xml = f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <id>urn:agora:opds:root</id>
  <title>Ágora de Letras Ultimate · Catálogo OPDS</title>
  <updated>{now_iso}</updated>
  <author><name>Design by Plodi</name></author>
  <link rel="self" href="/opds" type="application/atom+xml;profile=opds-catalog;kind=acquisition"/>
  <link rel="start" href="/opds" type="application/atom+xml;profile=opds-catalog;kind=acquisition"/>
{chr(10).join(entries)}
</feed>"""
                self._send(xml.encode("utf-8"), "application/atom+xml; charset=utf-8")

            def _serve_book_download(self, raw_id: str) -> None:
                try:
                    bid = int(raw_id.split("/")[0])
                except ValueError:
                    self._send(b"Invalid ID", "text/plain", status=400)
                    return
                book = db_ref.get_book(bid)
                if not book or not Path(book["file_path"]).is_file():
                    self._send(b"Not Found", "text/plain", status=404)
                    return
                fp = Path(book["file_path"])
                mime = mimetypes.guess_type(fp.name)[0] or "application/octet-stream"
                data = fp.read_bytes()
                fname_encoded = urllib.parse.quote(fp.name)
                self._send(
                    data,
                    mime,
                    extra_headers={"Content-Disposition": f"attachment; filename*=UTF-8''{fname_encoded}"},
                )

            def _serve_cover(self, raw_id: str) -> None:
                try:
                    bid = int(raw_id.split("/")[0])
                except ValueError:
                    self._send(b"", "image/jpeg", status=404)
                    return
                book = db_ref.get_book(bid)
                if book and book.get("cover_path") and Path(book["cover_path"]).is_file():
                    self._send(Path(book["cover_path"]).read_bytes(), "image/jpeg")
                else:
                    self._send(b"", "image/jpeg", status=404)

            def _serve_backup_json(self) -> None:
                with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
                    tmp = Path(tf.name)
                try:
                    export_agora_backup_json(db_ref, tmp)
                    raw = tmp.read_bytes()
                    self._send(
                        raw,
                        "application/json; charset=utf-8",
                        extra_headers={"Content-Disposition": "attachment; filename=AgoraDeLetras_PC_Backup.json"},
                    )
                finally:
                    tmp.unlink(missing_ok=True)

        try:
            self._httpd = ThreadingHTTPServer(("0.0.0.0", self.port), Handler)
            self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
            self._thread.start()
            self.is_running = True
            return True, self.base_url
        except Exception as exc:
            return False, str(exc)

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None
        self.is_running = False
