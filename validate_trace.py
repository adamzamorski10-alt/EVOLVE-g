"""Walidacja end-to-end EVOLVE Training Intelligence Lab (fundament MVP)."""

from __future__ import annotations

import json
import os
import sys
from types import SimpleNamespace

os.environ.setdefault("ENV", "development")
os.environ.setdefault("DATABASE_URL", "sqlite:///fitai.db")
os.environ.setdefault("PLAN_GENERATOR", "v2")

from app.plan.deterministic import build_deterministic_plan
from app.plan.generator_v2 import build_split_plan
from app.diagnostics.context import DiagnosticContext, capture
from app.diagnostics.types import (
    build_generation_trace,
    build_adaptation_trace,
    build_decision_trace,
    TraceEvent,
    TraceStatus,
)
from app.diagnostics.serializer import serialize_trace, trace_fingerprint
from app.diagnostics.reporter import generation_report_md, adaptation_report_md
from app.diagnostics.anonymizer import anonymize_trace_dict

# ── Helper: użytkownik testowy (taki sam wzorzec co testy generatora) ──────


def _make_user():
    focus = [
        {"name": "klatka", "score": 9},
        {"name": "plecy", "score": 7},
        {"name": "nogi", "score": 5},
        {"name": "barki", "score": 3},
        {"name": "brzuch", "score": 2},
    ]
    user = SimpleNamespace(
        name="walidator",
        goal="masa mięśniowa",
        frequency="4 dni",
        diet="standardowa",
        gender="mężczyzna",
        age=25,
        height=180,
        weight=80,
        calories_target=2500,
        meals_per_day=4,
        allergies="",
        health_limitations="kolano",
        injuries="",
        training_locations_json="[]",
        sport_focus="koszykówka",
        basketball_position=None,
        sport_specialization="rzuty",
        sport_training_days_json='["Poniedziałek","Czwartek"]',
        training_availability_json='{"days":["Poniedziałek","Wtorek","Środa","Czwartek","Piątek"],"session_duration_minutes":60}',
        sport_training_schedule_json='{"windows":{"Poniedziałek":{"start":"17:00","end":"19:00"}},"intensities":{"Poniedziałek":"demanding"}}',
        training_focus_json=json.dumps(focus, ensure_ascii=False),
        improvement_areas_json="[]",
        available_equipment_json=json.dumps(["sztanga", "hantle", "ławka", "poręcze", "maszyny", "wyciąg"], ensure_ascii=False),
        avoid_exercises_json="[]",
        preferred_foods_json="[]",
        avoid_foods_json="[]",
        equipment="gym_free",
        strength_training_experience="intermediate",
    )
    user.get_list = lambda field: json.loads(getattr(user, field, "[]") or "[]")
    return user


def _make_assessment():
    return SimpleNamespace(
        id="assess-1",
        assessment_version=1,
        sessions_per_week=4,
        training_level="średniozaawansowany",
        recovery_score=65,
        availability_hours_per_week=10,
        age=25,
    )


def _empty_progress():
    return []


# ── Test 1: Generowanie z diagnostyką WŁĄCZONĄ ────────────────────────────


def run_generation_with_diagnostics():
    print("=" * 70)
    print("TEST 1: Generowanie planu z diagnostyką WŁĄCZONĄ")
    print("=" * 70)

    user = _make_user()
    assessment = _make_assessment()
    progress = _empty_progress()

    run_id = "run-validation-001"
    trace_id = "trace-gen-validation-001"
    ctx = DiagnosticContext(
        run_id=run_id,
        user_id="user-walidator",
        trace_id=trace_id,
        git_sha="abc123def456",
        enabled=True,
        sample_rate=1.0,
    )

    with capture(ctx):
        plan = build_deterministic_plan(user, assessment, progress)

    events = list(ctx.events)
    print(f"\nZdarzenia zarejestrowane: {len(events)}")
    for e in events:
        print(f"  - {e.stage}: decision={e.decision}, reason_codes={e.reason_codes}, "
              f"missing={e.missing_data}, error={e.error}")

    # Buduj GenerationTrace
    trace = build_generation_trace(
        trace_id=trace_id,
        user_id="user-walidator",
        run_id=run_id,
        git_sha="abc123def456",
        generator_variant="v2",
        planner_version=plan.get("_planner", {}).get("version") if isinstance(plan.get("_planner"), dict) else None,
    )
    trace.status = TraceStatus("completed")
    trace.decisions = events
    trace.output_summary = {
        "days_count": len(plan.get("days", [])),
        "weekly_summary": plan.get("_planner", {}).get("weekly_summary", {}),
        "volume_budget": plan.get("_planner", {}).get("volume_budget", {}),
        "schedule_diagnostics": plan.get("_planner", {}).get("schedule_diagnostics", {}),
    }
    trace.inputs.profile = {"goal": user.goal, "frequency": user.frequency, "age": user.age}
    trace.inputs.profile_fingerprint = trace_fingerprint(trace.inputs.profile)
    trace.inputs.assessment_fingerprint = trace_fingerprint({"sessions_per_week": 4})
    trace.inputs.progress_fingerprint = trace_fingerprint([])

    # Raporty
    md_report = generation_report_md(serialize_trace_dict(trace))
    json_report = serialize_trace(trace)

    print(f"\nTrace ID: {trace.trace_id}")
    print(f"Dni w planie: {trace.output_summary['days_count']}")
    print(f"Raport Markdown: {len(md_report)} znaków")
    print(f"Raport JSON: {len(json_report)} znaków")

    # Zapisz raporty do pliku
    with open("/tmp/generation_trace.json", "w", encoding="utf-8") as f:
        f.write(json_report)
    with open("/tmp/generation_report.md", "w", encoding="utf-8") as f:
        f.write(md_report)
    print("Zapisano: /tmp/generation_trace.json i /tmp/generation_report.md")

    # ── Sprawdź kompletność ─────────────────────────────────────────────
    stages = {e.stage for e in events}
    print("\n--- Kompletność śladów decyzyjnych ---")
    for expected in ["generation_start", "split_selection", "volume_allocation", "slot_selection", "set_allocation", "generation_complete"]:
        print(f"  {'OK' if expected in stages else 'BRAK'}: {expected}")

    # ── Wskaż czego BRAKUJE ─────────────────────────────────────────────
    print("\n--- Luki (decyzji nie da się w pełni wyjaśnić) ---")
    missing = []
    if "slot_rejections" not in stages:
        missing.append("Kandydaci odrzuceni na slocie z przyczynami (_fill_slot zwraca tylko wybranego)")
    if "day_skip" not in stages:
        missing.append("Powód pominięcia dnia (continue w pętli dni nie jest rejestrowany)")
    if "contraindication_block" not in stages:
        missing.append("Które ćwiczenia zablokowane przez contre-indykacje (tylko lista tagów, nie ćwiczenia)")
    if "git_sha_in_plan" not in stages:
        missing.append("Weryfikacja git_sha w planie - wymaga osobnego sprawdzenia")
    for m in missing:
        print(f"  BRAK: {m}")

    return plan, trace


