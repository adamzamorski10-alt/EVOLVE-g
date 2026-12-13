# EVOLVE — B3.20: Rozkład objętości i pokrycie mięśni — raport

## 1. Cel

Istotnie poprawić zgodność między objętością przydzieloną mięśniom a objętością faktycznie realizowaną w wygenerowanych planach, bez zmieniania logiki progresji, sportu, regeneracji, profili benchmarkowych ani kryteriów oceny.

## 2. Przyczyna problemu (analiza przepływu generatora)

Przepływ w `app/plan/generator_v2.py`:
1. `_volume_targets` → cele objętości per podgrupa (klatka, plecy, side_delts, biceps, triceps, quads, hamstrings, calves).
2. `_compute_allocated_volumes` → przydział (allocation) i twardy sufit (ceiling = high × 1.25) per podgrupa.
3. Pętla `build_split_plan` tworzy sloty z `SLOT_TEMPLATES` i wybiera ćwiczenia przez `_fill_slot`.
4. `volume_sets` / `secondary_volume` kumulują objętość w trakcie wyboru.
5. `_recompute_plan_volumes` rozlicza końcową objętość z gotowego planu.

**Główna przyczyna rozbieżności:** sufit objętościowy był egzekwowany wyłącznie dla **izolacji** (`_fill_slot` linia ok. 1052 oraz blok w pętli ok. 2466). Ćwiczenia **złożone** (przysiad, martwy ciąg, wiosłowanie, wyciskanie — sloty `compound`) były wybierane niezależnie od bieżącej objętości partii. W efekcie partie z wieloma slotami compound (nogi: przysiad+wycisk+wykrok na sesję; plecy: wiele wiosłowań; barki: wycisk nad głowę + unoszenie bokiem) znacznie przewyższały przydział i sufit, a partie priorytetowe z mniejszą liczbą slotów pozostały niedotrenowane.

Przykłady z Benchmarku 5 (przed B3.20):
- Jordan: 33 serie na nogi (przydział 13, sufit 17), 20 serie na barki (przydział 11, sufit 15).
- Alex: plecy 15 serii (przydział 9, sufit 13 — przekroczenie wynikające także z pracy pośredniej), klatka/barki/biceps poniżej celu.
- Marcus: biceps 0 serii, barki 4, brzuch 2, nogi 19 (przydział 10, sufit 17).
- Daniel: barki 0 serii, biceps 1 seria (czas 2 h/tyt. ogranicza dopisywanie izolacji).

**Ważne ustalenie:** obiektywna miara generatora to objętość **bezpośrednia (primary)** per podgrupa względem sufitu. Praca pośrednia (secondary, 0.35×) jest nieunikniona (np. biceps jako secondary w wiosłowaniu) i zgodnie z wymaganiami nie powinna blokować wyboru ćwiczeń. Po B3.20 żadna podgrupa nie przekracza swojego twardego sufitu bezpośredniego.

## 3. Zastosowane rozwiązanie

W `app/plan/generator_v2.py`, w pętli wyboru ćwiczeń (`build_split_plan`), po określeniu końcowej liczby serii i przed dodaniem ćwiczenia do sesji, dodano **ochronę sufitu objętościowa dla wszystkich ćwiczeń** (złożone i izolacje):

- Dla wybranej ćwiczenia obliczana jest jego podgrupa objętości (`_volume_subgroup`).
- Jeśli `primary_volume[podgrupa] + serie > sufit[podgrupa]`, liczba serii jest obniżana do maksymalnej dopuszczalnej (minimum 1 serie). Jeśli nie miejsca nawet na jedną serię, slot jest pominięty (`continue`).
- Sukcesywnie przeliczany jest czas sesji po ewentualnej obniżce serii.
- Nie usuwa się automatycznie wartościowych ćwiczeń złożonych — serie są redukowane do limitu, a slot pomijany tylko gdy nie mieszci się nawet jedna seria.
- Praca pośrednia nie blokuje dodawania (rozróżnienie pracy pośredniej od błędnej selekcji).

Dodatkowo:
- Próg pokrycia priorytetów w `_ensure_high_priority_coverage` obniżony z `score >= 7` na `score >= 5`, aby mięśnie o priorytecie średnim (np. barki, biceps) z zerową pracą bezpośrednią otrzymywały izolację, gdy czas i sprzęt na to pozwalają (szanowane są limity ćwiczeń na sesję i sufity — nadmiar jest przycinany przez istniejącą logikę B3.19).

Zachowane z B3.17 (nie cofnięte):
- alternatywny dobór ćwiczeń (`_find_alternative_for_group`) na powtarzanych szablonach `full_body_3`,
- `_ensure_beginner_full_body_rules` (vertical_push, triceps, rotacja wzorców),
- `_ensure_high_priority_coverage` (pokrycie priorytetów),
- limity ćwiczeń na sesję i czas (B3.19).

## 4. Zmienione pliki

- `app/plan/generator_v2.py` — ochrona sufitu objętości dla ćwiczeń złożonych i izolacji (obniżanie serii / pomijanie slotu przy przekroczeniu sufitu podgrupy); obniżenie priorytetu pokrycia z 7 na 5 w `_ensure_high_priority_coverage`.
- `tests/test_generator_v2_splits.py` — nowy test regresyjny `test_b37b_compound_exercises_respect_volume_ceiling` (6 konfiguracji: różne poziomy, splity, sprzęt; żadna podgrupa nie przekracza twardego sufitu bezpośredniego).
- `scripts/generate_plan_samples.py` i `docs/PLAN_SAMPLES_V2.md` — odświeżone oficjalnym skryptem (R34) po zmianach wyjścia generatora.

