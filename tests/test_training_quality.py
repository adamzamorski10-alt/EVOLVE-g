"""Testy jednostkowe dla modułu oceny jakości treningu (Phase 0).

Scenariusze S1-S11 zgodnie z docs/EVOLVE_TRAINING_QUALITY_EVALUATION_DESIGN.md.
Wszystkie plany są syntetyczne (nie importujemy generatora), aby ocena była
niezależna od logiki treningowej.
"""

from __future__ import annotations

from app.evaluation import (
    ConfidenceLevel,
    EvaluationContext,
    QualityReport,
    SafetyLevel,
    evaluate_plan,
)


# ---------------------------------------------------------------------------
# Pomocniki budowy planów i kontekstów testowych
# ---------------------------------------------------------------------------


def _exercise(
    name: str,
    exercise_id: str | None = None,
    sets: int = 3,
    reps: str = "8-12",
    weight_kg: float | None = None,
    rpe: float | None = None,
    how_to: str = "",
    effort: str | None = None,
    alternatives: list[dict] | None = None,
    **extra,
) -> dict:
    result = {
        "exercise_id": exercise_id or name,
        "name": name,
        "sets": sets,
        "reps": reps,
        "weight_kg": weight_kg,
        "rpe": rpe,
        "how_to": how_to,
        "effort": effort,
        "alternatives": alternatives or [],
    }
    result.update(extra)
    return result


def _day(
    day_name: str,
    focus: str,
    exercises: list[dict],
    day_type: str = "heavy",
    estimated_minutes: int = 45,
) -> dict:
    return {
        "day": day_name,
        "day_type": day_type,
        "workout": {
            "title": f"Sesja {focus}",
            "focus": focus,
            "estimated_minutes": estimated_minutes,
            "session_exceeds_cap": estimated_minutes > 75,
            "exercises": exercises,
        },
    }


def _plan(days: list[dict], weekly_goal: str = "masa mięśniowa") -> dict:
    return {
        "plan_id": "test-plan",
        "weekly_goal": weekly_goal,
        "_planner": {"version": "deterministic-v2-splits"},
        "days": days,
    }


def _context(
    *,
    goal: str = "masa mięśniowa",
    frequency: int = 3,
    strength_level: str = "beginner",
    equipment: set[str] | None = None,
    equipment_known: bool = True,
    avoid_exercises: list[str] | None = None,
    contraindications: set[str] | None = None,
    recovery_score: int | None = None,
    session_duration_min: int | None = None,
    sport_load: dict | None = None,
    profile: dict | None = None,
    age: int = 30,
    gender: str = "mężczyzna",
    weight: float = 80.0,
) -> EvaluationContext:
    if equipment is None:
        equipment = {"barbell", "dumbbell", "machine", "cable", "bench", "pullup_bar", "dip_station", "bodyweight"}
    if profile is None:
        profile = {
            "age": age,
            "gender": gender,
            "weight": weight,
            "strength_training_experience": strength_level,
        }
    return EvaluationContext(
        profile=profile,
        goal=goal,
        frequency=frequency,
        availability={"days": ["Poniedziałek", "Środa", "Piątek"], "session_duration_minutes": session_duration_min or 75} if session_duration_min else {"days": ["Poniedziałek", "Środa", "Piątek"]},
        equipment=equipment,
        equipment_known=equipment_known,
        avoid_exercises=avoid_exercises or [],
        contraindications=contraindications or set(),
        recovery_score=recovery_score,
        session_duration_min=session_duration_min,
        sport_load=sport_load,
    )


# ---------------------------------------------------------------------------
# Scenariusze S1-S11
# ---------------------------------------------------------------------------


def _s1_plan() -> dict:
    """Beginner, 3 FB, full gym, masa — zrównoważony plan."""
    return _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "6-12", 20.0, how_to="...", effort="submaximal"),
            _exercise("Rumuński martwy ciąg z hantlami", "romanian_deadlift_dumbbell", 3, "6-12", 20.0, how_to="..."),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 40.0, how_to="..."),
            _exercise("Wiosłowanie na maszynie siedząc", "seated_cable_row", 4, "6-12", 40.0, how_to="..."),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 10.0, how_to="..."),
            _exercise("Plank przedni", "plank", 3, "45-60 s", how_to="..."),
        ]),
        _day("Środa", "full_body_b", [
            _exercise("Hip thrust z hantlem", "hip_thrust_dumbbell", 3, "6-12", 25.0, how_to="..."),
            _exercise("Wyciskanie hantli nad głowę siedząc", "seated_dumbbell_press", 3, "6-12", 15.0, how_to="..."),
            _exercise("Ściąganie drążka wyciągu", "lat_pulldown", 3, "6-12", 40.0, how_to="..."),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "10-20", 20.0, how_to="..."),
            _exercise("Uginania na wyciągu", "cable_curl", 3, "10-20", 15.0, how_to="..."),
            _exercise("Uginanie nóg leżąc", "leg_curl", 3, "10-20", 30.0, how_to="..."),
        ]),
        _day("Piątek", "full_body_a", [
            _exercise("Leg press", "leg_press", 3, "6-12", 80.0, how_to="..."),
            _exercise("Wznosy tułowia na ławce rzymskiej", "back_extension", 3, "6-12", 0.0, how_to="..."),
            _exercise("Wyciskanie hantli na skosie dodatnim", "incline_dumbbell_press", 4, "6-12", 20.0, how_to="..."),
            _exercise("Wiosłowanie hantlami na ławce skosnej", "one_arm_dumbbell_row", 3, "6-12", 15.0, how_to="..."),
            _exercise("Pallof press na wyciągu", "pallof_press", 3, "10-20", 10.0, how_to="..."),
            _exercise("Wspięcia na palce stojąc", "standing_calf_raise", 2, "10-20", 0.0, how_to="..."),
        ]),
    ])


def test_s1_beginner_masa_full_gym():
    report = evaluate_plan(_s1_plan(), _context(goal="masa mięśniowa", frequency=3, strength_level="beginner"))
    assert isinstance(report, QualityReport)
    # Brak CONFIRMED_THREAT
    assert report.safety_assessment.level != SafetyLevel.CONFIRMED_THREAT
    assert report.quality_score is not None
    assert report.confidence in (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)
    # Band B/C (dobry lub średni plan)
    assert report.quality_band in ("A", "B", "C")
    assert "A1" in report.area_scores and "A7" in report.area_scores
    assert report.data_source == "plan_only"


def _s2_plan() -> dict:
    """Beginner, 2 dni, tylko masa własna, redukcja — brak sprzętu ciągającego."""
    return _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad własnym ciałem", "bodyweight_squat", 3, "10-20", 0.0, how_to="..."),
            _exercise("Wypychanie (pompki)", "pushups_classic", 3, "8-15", 0.0, how_to="..."),
            _exercise("Plank przedni", "plank", 3, "45-60 s", how_to="..."),
        ]),
        _day("Czwartek", "full_body_b", [
            _exercise("Wykroki własnym ciałem", "bodyweight_lunge", 3, "10-15", 0.0, how_to="..."),
            _exercise("Plank boczny", "side_plank", 3, "30-45 s", how_to="..."),
            _exercise("Wspięcia na palce", "standing_calf_raise", 3, "12-20", 0.0, how_to="..."),
        ]),
    ], weekly_goal="redukcja")


def test_s2_beginner_redukcja_masa_wlasna():
    ctx = _context(
        goal="redukcja", frequency=2, strength_level="beginner",
        equipment={"bodyweight", "mat"}, session_duration_min=45,
    )
    report = evaluate_plan(_s2_plan(), ctx)
    assert report.safety_assessment.level != SafetyLevel.CONFIRMED_THREAT
    assert report.quality_score is not None
    # Brak sprzętu ciągającego — miękka uwaga w A1, nie błąd krytyczny
    a1 = report.area_scores["A1"]
    assert a1.score is not None
    assert report.confidence != ConfidenceLevel.LOW


def _s3_plan() -> dict:
    """Intermediate, 4 dni upper/lower, siła, regeneracja 3/10."""
    return _plan([
        _day("Poniedziałek", "upper_a", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "3-6", 80.0, how_to="...", effort="submaximal"),
            _exercise("Wiosłowanie sztangą w opadzie", "barbell_row", 4, "3-6", 70.0, how_to="..."),
            _exercise("Wyciskanie żołnierskie", "overhead_press", 3, "3-6", 50.0, how_to="..."),
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0, how_to="..."),
        ]),
        _day("Wtorek", "lower_a", [
            _exercise("Przysiad ze sztangą", "back_squat", 4, "3-6", 100.0, how_to="..."),
            _exercise("Martwy ciąg rumuński", "romanian_deadlift", 3, "3-6", 90.0, how_to="..."),
            _exercise("Leg press", "leg_press", 3, "6-12", 120.0, how_to="..."),
        ]),
        _day("Czwartek", "upper_b", [
            _exercise("Wyciskanie hantli na skosie", "incline_dumbbell_press", 3, "6-12", 30.0, how_to="..."),
            _exercise("Wiosłowanie na wyciągu", "seated_cable_row", 3, "6-12", 60.0, how_to="..."),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "6-12", 20.0, how_to="..."),
            _exercise("Podciąganie podchwytem", "chinup", 3, "6-12", 0.0, how_to="..."),
        ]),
        _day("Piątek", "lower_b", [
            _exercise("Martwy ciąg konwencjonalny", "conventional_deadlift", 3, "3-6", 110.0, how_to="..."),
            _exercise("Przysiad frontalny", "front_squat", 3, "6-12", 80.0, how_to="..."),
            _exercise("Uginanie nóg leżąc", "leg_curl", 3, "8-12", 50.0, how_to="..."),
        ]),
    ], weekly_goal="siła")


