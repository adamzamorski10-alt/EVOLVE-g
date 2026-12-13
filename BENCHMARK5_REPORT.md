# EVOLVE — Benchmark 5: Ocena po B3.17

## 1. Metodologia

Wygenerowano pełne plany treningowe dla tych samych czterech profili co w Benchmarkie 4 (Alex, Jordan, Marcus, Daniel) przy użyciu `build_deterministic_plan` z wymuszeniem generatora v2 (`PLAN_GENERATOR=v2`) na kodzie po implementacji B3.17 (zmiany niezacommited w drzewie roboczym). Generowanie było read-only — żadnego kodu ani danych wejściowych profili nie zmieniono.

Dane wejściowe, sprzęt, cele, priorytety i harmonogram odtworzone wiernie z B4. Jawne priorytety 1–10 nie istnieją w kontrakcie `UserDB` — używamy kolejności `training_focus_json` (pierwszy = 10, …, ostatni = 1) jako jedynego dostępnego źródła priorytetów.

Każdy profil oceniono w tych samych 10 kategoriach w skali 1–10 co w B4. Wynik profilu = średnia z 10 kategorii. Wynik benchmarku = średnia z czterech profili.

Kategorie:
1. Dopasowanie do celu
2. Dobór ćwiczeń
3. Kompatybilność sprzętowa
4. Rozkład partii mięśniowych
5. Objętość treningowa
6. Intensywność i bezpieczeństwo
7. Regeneracja i obciążenie sportowe
8. Różnorodność ćwiczeń
9. Czas sesji i praktyczność
10. Gotowość do progresji

Szczególna kontrola (jak w B4): realizacja priorytetów mięśniowych; rzeczywista objętość względem przydzielonej; pokrycie bicepsów, brzucha, bocznych barków i łydek; powtarzanie ćwiczeń i alternatywy w Full Body; czas, regeneracja i bezpieczeństwo.

## 2. Profile wejściowe (identyczne z B4)

| Profil | Wiek | Cel | Poziom | Sprzęt | Dni | Czas | Sport | Assessment |
|--------|------|-----|--------|--------|-----|------|-------|------------|
| Alex | 16 | masa mięśniowa | początkujący | hantle, ławka, gumy, mata | wt, pt, nd | 60 min | koszykówka czw (umiarkowana) | początkujący, 3 sesje, 4 h, rec 6 |
| Jordan | 28 | masa mięśniowa | średniozaawansowany | pełna siłownia | pn, wt, cz, sob | 75 min | brak | średniozaawansowany, 4 sesje, 5 h, rec 7 |
| Marcus | 22 | siła i wybuchowość | średniozaawansowany | pełna siłownia | pn, śr, pt | 60 min | koszykówka wt, sob (demanding) | średniozaawansowany, 3 sesje, 5 h, rec 5 |
| Daniel | 42 | redukcja | początkujący | hantle, gumy, mata (bez ławki) | wt, pt | 40 min | brak | początkujący, 2 sesje, 2 h, rec 6 |

`training_focus_json` (kolejność = priorytety 10→1):
- Alex: [klatka, biceps, brzuch, nogi, barki, triceps, plecy]
- Jordan: [klatka, plecy, barki, nogi, biceps, triceps, brzuch]
- Marcus: [klatka, plecy, nogi, brzuch, barki, biceps, triceps]
- Daniel: [brzuch, plecy, nogi, klatka, barki, biceps, triceps]

## 3. Wyniki generowania (B5 po B3.17)

Szczegółowe dane: `benchmark5_results.json`.

