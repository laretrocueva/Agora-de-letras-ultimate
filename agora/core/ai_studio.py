"""Spoiler-Free AI Study Assistant («Hasta aquí», «X-Ray», Podcast Sofía & Mateo) + Instant Translator.

Works 100% offline with smart extractive analysis AND seamlessly upgrades to Gemini 2.5 Flash
when the user adds their free Google AI Studio key in Settings.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from collections import Counter

from bs4 import BeautifulSoup

from ..engines.base import BaseEngine


SPANISH_STOP_CAPS = {
    "El", "La", "Los", "Las", "Un", "Una", "Unos", "Unas", "De", "Del", "Al", "En", "Por",
    "Para", "Con", "Sin", "Sobre", "Pero", "Porque", "Cuando", "Donde", "Como", "Que", "Qué",
    "Quien", "Quién", "Capítulo", "Capitulo", "Prólogo", "Prologo", "Parte", "Sección",
    "Seccion", "Índice", "Indice", "Dedicatoria", "Sin", "Más", "Mas", "Todo", "Todos",
    "Esta", "Este", "Estos", "Estas", "Esa", "Ese", "Esos", "Esas", "Aquí", "Aqui", "Allí",
    "Entonces", "Después", "Despues", "Antes", "Aunque", "Mientras", "Hasta", "Desde",
    "Si", "Sí", "No", "Yo", "Tú", "Él", "Ella", "Nosotros", "Ellos", "Ellas", "Mi", "Su",
    "The", "And", "But", "For", "With", "From", "Chapter", "Part", "This", "That", "When",
}


def collect_text_up_to_chapter(engine: BaseEngine, max_chapter_index: int, max_chars: int = 32_000) -> str:
    """Strictly collect text ONLY from chapters 0..max_chapter_index (ZERO spoilers!)."""
    parts: list[str] = []
    total = 0
    if engine.mode == "reflowable":
        limit = min(engine.get_chapter_count() - 1, max(0, max_chapter_index))
        for i in range(limit + 1):
            raw = engine.get_chapter_html(i)
            plain = BeautifulSoup(raw, "html.parser").get_text(" ", strip=True)
            if not plain:
                continue
            header = f"\n=== {engine.get_chapter_title(i)} ===\n"
            parts.append(header + plain)
            total += len(plain)
            if total > max_chars:
                break
    else:
        limit = min(engine.get_page_count() - 1, max(0, max_chapter_index))
        for p in range(limit + 1):
            txt = engine.get_page_text(p).strip()
            if txt:
                parts.append(f"\n=== Página {p + 1} ===\n{txt}")
                total += len(txt)
                if total > max_chars:
                    break
    combined = "\n".join(parts)
    # Keep the most recent portion if book is very long
    return combined[-max_chars:] if len(combined) > max_chars else combined


def _call_gemini(api_key: str, prompt: str, timeout: int = 30) -> str:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.5-flash:generateContent?key={urllib.parse.quote(api_key.strip())}"
    )
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.6, "maxOutputTokens": 1200},
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    candidates = data.get("candidates") or []
    if candidates:
        parts = candidates[0].get("content", {}).get("parts", [])
        return "\n".join(str(p.get("text", "")) for p in parts).strip()
    return ""


def generate_hasta_aqui_summary(
    engine: BaseEngine,
    current_index: int,
    *,
    gemini_api_key: str = "",
) -> str:
    """Spoiler-free 'Previously on...' summary up to current_index."""
    text = collect_text_up_to_chapter(engine, current_index)
    if not text.strip():
        return "No hay texto legible hasta este punto para resumir."

    if gemini_api_key.strip():
        try:
            prompt = (
                f"Eres el asistente editorial de Ágora de Letras Ultimate. Resume en español, de forma clara "
                f"y atractiva (en 5-8 viñetas), lo ocurrido hasta aquí en '{engine.metadata.title}' "
                f"(de {engine.metadata.author}). REGLA ESTRICTA: usa EXCLUSIVAMENTE el texto proporcionado "
                f"para evitar cualquier spoiler de capítulos futuros.\n\nTEXTO LEÍDO HASTA AQUÍ:\n{text}"
            )
            ans = _call_gemini(gemini_api_key, prompt)
            if ans:
                return f"✨ Resumen «Hasta aquí» (Gemini 2.5 Flash · Sin spoilers)\n\n{ans}"
        except Exception:
            pass

    # 100% Offline Extractive Summary
    sections = [s.strip() for s in text.split("===") if s.strip()]
    bullets: list[str] = []
    for i in range(0, len(sections), 2):
        heading = sections[i][:60]
        body = sections[i + 1] if i + 1 < len(sections) else ""
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if len(s.strip()) > 45]
        if sents:
            sample = sents[0]
            if len(sents) > 3:
                sample += " " + sents[len(sents) // 2]
            bullets.append(f"• {heading}: {sample[:280]}")
    if not bullets:
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 40]
        bullets = [f"• {s[:240]}" for s in sents[:6]]
    return (
        f"📖 «Hasta aquí» — {engine.metadata.title} (Modo Offline · Sin spoilers)\n\n"
        + "\n\n".join(bullets[-8:])
        + "\n\n💡 Consejo: añade tu clave gratuita de Google AI Studio en Ajustes para resúmenes narrativos con Gemini 2.5 Flash."
    )


def generate_xray_characters(
    engine: BaseEngine,
    current_index: int,
    *,
    gemini_api_key: str = "",
) -> str:
    """Spoiler-free X-Ray character & entity explorer strictly up to current_index."""
    text = collect_text_up_to_chapter(engine, current_index)
    if not text.strip():
        return "No se encontró texto legible hasta este punto."

    if gemini_api_key.strip():
        try:
            prompt = (
                f"Crea una guía «X-Ray» en español de los personajes y lugares principales aparecidos "
                f"HASTA AQUÍ en '{engine.metadata.title}'. Para cada uno indica en 1-2 frases quién es y su rol "
                f"basándote ÚNICAMENTE en el texto adjunto (cero spoilers).\n\nTEXTO:\n{text}"
            )
            ans = _call_gemini(gemini_api_key, prompt)
            if ans:
                return f"🔎 X-Ray sin spoilers (Gemini 2.5 Flash)\n\n{ans}"
        except Exception:
            pass

    # 100% Offline Proper-Noun Character & Place Detector
    # Find capitalized words occurring mid-sentence (after lowercase word or comma)
    matches = re.findall(r"(?<=[a-zà-ÿ,;:]\s)([A-ZÁÉÍÓÚÑ][a-zà-ÿ]{2,}(?:\s[A-ZÁÉÍÓÚÑ][a-zà-ÿ]{2,})?)", text)
    counts = Counter(m for m in matches if m not in SPANISH_STOP_CAPS and m.split()[0] not in SPANISH_STOP_CAPS)
    top = counts.most_common(12)
    if not top:
        return "No se detectaron nombres propios recurrentes hasta este capítulo."

    lines = [f"🔎 X-Ray de Personajes y Lugares — {engine.metadata.title} (Offline · Sin spoilers)\n"]
    sents = re.split(r"(?<=[.!?])\s+", text)
    for name, freq in top:
        context = next((s.strip() for s in sents if name in s and 35 < len(s) < 260), "")
        lines.append(f"• {name} ({freq} menciones)")
        if context:
            lines.append(f"  «{context[:190]}»")
    return "\n".join(lines)


def generate_podcast_script(
    engine: BaseEngine,
    current_index: int,
    *,
    gemini_api_key: str = "",
) -> str:
    """Generate a two-voice literary podcast script (Sofía & Mateo) strictly up to current_index."""
    text = collect_text_up_to_chapter(engine, current_index)
    if not text.strip():
        return "No hay contenido suficiente para generar la tertulia."

    if gemini_api_key.strip():
        try:
            prompt = (
                f"Escribe un guion breve y ameno de podcast literario en español entre SOFÍA y MATEO "
                f"comentando lo leído hasta ahora de '{engine.metadata.title}' ({engine.metadata.author}). "
                f"Máximo 10 intervenciones alternando 'SOFÍA:' y 'MATEO:'. Sin spoilers posteriores al texto.\n\nTEXTO:\n{text}"
            )
            ans = _call_gemini(gemini_api_key, prompt)
            if ans:
                return f"🎙️ Podcast Ágora — Sofía y Mateo (Gemini 2.5 Flash)\n\n{ans}"
        except Exception:
            pass

    # 100% Offline Podcast Script Synthesis
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if 50 < len(s.strip()) < 220]
    q1 = sents[0] if len(sents) > 0 else "Un comienzo lleno de atmósfera y detalle."
    q2 = sents[len(sents) // 2] if len(sents) > 2 else "La trama avanza marcando el tono de la obra."
    q3 = sents[-1] if len(sents) > 4 else "Queda todo abierto para el siguiente tramo de la lectura."
    ch_lbl = engine.get_chapter_title(current_index) if engine.mode == "reflowable" else f"Página {current_index + 1}"

    return (
        f"🎙️ Podcast Resumen — Sofía y Mateo (Modo Offline · Sin spoilers)\n\n"
        f"SOFÍA: ¡Bienvenidos a la tertulia de Ágora de Letras! Hoy comentamos «{engine.metadata.title}», "
        f"de {engine.metadata.author}, justo hasta «{ch_lbl}» y sin ningún spoiler.\n\n"
        f"MATEO: Me encanta esta parte, Sofía. Fíjate cómo arranca el tono del relato: «{q1}».\n\n"
        f"SOFÍA: Totalmente. Y a medida que avanzamos, uno de los momentos clave que nos deja pensando es este: «{q2}».\n\n"
        f"MATEO: Exacto, ahí se nota muy bien la intención del autor. Además, justo antes de donde hemos parado, "
        f"la historia nos deja con esta idea: «{q3}».\n\n"
        f"SOFÍA: ¡Qué buen punto para retomar la lectura! Puedes pulsar 'Escuchar' abajo para oír esta tertulia en voz alta."
    )


def translate_text_instant(text: str, target_lang: str = "es", timeout: int = 8) -> str:
    """Translate selected quote/word using MyMemory public API (zero key needed)."""
    clean = " ".join(text.split())[:480]
    if not clean:
        return ""
    src_lang = "en" if target_lang == "es" else "es"
    try:
        url = (
            "https://api.mymemory.translated.net/get?"
            + urllib.parse.urlencode({"q": clean, "langpair": f"{src_lang}|{target_lang}"})
        )
        req = urllib.request.Request(url, headers={"User-Agent": "AgoraDeLetrasUltimate/2.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        translated = str(data.get("responseData", {}).get("translatedText", "")).strip()
        return translated or "No se pudo obtener traducción."
    except Exception as exc:
        return f"Traducción no disponible sin conexión ({exc})"
