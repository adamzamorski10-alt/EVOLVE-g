# EVOLVE Training Intelligence Lab — Discovery & Project Design

**Status:** Projekt (brak implementacji)  
**Cel:** Odtwarzanie, analiza i zrozumienie całego procesu decyzyjnego EVOLVE (generowanie + adaptacja planów) przy użyciu tego samego kodu produkcyjnego, bez duplikowania mechanizmów treningowych.

---

## 1. Odkrycie rzeczywistych przepływów (DISCOVERY)

### 1.1 Przepływ generowania planu (Generation)

```
PROFILE (UserDB) + ASSESSMENT (AssessmentDB, wersjonowany) + PROGRESS EVIDENCE
          ↓
POST /app/plan/generate  (app/plan/routes.py:app_generate_plan)
          ↓
build_deterministic_plan(user, assessment, progress_evidence)
          ↓  app/plan/deterministic.py:29
PLAN_GENERATOR env (domyślnie "v2") → build_split_plan  (app/plan/generator_v2.py:2435)
          ↓
[walidacja wieku 13–100] → [częstotliwość target_days] → [dostępność/okna]
 → [poziom siły _resolve_strength_level] → [split klucz _split_key] → [szablony SLOT_TEMPLATES]
 → [priorytety mięśniowe priority_scores z focus/improvement_areas]
 → [budżet objętości tygodniowy build_weekly_volume_plan (weekly_planner.py)]
 → [pętla dni: wypełnianie slotów _fill_slot → ranking _slot_rank_key → limity sufitu/czasu]
 → [reguły początkującego, pokrycie priorytetów, przeliczenie objętości _recompute_plan_volumes]
 → [egzekwowanie sufitu objętości (usuwanie izolacji)]
 → [rekomendacje trenerskie _build_coaching_prescription: RIR/RPE/przerwy/tempo/progresja]
 → [diagnostyka: volume_notes, time_notes, schedule_diagnostics]
          ↓
Zapis do user.weekly_plan_json z metadanymi _evolve_core (provenance, fingerprinti)
```

**Kluczowe punkty decyzyjne w generatorze (miejsca do przechwycenia):**
- `generator_v2.py:_select_training_days` — wybór dni treningowych vs zadeklarowana dostępność.
- `generator_v2.py:_split_key` + `SPLIT_TEMPLATES` — wybór splitu (full_body / upper_lower / ppl).
- `generator_v2.py:_compute_allocated_volumes` — alokacja objętości per partia (podłoga + waga priorytetu × sufit).
- `generator_v2.py:build_weekly_volume_plan` (weekly_planner.py) — rozkład budżetu serii między sesje.
- `generator_v2.py:_fill_slot` — wybór JEDNEGO ćwiczenia na slot z listy kandydatów (odrzuceni nie są rejestrowani z przyczynami).
- `generator_v2.py:_filter_candidates_for_pattern` — filtry: sprzęt, poziom, przeciwwskazania, wzorzec, typ, allow_repeat, rodzina, plyometryka, wiek.
- `generator_v2.py:_slot_rank_key` — ranking: selection_rank, priorytet, opis, cel, objętość, powtórzenia cross-session.
- `generator_v2.py` (pętla slotów, ok. 3000–3200) — limity sufitu objętości, czasu sesji,疲劳 sportowy (cross-day), zmniejszanie serii nóg.
- `generator_v2.py:_ensure_beginner_full_body_rules`, `_ensure_high_priority_coverage` — dokładanie ćwiczeń po głównej pętli.
- `generator_v2.py:_build_coaching_prescription` — RIR, RPE, rest_seconds, tempo, progression_rule.

### 1.2 Przepływ adaptacji (Adaptation)

```
UKOŃCZONE SESJE (TrainingSessionDB + TrainingSetResultDB, ostatnie 6)
          ↓
_build_adaptive_plan (app/training/routes.py:2082)
          ↓
dla każdego ćwiczenia w ostatniej sesji:
   evaluate_exercise (app/training/evaluation.py:16) → progress/maintain/reduce/insufficient_data
   adapt_exercise (app/training/adaptation.py:24) → propozycja next weight/reps (bounded ±2.5%, max ±5%)
          ↓
_whole_plan_adaptation_decision (app/training/routes.py:1850)
   → maintain / progress / reduce_volume / increase_volume / deload / reduce_frequency / change_exercises
          ↓
_apply_volume_adjustment (zmiana serii ±1, sufit 1–5, respektuje volume_budget ceiling)
_rotate_stagnant_exercises (rotacja wariantów przy post-deload stagnacji)
          ↓
zapis do AdaptivePlanRevisionDB (previous_plan_json, applied_plan_json, decision_summary_json, _evolve_adaptation metadata)
          ↓
_effective_plan (routes.py:341) — rozstrzyga bazę vs adaptację + transient recovery constraint (25%/50%)
```

