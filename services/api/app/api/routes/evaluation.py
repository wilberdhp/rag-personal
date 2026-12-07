"""Endpoints de evaluación del RAG (Fase 9, §21/§22, prefijo ``/eval``).

Casos (pregunta + fuente/fragmento esperados), ejecución con métricas reales
(hit@k, MRR, precisión de citas, coincidencia de fragmento) e historial de
corridas para comparar configuraciones.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import SessionFactoryDep, SettingsDep
from app.maintenance.evaluator import run_evaluation
from app.models import RagEvalCase, RagEvalRun
from app.schemas.maintenance import EvalCaseCreate, EvalCaseOut, EvalRunOut, EvalRunRequest

router = APIRouter(prefix="/eval", tags=["rag-evaluation"])


@router.get("/cases", response_model=list[EvalCaseOut], summary="Casos de evaluación")
def list_cases(factory: SessionFactoryDep) -> list[EvalCaseOut]:
    session = factory()
    try:
        rows = session.execute(select(RagEvalCase).order_by(RagEvalCase.created_at)).scalars().all()
        return [EvalCaseOut.model_validate(row) for row in rows]
    finally:
        session.close()


@router.post("/cases", response_model=EvalCaseOut, status_code=201, summary="Añade un caso de evaluación")
def create_case(factory: SessionFactoryDep, body: EvalCaseCreate) -> EvalCaseOut:
    session = factory()
    try:
        case = RagEvalCase(
            question=body.question.strip(),
            expected_document_title=body.expected_document_title.strip(),
            expected_fragment=body.expected_fragment,
            notes=body.notes,
        )
        session.add(case)
        session.commit()
        return EvalCaseOut.model_validate(case)
    finally:
        session.close()


@router.delete("/cases/{case_id}", summary="Elimina un caso de evaluación")
def delete_case(factory: SessionFactoryDep, case_id: str) -> dict:
    session = factory()
    try:
        case = session.get(RagEvalCase, case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="El caso no existe.")
        session.delete(case)
        session.commit()
        return {"deleted": True}
    finally:
        session.close()


@router.post("/run", response_model=EvalRunOut, status_code=201, summary="Ejecuta la evaluación del RAG")
async def post_run(factory: SessionFactoryDep, settings: SettingsDep, body: EvalRunRequest) -> EvalRunOut:
    session = factory()
    try:
        try:
            summary = await run_evaluation(session, factory, settings, top_k=body.top_k, use_hybrid=body.use_hybrid)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return EvalRunOut(**summary)
    finally:
        session.close()


@router.get("/runs", summary="Historial de corridas (para comparar configuraciones)")
def list_runs(factory: SessionFactoryDep, limit: int = 10) -> list[dict]:
    session = factory()
    try:
        rows = session.execute(
            select(RagEvalRun).order_by(RagEvalRun.created_at.desc()).limit(min(limit, 50))
        ).scalars().all()
        return [
            {
                "id": row.id,
                "top_k": row.top_k,
                "total_cases": row.total_cases,
                "hits": row.hits,
                "hit_rate": row.hit_rate,
                "mrr": row.mrr,
                "citation_precision": row.citation_precision,
                "hybrid_used": row.hybrid_used,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
    finally:
        session.close()


@router.get("/runs/{run_id}", response_model=EvalRunOut, summary="Detalle de una corrida (resultados por caso)")
def get_run(factory: SessionFactoryDep, run_id: str) -> EvalRunOut:
    session = factory()
    try:
        row = session.get(RagEvalRun, run_id)
        if row is None:
            raise HTTPException(status_code=404, detail="La corrida no existe.")
        return EvalRunOut(
            id=row.id,
            top_k=row.top_k,
            total_cases=row.total_cases,
            hits=row.hits,
            hit_rate=row.hit_rate,
            mrr=row.mrr,
            citation_precision=row.citation_precision,
            hybrid_used=row.hybrid_used,
            warnings=row.warnings,
            results=row.results,
            created_at=row.created_at.isoformat(),
        )
    finally:
        session.close()
