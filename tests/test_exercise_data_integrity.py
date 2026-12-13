"""Regresja integralności danych ćwiczeń (B3.23).

Zapewnia zaufane źródło danych dla przyszłego Weekly Planning Engine.
Testy dotyczą wyłącznie metadanych ćwiczeń — nie modyfikują logiki planowania
ani doboru ćwiczeń.
"""

from __future__ import annotations

from app.exercises.data import (
    EXERCISES,
    SELECTION_RANK,
    Exercise,
    muscle_group_for_exercise,
)
from app.exercises.loader import build_exercise_pool, EXERCISE_POOL_DEFINITION


def _ids() -> list[str]:
    return sorted(EXERCISES.keys())


def test_no_duplicate_exercise_ids():
    ids = [e.id for e in EXERCISES.values()]
    assert len(ids) == len(set(ids)), f"duplikaty id: {[i for i in ids if ids.count(i) > 1]}"


def test_every_exercise_has_primary_muscles():
    missing = [e.id for e in EXERCISES.values() if not e.primary_muscles]
    assert not missing, f"brak primary_muscles: {missing}"


def test_every_primary_muscle_maps_to_known_group():
    bad = []
    for e in EXERCISES.values():
        if not e.primary_muscles:
            continue
        if muscle_group_for_exercise(e) is None:
            bad.append(e.id)
    assert not bad, f"primary_muscle[0] bez mapowania na grupe: {bad}"


def test_every_secondary_muscle_is_valid():
    from app.exercises.data import MUSCLE_GROUPS

    bad = []
    for e in EXERCISES.values():
        for sm in e.secondary_muscles:
            if sm not in MUSCLE_GROUPS:
                bad.append((e.id, sm))
    assert not bad, f"nieprawidlowe secondary_muscles: {bad}"


def test_every_pool_entry_references_existing_exercise():
    missing = []
    for entries in EXERCISE_POOL_DEFINITION.values():
        for entry in entries:
            if entry["exercise_id"] not in EXERCISES:
                missing.append(entry["exercise_id"])
    assert not missing, f"wpisy puli bez cwiczenia: {missing}"


def test_every_selection_rank_id_references_existing_exercise():
    missing = []
    for pattern, ranks in SELECTION_RANK.items():
        for eid in ranks:
            if eid not in EXERCISES:
                missing.append((pattern, eid))
    assert not missing, f"SELECTION_RANK bez cwiczenia: {missing}"


def test_no_exercise_in_multiple_selection_rank_patterns():
    seen: dict[str, str] = {}
    duplicates = []
    for pattern, ranks in SELECTION_RANK.items():
        for eid in ranks:
            if eid in seen and seen[eid] != pattern:
                duplicates.append((eid, seen[eid], pattern))
            seen[eid] = pattern
    assert not duplicates, f"id w wielu wzorcach SELECTION_RANK: {duplicates}"


def test_weighted_wide_pushups_equipment_is_weight_plate():
    """Nazwa ('talerz na plecach') i sprzedz musza byc spójne (weight_plate)."""
    ex = EXERCISES["weighted_wide_pushups"]
    assert ex.equipment == ["weight_plate"], ex.equipment


def test_build_exercise_pool_covers_all_classifiable_exercises():
    pool = build_exercise_pool()
    pool_ids = {eid for entries in pool.values() for eid in (e["exercise_id"] for e in entries)}
    expected = {
        e.id
        for e in EXERCISES.values()
        if muscle_group_for_exercise(e) is not None
    }
    missing = expected - pool_ids
    assert not missing, f"cwiczenia klasyfikowalne ale poza pula: {missing}"


def test_every_exercise_is_valid_pydantic_model():
    for eid, e in EXERCISES.items():
        assert isinstance(e, Exercise)
        assert e.id == eid
        assert e.name_pl and e.name_en


def test_conventional_deadlift_description_is_deadlift_not_goblet():
    """conventional_deadlift musi mieć opis martwego ciągu, nie przysiadu goblet."""
    ex = EXERCISES["conventional_deadlift"]
    summary = (ex.description.summary or "").lower()
    assert "martwy ciąg" in summary or "deadlift" in summary, summary
    assert "przysiad goblet" not in summary, summary
    assert "hantel" not in summary, summary


def test_weighted_wide_pushups_description_is_pushups_not_press():
    """weighted_wide_pushups musi mieć opis pompki, nie wyciskania żołnierskiego."""
    ex = EXERCISES["weighted_wide_pushups"]
    summary = (ex.description.summary or "").lower()
    assert "pompki" in summary or "push-up" in summary, summary
    assert "żołnierskie" not in summary, summary
    assert "sztangą" not in summary, summary


def test_lat_pulldown_description_is_pulldown_not_row():
    """lat_pulldown musi mieć opis ściągania wyciągu, nie wiosłowania hantlem."""
    ex = EXERCISES["lat_pulldown"]
    summary = (ex.description.summary or "").lower()
    assert "ściąganie" in summary or "pulldown" in summary or "wyciąg" in summary, summary
    assert "wiosłowanie" not in summary, summary
    assert "hantel" not in summary, summary