**Kluczowe punkty decyzyjne w adaptacji:**
- `evaluation.py:evaluate_exercise` — completion_pct < 80% → reduce; RPE > 8 → maintain; reps < target → maintain; else progress.
- `adaptation.py:adapt_exercise` — bounded load/reps change, algorithm `deterministic-v2`.
- `routes.py:_whole_plan_adaptation_decision` — decyzja całego planu z reason_codes (POST_DELOAD_STAGNATION, LONG_TERM_STAGNATION, HIGH_RPE_PATTERN, MESOCYCLE_DELOAD_DUE, MISSED_SESSIONS, CONSISTENT_PROGRESS, STABLE_PROGRESSION, MIXED_SIGNALS).
- `routes.py:_mesocycle_fatigue_deload_needed` — deload po 12+ sesjach / 28+ dni / RPE ≥ 7.5.
- `routes.py:_detect_missed_sessions`, `_high_rpe_session_pct` — sygnały częstotliwości i zmęczenia.

### 1.3 Przepływ decyzyjny Today / wykonanie (Decision Engine)

```
decision_for_user (app/decision_service.py:103)
   → goal_states (build_goal_training_state)
   → recovery (recovery_for_date, app/recovery/routes.py)
   → training (_latest_training_signal → evaluate_session)
   → nutrition (_nutrition_signal)
   → build_decision (app/decision_engine.py:51)
       → train_as_planned / reduce_training / recover / progress_training / maintain_training / insufficient_data
```

Używane w `GET /app/training/today` i `POST /app/training/sessions/start` do blokowania/ zezwalania na start.

---

## 2. Luki — czego obecnie NIE da się odzyskać

