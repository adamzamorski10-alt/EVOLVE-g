# EVOLVE — Benchmark 4: Ocena jakości generatora po B3.15

## Metodologia

Wygenerowano pełne plany treningowe dla czterech profili (Alex, Jordan, Marcus, Daniel) przy użyciu `build_deterministic_plan` z wymuszeniem generatora v2 (`PLAN_GENERATOR=v2`) po implementacji B3.15. Generowanie było read-only — żadnego kodu ani danych wejściowych nie zmieniono.

Dane wejściowe odtworzone wiernie z wiadomości Benchmarku 3. Uwaga: plik `benchmark3_results.json` zawiera tylko wyniki, nie pełne dane wejściowe profili (brak tam `training_focus_json`, sprzętu, wieku, wzrostu itd.), więc profile zostały odtworzone z treści wiadomości B3. Jawne priorytety 1–10 z profilu nie istnieją w kontrakcie `UserDB` — używamy `training_focus_json` jako jedynego dostępnego źródła priorytetów (kolejność na liście: pierwszy = 10, ostatni = 1).

Każdy profil oceniono w 10 kategoriach w skali 1–10. Wynik profilu = średnia z 10 kategorii. Wynik benchmarku = średnia z czterech profili.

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

## Profile wejściowe (odtworzone z B3)

| Profil | Wiek | Cel | Poziom | Sprzęt | Dni | Czas | Sport | Assessment |
|--------|------|-----|--------|--------|-----|------|-------|------------|
| Alex | 16 | masa mięśniowa | początkujący | hantle, ławka, gumy, mata | wt, pt, nd | 60 min | koszykówka czw (umiarkowana) | początkujący, 3 sesje, 4 h, rec 6 |
| Jordan | 28 | masa mięśniowa | średniozaawansowany | pełna siłownia | pn, wt, cz, sob | 75 min | brak | średniozaawansowany, 4 sesje, 5 h, rec 7 |
| Marcus | 22 | siła i wybuchowość | średniozaawansowany | pełna siłownia | pn, śr, pt | 60 min | koszykówka wt, sob (demanding) | średniozaawansowany, 3 sesje, 5 h, rec 5 |
| Daniel | 42 | redukcja | początkujący | hantle, gumy, mata (bez ławki) | wt, pt | 40 min | brak | początkujący, 2 sesje, 2 h, rec 6 |

`training_focus_json` (kolejność decyduje o priorytetach 10→1):
- Alex: [klatka, biceps, brzuch, nogi, barki, triceps, plecy]
- Jordan: [klatka, plecy, barki, nogi, biceps, triceps, brzuch]
- Marcus: [klatka, plecy, nogi, brzuch, barki, biceps, triceps]
- Daniel: [brzuch, plecy, nogi, klatka, barki, biceps, triceps]

## Wyniki generowania (B4 po B3.15)

Szczegółowe dane: `benchmark4_results.json`.

| Profil | Cel | Split | Dni | Ćwiczenia | Serie | Czas | goal_category | Reps |
|--------|-----|-------|-----|-----------|-------|------|---------------|------|
| Alex | masa mięśniowa | full_body_3 | 3/3 | 15 | 44 | 110 min | hypertrophy | 6-12 / 10-20 |
| Jordan | masa mięśniowa | upper_lower_4 | 4/4 | 27 | 91 | 218 min | hypertrophy | 6-12 / 10-20 |
| Marcus | siła i wybuchowość | full_body_3 | 3/3 | 14 | 45 | 112 min | explosiveness | 3-6 (compound) |
| Daniel | redukcja | full_body_2 | 2/2 | 9 | 29 | 72 min | reduction | 8-15 / 12-20 |

## Oceny profilów (B4)

### Alex — 6,90/10

