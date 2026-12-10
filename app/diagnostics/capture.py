"""Bezpieczne helpery rejestrowania zdarzeń diagnostycznych.

Wszystkie funkcje są read-only i nigdy nie rzucają wyjątków — błędy
instrumentacji są pochłaniane i zapisywane jako zdarzenie typu "error",
aby nie przerwać działania aplikacji produkcyjnej.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict
from typing import Any

from app.diagnostics.context import get_context
from app.diagnostics.types import TraceEvent


def _new_trace_id() -> str:
    return str(uuid.uuid4())


def _event(
    stage: str,
    *,
    decision: str | None = None,
    reason_codes: list[str] | None = None,
    inputs: dict[str, Any] | None = None,
    outputs: dict[str, Any] | None = None,
    considered_but_not_applied: list[dict[str, Any]] | None = None,
    missing_data: list[str] | None = None,
    error: str | None = None,
) -> TraceEvent:
    ctx = get_context()
    if ctx is None or not ctx.should_capture():
        return TraceEvent(
            stage=stage,
            timestamp=_iso_now(),
            decision=decision,
            reason_codes=reason_codes or [],
            inputs=inputs or {},
            outputs=outputs or {},
            considered_but_not_applied=considered_but_not_applied or [],
            missing_data=missing_data or [],
            error=error,
        )
    event = TraceEvent(
        stage=stage,
        timestamp=_iso_now(),
        decision=decision,
        reason_codes=reason_codes or [],
        inputs=inputs or {},
        outputs=outputs or {},
        considered_but_not_applied=considered_but_not_applied or [],
        missing_data=missing_data or [],
        error=error,
    )
    ctx.add_event(event)
    return event


def record_slot_selection(
    *,
    day: str,
    slot_idx: int,
    pattern: str,
    group: str,
    kind: str | None,
    candidates_total: int,
    chosen: dict[str, Any] | None,
    rejections: list[dict[str, Any]],
    ranking: list[dict[str, Any]],
    slot_sets: int | None,
    fallback_used: bool = False,
    is_repeat_template: bool = False,
) -> None:
    """Rejestruje pełny wynik doboru ćwiczenia na slocie, w tym odrzuconych
    kandydatów z przyczynami i kolejność rankingu.

    Wywoływane tylko gdy kontekst diagnostyczny jest aktywny (get_context()).
    Nie mutuje żadnych danych produkcyjnych.

    Liczba odrzuceń jest ograniczona do 20 na slot, aby uniknąć ogromnych
    trace przy dużych pulach kandydatów.
    """
    ctx = get_context()
    if ctx is None or not ctx.should_capture():
        return
    # Ogranicz liczbę odrzuceń do 20 na slot dla kontroli rozmiaru trace.
    limited_rejections = list(rejections)[:20]
    truncated = len(rejections) > 20
    event = TraceEvent(
        stage="slot_selection",
        timestamp=_iso_now(),
        decision="filled" if chosen is not None else "unfilled",
        inputs={
            "day": day,
            "slot_idx": slot_idx,
            "pattern": pattern,
            "group": group,
            "kind": kind,
            "slot_sets": slot_sets,
            "candidates_total": candidates_total,
            "fallback_used": fallback_used,
            "is_repeat_template": is_repeat_template,
            "rejections_truncated": truncated,
        },
        outputs={
            "chosen_exercise_id": chosen.get("exercise_id") if chosen else None,
            "chosen_exercise_name": chosen.get("name") if chosen else None,
            "rejections_count": len(rejections),
            "rejections_recorded": len(limited_rejections),
            "ranking_count": len(ranking),
        },
        considered_but_not_applied=limited_rejections,
        missing_data=[],
    )
    ctx.add_event(event)


def record_day_skip(
    *,
    day: str,
    reason: str,
    exercises_planned: int = 0,
    exercises_minimum: int = 3,
) -> None:
    """Rejestruje pominięcie dnia treningowego wraz z przyczyną."""
    ctx = get_context()
    if ctx is None or not ctx.should_capture():
        return
    event = TraceEvent(
        stage="day_skip",
        timestamp=_iso_now(),
        decision="skipped",
        inputs={
            "day": day,
            "exercises_planned": exercises_planned,
            "exercises_minimum": exercises_minimum,
        },
        outputs={"reason": reason},
        missing_data=[],
    )
    ctx.add_event(event)


def record_contraindication_block(
    *,
    tag: str,
    exercises_blocked: list[str],
    source: str,
) -> None:
    """Rejestruje mapowanie contre-indykacji na konkretne zablokowane ćwiczenia."""
    ctx = get_context()
    if ctx is None or not ctx.should_capture():
        return
    event = TraceEvent(
        stage="contraindication_block",
        timestamp=_iso_now(),
        decision="blocked",
        inputs={
            "tag": tag,
            "source": source,
        },
        outputs={
            "exercises_blocked": exercises_blocked,
            "count": len(exercises_blocked),
        },
        missing_data=[],
    )
    ctx.add_event(event)


def record_constraint(
    *,
    constraint_type: str,
    target: str,
    value: Any,
    effect: str,
    day: str | None = None,
) -> None:
    """Rejestruje ograniczenie, które wpłynęło na plan (nawet jeśli nie
    doprowadziło do odrzucenia ćwiczenia)."""
    ctx = get_context()
    if ctx is None or not ctx.should_capture():
        return
    event = TraceEvent(
        stage="constraint",
        timestamp=_iso_now(),
        decision="applied",
        inputs={
            "constraint_type": constraint_type,
            "target": target,
            "day": day,
        },
        outputs={"value": value, "effect": effect},
        missing_data=[],
    )
    ctx.add_event(event)


def _iso_now() -> str:
    from datetime import datetime

    return datetime.utcnow().isoformat() + "Z"


def safe_capture(fn, *args, **kwargs):
    """Wywołuje funkcję rejestrującą w trybie bezpiecznym — nigdy nie propaguje wyjątku."""
    try:
        return fn(*args, **kwargs)
    except Exception as exc:  # pragma: no cover — bezpiecznik instrumentacji
        return TraceEvent(
            stage="instrumentation_error",
            timestamp=_iso_now(),
            error=f"{type(exc).__name__}: {exc}",
            inputs={},
            outputs={},
        )


class timed_capture:
    """Mierzy czas wykonania bloku i zwraca duration_ms."""

    def __init__(self) -> None:
        self.start: float | None = None
        self.duration_ms: int | None = None

    def __enter__(self) -> "timed_capture":
        self.start = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.start is not None:
            self.duration_ms = int((time.perf_counter() - self.start) * 1000)
        return False