| # | Obszar | Brakująca informacja | Gdzie dodać instrumentację |
|---|--------|----------------------|---------------------------|
| G1 | Generacja | **Kandydaci odrzuceni na slocie** i przyczyna odrzucenia (sprzęt, poziom, contre-indykacja, allow_repeat, sufitu objętości, rodzina, plyometria). `_fill_slot` zwraca tylko `candidates[0]`; lista odrzuconych ginie. | `_fill_slot` / `_filter_candidates_for_pattern` — zapisz listę kandydatów z kodem odrzucenia lub wybranego + range rankingu. |
| G2 | Generacja | **Dlaczego wybrano dokładnie tę liczbę serii** (cesura sufitu, limit czasu, reguła początkującego 3 serie, cross-day fatigue −1 seria). Decyzje są rozproszone w pętli slotów (~3000–3200). | Każda modyfikacja `sets_val` w pętli slotów — zapisz (slot, ćwiczenie, sets_before, sets_after, powód). |
| G3 | Generacja | **Ścieżka fallback**: `_bodyweight_fallback`, `_find_alternative_for_group`, pominięcie slotu (continue), zmniejszenie liczby dni (`reduced_days`). Nie widać, który slot został zastąpiony/pominięty i dlaczego. | Wszystkie `continue` / fallback w pętli dni i slotów — zapisz zdarzenie z powodem. |
| G4 | Generacja | **Zmęczenie sportowe cross-day**: `_cross_day_sport_fatigue_region`, `_day_has_high_lower_body_sport_load` — które dni zostały obciążone i z jakiego powodu (sport z poprzedniego dnia, demanding, nogi). | Pętla dni w `build_split_plan` — zapisz per dzień: fatigued_region, is_sport_day, sport_lower_body_load. |
| G5 | Generacja | **Przeciwwskazania zdrowotne**: które tagi contraindications zostały wyciągnięte i które ćwiczenia nimi zablokowane. | `_extract_contraindications` + `_exercise_allowed` — zapisz mapę blocked_contraindications → ćwiczenia. |
| G6 | Generacja | **Brak wersji kodu (Git commit)** i brak `generated_at` (jest `None`). Provenance `_evolve_core` ma schema_version, fingerprints, ale nie git SHA ani timestampu. | `app_generate_plan` — dodaj git commit SHA (zmienna env lub odczyt z `.git/HEAD`) i `generated_at = datetime.now().isoformat()`. |
| G7 | Generacja | **Który generator był użyty** (env `PLAN_GENERATOR` v1/v2) nie jest w provenance (tylko w `_planner.version` jako string). | Zapisz `generator_variant = os.environ.get("PLAN_GENERATOR")`. |
| A1 | Adaptacja | **Brak pełnego łańcucha śledzenia** per ćwiczenie: planowana → ewaluacja → adaptacja → decyzja całego planu → volume adjust → rotacja. Każdy etap ma własną strukturę, niepowiązaną ze sobą w jednym trace. | `_build_adaptive_plan` — zbuduj jeden trace obiekt łączący per-exercise evaluation + adapt_exercise + whole_plan_decision + volume/rotation changes. |
| A2 | Adaptacja | **Decyzje rozważane, ale nie zastosowane** (np. increase_volume wstrzymane przez brak volume_budget — `BUDGET_HEADROOM_UNVERIFIED`, `VOLUME_CEILING_REACHED`). Zapisane są tylko w `reason_codes` adaptacji, nie jako osobne "considered but not applied". | Rozszerz `_evolve_adaptation` o sekcję `considered_decisions` z decyzjami odrzuconymi i przyczynami. |
| A3 | Adaptacja | **Brak powiązania adaptacji z konkretnymi sesjami źródłowymi na poziomie per-ćwiczenie** (source_session_ids jest na poziomie całej rewizji, nie per ćwiczenie). | Trace per ćwiczenie z session_id źródłowym. |
| R1 | Reprodukowalność | **Brak historii uruchomień generowania** — każde `weekly_plan_json` nadpisuje poprzedni; brak porównania wersji generatora (v1 vs v2) na tych samych danych wejściowych. | Nowa tabela `plan_generation_run` (run history) z input snapshotem, output planem, metadanymi. |
| R2 | Reprodukowalność | **Brak deterministycznego ponownego uruchomienia** na zapisanym inputcie (brak endpointu "regeneruj z tych samych danych wejściowych"). | Endpoint diagnostyczny / usługa replayer. |
| S1 | Bezpieczeństwo | **Brak separacji danych diagnostycznych** od danych użytkownika (wszystko inline w JSON planu lub w AdaptivePlanRevisionDB). | Nowa tabela diagnostic trace z własnym scoped access, anonymizacja, TTL. |

---

## 3. Projekt architektury (PROJECT DESIGN)

### 3.1 Zasady projektowe (zgodnie z EVOLVE_PRODUCT_PLAN)

1. **Prawdziwy kod produkcyjny, bez drugiego generatora** — diagnostyka wyłącznie obserwuje (instrumentacja), nie duplikuje logiki.
2. **Zero mutacji decyzji** — trace jest read-only; nie zmienia wyników treningowych ani planów.
3. **Brak istotnego spowolnienia** — instrumentacja lekka, asynchroniczna opcjonalnie, próbkowanie konfigurowalne.
4. **Separacja danych diagnostycznych** — osobne tabele,スコープ użytkownika, brak mezclania z `weekly_plan_json`/`AdaptivePlanRevisionDB` jako głównych źródeł.
5. **Anonimizacja + kontrola dostępu** — dane diagnostyczne podlegają tym samym regułom uwierzytelnienia/własności co reszta aplikacji (`AUTHENTICATED PRINCIPAL → CANONICAL USER → OWNED RESOURCE → ACTION`).
6. **Rejestrowanie niepodjętych decyzji i braku danych** — `insufficient_data`, `considered_but_not_applied`, `missing_input` są obywatelami第一 klasą trace.

### 3.2 Komponenty

#### A) `app/diagnostics/` — nowy pakiet diagnostyczny