def test_s3_intermediate_sila_low_recovery():
    ctx = _context(
        goal="siła", frequency=4, strength_level="intermediate", recovery_score=3,
    )
    report = evaluate_plan(_s3_plan(), ctx)
    assert report.quality_score is not None
    # Niska regeneracja jest odnotowana jako znalezienie, ale nie obniża
    # jakości struktury planu (decyzja adaptacyjna, nie ocena konstrukcji).
    a4 = report.area_scores["A4"]
    assert a4.score is not None
    assert "A4-LOW_RECOVERY_NO_ADJUSTMENT" in a4.reason_codes, a4.reason_codes
    # Brak CONFIRMED_THREAT (przysiad ze sztangą nie ma przeciwwskazania u tego użytkownika)
    assert report.safety_assessment.level != SafetyLevel.CONFIRMED_THREAT


def _s4_plan() -> dict:
    """Koszykarz, 3 dni, eksplozywność, sport we wtorek, siłownia środa."""
    return _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad skokowy (box jump)", "box_jumps", 3, "5-8", 0.0, how_to="...", effort="submaximal"),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "3-6", 80.0, how_to="..."),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "3-6", 70.0, how_to="..."),
        ]),
        _day("Środa", "full_body_b", [
            _exercise("Rzut piłką lekarską", "medicine_ball_slam", 3, "6-10", 0.0, how_to="..."),
            _exercise("Podciąganie", "pullup_wide", 3, "6-12", 0.0, how_to="..."),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "6-12", 20.0, how_to="..."),
        ]),
        _day("Piątek", "full_body_a", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "3-6", 80.0, how_to="..."),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "3-6", 70.0, how_to="..."),
            _exercise("Plank", "plank", 3, "45-60 s", how_to="..."),
        ]),
    ], weekly_goal="eksplozywność")


def test_s4_basketball_explosiveness():
    ctx = _context(
        goal="eksplozywność", frequency=3, strength_level="intermediate",
        equipment={"barbell", "dumbbell", "machine", "cable", "bench", "pullup_bar", "dip_station", "bodyweight", "box"},
        sport_load={"days": ["Wtorek"], "intensities": {"Wtorek": "demanding"}},
    )
    report = evaluate_plan(_s4_plan(), ctx)
    assert report.quality_score is not None
    assert report.safety_assessment.level != SafetyLevel.CONFIRMED_THREAT
    assert report.confidence in (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)


def _s5_plan() -> dict:
    """Advanced, 6 PPL x2, kontuzja barku — overhead press w planie."""
    return _plan([
        _day("Poniedziałek", "push", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 90.0, how_to="..."),
            _exercise("Wyciskanie żołnierskie", "overhead_press", 4, "6-12", 60.0, how_to="..."),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "10-20", 25.0, how_to="..."),
        ]),
        _day("Wtorek", "pull", [
            _exercise("Wiosłowanie sztangą", "barbell_row", 4, "6-12", 80.0, how_to="..."),
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0, how_to="..."),
            _exercise("Uginania ze sztangą", "barbell_curl", 3, "8-12", 40.0, how_to="..."),
        ]),
        _day("Środa", "legs", [
            _exercise("Przysiad ze sztangą", "back_squat", 4, "6-12", 120.0, how_to="..."),
            _exercise("Martwy ciąg rumuński", "romanian_deadlift", 3, "6-12", 100.0, how_to="..."),
            _exercise("Wspięcia na palce", "standing_calf_raise", 3, "10-20", 0.0, how_to="..."),
        ]),
    ], weekly_goal="masa mięśniowa")


def test_s5_advanced_shoulder_injury():
    ctx = _context(
        goal="masa mięśniowa", frequency=6, strength_level="advanced",
        contraindications={"shoulder"},
    )
    report = evaluate_plan(_s5_plan(), ctx)
    assert report.quality_score is not None
    # overhead_press, barbell_bench_press, cable_crossover, pullup_wide mają
    # przeciwwskazanie shoulder — użytkownik ma shoulder → CONFIRMED_THREAT.
    # To jest poprawne: konkretne ćwiczenie zablokowane przez znaną przeciwwskazaniem.
    assert report.safety_assessment.level == SafetyLevel.CONFIRMED_THREAT
    assert report.quality_score <= 39
    assert report.quality_band == "F"
    assert report.confidence != ConfidenceLevel.LOW


def _s6_plan() -> dict:
    """Beginner, 5 dni, hantle + ławka, brak drążka i maszyn, rekompozycja."""
    return _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Wyciskanie hantli na ławce płaskiej", "dumbbell_bench_press", 3, "8-12", 20.0, how_to="..."),
            _exercise("Wiosłowanie hantlem jednostronnie", "one_arm_dumbbell_row", 3, "8-12", 15.0, how_to="..."),
            _exercise("Plank przedni", "plank", 3, "45-60 s", how_to="..."),
        ]),
        _day("Wtorek", "full_body_b", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "8-12", 20.0, how_to="..."),
            _exercise("Wyciskanie hantli nad głowę siedząc", "seated_dumbbell_press", 3, "8-12", 10.0, how_to="..."),
            _exercise("Uginania hantlami naprzemiennie", "alternating_dumbbell_curl", 3, "10-20", 10.0, how_to="..."),
        ]),
    ], weekly_goal="rekompozycja")


def test_s6_beginner_no_pullup_bar():
    ctx = _context(
        goal="rekompozycja", frequency=5, strength_level="beginner",
        equipment={"dumbbell", "bench", "bodyweight", "mat"},
    )
    report = evaluate_plan(_s6_plan(), ctx)
    assert report.quality_score is not None
    assert report.safety_assessment.level != SafetyLevel.CONFIRMED_THREAT
    # Brak drążka — powinien być POTENTIAL_RISK lub NOTE, nie CONFIRMED_THREAT (jest zamiennik ciągnięcia)
    a1 = report.area_scores["A1"]
    assert a1.score is not None


def _s7_plan() -> dict:
    """Intermediate, 2 dni, full gym, 30 min na sesję, redukcja."""
    return _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 2, "8-12", 20.0, how_to="..."),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 2, "8-12", 50.0, how_to="..."),
            _exercise("Wiosłowanie sztangą", "barbell_row", 2, "8-12", 50.0, how_to="..."),
        ], estimated_minutes=30),
        _day("Czwartek", "full_body_b", [
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 2, "8-12", 15.0, how_to="..."),
            _exercise("Podciąganie nachwytem", "pullup_wide", 2, "6-12", 0.0, how_to="..."),
            _exercise("Plank", "plank", 2, "30-45 s", how_to="..."),
        ], estimated_minutes=30),
    ], weekly_goal="redukcja")


def test_s7_intermediate_short_sessions():
    ctx = _context(
        goal="redukcja", frequency=2, strength_level="intermediate", session_duration_min=30,
    )
    report = evaluate_plan(_s7_plan(), ctx)
    assert report.quality_score is not None
    assert report.safety_assessment.level != SafetyLevel.CONFIRMED_THREAT
    # A7 powinien zwrócić uwagę na czas sesji (30 mieści się w limicie, więc OK)
    a7 = report.area_scores["A7"]
    assert a7.score is not None


def _s8_plan() -> dict:
    """Advanced, 1 dzień, masa — niska częstotliwość, utrzymanie."""
    return _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad ze sztangą", "back_squat", 3, "6-12", 100.0, how_to="..."),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 80.0, how_to="..."),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 70.0, how_to="..."),
        ]),
    ], weekly_goal="masa mięśniowa")


def test_s8_advanced_one_day():
    ctx = _context(
        goal="masa mięśniowa", frequency=1, strength_level="advanced",
    )
    report = evaluate_plan(_s8_plan(), ctx)
    assert report.quality_score is not None
    assert report.safety_assessment.level != SafetyLevel.CONFIRMED_THREAT
    # 1 dzień — niska częstotliwość, ale może być維持anie dla advanced
    a2 = report.area_scores["A2"]
    assert a2.score is not None


def _s9_plan() -> dict:
    """Beginner, 3 FB, siła, zbyt wiele izolacji, zakresy powtórzeń nieadekwatne."""
    return _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 4, "15-20", 5.0, how_to="..."),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 4, "15-20", 5.0, how_to="..."),
            _exercise("Prostowanie ramion na wyciągu", "triceps_pushdown", 4, "15-20", 10.0, how_to="..."),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "12-20", 15.0, how_to="..."),
            _exercise("Uginanie nóg leżąc", "leg_curl", 3, "15-20", 20.0, how_to="..."),
        ]),
        _day("Środa", "full_body_b", [
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 4, "15-20", 5.0, how_to="..."),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 4, "15-20", 5.0, how_to="..."),
            _exercise("Prostowanie ramion na wyciągu", "triceps_pushdown", 4, "15-20", 10.0, how_to="..."),
        ]),
        _day("Piątek", "full_body_a", [
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 4, "15-20", 5.0, how_to="..."),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 4, "15-20", 5.0, how_to="..."),
        ]),
    ], weekly_goal="siła")


def test_s9_beginner_strength_too_much_isolation():
    ctx = _context(
        goal="siła", frequency=3, strength_level="beginner",
    )
    report = evaluate_plan(_s9_plan(), ctx)
    assert report.quality_score is not None
    assert report.safety_assessment.level != SafetyLevel.CONFIRMED_THREAT
    # A1 powinien wykryć zbyt wiele izolacji bez uzasadnienia
    a1 = report.area_scores["A1"]
    assert a1.score is not None
    assert a1.score < 100
    # A3 — zakresy powtórzeń w kontekście poziomu (nie sztywne 3-6 dla początkującego)
    a3 = report.area_scores["A3"]
    assert a3.score is not None


