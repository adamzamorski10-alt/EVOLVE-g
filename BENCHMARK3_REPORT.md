# EVOLVE — Benchmark 3: Ocena jakości generatora po B3.13

## Metodologia

Wygenerowano pełne plany treningowe dla czterech profili (Alex, Jordan, Marcus, Daniel) przy użyciu `build_deterministic_plan` z wymuszeniem generatora v2 (`PLAN_GENERATOR=v2`). Generowanie było read-only — żadnego kodu ani danych wejściowych nie zmieniono.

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

## Profile wejściowe (niezmienione)

| Profil | Wiek | Cel | Poziom | Sprzęt | Dni | Czas | Sport | Assessment |
|--------|------|-----|--------|--------|-----|------|-------|------------|
| Alex | 16 | masa mięśniowa | początkujący | hantle, ławka, gumy, mata | wt, pt, nd | 60 min | koszykówka czw (umiarkowana) | początkujący, 3 sesje, 4 h, rec 6 |
| Jordan | 28 | masa mięśniowa | średniozaawansowany | pełna siłownia | pn, wt, cz, sob | 75 min | brak | średniozaawansowany, 4 sesje, 5 h, rec 7 |
| Marcus | 22 | siła i wybuchowość | średniozaawansowany | pełna siłownia | pn, śr, pt | 60 min | koszykówka wt, sob (demanding) | średniozaawansowany, 3 sesje, 5 h, rec 5 |
| Daniel | 42 | redukcja | początkujący | hantle, gumy, mata (bez ławki) | wt, pt | 40 min | brak | początkujący, 2 sesje, 2 h, rec 6 |

Uwaga: `training_focus_json` determines `priority_scores` (kolejność na liście: pierwszy=10, ostatni=1). Jawne wartości priorytetów z profilu (np. klatka=9, plecy=3) generator ignoruje na rzecz kolejności listy.

## Wyniki generowania

Szczegółowe plany i dane ilościowe: `benchmark3_results.json`.

| Profil | Cel | Split | Dni | Ćwiczenia | Serie | Całkowity czas | Diagnostyka kluczowa |
|--------|-----|-------|-----|-----------|-------|----------------|----------------------|
| Alex | masa mięśniowa | full_body_3 | 3/3 | 15 | 44 | 110 min | barki 1 seria, brzuch 1 seria; klatka i plecy powyżej przydziału; plecy przekraczają sufit o 2 |
| Jordan | masa mięśniowa | upper_lower_4 | 4/4 | 27 | 91 | 218 min | klatka i biceps poniżej celu; plecy, barki, triceps, brzuch, nogi powyżej przydziału |
| Marcus | siła i wybuchowość | full_body_3 | 3/3 | 12 | 41 | 103 min | biceps 0, brzuch 0, łydek 0; brak ćwiczeń wybuchowych; plecy powyżej sufit; zmęczenie krzyżowe środa |
| Daniel | redukcja | full_body_2 | 2/2 | 9 | 28 | 70 min | barki 0, brzuch 2 serie mimo priorytetu 8; klatka i plecy powyżej przydziału |

## Oceny profilów

### Alex — 6,90/10

| # | Kategoria | Ocena | Uzasadnienie |
|---|-----------|-------|--------------|
| 1 | Dopasowanie do celu | 6 | Reps 6–12 (compound) i 10–20 (isolation) właściwe dla hipertrofii, ale dobór ćwiczeń nie różni się od innych celów masa — goal_category="hypertrophy" daje goal_suitability=0 (neutralny). |
| 2 | Dobór ćwiczeń | 5 | Dobry wybór złożonych (goblet squat, RMD, wyciskanie hantli, wiosłowanie), ale brak bezpośredniej pracy na barki boczne (1 seria pomocnicza), triceps tylko band_pushdown, hammer_curl 1 serie. |
| 3 | Kompatybilność sprzętowa | 9 | Wszystkie ćwiczenia używają wyłącznie hantli, ławki, gum i bodyweight — zgodnie z profilem "dom". |
| 4 | Rozkład partii | 4 | Bardzo nierównomierne: klatka 12, plecy 15, nogi 14; barki 4 (1 sesja), brzuch 1 (1 sesja) mimo priorytetów klatka=9, brzuch=7, łydki=7. |
| 5 | Objętość | 5 | Wiele grup poniżej celu (barki −6, brzuch −4, czworogłowe −1, dwugłowe −1); klatka powyżej przydziału (12 vs 10), plecy przekraczają sufit o 2. |
| 6 | Intensywność i bezpieczeństwo | 8 | Niepełnoletni (16 lat): submaksymalny wysiłek, brak testów 1WM, reps 6–12, ćwiczenia poziomu beginner — bezpieczne. |
| 7 | Regeneracja i sport | 8 | Koszykówka w czwartek (umiarkowana), treningi wt/pt/nd — brak pokrycia dni, bez zmęczenia krzyżowego. |
| 8 | Różnorodność | 8 | 15 różnych ćwiczeń, dobrze zróżnicowane między dniami (full_body_a/b rotacja). |
| 9 | Czas i praktyczność | 8 | Średnio ~37 min/sesja, w ramach 60-minutowego limitu, praktyczne dla domu. |
| 10 | Gotowość do progresji | 8 | Reps 6–12, double progression możliwe, submaksymalny wysiłek dla niepełnoletniego — dobrze przygotowane do progresji. |