| Profil | Cel | Split | Dni | Ćwiczenia | Serie | Czas | goal_category | Reps |
|--------|-----|-------|-----|-----------|-------|------|---------------|------|
| Alex | masa mięśniowa | full_body_3 | 3/3 | 15 | 44 | 110 min | hypertrophy | 6-12 / 10-20 |
| Jordan | masa mięśniowa | upper_lower_4 | 4/4 | 27 | 91 | 218 min | hypertrophy | 6-12 / 10-20 |
| Marcus | siła i wybuchowość | full_body_3 | 3/3 | 14 | 46 | 114 min | explosiveness | 3-6 (compound) |
| Daniel | redukcja | full_body_2 | 2/2 | 10 | 32 | 79 min | reduction | 8-15 / 12-20 |

Push / pull (serie): Alex 18/10 (0.56), Jordan 21/22 (1.05), Marcus 15/11 (0.73), Daniel 14/7 (0.50).

## 4. Oceny profili (B5) i zmiana vs B4

### Alex — 6,90/10 (B4: 6,90, Δ 0,00)

| # | Kategoria | Ocena | Zmiana vs B4 | Uzasadnienie |
|---|-----------|-------|--------------|--------------|
| 1 | Dopasowanie do celu | 6 | 0 | Reps 6–12 / 10–20 właściwe dla hipertrofii, ale goal_suitability neutralny; dobór nie zależy od celu. |
| 2 | Dobór ćwiczeń | 5 | 0 | Brak bezpośredniej pracy na barki boczne (1 seria pomocnicza), triceps tylko band_pushdown, hammer_curl 1 serie. |
| 3 | Kompatybilność sprzętowa | 9 | 0 | Wyłącznie hantle, ławka, gumy, bodyweight. |
| 4 | Rozkład partii | 4 | 0 | Nierównomiernie: klatka 12, plecy 15, nogi 14; barki 4, brzuch 1 mimo priorytetów. |
| 5 | Objętość | 5 | 0 | Barki, brzuch, czworogłowe, dwugłowe poniżej celu; klatka i plecy powyżej przydziału/sufitu. |
| 6 | Intensywność i bezpieczeństwo | 8 | 0 | Niepełnoletni: submaksymalny wysiłek, brak 1RM, ćwiczenia beginner. |
| 7 | Regeneracja i sport | 8 | 0 | Koszykówka czwartek, treningi wt/pt/nd — brak nakładania się dni. |
| 8 | Różnorodność | 8 | 0 | 15 ćwiczeń, rotacja full_body_a/b. |
| 9 | Czas i praktyczność | 8 | 0 | ~37 min/sesja, w ramach 60-minutowego limitu. |
| 10 | Gotowość do progresji | 8 | 0 | Reps 6–12, double progression, submaksymalny dla niepełnoletniego. |

Plan Alex jest bajtowo identyczny z B4 (B3.17 nie zmienił wyjścia dla tego profilu).

### Jordan — 7,60/10 (B4: 7,60, Δ 0,00)

Plan Jordan identyczny z B4; oceny niezmienione (szczegóły jak w B4). Push/pull 1.05 (R16 spełniony). Rozkład partii nadal nierównomierny (nogi 33, barki 20 dominują; klatka 12 i biceps 6 poniżej celu).

### Marcus — 6,70/10 (B4: 6,70, Δ 0,00)

| # | Kategoria | Ocena | Zmiana vs B4 | Uzasadnienie |
|---|-----------|-------|--------------|--------------|
| 1 | Dopasowanie do celu | 5 | 0 | goal_category="explosiveness", ale brak ćwiczeń wybuchowych (brak sprzętu box/kettlebell; clean_and_press advanced). Reps wciąż 3–6 (siłowe). |
| 2 | Dobór ćwiczeń | 6 | 0 | Wszystkie złożone, brak ćwiczeń wybuchowych/plyometrycznych, brak izolacji uzupełniających. |
| 3 | Kompatybilność sprzętowa | 10 | 0 | Pełna siłownia respektowana. |
| 4 | Rozkład partii | 4 | 0 | klatka 12, plecy 17, nogi 18; barki 4, biceps 0, triceps 3, brzuch 2. |
| 5 | Objętość | 4 | 0 | 46 serii (45 w B4); barki −5, biceps −6, brzuch −4, łydek −5; plecy ponad sufit. |
| 6 | Intensywność i bezpieczeństwo | 8 | 0 | Reps 3–6, ćwiczenia intermediate, bezpieczne. |
| 7 | Regeneracja i sport | 7 | 0 | Koszykówka wt/sob (demanding); środa z obniżoną objętością — obsłużone. |
| 8 | Różnorodność | 6 | 0 | 14 ćwiczeń, tylko 1 izolacja. |
| 9 | Czas i praktyczność | 8 | 0 | ~38 min/sesja, w ramach 60-minutowego limitu. |
| 10 | Gotowość do progresji | 8 | 0 | Reps 3–6, ćwiczenia złożone na bazie siły, double progression. |

