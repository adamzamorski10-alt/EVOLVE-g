# EVOLVE Training Intelligence Lab — Faza 0, zamknięcie etapu

**Status:** ZAKOŃCZONO (faza zamrożona, brak dalszych prac)  
**Data:** 2026-12-10  
**Autor:** Kilo (asystent inżynierski)  
**Moduły objęte:** `app/evaluation/training_quality.py`, `tests/test_training_quality.py`, `docs/EVOLVE_TRAINING_QUALITY_EVALUATION_DESIGN.md`

---

## 1. Cel fazy 0

Utworzyć niezależny benchmark oceniający rzeczywistą jakość wygenerowanych planów treningowych z perspektywy doświadczonego trenera personalnego — bez modyfikacji generatora, bez nowej infrastruktury produkcyjnej, bez dopasowywania evaluatora do wyników generatora.

---

## 2. Architektura diagnostyki i oceny (istniejąca, niezmieniona)

### 2.1 Lokalizacja i zależności

| Element | Ścieżka | Opis |
|---------|---------|------|
| Evaluator v1 | `app/evaluation/training_quality.py` | Pure domain layer, read-only, bez DB, bez mutacji |
| Testy evaluatora | `tests/test_training_quality.py` | Scenariusze S1-S11 na syntetycznych planach |
| Projekt architektoniczny | `docs/EVOLVE_TRAINING_QUALITY_EVALUATION_DESIGN.md` | Pełny opis kryteriów A1-A7, scoringu, bezpieczeństwa, kontraktu |
| Generator produkcji | `app/plan/generator_v2.py` | Nie modyfikowany w fazie 0 |
| Punkt wejścia generowania | `app/plan/deterministic.py` | `build_deterministic_plan()`, `PLAN_GENERATOR=v2` |

### 2.2 Przepływ oceny

```
profile + assessment + constraints
        |
        v
[generator_v2] -> plan (tydzień)
        |
        v
[training_quality.evaluate_plan(plan, ctx)] -> QualityReport
        |
        v
raport: quality_score, band, area_scores A1-A7, safety, contract, confidence
```

Ocena jest read-only: nie zapisuje planu, nie tworzy sesji, nie modyfikuje profilu, nie wywołuje logiki rankingu generatora.

### 2.3 Kontekst oceny (`EvaluationContext`)

Wymagane: `profile`, `goal`, `frequency`, `availability`, `equipment`.
Opcjonalne: `avoid_exercises`, `contraindications`, `sport_load`, `recovery_score`, `session_duration_min`, `execution_evidence`, `previous_weeks`.

### 2.4 Kryteria jakości (A1-A7, waga w quality_score)

| Obszar | Nazwa | Waga | Co ocenia |
|--------|-------|------|-----------|
| A1 | Dobór ćwiczeń i dopasowanie do celu | 20% | Wzorce ruchowe, dopasowanie do profilu/celu, wykonalność na sprzęcie |
| A2 | Objętość i częstotliwość | 15% | Objętość per partia, rozkład przez tydzień, brak premii za ilość |
| A3 | Intensywność, serie, powtórzenia, RIR | 15% | Zakresy reps, serie, RIR/RPE, przerwy |
| A4 | Regeneracja i zarządzanie zmęczeniem | 15% | Dni wolne, obciążenie sportowe, wynik regeneracji |
| A5 | Progresja i długoterminowa skuteczność | 15% | Mechanizm progresji, deload, brak stagnacji bez uzasadnienia |
| A6 | Bezpieczeństwo i przeciwwskazania | 10% | CONFIRMED_THREAT / POTENTIAL_RISK / NOTE, sprzęt, avoid list |
| A7 | Spójność, praktyczność, jakość całości | 10% | Czas sesji, instrukcje, wewnętrzna spójność |

### 2.5 Bezpieczeństwo (osobna od quality_score)

| Poziom | Opis | Skutek |
|--------|------|--------|
| `CONFIRMED_THREAT` | Potwierdzone zagrożenie | Blokuje rekomendację, quality_score ≤ 39 (band F) |
| `POTENTIAL_RISK` | Potencjalne ryzyko | Obniża A6, generuje rekomendację |
| `NOTE` | Uwaga informacyjna | Brak wpływu na wynik |

### 2.6 System scoringu