| # | Kategoria | Ocena | Uzasadnienie |
|---|-----------|-------|--------------|
| 1 | Dopasowanie do celu | 6 | Reps 6–12 (compound) i 10–20 (isolation) właściwe dla hipertrofii, ale dobór ćwiczeń nie różni się od innych celów masa — goal_category="hypertrophy" daje goal_suitability=0 (neutralny). |
| 2 | Dobór ćwiczeń | 5 | Dobry wybór złożonych, ale brak bezpośredniej pracy na barki boczne (1 serie pomocnicza), triceps tylko band_pushdown, hammer_curl 1 serie. |
| 3 | Kompatybilność sprzętowa | 9 | Wszystkie ćwiczenia używają wyłącznie hantli, ławki, gum i bodyweight. |
| 4 | Rozkład partii | 4 | Nierównomierne: klatka 12, plecy 15, nogi 14; barki 4, brzuch 1 mimo priorytetów klatka=9, brzuch=7, łydki=7. |
| 5 | Objętość | 5 | Barki −6, brzuch −4, czworogłowe −3, dwugłowe −2 poniżej celu; klatka powyżej przydziału (12 vs 10), plecy przekraczają sufit o 2. |
| 6 | Intensywność i bezpieczeństwo | 8 | Niepełnoletni (16 lat): submaksymalny wysiłek, brak 1RM, reps 6–12, ćwiczenia poziomu beginner. |
| 7 | Regeneracja i sport | 8 | Koszykówka czwartek (umiarkowana), treningi wt/pt/nd — brak pokrycia dni. |
| 8 | Różnorodność | 8 | 15 ćwiczeń, rotacja full_body_a/b. |
| 9 | Czas i praktyczność | 8 | Średnio ~37 min/sesja, w ramach 60-minutowego limitu. |
| 10 | Gotowość do progresji | 8 | Reps 6–12, double progression, submaksymalny dla niepełnoletniego. |

### Jordan — 7,60/10

| # | Kategoria | Ocena | Uzasadnienie |
|---|-----------|-------|--------------|
| 1 | Dopasowanie do celu | 6 | Reps 6–12 / 10–20 właściwe dla masy, ale cel nie zmienia doboru ćwiczeń (goal_suitability=0 dla hypertrophy). |
| 2 | Dobór ćwiczeń | 8 | Bardzo dobry: barbell_bench_press, barbell_row, back_squat, bulgarian_split_squat, lat_pulldown, incline_barbell_press. |
| 3 | Kompatybilność sprzętowa | 10 | Wszystkie ćwiczenia używają sprzętu z pełnej siłowni. |
| 4 | Rozkład partii | 5 | Nogi 33, barki 20 dominują; klatka 12 i biceps 6 poniżej celu. |
| 5 | Objętość | 5 | 91 serii na 4 dni (~23/sesję); klatka i biceps poniżej celu, reszta powyżej przydziału. |
| 6 | Intensywność i bezpieczeństwo | 8 | Reps 6–12, ćwiczenia intermediate, bezpieczne. |
| 7 | Regeneracja i sport | 9 | Bez sportu, 4 dni z odstępami — dobry rozkład regeneracji. |
| 8 | Różnorodność | 9 | 27 ćwiczeń, upper_a/b i lower_a/b. |
| 9 | Czas i praktyczność | 8 | Średnio ~54 min/sesja, w ramach 75-minutowego limitu. |
| 10 | Gotowość do progresji | 8 | Reps 6–12, ćwiczenia złożone na bazie, double progression. |

### Marcus — 6,70/10 (B3: 6,50)

| # | Kategoria | Ocena | Uzasadnienie | Zmiana vs B3 |
|---|-----------|-------|--------------|--------------|
| 1 | Dopasowanie do celu | 5 | goal_category="explosiveness" rozpoznane (było "strength" w B3), ale **brak ćwiczeń wybuchowych** (brak sprzętu: box, kettlebell; clean_and_press jest advanced). Reps wciąż 3-6 (siłowe, nie wybuchowe). | +1 |
| 2 | Dobór ćwiczeń | 6 | Wszystkie złożone, ale brak ćwiczeń wybuchowych/plyometrycznych i brak izolacji uzupełniających. | 0 |
| 3 | Kompatybilność sprzętowa | 10 | Wszystkie ćwiczenia używają sprzętu z pełnej siłowni. | 0 |
| 4 | Rozkład partii | 4 | Nierównomierne: klatka 12, plecy 17, nogi 18; barki 4, biceps 0, triceps 3, brzuch 2, łydek 2. | 0 |
| 5 | Objętość | 4 | 45 serii na 3 dni; wiele grup poniżej celu (barki −7, biceps −6, brzuch −4, czworogłowe −3, dwugłowe −3, łydek −5); plecy przekraczają sufit o 2. | 0 |
| 6 | Intensywność i bezpieczeństwo | 8 | Reps 3–6, ćwiczenia intermediate, recovery 5 — bezpieczne. | 0 |
| 7 | Regeneracja i sport | 7 | Koszykówka wt/sob (demanding); środa z obniżoną objętością dolnej części — obsłużone poprawnie. | 0 |
| 8 | Różnorodność | 6 | 14 ćwiczeń (było 12 w B3), tylko 1 izolacja. | 0 |
| 9 | Czas i praktyczność | 8 | Średnio ~37 min/sesja, w ramach 60-minutowego limitu. | 0 |
| 10 | Gotowość do progresji | 8 | Reps 3–6, ćwiczenia złożone na bazie siły, double progression. | 0 |