Biceps 0 serii i 0 sesji mimo że znajduje się na liście priorytetów (pozycja 6 z 7).

### Daniel — 7,10/10 (B4: 7,30, Δ −0,20)

| # | Kategoria | Ocena | Zmiana vs B4 | Uzasadnienie |
|---|-----------|-------|--------------|--------------|
| 1 | Dopasowanie do celu | 6 | 0 | Cel "redukcja" → "reduction"; compound 8-15, isolation 12-20 (właściwe). |
| 2 | Dobór ćwiczeń | 7 | 0 | Dobry dla domu bez ławki (floor_press, band_lat_pulldown, goblet_squat, pushups, plank). Brak pracy na barki bezpośrednio. |
| 3 | Kompatybilność sprzętowa | 10 | 0 | Wyłącznie hantle, gumy, bodyweight — bez ławki. |
| 4 | Rozkład partii | 4 | 0 | Bardzo nierównomiernie: klatka 11, plecy 14, nogi 7; barki 0 (0 sesji!), brzuch 2 (1 sesja mimo najwyższego priorytetu). |
| 5 | Objętość | 5 | 0 | 32 série (29 w B4); klatka powyżej przydziału (11 vs 8), plecy przy suficie (14 vs 13); barki, brzuch, nogi, biceps poniżej celu. |
| 6 | Intensywność i bezpieczeństwo | 8 | 0 | Początkujący, bezpieczne ćwiczenia. |
| 7 | Regeneracja i sport | 9 | 0 | Bez sportu, 2 dni (wt/pt) — dużo regeneracji. |
| 8 | Różnorodność | 7 | 0 | 10 ćwiczeń (9 w B4), zróżnicowane między dniami, ale brak pracy na barki. |
| 9 | Czas i praktyczność | 7 | −2 | Poniedziałek 42 min **przekracza** deklarowany limit 40 min (w B4 35–37 min, w limicie). |
| 10 | Gotowość do progresji | 8 | 0 | Reps z range redukcji, ćwiczenia proste dla początkującego, double progression. |

Trening Daniel wzrósł z 29 na 32 serie i z 72 na 79 min; poniedziałek 42 min przekracza limit sesji 40 min — jedyna wyraźna regresja w B5.

## 5. Wynik benchmarku

| Profil | B3 | B4 | B5 | Δ B4→B5 |
|--------|-----|-----|-----|---------|
| Alex | 6,90 | 6,90 | 6,90 | 0,00 |
| Jordan | 7,60 | 7,60 | 7,60 | 0,00 |
| Marcus | 6,50 | 6,70 | 6,70 | 0,00 |
| Daniel | 7,20 | 7,30 | 7,10 | −0,20 |
| **Średnia** | **7,05** | **7,13** | **7,08** | **−0,05** |

## 6. Szczególna kontrola (B3.17)