- Każdy obszar: 0-100 (100 minus odjęte punkty, min 0).
- `quality_score` = średnia ważona z ocenialnych obszarów (wagi renormalizowane jeśli część brak danych).
- `key_data_missing` (brak profilu/celu/sprzętu) → `quality_score = null`.
- `total_weight < 50` → `quality_score = null`.
- Puste plan → score capped at 15.
- `A1-SERIOUS_DEFICIENCY` → score capped at 55.
- Min area < 40 → score capped at 60; < 60 → capped at 75.
- `CONFIRMED_THREAT` → score capped at 39.

Pasma: A (90-100), B (75-89), C (60-74), D (40-59), F (0-39).

### 2.7 Poziom pewności (confidence, nie wpływa na score)

| Poziom | Kryteria |
|--------|----------|
| Wysoki | Kluczowe dane znane (profil, cel, sprzęt) |
| Średni | Brakują dane niekrytyczne lub POTENTIAL_RISK/NOTE |
| Niski | Brakują dane kluczowe (profil, cel, sprzęt) |

---

## 3. Przeprowadzone benchmarki (faza 0)

### 3.1 Metoda

Wygenerowano 7 kompletnych, realistycznych profili użytkowników używając **wyłącznie rzeczywistych pól profilu obsługiwanych przez EVOLVE** (brak wymyślonych parametrów). Plany wygenerowano rzeczywistym, produkcyjnym przepływem (`build_deterministic_plan`, `PLAN_GENERATOR=v2`) — nie tworzono przykładowych planów ręcznie. Każdy plan oceniono zowel istniejącym EVOLVE Training Quality Evaluator v1, jak i niezależnie z perspektywy dobrego trenera personalnego.

### 3.2 Zestawienie profili i wyników

| # | Profil | Dni | Cel | Sprzęt | Poziom | Score | Band | Confidence |
|---|--------|-----|-----|--------|--------|-------|------|------------|
| p1 | Początkujący, trening całego ciała | 3 | masa | pełna siłownia | beginner | 98 | A | wysoki |
| p2 | Średniozaawansowany, hipertrofia (UL) | 4 | masa | pełna siłownia | intermediate | 98 | A | wysoki |
| p3 | Zaawansowany, siła (UL) | 4 | siła | pełna siłownia | advanced | 96 | A | wysoki |
| p4 | Specjalizacja klatka+ramiona (UL) | 4 | masa | pełna siłownia | intermediate | 98 | A | wysoki |
| p5 | Koszykarz, siła + koszykówka 3x/tydzień | 3 | masa | pełna siłownia | intermediate | 98 | A | wysoki |
| p6 | Ograniczony czas i sprzęt (FB) | 2 | redukcja | hantle + ławka | beginner | 98 | A | wysoki |
| p7 | Niska regeneracja (3/10) | 3 | masa | pełna siłownia | beginner | 97 | A | wysoki |

Wszystkie plany otrzymały ocenę A (96-98 pkt) od evaluatora v1. **Wynik overall nie jest ostateczną oceną jakości** — każdy plan ma spójne, powtarzalne findings, których evaluator v1 nie wyłapuje w pełni z perspektywy trenera.

### 3.3 Gdzie zapisano benchmark

Pełne wyniki (7 planów z ćwiczeniami, seria, czasem, diagnostyką harmonogramu, obszarami A1-A7, safety, contract, soft findings, rekomendacjami):

**`F:\Projects\Training_coach\evolution_quality_assessment.json`**

Skrypt generujący: `F:\Projects\Training_coach\evolve_quality_assessment.py` (nie jest częścią produkcji, tylko narzędziem ewaluacyjnym).

---

## 4. Znane ograniczenia evaluatora v1

1. **Nie importuje logiki generatora** — ocenia wyjście tylko, nie proces. Nie może wykryć przyczyny decyzji w kodzie generatora.
2. **Brak RIR/RPE w outputcie planu** — evaluator szuka pól `rpe`/`effort`, generator może wyliczać `target_rir`/`target_rpe` pod innymi nazwami → wszystkie ćwiczenia oceniane jako brak RIR/RPE (A3-MISSING_RISR_ALL w 7/7 planów).
3. **Nie nagradza większej objętości/liczby ćwiczeń** — celowo, zgodnie z zasadą "jakość > ilość".
4. **Brak danych ≠ sukces** — brak kluczowych danych (profil, cel, sprzęt) daje `quality_score = null`.
5. **Kontekst przed regułą sztywną** — zakresy powtórzeń oceniane kontekstowo, nie jako sztywne progi.
6. **Ocena pojedynczego planu** — nie ocenia rzeczywistej skuteczności treningowej w długim okresie (wymaga danych wykonania i obserwacji).

