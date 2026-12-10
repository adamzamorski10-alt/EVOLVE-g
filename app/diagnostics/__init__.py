"""EVOLVE Training Intelligence Lab — diagnostyka śledzenia procesu decyzyjnego.

Pakiet zapewnia pasywną, opcjonalną instrumentację rzeczywistych ścieżek
generowania i adaptacji planów treningowych bez duplikowania logiki
treningowej ani mutowania wyników produkcyjnych.

Wszystkie operacje diagnostyczne są read-only i nigdy nie przerywają
działania aplikacji (błędy rejestrowania są pochłaniane).
"""

from __future__ import annotations

from app.diagnostics.types import (
    TRACE_SCHEMA_VERSION,
    AdaptationTrace,
    DecisionTrace,
    GenerationTrace,
    TraceEvent,
    TraceInputSnapshot,
    TraceStatus,
    build_generation_trace,
    build_adaptation_trace,
    build_decision_trace,
)
from app.diagnostics.serializer import (
    serialize_trace,
    deserialize_trace,
    trace_fingerprint,
)

__all__ = [
    "TRACE_SCHEMA_VERSION",
    "GenerationTrace",
    "AdaptationTrace",
    "DecisionTrace",
    "TraceEvent",
    "TraceInputSnapshot",
    "TraceStatus",
    "build_generation_trace",
    "build_adaptation_trace",
    "build_decision_trace",
    "serialize_trace",
    "deserialize_trace",
    "trace_fingerprint",
]