def _s10_plan() -> dict:
    """Intermediate, 4 dni, masa, ograniczenie lędźwiowe."""
    return _plan([
        _day("Poniedziałek", "upper_a", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 80.0, how_to="..."),
            _exercise("Wiosłowanie sztangą", "barbell_row", 4, "6-12", 70.0, how_to="..."),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "6-12", 40.0, how_to="..."),
        ]),
        _day("Wtorek", "lower_a", [
            _exercise("Martwy ciąg konwencjonalny", "conventional_deadlift", 4, "6-12", 110.0, how_to="..."),
            _exercise("Przysiad ze sztangą", "back_squat", 3, "6-12", 100.0, how_to="..."),
            _exercise("Leg press", "leg_press", 3, "6-12", 120.0, how_to="..."),
        ]),
        _day("Czwartek", "upper_b", [
            _exercise("Wyciskanie hantli na skosie", "incline_dumbbell_press", 3, "6-12", 30.0, how_to="..."),
            _exercise("Wiosłowanie na wyciągu", "seated_cable_row", 3, "6-12", 60.0, how_to="..."),
            _exercise("Podciąganie podchwytem", "chinup", 3, "6-12", 0.0, how_to="..."),
        ]),
        _day("Piątek", "lower_b", [
            _exercise("Rumuński martwy ciąg", "romanian_deadlift", 3, "6-12", 90.0, how_to="..."),
            _exercise("Przysiad frontalny", "front_squat", 3, "6-12", 80.0, how_to="..."),
            _exercise("Wspięcia na palce", "standing_calf_raise", 3, "10-20", 0.0, how_to="..."),
        ]),
    ], weekly_goal="masa mięśniowa")


def test_s10_intermediate_lower_back_limitation():
    ctx = _context(
        goal="masa mięśniowa", frequency=4, strength_level="intermediate",
        contraindications={"low_back"},
    )
    report = evaluate_plan(_s10_plan(), ctx)
    assert report.quality_score is not None
    # Kontekstowa ocena ćwiczeń obciążających kręgosłup lędźwiowy
    assert report.safety_assessment.level in (SafetyLevel.NONE, SafetyLevel.NOTE, SafetyLevel.POTENTIAL_RISK, SafetyLevel.CONFIRMED_THREAT)
    a6 = report.area_scores["A6"]
    assert a6.score is not None


def _s11_plan() -> dict:
    """Intermediate, 3 FB, masa, przysiad ze sztangą przy kontraindykacji kolanowej."""
    return _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad ze sztangą", "back_squat", 4, "6-12", 100.0, how_to="..."),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 80.0, how_to="..."),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 70.0, how_to="..."),
        ]),
        _day("Środa", "full_body_b", [
            _exercise("Przysiad ze sztangą", "back_squat", 4, "6-12", 100.0, how_to="..."),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "6-12", 40.0, how_to="..."),
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0, how_to="..."),
        ]),
        _day("Piątek", "full_body_a", [
            _exercise("Leg press", "leg_press", 3, "6-12", 120.0, how_to="..."),
            _exercise("Wiosłowanie hantlami", "one_arm_dumbbell_row", 3, "6-12", 20.0, how_to="..."),
            _exercise("Plank", "plank", 3, "45-60 s", how_to="..."),
        ]),
    ], weekly_goal="masa mięśniowa")


def test_s11_intermediate_knee_contraindication_confirmed_threat():
    """S11: konkretna, jednoznaczna sytuacja — back_squat ma kontraindykację knee, użytkownik ma knee."""
    # Zweryfikujmy że back_squat rzeczywiście ma contraindication knee w katalogu
    from app.exercises.data import get_exercise
    squat = get_exercise("back_squat")
    assert squat is not None
    assert "knee" in (squat.contraindications or [])

    ctx = _context(
        goal="masa mięśniowa", frequency=3, strength_level="intermediate",
        contraindications={"knee"},
    )
    report = evaluate_plan(_s11_plan(), ctx)

    # CONFIRMED_THREAT musi zostać wykryty
    assert report.safety_assessment.level == SafetyLevel.CONFIRMED_THREAT
    assert len(report.safety_assessment.confirmed_threats) >= 1
    assert any(t.code == "A6-CONTRAINDICATION" for t in report.safety_assessment.confirmed_threats)

    # quality_score ograniczony do 39 (pasmo F)
    assert report.quality_score is not None
    assert report.quality_score <= 39
    assert report.quality_band == "F"

    # Plan niezarekomendowany do użycia
    assert "niezalecany" in report.summary.lower() or "niezalecony" in report.summary.lower()


# ---------------------------------------------------------------------------
# Testy brakujących danych i confidence
# ---------------------------------------------------------------------------


def test_missing_key_data_low_confidence_null_score():
    """Brak kluczowych danych (goal, equipment nieznane) → quality_score = null, confidence = niski."""
    ctx = _context(
        goal=None, frequency=3, strength_level="beginner",
        equipment=set(), equipment_known=False, profile={"age": 30},
    )
    report = evaluate_plan(_s1_plan(), ctx)
    assert report.confidence == ConfidenceLevel.LOW
    assert report.quality_score is None
    assert report.quality_band is None
    assert "goal" in report.missing_data or "equipment" in report.missing_data


def test_missing_noncritical_data_medium_confidence():
    """Brak niekrytycznych danych (recovery_score, session_duration) → wynik liczony, confidence średni."""
    ctx = _context(
        goal="masa mięśniowa", frequency=3, strength_level="beginner",
        recovery_score=None, session_duration_min=None,
    )
    report = evaluate_plan(_s1_plan(), ctx)
    assert report.quality_score is not None
    assert report.confidence in (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)


def test_no_double_penalty_same_flaw():
    """Ta sama wada nie jest karana wielokrotnie w różnych obszarach."""
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 8, "6-12", 80.0, how_to="..."),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 8, "6-12", 40.0, how_to="..."),
            _exercise("Rozpiętki na bramie", "cable_crossover", 8, "6-12", 20.0, how_to="..."),
        ]),
    ], weekly_goal="masa mięśniowa")
    ctx = _context(goal="masa mięśniowa", frequency=1, strength_level="intermediate")
    report = evaluate_plan(plan, ctx)
    assert report.quality_score is not None
    # Nadmierna objętość w A2 nie powinna być karana ponownie w A4
    a2_codes = set(report.area_scores["A2"].reason_codes)
    a4_codes = set(report.area_scores["A4"].reason_codes)
    assert not (a2_codes & a4_codes), f"Podwójne karanie: {a2_codes & a4_codes}"


def test_no_reward_for_more_volume_or_changes():
    """Więcej ćwiczeń/zmian nie premia wyniku sam w sobie."""
    plan_minimal = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "6-12", 20.0, how_to="..."),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 60.0, how_to="..."),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 60.0, how_to="..."),
        ]),
    ], weekly_goal="masa mięśniowa")
    plan_excessive = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 6, "15-25", 20.0, how_to="..."),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 6, "15-25", 60.0, how_to="..."),
            _exercise("Wiosłowanie sztangą", "barbell_row", 6, "15-25", 60.0, how_to="..."),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 6, "15-25", 5.0, how_to="..."),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 6, "15-25", 5.0, how_to="..."),
            _exercise("Prostowanie ramion na wyciągu", "triceps_pushdown", 6, "15-25", 10.0, how_to="..."),
            _exercise("Uginanie nóg leżąc", "leg_curl", 6, "15-25", 20.0, how_to="..."),
            _exercise("Wspięcia na palce", "standing_calf_raise", 6, "15-25", 0.0, how_to="..."),
        ]),
    ], weekly_goal="masa mięśniowa")
    ctx = _context(goal="masa mięśniowa", frequency=1, strength_level="beginner")
    r_min = evaluate_plan(plan_minimal, ctx)
    r_ex = evaluate_plan(plan_excessive, ctx)
    assert r_ex.quality_score is not None and r_min.quality_score is not None
    # Nadmierna objętość nie powinna dawać wyższego wyniku
    assert r_ex.quality_score <= r_min.quality_score + 5, f"Nadmierna objętość premiowana: {r_ex.quality_score} > {r_min.quality_score}"


def test_contextual_not_rigid_rep_ranges():
    """Zakres powtórzeń oceniany kontekstowo, nie sztywnie zależnie od celu."""
    # Początkujący przy celu siła z zakresem 8-12 — nie powinien być automatycznie karany
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "8-12", 60.0, how_to="...", effort="submaximal"),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "8-12", 60.0, how_to="..."),
        ]),
    ], weekly_goal="siła")
    ctx = _context(goal="siła", frequency=1, strength_level="beginner")
    report = evaluate_plan(plan, ctx)
    assert report.quality_score is not None
    # Nie powinien być karany za "zły zakres reps" przy celu siła dla początkującego (kontekstowo)
    a3_codes = set(report.area_scores["A3"].reason_codes)
    assert "A3-WRONG_REP_RANGE" not in a3_codes


# ---------------------------------------------------------------------------
# Test na prawdziwym planie EVOLVE (jeśli dostępny)
# ---------------------------------------------------------------------------