---

## 5. Wykryte problemy generatora (nie naprawiane w fazie 0)

### Problem 1 — Brak preskrypcji RIR/RPE na każdym ćwiczeniu (wszystkie 7 plany)

Każde ćwiczenie we wszystkich planach ma `A3-MISSING_RISR_ALL` lub `A3-MISSING_RISR_PARTIAL`. Użytkownik nie wie, jak blisko upadku wykonać serie.

**Przyczyna prawdopodobna:** Niezgodność nazw pól między `_build_coaching_prescription()` (wylicza `target_rir`/`target_rpe`) a polami oczekiwanymi przez evaluator (`rpe`/`effort`).

**Wpływ:** A3 = 90/100 we wszystkich planach. Kluczowa zmienna treningowa niewyrażona.

### Problem 2 — Zbyt mało ćwiczeń złożonych dla celu siła (p3)

Plan p3 (goal="siła", poziom advanced): 12 złożonych z 27 ćwiczeń (44%). Izolacje w niskich zakresach 8-12 powtórzeń — nieadekwatne dla celu siła.

**Przyczyna prawdopodobna:** `GOAL_VOLUME_FACTORS["siła"] = 0.80` redukuje objętość, ale nie zwiększa udziału ćwiczeń złożonych. Brak dedykowanej logiki "siła = więcej złożonych, mniej izolacji".

**Wpływ:** `A1-TOO_LITTLE_COMPOUND_FOR_STRENGTH`, A1 = 90/100.

### Problem 3 — Brak redukcji objętości przy niskiej regeneracji (p7)

Użytkownik z `recovery_score=3` otrzymuje plan z takimi samymi seriami per ćwiczenie jak plany z pełną regeneracją. Generator ogranicza liczbę ćwiczeń na sesję, ale nie zmniejsza serii.

**Przyczyna prawdopodobna:** Volume targets obliczane wyłącznie od `strength_level` i `goal`, bez uwzględnienia `recovery_score`.

**Wpływ:** `A4-LOW_RECOVERY_NO_ADJUSTMENT`, A4 = 95/100.

### Problem 4 — Brakujące wzorce ruchu przy ograniczonym sprzęcie/regeneracji (p6, p7)

- p6 (2 dni, hantle+ławka): brak `vertical_pull` — nie ma ciągnięcia w pionie.
- p7 (3 dni, niska regeneracja): brak `core` i `horizontal_pull`.

**Przyczyna prawdopodobna:** Przy ograniczonym sprzęcie lub niskim limicie ćwiczeń generator nie może zmieścić wszystkich wzorców w puli dostępnych.

**Wpływ:** `A1-MISSING_PATTERNS`, A1 = 92-96/100.

### Problem 5 — Przekroczenie limitu ćwiczeń na sesję dla poziomu advanced (p3)

Poniedziałek: 8 ćwiczeń, Czwartek: 7, limit dla advanced to 6.

**Przyczyna prawdopodobna:** Rozbieżność definicji limitów między generatorem (`_exercise_limit` zwraca 8 dla advanced) a evaluatorem (limit 6 dla wszystkiego poza intermediate).

### Problem 6 — Plank w range'u 45-60s flagowany jako extreme reps (p6)

`A3-EXTREME_REPS` — plank isometryczny 45-60 s uznany za powyżej typowego zakresu treningowego.

**Przyczyna prawdopodobna:** Generator nie mapuje czasu trwania isometrycznego na odpowiedni zakres powtórzeń.

---

## 6. Rekomendowana kolejność napraw (do fazy 1+)

| Priorytet | Obszar | Dlaczego | Dotknięte plany |
|-----------|--------|----------|-----------------|
| 1 | Preskrypcja intensidady (RIR/RPE) | Występuje w 7/7 planów; bez tego użytkownik nie wie jak trenować; najłatwiejsza lokalna zmiana (mapowanie pól w outputcie) | Wszystkie |
| 2 | Dobór ćwiczeń i rep ranges do celu | Wpływa na effekt i bezpieczeństwo; cel siła z 44% złożonych; brak vertical_pull przy ograniczonym sprzęcie | p3, p6, p7 |
| 3 | Regeneracja i objętość | Niski recovery_score nie przekłada się na redukcję objętości; sport nie wystarczająco uwzględniony w rozkładzie zmęczenia | p7, p5 |

