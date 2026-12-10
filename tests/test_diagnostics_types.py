"""Testy typów trace i serializacji dla EVOLVE Training Intelligence Lab."""

from app.diagnostics.types import (
    TRACE_SCHEMA_VERSION,
    AdaptationTrace,
    DecisionTrace,
    GenerationTrace,
    TraceEvent,
    TraceInputSnapshot,
    TraceStatus,
    build_adaptation_trace,
    build_decision_trace,
    build_generation_trace,
)
from app.diagnostics.serializer import serialize_trace, deserialize_trace, trace_fingerprint


def test_trace_schema_version():
    assert TRACE_SCHEMA_VERSION == "trace-schema-v1"


def test_build_generation_trace():
    trace = build_generation_trace(
        trace_id="t1",
        user_id="u1",
        run_id="r1",
        git_sha="abc123",
        generator_variant="v2",
        planner_version="deterministic-v2-splits",
    )
    assert trace.trace_id == "t1"
    assert trace.user_id == "u1"
    assert trace.type == "generation"
    assert trace.git_sha == "abc123"
    assert trace.status.value == "completed"


def test_build_adaptation_trace():
    trace = build_adaptation_trace(
        trace_id="t2",
        user_id="u2",
        algorithm="deterministic-v2",
    )
    assert trace.type == "adaptation"
    assert trace.algorithm == "deterministic-v2"
    assert trace.status.value == "preview_only"


def test_build_decision_trace():
    trace = build_decision_trace(
        trace_id="t3",
        user_id="u3",
        algorithm_version="deterministic-decision-v1",
    )
    assert trace.type == "decision"
    assert trace.algorithm_version == "deterministic-decision-v1"
    assert trace.mutates_plan is False


def test_trace_event_defaults():
    event = TraceEvent(stage="slot_selection", decision="filled")
    assert event.stage == "slot_selection"
    assert event.decision == "filled"
    assert event.reason_codes == []
    assert event.inputs == {}
    assert event.outputs == {}
    assert event.missing_data == []


def test_trace_status_defaults():
    status = TraceStatus("completed")
    assert status.value == "completed"
    assert status.reason is None

    status2 = TraceStatus("error", reason="timeout")
    assert status2.value == "error"
    assert status2.reason == "timeout"


def test_serialize_deserialize_roundtrip():
    trace = build_generation_trace(
        trace_id="rt1",
        user_id="u1",
        git_sha="sha1",
    )
    _event = TraceEvent(stage="test", decision="ok", inputs={"a": 1})
    trace.decisions.append(_event)

    json_str = serialize_trace(trace)
    assert isinstance(json_str, str)
    assert "rt1" in json_str
    assert "sha1" in json_str

    data = deserialize_trace(json_str)
    assert data["trace_id"] == "rt1"
    assert len(data["decisions"]) == 1
    assert data["decisions"][0]["stage"] == "test"


def test_trace_fingerprint_deterministic():
    fp1 = trace_fingerprint({"a": 1, "b": 2})
    fp2 = trace_fingerprint({"b": 2, "a": 1})
    assert fp1 == fp2  # kolejność kluczy nie ma znaczenia

    fp3 = trace_fingerprint({"a": 1, "b": 3})
    assert fp1 != fp3


def test_trace_input_snapshot():
    snap = TraceInputSnapshot(
        profile_fingerprint="fp1",
        assessment_fingerprint="fp2",
        profile={"goal": "masa"},
        assessment={"training_level": "intermediate"},
    )
    assert snap.profile_fingerprint == "fp1"
    assert snap.profile == {"goal": "masa"}
    assert snap.progress_evidence == []


def test_asdict_contains_schema_version():
    trace = build_generation_trace(trace_id="sv1", user_id="u1")
    d = trace.__dict__ if hasattr(trace, "__dict__") else {}
    # dataclass asdict
    from dataclasses import asdict

    data = asdict(trace)
    assert data["schema_version"] == TRACE_SCHEMA_VERSION
    assert data["type"] == "generation"