**Średnia Alex: 6,90**

### Jordan — 7,60/10

| # | Kategoria | Ocena | Uzasadnienie |
|---|-----------|-------|--------------|
| 1 | Dopasowanie do celu | 6 | Reps 6–12 / 10–20 właściwe dla masy, ale cel nie wpływa na dobór ćwiczeń (goal_suitability=0 dla hypertrophy). |
| 2 | Dobór ćwiczeń | 8 | Bardzo dobry wybór: barbell_bench_press, barbell_row, back_squat, bulgarian_split_squat, lat_pulldown, incline_barbell_press — odpowiednie dla średniozaawansowanego. |
| 3 | Kompatybilność sprzętowa | 10 | Wszystkie ćwiczenia używają sprzętu z profilu pełnej siłowni (sztanga, hantle, maszyny, wyciąg, ławka, poręcze). |
| 4 | Rozkład partii | 5 | Nogi 33 serie i barki 20 dominują; klatka 12 i biceps 6 poniżej celu mimo priorytetów klatka=8, plecy=8. Nierównomierne. |
| 5 | Objętość | 5 | 91 serii na 4 dni (~23/sesję) to dużo; klatka i biceps poniżej celu, reszta powyżej przydziału; sesje 47–63 min. |
| 6 | Intensywność i bezpieczeństwo | 8 | Reps 6–12, ćwiczenia intermediate (back_squat, bulgarian_split_squat, barbell_row) — odpowiednie i bezpieczne. |
| 7 | Regeneracja i sport | 9 | Bez sportu, 4 dni treningowe (pn/wt/cz/sob) z dniami odpoczynku między — dobry rozkład regeneracji. |
| 8 | Różnorodność | 9 | 27 ćwiczeń, bardzo dobrze zróżnicowane między upper_a/b i lower_a/b. |
| 9 | Czas i praktyczność | 8 | Średnio ~54 min/sesja, w ramach 75-minutowego limitu, praktyczne na siłowni. |
| 10 | Gotowość do progresji | 8 | Reps 6–12, ćwiczenia złożone na bazie, double progression — dobrze przygotowane do progresji. |

**Średnia Jordan: 7,60**

### Marcus — 6,50/10

| # | Kategoria | Ocena | Uzasadnienie |
|---|-----------|-------|--------------|
| 1 | Dopasowanie do celu | 4 | Cel "siła i wybuchowość" → goal_category="strength", reps 3–6 dla compound (OK dla siły), ale **żadnych ćwiczeń wybuchowych** w planie mimo celu wybuchowości — box_jumps wymaga "box" (brak w sprzęcie), kettlebell_swing wymaga kettlebell (brak). goal_suitability=1 dla compound to jedynie remisitant, nie wystarczający. |
| 2 | Dobór ćwiczeń | 6 | Wszystkie złożone (back_squat, RMD, bench_press, barbell_row itd.) — dobry wybór dla siły, ale brak ćwiczeń wybuchowych/plyometrycznych i brak izolacji uzupełniających. |
| 3 | Kompatybilność sprzętowa | 10 | Wszystkie ćwiczenia używają sprzętu z profilu pełnej siłowni. |
| 4 | Rozkład partii | 4 | Bardzo nierównomierne: klatka 12, plecy 17, nogi 16; barki 4, biceps 0, triceps 3, brzuch 0, łydek 0 — biceps i brzuch całkowicie pominięte mimo priorytetów brzuch=7, klatka=7. |
| 5 | Objętość | 4 | 41 serii na 3 dni (~14/sesję) to nisko; wiele grup poniżej celu (barki −7, biceps −6, brzuch −5, czworogłowe −3, dwugłowe −2, łydek −6); plecy przekraczają sufit o 2. |
| 6 | Intensywność i bezpieczeństwo | 8 | Reps 3–6, ćwiczenia poziomu intermediate, recovery 5 — bezpieczne, submaksymalne dla celu siły. |
| 7 | Regeneracja i sport | 7 | Koszykówka wt/sob (demanding); środa (dzień po wtorku) odnotowana jako zmęczenie krzyżowe nóg z obniżoną objętością — obsłużone poprawnie. |
| 8 | Różnorodność | 6 | 12 ćwiczeń, tylko 1 izolacja (cable_crossover), reszta złożone — mała różnorodność w obrębie sesji. |
| 9 | Czas i praktyczność | 8 | Średnio ~34 min/sesja, w ramach 60-minutowego limitu, praktyczne. |
| 10 | Gotowość do progresji | 8 | Reps 3–6, ćwiczenia złożone na bazie siły, double progression — dobrze przygotowane do progresji siły. |

