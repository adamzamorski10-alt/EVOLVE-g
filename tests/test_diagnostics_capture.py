"""Testy kontekstu diagnostycznego i przechwytywania zdarzeń."""

from app.diagnostics.context import (
    DiagnosticContext,
    capture,
    get_context,
    reset_context,
    set_context,
)
from app.diagnostics.capture import _event, timed_capture


def test_context_start_disabled():
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=False)
    assert ctx.should_capture() is False


def test_context_enabled_capture():
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=True, sample_rate=1.0)
    assert ctx.should_capture() is True
    assert ctx.can_capture_more() is True


def test_context_event_accumulation():
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=True, sample_rate=1.0)
    event = _event("test_stage", decision="ok", inputs={"x": 1})
    ctx.add_event(event)
    assert len(ctx.events) == 1
    assert ctx.events[0].stage == "test_stage"
    assert ctx.events[0].decision == "ok"
    assert ctx.events[0].inputs == {"x": 1}
    assert ctx._event_count == 1


def test_context_set_get_reset():
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1")
    token = set_context(ctx)
    assert get_context() is ctx
    reset_context(token)
    assert get_context() is None


def test_capture_context_manager():
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1")
    token = set_context(ctx)
    try:
        with capture(ctx) as active:
            assert active is ctx
            assert get_context() is ctx
        assert get_context() is ctx  # capture doesn't reset on exit if same ctx
    finally:
        reset_context(token)
        assert get_context() is None


def test_timed_capture():
    tc = timed_capture()
    with tc:
        pass
    assert tc.duration_ms is not None
    assert tc.duration_ms >= 0


def test_event_max_events_limit():
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", max_events=2)
    ctx.add_event(_event("s1"))
    ctx.add_event(_event("s2"))
    assert len(ctx.events) == 2
    # trzeci nie powinien być dodany
    ctx.add_event(_event("s3"))
    assert len(ctx.events) == 2
