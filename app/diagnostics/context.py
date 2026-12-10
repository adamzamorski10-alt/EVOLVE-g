"""Kontekst diagnostyczny scopowany do żądania.

Umożliwia włączanie/wyłączanie instrumentacji per żądanie oraz przekazywanie
metadanych (run_id, user_id) do hooków bez zmieniania sygnatur funkcji
produkcyjnych. Kontekst jest opcjonalny — gdy nie jest ustawiony, hooki są
nieaktywne (diagnostyka wyłączona).
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from app.diagnostics.types import TraceEvent


_current: ContextVar["DiagnosticContext | None"] = ContextVar("diagnostic_context", default=None)


class DiagnosticContext:
    """Metadane bieżącego śledzenia diagnostycznego."""

    def __init__(
        self,
        *,
        run_id: str,
        user_id: str,
        trace_id: str,
        git_sha: str | None = None,
        enabled: bool = True,
        sample_rate: float = 1.0,
        max_events: int = 5000,
    ) -> None:
        self.run_id = run_id
        self.user_id = user_id
        self.trace_id = trace_id
        self.git_sha = git_sha
        self.enabled = enabled
        self.sample_rate = max(0.0, min(1.0, sample_rate))
        self.max_events = max_events
        self._event_count = 0
        self.events: list[TraceEvent] = []

    def should_capture(self) -> bool:
        """Czy w tym żądaniu należy rejestrować zdarzenia (uwzględnia sample_rate)."""
        if not self.enabled:
            return False
        import random

        return random.random() < self.sample_rate

    def can_capture_more(self) -> bool:
        return self._event_count < self.max_events

    def increment(self) -> None:
        self._event_count += 1

    def add_event(self, event: TraceEvent) -> None:
        """Dodaje zdarzenie do bieżącego trace (jeśli kontekst aktywny)."""
        if self.can_capture_more():
            self.events.append(event)
            self.increment()


def get_context() -> "DiagnosticContext | None":
    """Zwraca aktywny kontekst diagnostyczny dla bieżącego wątku/zadania."""
    return _current.get()


def set_context(ctx: "DiagnosticContext | None") -> Any:
    """Ustawia kontekst diagnostyczny i zwraca token do resetu."""
    return _current.set(ctx)


def reset_context(token: Any) -> None:
    _current.reset(token)


class capture:
    """Context manager do tymczasowego ustawienia kontekstu diagnostycznego."""

    def __init__(self, ctx: "DiagnosticContext | None") -> None:
        self._ctx = ctx
        self._token: Any = None

    def __enter__(self) -> "DiagnosticContext | None":
        if self._ctx is not None:
            self._token = _current.set(self._ctx)
        return self._ctx

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._token is not None:
            _current.reset(self._token)