**Zalecana pierwsza zmiana:** Dodać preskrypcję RIR/RPE do każdego ćwiczenia w wyjściu generatora, zgodną z polami oczekiwanymi przez evaluator v1 (`rpe` lub `effort`). Zmiana lokalna, nie wymaga modyfikacji logiki doboru ćwiczeń ani splitu.

---

## 7. Elementy zachowane (bez zmian)

- Wszystkie istniejące testy: `tests/test_training_quality.py`, `tests/test_generator_v2_splits.py`, `tests/test_training_e2e_flow.py`, `tests/test_sport_profile_planning.py` i pozostałe.
- Evaluator v1 w `app/evaluation/training_quality.py` — bez modyfikacji.
- Generator v2 w `app/plan/generator_v2.py` — bez modyfikacji.
- Moduł diagnostyki `app/diagnostics/` — bez modyfikacji.
- Moduł adaptacji `app/training/adaptation.py`, `app/training/evaluation.py` — bez modyfikacji.
- Dokumentacja `docs/EVOLVE_TRAINING_QUALITY_EVALUATION_DESIGN.md` — bez modyfikacji.
- `docs/EVOLVE_TRACE_DESIGN.md` — bez modyfikacji.
- `docs/PLAN_SAMPLES_V2.md` — istnieje, wygenerowane wcześniej realnym kodem.

---

## 8. Pliki utworzone w fazie 0 (tylko dokumentacja i narzędzia ewaluacyjne)

| Plik | Opis |
|------|------|
| `evolution_quality_assessment.json` | Pełne wyniki benchmarku 7 planów (ćwiczenia, serie, czas, A1-A7, safety, contract, soft findings) |
| `evolve_quality_assessment.py` | Skrypt generujący benchmark (narzędzie ewaluacyjne, nie produkcja) |
| `docs/EVOLVE_PHASE_0_CLOSURE.md` | Ten dokument — podsumowanie i zamknięcie fazy 0 |

**Plik benchmarku:** `F:\Projects\Training_coach\evolution_quality_assessment.json`

---

## 9. Raport końcowy

### Co zostało utworzone lub zaktualizowane

- **Utworzone:** `docs/EVOLVE_PHASE_0_CLOSURE.md` (ten dokument — pełne podsumowanie fazy 0)
- **Utworzone:** `evolution_quality_assessment.json` (benchmark 7 planów, pełne wyniki)
- **Utworzone:** `evolve_quality_assessment.py` (skrypt ewaluacyjny, nie produkcja)
- **Zaktualizowane:** nic w kodzie produkcyjnym — zero zmian w generatorze, evaluatorze, diagnostyce ani adaptacji.

### Gdzie znajduje się zapisany benchmark

`F:\Projects\Training_coach\evolution_quality_assessment.json` — zawiera wszystkie 7 wygenerowanych planów z pełnymi detalami (ćwiczenia, serie, powtórzenia, czas sesji, diagnostykę harmonogramu, wyniki A1-A7, ocenę bezpieczeństwa, contract issues, soft findings, rekomendacje).

### Czy wszystkie dotychczasowe rezultaty zostały zachowane

**Tak.** Żadnego kodu nie usunięto ani nie zmodyfikowano. Wszystkie istniejące testy, evaluator v1, generator v2, moduł diagnostyki i moduł adaptacji pozostają nienaruszone. Dokumentacja projektowa (`docs/EVOLVE_TRAINING_QUALITY_EVALUATION_DESIGN.md`, `docs/EVOLVE_TRACE_DESIGN.md`) została zachowana bez zmian.

### Czy etap można uznać za zamknięty

**Tak.** Faza 0 EVOLVE Training Intelligence Lab jest zakończona i zamrożona:
- Evaluator v1 jest wdrożony i przetestowany (scenariusze S1-S11).
- Przeprowadzono benchmark 7 realistycznych profili z rzeczywistym generatorem produkcyjnym.
- Zidentyfikowano mocne strony, błędy, słabości, przyczyny w logice generatora oraz rekomendowaną kolejność napraw.
- Nie wprowadzono żadnych zmian w kodzie produkcyjnym, zgodnie z ograniczeniami fazy 0.

Dalszy rozwój (naprawa generatora, faza 1+) może nastąpić w osobnym etapie, opierając się na tym raporcie.

---

*Koniec dokumentu. Faza 0 zamknięta.*