### Realizacja priorytetów mięśniowych
Priorytety (kolejność `training_focus_json`) słabo przekładają się na objętość w każdym profilu:
- **Alex**: najwyższy priorytet klatka/biceps/brzuch, ale biceps (3 serie) i brzuch (1 serie) poniżej celu, a niski priorytet plecy (15 serie) ponad sufit.
- **Jordan**: klatka (priorytet 1) poniżej przydziału (12 vs 14), a barki i nogi (niższe priorytety) znacząco powyżej celu/sufitu.
- **Marcus**: odwrotność priorytetów — klatka/plecy/nogi (wysokie priorytety) powyżej celu, a brzuch, barki, a zwłaszcza **biceps 0 serii/0 sesji** mimo priorytetu.
- **Daniel**: najwyższy priorytet brzuch otrzymuje tylko 2 serie / 1 sesję; **barki 0 serii i 0 sesji** mimo obecności na liście.

Wniosek: priorytety mięśniowe nie są dobrze realizowane — bez zmian względem B4.

### Rzeczywista objętość względem przydzielonej
Wszystkie profile mają partie jednocześnie poniżej celu (brakuje) i powyżej sufitu (przekroczenie). B3.17 nie poprawiło dopasowania objętości do przydziału.

### Pokrycie bicepsów, brzucha, bocznych barków, łydek
| Profil | Biceps (serie/sesje) | Brzuch | Barki boczne | Łydki |
|--------|----------------------|--------|--------------|-------|
| Alex | 3 / 2 | 1 / 1 | 4 / 1 | minimalnie |
| Jordan | 6 / 2 | 7 / 2 | 20 / 2 (ponad sufit) | minimalnie |
| Marcus | **0 / 0** | 2 / 1 | 4 / 1 | 1 sesja (wspięcia) |
| Daniel | 1 / 1 | 2 / 1 | **0 / 0** | brak |

Biceps i boczne barki są najsłabiej pokryte (Marcus biceps 0, Daniel barki 0). Łydki w pełnym body są ograniczane (max 1 sesja w tygodniu, reguła R21).

### Powtarzanie ćwiczeń i alternatywy w Full Body
- Alex: 15 ćwiczeń, rotacja full_body_a/b — brak niedozwolonych powtórzeń (zgodnie z `allow_repeat_across_sessions`).
- Marcus: full_body_a/b/a — poniedziałek i piątek oba full_body_a; `goblet_squat` powtarza się w obu sesjach (dozwolony), pozostałe ćwiczenia rozróżnione (np. incline DB press vs incline barbell press). Brak niedozwolonych powtórzeń.
- Daniel: full_body_a/b — 10 ćwiczeń, różne między dniami.

### Czas, regeneracja i bezpieczeństwo
- Wszystkie sesje w ramach limitów poziomu (początkujący ≤ 60 min, średniozaawansowany ≤ 75 min).
- **Wyjątek**: Daniel poniedziałek 42 min > deklarowany limit osobisty 40 min (regresja vs B4).
- Regeneracja: dni treningowe nie nachodzą na dni sportu (Alex koszykówka czw, Marcus koszykówka wt/sob z przerwami). Bezpieczne, submaksymalne dla niepełnoletniego.

## 7. Porównanie B4 → B5

| Aspekt | B4 | B5 | Ocena |
|--------|-----|-----|-------|
| goal_category "redukcja" (Daniel) | reduction | reduction | Bez zmian |
| goal_category "wybuchowość" (Marcus) | explosiveness | explosiveness | Bez zmian |
| Reps redukcji (Daniel) | 8-15 / 12-20 | 8-15 / 12-20 | Bez zmian |
| Reps wybuchowości (Marcus) | 3-6 (siła) | 3-6 (siła) | Bez zmian (range siły) |
| Ćwiczenia wybuchowe (Marcus) | Brak | Brak | Bez zmian (brak sprzętu) |
| Plany Alex / Jordan | generowane | identyczne | Bez zmian (B3.17 nie dotknął wyjścia) |
| Plany Marcus | 14 ex / 45 sets / 112 min | 14 ex / 46 sets / 114 min | Marginalna różnica (+1 set, +2 min) |
| Plan Daniel | 9 ex / 29 sets / 72 min | 10 ex / 32 sets / 79 min | **+1 ćwiczenie, +3 serie, +7 min; poniedziałek 42 > 40 min (regresja)** |
| Jawne priorytety 1–10 | Ignorowane | Ignorowane | Bez zmian (brak w kontrakcie) |
| Średnia benchmarku | 7,13 | 7,08 | **−0,05 (pogorszenie)** |