```
app/diagnostics/
├── __init__.py
├── trace.py          # dataclasses/typy trace (GenerationTrace, AdaptationTrace, DecisionTrace)
├── capture.py        # helpery do bezpiecznego przechwytywania (nie-rzucające, read-only)
├── storage.py        # zapis/odczyt z bazy (DiagnosticTraceDB)
├── serializer.py     # JSON schema wersjonowana, canonical fingerprint
├── reporter.py       # generowanie raportów JSON / Markdown / HTML
├── anonymizer.py     # anonimizacja danych użytkownika w raportach
├── access.py         # kontrole dostępu (własność, role)
├── retention.py      # TTL / czyszczenie starych trace
└── replayer.py       # deterministyczne odtworzenie przypadku (generator z zapisanych inputów)
```

#### B) Modele bazy danych (nowe tabele)

- `DiagnosticTraceDB` — główny rekord trace (typ: generation/adaptation/decision, user_id, run_id, timestamp, git_sha, planner_variant, input_fingerprint, output_summary, status, status_reason, created_at).
- `DiagnosticTraceEventDB` — zdarzenia wewnątrz trace (per-slot, per-exercise, per-decision) z typem, kodem, danymi wejściowymi/wyjściowymi, przyczyną.
- `DiagnosticTraceInputSnapshotDB` — zamrożona kopia inputów (profile, assessment, progress evidence) dla reprodukowalności.
- `DiagnosticRunDB` — grupa trace pertenecących do jednego uruchomienia testowego / zestawu profili.

Wszystkie z `user_id` (FK do users), indexowane, append-only (miękkie usuwanie przez TTL, nie nadpisywanie).

#### C) Punkty instrumentacji (hook points) — bez zmieniania logiki

Wprowadzić opcjonalny kontekst śledzenia `DiagnosticContext` (thread-local / request-scoped), przekazywany przez argumenty wywołaniowe lub przez znany kontekst żądania. Każdy hook:
- jest read-only,
- nie rzuca wyjątków (łapie błędy wewnątrz, zapisuje `instrumentation_error` zdarzenie),
- może być wyłączony flagą (`DIAGNOSTICS_ENABLED`, `DIAGNOSTICS_SAMPLE_RATE`).

Lista konkretnych hooków (odniesienia do plików:linia):

| Hook | Plik:linia | Co rejestruje |
|------|-----------|---------------|
| H-GEN-START | `plan/routes.py:380` (przed `build_deterministic_plan`) | input snapshot (profile, assessment, progress), git sha, planner variant, timestamp |
| H-GEN-SPLIT | `plan/generator_v2.py:2501` (`_split_key`) | wybrany split_key, num_days, training_level |
| H-GEN-VOLUME | `plan/generator_v2.py:2678` (`_compute_allocated_volumes`) | volume_targets, priority_scores, allocated_by_muscle, ceiling_by_muscle, goal_factor |
| H-GEN-WEEKLY_BUDGET | `plan/generator_v2.py:2762` (`build_weekly_volume_plan`) | weekly_remaining per subgroup, session subgroup_target |
| H-GEN-SLOT | `plan/generator_v2.py:3004` (`_fill_slot` powrót) | slot_idx, pattern, group, candidates_count, chosen_exercise, rejection_reasons (odrzuceni z kodem), rank_position |
| H-GEN-SETS | `plan/generator_v2.py:3055`–`3175` (modyfikacja sets_val) | sets_before, sets_after, reason (ceiling, time_cap, beginner, fatigue, explosiveness) |
| H-GEN-FALLBACK | `plan/generator_v2.py:3023`, `3038` (_bodyweight_fallback, _find_alternative_for_group) | slot, fallback_type, reason |
| H-GEN-DAY-SKIP | `plan/generator_v2.py:3323`–`3334` (pominięcie dnia) | day_name, reason (brak ćwiczeń, <3 ćwiczenia) |
| H-GEN-FATIGUE | `plan/generator_v2.py:2849` (`_cross_day_sport_fatigue_region`) | day_name, fatigued_region, sport_day, intensity |
| H-GEN-CONTRA | `plan/generator_v2.py:2612` (`_extract_contraindications`) | blocked_contraindications list, source health_text |
| H-GEN-END | `plan/generator_v2.py:3823` (return) | output plan summary, volume_budget, schedule_diagnostics, diagnostics list, generated_at |
| H-ADAPT-EVAL | `training/evaluation.py:16` (`evaluate_exercise`) | exercise_key, planned vs actual (sets/reps/weight/RPE), completion_pct, decision, reason_codes |
| H-ADAPT-POLICY | `training/adaptation.py:24` (`adapt_exercise`) | decision, action, current, proposed, reason_codes, algorithm |
| H-ADAPT-WHOLE | `training/routes.py:1850` (`_whole_plan_adaptation_decision`) | decision, reason_codes, volume_adjust, intensity_adjust, frequency_note, stagnant_keys, missed_sessions, high_rpe_pct |
| H-ADAPT-CONSIDERED-NOT-APPLIED | `training/routes.py:2257`–`2278` (budget ceiling / unverified) | considered_decision, reason_not_applied |
| H-ADAPT-ROTATION | `training/routes.py:1707` (`_rotate_stagnant_exercises`) | from_exercise, to_exercise, reason (post-deload stagnation) |
| H-ADAPT-END | `training/routes.py:2280` (`_evolve_adaptation` metadata) | full adaptation trace linked to source sessions |
| H-DECISION | `decision_engine.py:51` (`build_decision`) | inputs summary, decision, priority, action, reason_codes, sufficient_data |

