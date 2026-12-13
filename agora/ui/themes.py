"""Official Ágora de Letras color palettes, Qt6 QSS stylesheet, and editorial reader CSS.

Matches the exact brand identity of Ágora de Letras (Design by Plodi):
Deep Ágora Navy, Antique Gold, and Warm Editorial Paper.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ThemePalette:
    key: str
    label: str
    bg: str
    surface: str
    surface_alt: str
    surface_hover: str
    ink: str
    ink_secondary: str
    accent: str
    accent_hover: str
    accent_container: str
    accent_text: str
    border: str
    status_green: str
    danger: str
    is_dark: bool


THEMES: dict[str, ThemePalette] = {
    "agora_dark": ThemePalette(
        key="agora_dark",
        label="Ágora Noche (Azul Marino & Oro)",
        bg="#0D1419",
        surface="#141E26",
        surface_alt="#1B2832",
        surface_hover="#223340",
        ink="#ECE6DA",
        ink_secondary="#98A5AE",
        accent="#C8AE78",
        accent_hover="#D8C08E",
        accent_container="#2B271D",
        accent_text="#0D1419",
        border="#273743",
        status_green="#3DA36F",
        danger="#D96B6B",
        is_dark=True,
    ),
    "paper_light": ThemePalette(
        key="paper_light",
        label="Papel Editorial (Claro & Oro)",
        bg="#F6F3EC",
        surface="#FFFDFA",
        surface_alt="#ECE6DA",
        surface_hover="#E5DDD0",
        ink="#0F212B",
        ink_secondary="#535D63",
        accent="#9E7F47",
        accent_hover="#866A38",
        accent_container="#F2E9D5",
        accent_text="#FFFDFA",
        border="#D8D0C2",
        status_green="#2B6A4A",
        danger="#B84242",
        is_dark=False,
    ),
    "sepia": ThemePalette(
        key="sepia",
        label="Sepia Clásico (Pergamino)",
        bg="#EFE5D1",
        surface="#F7EFE0",
        surface_alt="#E5D7BC",
        surface_hover="#DCCAA8",
        ink="#2D2216",
        ink_secondary="#6A5842",
        accent="#8E6833",
        accent_hover="#755324",
        accent_container="#E3D2B2",
        accent_text="#FFFDF7",
        border="#CEBC9E",
        status_green="#386B46",
        danger="#A63F3F",
        is_dark=False,
    ),
    "amoled": ThemePalette(
        key="amoled",
        label="AMOLED Obsidiana",
        bg="#000000",
        surface="#0B0F13",
        surface_alt="#131920",
        surface_hover="#1C2530",
        ink="#EAE4D7",
        ink_secondary="#8E99A2",
        accent="#D2B57B",
        accent_hover="#E2C892",
        accent_container="#262116",
        accent_text="#000000",
        border="#1E2730",
        status_green="#3FA873",
        danger="#E06C6C",
        is_dark=True,
    ),
    "eink": ThemePalette(
        key="eink",
        label="Tinta E-Ink (Alto Contraste)",
        bg="#FFFFFF",
        surface="#FFFFFF",
        surface_alt="#F0F0F0",
        surface_hover="#E3E3E3",
        ink="#000000",
        ink_secondary="#2B2B2B",
        accent="#111111",
        accent_hover="#333333",
        accent_container="#E6E6E6",
        accent_text="#FFFFFF",
        border="#222222",
        status_green="#111111",
        danger="#111111",
        is_dark=False,
    ),
}


def get_theme(key: str) -> ThemePalette:
    return THEMES.get(key, THEMES["agora_dark"])


def build_app_qss(palette: ThemePalette, font_family: str = "Segoe UI", font_size: int = 10) -> str:
    """Generate cohesive, modern Qt6 QSS matching Ágora de Letras."""
    p = palette
    return f"""
    * {{
        font-family: "{font_family}", "Segoe UI", sans-serif;
        font-size: {font_size}pt;
    }}

    QMainWindow, QDialog, QWidget {{
        background-color: {p.bg};
        color: {p.ink};
    }}

    QFrame#TopBar {{
        background-color: {p.surface};
        border-bottom: 1px solid {p.border};
    }}

    QFrame#Sidebar, QFrame#InspectorPanel, QFrame#StudioPanel {{
        background-color: {p.surface};
        border-right: 1px solid {p.border};
    }}

    QFrame#InspectorPanel, QFrame#StudioPanel {{
        border-right: none;
        border-left: 1px solid {p.border};
    }}

    QFrame#BookCard {{
        background-color: {p.surface};
        border: 1px solid {p.border};
        border-radius: 12px;
    }}

    QFrame#BookCard:hover {{
        background-color: {p.surface_hover};
        border: 1px solid {p.accent};
    }}

    QFrame#BookCard[selected="true"] {{
        background-color: {p.accent_container};
        border: 2px solid {p.accent};
    }}

    QLabel {{
        background: transparent;
        color: {p.ink};
    }}

    QLabel#SecondaryText {{
        color: {p.ink_secondary};
    }}

    QLabel#BrandTitle {{
        color: {p.accent};
        font-size: 13pt;
        font-weight: 700;
        letter-spacing: 0.6px;
    }}

    QLabel#BrandSubtitle {{
        color: {p.ink_secondary};
        font-size: 8.5pt;
    }}

    QLabel#SectionHeading {{
        color: {p.accent};
        font-size: 8.5pt;
        font-weight: 700;
        letter-spacing: 1px;
        padding-top: 8px;
        padding-bottom: 2px;
    }}

    QLabel#FormatBadge {{
        background-color: {p.accent_container};
        color: {p.accent};
        border: 1px solid {p.accent};
        border-radius: 5px;
        padding: 1px 6px;
        font-size: 7.5pt;
        font-weight: 700;
    }}

    QPushButton {{
        background-color: {p.surface_alt};
        color: {p.ink};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 6px 12px;
        font-weight: 500;
    }}

    QPushButton:hover {{
        background-color: {p.surface_hover};
        border-color: {p.accent};
    }}

    QPushButton:pressed {{
        background-color: {p.accent_container};
    }}

    QPushButton#PrimaryButton {{
        background-color: {p.accent};
        color: {p.accent_text};
        border: 1px solid {p.accent};
        font-weight: 700;
    }}

    QPushButton#PrimaryButton:hover {{
        background-color: {p.accent_hover};
        border-color: {p.accent_hover};
    }}

    QPushButton#GhostButton {{
        background-color: transparent;
        border: 1px solid transparent;
        padding: 5px 9px;
    }}

    QPushButton#GhostButton:hover {{
        background-color: {p.surface_alt};
        border-color: {p.border};
    }}

    QPushButton#GhostButton:checked {{
        background-color: {p.accent_container};
        color: {p.accent};
        border-color: {p.accent};
        font-weight: 700;
    }}

    QPushButton#DangerButton {{
        background-color: transparent;
        color: {p.danger};
        border: 1px solid {p.danger};
    }}

    QPushButton#DangerButton:hover {{
        background-color: {p.danger};
        color: #FFFFFF;
    }}

    QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background-color: {p.surface_alt};
        color: {p.ink};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 5px 10px;
        selection-background-color: {p.accent};
        selection-color: {p.accent_text};
    }}

    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{
        border: 1.5px solid {p.accent};
    }}

    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}

    QComboBox QAbstractItemView {{
        background-color: {p.surface};
        color: {p.ink};
        border: 1px solid {p.border};
        selection-background-color: {p.accent_container};
        selection-color: {p.accent};
    }}

    QTabWidget::pane {{
        border: none;
        background-color: {p.bg};
    }}

    QTabBar::tab {{
        background-color: {p.surface};
        color: {p.ink_secondary};
        border: 1px solid {p.border};
        border-bottom: none;
        border-top-left-radius: 9px;
        border-top-right-radius: 9px;
        padding: 7px 14px;
        margin-right: 3px;
        min-width: 110px;
        max-width: 260px;
    }}

    QTabBar::tab:selected {{
        background-color: {p.bg};
        color: {p.accent};
        border-color: {p.accent};
        font-weight: 700;
    }}

    QTabBar::tab:hover:!selected {{
        background-color: {p.surface_alt};
        color: {p.ink};
    }}

    QListWidget, QTreeWidget {{
        background-color: transparent;
        color: {p.ink};
        border: none;
        outline: none;
    }}

    QListWidget::item, QTreeWidget::item {{
        padding: 6px 10px;
        border-radius: 7px;
        margin: 1px 4px;
    }}

    QListWidget::item:hover, QTreeWidget::item:hover {{
        background-color: {p.surface_alt};
    }}

    QListWidget::item:selected, QTreeWidget::item:selected {{
        background-color: {p.accent_container};
        color: {p.accent};
        font-weight: 600;
    }}

    QTableWidget {{
        background-color: {p.bg};
        alternate-background-color: {p.surface};
        color: {p.ink};
        gridline-color: {p.border};
        border: none;
        selection-background-color: {p.accent_container};
        selection-color: {p.accent};
    }}

    QHeaderView::section {{
        background-color: {p.surface};
        color: {p.accent};
        border: none;
        border-bottom: 1px solid {p.border};
        border-right: 1px solid {p.border};
        padding: 7px 10px;
        font-weight: 700;
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}

    QScrollBar::handle:vertical {{
        background: {p.border};
        border-radius: 5px;
        min-height: 28px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: {p.accent};
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}

    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 2px;
    }}

    QScrollBar::handle:horizontal {{
        background: {p.border};
        border-radius: 5px;
        min-width: 28px;
    }}

    QScrollBar::handle:horizontal:hover {{
        background: {p.accent};
    }}

    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}

    QSlider::groove:horizontal {{
        height: 5px;
        background: {p.border};
        border-radius: 3px;
    }}

    QSlider::handle:horizontal {{
        background: {p.accent};
        width: 14px;
        height: 14px;
        margin: -5px 0;
        border-radius: 7px;
    }}

    QProgressBar {{
        background-color: {p.surface_alt};
        border: none;
        border-radius: 3px;
        height: 6px;
        text-align: center;
    }}

    QProgressBar::chunk {{
        background-color: {p.accent};
        border-radius: 3px;
    }}

    QSplitter::handle {{
        background-color: {p.border};
        width: 2px;
        height: 2px;
    }}

    QSplitter::handle:hover {{
        background-color: {p.accent};
    }}

    QMenu {{
        background-color: {p.surface};
        color: {p.ink};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 5px;
    }}

    QMenu::item {{
        padding: 6px 18px;
        border-radius: 5px;
    }}

    QMenu::item:selected {{
        background-color: {p.accent_container};
        color: {p.accent};
    }}

    QMenuBar {{
        background-color: {p.surface};
        color: {p.ink};
        border-bottom: 1px solid {p.border};
    }}

    QMenuBar::item:selected {{
        background-color: {p.accent_container};
        color: {p.accent};
    }}

    QStatusBar {{
        background-color: {p.surface};
        color: {p.ink_secondary};
        border-top: 1px solid {p.border};
    }}

    QGroupBox {{
        border: 1px solid {p.border};
        border-radius: 10px;
        margin-top: 12px;
        padding: 12px;
        font-weight: 700;
        color: {p.accent};
    }}

    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 6px;
    }}

    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1px solid {p.border};
        background: {p.surface_alt};
    }}

    QCheckBox::indicator:checked {{
        background: {p.accent};
        border-color: {p.accent};
    }}
    """


def build_reader_html_document(
    body_html: str,
    palette: ThemePalette,
    settings: dict[str, Any],
    *,
    paginated: bool | None = None,
) -> str:
    """Wrap reflowable chapter HTML in a luxurious editorial page with true pagination or scroll."""
    font_family = settings.get("reader_font_family", "Georgia")
    font_size = int(settings.get("reader_font_size", 18))
    line_height = float(settings.get("reader_line_height", 1.65))
    margin_h = int(settings.get("reader_margin_h", 64))
    max_width = int(settings.get("reader_max_width", 860))
    align = settings.get("reader_text_align", "justify")
    p_spacing = int(settings.get("reader_paragraph_spacing", 12))
    indent = "1.6em" if settings.get("reader_first_line_indent", False) else "0"
    warm = int(settings.get("reader_warm_filter", 0))
    use_paginated = bool(settings.get("reader_paginated", True)) if paginated is None else bool(paginated)
    warm_overlay = (
        f"body::after {{ content: ''; position: fixed; inset: 0; pointer-events: none; "
        f"background: rgba(255, 168, 60, {warm / 180.0:.3f}); z-index: 9999; }}"
        if warm > 0
        else ""
    )

    layout_css = (
        f"""
        html, body {{
          height: 100%;
          width: 100%;
          overflow: hidden;
        }}
        #agora-viewport {{
          position: fixed;
          inset: 0;
          overflow: hidden;
          box-sizing: border-box;
          display: flex;
          justify-content: center;
          align-items: stretch;
        }}
        #agora-frame {{
          width: min(100vw, {max_width + margin_h * 2}px);
          height: 100vh;
          overflow: hidden;
          box-sizing: border-box;
          padding: 28px {margin_h}px 32px {margin_h}px;
        }}
        .agora-page {{
          height: calc(100vh - 60px);
          column-fill: auto;
          column-gap: {max(48, margin_h * 2)}px;
          column-width: calc(min(100vw, {max_width + margin_h * 2}px) - {margin_h * 2}px);
          text-align: {align};
          word-wrap: break-word;
          overflow-wrap: break-word;
          transition: transform 140ms ease-out;
          will-change: transform;
        }}
        img {{
          max-width: 100%;
          max-height: calc(100vh - 96px);
          width: auto;
          height: auto;
          object-fit: contain;
          display: block;
          margin: 12px auto;
          border-radius: 6px;
          break-inside: avoid;
        }}
        h1, h2, h3, h4 {{
          break-after: avoid;
        }}
        """
        if use_paginated
        else f"""
        .agora-page {{
          max-width: {max_width}px;
          margin: 0 auto;
          padding: 36px {margin_h}px 72px {margin_h}px;
          text-align: {align};
          word-wrap: break-word;
          overflow-wrap: break-word;
        }}
        img {{
          max-width: 100%;
          height: auto;
          display: block;
          margin: 16px auto;
          border-radius: 6px;
        }}
        """
    )

    mode_flag = "true" if use_paginated else "false"
    gap_px = max(48, margin_h * 2)

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8"/>
<title>AGORA_READY</title>
<style>
  html, body {{
    margin: 0;
    padding: 0;
    background-color: {palette.bg};
    color: {palette.ink};
    font-family: "{font_family}", Georgia, "Times New Roman", serif;
    font-size: {font_size}px;
    line-height: {line_height};
    -webkit-font-smoothing: antialiased;
  }}
  {warm_overlay}
  {layout_css}
  h1, h2, h3, h4 {{
    color: {palette.accent};
    font-family: "{font_family}", Georgia, serif;
    text-align: left;
    line-height: 1.3;
    margin-top: 1.2em;
    margin-bottom: 0.55em;
  }}
  h1 {{ font-size: 1.65em; border-bottom: 1px solid {palette.border}; padding-bottom: 0.28em; }}
  h2 {{ font-size: 1.32em; }}
  h3 {{ font-size: 1.12em; }}
  p {{
    margin-top: 0;
    margin-bottom: {p_spacing}px;
    text-indent: {indent};
  }}
  a {{
    color: {palette.accent};
    text-decoration: underline;
  }}
  blockquote {{
    border-left: 3px solid {palette.accent};
    background-color: {palette.surface};
    padding: 10px 18px;
    margin: 16px 0;
    border-radius: 0 8px 8px 0;
    font-style: italic;
    color: {palette.ink};
    break-inside: avoid;
  }}
  pre, code {{
    font-family: "Cascadia Code", Consolas, "Courier New", monospace;
    background-color: {palette.surface};
    border: 1px solid {palette.border};
    border-radius: 6px;
  }}
  code {{
    padding: 1px 5px;
    font-size: 0.88em;
  }}
  pre {{
    padding: 14px;
    overflow-x: auto;
    text-align: left;
    line-height: 1.45;
  }}
  .table-wrap {{
    overflow-x: auto;
    margin: 14px 0;
  }}
  table.agora-table, table {{
    border-collapse: collapse;
    width: 100%;
    margin: 14px 0;
    font-size: 0.9em;
    text-align: left;
  }}
  th, td {{
    border: 1px solid {palette.border};
    padding: 7px 10px;
  }}
  th {{
    background-color: {palette.surface_alt};
    color: {palette.accent};
    font-weight: 700;
  }}
  .slide-card {{
    background-color: {palette.surface};
    border: 1px solid {palette.border};
    border-top: 4px solid {palette.accent};
    border-radius: 12px;
    padding: 28px 34px;
    margin: 16px 0;
    box-shadow: 0 6px 20px rgba(0, 0, 0, 0.16);
  }}
  b.bionic {{
    font-weight: 700;
  }}
  ::selection {{
    background-color: {palette.accent};
    color: {palette.accent_text};
  }}
</style>
</head>
<body>
  <div id="agora-viewport">
    <div id="agora-frame">
      <article id="agora-page" class="agora-page">
        {body_html}
      </article>
    </div>
  </div>
<script>
(function() {{
  const PAGINATED = {mode_flag};
  const GAP = {gap_px};
  const pageEl = document.getElementById('agora-page');
  const frameEl = document.getElementById('agora-frame');
  let curPage = 0;
  let totalPages = 1;
  let wheelLock = false;
  let lastNavAt = 0;

  function canNav() {{
    const now = Date.now();
    if (now - lastNavAt < 110) return false;
    lastNavAt = now;
    return true;
  }}

  function colWidth() {{
    if (!frameEl) return Math.floor(Math.max(300, window.innerWidth - 64));
    const cs = window.getComputedStyle(frameEl);
    const padL = parseFloat(cs.paddingLeft) || 0;
    const padR = parseFloat(cs.paddingRight) || 0;
    return Math.floor(Math.max(200, frameEl.clientWidth - padL - padR));
  }}

  function stride() {{
    return colWidth() + GAP;
  }}

  function recalc(preserveRatio) {{
    if (!PAGINATED) {{
      const vh = Math.max(1, window.innerHeight);
      const docH = Math.max(vh, document.documentElement.scrollHeight);
      totalPages = Math.max(1, Math.ceil(docH / vh));
      curPage = Math.min(totalPages - 1, Math.floor((window.scrollY + 10) / vh));
      notifyState();
      return;
    }}
    const ratio = totalPages > 1 ? curPage / (totalPages - 1) : 0;
    const cw = colWidth();
    const s = cw + GAP;
    pageEl.style.width = cw + 'px';
    pageEl.style.columnWidth = cw + 'px';
    pageEl.style.columnGap = GAP + 'px';
    const sw = pageEl.scrollWidth;
    totalPages = Math.max(1, Math.round((sw + GAP) / s));
    if (preserveRatio) {{
      curPage = Math.round(ratio * (totalPages - 1));
    }}
    curPage = Math.max(0, Math.min(curPage, totalPages - 1));
    applyTransform();
  }}

  function applyTransform() {{
    if (PAGINATED) {{
      const s = stride();
      pageEl.style.transform = 'translateX(' + (-curPage * s) + 'px)';
    }}
    notifyState();
  }}

  function notifyState() {{
    document.title = 'AGORA_STATE:' + curPage + ':' + totalPages + ':' + Date.now();
  }}

  function goToPage(idx) {{
    if (idx < 0) {{
      curPage = Math.max(0, totalPages - 1);
    }} else {{
      curPage = Math.max(0, Math.min(idx, totalPages - 1));
    }}
    if (PAGINATED) {{
      applyTransform();
    }} else {{
      window.scrollTo({{ top: curPage * window.innerHeight * 0.9, behavior: 'instant' }});
      notifyState();
    }}
    return {{ page: curPage, total: totalPages }};
  }}

  function nextPage() {{
    if (!canNav()) return {{ moved: true, page: curPage, total: totalPages }};
    if (!PAGINATED) {{
      const maxY = document.documentElement.scrollHeight - window.innerHeight;
      if (window.scrollY < maxY - 12) {{
        window.scrollBy({{ top: Math.round(window.innerHeight * 0.88), behavior: 'smooth' }});
        setTimeout(() => recalc(false), 180);
        return {{ moved: true, page: curPage, total: totalPages }};
      }}
      document.title = 'AGORA_NEXT:' + Date.now();
      return {{ moved: false, page: curPage, total: totalPages }};
    }}
    if (curPage < totalPages - 1) {{
      curPage += 1;
      applyTransform();
      return {{ moved: true, page: curPage, total: totalPages }};
    }}
    document.title = 'AGORA_NEXT:' + Date.now();
    return {{ moved: false, page: curPage, total: totalPages }};
  }}

  function prevPage() {{
    if (!canNav()) return {{ moved: true, page: curPage, total: totalPages }};
    if (!PAGINATED) {{
      if (window.scrollY > 12) {{
        window.scrollBy({{ top: -Math.round(window.innerHeight * 0.88), behavior: 'smooth' }});
        setTimeout(() => recalc(false), 180);
        return {{ moved: true, page: curPage, total: totalPages }};
      }}
      document.title = 'AGORA_PREV:' + Date.now();
      return {{ moved: false, page: curPage, total: totalPages }};
    }}
    if (curPage > 0) {{
      curPage -= 1;
      applyTransform();
      return {{ moved: true, page: curPage, total: totalPages }};
    }}
    document.title = 'AGORA_PREV:' + Date.now();
    return {{ moved: false, page: curPage, total: totalPages }};
  }}

  function goToAnchor(anchorId) {{
    if (!anchorId) return;
    const el = document.getElementById(anchorId) || document.querySelector('[name="' + CSS.escape(anchorId) + '"]');
    if (!el) return;
    if (!PAGINATED) {{
      el.scrollIntoView({{ behavior: 'instant', block: 'start' }});
      recalc(false);
      return;
    }}
    // Reset transform to measure real column offset of target element
    pageEl.style.transition = 'none';
    pageEl.style.transform = 'translateX(0px)';
    const baseLeft = pageEl.getBoundingClientRect().left;
    const elLeft = el.getBoundingClientRect().left;
    const relX = Math.max(0, elLeft - baseLeft);
    const s = stride();
    curPage = Math.max(0, Math.min(totalPages - 1, Math.floor((relX + 4) / s)));
    pageEl.style.transform = 'translateX(' + (-curPage * s) + 'px)';
    requestAnimationFrame(() => {{ pageEl.style.transition = 'transform 140ms ease-out'; }});
    notifyState();
  }}

  window.__agora = {{
    recalc,
    goToPage,
    nextPage,
    prevPage,
    goToAnchor,
    getState: () => ({{ page: curPage, total: totalPages, paginated: PAGINATED }})
  }};

  window.addEventListener('resize', () => recalc(true));
  window.addEventListener('load', () => setTimeout(() => recalc(false), 40));

  // Mouse wheel page turning in Paginated mode
  if (PAGINATED) {{
    window.addEventListener('wheel', (e) => {{
      if (e.ctrlKey) return;
      e.preventDefault();
      if (wheelLock) return;
      wheelLock = true;
      if (e.deltaY > 0 || e.deltaX > 0) nextPage();
      else if (e.deltaY < 0 || e.deltaX < 0) prevPage();
      setTimeout(() => {{ wheelLock = false; }}, 140);
    }}, {{ passive: false }});
  }} else {{
    window.addEventListener('scroll', () => recalc(false), {{ passive: true }});
  }}

  // Keyboard navigation inside WebEngine focus
  window.addEventListener('keydown', (e) => {{
    if (e.key === 'ArrowRight' || e.key === 'PageDown' || (e.key === ' ' && !e.shiftKey)) {{
      e.preventDefault();
      nextPage();
    }} else if (e.key === 'ArrowLeft' || e.key === 'PageUp' || (e.key === ' ' && e.shiftKey)) {{
      e.preventDefault();
      prevPage();
    }}
  }});

  // Initial layout calculation
  setTimeout(() => recalc(false), 20);
}})();
</script>
</body>
</html>"""