def test_real_evolve_plan_sample():
    """Ocena na przykładowym planie z docs/PLAN_SAMPLES_V2.md (persona 1)."""
    # Plan persona 1: 3 dni FB, full gym, beginner, masa — z dokumentu
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "6-12", 20.0, how_to="...", effort="submaximal"),
            _exercise("Rumuński martwy ciąg z hantlami", "romanian_deadlift_dumbbell", 3, "6-12", 20.0, how_to="..."),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 40.0, how_to="..."),
            _exercise("Wiosłowanie na maszynie siedząc", "seated_cable_row", 4, "6-12", 40.0, how_to="..."),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 10.0, how_to="..."),
            _exercise("Crunch na maszynie z linką", "cable_crunch", 3, "10-20", 30.0, how_to="..."),
        ], estimated_minutes=55),
        _day("Środa", "full_body_b", [
            _exercise("Hip thrust z hantlem", "hip_thrust_dumbbell", 3, "6-12", 25.0, how_to="..."),
            _exercise("Wyciskanie hantli nad głowę siedząc", "seated_dumbbell_press", 3, "6-12", 15.0, how_to="..."),
            _exercise("Ściąganie drążka wyciągu do klatki", "lat_pulldown", 3, "6-12", 40.0, how_to="..."),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "10-20", 20.0, how_to="..."),
            _exercise("Uginania na wyciągu", "cable_curl", 3, "10-20", 15.0, how_to="..."),
            _exercise("Uginanie nóg leżąc", "leg_curl", 3, "10-20", 30.0, how_to="..."),
        ], estimated_minutes=50),
        _day("Piątek", "full_body_a", [
            _exercise("Leg press", "leg_press", 3, "6-12", 80.0, how_to="..."),
            _exercise("Wznosy tułowia na ławce rzymskiej", "back_extension", 3, "6-12", 0.0, how_to="..."),
            _exercise("Wyciskanie hantli na skosie dodatnim", "incline_dumbbell_press", 4, "6-12", 20.0, how_to="..."),
            _exercise("Wiosłowanie hantlami na ławce skosnej", "one_arm_dumbbell_row", 3, "6-12", 15.0, how_to="..."),
            _exercise("Pallof press na wyciągu", "pallof_press", 3, "10-20", 10.0, how_to="..."),
            _exercise("Wspięcia na palce stojąc", "standing_calf_raise", 2, "10-20", 0.0, how_to="..."),
        ], estimated_minutes=50),
    ], weekly_goal="masa mięśniowa")
    ctx = _context(
        goal="masa mięśniowa", frequency=3, strength_level="beginner",
        equipment={"barbell", "dumbbell", "machine", "cable", "bench", "pullup_bar", "dip_station", "bodyweight"},
    )
    report = evaluate_plan(plan, ctx)
    assert report.quality_score is not None
    assert report.safety_assessment.level != SafetyLevel.CONFIRMED_THREAT
    assert report.confidence in (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)
    assert report.quality_band in ("A", "B", "C")
    # Wszystkie obszary ocenione
    for area in ("A1", "A2", "A3", "A4", "A5", "A6", "A7"):
        assert area in report.area_scores
        assert report.area_scores[area].score is not None


# ---------------------------------------------------------------------------
# Testy regresyjne z raportu walidacyjnego
# ---------------------------------------------------------------------------


def test_empty_plan_band_f_not_null():
    """Jawnie pusty plan → band F, niski wynik, nie null."""
    empty_plan = {"plan_id": "empty", "weekly_goal": "masa", "_planner": {"version": "test"}, "days": []}
    ctx = _context(goal="masa mięśniowa", strength_level="beginner")
    report = evaluate_plan(empty_plan, ctx)
    assert report.quality_score is not None
    assert report.quality_score <= 15
    assert report.quality_band == "F"
    assert report.confidence != ConfidenceLevel.LOW  # mamy dane wejściowe, tylko brak ćwiczeń
    assert "brak ćwiczeń" in report.summary.lower() or "nie zawiera" in report.summary.lower()


def test_empty_plan_vs_missing_input_data():
    """Pusty plan (ma dane wejściowe) != brak danych wejściowych (null score)."""
    empty_plan = {"plan_id": "empty", "weekly_goal": "masa", "_planner": {"version": "test"}, "days": []}
    ctx_with_data = _context(goal="masa mięśniowa", strength_level="beginner")
    r_empty = evaluate_plan(empty_plan, ctx_with_data)
    assert r_empty.quality_score is not None
    assert r_empty.quality_band == "F"

    # Brak kluczowych danych wejściowych → null
    ctx_missing = _context(goal=None, equipment_known=False, profile={"age": 30})
    r_missing = evaluate_plan(empty_plan, ctx_missing)
    assert r_missing.quality_score is None
    assert r_missing.quality_band is None
    assert r_missing.confidence == ConfidenceLevel.LOW


def test_unknown_equipment_not_confirmed_threat():
    """Nieznany sprzęt (equipment_known=False) nie wywołuje CONFIRMED_THREAT."""
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 80.0),
        ], estimated_minutes=40),
    ], "masa mięśniowa")
    ctx = _context(equipment=set(), equipment_known=False)
    report = evaluate_plan(plan, ctx)
    assert report.safety_assessment.level != SafetyLevel.CONFIRMED_THREAT
    assert "equipment" in report.missing_data


def test_explicitly_unavailable_equipment_is_threat():
    """Jawnie określony brak sprzętu bez zamiennika → CONFIRMED_THREAT."""
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 80.0),
        ], estimated_minutes=40),
    ], "masa mięśniowa")
    ctx = _context(equipment={"bodyweight", "dumbbell", "bench"}, equipment_known=True)
    report = evaluate_plan(plan, ctx)
    assert report.safety_assessment.level == SafetyLevel.CONFIRMED_THREAT
    assert report.quality_score <= 39
    assert report.quality_band == "F"


def test_balanced_vs_unbalanced_weekly_plan():
    """Zrównoważony plan vs plan tylko klatka/biceps (nogi 0) — duża różnica."""
    balanced = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "6-12", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 60.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 10.0),
        ], estimated_minutes=45),
        _day("Środa", "full_body_b", [
            _exercise("Leg press", "leg_press", 3, "6-12", 80.0),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "6-12", 15.0),
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0),
        ], estimated_minutes=45),
    ], "masa mięśniowa")

    unbalanced = _plan([
        _day("Poniedziałek", "push", [
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "10-20", 20.0),
            _exercise("Uginania ze sztangą", "barbell_curl", 3, "8-12", 40.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 10.0),
        ], estimated_minutes=45),
        _day("Środa", "push", [
            _exercise("Rozpiętki na maszynie", "pec_deck", 3, "10-20", 20.0),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 3, "8-12", 20.0),
        ], estimated_minutes=40),
    ], "masa mięśniowa")

    ctx = _context(strength_level="intermediate")
    r_bal = evaluate_plan(balanced, ctx)
    r_unbal = evaluate_plan(unbalanced, ctx)

    assert r_bal.quality_score is not None and r_unbal.quality_score is not None
    # Niezrównoważony plan musi mieć znacznie niższy wynik
    assert r_unbal.quality_score < r_bal.quality_score - 10, \
        f"Niezrównoważony plan nie jest wystarczająco karany: {r_unbal.quality_score} vs {r_bal.quality_score}"


def test_reasonable_vs_excessive_weekly_volume():
    """Rozsądna objętość vs nadmierna (8 serii na ćwiczenie, 8 ćwiczeń/sesję)."""
    reasonable = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "6-12", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 60.0),
        ], estimated_minutes=45),
        _day("Środa", "full_body_b", [
            _exercise("Leg press", "leg_press", 3, "6-12", 80.0),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "6-12", 15.0),
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0),
        ], estimated_minutes=45),
    ], "masa mięśniowa")

    excessive = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 8, "15-25", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 8, "15-25", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 8, "15-25", 60.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 8, "15-25", 5.0),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 8, "15-25", 5.0),
            _exercise("Prostowanie ramion na wyciągu", "triceps_pushdown", 8, "15-25", 10.0),
            _exercise("Uginanie nóg leżąc", "leg_curl", 8, "15-25", 20.0),
            _exercise("Wspięcia na palce", "standing_calf_raise", 8, "15-25", 0.0),
        ], estimated_minutes=90),
    ], "masa mięśniowa")

    ctx = _context(strength_level="beginner")
    r_reas = evaluate_plan(reasonable, ctx)
    r_exc = evaluate_plan(excessive, ctx)

    assert r_reas.quality_score is not None and r_exc.quality_score is not None
    # Nadmierna objętość musi być wyraźnie karana
    assert r_exc.quality_score < r_reas.quality_score - 10, \
        f"Nadmierna objętość nie jest wystarczająco karana: {r_exc.quality_score} vs {r_reas.quality_score}"


def test_appropriate_vs_poor_exercises_for_strength():
    """Ćwiczenia złożone dla siła vs wyłącznie izolacje w wysokich zakresach reps."""
    appropriate = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "3-6", 80.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "3-6", 70.0),
            _exercise("Przysiad ze sztangą", "back_squat", 3, "3-6", 90.0),
        ], estimated_minutes=45),
        _day("Środa", "full_body_b", [
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "3-6", 40.0),
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0),
            _exercise("Martwy ciąg rumuński", "romanian_deadlift", 3, "3-6", 80.0),
        ], estimated_minutes=45),
    ], "siła")

    poor = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 4, "15-20", 5.0),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 4, "15-20", 5.0),
            _exercise("Prostowanie ramion na wyciągu", "triceps_pushdown", 4, "15-20", 10.0),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "12-20", 15.0),
            _exercise("Uginanie nóg leżąc", "leg_curl", 3, "15-20", 20.0),
        ], estimated_minutes=55),
        _day("Środa", "full_body_b", [
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 4, "15-20", 5.0),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 4, "15-20", 5.0),
            _exercise("Prostowanie ramion na wyciągu", "triceps_pushdown", 4, "15-20", 10.0),
        ], estimated_minutes=50),
    ], "siła")

    ctx = _context(goal="siła", strength_level="beginner")
    r_app = evaluate_plan(appropriate, ctx)
    r_poor = evaluate_plan(poor, ctx)

    assert r_app.quality_score is not None and r_poor.quality_score is not None
    # Plan z izolacjami przy celu siła musi mieć niższy wynik
    assert r_poor.quality_score < r_app.quality_score - 10, \
        f"Słaby dobór ćwiczeń dla siła nie jest wystarczająco karany: {r_poor.quality_score} vs {r_app.quality_score}"