### 3.3 Format danych (JSON schema wersjonowana)

Wersja schematu: `trace-schema-v1`.

**GenerationTrace (skrót):**
```json
{
  "trace_id": "uuid",
  "type": "generation",
  "user_id": "...",
  "run_id": "...",
  "timestamp": "2026-...",
  "git_sha": "abc1234",
  "generator_variant": "v2",
  "planner_version": "deterministic-v2-splits",
  "inputs": { "profile_fingerprint": "...", "assessment_fingerprint": "...", "progress_fingerprint": "..." },
  "input_snapshot": { "profile": {...}, "assessment": {...} },
  "decisions": [
    { "stage": "split_selection", "split_key": "upper_lower_4", "reason": "4 days, intermediate" },
    { "stage": "volume_allocation", "muscle": "chest", "floor": 10, "target": 14, "allocated": 12, "ceiling": 17, "weight": 0.8 },
    { "stage": "slot_selection", "day": "Poniedziałek", "slot_idx": 0, "pattern": "squat", "group": "nogi",
      "candidates": 6, "chosen": "barbell_back_squat", "rank_position": 0,
      "rejections": [{"exercise": "goblet_squat", "reason": "dumbbell_not_available"}],
      "sets": 4, "sets_before": 4, "sets_after": 4, "sets_reason": null },
    { "stage": "day_skip", "day": "Niedziela", "reason": "rest_day" },
    { "stage": "fatigue", "day": "Wtorek", "fatigued_region": "nogi", "source": "sport_previous_day_demanding" },
    { "stage": "contraindication", "tag": "knee", "exercises_blocked": ["barbell_back_squat"], "source": "health_limitations" }
  ],
  "output_summary": { "days": 4, "exercises_total": 24, "volume_notes": [...], "time_notes": [...] },
  "status": "completed",
  "status_reason": null,
  "duration_ms": 145
}
```

**AdaptationTrace (skrót):**
```json
{
  "trace_id": "uuid",
  "type": "adaptation",
  "user_id": "...",
  "run_id": "...",
  "timestamp": "...",
  "algorithm": "deterministic-v2",
  "source_session_ids": ["s1", "s2", "s3"],
  "source_day": "2026-12-05",
  "base_plan_fingerprint": "...",
  "decisions": [
    { "exercise_key": "barbell_bench_press", "planned": {...}, "actual": {...},
      "evaluation": { "decision": "progress", "reason_codes": ["TARGET_COMPLETED"], "completion_pct": 100, "average_rpe": 7.2 },
      "adaptation": { "action": "progress_load", "current": {...}, "proposed": {...}, "reason_codes": [...] },
      "whole_plan": { "decision": "increase_volume", "volume_adjust": 1, "reason_codes": ["CONSISTENT_PROGRESS"] },
      "applied": true, "applied_sets": 4
    },
    { "exercise_key": "...", "considered": "increase_volume", "applied": false, "reason_not_applied": "VOLUME_CEILING_REACHED" }
  ],
  "summary": { "progress": 5, "maintain": 2, "reduce": 0, "insufficient_data": 0 },
  "status": "preview_only",  // lub "applied"
  "revision_id": null
}
```

