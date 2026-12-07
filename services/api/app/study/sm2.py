"""Repetición espaciada SM-2 (§13.D: "FSRS o una implementación equivalente
validada").

SM-2 (SuperMemo 2, 1987) es el algoritmo de repetición espaciada validado más
usado — base de Anki durante años. Estado por tarjeta: ``ease_factor`` (EF),
``interval_days`` y ``repetitions``; cada repaso se registra en
``review_events`` con la nota real del usuario (0-5).

Interpretación de notas (mismos umbrales que SM-2):
- < 3 → olvido: repeticiones a 0, intervalo 1 día (el EF se ajusta a la baja).
- >= 3 → acierto: intervalos 1 → 6 → intervalo×EF días.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass(frozen=True)
class ReviewOutcome:
    """Resultado de aplicar una nota a una tarjeta."""

    ease_factor: float
    interval_days: int
    repetitions: int
    next_review_at: datetime


def schedule(
    *,
    ease_factor: float = 2.5,
    interval_days: int = 0,
    repetitions: int = 0,
    grade: int,
    now: datetime | None = None,
) -> ReviewOutcome:
    """Aplica SM-2 a una tarjeta con su nota (0-5). Lanza ValueError fuera de rango."""
    if not 0 <= grade <= 5:
        raise ValueError("La nota SM-2 debe estar entre 0 y 5.")
    moment = now or datetime.now(timezone.utc)

    if grade < 3:
        new_ease = max(1.3, ease_factor - 0.2)
        return ReviewOutcome(new_ease, 1, 0, moment + timedelta(days=1))

    new_ease = ease_factor + (0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02))
    new_ease = max(1.3, round(new_ease, 4))
    new_reps = repetitions + 1
    if new_reps == 1:
        new_interval = 1
    elif new_reps == 2:
        new_interval = 6
    else:
        new_interval = max(1, round(interval_days * new_ease))
    return ReviewOutcome(new_ease, new_interval, new_reps, moment + timedelta(days=new_interval))


# Etiquetas de la interfaz (Again / Hard / Good / Easy) → nota SM-2
GRADE_LABELS: dict[str, int] = {
    "again": 1,
    "hard": 3,
    "good": 4,
    "easy": 5,
}
