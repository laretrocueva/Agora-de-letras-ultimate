"""Application metadata and universal supported format registry."""

from pathlib import Path
import sys

APP_NAME = "Ágora de Letras Ultimate"
APP_SHORT_NAME = "Ágora de Letras"
APP_SUBTITLE = "Biblioteca Universal · Libros, Cómics y Documentos"
APP_AUTHOR = "Design by Plodi"
APP_VERSION = "2.0.0"
APP_ID = "Plodi.AgoraDeLetras.Ultimate.2"
GITHUB_REPO = "laretrocueva/Agora-de-letras-ultimate"

if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    PROJECT_ROOT = Path(sys._MEIPASS)
else:
    PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = PROJECT_ROOT / "assets"

# Supported format categories (lowercased extensions without dot)
EBOOK_FORMATS = {
    "epub", "mobi", "azw", "azw3", "kf8", "prc", "fb2", "fb2.zip", "lit", "pdb", "lrf",
}

COMIC_FORMATS = {
    "cbr", "cbz", "cb7", "cbt",
}

PDF_FIXED_FORMATS = {
    "pdf", "xps", "oxps", "djvu", "djv", "svg",
}

DOCUMENT_FORMATS = {
    "docx", "doc", "odt", "ods", "odp", "rtf",
    "txt", "md", "markdown", "rst", "log",
    "html", "htm", "xhtml", "mht", "mhtml",
    "xlsx", "xls", "csv", "tsv", "pptx", "ppt",
    "xml", "json", "yaml", "yml", "ini", "toml",
    "chm", "tex",
}

CODE_FORMATS = {
    "py", "js", "ts", "kt", "java", "c", "cpp", "h", "cs", "rs", "go", "css", "sql", "sh", "ps1",
}

IMAGE_FORMATS = {
    "png", "jpg", "jpeg", "webp", "bmp", "gif", "tif", "tiff", "avif",
}

ALL_SUPPORTED_FORMATS = (
    EBOOK_FORMATS
    | COMIC_FORMATS
    | PDF_FIXED_FORMATS
    | DOCUMENT_FORMATS
    | CODE_FORMATS
)

FORMAT_LABELS = {
    "epub": "EPUB",
    "mobi": "MOBI",
    "azw": "AZW",
    "azw3": "AZW3",
    "kf8": "KF8",
    "prc": "PRC",
    "fb2": "FB2",
    "cbr": "CBR",
    "cbz": "CBZ",
    "cb7": "CB7",
    "cbt": "CBT",
    "pdf": "PDF",
    "xps": "XPS",
    "oxps": "OXPS",
    "djvu": "DJVU",
    "docx": "DOCX",
    "doc": "DOC",
    "odt": "ODT",
    "ods": "ODS",
    "odp": "ODP",
    "rtf": "RTF",
    "txt": "TXT",
    "md": "MD",
    "html": "HTML",
    "htm": "HTML",
    "xlsx": "XLSX",
    "csv": "CSV",
    "pptx": "PPTX",
    "xml": "XML",
    "json": "JSON",
    "chm": "CHM",
    "svg": "SVG",
}


def classify_format(ext: str) -> str:
    """Return high-level category: 'ebook', 'comic', 'pdf', or 'document'."""
    e = ext.lower().lstrip(".")
    if e in COMIC_FORMATS:
        return "comic"
    if e in EBOOK_FORMATS:
        return "ebook"
    if e in PDF_FIXED_FORMATS:
        return "pdf"
    return "document"


def get_file_extension(path: Path | str) -> str:
    """Detect extension including compound extensions like .fb2.zip."""
    p = Path(path)
    name_low = p.name.lower()
    if name_low.endswith(".fb2.zip"):
        return "fb2.zip"
    return p.suffix.lower().lstrip(".")