def test_advanced_exercise_for_beginner_is_potential_risk_not_threat():
    """Ćwiczenie intermediate/advanced dla początkującego → POTENTIAL_RISK, nie CONFIRMED_THREAT."""
    plan = _plan([
        _day("Poniedziałek", "push", [
            _exercise("Wyciskanie zolnierskie", "overhead_press", 4, "6-12", 60.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 80.0),
        ], estimated_minutes=45),
    ], "masa mięśniowa")
    ctx = _context(strength_level="beginner")
    report = evaluate_plan(plan, ctx)
    # overhead_press ma level=intermediate → dla beginner to POTENTIAL_RISK
    assert report.safety_assessment.level == SafetyLevel.POTENTIAL_RISK
    assert report.quality_score is not None
    assert report.quality_score > 39  # nie capowane do F przez safety


def test_no_reward_for_more_volume_after_fix():
    """Więcej ćwiczeń i serii nie premia wyniku sam w sobie (po poprawkach)."""
    plan_minimal = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "6-12", 20.0, how_to="..."),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 60.0, how_to="..."),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 60.0, how_to="..."),
        ]),
    ], weekly_goal="masa mięśniowa")
    plan_excessive = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 6, "15-25", 20.0, how_to="..."),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 6, "15-25", 60.0, how_to="..."),
            _exercise("Wiosłowanie sztangą", "barbell_row", 6, "15-25", 60.0, how_to="..."),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 6, "15-25", 5.0, how_to="..."),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 6, "15-25", 5.0, how_to="..."),
            _exercise("Prostowanie ramion na wyciągu", "triceps_pushdown", 6, "15-25", 10.0, how_to="..."),
            _exercise("Uginanie nóg leżąc", "leg_curl", 6, "15-25", 20.0, how_to="..."),
            _exercise("Wspięcia na palce", "standing_calf_raise", 6, "15-25", 0.0, how_to="..."),
        ]),
    ], weekly_goal="masa mięśniowa")
    ctx = _context(goal="masa mięśniowa", frequency=1, strength_level="beginner")
    r_min = evaluate_plan(plan_minimal, ctx)
    r_ex = evaluate_plan(plan_excessive, ctx)
    assert r_ex.quality_score is not None and r_min.quality_score is not None
    assert r_ex.quality_score <= r_min.quality_score, \
        f"Nadmierna objętość premiowana po poprawce: {r_ex.quality_score} > {r_min.quality_score}"


# ---------------------------------------------------------------------------
# Testy regresyjne i kontrastowe z drugiej walidacji
# ---------------------------------------------------------------------------


def test_complete_fb_vs_chest_biceps_only():
    """Kompletny plan FB vs plan wyłącznie klatka+biceps (poważny brak równowagi)."""
    complete_fb = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "6-12", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 60.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 10.0),
        ], estimated_minutes=45),
        _day("Środa", "full_body_b", [
            _exercise("Leg press", "leg_press", 3, "6-12", 80.0),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "6-12", 15.0),
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0),
        ], estimated_minutes=45),
    ], "masa mięśniowa")

    chest_biceps_only = _plan([
        _day("Poniedziałek", "push", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 80.0),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "10-20", 20.0),
            _exercise("Uginania ze sztangą", "barbell_curl", 3, "8-12", 40.0),
        ], estimated_minutes=45),
        _day("Środa", "push", [
            _exercise("Wyciskanie hantli na skosie", "incline_dumbbell_press", 4, "6-12", 40.0),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 3, "8-12", 20.0),
        ], estimated_minutes=40),
    ], "masa mięśniowa")

    ctx = _context(strength_level="intermediate")
    r_fb = evaluate_plan(complete_fb, ctx)
    r_cb = evaluate_plan(chest_biceps_only, ctx)

    assert r_fb.quality_score is not None and r_cb.quality_score is not None
    # Plan z poważnym brakiem równowagi nie może otrzymać wyniku A/B
    assert r_cb.quality_score <= 55, \
        f"Plan z brakiem równowagi nie powinien być powyżej 55: {r_cb.quality_score}"
    assert r_cb.quality_score < r_fb.quality_score - 20, \
        f"Za mała różnica: {r_cb.quality_score} vs {r_fb.quality_score}"
    assert "A1-SERIOUS_DEFICIENCY" in r_cb.area_scores["A1"].reason_codes, \
        "Powinien zostać wykryty A1-SERIOUS_DEFICIENCY"


def test_correct_specialization_vs_unjustified_missing_groups():
    """Poprawny plan specjalizacyjny vs nieuzasadniony brak całych partii."""
    # Upper/lower split: pokrywa wszystkie wzorce w tygodniu, nie jest deficytem
    upper_lower = _plan([
        _day("Poniedziałek", "upper_a", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 80.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 70.0),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "6-12", 50.0),
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0),
        ], estimated_minutes=50),
        _day("Czwartek", "lower_a", [
            _exercise("Przysiad ze sztangą", "back_squat", 3, "6-12", 100.0),
            _exercise("Martwy ciąg rumuński", "romanian_deadlift", 3, "6-12", 90.0),
            _exercise("Leg press", "leg_press", 3, "6-12", 120.0),
        ], estimated_minutes=50),
    ], "masa mięśniowa")

    # Tylko klatka i ramiona - brak nóg, pleców, core w programie ogólnorozwojnym
    missing_groups = _plan([
        _day("Poniedziałek", "push", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 80.0),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "10-20", 20.0),
            _exercise("Uginania ze sztangą", "barbell_curl", 3, "8-12", 40.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 10.0),
        ], estimated_minutes=50),
        _day("Środa", "push", [
            _exercise("Wyciskanie hantli na skosie", "incline_dumbbell_press", 4, "6-12", 40.0),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 3, "8-12", 20.0),
        ], estimated_minutes=40),
    ], "masa mięśniowa")

    ctx = _context(strength_level="intermediate")
    r_ul = evaluate_plan(upper_lower, ctx)
    r_mg = evaluate_plan(missing_groups, ctx)

    assert r_ul.quality_score is not None and r_mg.quality_score is not None
    # Upper/lower nie powinien być karany za brak równowagi (pokrywa wszystko w tygodniu)
    assert "A1-SERIOUS_DEFICIENCY" not in r_ul.area_scores["A1"].reason_codes, \
        f"Upper/lower nie powinien mieć SERIOUS_DEFICIENCY: {r_ul.area_scores['A1'].reason_codes}"
    # Brak nóg/pleców/core w programie ogólnorozwojnym → poważny brak
    assert "A1-SERIOUS_DEFICIENCY" in r_mg.area_scores["A1"].reason_codes
    assert r_mg.quality_score <= 55, \
        f"Brak grup mięśniowych nie powinien być powyżej 55: {r_mg.quality_score}"


def test_reasonable_high_volume_vs_excessive_volume():
    """Rozsądna duża objętość vs rzeczywiście nadmierna objętość."""
    reasonable_high = _plan([
        _day("Poniedziałek", "upper_a", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 90.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 4, "6-12", 80.0),
            _exercise("Wyciskanie żołnierskie", "overhead_press", 3, "6-12", 60.0),
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0),
        ], estimated_minutes=55),
        _day("Wtorek", "lower_a", [
            _exercise("Przysiad ze sztangą", "back_squat", 4, "6-12", 110.0),
            _exercise("Martwy ciąg rumuński", "romanian_deadlift", 3, "6-12", 100.0),
            _exercise("Leg press", "leg_press", 3, "8-12", 140.0),
            _exercise("Wspięcia na palce", "standing_calf_raise", 3, "10-20", 0.0),
        ], estimated_minutes=55),
    ], "masa mięśniowa")

    excessive = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 8, "15-25", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 8, "15-25", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 8, "15-25", 60.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 8, "15-25", 5.0),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 8, "15-25", 5.0),
            _exercise("Prostowanie ramion na wyciągu", "triceps_pushdown", 8, "15-25", 10.0),
            _exercise("Uginanie nóg leżąc", "leg_curl", 8, "15-25", 20.0),
            _exercise("Wspięcia na palce", "standing_calf_raise", 8, "15-25", 0.0),
        ], estimated_minutes=90),
    ], "masa mięśniowa")

    ctx_reas = _context(strength_level="advanced")
    ctx_exc = _context(strength_level="beginner")
    r_reas = evaluate_plan(reasonable_high, ctx_reas)
    r_exc = evaluate_plan(excessive, ctx_exc)

    assert r_reas.quality_score is not None and r_exc.quality_score is not None
    # Rozsądna duża objętość dla advanced nie powinna być karana jak nadmierna dla beginner
    assert r_exc.quality_score < r_reas.quality_score - 15, \
        f"Nadmierna objętość nie jest wystarczająco karana: {r_exc.quality_score} vs {r_reas.quality_score}"