**DecisionTrace (Today):**
```json
{
  "type": "decision",
  "decision": "reduce_training",
  "priority": "high",
  "action": "...",
  "reason_codes": ["RECOVERY_CONSTRAINT"],
  "inputs": { "recovery": {...}, "training": {...}, "nutrition": {...}, "goals": [...] },
  "mutates_plan": false,
  "algorithm_version": "deterministic-decision-v1"
}
```

### 3.4 Raporty

1. **JSON raport maszynowy** — pełny trace (`GET /app/diagnostics/trace/{trace_id}`), wersjonowany, z `schema_version`.
2. **Markdown / HTML raport czytelny** — `GET /app/diagnostics/report/{trace_id}`?format=md|html:
   - Podsumowanie planu (dni, ćwiczenia, objętość, czas).
   - Decyzje generatora (split, wolumen, wybory ćwiczeń, odrzucenia).
   - Ostrzeżenia (volume_notes, time_notes, dni pominięte, niewypełniony cel dni).
   - Decyzje adaptacji (per ćwiczenie: planowane vs proponowane, reason codes).
   - "Dlaczego nie zmieniono" (considered_but_not_applied).
   - Sekcja "Brak danych" (insufficient_data pola).
3. **Analiza pojedynczego profilu** — wszystkie trace dla jednego użytkownika, historia uruchomień.
4. **Zestawy testowe (test sets)** — grupowanie trace pod `run_id`, porównanie wyników różnych wersji generatora (np. v1 vs v2 na tych samych inputach przez replayer), diff planów.

### 3.5 Reprodukowalność

- Zapis `git_sha` (zmienna env `EVOLVE_GIT_SHA`, odczyt z `.git/HEAD` przy starcie, fallback "unknown").
- Zapis `generator_variant` (`PLAN_GENERATOR`).
- Zamrożony `input_snapshot` (profile + assessment + progress evidence) w `DiagnosticTraceInputSnapshotDB`.
- Endpoint replayer: podanie `trace_id` → ponowne wygenerowanie planu z zapisanych inputów, porównanie wyjścia z oryginałem (diff, czy identyczne).
- Historia uruchomień per użytkownik i globalna (dla zestawów testowych), z możliwością porównania wersji kodu.

### 3.6 Architektura i bezpieczeństwo

- Diagnostyka **nie mutuje** planów, sesji, adaptacji, celów ani celów odżywiania. `mutates_plan: false` w każdym trace.
- Instrumentacja wykonuje się **po** obliczeniach lub jako obserwator; nie zmienia ścieżki krytycznej generowania. Opcjonalne próbkowanie (`DIAGNOSTICS_SAMPLE_RATE`, domyślnie 1.0 dla dev, mniejszy dla prod).
- Dane diagnostyczne w **osobnych tabelach** z `user_id` i RLS/ownership checkiem w endpointach (taki sam wzorzec co reszta aplikacji: `get_current_user` + filtry `user_id`).
- Anonimizacja w raportach: opcjonalne usuwanie/maskowanie `user_id`, `email`, `nickname`, nazw własnych ćwiczeń można zastąpić kluczami (exercise_key) jeśli raport wychodzi poza kontekst właściciela.
- Kontrola dostępu: tylko właściciel trace (lub admin) może odczytać; endpointy walidują ownership.
- Rejestrowanie niepodjętych decyzji: każdy `continue`/odrzucenie/brak danych ma zdarzenie z `status: "not_applied"` lub `"insufficient_data"` i `reason_code`.
- Brak zakładania, że każda decyzja jest wyjaśniona — sekcja `instrumentation_gaps` w raporcie wskazuje, które decyzje nie mają jeszcze pokrycia (zobacz tabelę luk w sekcji 2).

### 3.7 Minimalny zakres pierwszej implementacji (MVP)

