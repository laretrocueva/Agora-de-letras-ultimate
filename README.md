# Ágora de Letras Ultimate (Windows)

> **Biblioteca universal y lector profesional para PC estilo Calibre.**  
> **Design by Plodi** · 100% local, sin duplicar tus archivos y compatible con **Ágora de Letras Android**.

---

## Características principales

### Biblioteca híbrida estilo Calibre (sin duplicación)
- **Vinculación directa de carpetas:** indexa tus libros, cómics y documentos desde su ubicación real en tu PC sin copiar ni duplicar archivos.
- **Importación directa de Calibre:** lee el archivo `metadata.db` de cualquier biblioteca de Calibre existente trayendo portadas, autores, sagas, etiquetas, sinopsis y valoraciones.
- **Dos vistas profesionales:** Cuadrícula editorial de portadas (con portadas generadas en azul marino y oro para archivos sin carátula) y Tabla estilo Calibre + Panel Inspector derecho.
- **Organización total:** Estanterías personalizadas, Sagas/Series, Autores, Favoritos, Leyendo, Terminados, búsqueda instantánea (`Ctrl+K`) y detector de duplicados.

### Soporte universal multiformato
- **Libros electrónicos (eBooks):** `EPUB` (2 y 3 con imágenes embebidas), `MOBI`, `AZW`, `AZW3/KF8`, `PRC`, `FB2`, `FB2.ZIP`.
- **Cómics y Manga Pro:** `CBR` (RAR4/RAR5), `CBZ` (ZIP), `CB7` (7-Zip), `CBT` (TAR) y carpetas de imágenes — con **Doble Página**, **Modo Manga (Derecha → Izquierda RTL)**, zoom suave (`Ctrl + Rueda`), rotación, ajuste de brillo/contraste/gamma/nitidez y **Modo Noche Invertido**.
- **PDF y maquetación fija:** `PDF`, `XPS`, `OXPS`, `SVG` con índice nativo, búsqueda de texto completo y extracción de citas.
- **Documentos de oficina y texto:** `DOCX`, `ODT`, `ODS`, `ODP`, `RTF`, `XLSX`, `CSV`, `TSV`, `PPTX`, `Markdown (.md)`, `HTML`, `TXT`, `XML`, `JSON`, `YAML` y código fuente resaltado.
- **Conversor integrado:** detecta automáticamente `ebook-convert.exe` si tienes Calibre instalado para convertir formatos y abrir archivos heredados (`CHM`, `DJVU`, `LIT`, `PDB`, `DOC`).

### Especial para PC: Multipestaña + Vista Dividida
- **Múltiples libros/documentos abiertos a la vez** en pestañas con restauración de sesión.
- **Vista Dividida en 1 clic:**
  - **Modo Cuaderno de Estudio:** libro a la izquierda + subrayados en 4 colores, marcadores clicables y bloc de notas Markdown a la derecha (exportable a `.md`).
  - **Modo 2º Documento:** abre dos libros, PDFs o cómics lado a lado dentro de la misma pestaña.

### Identidad oficial y personalización total
- **5 temas oficiales de Ágora de Letras:** *Ágora Noche (Azul Marino & Oro)*, *Papel Editorial Claro*, *Sepia Clásico*, *AMOLED Obsidiana* y *Tinta E-Ink*.
- **Tipografía editorial:** fuente, tamaño, interlineado, márgenes, ancho de columna, sangría, filtro cálido nocturno y **Lectura Biónica**.
- **Puente con Ágora de Letras Android:** importa y exporta copias de seguridad JSON v3 compatibles + importador de `My Clippings.txt` de Kindle + panel **Ágora Wrapped**.

---

## Instalación rápida para usuarios (Windows 10 / 11 · 64 bits)

1. Descarga el archivo **`AgoraDeLetrasUltimate-v1.0.1-Setup.exe`** desde la sección **Releases** de este repositorio de GitHub.
2. Haz doble clic en el instalador *(si Windows SmartScreen muestra un aviso porque es software independiente sin firma comercial, pulsa **Más información → Ejecutar de todas formas**)*.
3. Sigue el asistente en español: elige si deseas acceso directo en el Escritorio y asociar formatos `.epub` / `.cbr` / `.cbz`.
4. ¡Listo! Abre **Ágora de Letras Ultimate**, pulsa **`📂 Carpeta`** (o **`🏛️ Calibre`**) y disfruta sin duplicar tus archivos.

---

## Compilación desde el código fuente

1. Instala dependencias en `.venv`:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller
   ```
2. Ejecuta directamente desde fuente (o doble clic en `Abrir_Agora_Ultimate.bat`):
   ```powershell
   .\.venv\Scripts\python.exe run_agora.py
   ```
3. Genera el ejecutable independiente `.exe` y el instalador **`releases\AgoraDeLetrasUltimate-v1.0.1-Setup.exe`** en un solo paso (requiere [Inno Setup 6](https://jrsoftware.org/isinfo.php)):
   ```powershell
   .\build_installer.ps1
   ```

---

*Creado con cariño por **Design by Plodi**.*