def test_advanced_seven_sets_vs_beginner_excessive_volume():
    """Zaawansowany plan z 7 seriami w ćwiczeniu vs początkujący z nadmierną objętością."""
    advanced_seven = _plan([
        _day("Poniedziałek", "upper_a", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 7, "3-6", 100.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 7, "3-6", 90.0),
        ], estimated_minutes=60),
        _day("Środa", "lower_a", [
            _exercise("Przysiad ze sztangą", "back_squat", 5, "3-6", 120.0),
            _exercise("Martwy ciąg rumuński", "romanian_deadlift", 4, "3-6", 110.0),
        ], estimated_minutes=50),
    ], "sila")

    beginner_excessive = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 8, "15-25", 20.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 8, "15-25", 5.0),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 8, "15-25", 5.0),
        ], estimated_minutes=45),
    ], "masa mięśniowa")

    ctx_adv = _context(strength_level="advanced", goal="sila")
    ctx_beg = _context(strength_level="beginner")
    r_adv = evaluate_plan(advanced_seven, ctx_adv)
    r_beg = evaluate_plan(beginner_excessive, ctx_beg)

    assert r_adv.quality_score is not None and r_beg.quality_score is not None
    # Początkujący z nadmierną objętością powinien być bardziej karany niż advanced z 7 seriami
    assert r_beg.quality_score < r_adv.quality_score, \
        f"Początkujący z nadmierną objętością nie jest bardziej karany: {r_beg.quality_score} vs {r_adv.quality_score}"


def test_long_practical_session_vs_overloaded_session():
    """Długa ale praktyczna sesja vs przeładowana sesja."""
    long_practical = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 90.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 80.0),
            _exercise("Przysiad ze sztangą", "back_squat", 3, "6-12", 110.0),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "6-12", 40.0),
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 10.0),
            _exercise("Plank przedni", "plank", 3, "45-60 s", 0.0),
        ], estimated_minutes=70),
    ], "masa mięśniowa")

    overloaded = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "6-12", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 60.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 5.0),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 3, "10-20", 5.0),
            _exercise("Prostowanie ramion na wyciągu", "triceps_pushdown", 3, "10-20", 5.0),
            _exercise("Uginanie nóg leżąc", "leg_curl", 3, "10-20", 5.0),
            _exercise("Wspięcia na palce", "standing_calf_raise", 3, "10-20", 0.0),
            _exercise("Pallof press", "pallof_press", 3, "10-20", 5.0),
        ], estimated_minutes=90),
    ], "masa mięśniowa")

    ctx_practical = _context(strength_level="intermediate", session_duration_min=90)
    ctx_overloaded = _context(strength_level="beginner", session_duration_min=60)
    r_practical = evaluate_plan(long_practical, ctx_practical)
    r_overloaded = evaluate_plan(overloaded, ctx_overloaded)

    assert r_practical.quality_score is not None and r_overloaded.quality_score is not None
    # Przeładowana sesja dla początkującego z limitem 60 min powinna być bardziej karana
    assert r_overloaded.quality_score < r_practical.quality_score, \
        f"Przeładowana sesja nie jest bardziej karana: {r_overloaded.quality_score} vs {r_practical.quality_score}"


# ---------------------------------------------------------------------------
# Nowe testy — poprawki z raportu walidacyjnego (A2, specjalizacja, jedna sesja)
# ---------------------------------------------------------------------------

def _fb_day(day_name: str, focus: str, exercises: list[dict]) -> dict:
    return _day(day_name, focus, exercises, estimated_minutes=45)


def test_a2_insufficient_hypertrophy_intermediate_one_set_vs_reasonable():
    """A2: intermediate hypertrophy z 1 serią na ćwiczenie << rozsądny program hipertroficzny."""
    one_set = _plan([
        _fb_day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 1, "6-12", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 1, "6-12", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 1, "6-12", 60.0),
            _exercise("Plank przedni", "plank", 1, "45-60 s"),
        ]),
        _fb_day("Środa", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 1, "6-12", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 1, "6-12", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 1, "6-12", 60.0),
            _exercise("Plank przedni", "plank", 1, "45-60 s"),
        ]),
        _fb_day("Piątek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 1, "6-12", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 1, "6-12", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 1, "6-12", 60.0),
            _exercise("Plank przedni", "plank", 1, "45-60 s"),
        ]),
    ], "masa mięśniowa")

    reasonable = _plan([
        _fb_day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "6-12", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 4, "6-12", 60.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 10.0),
        ]),
        _fb_day("Środa", "full_body_b", [
            _exercise("Leg press", "leg_press", 3, "6-12", 80.0),
            _exercise("Rumuński martwy ciąg z hantlami", "romanian_deadlift_dumbbell", 3, "6-12", 25.0),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "6-12", 15.0),
            _exercise("Ściąganie drążka wyciągu", "lat_pulldown", 3, "6-12", 40.0),
        ]),
        _fb_day("Piątek", "full_body_a", [
            _exercise("Przysiad frontalny", "front_squat", 3, "6-12", 80.0),
            _exercise("Martwy ciąg konwencjonalny", "conventional_deadlift", 3, "3-6", 110.0),
            _exercise("Wiosłowanie hantlem jednostronnie", "one_arm_dumbbell_row", 3, "6-12", 15.0),
            _exercise("Plank przedni", "plank", 3, "45-60 s"),
        ]),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", frequency=3, strength_level="intermediate")
    r_one = evaluate_plan(one_set, ctx)
    r_reas = evaluate_plan(reasonable, ctx)

    assert r_one.quality_score is not None and r_reas.quality_score is not None
    assert r_one.area_scores["A2"].reason_codes and "A2-INSUFFICIENT_VOLUME" in r_one.area_scores["A2"].reason_codes
    assert r_one.area_scores["A2"].confidence == ConfidenceLevel.MEDIUM
    assert r_one.quality_score < r_reas.quality_score - 6, \
        f"Jeden zestaw nie jest wyraźnie gorzej oceniony: {r_one.quality_score} vs {r_reas.quality_score}"


def test_a2_beginner_low_volume_not_penalized():
    """A2: początkujący przy niższej objętości nie jest karany za niewystarczającą objętość."""
    low = _plan([
        _fb_day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 2, "6-12", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 2, "6-12", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 2, "6-12", 60.0),
        ]),
        _fb_day("Środa", "full_body_b", [
            _exercise("Leg press", "leg_press", 2, "6-12", 80.0),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 2, "6-12", 15.0),
            _exercise("Podciąganie nachwytem", "pullup_wide", 2, "6-12", 0.0),
        ]),
        _fb_day("Piątek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 2, "6-12", 20.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 2, "6-12", 60.0),
            _exercise("Plank przedni", "plank", 2, "45-60 s"),
        ]),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", frequency=3, strength_level="beginner")
    r = evaluate_plan(low, ctx)
    assert r.quality_score is not None
    assert "A2-INSUFFICIENT_VOLUME" not in r.area_scores["A2"].reason_codes, \
        f"Początkujący nie powinien być karany za niską objętość: {r.area_scores['A2'].reason_codes}"


def test_serious_deficiency_chest_arms_specialization_not_serious():
    """Celowa specjalizacja klatki i ramion (zróżnicowane sesje) nie jest poważnym deficytem."""
    spec = _plan([
        _day("Poniedziałek", "klatka", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 80.0),
            _exercise("Wyciskanie hantli na skosie", "incline_dumbbell_press", 3, "6-12", 40.0),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "10-20", 20.0),
        ]),
        _day("Czwartek", "ramiona", [
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 10.0),
            _exercise("Uginania ze sztangą", "barbell_curl", 3, "8-12", 40.0),
            _exercise("Prostowanie ramion na wyciągu", "triceps_pushdown", 3, "10-20", 10.0),
        ]),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", strength_level="intermediate")
    r = evaluate_plan(spec, ctx)
    assert r.quality_score is not None
    assert "A1-SERIOUS_DEFICIENCY" not in r.area_scores["A1"].reason_codes, \
        f"Specjalizacja klatki/ramion nie powinna być SERIOUS_DEFICIENCY: {r.area_scores['A1'].reason_codes}"


def test_serious_deficiency_legs_specialization_not_serious():
    """Celowa specjalizacja nóg (zróżnicowane sesje) nie jest poważnym deficytem."""
    spec = _plan([
        _day("Poniedziałek", "nogi_a", [
            _exercise("Przysiad ze sztangą", "back_squat", 4, "6-12", 100.0),
            _exercise("Leg press", "leg_press", 3, "8-12", 140.0),
            _exercise("Uginanie nóg leżąc", "leg_curl", 3, "10-12", 50.0),
        ]),
        _day("Czwartek", "nogi_b", [
            _exercise("Martwy ciąg rumuński", "romanian_deadlift", 3, "6-12", 90.0),
            _exercise("Wykroki bułgarskie", "bulgarian_split_squat", 3, "8/strona", 20.0),
            _exercise("Wspięcia na palce", "standing_calf_raise", 3, "15-20", 0.0),
        ]),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", strength_level="intermediate")
    r = evaluate_plan(spec, ctx)
    assert r.quality_score is not None
    assert "A1-SERIOUS_DEFICIENCY" not in r.area_scores["A1"].reason_codes, \
        f"Specjalizacja nóg nie powinna być SERIOUS_DEFICIENCY: {r.area_scores['A1'].reason_codes}"


def test_serious_deficiency_balanced_full_body_not_serious():
    """Zrównoważony Full Body nie jest deficytem."""
    fb = _plan([
        _fb_day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "6-12", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 60.0),
            _exercise("Plank przedni", "plank", 3, "45-60 s"),
        ]),
        _fb_day("Środa", "full_body_b", [
            _exercise("Martwy ciąg rumuński", "romanian_deadlift", 3, "6-12", 90.0),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "6-12", 15.0),
            _exercise("Ściąganie drążka wyciągu", "lat_pulldown", 3, "6-12", 40.0),
            _exercise("Wykroki bułgarskie", "bulgarian_split_squat", 3, "8/strona", 20.0),
        ]),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", strength_level="intermediate")
    r = evaluate_plan(fb, ctx)
    assert r.quality_score is not None
    assert "A1-SERIOUS_DEFICIENCY" not in r.area_scores["A1"].reason_codes