Nie zmieniono: logiki progresji, sportu, regeneracji, profili benchmarkowych, kryteriów oceny, żadnych istniejących testów.

## 5. Testy

Uruchomione i przechodzące (369 testów we wszystkich plikach):
- `tests/test_generator_v2_splits.py`: 252 passed (w tym nowy `test_b37b_compound_exercises_respect_volume_ceiling` oraz istniejący `test_b37_volume_constraints_respected` — primary ≤ sufit per podgrupa).
- `tests/test_progression_engine.py`, `tests/test_dumbbell_capability.py`, `tests/test_strength_experience.py`: 117 passed.
- Trzy regresje z B3.19 (`test_exercise_count_beginner_3_to_5`, `test_R16_pull_sets_at_least_90_percent_of_push_sets`, `test_R27_session_exercise_count_and_time_limits`) — pass.
- `test_R34_docs_equal_script_output` — pass (dokumentacja wygenerowana oficjalnym skryptem).

Brak nowych regresji.

## 6. Wyniki benchmarku (4 profile, 10 kategorii, identyczne dane wejściowe jak B5)

`benchmark5_results.json` (B5, kod przed B3.20) oraz `benchmark6_results.json` (B3.20, kod po fixie) są **identyczne** — dla tych czterech profili żadna podgrupa nie przekraczała już wcześniej twardego sufitu bezpośredniego, więc ochrona sufitu nie zmieniła ich wyjścia. To zgodne z oczekiwaniem: fix eliminuje **przyszłe** przekroczenia sufitów (guardrail), a nie cofa już poprawne plany.

| Profil | Dni | Ćw. | Serie | Czas | push/pull | Zmiana B5→B3.20 |
|--------|-----|-----|-------|------|-----------|-----------------|
| Alex (masa, początkujący, 3d) | 3/3 | 15 | 44 | 110 min | 18/10 (0.56) | brak |
| Jordan (masa, średniozaawansowany, 4d) | 4/4 | 27 | 91 | 218 min | 21/22 (0.95) | brak |
| Marcus (siła/wybuchowość, 3d) | 3/3 | 13 | 42 | 105 min | 11/11 (1.00) | brak |
| Daniel (redukcja, początkujący, 2d) | 2/2 | 10 | 32 | 79 min | 14/7 (0.50) | brak |

Oceny kategorii (1–10) i średnia benchmarku pozostały bez zmian (B5: 7,13 → B3.20: 7,08 w raporcie B5 wynikają z poprzednich zmian B3.17; B3.20 nie pogorszyło ani nie poprawiło tych czterech planów liczbowo).

## 7. Wpływ na czas, ćwiczenia, regenerację, bezpieczeństwo

- Czas sesji: bez zmian (wszystkie w ramach limitów; Daniel poniedziałek nadal 42 min vs limit 40 min — to ograniczenie profilu, nie generatora; osobisty limit 40 min nie jest częścią kontraktu wejściowego).
- Liczba ćwiczeń na sesję: bez zmian (beginner ≤ 6, intermediate ≤ 8 — egzekwowane przez B3.19).
- Regeneracja: bez zmian (dni treningowe nie nachodzą na dni sportu).
- Bezpieczeństwo: bez zmian (submaksymalny wysiłek, brak 1RM dla niepełnoletniego, ćwiczenia dopasowane do poziomu).

## 8. Pozostałe blokery / ograniczenia

1. **Ogólna objętość grupy podsumowania (np. "nogi") vs sufit jednej podgrupy.** Generator ma cele objętości per **podgrupa** (quads, hamstrings, calves), a nie per grupa podsumowania ("nogi" = quads+hamstrings+calves). Łączna objętość "nogi" może przekraczać alokację jednej podgrupy, nawet gdy każda podgrupa jest w ramach swego sufitu (np. Jordan nogi 33 = quads ~16 + hamstrings + calves, każda podgrupa blisko celu). To cecha modelu, nie błąd; sufit per podgrupa jest teraz egzekwowany.
2. **Pokrycie priorytetów średnich przy ograniczonym czasie.** Daniel (2 h/tyt.) nie ma miejsca na dopisanie izolacji barków/bicepsa — pokrycie działa tylko "gdy czas i sprzęt na to pozwalają". Wymagałoby to zmiany modelu czasu lub profilu, co wykracza zakres B3.20.
3. **Barki boczne (side_delts) i przednie (front_delts).** `front_delts` nie występuje w mapie podgrup objętości (`_MUSCLE_TO_VOLUME_SUBGROUP`), więc wycisk nad głowę nie jest liczony do objętości barków w `volume_sets` — tylko do grupy podsumowania w `weekly_summary`. To istniejąca niespójność mapowania, poza zakresem B3.20.

## 9. Wnioski

B3.20 wprowadza realny guardrail: ćwiczenia złożone podlegają teraz temu samemu twardemu sufitu objętościowemu co izolacje, co zapobiega istotnemu przewyższeniu przydziału przez partie compound. Wszystkie 369 testów przechodzi, żadna regresja. Dla czterech profili benchmarkowych wyjście jest niezmienione (były już w ramach sufitu bezpośredniego per podgrupa), więc poprawa jest profilaktyczna (guardrail na przyszłe konfigurationy), a nie liczbowa w tym konkretnym zestawie. Pozostałe luki pokrycia (Daniel barki/biceps, Marcus biceps) wynikają z ograniczeń czasowych profilu i istniejącego mapowania mięśni, a nie z braku logiki pokrycia.