1. Pakiet `app/diagnostics/` z typami trace i serializerem (JSON schema v1).
2. Tabele `DiagnosticTraceDB`, `DiagnosticTraceEventDB`, `DiagnosticTraceInputSnapshotDB` + migracja Alembic.
3. Instrumentacja generowania: H-GEN-START, H-GEN-SPLIT, H-GEN-SLOT, H-GEN-SETS, H-GEN-END (najważniejsze punkty decyzyjne w `build_split_plan`).
4. Instrumentacja adaptacji: H-ADAPT-EVAL, H-ADAPT-POLICY, H-ADAPT-WHOLE, H-ADAPT-END (połączenie istniejących estrutur w jeden trace).
5. Zapis `git_sha` i `generated_at` w provenance planu (`_evolve_core`).
6. Endpointy: `POST /app/diagnostics/trace` (zapis trace z kontekstu żądania), `GET /app/diagnostics/trace/{id}` (JSON), `GET /app/diagnostics/report/{id}?format=md|html`.
7. Testy jednostkowe dla typów trace i serializerów; test integracyjny potwierdzający, że generowanie z włączoną diagnostyką daje identyczny plan (brak mutacji).

### 3.8 Dalsze możliwości rozbudowy

- Replayer deterministyczny (odtworzenie przypadku z zapisanego inputu).
- Porównanie wersji generatora (v1 vs v2) na tych samych inputach (diff planów).
- Zestawy testowe (test sets) — grupowanie trace pod `run_id`, regresja decyzyjna.
- Dashboard diagnostyczny w UI (zakładka "Inteligencja treningowa" / "Trace").
- Eksport trace do zewnętrznych systemów analitycznych.
- Alerty na wzorce (np. częste `VOLUME_CEILING_REACHED`, dużo `insufficient_data`).

### 3.9 Ryzyka wydajnościowe i architektoniczne

| Ryzyko | Opis | Łagodzenie |
|--------|------|------------|
| Spowolnienie generowania | Zbieranie kandydatów/odrzuceń na każdym slotie zwiększa alokacje pamięci. | Hooki read-only, opcjonalne próbkowanie, zbieranie tylko gdy `DiagnosticContext` aktywny; limity liczby zdarzeń na trace. |
| Wzrost bazy | Trace per generowanie/adaptacja może przyrosnąć szybko. | TTL (retention), opcjonalne wyłączanie, archiwizacja, indexy na `user_id` + `created_at`. |
| Sprzężenie z generatorem | Hooki wewnątrz `build_split_plan` mogą wpłynąć na maintainability. | Hooki w osobnym module `capture.py`, wywoływane przez wrappery, bez zmiany logiki decyzyjnej; test "plan z diagnostics == plan bez diagnostics". |
| Spójność trace | Częściowy zapis (błąd w połowie trace) może lasciare śmieci. | Transakcyjny zapis całego trace lub brak zapisu; soft-delete; idempotentny `trace_id`. |
| Wyciek danych | Raporty HTML/Markdown mogą zawierać dane użytkownika. | Anonimizator, exclusion list, dostęp tylko dla właściciela, oznaczanie raportów jako "wewnętrzne". |
| Brak wersji kodu | Bez git_sha nie da się odtworzyć 정확히 tej samej wersji generatora. | Wymusić `EVOLVE_GIT_SHA` w CI/build; fallback "unknown" z ostrzeżeniem w raporcie. |

---

## 4. Podsumowanie i kolejne kroki

**Efekt analizy:** Zmapowano rzeczywiste ścieżki generowania (`app/plan/generator_v2.py:build_split_plan`), adaptacji (`app/training/routes.py:_build_adaptive_plan`) oraz decyzyjne Today (`app/decision_engine.py:build_decision`). Zidentyfikowano 14 luk diagnostycznych (G1–G7, A1–A3, R1–R2, S1), w tym brak wersji kodu, brak `generated_at`, brak rejestracji odrzuconych kandydatów ćwiczeń, brak łańcucha per-ćwiczenie w adaptacji i brak historii uruchomień generowania.

**Zaproponowano:** nowy pakiet `app/diagnostics/` z wersjonowanym schematem JSON, osobnymi tabelami trace (z zachowaniem własności użytkownika i TTL), lekkią instrumentacją w punktach decyzyjnych bez mutacji logiki, raportami JSON/Markdown/HTML, replayerem do reprodukowalności i MVP ograniczonym do kluczowych hooków generowania + adaptacji.

**Niezweryfikowane:** czy istnieje zmienna env ze commitem Git w produkcji (do ustalenia przy implementacji), rzeczywisty koszt wydajnościowy zbierania odrzuconych kandydatów (wymaga pomiaru po wdrożeniu MVP).

Nie wprowadzono żadnych zmian w kodzie — ten dokument służy jako projekt do kolejnej fazy implementacji.