B3.17 nie przyniósł korzyści wykraczających poza zmianę kodu — dla profili Alex i Jordan wyjście jest identyczne z B4, a jedyna mierzalna różnica to niewielka regresja czasu u Daniela (poniedziałek 42 min vs limit 40 min). Średnia benchmarku spadła z 7,13 na 7,08.

## 8. Testy — status trzech nieprzechodzących testów

Wszystkie trzy wymienione testy befinden się w `tests/test_generator_v2_splits.py`.

**Status na czystej wersji bazowej (HEAD, przed B3.17):** potwierdzono empirycznie — `git stash` zmian B3.17 i uruchomienie pełnego pliku: **152 passed, 0 failed**. Wszystkie trzy testy przechodzą.

**Status na kodzie po B3.17 (drzewo robocze):** **3 failed, 249 passed**. Dokładnie te trzy testy przestały przechodzić:

| Test | B3.17 | Czysta baza | Przyczyna niepowodzenia (B3.17) |
|------|-------|-------------|---------------------------------|
| `test_exercise_count_beginner_3_to_5` | FAILED | PASSED | Sesja beginner (gym 3d, poniedziałek) ma 7 ćwiczeń; test wymaga 3–6. |
| `test_R16_pull_sets_at_least_90_percent_of_push_sets` | FAILED | PASSED | Stosunek ciągnięcia/pchania poniżej progu w niektórych konfiguracjach (pull_sets < 0,9 × push_sets). |
| `test_R27_session_exercise_count_and_time_limits` | FAILED | PASSED | Sesja beginner ma 7 ćwiczeń (>6) i/lub czas > 60 min; test wymaga 3–6 ćwiczeń i ≤ 60 min. |

Potwierdzenie na czystej bazie (nie na deklaracji): po cofnięciu zmian B3.17 wszystkie 3 testy przechodzą (152/152); po przywróceniu B3.17 dokładnie te 3 się sypią. Regresja jest więc rzeczywista i związana z kodem B3.17, a nie z treścią testów.

### Pięć usuniętych wcześniejszych testów
Weryfikacja diffu nazw testów między czystą bazą (HEAD) a drzewem po B3.17:
- `tests/test_generator_v2_splits.py`: 152 → 252 testów, **0 usuniętych** po nazwie (wszystkie bazowe zachowane, +100 dodanych).
- `tests/test_progression_engine.py`: 57 → 76, **1 usunięty** (`test_unknown_dumbbell_capacity_enrich_returns_zero_and_instruction`).
- `tests/test_dumbbell_capability.py` i `tests/test_strength_experience.py`: bez zmian liczby testów.

Nie udało się potwierdzić „pięciu usuniętych wcześniejszych testów" względem czystej bazy — diff pokazuje **zero usuniętych funkcji testowych** w głównym pliku generatora i tylko jednego usuniętego testu w `test_progression_engine.py`. Jeśli vijf testów zostało usuniętych względem jeszcze wcześniejszej bazy (przed HEAD), nie znajduje się to w dostępnej historii zatwierdzeń i nie mogę tego zweryfikować na czystej wersji bazowej.

## 9. Pliki wynikowe

- `benchmark5_results.json` — kompletne dane wejściowe, wygenerowane plany, serie, czas, objętości per partia, push/pull, diagnostyka.
- `BENCHMARK5_REPORT.md` — ten raport.

Kodu ani profili benchmarkowych nie zmieniono podczas oceny.
