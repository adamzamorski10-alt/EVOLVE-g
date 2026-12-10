"""Bezpieczne operacje zapisu i odczytu trace w bazie danych.

Wszystkie operacje są scoped do authenticated user_id — żaden trace nie może
zostać odczytany przez innego użytkownika. Błędy bazy są pochłaniane.
"""

from __future__ import annotations

from typing import Any

from sqlmodel import Session, select

from app.diagnostics.serializer import serialize_trace, trace_to_dict
from app.models import DiagnosticTraceDB


def save_trace(
    session: Session,
    *,
    user_id: str,
    trace_id: str,
    trace_type: str,
    trace_dict: dict[str, Any],
    run_id: str | None = None,
) -> str | None:
    """Zapisuje trace do bazy. Zwraca trace_id lub None przy błędzie."""
    try:
        row = DiagnosticTraceDB(
            id=trace_id,
            user_id=user_id,
            run_id=run_id,
            trace_type=trace_type,
            trace_json=serialize_trace(trace_dict),
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return str(row.id)
    except Exception:  # pragma: no cover — bezpiecznik zapisu diagnostyki
        session.rollback()
        return None


def get_trace(
    session: Session,
    *,
    user_id: str,
    trace_id: str,
) -> dict[str, Any] | None:
    """Odczytuje trace dla właściciela. Zwraca None gdy brak lub błąd."""
    try:
        row = session.exec(
            select(DiagnosticTraceDB)
            .where(DiagnosticTraceDB.id == trace_id)
            .where(DiagnosticTraceDB.user_id == user_id)
        ).first()
        if row is None:
            return None
        return {
            "id": str(row.id),
            "user_id": row.user_id,
            "run_id": row.run_id,
            "trace_type": row.trace_type,
            "trace_json": row.trace_json,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
    except Exception:  # pragma: no cover
        return None


def list_traces(
    session: Session,
    *,
    user_id: str,
    run_id: str | None = None,
    trace_type: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Listuje trace użytkownika z opcjonalnym filtrem po typie i run_id."""
    try:
        safe_limit = max(1, min(int(limit), 200))
        query = select(DiagnosticTraceDB).where(DiagnosticTraceDB.user_id == user_id)
        if run_id is not None:
            query = query.where(DiagnosticTraceDB.run_id == run_id)
        if trace_type is not None:
            query = query.where(DiagnosticTraceDB.trace_type == trace_type)
        query = query.order_by(DiagnosticTraceDB.created_at.desc()).limit(safe_limit)
        rows = list(session.exec(query).all())
        return [
            {
                "id": str(row.id),
                "user_id": row.user_id,
                "run_id": row.run_id,
                "trace_type": row.trace_type,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]
    except Exception:  # pragma: no cover
        return []