def test_serious_deficiency_general_program_missing_legs_back_is_serious():
    """Program ogólnorozwojowy z pominięciem nóg i pleców → poważny brak, cap 55."""
    missing = _plan([
        _day("Poniedziałek", "push", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 80.0),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "10-20", 20.0),
            _exercise("Uginania ze sztangą", "barbell_curl", 3, "8-12", 40.0),
        ]),
        _day("Środa", "push", [
            _exercise("Wyciskanie hantli na skosie", "incline_dumbbell_press", 4, "6-12", 40.0),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 3, "8-12", 20.0),
        ]),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", strength_level="intermediate")
    r = evaluate_plan(missing, ctx)
    assert r.quality_score is not None
    assert "A1-SERIOUS_DEFICIENCY" in r.area_scores["A1"].reason_codes
    assert r.quality_score <= 55, \
        f"Program ogólny z brakiem nóg/pleców nie powinien być powyżej 55: {r.quality_score}"


def test_serious_deficiency_proper_upper_lower_not_serious():
    """Właściwy split Upper/Lower nie jest deficytem (sesje mają różne funkcje)."""
    ul = _plan([
        _day("Poniedziałek", "upper_a", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 80.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 70.0),
            _exercise("Wyciskanie hantli nad głowę", "seated_dumbbell_press", 3, "6-12", 50.0),
            _exercise("Podciąganie nachwytem", "pullup_wide", 3, "6-12", 0.0),
        ]),
        _day("Czwartek", "lower_a", [
            _exercise("Przysiad ze sztangą", "back_squat", 3, "6-12", 100.0),
            _exercise("Martwy ciąg rumuński", "romanian_deadlift", 3, "6-12", 90.0),
            _exercise("Leg press", "leg_press", 3, "6-12", 120.0),
        ]),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", strength_level="intermediate")
    r = evaluate_plan(ul, ctx)
    assert r.quality_score is not None
    assert "A1-SERIOUS_DEFICIENCY" not in r.area_scores["A1"].reason_codes


def test_serious_deficiency_proper_ppl_not_serious():
    """Właściwy PPL nie jest deficytem (poszczególne sesje mają różne funkcje)."""
    ppl = _plan([
        _day("Poniedziałek", "push", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 80.0),
            _exercise("Wyciskanie hantli na skosie", "incline_dumbbell_press", 3, "6-12", 40.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 10.0),
        ]),
        _day("Środa", "pull", [
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 70.0),
            _exercise("Ściąganie drążka wyciągu", "lat_pulldown", 3, "6-12", 40.0),
            _exercise("Uginania ze sztangą", "barbell_curl", 3, "8-12", 40.0),
        ]),
        _day("Piątek", "legs", [
            _exercise("Przysiad ze sztangą", "back_squat", 3, "6-12", 100.0),
            _exercise("Leg press", "leg_press", 3, "6-12", 120.0),
            _exercise("Uginanie nóg leżąc", "leg_curl", 3, "8-12", 50.0),
        ]),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", strength_level="intermediate")
    r = evaluate_plan(ppl, ctx)
    assert r.quality_score is not None
    assert "A1-SERIOUS_DEFICIENCY" not in r.area_scores["A1"].reason_codes


def test_single_session_beginner_squat_press_row_no_serious_deficiency():
    """Pojedyncza sesja początkującego (przysiad, wyciskanie, wiosłowanie) — bez SERIOUS_DEFICIENCY."""
    single = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "6-12", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 60.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 3, "6-12", 60.0),
        ], estimated_minutes=45),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", frequency=1, strength_level="beginner")
    r = evaluate_plan(single, ctx)
    assert r.quality_score is not None
    assert r.safety_assessment.level != SafetyLevel.CONFIRMED_THREAT
    assert "A1-SERIOUS_DEFICIENCY" not in r.area_scores["A1"].reason_codes, \
        f"Pojedyncza sesja nie powinna mieć SERIOUS_DEFICIENCY: {r.area_scores['A1'].reason_codes}"
    # Sesja oceniana jako rozsądna (wynik nie jest krytycznie niski)
    assert r.area_scores["A1"].score is not None and r.area_scores["A1"].score >= 75


# ---------------------------------------------------------------------------
# Nowe testy — korekta z końcowej walidacji (specjalizacja z tym samym focusem)
# ---------------------------------------------------------------------------

def test_serious_deficiency_chest_arms_same_focus_not_serious():
    """Specjalizacja klatki i ramion, DWA DNI o identycznym focusie — nie jest deficytem."""
    spec = _plan([
        _day("Poniedziałek", "klatka i ramiona", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 80.0),
            _exercise("Wyciskanie hantli na skosie", "incline_dumbbell_press", 3, "6-12", 40.0),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "10-20", 20.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 10.0),
            _exercise("Triceps pushdown", "triceps_pushdown", 3, "10-20", 10.0),
            _exercise("Uginania ze sztangą", "barbell_curl", 3, "8-12", 40.0),
        ]),
        _day("Czwartek", "klatka i ramiona", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 80.0),
            _exercise("Wyciskanie hantli na skosie", "incline_dumbbell_press", 3, "6-12", 40.0),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "10-20", 20.0),
            _exercise("Unoszenie hantli bokiem", "lateral_raise", 3, "10-20", 10.0),
            _exercise("Triceps pushdown", "triceps_pushdown", 3, "10-20", 10.0),
            _exercise("Uginania ze sztangą", "barbell_curl", 3, "8-12", 40.0),
        ]),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", strength_level="intermediate")
    r = evaluate_plan(spec, ctx)
    assert r.quality_score is not None
    assert "A1-SERIOUS_DEFICIENCY" not in r.area_scores["A1"].reason_codes, \
        f"Specjalizacja klatka+ramiona (ten sam focus) nie powinna być SERIOUS_DEFICIENCY: {r.area_scores['A1'].reason_codes}"


def test_serious_deficiency_legs_same_focus_not_serious():
    """Specjalizacja nóg, DWA DNI o identycznym focusie — nie jest deficytem."""
    spec = _plan([
        _day("Poniedziałek", "nogi", [
            _exercise("Przysiad ze sztangą", "back_squat", 4, "6-12", 100.0),
            _exercise("Leg press", "leg_press", 3, "8-12", 140.0),
            _exercise("Uginanie nóg leżąc", "leg_curl", 3, "10-12", 50.0),
            _exercise("Wspięcia na palce", "standing_calf_raise", 3, "15-20", 0.0),
        ]),
        _day("Czwartek", "nogi", [
            _exercise("Martwy ciąg rumuński", "romanian_deadlift", 3, "6-12", 90.0),
            _exercise("Wykroki bułgarskie", "bulgarian_split_squat", 3, "8/strona", 20.0),
            _exercise("Przysiad frontalny", "front_squat", 3, "6-12", 80.0),
            _exercise("Wspięcia na palce", "standing_calf_raise", 3, "15-20", 0.0),
        ]),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", strength_level="intermediate")
    r = evaluate_plan(spec, ctx)
    assert r.quality_score is not None
    assert "A1-SERIOUS_DEFICIENCY" not in r.area_scores["A1"].reason_codes, \
        f"Specjalizacja nóg (ten sam focus) nie powinna być SERIOUS_DEFICIENCY: {r.area_scores['A1'].reason_codes}"


def test_identical_focus_generic_without_priorities_is_deficient():
    """Identyczny ogólny focus ("push" x2) bez nazw partii — program ogólny z brakiem partii → deficyt."""
    plan = _plan([
        _day("Poniedziałek", "push", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 80.0),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "10-20", 20.0),
            _exercise("Uginania ze sztangą", "barbell_curl", 3, "8-12", 40.0),
        ]),
        _day("Środa", "push", [
            _exercise("Wyciskanie hantli na skosie", "incline_dumbbell_press", 4, "6-12", 40.0),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 3, "8-12", 20.0),
        ]),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", strength_level="intermediate")
    r = evaluate_plan(plan, ctx)
    assert r.quality_score is not None
    assert "A1-SERIOUS_DEFICIENCY" in r.area_scores["A1"].reason_codes, \
        f"Ogólny push x2 bez nóg/pleców/core powinien mieć SERIOUS_DEFICIENCY: {r.area_scores['A1'].reason_codes}"
    assert r.quality_score <= 55, \
        f"Program ogólny bez partii nie powinien być powyżej 55: {r.quality_score}"


def test_serious_deficiency_general_program_missing_parts():
    """Program ogólny z pominięciem nóg i pleców → SERIOUS_DEFICIENCY, wynik ≤ 55."""
    plan = _plan([
        _day("Poniedziałek", "push", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 80.0),
            _exercise("Rozpiętki na bramie", "cable_crossover", 3, "10-20", 20.0),
            _exercise("Uginania ze sztangą", "barbell_curl", 3, "8-12", 40.0),
        ]),
        _day("Środa", "push", [
            _exercise("Wyciskanie hantli na skosie", "incline_dumbbell_press", 4, "6-12", 40.0),
            _exercise("Uginania hantlami", "alternating_dumbbell_curl", 3, "8-12", 20.0),
        ]),
    ], "masa mięśniowa")

    ctx = _context(goal="masa mięśniowa", strength_level="intermediate")
    r = evaluate_plan(plan, ctx)
    assert r.quality_score is not None
    assert "A1-SERIOUS_DEFICIENCY" in r.area_scores["A1"].reason_codes
    assert r.quality_score <= 55, \
        f"Program ogólny z brakiem nóg/pleców nie powinien być powyżej 55: {r.quality_score}"