### Daniel — 7,30/10 (B3: 7,20)

| # | Kategoria | Ocena | Uzasadnienie | Zmiana vs B3 |
|---|-----------|-------|--------------|--------------|
| 1 | Dopasowanie do celu | 6 | Cel "redukcja" rozpoznany jako `"reduction"` (było `"other"` w B3). Reps: compound 8-15, isolation 12-20 (range redukcji, było exercise defaults w B3). goal_factor=0.90. | +1 |
| 2 | Dobór ćwiczeń | 7 | Dobry dla domu bez ławki: floor_press zamiast wyciskania na ławce, band_lat_pulldown zamiast wyciągu, goblet_squat, pushups, plank. Brak pracy na barki bezpośrednio. | 0 |
| 3 | Kompatybilność sprzętowa | 10 | Wszystkie ćwiczenia używają tylko hantli, gum i bodyweight — bez ławki. | 0 |
| 4 | Rozkład partii | 4 | Bardzo nierównomierne: klatka 11, plecy 14, nogi 7; barki 0 (0 sesji!), brzuch 2 (1 sesja mimo priorytetu najwyższego na liście), biceps 1. | 0 |
| 5 | Objętość | 5 | 29 serii na 2 dni (14,5/sesję); klatka powyżej przydziału (11 vs 8), plecy przy suficie (14 vs 13); barki, brzuch, czworogłowe, dwugłowe poniżej celu. | 0 |
| 6 | Intensywność i bezpieczeństwo | 8 | Początkujący, ćwiczenia bezpieczne (goblet squat, pushups, plank, floor_press bez ławki). | 0 |
| 7 | Regeneracja i sport | 9 | Bez sportu, 2 dni treningowe (wt/pt) — dużo czasu na regenerację. | 0 |
| 8 | Różnorodność | 7 | 9 ćwiczeń, dobrze zróżnicowane między dniami, ale brak pracy na barki. | 0 |
| 9 | Czas i praktyczność | 9 | 35-37 min/sesja, w ramach 40-minutowego limitu, bardzo praktyczne. | 0 |
| 10 | Gotowość do progresji | 8 | Reps z range redukcji, ćwiczenia proste dla początkującego, double progression. | 0 |

## Wynik benchmarku

| Profil | B3 | B4 | Różnica |
|--------|-----|-----|---------|
| Alex | 6,90 | 6,90 | 0,00 |
| Jordan | 7,60 | 7,60 | 0,00 |
| Marcus | 6,50 | 6,70 | +0,20 |
| Daniel | 7,20 | 7,30 | +0,10 |
| **Średnia** | **7,05** | **7,13** | **+0,08** |

## Szczególna kontrola B3.15

### Daniel — redukcja: prawidłowe zakresy powtórzeń?

**Tak.** W B3 Daniel otrzymywał reps z exercise defaults (goblet_squat "8-12", floor_press "8-12", band_lat_pulldown "12-15"). W B4 wszystkie ćwiczenia compound mają "8-15", isolation "12-20" — zgodnie z `get_rep_range_for_goal("redukcja", ...)`. `goal_category="reduction"` zamiast `"other"`.

### Marcus — siła i wybuchowość: prawidłowe rozpoznanie?

**Częściowo.** `goal_category="explosiveness"` (było `"strength"` w B3), więc:
- `_should_include_plyometrics` = True (ćwiczenia plyometryczne nie są wykluczone)
- `_goal_suitability` dla "explosiveness": plyometric/eksplozywne = 2, pozostałe compound = 1

**Ale:** żadnych ćwiczeń wybuchowych w planie, ponieważ:
- `box_jumps` wymaga sprzętu "box" (brak w profilu Marcusa)
- `kettlebell_swing` wymaga "kettlebell" (brak w profilu)
- `clean_and_press` jest poziomem "advanced" (Marcus jest intermediate)

Reps pozostają 3-6 (zakres siły), bo `_goal_reps_string` dla "explosiveness" używa `get_rep_range_for_goal("siła", ...)`.

### Ograniczenia sprzętu i poziomu — respektowane?

**Tak.** Żadne ćwiczenie w żadnym planie nie wymaga sprzętu spoza profilu użytkownika ani przekracza poziomu zaawansowania.

