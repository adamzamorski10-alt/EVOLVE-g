"""Deterministyczny replayer — odtwarza przypadek generowania na zapisanych danych wejściowych.

Replayer jest wyłącznie read-only: nie modyfikuje żadnych rzeczywistych danych
użytkownika, nie zapisuje planu, nie tworzy sesji treningowych. Porównuje wynik
ponownego wygenerowania z oryginalnym trace i raportuje rozbieżności.
"""

from __future__ import annotations

from typing import Any

from app.diagnostics.serializer import trace_fingerprint


def replay_generation(
    *,
    build_plan_fn: Any,
    user: Any,
    assessment: Any = None,
    progress_evidence: list[dict[str, Any]] | None = None,
    original_trace: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Ponownie generuje plan na tych samych danych wejściowych.

    Zwraca dict z kluczami:
      - "replayed_plan": wynik build_plan_fn
      - "replayed_fingerprint": fingerprint wygenerowanego planu
      - "original_fingerprint": fingerprint oryginału (jeśli podano)
      - "identical": bool — czy wyniki są identyczne
      - "diff_summary": opis różnic (jeśli nieidentyczne)
      - "error": komunikat błędu jeśli replay się nie powiódł
    """
    result: dict[str, Any] = {
        "replayed_plan": None,
        "replayed_fingerprint": None,
        "original_fingerprint": None,
        "identical": False,
        "diff_summary": None,
        "error": None,
    }

    try:
        replayed = build_plan_fn(user, assessment, progress_evidence)
        result["replayed_plan"] = replayed
        result["replayed_fingerprint"] = trace_fingerprint(replayed)

        if original_trace is not None:
            original_plan = original_trace.get("output_summary") or {}
            # Porównanie pełnego planu JSON (bez generated_at, który się zmienia)
            original_fp = trace_fingerprint(
                {k: v for k, v in original_trace.items() if k not in ("generated_at", "timestamp")}
            )
            result["original_fingerprint"] = original_fp
            result["identical"] = result["replayed_fingerprint"] == original_fp
            if not result["identical"]:
                result["diff_summary"] = (
                    "Plan po rekomputacji różni się od oryginału — sprawdzić "
                    "nie-determinizm lub zmiany w danych wejściowych."
                )
    except Exception as exc:  # pragma: no cover — bezpiecznik replayera
        result["error"] = f"{type(exc).__name__}: {exc}"

    return result


def compare_traces(
    trace_a: dict[str, Any],
    trace_b: dict[str, Any],
) -> dict[str, Any]:
    """Porównuje dwa trace generowania i zwraca podsumowanie różnic."""
    dec_a = trace_a.get("decisions", []) or []
    dec_b = trace_b.get("decisions", []) or []

    stages_a = {d.get("stage") for d in dec_a}
    stages_b = {d.get("stage") for d in dec_b}

    return {
        "trace_a_id": trace_a.get("trace_id"),
        "trace_b_id": trace_b.get("trace_id"),
        "stages_only_in_a": sorted(stages_a - stages_b),
        "stages_only_in_b": sorted(stages_b - stages_a),
        "decisions_count_a": len(dec_a),
        "decisions_count_b": len(dec_b),
        "output_a": trace_a.get("output_summary"),
        "output_b": trace_b.get("output_summary"),
        "identical_output": trace_a.get("output_summary") == trace_b.get("output_summary"),
    }
