# EVOLVE — aktualny stan repozytorium i przewodnik przekazania

> **Uwaga o aktualności:** szczegółowa analiza techniczna w dalszej części dokumentu została sporządzona dla snapshotu z 10 grudnia 2026. Nie traktuj jej historycznych statusów CI, blockerów ani rekomendowanej kolejności jako bieżących. Najnowszy checkpoint produktowy znajduje się w sekcji „Aktualizacja kierunku produktu — 2026-12-17”, a docelowa wizja w [EVOLVE_PRODUCT_VISION.md](EVOLVE_PRODUCT_VISION.md).

> **Stan analizy:** 10 grudnia 2026  
> **Repozytorium:** [adamzamorski10-alt/EVOLVE-g](https://github.com/adamzamorski10-alt/EVOLVE-g)  
> **Przeanalizowana gałąź:** `main`  
> **Commit bazowy:** `e1288362a92aff896fed7dca0dcb0927b11cfd40`  
> **Zakres:** statyczna analiza kodu, struktury, dokumentacji, historii GitHub i ostatnich wyników CI. Nie wykonywano lokalnego uruchomienia aplikacji ani testów z tego środowiska.

## 1. Najważniejszy wniosek

EVOLVE nie jest już prostym generatorem treningów. Repozytorium zawiera rozbudowany, deterministyczny system obejmujący generowanie planu, wykonanie sesji, zapisywanie wyników, progresję, adaptację planu, recovery, cele, TODAY, ćwiczenia i wybrane funkcje koszykarskie oraz żywieniowe.

**Obecny poziom:** zaawansowany prototyp / rozbudowany MVP z dużą częścią docelowego core loop już zaimplementowaną. Nie ma jednak podstaw, by uznać go za ukończony, zweryfikowany produkt na poziomie bardzo dobrego trenera personalnego. Największe braki dotyczą wiarygodności jakości decyzji treningowych, spójności i utrzymywalności architektury oraz aktualnego stanu testów i walidacji użytkowej.

Najważniejsza decyzja produktowa pozostaje właściwa: rozwijać istniejący system, nie przepisywać go od zera; priorytetem ma być jakość generowania i adaptacji, a nie dodawanie kolejnych warstw infrastruktury.

## 2. Krytyczna różnica między lokalnym repozytorium a GitHubem

Ta analiza dotyczy **publicznej gałęzi GitHub `main`**, a nie lokalnego katalogu na komputerze.

W historii tej współpracy pojawił się commit:

- `d1b1753` — `feat(evolve): complete training intelligence lab phase 0`.

Nie ma go w historii publicznej gałęzi `main` sprawdzonej podczas tej analizy. Nie ma też na tej gałęzi plików `app/diagnostics/`, `app/evaluation/`, migracji `evolve34diagnostic_traces.py` ani dokumentu `docs/EVOLVE_PHASE_0_CLOSURE.md`.

Oznacza to, że **Training Intelligence Lab Phase 0, o którym rozmawialiśmy, nie jest jeszcze częścią przeanalizowanego snapshotu GitHub**. Zgodnie z wcześniejszym raportem commit został wykonany lokalnie, ale nie został wypchnięty. Nie należy więc zakładać, że inne AI pracujące wyłącznie na publicznym repozytorium ma dostęp do diagnostyki, evaluatora v1 i benchmarku siedmiu planów.

Przed uznaniem dokumentacji za kompletną dla wszystkich agentów trzeba zsynchronizować lokalny commit z GitHubem i ponownie sprawdzić bazę dokumentacji. Nie należy wykonywać force-push ani resetować lokalnych zmian.

## 3. Wielkość i struktura projektu

Snapshot `main` zawiera 384 wpisy w drzewie repozytorium, w tym w przybliżeniu:

| Obszar | Liczba / charakter |
|---|---:|
| Pliki Python | 221 |
| Pliki testowe Python | 93 |
| Pliki Markdown | 46 |
| Migracje Alembic | 35 |
| Pliki pod `app/` | 69 |

To duży, rozwijany przez wiele etapów projekt, a nie mała aplikacja jednoplikowa.

### Główne warstwy

- **Backend:** FastAPI + SQLModel/SQLAlchemy, uruchamiany przez `main.py` i moduł `app`.
- **Baza danych:** modele w `app/models.py`, sesje i engine w `app/database.py`, migracje w `alembic/versions/`.
- **Frontend:** główny interfejs jest serwowany z rootowego `index.html`; to bardzo duży plik (ok. 2,6 MB), a nie osobny, nowoczesny frontendowy pakiet budowany z typowego projektu React/Vite.
- **Domena treningowa:** `app/plan/`, `app/training/`, `app/exercises/`, `app/recovery/`, `app/goals/`, `app/decision_engine.py`, `app/today.py`.
- **Pozostałe domeny:** `app/fitness/`, `app/nutrition/`, `app/ai/`, `app/notifications/`, `app/assessment/`, `app/health/`.

### Ważne pliki startowe i integracyjne

| Plik | Rola |
|---|---|
| `main.py` | Produkcyjny entrypoint Uvicorn; importuje `app`. |
| `app/__init__.py` | Konfiguracja FastAPI, middleware, rejestracja routerów, obsługa błędów i serwowanie SPA. |
| `app/models.py` | Kanoniczne modele danych SQLModel. |
| `app/schemas.py` | Kontrakty wejścia/wyjścia i walidacja API. |
| `app/config.py` | Konfiguracja środowiska, bazy, JWT, CORS i integracji. |
| `alembic/versions/` | Historia schematu bazy danych. |
| `index.html` | Główny frontend aplikacji. |

**Uwaga architektoniczna:** `app/__init__.py` rejestruje również `legacy_router`. Ponadto `app/plan/deterministic.py` nadal importuje wybrane katalogi i helpery z `app.legacy_routes`. W repozytorium pozostaje też duży rootowy `fitai_api.py`, będący starszym, równoległym wejściem API. Aktywnym entrypointem wskazanym przez `main.py` i `render.yaml` jest jednak `main:app`. Nie należy mylić obecności legacy kodu z dowodem, że każdy jego endpoint jest aktywnie używany.

## 4. Jak działa generowanie planu

Główny przepływ:

```
Authenticated user
  → profile + latest assessment + completed training evidence
  → POST /app/plan/generate
  → app/plan/routes.py::app_generate_plan
  → app/plan/deterministic.py::build_deterministic_plan
  → app/plan/generator_v2.py::build_split_plan
  → weekly plan + rolling horizon + provenance
  → persist in UserDB.weekly_plan_json
```

### Co już istnieje

1. **Generator v2 jest domyślny.** `build_deterministic_plan()` deleguje do `build_split_plan()`; starszy generator v1 można wybrać flagą `PLAN_GENERATOR=v1`.
2. **Plan jest oparty na danych profilu i oceny.** Przepływ przekazuje m.in. cel, wiek, częstotliwość, sport, priorytety, dostępny sprzęt, ograniczenia, dostępność, lokalizacje, doświadczenie siłowe i dane assessmentu.
3. **Uwzględniane są dane treningowe.** Trasa pobiera historię ukończonych sesji i buduje progress evidence, które trafia do generatora.
4. **Generator v2 ma strukturę tygodniową.** Wykorzystuje wybór splitu, szablony sesji, sloty wzorców ruchowych, selekcję i ranking kandydatów, alokację objętości oraz reguły uzupełniania planu.
5. **Dobór ćwiczeń ma filtry.** Kod obejmuje dopasowanie sprzętu, poziomu, wzorca ruchowego, celu, przeciwwskazań oraz powtarzania ćwiczeń; istnieje też katalog ćwiczeń i moduł opisów.
6. **Preskrypcja trenerska istnieje.** `_build_coaching_prescription()` generuje m.in. `target_rir`, `target_rpe`, przerwy, tempo, regułę progresji i instrukcję `how_to`. To ważne: nie wolno twierdzić, że generator w ogóle nie tworzy RIR/RPE. Trzeba sprawdzić, czy pola są zachowane w API, serializacji i UI oraz czy evaluator oczekuje tych samych nazw.
7. **Plan ma provenance.** `_evolve_core` zapisuje fingerprint profilu, assessmentu i danych progresu. Przy kolejnym żądaniu plan może zostać ponownie użyty, jeżeli wejścia się nie zmieniły i użytkownik nie wymusił regeneracji.
8. **Istnieje rolling horizon.** Plan tygodniowy jest rozszerzany o horyzont datowany z uwzględnieniem historii sesji.

### Główne moduły generatora

- `app/plan/routes.py` — API planowania, readiness, generowanie, zapis, pobieranie i podmiana elementów.
- `app/plan/deterministic.py` — stabilna granica wejścia generatora i starszy fallback v1.
- `app/plan/generator_v2.py` — główna logika generatora v2; duży moduł zawierający selekcję, szablony, objętość, preskrypcję i reguły.
- `app/plan/weekly_planner.py` — tygodniowy budżet objętości i alokacja serii.
- `app/plan/performance_signals.py` — sygnały sportowe i priorytetyzacja zadań sportowych.
- `app/plan/progression_engine.py` — zakresy powtórzeń, szacowanie ciężaru początkowego i decyzje progresji.
- `app/exercises/data.py`, `app/exercises/loader.py`, `app/exercise_descriptions.py` — katalog i metadane ćwiczeń.

### Ograniczenia, których nie należy maskować

- Duża część logiki generowania znajduje się w jednym pliku `generator_v2.py` (ok. 175 KB). Zmiana reguły może wpływać na kilka etapów planowania.
- Granica między nowym plannerem a legacy nie jest całkowicie czysta: `deterministic.py` nadal korzysta z danych/helperów `legacy_routes.py`.
- Obecność pól w profilu nie dowodzi, że każde z nich rzeczywiście zmienia plan. Nadal trzeba stosować zasadę: **STORED → READ → USED → CHANGES BEHAVIOR → TESTED**.
- Statyczny przegląd kodu nie dowodzi, że wygenerowane plany są dobre w realnym użyciu. Potrzebne są przykładowe plany, ocena trenerska i obserwacja rzeczywistych sesji.

## 5. Jak działa wykonanie, progresja i adaptacja

### 5.1 Ulepszenia jakości treningowej (Training Quality 2.0)

Następujące zmiany zostały wprowadzone w celu poprawy rzeczywistej jakości generowanych planów siłowych:

**Intensywność dostosowana do regeneracji** (`app/plan/generator_v2.py:1033`):
- `_build_coaching_prescription` przyjmuje parametr `recovery_score` (0-10) i modyfikuje docelowy RIR/RPE:
  - recovery <= 3: RIR 3 dla złożonych (submaksymalny), RPE 7.0-7.5
  - recovery 4-5: RIR 2-3 dla złożonych, RPE 7.5-8.0
  - recovery >= 6: standardowe wartości zależne od celu i poziomu
- Początkujący i niepełnoletni zachowują konservatywne wartości niezależnie od regeneracji.
- Adaptacja całego planu (`app/training/routes.py`) podnosi target_rir dla ćwiczeń złożonych gdy `intensity_adjust < 0` (deload/reduce_volume/niska regeneracja).

**Priorytetowe zarządzanie objętością** (`app/plan/generator_v2.py`):
- Po obliczeniu `allocated_by_muscle` i `_ceiling_by_group` następuje rebalans:
  - Grupy niskopriorytetowe (score < 5): sufit grupowy obniżony do ~1.5x podłogi, indywidualne przydziały obniżone do podłogi + 2 serie.
  - Grupy wysokopriorytetowe (score >= 7): zachowują pełny sufit i obliczony przydział.
- Zapobiega sytuacji, w której niskopriorytetowe partie (np. nogi z 4 podgrupami) otrzymują więcej serii niż priorytetowe (np. klatka).

**Ciężary początkowe i czytelna progresja** (`app/plan/generator_v2.py`):
- Każde ćwiczenie z zewnętrznym obciążeniem otrzymuje pole `weight_kg` wyliczone przez `estimate_starting_weight` z `app/plan/progression_engine.py`.
- Dodano pola `weight_basis` ("estimated"/"bodyweight"/"unknown") oraz `weight_instruction` z praktyczną metodą doboru obciążenia.
- Zasada progresji (`progression_rule`) zawiera konkretny krok wagowy (np. +2.5 kg), wskazówkę powrotu do dolnej granicy zakresu oraz instrukcję co robić przy niewykonaniu wszystkich serii.


Główny przepływ:

```
effective plan
  → start session (immutable planned snapshot)
  → log completed sets
  → complete session
  → canonical history/results
  → evaluate performance
  → update exercise progression
  → build adaptive plan proposal
  → preview / apply adaptive revision
  → resolve next effective plan
```

### Wykonanie i historia

`app/training/routes.py` obsługuje m.in.:
- wybór aktualnego planu efektywnego;
- start i wznowienie sesji;
- snapshot planu na moment rozpoczęcia;
- zapisywanie serii z ciężarem, powtórzeniami i RPE;
- zakończenie sesji i utworzenie kanonicznych wyników ćwiczeń;
- historię, rekordy, trendy i progres ćwiczeń.

Modele kluczowe:
- `TrainingSessionDB` — sesja i snapshot planu;
- `TrainingSetResultDB` — wyniki poszczególnych serii;
- `ExerciseResultDB` — kanoniczny wynik ćwiczenia z sesji;
- `ExerciseProgressionDB` — stan kalibracji/progresji ćwiczenia;
- `AdaptivePlanRevisionDB` — wersje adaptowanego planu.

Dane sesji i serii są filtrowane po użytkowniku. Kod i testy zawierają zabezpieczenia dotyczące własności danych, wznowień oraz współbieżności.

### Progresja ćwiczeń

- `app/plan/progression_engine.py` zawiera podwójną progresję, progi wysiłku, obsługę stagnacji, ograniczenia sprzętu i kroki obciążenia.
- `app/training/evaluation.py` ocenia wykonanie ćwiczeń i sesji na podstawie ukończonych serii, powtórzeń i RPE.
- `app/training/adaptation.py` udostępnia ograniczoną, deterministyczną propozycję zmiany pojedynczego ćwiczenia.
- Po zakończeniu sesji `app/training/routes.py` aktualizuje rekordy progresji.

### Adaptacja całego planu

W `app/training/routes.py` znajduje się również większa logika whole-plan adaptation. Na podstawie ostatnich ukończonych sesji analizuje m.in.:
- stagnację ćwiczeń;
- opuszczane sesje;
- powtarzające się wysokie RPE;
- potrzebę deloadu/zmiany objętości;
- możliwość rotacji ćwiczeń;
- sygnały progresji i utrzymania.

Propozycja może być podglądana i następnie zastosowana jako wersjonowana rewizja. `_effective_plan()` wybiera adaptację, jeśli jej fingerprint bazowego planu nadal pasuje; w przeciwnym razie wraca do planu bazowego.

**Ważna uwaga:** logika adaptacji, endpointy i część decyzji są skupione w bardzo dużym `app/training/routes.py` (ok. 157 KB). W repozytorium występuje kilka warstw oceny/progresji/adaptacji. Przed zmianami należy ustalić, która z nich jest kanoniczna dla konkretnego przepływu. Nie wolno zakładać, że sama obecność osobnego modułu oznacza, że wszystkie ścieżki z niego korzystają.

## 6. Recovery, Decision Engine, TODAY i cele

### Recovery
`app/recovery/routes.py` wylicza readiness z dostępnych sygnałów check-in. Przy niewystarczającej liczbie danych zwraca `insufficient_data`; w przeciwnym razie rozróżnia stany gotowości i ograniczenia objętości. Wykrywa również utrzymujące się niskie wyniki. Recovery jest nakładane na plan efektywny jako ograniczenie przejściowe, a nie jako cicha zmiana zapisanej bazowej rewizji.

### Decision Engine
- `app/decision_service.py` pobiera i materializuje dane celów, treningu, recovery i nutrition.
- `app/decision_engine.py` jest czystą, deterministyczną warstwą decyzyjną bez I/O i bez mutowania planu.
- Priorytet mają braki krytycznych danych, recovery i aktywne ograniczenia; dopiero potem decyzje o progresji/utrzymaniu.
- `app/today.py` mapuje wynik silnika na semantykę prezentacji TODAY; sam nie powinien wymyślać nowej decyzji treningowej.

### Cele i postępy
`app/goals/service.py` oraz `app/goals/training_state.py` obsługują cele, metryki, baseline/target/current, trend i stan realizacji. Moduły progress/history dostarczają dane na podstawie ukończonych sesji.

### Koszykówka i sport
Istnieją m.in. profile sportowe, harmonogram treningów sportowych, katalog drilli, zapisy prób sportowych i wyniki sesji drilli. Wspierające moduły znajdują się w `app/fitness/`, `app/plan/performance_signals.py` i trasach sportowych. Zakres i jakość sportowej adaptacji należy oceniać oddzielnie od generatora siłowego.

### Nutrition i AI
W repozytorium istnieją strukturalne wpisy żywieniowe, agregacje/adherence/response oraz ograniczona ścieżka adaptacji. Są również trasy AI i integracje modelowe. Nie należy jednak pozwalać, by rozwój kuchni AI, Discorda, płatności czy innych dodatków wyprzedzał poprawę głównego loopu treningowego.

## 7. Dane, bezpieczeństwo i infrastruktura

- Uwierzytelnianie i autoryzacja opierają się na JWT oraz zależnościach użytkownika.
- W produkcji konfiguracja wymaga jawnego `DATABASE_URL`, `JWT_SECRET_KEY`, `CRON_SECRET` i poprawnego `CORS_ORIGINS`; konfiguracja fail-closed blokuje m.in. brak wymaganych sekretów i SQLite jako bazę produkcyjną.
- `render.yaml` wskazuje `main:app`, migracje Alembic w build command i `DATABASE_URL` jako zmienną ustawianą poza repozytorium. Sam plik nie ujawnia rzeczywistej wartości ani aktualnego backendu wdrożenia.
- Migracje mają 35 plików w `alembic/versions/`; należy zachować jedną głowę migracji i zgodność metadata modeli z migracjami.
- Testy obejmują planowanie, trening, adaptację, cele, recovery, izolację użytkowników, migracje i E2E.

## 8. Stan CI i zweryfikowane blokery

Ostatni sprawdzony workflow na publicznym `main`:

- Commit: `e1288362a92aff896fed7dca0dcb0927b11cfd40`
- GitHub Actions run: [#845](https://github.com/adamzamorski10-alt/EVOLVE-g/actions/runs/47700779254)
- Wynik ogólny: **FAILURE**.

### Bieżąca regresja

- **437 passed**
- **33 failed**
- **5 skipped**
- **13 errors**

Wśród błędów znajdują się m.in.:
- rozbieżności kontraktu planowania (availability, wymaganie assessmentu, sportowe okna czasowe, niska regeneracja i diagnostyka konfliktów);
- rozbieżności w podglądzie/aplikowaniu adaptacji;
- niespójności testów UI i kontraktu danych;
- błędy testów przeglądarkowych Playwright: Sync API jest uruchamiane wewnątrz pętli asyncio.

To nie jest wynik, który można opisać jako „legacy-only informational failure”. Główna regresja jest czerwona i wymaga naprawy przed uznaniem bieżącej gałęzi za stabilną.

### Migracje / zgodność metadata

W dwóch jobach migracyjnych `alembic upgrade head` oraz `alembic current --check-heads` przechodzą, ale `alembic check` wykrywa różnicę nullable dla `users.gender`:

`modify_nullable: users.gender — model dopuszcza NULL, a migracyjny schemat nie odpowiada metadata`.

W efekcie dalsze asercje w tych jobach są pomijane. To potwierdzony problem zgodności modelu z migracją, a nie tylko ostrzeżenie.

**Wniosek:** pierwszym zadaniem technicznym przed szerokimi zmianami funkcjonalnymi powinno być przywrócenie wiarygodnego zielonego CI i zgodności migracji. Nie oznacza to rozpoczęcia dużego refaktoru — najpierw należy rozdzielić i naprawić konkretne regresje.

## 9. Status ważnych etapów i dokumentacji

### Stage 20 — Core Loop Integration
PR [#50](https://github.com/adamzamorski10-alt/EVOLVE-g/pull/50) ma status **merged**. Gałąź `stage-20-core-loop-integration-audit` jest przodkiem obecnego `main`. Dlatego stwierdzenia w starszych częściach `docs/STAGE_20_CORE_LOOP_INTEGRATION_AUDIT.md`, że Stage 20 pozostaje niezmiennie odizolowany i nie został scalony, są historyczne i nie opisują już stanu main.

Nie oznacza to, że wszystkie zewnętrzne bramki zostały zaliczone. `docs/EXTERNAL_VERIFICATION.md` nadal oznacza EV-022 jako PENDING — chodzi o realne sprawdzenie przeglądarkowe, m.in. współbieżnych startów, zapisu serii podczas kończenia sesji, wznowienia i izolacji kont. CI nie zastępuje testu w prawdziwej przeglądarce.

### Dokumenty, które były nieaktualne
- Rootowy `README.md` opisywał dawną architekturę FitAI/Discord/JSON i zawierał nieaktualne instrukcje uruchomienia.
- `EVOLVE_TODO.md` wskazywał ostatni audyt z 28 października.
- `EVOLVE_PRODUCT_PLAN.md` zawierał wiele historycznych checkpointów z października bez jednego aktualnego podsumowania.
- `docs/STAGE_20_CORE_LOOP_INTEGRATION_AUDIT.md` nie odzwierciedlał późniejszego merge PR #50.
- `docs/STRENGTH_TRAINING_SYSTEM_DIRECTION.md` jest dokumentem wymagań i kierunku, a nie aktualnym rejestrem implementacji.

## 10. Najważniejsze mocne strony

1. Istnieje produkcyjny, deterministyczny przepływ generowania planu v2.
2. Planowanie korzysta z profilu, assessmentu i historii treningowej oraz zapisuje provenance.
3. Istnieje realny przepływ wykonania treningu z snapshotem, seriami i historią.
4. Są osobne warstwy oceny wykonania, progresji i adaptacji, a także adaptacja całego planu.
5. Recovery, Decision Engine i TODAY mają określone granice i semantykę.
6. Katalog ćwiczeń, metadane, filtry sprzętu i testy są już znaczącym zasobem.
7. Dane użytkownika są modelowane i filtrowane w wielu krytycznych przepływach; istnieje szeroka baza testów regresyjnych.

## 11. Najważniejsze problemy i ryzyka — kolejność

| Priorytet | Problem | Dlaczego ma znaczenie |
|---|---|---|
| P0 | Czerwony CI na aktualnym `main` | Nie mamy wiarygodnej bazy do oceny kolejnych zmian; część błędów dotyczy kluczowego planowania i adaptacji. |
| P0 | Rozjazd metadata Alembic dla `users.gender` | Schemat i modele nie są w pełni zsynchronizowane; blokuje integrity gate. |
| P1 | Zbyt duże, wielozadaniowe moduły | Generator, trening routes i app bootstrap są trudne do zmiany bez ryzyka regresji. |
| P1 | Legacy coupling | Nowy planner korzysta z helperów legacy; legacy router jest nadal rejestrowany. |
| P1 | Brak aktualnej, zsynchronizowanej dokumentacji i artefaktów Phase 0 na GitHub | Inne AI może pracować na niepełnym obrazie systemu. |
| P1 | Brak zakończonego EV-022 browser verification | CI nie dowodzi poprawności rzeczywistego flow w UI i dwóch kartach. |
| P2 | Brak dowodu jakości trenerskiej w długim horyzoncie | Testy reguł i benchmarki syntetyczne nie zastępują realnej oceny planów i odpowiedzi użytkownika. |

## 12. Co może wykorzystać kolejne AI — mapa wejścia

Zanim agent zmieni kod, powinien zacząć od tych plików:

| Zadanie | Zacznij od |
|---|---|
| Generowanie planu | `app/plan/routes.py`, `app/plan/deterministic.py`, `app/plan/generator_v2.py` |
| Split, objętość i alokacja tygodnia | `app/plan/generator_v2.py`, `app/plan/weekly_planner.py` |
| Katalog i dobór ćwiczeń | `app/exercises/data.py`, `app/exercises/loader.py`, `app/plan/equipment_validator.py` |
| Ciężar początkowy i progresja | `app/plan/progression_engine.py`, `app/training/routes.py` |
| Rejestracja treningu | `app/training/routes.py`, `app/models.py`, `app/schemas.py` |
| Ocena wykonania | `app/training/evaluation.py` |
| Adaptacja ćwiczenia i planu | `app/training/adaptation.py`, `app/training/routes.py` |
| Historia i progres | `app/training/history.py`, `app/training/progress.py`, `app/training/progress_routes.py` |
| Recovery | `app/recovery/routes.py` |
| Decision Engine / TODAY | `app/decision_service.py`, `app/decision_engine.py`, `app/today.py`, routery TODAY |
| Cele | `app/goals/service.py`, `app/goals/training_state.py`, `app/goals/routes.py` |
| Profil / kontrakty API | `app/models.py`, `app/schemas.py`, `app/fitness/routes.py` |
| Baza / migracje | `app/database.py`, `app/config.py`, `alembic/versions/` |
| Integracja API i frontend | `app/__init__.py`, `index.html`, `app/*/routes.py` |
| Testy generatora | `tests/test_generator_v2_splits.py`, `tests/test_goal_aware_selection.py`, `tests/test_weekly_planner.py` |
| Testy progresji/adaptacji | `tests/test_progression_engine.py`, `tests/test_training_whole_plan_adaptation.py`, `test_training_adaptation.py`, `test_training_next_effective_plan.py` |

### Zasady pracy dla agentów

1. Przeczytaj `docs/README.md`, ten raport i właściwy dokument domenowy przed zmianą.
2. Nie traktuj historycznego audytu jako prawdy o aktualnym stanie — najpierw potwierdź kod na bieżącym `main`.
3. Nie przepisuj generatora ani dużych modułów tylko dla estetyki.
4. Zmieniaj jedną istotną rzecz naraz i dodawaj test regresyjny na zachowanie.
5. Weryfikuj pełny przepływ: **STORED → READ → USED → CHANGES BEHAVIOR → TESTED**.
6. Rozróżniaj: potwierdzony błąd, ryzyko, ograniczenie, hipotezę i brak danych.
7. Nie zmieniaj migracji, schematu ani legacy przepływów bez konkretnej potrzeby i planu regresji.
8. Nie twierdź, że funkcja działa produkcyjnie tylko dlatego, że istnieje endpoint lub model.
9. Bezpieczeństwo i ograniczenia użytkownika mają pierwszeństwo przed optymalizacją wyniku.
10. AI Coach/AI Manager pozostaje warstwą późniejszą; rdzeń ma działać deterministycznie i być wyjaśnialny.

## 13. Rekomendowana kolejność dalszych prac

1. **Zsynchronizować lokalny commit Phase 0 z publicznym repozytorium** i potwierdzić, że raport, evaluator, diagnostyka oraz benchmark rzeczywiście znajdują się na wspólnej gałęzi.
2. **Naprawić aktualne bramki CI i Alembic metadata** na dokładnym headzie. Najpierw grupować błędy według przyczyny, a nie naprawiać 33 testów pojedynczo bez diagnozy.
3. **Zamknąć EV-022** w kontrolowanym środowisku przeglądarkowym i potwierdzić rzeczywisty backend wdrożenia bez ujawniania sekretów.
4. **Wrócić do jakości generatora i adaptacji.** Wykorzystać istniejące narzędzia diagnostyczne po ich synchronizacji; oceniać decyzje trenerskie, a nie tylko score.
5. Naprawiać największe potwierdzone problemy po kolei: najpierw jakość preskrypcji i doboru ćwiczeń, następnie wpływ regeneracji/sportu na obciążenie oraz spójność długoterminowej adaptacji — kolejność może się zmienić, jeśli analiza rzeczywistych planów pokaże inny priorytet.

**Nie rekomenduję teraz:** nowej platformy benchmarkowej, kolejnego evaluatora, przepisywania frontendu, generalnego refaktoru ani integracji AI Manager. Najpierw trzeba ustabilizować istniejący rdzeń i poprawiać jego realne decyzje treningowe.

---

## 14. Granice tej analizy

To raport statyczny dla publicznego snapshotu GitHub. Nie potwierdza:
- aktualnej zawartości lokalnego working tree;
- rzeczywistej konfiguracji sekretów i bazy w Render;
- aktualnego stanu danych użytkowników w produkcji;
- poprawności wszystkich widoków w prawdziwej przeglądarce;
- jakości każdego możliwego wygenerowanego planu;
- zawartości lokalnego, niewypchniętego commita `d1b1753`.

Przed wdrożeniem istotnych zmian trzeba ponownie sprawdzić aktualny SHA `main` i lokalny stan projektu.


---

## Aktualizacja kierunku produktu — 2026-12-17

> **Ta sekcja zastępuje wcześniejsze checkpointy dotyczące bieżącego etapu i kolejności prac.** Szczegółowa wizja UX i zakresu produktu znajduje się w [EVOLVE_PRODUCT_VISION.md](EVOLVE_PRODUCT_VISION.md). Poniższe wcześniejsze sekcje techniczne opisują analizę historycznego snapshotu z 10 grudnia i nie powinny być traktowane jako aktualny stan CI ani aktualny priorytet.

### Aktualny punkt odniesienia
- Repozytorium: `adamzamorski10-alt/EVOLVE-g`
- Gałąź: `main`
- Najnowszy commit zwrócony przez GitHub podczas aktualizacji dokumentacji: `be341b5a8c266a0ed833cc6edb2fcd3cc5966f80`.
- Poprzedni raport o CI i migracji dotyczył starszego snapshotu `e1288362...`; nie jest potwierdzeniem stanu CI na `be341b5`.
- Według raportu wykonawczego Kilo Code dostarczonego 17 grudnia: Training Quality 2.0 zamknięto po naprawie profilu z ograniczonym sprzętem i limitu 40 minut; 6/6 profili przeszło walidację, wybrane testy zakończyły się wynikiem 463 passed, dodatkowy test cache/E2E 1 passed, a benchmark sześciu profili osiągnął 97–100/100. Są to wyniki raportowane przez Kilo Code, nie testy uruchomione ponownie podczas edycji tej dokumentacji.
- Statusy CI dla nowego commita nie zostały potwierdzone w tej aktualizacji.

### Aktualny etap produktu
**Training Quality 2.0 — ZAKOŃCZONY.**

Następny etap: **Training Experience & Management**. Skupić się na jednym spójnym przepływie:
`PLAN → WYBÓR SESJI → START → LOGOWANIE → COMPLETE → HISTORIA → PODSUMOWANIE`.

Repozytorium już zawiera mechanizmy sesji, zapisu serii, historii, progresji i adaptacji. Przed implementacją trzeba sprawdzić ich rzeczywisty stan i UI. Nie budować tych funkcji od zera ani nie tworzyć równoległych modeli bez wykazanego powodu.

### Zatwierdzony kierunek UX
- Desktop: boczna nawigacja; telefon: dolna nawigacja dla głównych sekcji.
- Główne sekcje: Dziś, Plan, Trening, Sport (na razie tylko koszykówka), Postępy, Biblioteka, Odżywianie, Regeneracja, Profil.
- Dziś zawiera szybki check-in, ale trwałe dane i analizę check-inów należy zweryfikować w Recovery.
- Plan zarządza całym tygodniowym harmonogramem; EVOLVE proponuje, użytkownik swobodnie edytuje.
- Trening ma wspólny szkielet sesji i osobne loggery dla siły oraz koszykówki.
- Sport: najpierw rzuty, kozłowanie, wykończenie i atletyka; pozycja koszykarska wpływa na priorytety, ale nie jest sztywnym ograniczeniem.
- Aktywności koszykarskie wykonane poza planem również można rejestrować.
- Import planu z pomocą zewnętrznego AI, ocena planu i media instruktażowe są pomysłami na później.
- Odżywianie i Regeneracja pozostają oddzielnymi modułami i nie są najbliższym priorytetem.

### Zasady adaptacji obciążenia
Rozróżniać plan, wykonanie, subiektywne zmęczenie, check-in i trend. Pojedynczy trening ani pojedynczy słaby check-in nie powinny automatycznie obniżać trudności każdej kolejnej sesji. Brak danych nie oznacza dobrej gotowości. Adaptacje mają być ograniczone, uzasadnione i uwzględniać typ kolejnej aktywności.

### Reguła aktualizacji dokumentacji
Po każdym zamkniętym większym etapie zaktualizować ten checkpoint, Product Plan i dokumentację domenową, jeśli zmieniły się fakty. Nie kopiować historycznych statusów jako bieżących. Nowy agent ma sprawdzić SHA, lokalne zmiany, testy i rzeczywisty kod przed wyciąganiem wniosków.

### Implementacja modułu Plan — checkpoint 2026-12-17

- Repozytorium zsynchronizowano fast-forwardem do `d2d32ff46074dfc833c18f5450aadf55352b0154`; working tree był czysty przed zmianami.
- Kreator EVOLVE Smart jest ograniczany do tworzenia planów siłowych: ukryto tryb tworzenia custom, sekcję sportową i wybór sportu dla dnia. Backendowe pola, istniejące profile sportowe, legacy edytor i funkcje biblioteki pozostały zachowane.
- Zachowano mapę ciała, priorytety 1–10, ustawianie dni/czasu/lokalizacji i sprzętu per dzień. Dodano wyjaśnienie względnego znaczenia priorytetu mięśniowego.
- `POST /app/plan/generate` obsługuje `preview: true` i przyjmuje typed settings overrides. EVOLVE Smart używa izolowanej kopii profilu dla podglądu bez zapisu profilu, dostępności ani `weekly_plan_json`. Jawna aktywacja zapisuje zatwierdzone ustawienia oraz plan w jednej transakcji; regresja pokrywa izolację i aktywację.
- Potwierdzony backendowy błąd walidacji sprzętu per dzień został poprawiony w commit `36235b0`; testy sprzętu są częścią weryfikacji bieżącego etapu.
- Ograniczenie do dalszej pracy: przeglądarka nie była dostępna w środowisku testowym, więc nie potwierdzono wizualnie kreatora ani całego interaktywnego przepływu. Jakość planu dla wielu rzeczywistych profili i start sesji po aktywacji wymagają jeszcze praktycznej walidacji.
- Etap 2 rozpoczęty: zapis edytora czeka teraz na odpowiedź API; przy błędzie zachowuje lokalny szkic i nie pokazuje fałszywego sukcesu. `PUT /app/plan/current` waliduje ćwiczenia w kontekście dnia oraz sprzętu zapisanych lokalizacji, odrzucając sprzęt spoza konfiguracji konta.
- Weryfikacja zmian Etapu 2: celowany zestaw 65 testów przeszedł (`tests/test_equipment_integration.py`, `tests/test_plan_builder_ui.py`, `tests/test_smart_plan_input_integrity.py`, `tests/test_equipment_validator.py`, `tests/test_plan_regression.py`, `test_training_e2e_flow.py`, `tests/test_training_focus_priority.py`). Nie uruchomiono pełnego CI; przeglądarka pozostaje niedostępna.
- Brakujące elementy edytora: wybór trafnych zamienników, edycja parametrów ćwiczeń, dodawanie/usuwanie/zmiana kolejności oraz wybór dostosowania bieżącego planu albo przebudowy. Następny priorytet to audyt i wdrożenie tej ścieżki bez zmiany snapshotów rozpoczętych sesji.

### Kontynuacja modułu Plan — 2026-12-17 (working tree lokalny)

- **Stan Git:** bazą implementacji był `main` = `origin/main` = `c8a654cde2ade2bf30c9b18cb16cb6acc79b4391`; working tree był czysty przed rozpoczęciem tej zmiany. Aktualne zmiany pozostają lokalne i niezacommitowane.
- Suwak priorytetu Smart aktualizuje teraz tylko lokalną liczbę, etykietę/opis, mapę mięśni i pojedynczy badge. Pełne generowanie jest zatwierdzane po puszczeniu kontrolki; zmiana `input` nie wywołuje żądań ani renderu całego podglądu.
- Akcja „Edytuj” otwiera niezależny edytor aktywnego tygodnia, pobranego z `/app/plan/current`, zamiast przekierowywać do starego kreatora Custom. Dostępne są szkice per dzień, parametry (serie, zakres powtórzeń, ciężar startowy, odpoczynek), alternatywy z Atlasu dobrane po wzorcu, mięśniach docelowych, poziomie, przeciwwskazaniach i sprzęcie dnia, a także dodawanie, usuwanie i zmiana kolejności. Podgląd pokazuje szacowany czas i zmianę objętości.
- Endpoint katalogu Atlasu filtruje po sprzęcie dnia i poziomie. Zapis edytora scala zmienione dni z kanonicznym planem, zachowując pozostałe metadane; wymaga zapisu kopii poprzedniego stanu w istniejącym lokalnym rejestrze historii, czeka na API i pozostawia szkic przy błędzie.
- Regresja E2E sprawdza, że edycja aktywnego planu po rozpoczęciu sesji nie zmienia `planned_snapshot_json`. Historia zakończonych treningów jest poza tym zapisem planu i nie jest modyfikowana.
- Dodano zakres generowania `strength`, który ignoruje sportowe dni profilu wyłącznie w tym żądaniu; sport w profilu pozostaje zapisany. Eksport pokazuje własną nazwę planu i wersję generatora w osobnych polach.
- Analiza eksportu: pliku eksportu nie znaleziono w workspace, więc nie odtwarzano dokładnych wyliczeń. Z kodu wynika, że 3 sesje trafiają do Full Body 3; sloty sesji i budżet czasu ograniczają bezpośrednią alokację i generator raportuje te braki. Selektor bierze pierwsze wymagane dostępne dni, więc wskazanie czwartku i piątku w dostępności może prowadzić do sesji dzień po dniu; bez danych źródłowych nie zmieniano harmonogramu ani nie podbijano objętości. Wiek i poziom nadal przechodzą przez istniejące filtry i preskrypcję; nie wprowadzono wzrostu intensywności.
- Export zawiera SHA `36235b00af...`, commit `c8a654c...` jest późniejszy o około 45 minut. SHA eksportu identyfikuje źródło zapisane w eksporcie, nie wdrożenie. Publiczne endpointy Netlify/Render odpowiedziały, ale serwują stronę bez lokalnych markerów zmian; nie ujawniają wiarygodnego SHA buildu. Wdrożenie tych zmian nie jest potwierdzone.
- Testy celowane: `.venv\\Scripts\\python.exe -m pytest tests/test_smart_plan_input_integrity.py tests/test_equipment_integration.py tests/test_plan_export_txt.py tests/test_plan_builder_ui.py tests/test_plan_regression.py test_training_e2e_flow.py` — **45 passed**. `git diff --check` bez błędów. Pełnego CI nie uruchomiono. Ręczna weryfikacja w przeglądarce była niedostępna (host przeglądarki nieosiągalny).
- **Następny priorytet:** ustawienia edytora z podglądem „Dostosuj obecny plan” i „Wygeneruj nowy plan”, z jawnym zatwierdzeniem i bez zmiany snapshotów sesji; następnie rzeczywisty przeglądarkowy smoke test.

### Weryfikacja zgłoszenia o starym edytorze — 2026-12-19

- W commit `c8a654c` przycisk `#editPlanBtn` wskazywał `openEditPlanModal()`, ale definicji tej funkcji brakowało. Równocześnie `openPlanBuilderModal('edit')` uruchamiał `setPlanBuilderMode('custom')`. Niezależny edytor i poprawiona obsługa kliknięcia były wtedy tylko w lokalnym, niezacommitowanym diffie z poprzedniego zadania. Uruchomienie commita lub wdrożenia opartego na nim nie zawierało tych zmian; dlatego lokalny diff nie gwarantował widoku nowego edytora.
- Working tree zawiera pełną definicję `openEditPlanModal()`, która pobiera `/app/plan/current` i otwiera `editPlanModal`. Dodatkowo `openPlanBuilderModal('edit')` ma teraz wczesne przekierowanie do tej funkcji; usuwa to pozostającą drogę do starego konfiguratora. Kreator „Stwórz plan” nadal uruchamia EVOLVE Smart.
- Weryfikacja: `.venv\Scripts\python.exe -m pytest tests/test_plan_builder_ui.py tests/test_equipment_integration.py tests/test_plan_export_txt.py tests/test_smart_plan_input_integrity.py tests/test_plan_regression.py test_training_e2e_flow.py` — **45 passed, 672 warnings**; `git diff --check` bez błędów. To nie jest pełne CI.
- Próba wykrycia UI: `cua.getState()` zwróciło brak przeglądarek i błąd niedostępnego hosta automatyzacji. Nie przeprowadzono ręcznego przepływu ani nie potwierdzono aktualnie działającego wdrożenia.
- Zgodnie z instrukcją użytkownika zmiany pozostają lokalne; nie wykonano commit ani push.


### Trwały zapis edycji aktywnego planu — 2026-12-19

- **Potwierdzony problem w przepływie klienta:** `epPersistCanonicalPlan()` zwracało sukces bez wykonania requestu, gdy brakowało tokena lub `API_BASE`; odpowiedź `PUT` była zwracana, ale ignorowana; brak pasującego dnia w planie powodował ciche pominięcie aktualizacji; edytor wysyłał wszystkie dni z lokalnego draftu, co mogło nadpisać zmiany równoległe. Przy błędzie kod wcześniej zapisywał draft lokalnie i pokazywał ogólny komunikat, przez co UI nie odzwierciedlał kanonicznego planu.
- Zapis wymaga teraz aktywnego tokena i API, pobiera świeży `/app/plan/current`, waliduje obecność dokładnego dnia i zapisuje wyłącznie ten dzień. Następnie wymaga poprawnej odpowiedzi `PUT`, ponownie pobiera `/app/plan/current` i porównuje kolejność, identyfikatory ćwiczeń, serie, powtórzenia, ciężar i przerwy z draftem. Brak lub rozjazd danych zgłasza błąd; draft pozostaje otwarty do ponowienia.
- Profil i widok Mój Plan aktualizują się z odpowiedzi odczytanej po zapisie; lokalna synchronizacja opóźniona jest wyciszona, aby nie wysłać drugiego zapisu. Brak odpowiedzi backendu ma limit 20 sekund. Zamiana zachowuje serię/powtórzenia/przerwę, ale ustawia ciężar nowego ćwiczenia na 0, jeśli Atlas nie podał wartości dla tego ćwiczenia.
- Zachowano istniejącą kopię poprzedniego planu w `fitai_plan_history_{userId}`; kod startu sesji nadal zapisuje `planned_snapshot_json`. Test E2E potwierdza brak zmian snapshotu po edycji. Nie dodano nowej tabeli wersji.
- Modal ma szerokość `max-w-6xl`, wysokość do 840 px, osobne przewijane sekcje i mobilny układ pionowy z niezasłaniającą stopką.
- Nowy test integracyjny wykonuje zamianę ćwiczenia piątkowego, sprawdza odpowiedź `PUT`, ponowne `GET` i niezmieniony poniedziałek. Testy: `.venv\Scripts\python.exe -m pytest tests/test_plan_builder_ui.py tests/test_equipment_integration.py test_training_e2e_flow.py` — **27 passed, 296 warnings**; 17 skryptów inline przechodzi `node --check`; `git diff --check` bez błędów.
- Nie wykonano testu ręcznego w przeglądarce ani pełnego CI. Testy API używają lokalnej testowej bazy; nie modyfikowano produkcyjnych danych.

### Naprawa fałszywego equipment_incompatible przy edycji — 2026-12-19

- **Stan Git przed pracą:** `main` = `origin/main` = `934537b48c7b1ec058b127dee28a6617d45ab32e`; working tree był czysty. Brak lokalnego procesu aplikacji; dostępny Postgres `5432` to baza developerska/testowa. Nie odczytywano profilu ani bazy produkcyjnej.
- **Przyczyna potwierdzona w implementacji:** profil lokalizacji trzyma katalogowe ID `pull-up-bar` i `resistance-band`; generator `_equipment_aliases()` mapuje je na `pullup_bar` i `bands`, które są zapisywane w `_planner.day_equipment_map`. PUT wcześniej porównywał mapę kanoniczną z nieznormalizowanym zbiorem lokalizacji, więc usuwał te dwa elementy przy przecięciu i odrzucał cały tygodniowy plan. Zgłoszenie produkcyjne zawiera dokładnie te brakujące zasoby/ćwiczenia. Treść zgłoszonego payloadu nie była niezależnie pobierana z produkcji.
- **Poprawka:** dodano `plan_equipment_by_day()` jako wspólną, kanoniczną regułę dla odczytu statusu planu, zapisu, zamienników i walidacji zamiany. Aliasowanie odpowiada generatorowi, a sprzęt jest ograniczony do lokalizacji przypisanej do danego dnia (lub do reguły dnia jawnie skonfigurowanego); dowolna mapa klienta nie może dodać zasobu z innej lokalizacji.
- **Odziedziczone niezgodności:** zapis pobiera plan już zapisany dla uwierzytelnionego użytkownika. Tylko istniejące ćwiczenie, które było już niezgodne i którego tożsamość/preskrypcja nie zmieniły się, może pozostać bez blokowania niezwiązanej edycji. GET nadal zwraca `equipment_compatible=false` i listę problemów. Dodane lub zmienione niezgodne ćwiczenie jest odrzucane.
- **Weryfikacja:** `.venv\\Scripts\\python.exe -m pytest tests/test_equipment_validator.py tests/test_equipment_integration.py test_training_e2e_flow.py` — **42 passed** (300 ostrzeżeń). Zakres obejmuje exact Friday swap, ponowny GET, zachowanie raportu dwóch niezgodności, blokadę nowej sztangi oraz niezmienny snapshot rozpoczętej sesji. Pełne CI i produkcyjny browser smoke test nie były uruchamiane.
- **Pliki:** `app/plan/equipment_validator.py`, `app/plan/routes.py`, `tests/test_equipment_validator.py`, `tests/test_equipment_integration.py`, roadmapa oraz ten dokument.
- **Deploy/Git:** nie commitowano ani nie pushowano. Poprawka nie jest potwierdzona na produkcji i wymaga zwykłego wdrożenia oraz sprawdzenia piątkowej zamiany na produkcyjnym środowisku.


### Fundament profilu koszykarskiego — 2026-12-19 (working tree lokalny)

- Dodano podzakładkę Profil → Profil koszykarski jako kanoniczny formularz pozycji głównej/dodatkowej, dominującej ręki, drużyny, ligi/kategorii, numeru koszulki, doświadczenia, kontekstu gry, mocnych stron, obszarów rozwoju i celów. Dane osobowe oraz biometryczne nadal pochodzą z głównego Profilu.
- `basketball_profile_json` pozostaje kanonicznym magazynem tych pól. Nowe `GET/PUT /app/basketball/profile` mapują starsze `basketball_position`, `position`, `hand` i `club` bez kasowania pól legacy; zapis podstawowej pozycji synchronizuje również kolumnę `basketball_position` dla dotychczasowych konsumentów. Legacy zapis przez `/app/profile` scala JSON zamiast podmieniać go w całości.
- Dwa przyciski edycji z Boiska prowadzą do jednego formularza Profilu. Boisko pobiera profil oraz aktualne pomiary z tych samych endpointów. Dawne wartości reach/vertical jump bez wiarygodnej daty pozostają widoczne jako legacy i nie są po cichu importowane do nowej historii.
- Dodano tabelę `basketball_measurements` oraz migrację `evolve35basketballmeasurements`. Datowane, user-scoped pomiary zasięgu stojąc i dosiężnego wyskoku są dopisywane, powiązane identyfikatorem testu i idempotentne per użytkownik/client ID. Wysokość wyskoku jest liczona wyłącznie jako różnica zasięgów z tego samego testu; walidacja odrzuca brak podstawy albo fizycznie niespójny zakres.
- Testy: `python -m pytest tests/test_basketball_profile.py tests/test_profile_persistence.py -q` — **7 passed**. Pełny łańcuch migracji przeszedł na tymczasowej SQLite bazie do `evolve35basketballmeasurements`; `python -m alembic heads` wskazuje tę rewizję jako head. Wszystkie 17 skryptów inline `index.html` przechodzi `node --check`; `git diff --check` czysty.
- Smoke test lokalnego UI na syntetycznym koncie potwierdził edycję i zapis profilu, odczyt po ponownym wejściu, historię pomiarów oraz zgodność wartości prezentowanych na Boisku. Nie używano wdrożonej wersji ani prawdziwego konta.
- Ograniczenia: pełnego CI nie uruchomiono. Nie zmieniano danych produkcyjnych, nie commitowano ani nie wdrażano.

### Mecze i importer Box Score DALK — 2026-12-19 (working tree lokalny)

- Dodano user-scoped mecze i wiersze Box Score, API listowania/zapisu/szczegółów oraz rewizję `evolve36basketballgames` zależną od `evolve35basketballmeasurements`. Szczegóły innego użytkownika są niedostępne; import wymaga jawnego potwierdzenia podglądu i zapisuje dane transakcyjnie.
- Parser DALK mapuje nagłówki specyfikacji, rozpoznaje drużyny, zawodników i `Totals`, przelicza skuteczność z trafień/prób (`0/0` pokazuje jako brak wartości), waliduje punkty, zbiórki i sumy oraz zgłasza rozbieżności zamiast poprawiać je po cichu. Dopasowanie zawodnika uwzględnia poziom pewności i wymaga wybrania wiersza przed zapisem. Zachowywane są dane obu drużyn.
- W UI dodano terminarz, formularz meczu, historię, szczegóły z podsumowaniem, tabelę Box Score zawodnika i przełącznik obu drużyn oraz pole na późniejszą analizę. Nie dodawano Shot Chart ani zaawansowanej analizy.
- Weryfikacja: `python -m pytest tests\test_basketball_games.py tests\test_basketball_profile.py tests\test_profile_persistence.py -q` — **13 passed**; migracja na tymczasowej SQLite osiągnęła `evolve36basketballgames (head)`; `py_compile`, składnia skryptu Sport w `index.html` i `git diff --check` zakończyły się poprawnie. Pełnego CI nie uruchomiono.
- Desktopowy smoke test wykonano w lokalnym UI na syntetycznym koncie i tymczasowej bazie SQLite. Zapisano terminarz River Club, wykonano podgląd DALK z danymi obu drużyn, potwierdzono wybór `Alex Example` (high confidence), jawny zapis, wynik 20:20, szczegóły statystyk i zachowanie notatki „Obrona strefowa”; po odświeżeniu i ponownym otwarciu Meczy rekord i Box Score nadal były widoczne. Podgląd prezentował pełne tabele obu drużyn, w tym `0/0` jako „—”.
- Podczas przeładowania strony przeglądarka zgłosiła `GET /app/recovery` — 404 oraz `Failed to fetch` w `_sendWeeklyPlanToBackend` / `flushCurrentPlanPersist`; nie pojawiały się podczas przepływu Meczy i DALK i nie były naprawiane w tym zakresie. Konsola pokazała też ostrzeżenie o deweloperskim CDN Tailwind.
- Test nie używał produkcyjnego konta ani bazy. Po wylogowaniu syntetycznego konta zatrzymano lokalny serwer i usunięto tymczasową bazę wraz z plikami WAL/SHM. Zmiany pozostają lokalne; nie wykonano commita ani deployu.

### Naprawa parsera importera DALK — 2026-12-19 (working tree lokalny)

- **Przyczyna potwierdzona na strukturze przekazanej tabeli:** każdy zawodnik był skopiowany w trzech fizycznych liniach — numer z pustą komórką `Player`, osobna nazwa (często pogrubiony link) i 20 komórek statystyk. Parser traktował każdą linię osobno, więc odrzucał wiersze z numerem i statystykami, a Totals porównywał z pustą listą zawodników.
- Parser scala teraz ten układ deterministycznie, zachowuje CRLF i puste komórki oraz czyści nazwy Markdown/HTML. Obsługuje także tabele Markdown i HTML. Regresja na fixture dziewięciu zawodników rozpoznaje wszystkie wiersze oraz Totals; punkty `24/22`, 2PM `10/9`, 2PA `42/34`, zbiórki `42/30` i asysty `6/3` pozostają jawnie pokazanymi rozbieżnościami.
- Rozbieżności Totals nie są błędami strukturalnymi ani automatyczną korektą: podgląd pokazuje zawodników i źródłowe Totals osobno, a importer API odrzuca zapis HTTP 422 bez jawnego potwierdzenia. Po potwierdzeniu źródłowe Totals są utrwalane niezależnie w `basketball_games.source_totals_json` (migracja `evolve37basketballsourcetotals`); wynik meczu nadal wynika z wierszy zawodników. Obsługiwany jest import jednej drużyny bez statystyk przeciwnika.
- Dopasowanie Adama Zamorskiego do profilu z numerem koszulki 1 ma wysoką pewność. Rozbieżność nazwy i numeru nie jest automatycznie zatwierdzana; użytkownik musi wybrać wiersz.
- **Weryfikacja:** `.venv\Scripts\python.exe -m pytest tests\test_basketball_games.py -q` — **10 passed** na nowej, tymczasowej SQLite bazie; pełny `alembic upgrade head` na odizolowanej bazie kończy się rewizją `evolve37basketballsourcetotals` i zawiera kolumnę `source_totals_json`; Pylance nie zgłosił błędów składni zmienionych plików Python; `git diff --check` czysty.
- Desktopowy smoke test na lokalnym UI i syntetycznym koncie potwierdził podgląd wiersza zawodnika, oddzielne Totals, `0/0` jako „—”, listę wyboru oraz blokadę/odblokowanie przycisku po potwierdzeniu rozbieżności. Nie zapisano meczu z przeglądarki. Konsola nie zgłosiła wyjątku JavaScript; pojawiło się niepowiązane 404 zasobu i ostrzeżenie dostępności `aria-hidden`, których endpointu nie zidentyfikowano.
- Serwer lokalny i tymczasową bazę usunięto. Nie używano produkcyjnego konta/bazy; zmiany są niezacommitowane i niewdrożone. Pełnego CI nie uruchomiono.

### Dwudrużynowy import DALK — 2026-12-19 (working tree lokalny)

- Formularz Mecze ma teraz osobne pola dla Box Score własnej drużyny i przeciwnika. Pole przeciwnika pozostaje opcjonalne; stary kontrakt `source_text` nadal jest obsługiwany dla kompatybilności.
- Backend parsuje i waliduje obie drużyny niezależnie, normalizuje klucze zawodników i dopasowuje profil wyłącznie do własnej drużyny. Istniejący model `BasketballBoxScoreDB.team_side` i `source_totals_json` przechowują obie drużyny w jednym meczu bez nowej migracji.
- Podgląd ma przełączanie Moja drużyna / Przeciwnik i pokazuje pełną listę zawodników oraz osobne Totals. Dynamiczna liczba zawodników nie jest ograniczana stałym indeksem ani stałą licznością.
- Weryfikacja: `.venv\Scripts\python.exe -m pytest tests\test_basketball_games.py -q` — **13 passed** na świeżej tymczasowej SQLite; Python 3.11 `compileall -q app alembic` — **passed**; `git diff --check` — czysty.
- Desktopowy smoke test na syntetycznym koncie potwierdził oba pola, podgląd 11 zawodników przeciwnika i przełącznik tabel. Nie wykonywano zapisów ani nie zmieniano `fitai.db`.
- Nowa migracja nie jest potrzebna. Zmiany pozostają lokalne i nie zostały zacommitowane ani wdrożone.

### Zarządzanie rozegranymi meczami — 2026-12-19 (working tree lokalny)

- Szczegóły i historia meczu udostępniają edycję metadanych oraz korektę pojedynczego zawodnika dowolnej drużyny. Edycja zawodnika waliduje punkty, trafienia/próby i zbiórki; aktualne sumy/procenty są liczone ponownie, a źródłowe Totals pozostają niezmienione i mogą nadal pokazywać rozbieżności. Wynik spotkania pozostaje oddzielny.
- Usuwanie wymaga potwierdzenia, informuje o usunięciu Box Score obu drużyn i usuwa powiązane wiersze wraz z meczem w jednej transakcji po sprawdzeniu własności i wersji. Nie dodano migracji.
- Weryfikacja: `.venv\Scripts\python.exe -m pytest tests\test_basketball_games.py -q` — **16 passed** na nowej, odizolowanej SQLite; `python -m compileall -q app alembic`, `node --check` dla 17 skryptów inline `index.html` i `git diff --check` — poprawne.
- Desktopowy smoke test na lokalnym UI i syntetycznym koncie potwierdził zapis/odczyt po odświeżeniu, edycję metadanych, edycję zawodnika obu drużyn, przeliczenie sum, widok obu tabel z ostrzeżeniami źródłowych Totals, blokadę niezgodnych punktów oraz potwierdzone usunięcie meczu i Box Score. Po usunięciu tymczasowa baza zawierała 0 meczów i 0 wierszy Box Score.
- Przy przeładowaniu strony pojawił się niezwiązany błąd `Failed to fetch` w synchronizacji tygodniowego planu oraz błędy 404 zasobów; przepływ Meczy działał, a endpointy meczowe zwracały 200. Pełnego CI nie uruchomiono.
- Test nie używał produkcyjnego konta ani danych. Zmiany pozostają lokalne i niezacommitowane; nie wykonano deployu. Shot Chart pozostaje poza zakresem.
- **Uwaga środowiskowa:** pierwsza nieizolowana próba testów oraz późniejszy odczyt konfiguracji uruchomiły bootstrap domyślnej lokalnej `fitai.db`; log potwierdził backfill `user_number` dla 15 kont. Testy tworzą konta pomocnicze, więc nieizolowana próba mogła również pozostawić syntetyczne rekordy. Nie wykonano ręcznej inspekcji ani cofania tych zmian, aby nie ryzykować dalszej modyfikacji danych. Udany przebieg testów i smoke test korzystały z oddzielnych baz tymczasowych; właściciel lokalnego środowiska powinien osobno ocenić potrzebę inspekcji lub odtworzenia z kopii.

### Rozdzielenie błędów i ostrzeżeń importu DALK — 2026-12-19 (working tree lokalny)

- Błędy strukturalne, typów i niemożliwe wartości nadal blokują import. Niezgodności punktów, procentów, REB oraz Totals z sumą zawodników są ostrzeżeniami; pełny podgląd i wybór zawodnika pozostają dostępne, a zapis wymaga jawnego potwierdzenia.
- Zachowane są oryginalne Totals i statystyki obu drużyn; parser nie koryguje ich automatycznie. Specyfikacja sekcji 8.3 doprecyzowuje klasyfikację walidacji.
- Weryfikacja: `.venv\Scripts\python.exe -m pytest tests\test_basketball_games.py -q` — **17 passed** na świeżej, odizolowanej SQLite; `git diff --check` — czysty. Test regresyjny wykorzystuje dwa fixture'y DALK z repozytorium i potwierdza ostrzeżenia obu drużyn, odmowę zapisu bez potwierdzenia, zapis/odczyt źródłowych Totals i user scoping.
- Desktopowy smoke test w lokalnym UI na syntetycznym koncie potwierdził podgląd obu tabel, pełne statystyki i źródłowe Totals, ostrzeżenia bez blokady listy wyboru Adama Zamorskiego, przełączanie drużyn oraz odblokowanie zapisu dopiero po zaznaczeniu potwierdzenia. W przeglądarce nie zapisano meczu; zapis i odczyt danych źródłowych potwierdził test API.
- Konsola przeglądarki nie zgłosiła wyjątku JavaScript w przepływie podglądu; odnotowano błędy 404 zasobów i ostrzeżenie o deweloperskim CDN Tailwind. Pełnego CI nie uruchomiono. Zmiany pozostają lokalne; nie wykonano commita ani deployu.
