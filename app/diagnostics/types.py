"""Wersjonowane typy danych trace dla EVOLVE Training Intelligence Lab.

Schemat: trace-schema-v1. Wszystkie typy są czystymi dataclassami — bez zależności
od SQLModel ani FastAPI, co umożliwia niezależne testowanie i serializację.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


TRACE_SCHEMA_VERSION = "trace-schema-v1"


@dataclass
class TraceStatus:
    """Status wykonania trace."""

    value: str
    reason: str | None = None


@dataclass
class TraceEvent:
    """Jedno zdarzenie wewnątrz trace — np. wybór ćwiczenia na slocie,
    odrzucenie kandydata, modyfikacja liczby serii, decyzja adaptacji."""

    stage: str                 # np. "split_selection", "slot_selection", "exercise_evaluation"
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat() + "Z")
    decision: str | None = None            # podjęta decyzja (np. "progress", "reduce_volume")
    reason_codes: list[str] = field(default_factory=list)
    inputs: dict[str, Any] = field(default_factory=dict)
    outputs: dict[str, Any] = field(default_factory=dict)
    considered_but_not_applied: list[dict[str, Any]] = field(default_factory=list)
    missing_data: list[str] = field(default_factory=list)  # pola/etykiety niedostępnych danych
    error: str | None = None               # błąd instrumentacji (nie aplikacji)


@dataclass
class TraceInputSnapshot:
    """Zamrożona kopia danych wejściowych do reprodukowalności."""

    profile_fingerprint: str | None = None
    assessment_fingerprint: str | None = None
    progress_fingerprint: str | None = None
    profile: dict[str, Any] = field(default_factory=dict)
    assessment: dict[str, Any] | None = None
    progress_evidence: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class GenerationTrace:
    """Pełny zapis jednego uruchomienia generowania planu."""

    schema_version: str = TRACE_SCHEMA_VERSION
    trace_id: str = ""
    type: str = "generation"
    user_id: str = ""
    run_id: str | None = None
    timestamp: str = ""
    git_sha: str | None = None
    generator_variant: str | None = None
    planner_version: str | None = None
    status: TraceStatus = field(default_factory=lambda: TraceStatus("completed"))
    duration_ms: int | None = None
    inputs: TraceInputSnapshot = field(default_factory=TraceInputSnapshot)
    decisions: list[TraceEvent] = field(default_factory=list)
    output_summary: dict[str, Any] = field(default_factory=dict)
    instrumentation_gaps: list[str] = field(default_factory=list)


@dataclass
class AdaptationTrace:
    """Pełny zapis jednego uruchomienia adaptacji planu."""

    schema_version: str = TRACE_SCHEMA_VERSION
    trace_id: str = ""
    type: str = "adaptation"
    user_id: str = ""
    run_id: str | None = None
    timestamp: str = ""
    git_sha: str | None = None
    algorithm: str | None = None
    status: TraceStatus = field(default_factory=lambda: TraceStatus("preview_only"))
    duration_ms: int | None = None
    source_session_ids: list[str] = field(default_factory=list)
    source_day: str | None = None
    base_plan_fingerprint: str | None = None
    input_snapshot: TraceInputSnapshot = field(default_factory=TraceInputSnapshot)
    decisions: list[TraceEvent] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)
    considered_but_not_applied: list[dict[str, Any]] = field(default_factory=list)
    missing_data: list[str] = field(default_factory=list)
    revision_id: str | None = None
    instrumentation_gaps: list[str] = field(default_factory=list)


@dataclass
class DecisionTrace:
    """Zapis jednej decyzji silnika decyzyjnego (Today / wykonanie)."""

    schema_version: str = TRACE_SCHEMA_VERSION
    trace_id: str = ""
    type: str = "decision"
    user_id: str = ""
    run_id: str | None = None
    timestamp: str = ""
    git_sha: str | None = None
    algorithm_version: str | None = None
    decision: str | None = None
    priority: str | None = None
    action: str | None = None
    reason_codes: list[str] = field(default_factory=list)
    sufficient_data: bool = False
    mutates_plan: bool = False
    inputs: dict[str, Any] = field(default_factory=dict)
    supporting_goal_ids: list[str] = field(default_factory=list)
    supporting_session_ids: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    missing_data: list[str] = field(default_factory=list)


def _now_iso() -> str:
    return datetime.utcnow().isoformat() + "Z"


def build_generation_trace(
    *,
    trace_id: str,
    user_id: str,
    run_id: str | None = None,
    git_sha: str | None = None,
    generator_variant: str | None = None,
    planner_version: str | None = None,
) -> GenerationTrace:
    return GenerationTrace(
        trace_id=trace_id,
        user_id=user_id,
        run_id=run_id,
        timestamp=_now_iso(),
        git_sha=git_sha,
        generator_variant=generator_variant,
        planner_version=planner_version,
    )


def build_adaptation_trace(
    *,
    trace_id: str,
    user_id: str,
    run_id: str | None = None,
    git_sha: str | None = None,
    algorithm: str | None = None,
) -> AdaptationTrace:
    return AdaptationTrace(
        trace_id=trace_id,
        user_id=user_id,
        run_id=run_id,
        timestamp=_now_iso(),
        git_sha=git_sha,
        algorithm=algorithm,
    )


def build_decision_trace(
    *,
    trace_id: str,
    user_id: str,
    run_id: str | None = None,
    git_sha: str | None = None,
    algorithm_version: str | None = None,
) -> DecisionTrace:
    return DecisionTrace(
        trace_id=trace_id,
        user_id=user_id,
        run_id=run_id,
        timestamp=_now_iso(),
        git_sha=git_sha,
        algorithm_version=algorithm_version,
    )