**Średnia Marcus: 6,50**

### Daniel — 7,20/10

| # | Kategoria | Ocena | Uzasadnienie |
|---|-----------|-------|--------------|
| 1 | Dopasowanie do celu | 5 | Cel "redukcja" nie jest rozpoznawany jako kategoria (goal_category="other", goal_factor=1.00 zamiast 0.90); reps z exercise defaults (8–12, 8–10, 10–15) — nie ma 특별nego podejścia do redukcji. |
| 2 | Dobór ćwiczeń | 7 | Dobry wybór dla domu bez ławki: floor_press zamiast wyciskania na ławce, band_lat_pulldown zamiast wyciągu, goblet_squat, pushups, plank. Brak pracy na barki bezpośrednio. |
| 3 | Kompatybilność sprzętowa | 10 | Wszystkie ćwiczenia używają tylko hantli, gum i bodyweight — bez ławki, zgodnie z profilem. |
| 4 | Rozkład partii | 4 | Bardzo nierównomierne: klatka 10, plecy 14, nogi 7; barki 0 (0 sesji!), brzuch 2 (1 sesja mimo priorytetu 8), biceps 1. |
| 5 | Objętość | 5 | 28 serii na 2 dni (14/sesję); klatka powyżej przydziału (10 vs 8), plecy przy suficie (14 vs 13); barki, brzuch, czworogłowe, dwugłowe poniżej celu. |
| 6 | Intensywność i bezpieczeństwo | 8 | Początkujący, ćwiczenia bezpieczne (goblet squat, pushups, plank, floor_press bez ławki), reps z exercise defaults. |
| 7 | Regeneracja i sport | 9 | Bez sportu, 2 dni treningowe (wt/pt) — dużo czasu na regenerację, recovery 6. |
| 8 | Różnorodność | 7 | 9 ćwiczeń, dobrze zróżnicowane między dniami, ale brak pracy na barki i mało na biceps/brzuch. |
| 9 | Czas i praktyczność | 9 | 35 min/sesja, w ramach 40-minutowego limitu, bardzo praktyczne dla domu. |
| 10 | Gotowość do progresji | 8 | Reps z exercise defaults, ćwiczenia proste dla początkującego, double progression możliwe. |

**Średnia Daniel: 7,20**

## Wynik benchmarku

| Profil | B2 (ref.) | B3 | Różnica |
|--------|-----------|-----|---------|
| Alex | 5,30 | 6,90 | +1,60 |
| Jordan | 7,40 | 7,60 | +0,20 |
| Marcus | 4,95 | 6,50 | +1,55 |
| Daniel | 6,00 | 7,20 | +1,20 |
| **Średnia** | **5,91** | **7,05** | **+1,14** |

## Szczególna ocena B3.13

### Czy dobór ćwiczeń faktycznie poprawił się względem poprzedniej wersji?

Częściowo. Zmiany wprowadzone przez B3.13 to przede wszystkim:
- Zakresy powtórzeń zależne od celu (siła: 3–6, masa: 6–12, redukcja: defaults) — widoczne w planach.
- `goal_suitability` jako remisitant w rankingu slotu (compound bonus dla siły, plyometric/explosive bonus dla wybuchowości) — **praktycznie niewidoczny w wynikach**, ponieważ większość slotów ma wyraźnie lepiej rangowane ćwiczenia (selection_rank decyduje), a goal_suitability rozstrzyga jedynie remisy.

Dla Marcus (cel: siła i wybuchowość) brak jest jakichkolwiek ćwiczeń wybuchowych w planie — goal_suitability nie wystarczył, aby wybrać box_jumps czy kettlebell_swing, które dodatkowo wymagają sprzętu niedeklarowanego w profilu.

### Czy różnice między celami wynikają z lepszej przydatności ćwiczeń, a nie tylko z zakresów powtórzeń?

**Głównie z zakresów powtórzeń.** Dobór ćwiczeń jest niemal identyczny dla różnych celów przy tym samym sprzęcie i poziomie. goal_suitability działa jako remisitant i rzadko zmienia wynik sortowania. Różnice między planami Alex, Jordan, Marcus, Daniel wynikają głównie z różnego sprzętu, poziomu, liczby dni i czasu sesji, a nie z celu treningowego.