def test_get_how_to_matches_catalog_for_all_exercises():
    """get_how_to (używane przez v1) musi zwracać ten sam opis co katalog exercises.data (używane przez v2),
    aby to samo ćwiczenie nie otrzymywało sprzecznych instrukcji zależnie od ścieżki generowania."""
    from app.exercise_descriptions import get_how_to

    mismatches = []
    for ex in EXERCISES.values():
        catalog_summary = (ex.description.summary or "").strip()
        if not catalog_summary:
            continue
        how_to = (get_how_to(ex.name_pl) or "").strip()
        if how_to != catalog_summary:
            mismatches.append((ex.id, how_to, catalog_summary))
    assert not mismatches, f"Niespójne how_to vs katalog: {mismatches}"


# ── Regression: opis ćwiczenia musi odpowiadać jego nazwie i rzeczywistemu ruchowi ──

def _desc_text(ex) -> str:
    """Zwraca wszystkie pola opisu złączone do jednego tekstu (do wykrywania resztek obcego opisu)."""
    d = ex.description
    parts = [d.summary or "", d.setup or "", d.breathing or ""]
    parts.extend(d.execution or [])
    parts.extend(d.cues or [])
    parts.extend(d.common_mistakes or [])
    return " ".join(parts).lower()


def test_pushups_diamond_knee_description_matches_pushup_not_row():
    """pushups_diamond_knee musi być opisem pompki diamentowej na kolanach, nie wiosłowania hantlami."""
    ex = EXERCISES["pushups_diamond_knee"]
    text = _desc_text(ex)
    assert "pompki diamentowe" in text or "diamond" in text, text
    assert "kolan" in text, text
    # resztki błędnego opisu wiosłowania hantlami
    assert "wiosłowanie" not in text, text
    assert "hantel" not in text, text
    assert "opadzie tułowia" not in text, text
    assert ex.description_status == "reviewed", ex.description_status


def test_prone_ytw_raises_description_matches_ytw_not_pullover():
    """prone_ytw_raises musi być opisem unoszenia Y-T-W, nie floor pullovera z hantlem."""
    ex = EXERCISES["prone_ytw_raises"]
    text = _desc_text(ex)
    assert "y-t-w" in text or "ytw" in text, text
    assert "brzuchu" in text or "leż" in text, text
    # resztki błędnego opisu floor pullovera
    assert "pullover" not in text, text
    assert "hantel" not in text, text
    assert "za głowę" not in text, text
    assert ex.description_status == "reviewed", ex.description_status


def test_wall_sit_description_matches_wall_sit_not_bird_dog():
    """wall_sit musi być opisem izometrycznego przysiadu przy ścianie, nie bird doga."""
    ex = EXERCISES["wall_sit"]
    text = _desc_text(ex)
    assert "ścian" in text or "wall" in text, text
    assert "izometr" in text or "staty" in text or "30-45" in text or "30 - 45" in text, text
    # resztki błędnego opisu bird doga
    assert "bird dog" not in text, text
    assert "czworak" not in text, text
    assert "przeciwną rękę" not in text, text
    assert ex.description_status == "reviewed", ex.description_status


def test_prone_cobra_description_matches_cobra_not_band_row():
    """prone_cobra musi być opisem cobry w leżeniu przodem, nie wiosłowania z gumą."""
    ex = EXERCISES["prone_cobra"]
    text = _desc_text(ex)
    assert "cobra" in text, text
    assert "brzuch" in text or "leż" in text, text
    # resztki błędnego opisu wiosłowania z gumą
    assert "wiosłowanie" not in text, text
    assert "gum" not in text, text
    assert "końcówki gumy" not in text, text
    assert ex.description_status == "reviewed", ex.description_status


if __name__ == "__main__":
    import traceback

    tests = [
        test_no_duplicate_exercise_ids,
        test_every_exercise_has_primary_muscles,
        test_every_primary_muscle_maps_to_known_group,
        test_every_secondary_muscle_is_valid,
        test_every_pool_entry_references_existing_exercise,
        test_every_selection_rank_id_references_existing_exercise,
        test_no_exercise_in_multiple_selection_rank_patterns,
        test_weighted_wide_pushups_equipment_is_weight_plate,
        test_build_exercise_pool_covers_all_classifiable_exercises,
        test_every_exercise_is_valid_pydantic_model,
        test_conventional_deadlift_description_is_deadlift_not_goblet,
        test_weighted_wide_pushups_description_is_pushups_not_press,
        test_lat_pulldown_description_is_pulldown_not_row,
        test_get_how_to_matches_catalog_for_all_exercises,
        test_pushups_diamond_knee_description_matches_pushup_not_row,
        test_prone_ytw_raises_description_matches_ytw_not_pullover,
        test_wall_sit_description_matches_wall_sit_not_bird_dog,
        test_prone_cobra_description_matches_cobra_not_band_row,
    ]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {t.__name__}: {exc}")
            traceback.print_exc()
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
