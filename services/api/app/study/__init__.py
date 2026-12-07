"""Plataforma de estudio (Fase 7, §13): tutor, resúmenes, flashcards SM-2,
evaluaciones, rutas de aprendizaje y estadísticas de actividad real."""

from app.study.grading import grade_attempt
from app.study.service import StudyGenerationError, StudyGenerator, tutor_system_prompt

__all__ = ["StudyGenerationError", "StudyGenerator", "grade_attempt", "tutor_system_prompt"]
