"""Endpointy diagnostyczne EVOLVE Training Intelligence Lab.

Oferują odczyt trace (JSON) oraz czytelne raporty (Markdown / HTML).
Wszystkie operacje są scoped do authenticated user_id — trace można odczytać
tylko jako jego właściciel. Zapis trace odbywa się wewnątrz istniejących
endpointów generowania/adaptacji (kontekst diagnostyczny), a nie przez ten
router — ten router służy wyłącznie odczytowi i eksportowi.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, PlainTextResponse
from sqlmodel import Session

from app.auth.dependencies import get_current_user
from app.database import get_session
from app.diagnostics.anonymizer import anonymize_trace_dict
from app.diagnostics.reporter import report_for_trace
from app.diagnostics.storage import get_trace, list_traces
from app.models import UserDB

router = APIRouter(prefix="/app/diagnostics", tags=["diagnostics"])


@router.get("/traces", tags=["diagnostics"])
def list_user_traces(
    *,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
    trace_type: str | None = Query(default=None, description="generation | adaptation | decision"),
    run_id: str | None = Query(default=None, description="ID zestawu uruchomień"),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """Listuje trace diagnostyczne perteneczące do uwierzytelnionego użytkownika."""
    return {
        "user_id": user.id,
        "traces": list_traces(session, user_id=user.id, run_id=run_id, trace_type=trace_type, limit=limit),
    }


@router.get("/trace/{trace_id}", tags=["diagnostics"])
def get_user_trace(
    *,
    trace_id: str,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
    anonymized: bool = Query(default=False, description="Czy usunąć pola osobowe z odpowiedzi"),
) -> dict[str, Any]:
    """Zwraca pełny trace diagnostyczny (JSON) dla właściciela."""
    data = get_trace(session, user_id=user.id, trace_id=trace_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Trace nie istnieje lub brak dostępu")
    if anonymized:
        data["trace_json"] = anonymize_trace_dict(data["trace_json"]) if isinstance(data.get("trace_json"), dict) else data["trace_json"]
    return data


@router.get("/trace/{trace_id}/report", tags=["diagnostics"])
def get_user_trace_report(
    *,
    trace_id: str,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
    format: str = Query(default="md", description="md | html"),
    anonymized: bool = Query(default=True, description="Czy usunąć pola osobowe z raportu (domyślnie tak)"),
) -> Any:
    """Zwraca czytelny raport diagnostyczny (Markdown lub HTML) dla właściciela."""
    data = get_trace(session, user_id=user.id, trace_id=trace_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Trace nie istnieje lub brak dostępu")

    trace_dict = data["trace_json"] if isinstance(data["trace_json"], dict) else data["trace_json"]
    if isinstance(trace_dict, str):
        import json

        trace_dict = json.loads(trace_dict)

    if anonymized:
        trace_dict = anonymize_trace_dict(trace_dict)

    fmt = (format or "md").lower()
    if fmt == "html":
        return HTMLResponse(content=report_for_trace(trace_dict, format="html"))
    return PlainTextResponse(content=report_for_trace(trace_dict, format="md"), media_type="text/markdown")