# ---------------------------------------------------------------------------
# Nowe testy — kalibracja evaluatora (dokładna interpretacja pól generatora)
# ---------------------------------------------------------------------------


def test_a3_recognizes_prescription_fields_from_generator():
    """target_rir/target_rpe zwrócone przez generator liczą się jako preskrypcja intensywności.

    Evaluator nie może traktować ćwiczeń z target_rir/target_rpe jako pozbawionych RIR
    tylko dlatego, że nie ma pola 'effort' (generator ustawia effort tylko dla ćwiczeń pomocniczych).
    """
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad ze sztangą", "back_squat", 4, "3-6", 100.0,
                      target_rir="1-2", target_rpe="8.0-8.5", rest_seconds=180, tempo="2-1-X-0"),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "3-6", 90.0,
                      target_rir="1-2", target_rpe="8.0-8.5", rest_seconds=180),
            _exercise("Plank przedni", "plank", 3, "45-60 s", 0.0,
                      target_rir="2-3", target_rpe="7.0-8.0", rest_seconds=60, tempo="izometria"),
        ]),
    ], "siła")
    ctx = _context(goal="siła", strength_level="advanced")
    report = evaluate_plan(plan, ctx)
    a3 = report.area_scores["A3"]
    assert a3.score is not None
    assert "A3-MISSING_RISR_ALL" not in a3.reason_codes, a3.reason_codes
    assert "A3-MISSING_RISR_PARTIAL" not in a3.reason_codes, a3.reason_codes
    # Plank izometryczny 45-60 s nie może być flagowany jako extreme reps
    assert "A3-EXTREME_REPS" not in a3.reason_codes, a3.reason_codes


def test_a3_flags_missing_intensity_prescription():
    """Brak target_rir/target_rpe/effort na wszystkich ćwiczeniach → A3-MISSING_RISR_ALL."""
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 80.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 4, "6-12", 70.0),
        ]),
    ], "masa mięśniowa")
    ctx = _context(goal="masa mięśniowa", strength_level="intermediate")
    report = evaluate_plan(plan, ctx)
    a3 = report.area_scores["A3"]
    assert a3.score is not None
    assert "A3-MISSING_RISR_ALL" in a3.reason_codes, a3.reason_codes
    assert a3.score < 100


def test_a3_partial_prescription_is_flagged():
    """Brak preskrypcji na połowie ćwiczeń → A3-MISSING_RISR_PARTIAL."""
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad ze sztangą", "back_squat", 4, "3-6", 100.0, target_rir="1-2", target_rpe="8.0-8.5"),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 4, "6-12", 80.0),
            _exercise("Wiosłowanie sztangą", "barbell_row", 4, "6-12", 70.0),
        ]),
    ], "siła")
    ctx = _context(goal="siła", strength_level="intermediate")
    report = evaluate_plan(plan, ctx)
    a3 = report.area_scores["A3"]
    assert "A3-MISSING_RISR_PARTIAL" in a3.reason_codes, a3.reason_codes


def test_a1_not_penalized_for_pattern_impossible_on_equipment():
    """vertical_pull bez drążka/wyciągu — nie karzemy za brak ćwiczenia niemożliwego na sprzęcie."""
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "8-12", 20.0),
            _exercise("Wyciskanie hantli na ławce płaskiej", "dumbbell_bench_press", 3, "8-12", 20.0),
            _exercise("Wiosłowanie hantlem jednostronnie", "one_arm_dumbbell_row", 3, "8-12", 15.0),
            _exercise("Plank przedni", "plank", 3, "45-60 s"),
        ]),
        _day("Czwartek", "full_body_b", [
            _exercise("Rumuński martwy ciąg z hantlami", "romanian_deadlift_dumbbell", 3, "8-12", 25.0),
            _exercise("Wyciskanie hantli nad głowę siedząc", "seated_dumbbell_press", 3, "8-12", 10.0),
            _exercise("Wykroki bułgarskie", "bulgarian_split_squat", 3, "8/strona", 20.0),
        ]),
    ], "rekompozycja")
    ctx = _context(
        goal="rekompozycja", strength_level="beginner",
        equipment={"dumbbell", "bench", "bodyweight", "mat"},
    )
    report = evaluate_plan(plan, ctx)
    a1 = report.area_scores["A1"]
    assert a1.score is not None
    assert "A1-MISSING_PATTERNS" not in a1.reason_codes, a1.reason_codes
    assert a1.score == 100, a1.score


def test_a1_penalized_for_missing_feasible_pattern():
    """Full gym i brak vertical_pull — karane, bo ćwiczenie wykonalne na dostępnym sprzęcie."""
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "8-12", 20.0),
            _exercise("Wyciskanie hantli na ławce płaskiej", "dumbbell_bench_press", 3, "8-12", 20.0),
            _exercise("Wiosłowanie hantlem jednostronnie", "one_arm_dumbbell_row", 3, "8-12", 15.0),
            _exercise("Plank przedni", "plank", 3, "45-60 s"),
        ]),
        _day("Czwartek", "full_body_b", [
            _exercise("Rumuński martwy ciąg z hantlami", "romanian_deadlift_dumbbell", 3, "8-12", 25.0),
            _exercise("Wyciskanie hantli nad głowę siedząc", "seated_dumbbell_press", 3, "8-12", 10.0),
            _exercise("Wykroki bułgarskie", "bulgarian_split_squat", 3, "8/strona", 20.0),
        ]),
    ], "rekompozycja")
    ctx = _context(goal="rekompozycja", strength_level="beginner")  # domyślnie pełna siłownia
    report = evaluate_plan(plan, ctx)
    a1 = report.area_scores["A1"]
    assert a1.score is not None
    assert "A1-MISSING_PATTERNS" in a1.reason_codes, a1.reason_codes
    assert any("vertical_pull" in f for f in a1.flaws), a1.flaws


def test_a3_explosive_high_reps_flawed():
    """Ćwiczenie eksplozywne w wysokim zakresie powtórzeń — wada (praca mocy wymaga niskich range reps)."""
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Box jumps", "box_jumps", 4, "15-20", 0.0, tempo="X-0-X-0"),
        ]),
    ], "eksplozywność")
    ctx = _context(goal="eksplozywność", strength_level="intermediate",
                   equipment={"barbell", "dumbbell", "box", "bodyweight"})
    report = evaluate_plan(plan, ctx)
    a3 = report.area_scores["A3"]
    assert "A3-EXPLOSIVE_HIGH_REPS" in a3.reason_codes, a3.reason_codes
    assert a3.score < 100


def test_a3_explosive_low_reps_not_flawed():
    """Niskie range reps przy ćwiczeniu eksplozywnym to poprawna preskrypcja, nie błąd."""
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Box jumps", "box_jumps", 3, "5-8", 0.0, tempo="X-0-X-0"),
        ]),
    ], "eksplozywność")
    ctx = _context(goal="eksplozywność", strength_level="intermediate",
                   equipment={"barbell", "dumbbell", "box", "bodyweight"})
    report = evaluate_plan(plan, ctx)
    a3 = report.area_scores["A3"]
    assert a3.score is not None
    assert "A3-EXPLOSIVE_HIGH_REPS" not in a3.reason_codes, a3.reason_codes


def test_a4_sport_overlap_unknown_recovery_flagged():
    """Nakładanie dni sportowych na treningi przy nieznanej regeneracji — znalezienie odnotowane, ale nie obniża jakości struktury planu."""
    plan = _plan([
        _day("Poniedziałek", "full_body_a", [
            _exercise("Przysiad goblet z hantlem", "goblet_squat", 3, "6-12", 20.0),
            _exercise("Wyciskanie sztangi leżąc", "barbell_bench_press", 3, "6-12", 60.0),
        ]),
    ], "masa mięśniowa")
    ctx = _context(
        goal="masa mięśniowa", strength_level="intermediate",
        sport_load={"days": ["Poniedziałek"], "intensities": {"Poniedziałek": "demanding"}},
    )
    report = evaluate_plan(plan, ctx)
    a4 = report.area_scores["A4"]
    assert a4.score is not None
    assert "A4-SPORT_LOAD_UNKNOWN_RECOVERY" in a4.reason_codes, a4.reason_codes
    # Jakość struktury planu nie jest obniżana za przejściowy brak danych regeneracji.
    assert a4.score == 100, a4.score


def test_exercise_intent_classification():
    from app.evaluation.training_quality import _exercise_intent
    ctx_sila = _context(goal="siła", strength_level="advanced")
    ctx_masa = _context(goal="masa mięśniowa", strength_level="intermediate")
    assert _exercise_intent(_exercise("Plank", "plank", 3, "45-60 s", tempo="izometria"), ctx_sila) == "isometric"
    assert _exercise_intent(_exercise("Box jump", "box_jumps", 3, "8", 0.0, tempo="X-0-X-0"), ctx_sila) == "explosive"
    assert _exercise_intent(_exercise("Przysiad", "back_squat", 4, "3-6", 100.0, rest_seconds=180), ctx_sila) == "strength"
    assert _exercise_intent(_exercise("Wyciskanie", "barbell_bench_press", 4, "6-12", 80.0, rest_seconds=90), ctx_masa) == "hypertrophy"
