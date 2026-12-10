"""Testy bezpieczeństwa: diagnostyka nigdy nie przerywa działania aplikacji."""

from app.diagnostics.capture import _event, safe_capture
from app.diagnostics.context import get_context, reset_context, set_context
from app.diagnostics.types import TraceEvent


def test_event_without_context_does_not_raise():
    """_event() jest no-op gdy nie ma aktywnego kontekstu diagnostycznego."""
    # Upewnij się że brak kontekstu
    token = set_context(None)
    reset_context(token)

    # Nie powinno rzucić żadnego wyjątku
    event = _event("test_stage", decision="ok", inputs={"x": 1})
    assert event.stage == "test_stage"
    assert event.decision == "ok"
    assert event.inputs == {"x": 1}


def test_safe_capture_swallows_exceptions():
    """safe_capture nigdy nie propaguje wyjątków."""

    def failing_fn():
        raise ValueError("coś poszło nie tak")

    result = safe_capture(failing_fn)
    assert isinstance(result, TraceEvent)
    assert result.stage == "instrumentation_error"
    assert "ValueError" in result.error or "coś poszło nie tak" in result.error


def test_safe_capture_passes_through_success():
    """safe_capture zwraca wynik funkcji gdy wszystko OK."""

    def ok_fn():
        return 42

    result = safe_capture(ok_fn)
    assert result == 42


def test_event_with_context_records():
    """_event() rejestruje zdarzenie gdy kontekst jest aktywny."""
    from app.diagnostics.context import DiagnosticContext, capture

    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=True, sample_rate=1.0)
    with capture(ctx):
        event = _event("test_stage", decision="ok")
        assert event is not None
        assert len(ctx.events) == 1
        assert ctx.events[0] is event
