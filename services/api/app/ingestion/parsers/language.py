"""Detección ligera de idioma por frecuencia de palabras comunes.

Heurística sin dependencias para el metadato `language` (Fase 2). No pretende
sustituir a un detector completo: devuelve "es"/"en" cuando hay señal clara y
None cuando el texto es corto o ambiguo.
"""

from __future__ import annotations

import re

_WORD_RE = re.compile(r"[a-záéíóúüñ]+")

_STOPWORDS: dict[str, set[str]] = {
    "es": {"de", "la", "el", "los", "las", "que", "en", "y", "una", "por", "con",
           "para", "es", "su", "como", "este", "son", "donde", "muy", "sobre"},
    "en": {"the", "of", "and", "to", "in", "is", "that", "for", "with", "are",
           "this", "be", "as", "by", "it", "or", "an", "on", "from", "which"},
}


def detect_language(text: str) -> str | None:
    """Devuelve "es"/"en" si la frecuencia lo justifica; None en caso contrario."""
    words = _WORD_RE.findall(text.lower())
    if len(words) < 40:
        return None
    total = len(words)
    best_lang, best_score, second = None, 0.0, 0.0
    for lang, stopwords in _STOPWORDS.items():
        score = sum(1 for w in words if w in stopwords) / total
        if score > best_score:
            second, best_score, best_lang = best_score, score, lang
        elif score > second:
            second = score
    if best_lang and best_score >= 0.05 and best_score > second * 1.25:
        return best_lang
    return None