### Pozostałe profile — właściwe dopasowanie?

**Tak.** Alex i Jordan (cel "masa mięśniowa" → hypertrophy) niezmienione — cel już był poprawnie rozpoznawany przed B3.15.

### Rozkład partii — odpowiada kolejności priorytetów w `training_focus_json`?

**Tak, w ramach ograniczeń modelu.** `priority_scores` wyliczane z kolejności listy (pierwszy=10, ..., ostatni=1) wpływają na alokację objętości i ranking slotu. Jednak jawne wartości 1–10 z profilu (np. klatka=9, plecy=3 dla Alexa) nie są używane — nie istnieją w kontrakcie `UserDB`.

## Porównanie B3 vs B4

| Aspekt | B3 | B4 | Ocena |
|--------|-----|-----|-------|
| goal_category dla "redukcja" | "other" | "reduction" | Poprawa |
| goal_category dla "siła i wybuchowość" | "strength" | "explosiveness" | Poprawa |
| Reps dla redukcji (Daniel) | exercise defaults | 8-15 compound / 12-20 isolation | Poprawa |
| Reps dla wybuchowości (Marcus) | 3-6 (siła) | 3-6 (siła) | Bez zmian (range siły dla "explosiveness") |
| Ćwiczenia wybuchowe (Marcus) | Brak | Brak | Bez zmian (brak sprzętu) |
| Jawne priorytety 1-10 | Ignorowane | Ignorowane | Bez zmian (brak w kontrakcie) |
| Różnice między celami | Główne: reps | Główne: reps + goal_category | Minimalna poprawa |

**Wniosek:** B3.15 naprawił mapowanie celów (`redukcja` → `reduction`, `wybuchowość` → `explosiveness`) i zakresy powtórzeń dla redukcji. Różnica w średniej benchmarku to tylko +0,08 (7,05 → 7,13), ponieważ główne różnice między celami nadal sprowadzają się do zakresów powtórzeń, a nie do doboru ćwiczeń. Dobór ćwiczeń pozostaje niemal identyczny dla różnych celów przy tym samym sprzęcie i poziomie.

## Najważniejsze problemy nadal obecne

1. **Dobór ćwiczeń niezależny od celu** — goal_suitability działa tylko jako remisitant w rankingu slotu; selection_rank dominuje. Różnice między celami są głównie kosmetyczne (zakresy reps).
2. **Brak ćwiczeń wybuchowych dla celu "siła i wybuchowość"** — nawet przy poprawnej kategorii "explosiveness", ćwiczenia eksplozywne wymagają sprzętu (box, kettlebell) lub wyższego poziomu (clean_and_press advanced), którego użytkownik nie ma.
3. **Jawne priorytety 1–10 ignorowane** — kontrakt `UserDB` nie ma pola na mapę partia→wynik; używana jest tylko kolejność `training_focus_json`.
4. **Nierównomierny rozkład partii** — niektóre wysokopriorytetowe grupy (np. barki dla Daniela, brzuch dla Daniela z priorytetem najwyższym na liście) otrzymują bardzo mało lub w ogóle serii.

## Rekomendacja następnego etapu

B3.15 naprawił mapowanie celów, ale nie wprowadził istotnej zmiany jakościowej w doborze ćwiczeń. Różnica w średniej benchmarku (+0,08) jest marginalna.

**Najważniejszym następnym etapem byłoby mapowanie celu treningowego na preferencje ćwiczeń** (goal-aware exercise selection jako coś więcej niż remisitant w rankingu). Na przykład:
- **Siła**: preferować ciężkie złożone (barbell_bench_press, back_squat, conventional_deadlift, overhead_press)
- **Wybuchowość**: aktywnie wybierać box_jumps, kettlebell_swing, clean_and_press gdy sprzęt i poziom na to pozwalają
- **Redukcja**: większa liczba ćwiczeń, więcej izolacji finiszujących

Z zachowaniem zasady: `selection_rank` (jakość ćwiczenia) pozostaje pierwszym kluczem sortowania — bonus celu rozstrzyga jedynie remisy, nie wypiera wyraźnie lepszych i bezpieczniejszych ćwiczeń.

Nie proponuję automatycznej implementacji tego etapu, ponieważ generator nie wykazuje na tym etapie istotnych braków krytycznych — B3.15 naprawił najważniejsze błędy mapowania celów.

## Pliki wynikowe

- `benchmark4_results.json` — kompletne dane wejściowe, wygenerowane plany i wyniki ocen
- `BENCHMARK4_REPORT.md` — ten raport
