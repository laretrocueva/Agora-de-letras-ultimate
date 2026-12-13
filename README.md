# Ágora de Letras Ultimate v2.0 (Windows · macOS · Linux)

> **Biblioteca universal y lector profesional para escritorio estilo Calibre — Edición v2.0 Ultimate.**  
> **Design by Plodi** · 100% local, sin duplicar tus archivos y conectado directamente con **Ágora de Letras Android**.

---

## Novedades y características de v2.0

### Biblioteca híbrida Calibre Pro (sin duplicación)
- **Vinculación directa de carpetas:** indexa tus libros, cómics y documentos en su ubicación real sin copiar ni duplicar archivos.
- **Importación directa de Calibre (`metadata.db`):** trae portadas, autores, sagas, etiquetas, sinopsis y valoraciones.
- **Buscador Global FTS5 (`Ctrl+Shift+F`):** busca cualquier frase o personaje dentro del texto completo de **todos tus libros** y salta directo al capítulo exacto.
- **Descargador de portadas HD y metadatos online:** completa fichas desde **Google Books** y **OpenLibrary** (individual o por lotes), además de edición masiva de sagas/etiquetas y conversión por lotes.
- **Estanterías privadas con PIN 🔒** y **Paleta de Comandos rápida (`Ctrl+P`)** estilo VS Code / Obsidian.

### Soporte universal multiformato
- **eBooks:** `EPUB` (2 y 3 con TOC real, anclajes `#id` e imágenes), `MOBI`, `AZW`, `AZW3/KF8`, `PRC`, `FB2`, `FB2.ZIP`.
- **Cómics y Manga Pro v2:** `CBR` (RAR4/RAR5), `CBZ`, `CB7`, `CBT` y carpetas de imágenes — con **Doble Página**, **Modo Manga (RTL)**, **Lupa circular interactiva 2.4x**, **Auto-recorte de márgenes blancos**, **Tira de miniaturas**, zoom (`Ctrl + Rueda`), rotación, brillo/contraste/gamma/nitidez y **Modo Noche Invertido**.
- **PDF y maquetación fija:** `PDF`, `XPS`, `OXPS`, `SVG` con índice nativo, búsqueda y extracción de texto.
- **Documentos de oficina y texto:** `DOCX`, `ODT`, `ODS`, `ODP`, `RTF`, `XLSX`, `CSV`, `TSV`, `PPTX`, `Markdown (.md)`, `HTML`, `TXT`, `XML`, `JSON`, `YAML`, código resaltado + puente `ebook-convert` de Calibre para heredados (`CHM`, `DJVU`, `LIT`, `PDB`, `DOC`).

### Lector Editorial v2 (Multipestaña + Vista Dividida)
- **3 modos de maquetación:** **1 Página Paginada**, **Libro Abierto (2 páginas enfrentadas con sombra de lomo)** y **Scroll Continuo**.
- **Subrayado visual persistente + barra flotante al seleccionar texto:** subraya en 4 colores (queda pintado en el libro), **Traductor instantáneo**, **RAE**, **Wikipedia** y **Tarjeta PNG HD de cita**.
- **IA sin spoilers (offline o Gemini 2.5 Flash):** **«Hasta aquí»**, **«X-Ray» de personajes** y **Podcast Resumen (Sofía y Mateo)** analizando únicamente hasta tu capítulo actual.
- **Estudio de Audio y Enfoque:** **Audiolibro TTS** (voces neurales Microsoft + modo 100% offline Windows), **Mezclador de sonidos ambiente 100% offline** (Lluvia, Chimenea, Bosque, Biblioteca) y **Reloj Pomodoro**.
- **2º Documento en paralelo:** abre dos libros, PDFs o cómics lado a lado dentro de la misma pestaña.

### Ecosistema Plodi (PC ↔ Android / Kindle / Kobo)
- **Servidor Wi-Fi + Catálogo OPDS 1.2 con código QR:** comparte tu biblioteca y sincroniza copias JSON v3 con **Ágora de Letras Android** sin cables.
- **Transferencia USB a Kindle / Kobo / Boox** (con conversión automática EPUB → AZW3 opcional) + **WebDAV / KOReader Sync** + **Kindle `My Clippings.txt`**.
- **Tarjetas PNG HD (`1080×1350`)** de citas y **Ágora Wrapped** + **Comprobador automático de actualizaciones** desde GitHub Releases.

---

## Instalación rápida para usuarios (Windows · macOS · Linux)

Descarga el instalador para tu sistema desde la sección **[Releases](https://github.com/laretrocueva/Agora-de-letras-ultimate/releases/latest)**:

### 🪟 Windows (10 / 11 · 64 bits)
1. Descarga **`AgoraDeLetrasUltimate-v2.0.0-Setup.exe`** y ejecútalo.
2. Si Windows SmartScreen muestra un aviso por software independiente, pulsa **Más información → Ejecutar de todas formas**.

### 🍎 macOS (Apple Silicon M1 / M2 / M3 / M4)
1. Descarga **`AgoraDeLetrasUltimate-v2.0.0-macOS-AppleSilicon.dmg`**, ábrelo y arrastra **Ágora de Letras Ultimate** a la carpeta **Aplicaciones**.
2. La primera vez, si macOS Gatekeeper indica desarrollador no verificado, haz **clic derecho → Abrir** (o en *Ajustes del Sistema → Privacidad y Seguridad → Abrir igualmente*).

### 🐧 Linux (x86_64)
- **Ubuntu / Debian / Linux Mint / Pop!_OS:** descarga **`AgoraDeLetrasUltimate-v2.0.0-Linux-x86_64.deb`** e instala con:
  ```bash
  sudo apt install ./AgoraDeLetrasUltimate-v2.0.0-Linux-x86_64.deb
  ```
- **Fedora / Arch / openSUSE / cualquier distro:** descarga **`AgoraDeLetrasUltimate-v2.0.0-Linux-x86_64.tar.gz`**, descomprímelo y ejecuta `./install_desktop_entry.sh` (o abre `./AgoraDeLetrasUltimate`).

---

## Compilación desde el código fuente

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller
.\.venv\Scripts\python.exe run_agora.py
```

Para generar el `.exe` independiente y el instalador **`releases\AgoraDeLetrasUltimate-v2.0.0-Setup.exe`** en un solo comando (requiere Inno Setup 6):

```powershell
.\build_installer.ps1
```

---

*Creado con cariño por **Design by Plodi**.*