### Czy priorytety mięśniowe nie zostały osłabione?

Nie zostały osłabione, ale są respektowane tylko przez kolejność na liście `training_focus_json` (pierwszy=10, ..., ostatni=1), a nie przez jawne wartości priorytetów z profilu. W efekcie niektóre wysokopriorytetowe grupy (np. brzuch dla Daniela z priorytetem 8) są pomijane, jeśli znajdują się nisko na liście lub nie mają odpowiednich ćwiczeń w slocie.

### Czy ćwiczenia eksplozywne są dobierane sensownie i zgodnie ze sprzętem?

Nie dla Marcus — mimo celu "siła i wybuchowość" plan nie zawiera żadnych ćwiczeń plyometrycznych/eksplozywnych, ponieważ box_jumps wymaga sprzętu "box" i kettlebell_swing wymaga "kettlebell", których nie ma w profilu. goal_suitability=2 dla tych ćwiczeń nie pomaga, jeśli nie przechodzą filtra `_exercise_allowed`.

### Czy nie pojawiły się nowe problemy z objętością, regeneracją lub czasem sesji?

Nie pojawiły się nowe problemy. Wszystkie problemy z objętością (niedobory barki/brzuch/biceps, przekroczenia sufitów klatka/plecy) oraz czasem sesji (Jordan 218 min łącznie, ale każda sesja w limicie) istnieją już w kodzie_generatora niezależnie od B3.13. Zmęczenie krzyżowe dla Marcus (środa po wtorku koszykówki) jest poprawnie obsłużone.

## Ocena czy B3.13 przyniósł korzyść

B3.13 wprowadza mechanizm goal-aware selection, ale jego wpływ na jakość wygenerowanych planów jest **minimalny** w obecnej implementacji:

**Plusy:**
- Zakresy powtórzeń są teraz zależne od celu (siła 3–6 vs masa 6–12) — widoczna różnica między planami.
- Nie wprowadzono regresji — wszystkie istniejące testy przechodzą (263/263).
- Mechanizm jest bezpieczny: goal_suitability to jedynie remisitant, nie może wypchnąć lepszego ćwiczenia.

**Minusy:**
- Dobór ćwiczeń praktycznie nie różni się między celami — goal_suitability rzadko rozstrzyga remisy.
- Brak ćwiczeń wybuchowych dla celu "siła i wybuchowość" (brak sprzętu w profilu + selection_rank dominuje).
- Cel "redukcja" nie jest rozpoznawany jako odrębna kategoria (goal_category="other", goal_factor=1.00).

Wzrost średniej z 5,91 (B2) na 7,05 (B3) wynika głównie z innych czynników (sprzęt, poziom, liczba dni), a nie bezpośrednio z B3.13. Sam B3.13 przynosi niewielką, ale pozytywną zmianę w zakresach powtórzeń bez regresji.

## Rekomendacja najważniejszego kolejnego usprawnienia

**Mapowanie celu treningowego na preferencje ćwiczeń (nie tylko priorytety mięśniowe).**

Obecnie `user.goal` wpływa wyłącznie na:
1. `goal_factor` (objętość: siła 0.80, redukcja 0.90, masa 1.00)
2. `goal_category` (zakresy reps, włączenie plyometrii)
3. `goal_suitability` (remisitant w rankingu: compound bonus dla siły, plyometric bonus dla wybuchowości)

Największą luką jest brak mapowania celu na konkretne preferencje ćwiczeń. Na przykład:
- **Siła**: preferować ciężkie złożone (barbell_bench_press, back_squat, conventional_deadlift, overhead_press) z wyższym selection_rank lub dodatkowym bonusem
- **Wybuchowość**: aktywnie wybierać box_jumps, kettlebell_swing, clean_and_press gdy sprzęt na to pozwala
- **Redukcja**: większa liczba ćwiczeń, krótsze przerwy, więcej izolacji finiszujących

Proponowana implementacja: dodać `goal_exercise_bonus` lub rozszerzyć `goal_suitability` o bonusy specyficzne dla exercise_id (nie tylko type/tag), np. dla celu "siła" dodatkowy bonus dla ćwiczeń z `EXPLOSIVE_EXERCISE_IDS` lub ciężkich compoundów, niezależnie od selection_rank — ale z zachowaniem priorytetu selection_rank nad bonusem celu (aby nie wypierać wyraźnie lepszych ćwiczeń).

To byłoby najważniejsze następne usprawnienie, ponieważ obecnie różnice między celami są głównie kosmetyczne (reps), a nie merytoryczne (dobór ćwiczeń).

## Pliki wynikowe

- `benchmark3_results.json` — pełne dane wygenerowanych planów (ćwiczenia, serie, reps, objętość, diagnostyka)
- `BENCHMARK3_REPORT.md` — ten raport