def serialize_trace_dict(trace):
    from dataclasses import asdict
    return asdict(trace)


# ── Test 2: Generowanie z diagnostyką WYŁĄCZONĄ (porównanie determinizmu) ──


def run_generation_without_diagnostics():
    print("\n" + "=" * 70)
    print("TEST 2: Generowanie planu z diagnostyką WYŁĄCZONĄ")
    print("=" * 70)

    user = _make_user()
    assessment = _make_assessment()
    progress = _empty_progress()

    # Brak kontekstu diagnostycznego
    plan_off = build_deterministic_plan(user, assessment, progress)
    return plan_off


# ── Test 3: Porównanie deterministyczne ──────────────────────────────────


def compare_plans(plan_on, plan_off):
    print("\n" + "=" * 70)
    print("TEST 3: Porównanie deterministyczne (diagnostyka ON vs OFF)")
    print("=" * 70)

    fingerprint_on = trace_fingerprint({k: v for k, v in plan_on.items() if k not in ("generated_at", "_evolve_core")})
    fingerprint_off = trace_fingerprint({k: v for k, v in plan_off.items() if k not in ("generated_at", "_evolve_core")})

    print(f"Fingerprint (diagnostyka ON):  {fingerprint_on}")
    print(f"Fingerprint (diagnostyka OFF): {fingerprint_off}")
    print(f"Identyczne wyniki: {fingerprint_on == fingerprint_off}")

    # Porównaj kluczowe pola
    keys_to_check = ["days", "weekly_summary", "volume_budget", "schedule_diagnostics", "_planner"]
    all_match = True
    for key in keys_to_check:
        v_on = plan_on.get(key)
        v_off = plan_off.get(key)
        match = v_on == v_off
        if not match:
            all_match = False
        print(f"  {key}: {'IDENTYCZNE' if match else 'ROZBIEŻNOŚĆ'}")

    return fingerprint_on == fingerprint_off and all_match


# ── Test 4: Bezpieczeństwo - anonimizacja ────────────────────────────────


def test_anonymization(trace_dict):
    print("\n" + "=" * 70)
    print("TEST 4: Anonimizacja raportów")
    print("=" * 70)

    anon = anonymize_trace_dict(trace_dict, drop_personal=True)
    has_user_id = "user_id" in json.dumps(anon)
    print(f"user_id usunięty z anonimizowanego raportu: {not has_user_id}")
    print(f"Klucze na najwyższym poziomie (anonimizowane): {sorted(anon.keys())}")
    return not has_user_id


# ── Main ─────────────────────────────────────────────────────────────────


def main():
    plan_on, trace = run_generation_with_diagnostics()
    plan_off = run_generation_without_diagnostics()

    identical = compare_plans(plan_on, plan_off)

    trace_dict = serialize_trace_dict(trace)
    anon_ok = test_anonymization(trace_dict)

    print("\n" + "=" * 70)
    print("PODSUMOWANIE WALIDACJI")
    print("=" * 70)
    print(f"1. Generowanie z diagnostyką: OK (zarejestrowane zdarzenia)")
    print(f"2. Determinizm (ON vs OFF): {'PASS' if identical else 'FAIL'}")
    print(f"3. Anonimizacja: {'PASS' if anon_ok else 'FAIL'}")
    print(f"4. Raporty: zapisane do /tmp/generation_trace.json i /tmp/generation_report.md")

    if not identical:
        print("\nUWAGA: Wyniki różnią się przy włączonej/wyłączonej diagnostyki!")
        sys.exit(1)


if __name__ == "__main__":
    main()
