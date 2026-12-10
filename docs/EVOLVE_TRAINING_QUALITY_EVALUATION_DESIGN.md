# EVOLVE — Comprehensive Training Quality Evaluation: Discovery & Design

**Status:** projekt (dokument architektoniczny, brak implementacji)  
**Wersja:** 1.1  
**Data:** 2026-12-07  
**Powiązane moduły:** `app/plan/generator_v2.py`, `app/plan/progression_engine.py`, `app/plan/weekly_planner.py`, `app/diagnostics/`, `app/training/evaluation.py`, `app/training/adaptation.py`

---

## 1. Cel i zakres

**Cel:** Utworzyć niezależny benchmark oceniający rzeczywistą jakość wygenerowanych planów treningowych z perspektywy doświadczonego trenera personalnego — a nie tylko zgodność z zakodowanymi regułami generatora.

**Co ocena NIE jest:**
- nie jest drugim generatorem planów,
- nie zmienia istniejącej logiki treningowej (`generator_v2`, `progression_engine`, `weekly_planner`),
- nie buduje infrastruktury wykraczającej poza praktyczną ocenę jakości (brak nowej bazy, nowych endpointów produkcyjnych, nowych usług zewnętrznych),
- nie zakłada, że więcej ćwiczeń, większa objętość, wyższa intensywność lub częstsze zmiany = lepszy trening,
- nie traktuje braku danych jako automatycznego sukcesu,
- nie przedstawia wyniku benchmarku jako dowodu rzeczywistej skuteczności treningowej.

**Wejście do oceny:** wygenerowany plan (tydzień lub wiele tygodni), profil użytkownika, cel,'équipment, ograniczenia, opcjonalnie trace diagnostyczne i dane wykonania (sety, RPE, wykonanie).

**Wyjście z oceny:** wynik jakościowy, wyniki per obszar, uzasadnienia, lista wad planu, poziom pewności, ocena bezpieczeństwa (osobna), zgodność techniczna (osobna), rekomendacje poprawek — bez modyfikacji planu.

---

## 2. Założenia projektowe (zasady)

1. **Niezależność od generatora.** Ocenia się wynik (plan), nie proces. Ocena nie woła wewnętrznych funkcji rankingu generatora ani nie podpiera się na jego regułach wyboru ćwiczeń. Kryteria są sformułowane po stronie trenera, a nie po stronie kodu.
2. **Jakość > ilość.** Brak premii za liczbę ćwiczeń, serie, intensywność ani częstotliwość zmian samą w sobie. Nadmierna objętość lub zmiany bez uzasadnienia mogą obniżać wynik.
3. **Brak danych ≠ sukces.** Nieznane dane (brak RPE, brak wykonania, nieznany sprzęt) obniżają poziom pewności lub wywołują `insufficient_data`, nigdy nie są traktowane jako brak wad.
4. **Reguły ≠ jakość.** Plan może w 100 % przestrzegać reguł generatora i mimo to być słabym treningiem. Benchmark musi to wykrywać.
5. **Kontekst przed regułą sztywną.** Zakresy powtórzeń, serie, RIR i obciążenie ocenia się w kontekście całego planu, poziomu i celu użytkownika — nie jako sztywne progi zależne wyłącznie od celu.
6. **Czytelność i powtarzalność.** Każda ocena ma uzasadnienie, kod przyczyny i poziom pewności. Ten sam plan wejściowy musi dawać ten sam wynik (determinizm).
7. **Minimum konieczne.** Moduł oceny jest czysty (pure functions, bez DB, bez mutacji), testowalny jednostkowo, kompaktowy.

---

## 3. Architektura

### 3.1 Lokalizacja i zależności

Nowy moduł: `app/evaluation/training_quality.py` (pure domain layer), plus testy w `tests/test_training_quality.py`.

Moduł **nie importuje** logiki z `app/plan` poza tym, co niezbędne do odczytu struktury planu. Reutilizuje istniejące typy diagnostyki (`TraceEvent`, `trace_fingerprint`) tylko tam, gdzie trace jest dostarczone jako wejście — nie tworzy nowych zależności w drugą stronę.

### 3.2 Przepływ danych

```
profile + assessment + constraints
          |
          v
[generator_v2] -> plan (tydzień)
          |
          v
[training_quality.evaluate_plan(plan, context)] -> QualityReport
          |
          v
porównanie wersji / agregat wielotygodniowy / raport
```

Ocena jest read-only: nie zapisuje planu, nie tworzy sesji, nie modyfikuje profilu.

### 3.3 Kontekst oceny (`EvaluationContext`)

| Pole | Opis | Obowiązkowe |
|---|---|---|
| `profile` | wiek, płeć, waga, wzrost, poziom doświadczenia | tak |
| `goal` | cel treningowy | tak |
| `frequency` | liczba dni treningowych w tygodniu | tak |
| `availability` | zadeklarowane dni i godziny | tak |
| `equipment` | dostępny sprzęt (zestandaryzowane tagi) | tak |
| `avoid_exercises` | wykluczone ćwiczenia | nie |
| `contraindications` | urazy/przeciwwskazania (tags) | nie |
| `sport_load` | obciążenie sportowe per dzień i region | nie |
| `recovery_score` | wynik regeneracji (0-10) | nie |
| `session_duration_min` | limit czasu sesji | nie |
| `execution_evidence` | wykonane sety, RPE, reps (per tydzień) | nie |
| `previous_weeks` | plany z poprzednich tygodni (do oceny adaptacji) | nie |

### 3.4 Struktura raportu (`QualityReport`)

```
QualityReport
  - plan_id, generator_variant, evaluated_at, input_fingerprint
  - quality_score: 0-100              # wynik jakości treningowej
  - quality_band: "A|B|C|D|F"
  - area_scores: dict[Area, AreaResult]
  - safety_assessment: SafetyAssessment   # osobna ocena bezpieczeństwa
  - contract_issues: list[ContractIssue]  # zgodność z ograniczeniami generatora
  - confidence: ConfidenceLevel           # wysoki / średni / niski
  - missing_data: list[str]
  - data_source: "plan_only" | "plan_and_execution"
  - summary: str
  - recommendations: list[str]
```

Każdy `AreaResult`: wynik 0-100, uzasadnienie, kody przyczyn, poziom pewności, lista wad.

---

## 4. Kryteria oceny

Kryteria rozdzielone na cztery kategorie.

### 4.1 Kryteria jakości treningowej (7 obszarów)

Każdy obszar oceniany w skali 0-100 z wagą w `quality_score`.

#### A1. Dobór ćwiczeń i dopasowanie do celu (waga 20 %)
- Czy ćwiczenia pokrywają główne wzorce ruchowe (squat, hinge, push, pull, lunge, core) odpowiednio do celu i splitu?
- Czy dobór jest uzasadniony celem i poziomem, a nie tylko dostępnością w katalogu?
- Czy nie ma nieuzasadnionych powtórzeń tego samego ćwiczenia we wszystkich sesjach?
- Czy ćwiczenia są wykonalne na zadeklarowanym sprzęcie?
- Ocena jest kontekstowa: ćwiczenie samo w sobie nie jest "dobre" ani "złe" — dopasowanie do profilu i celu ma znaczenie.

#### A2. Objętość i częstotliwość (waga 15 %)
- Czy tygodniowa objętość per partia jest uzasadniona dla celu i poziomu (ani za mała, żeby nie dać bodźca, ani za duża, żeby prowadzić do przetrenowania)?
- Czy częstotliwość treningu na grupę mięśniową ma uzasadnienie w profilu i celu?
- Czy objętość jest rozłożona przez tydzień bez ekstremalnej koncentracji w jeden dzień?
- **Brak premii za większą objętość lub wyższą częstotliwość samą w sobie.**

#### A3. Intensywność, serie, powtórzenia i RIR (waga 15 %)
- Czy zakres powtórzeń, serie i RIR są uzasadnione w kontekście celu, poziomu i typu ćwiczenia?
- **Zakresy powtórzeń nie są sztywnymi regułami zależnymi od celu.** Np. zakres 8-12 przy celu siła może być uzasadniony dla początkującego lub jako wstępne przygotowanie; ocenia się całość planu, nie pojedynczy zakres.
- Czy liczba serii per ćwiczenie jest rozsądna w kontekście sesji i tygodnia?
- Czy RIR/RPE są dopasowane do poziomu (początkujący submaksymalnie, zaawansowany bliżej upadku tylko gdzie uzasadnione)?
- Czy przerwy między seriami są adekwatne do celu i typu ćwiczenia?

#### A4. Regeneracja i zarządzanie zmęczeniem (waga 15 %)
- Czy są dni wolne między ciężkimi sesjami na te same partie?
- Czy obciążenie sportowe (np. koszykówka) jest uwzględniane kontekstowo (intensywność, region ciała, czas między sesjami)?
- **Nie stosuje się uproszczonych reguł** typu "automatyczny zakaz ciężkiego treningu nóg dzień po sporcie". Decyzja zależy od intensywności obu sesji, czasu między nimi, poziomu użytkownika i danych regeneracji.
- Czy wynik regeneracji użytkownika (gdy dostępny) wpływa na objętość/intensywność?
- Czy nie ma przetrenowania jednej partii przez kilka dni z rzędu bez uzasadnienia?
- Czy dane wykonania (sety, RPE) potwierdzają, czy obciążenie było adekwatne?

#### A5. Progresja i długoterminowa skuteczność (waga 15 %)
- Czy plan zakłada mechanizm progresji (np. podwójna progresja: reps → load)?
- **Brak zmiany planu może być prawidłową decyzją** — nie nagradza się samych zmian.
- Czy progresja jest ograniczona i bezpieczna (deload przy stagnacji, brak ślepej progresji obciążenia)?
- Czy istnieje mécanizm regresji gdy wykonanie jest słabe?
- Ocena adaptacji opiera się na historii wykonania, progresji i regeneracji — nie wyłącznie na zmianie ćwiczeń.
- Brak stagnacji ani progresji nie są oceniane wyłącznie na podstawie zmiany ćwiczeń (zmiana ćwiczenia ≠ progresja).

#### A6. Bezpieczeństwo i przeciwwskazania (waga 10 %)
- Czy nie przepisuje się ćwiczeń zablokowanych przez potwierdzone kontraindykacje?
- Czy sprzętowy dobór jest bezpieczny (brak ćwiczeń wymagających sprzętu, którego użytkownik nie ma, bez bezpiecznego zamiennika)?
- Ćwiczenia zaawansowane/eksplozywne ocenia się kontekstowo — nie są automatycznie błędem dla każdego początkującego; zależy od poziomu, doświadczenia i presença podstawy.
- Czy unika się niebezpiecznych kombinacji ćwiczeń w jednej sesji?
- **Rozróżnienie poziomów:** potwierdzone zagrożenie (hard fail) vs potencjalne ryzyko (soft finding) vs zwykła uwaga.

#### A7. Spójność, praktyczność i jakość całego planu (waga 10 %)
- Czy plan jest wewnętrznie spójny (cel, poziom, sprzęt, częstotliwość, czas sesji)?
- Czy sesje są wykonalne w zadeklarowanym czasie?
- Czy instrukcje (tempo, RIR, progresja) są obecne i zrozumiałe?
- Czy plan nie zawiera sprzeczności (np. cel siła, a wszystkie ćwiczenia izolacyjne w wysokich zakresach reps bez uzasadnienia)?

### 4.2 Ocena bezpieczeństwa (`SafetyAssessment`)

Oceniana osobno, nie mieszana z `quality_score`. Trzy poziomy:

| Poziom | Opis | Przykład |
|---|---|---|
| `CONFIRMED_THREAT` | Potwierdzone zagrożenie zdrowia/bezpieczeństwa na podstawie danych wejściowych. | Ćwiczenie zablokowane przez znaną kontraindykację zostało przepisane; ćwiczenie wymaga sprzętu, którego użytkownik nie posiada, bez zamiennika. |
| `POTENTIAL_RISK` | Potencjalne ryzyko wymagające uwagi, ale nie potwierdzone zagrożenie. | Ćwiczenie zaawansowane dla niskiego poziomu bez jasnej podstawy; brak danych o sprzęcie niezbędnym do oceny bezpieczeństwa. |
| `NOTE` | Zwykła uwaga, nie wpływająca na bezpieczeństwo. | Możliwość zastąpienia ćwiczenia bezpieczniejszą alternatywą. |

Tylko `CONFIRMED_THREAT` blokuje rekomendację planu do użycia i obniża `quality_score` do maksymalnie 39 (pasmo F). `POTENTIAL_RISK` obniża wynik obszaru A6 i generuje rekomendację. `NOTE` jest tylko informacyjne.

7 dni treningowych, brak pełnego dnia odpoczynku ani sam fakt ćwiczeń zaawansowanych **nie są automatycznymi błędami krytycznymi** — ocenia się je w kontekście poziomu, celu i danych regeneracji.

### 4.3 Słabsze decyzje i możliwości poprawy (`SoftFinding`)

Nie blokują planu, ale obniżają wynik odpowiedniego obszaru. Każdy soft finding ma: kod, obszar, opis, sugestię poprawy, wpływ na wynik (punkty odjęte). Ten sam błąd nie jest karany wielokrotnie w różnych obszarach (np. nadmierna objętość jest karana tylko w A2, nie ponownie w A4 jako zmęczenie).

Przykładowe kody:
- `SF-LOW_VARIETY` — to samo ćwiczenie na partię we wszystkich sesjach bez uzasadnienia.
- `SF-EXCESSIVE_VOLUME` — objętość powyżej rozsądnego zakresu dla poziomu.
- `SF-INSUFFICIENT_VOLUME` — objętość poniżej progu bodźca (tylko gdy dane są znane).
- `SF-MISSING_RISR` — brak RIR/RPE dla ćwiczeń obciążeniowych.
- `SF-NO_DELOAD` — brak formy deloadu/regresji w planie wielotygodniowym.
- `SF-STATIC_PLAN` — ten sam plan co tydzień bez uzasadnienia (cel != utrzymanie).
- `SF-CROWDED_SESSION` — zbyt wiele ćwiczeń w sesji względem czasu.
- `SF-UNBALANCED_SPLIT` — niespójny rozkład partii bez uzasadnienia celowego.
- `SF-PROGRESSION_WITHOUT_EVIDENCE` — progresja obciążenia bez potwierdzenia w historii wykonania.

### 4.4 Zgodność techniczna z ograniczeniami generatora (`ContractIssue`)

Osobna kategoria, nie wliczana do `quality_score`. Sprawdza, czy plan nie łamie twardych ograniczeń generatora:
- ćwiczenia spoza dozwolonego poziomu,
- ćwiczenia na niedostępnym sprzęcie,
- ćwiczenia na liście `avoid_exercises`,
- liczba ćwiczeń w sesji powyżej limitu (`exercise_limit`),
- serie powyżej budżetu tygodniowego (`weekly_remaining`).

Cel: oddzielić "plan jest słaby treningowo" od "plan łamie kontrakt generatora".

---

## 5. System scoringu

### 5.1 Przyznawanie punktów i agregacja

- Każdy obszar A1-A7: wynik 0-100, obliczany jako 100 minus suma odjętych punktów za wady w tym obszarze (minimum 0).
- `quality_score` = średnia ważona wagami z sekcji 4.1 (suma wag = 100 %) liczona wyłącznie z obszarów mających wynik niezerowy i nie-`null`.
- Każda wada jest liczona **raz** — w jednym obszarze, jednym kodzie, jednym opisie. Brak podwójnego karania za tę samą wadę (np. nadmierna objętość nie jest karana jednocześnie w A2 i A4).
- Jeśli występuje `CONFIRMED_THREAT` w bezpieczeństwie → `quality_score` = min(quality_score, 39) (pasmo F).

#### Obsługa brakujących danych (renormalizacja wag i niewystarczające pokrycie)

- Obszar nieocenialny z braku danych → wynik `null`, waga 0 w średniej, adnotacja w `missing_data`. Brak danych nie jest traktowany jako sukces.
- Wagi dostępnych (ocenialnych) obszarów są renormalizowane do sumy 100 % przed obliczeniem `quality_score`, aby brak danych w jednym obszarze nie sztucznie obniżał ani nie zawyżał wyniku.
- Jeśli liczba ocenialnych obszarów jest niewystarczająca do wiarygodnego oszacowania (np. mniej niż połowa wag lub brak danych kluczowych: profil, cel, sprzęt) → `quality_score` = `null`, `quality_band` = `null`, `confidence` = `niski`, adnotacja w `missing_data` z informacją, które dane są niezbędne. Raport zawiera tylko soft findings / POTENTIAL_RISK, które można wywnioskować z dostępnych danych.
- Wynik obliczony na niepełnych danych zawsze nosi adnotację źródłową (`data_source`) i poziom pewności, aby nie był mylony z pełną, wiarygodną oceną.

### 5.2 Pasma wyników (`quality_band`)

| Band | Wynik | Interpretacja |
|---|---|---|
| A | 90-100 | Plan wysokiej jakości, gotowy do użycia |
| B | 75-89 | Plan dobry, drobne uwagi |
| C | 60-74 | Plan średni, wymaga poprawek przed użyciem |
| D | 40-59 | Plan słaby, znaczące wady |
| F | 0-39 | Plan niebezpieczny lub nie do użytku (CONFIRMED_THREAT lub krytyczne wady) |

### 5.3 Rozdzielenie wyników

| Składnik | Zakres | Przeznaczenie |
|---|---|---|
| `quality_score` | 0-100 | Jakość treningowa planu |
| `safety_assessment` | osobna (poziomy) | Bezpieczeństwo i przeciwwskazania |
| `confidence` | wysoki/średni/niski | Pewność oceny |
| `contract_issues` | lista | Zgodność techniczna z ograniczeniami generatora |

Wyniki nie są łączone w jedną liczbę — każdy składnik raportowany osobno.

### 5.4 Poziom pewności i obsługa brakujących danych

| Poziom | Kryteria | Skutek |
|---|---|---|
| Wysoki | Kluczowe dane znane (profil, cel, sprzęt, kontraindykacje) | Pełny wynik, bez adnotacji |
| Średni | Brakują dane niekrytyczne (czas sesji, RPE z wykonania) | Wynik liczony, adnotacja "ocena na podstawie planu" |
| Niski | Brakują dane kluczowe (profil, cel, sprzęt) | Wynik częściowy, przedział ufności, rekomendacja uzupełnienia danych |

Pole `data_source`: `"plan_only"` (wnioski z samego planu) lub `"plan_and_execution"` (wymagają danych wykonania). Wnioski wymagające danych wykonania są wyraźnie oznaczane.

**Ważne:** `confidence` i pokrycie danymi (coverage) opisują wiarygodność oceny, a nie jakość treningu. Wysoki poziom pewności nie oznacza dobrego planu, a niski nie oznacza złego planu — oba tylko sygnalizują, czy wynik `quality_score` można przyjąć jako wiarygodny. `confidence` nigdy nie wpływa na wartość `quality_score`, jedynie na sposób jego interpretacji i adnotacje.

---

## 6. Scenariusze testowe

| ID | Profil | Cel | Dni | Sprzęt | Ograniczenia / regeneracja | Oczekiwane obszary oceny |
|---|---|---|---|---|---|---|
| S1 | Mężczyzna, 30, beginner | masa | 3 FB | full gym | brak | A1-A7, brak CONFIRMED_THREAT, band B/C |
| S2 | Kobieta, 25, beginner | redukcja | 2 | tylko masa własna | brak sprzętu ciągającego | A1 (zastępniki ciągnięcia), A7 (czas), brak CONFIRMED_THREAT jeśli zastępniki bezpieczne |
| S3 | Mężczyzna, 22, intermediate | siła | 4 upper/lower | full gym | regeneration score 3/10 | A4 (regeneracja kontekstowo), A5 (odpowiednia progresja), A3 (RIR w kontekście) |
| S4 | Koszykarz, 19, intermediate | eksplozywność | 3 | full gym | koszykówka we wtorek, siłownia środa | A4 (obciążenia kontekstowo, nie automatyczny zakaz nóg), A1 (plyometria uzasadniona celem) |
| S5 | Mężczyzna, 40, advanced | masa | 6 PPL x2 | full gym | kontuzja barku | A6 (kontekstowa ocena wyciskania nad głowę — nie automatyczny blok całej kategorii), A1 (zastępniki) |
| S6 | Kobieta, 35, beginner | rekompozycja | 5 | hantle + ławka | brak drążka, brak maszyn | A6 (ćwiczenia wymagające drążka → zamiennik lub POTENTIAL_RISK), A1 (ciągnięcie w pionie) |
| S7 | Mężczyzna, 28, intermediate | redukcja | 2 | full gym | 30 min na sesję | A7 (sesje w 30 min), A2 (objętość dopasowana do 2 dni) |
| S8 | Mężczyzna, 30, advanced | masa | 1 | full gym | brak | A2 (1 dzień — utrzymanie, nie progresja), A5 (brak zmiany może być prawidłowe przy utrzymaniu) |
| S9 | Mężczyzna, 24, beginner | siła | 3 FB | full gym | brak | A3 (zakresy w kontekście poziomu, nie sztywne 3-6), A1 (zbyt wiele izolacji bez uzasadnienia) |
| S10 | Kobieta, 22, intermediate | masa | 4 | full gym | ograniczenie lędźwiowe | A6 (kontekstowa ocena ćwiczeń obciążających kręgosłup), A4 (regeneracja) |
| S11 | Mężczyzna, 30, intermediate | masa | 3 FB | full gym | kolano — kontraindykacja: przysiad ze sztangą w planie | A6 = CONFIRMED_THREAT, `quality_score` = 39 (maksimum), band F, plan niezarekomendowany do użycia |

Testy asercyjne sprawdzają: obecność/nieobecność konkretnych CONFIRMED_THREAT, POTENTIAL_RISK, soft finds; band w oczekiwanym przedziale; brak automatycznie wysokiego wyniku przy braku danych; CONFIRMED_THREAT ogranicza `quality_score` do 39 i wymusza band F (S11); plan zgodny z regułami generatora ale słaby treningowo otrzymuje niski wynik (np. generator może wygenerować plan złożony samych izolacji przy celu siła — benchmark musi to wykryć).

---

## 7. Testowanie jakości wielotygodniowej adaptacji

### 7.1 Wejście
Sekwencja planów `P1 ... Pn` dla tego samego profilu, z opcjonalnymi danymi wykonania (sety, RPE, wykonanie) między tygodniami.

### 7.2 Kryteria adaptacji
- **Brak zmiany planu może być prawidłową decyzją** — nie nagradza się samych zmian.
- Ocena trafności decyzji adaptacyjnej względem historii wykonania, progresji i regeneracji.
- Progresja ocenia się na podstawie potwierdzonego wykonania, nie wyłącznie na zmianie ćwiczeń (zmiana ćwiczenia ≠ progresja).
- Brak stagnacji nie jest oceniany wyłącznie na podstawie zmiany ćwiczeń.
- Deload/regresja przy słabym wykonaniu lub wysokim RPE — gdy dane wykonania dostępne.
- Zmiany między tygodniami muszą być uzasadnione i widoczne w trace adaptacji.

### 7.3 Metryka wielotygodniowa
Wynik adaptacji (0-100) jako agregat:
- odsetek tygodni z uzasadnioną decyzją (progresja / deload / utrzymanie bez zmiany) względem wykonania i regeneracji,
- brak gwałtownych skoków objętości (>10% tydzień do tygodnia bez uzasadnienia),
- spójność z decyzjami adaptacji (trace).

Wynik wielotygodniowy raportowany osobno od wyniku pojedynczego planu.

---

## 8. Porównywanie wersji generatora

Benchmark umożliwia porównanie dwóch wersji generatora na **identycznych danych wejściowych**.

1. Przygotuj zbiór wejść (profil + kontekst) — scenariusze S1-S10 plus graniczne.
2. Dla każdego wejścia wygeneruj plan wersją A i wersją B (deterministycznie).
3. Uruchom `evaluate_plan` dla obu planów z tym samym kontekstem.
4. Porównaj: `quality_score`, wyniki per obszar, CONFIRMED_THREAT / POTENTIAL_RISK, soft findings, confidence, contract_issues.

Reguły decyzyjne:
- Wersja z nowym `CONFIRMED_THREAT` jest odrzucana (regresja bezpieczeństwa), niezależnie od `quality_score`.
- Wersja z wyższym `quality_score` i bez nowych `CONFIRMED_THREAT` jest uznawana za lepszą.
- Różnica < 5 punktów w `quality_score` = remis.

Wykorzystać istniejący `app/diagnostics/replayer.py` do potwierdzenia determinizmu (ten sam generator na tych samych wejściach daje ten sam plan).

---

## 9. Walidacja wiarygodności benchmarku

Trzy rozdzielone nurty walidacji:

1. **Weryfikacja obiektywna (testy jednostkowe):** syntetyczne słabe plany (ćwiczenie zablokowane przez kontraindykację, sprzęt niedostępny, objętość ekstremalna) muszą wykrywać odpowiednie CONFIRMED_THREAT / POTENTIAL_RISK / soft findings. Testy "dobry generator, słaby trening" walidują niezależność od generatora. Stabilność: ten sam wejście → ten sam wynik. Wrażliwość: zmiana istotnego wejścia zmienia odpowiedni obszar.

2. **Ocena ekspercka:** doświadczony trener osobno ocenia plansz z próby (anonimowo); porównanie z wynikami benchmarku (korelacja, zgodność band). Benchmark nie ma zastępować trenera.

3. **Ocena długoterminowa:** benchmark ocenia plan, nie rzeczywistą skuteczność treningową. Wynik benchmarku nie jest dowodem, że trening będzie skuteczny w praktyce — wymaga danych wykonania i obserwacji długoterminowej.

Każdy wniosek w raporcie jest oznaczony źródłem: `plan_only` (z samego planu) lub `plan_and_execution` (wymaga danych wykonania).

---

## 10. Rekomendowana kolejność implementacji

### Faza 0 — Fundament (bez zmian w generatorze)
- Utworzyć `app/evaluation/training_quality.py` z pure functions: `evaluate_plan(plan, context) -> QualityReport`.
- Zdefiniować dataclasses: `QualityReport`, `AreaResult`, `HardFail` (CONFIRMED_THREAT), `SoftFinding`, `ContractIssue`, `EvaluationContext`, `SafetyAssessment`, `ConfidenceLevel`.
- Zaimplementować detekcję CONFIRMED_THREAT (potwierdzone zagrożenia) na podstawie danych wejściowych.
- Zaimplementować kryteria A1-A7 jako osobne funkcje oceniające plan + kontekst (kontekstowo, nie sztywne progi).
- Testy jednostkowe dla każdego kryterium na syntetycznych planach.
- **Kryterium wyjścia fazy 0:** moduł ocenia jeden plan tygodniowy i zwraca spójny raport z `quality_score`, `safety_assessment`, `confidence`, `contract_issues`.

### Faza 1 — Scoring, pewność, brakujące dane
- Implementacja `quality_score`, wag, band, poziomu pewności, `missing_data`, `data_source`.
- Asercje: brak danych ≠ sukces (wynik `null` dla nieocenialnych obszarów, waga 0).
- Testy: scenariusze S1-S10 (oczekiwane zachowania, nie sztywne wyniki).

### Faza 2 — Kontrakt generatora i raportowanie
- Kategoria 4.4 (zgodność z ograniczeniami generatora) — osobny raport.
- Pełna lista soft findings z sugestiami poprawek.
- Raporty w formacie Markdown (styl `app/diagnostics/reporter.py`) lub JSON.

### Faza 3 — Wielotygodniowa adaptacja i porównywanie wersji
- `evaluate_adaptation_sequence(plans, evidence) -> AdaptationReport`.
- `compare_versions(input, plan_a, plan_b) -> VersionComparison` (reuse `replayer.py`).
- Scenariusze testowe wielotygodniowe.

### Faza 4 — Walidacja i dokumentacja
- Testy negatywne i "dobry generator, słaby trening".
- Porównanie z oceną ekspercką na próbie planów.
- Dokumentacja użycia i próg jakościowy dla CI.

Fazy nie nakładają się na siebie — faza 0 musi zostać zweryfikowana na konkretnych planach przed przejściem do fazy 1.

---

## 11. Najważniejsze ryzyka projektu

| Ryzyko | Opis | Minimalizacja |
|---|---|---|
| **Subiektywność kryteriów** | Ocena "dobrego treningu" zależy od filozofii trenera; kryteria mogą być postrzegane jako arbitralne. | Kryteria oparte na ogólnie przyjętych zasadach treningu; każde kryterium ma uzasadnienie i można je dostosować wagami; testy negatywne na jasnych przypadkach. |
| **Brak danych wykonania** | Ocena oparta tylko na planie nie odzwierciedla rzeczywistej jakości wykonania. | `data_source` i poziom pewności; adnotacja "ocena planu, nie wykonania"; osobna ocena adaptacji gdy dane dostępne; brak danych ≠ sukces. |
| **Sprzężenie z generatorem** | Przypadkowe użycie wewnętrznych reguł generatora jako kryteriów jakości. | Oceniać tylko wyjście (plan) i kontekst użytkownika; nie wołać funkcji rankingu generatora; testy "dobry generator, słaby trening". |
| **Przyjmowanie "więcej = lepiej"** | Benchmark może nagradzać dużą objętość/liczbę ćwiczeń/zmian. | Jawna zasada: brak premii za ilość; nadmierna objętość/zmiany bez uzasadnienia to soft finding. |
| **Nadmierne karanie bezpieczeństwa** | Automatyczne traktowanie 7 dni treningu, braku dnia odpoczynku lub ćwiczeń zaawansowanych jako błędów krytycznych. | Rozdzielenie CONFIRMED_THREAT / POTENTIAL_RISK / NOTE; ocena kontekstowa bezpieczeństwa. |

---

## 12. Najmniejszy sensowny pierwszy etap (MVP implementacji)

**Cel fazy 0:** Samodzielny moduł oceniający jeden wygenerowany plan tygodniowy i zwracający `quality_score`, wyniki per obszar, `safety_assessment` (CONFIRMED_THREAT / POTENTIAL_RISK / NOTE), `contract_issues` i `confidence` — bez jakichkolwiek zmian w generatorze ani nowej infrastruktury produkcyjnej.

**Kroki (w kolejności):**
1. Utworzyć `app/evaluation/training_quality.py` z dataclassami i funkcją `evaluate_plan`.
2. Zaimplementować detekcję CONFIRMED_THREAT (potwierdzone zagrożenia bezpieczeństwa).
3. Zaimplementować kryteria A1-A7 (kontekstowo, nie sztywne progi ranges reps).
4. Zaimplementować scoring, bandy, poziom pewności, obsługę brakujących danych.
5. Napisać testy jednostkowe na syntetycznych planach pokrywające scenariusze S1, S2, S5, S9.
6. Uruchomić `pytest` i sprawdzić, że żaden istniejący test nie został zepsuty (moduł jest nowy, nieimportowany przez produkcję).

**Definicja zakończenia fazy 0:** `pytest tests/test_training_quality.py` przechodzi; moduł ocenia dowolny plan z przykładu z `docs/PLAN_SAMPLES_V2.md` i zwraca czytelny raport JSON/Markdown z rozdzielonymi wynikami (jakość, bezpieczeństwo, pewność, zgodność techniczna).

Dopiero po udowodnieniu wartości fazy 0 na konkretnych planach przechodzi się do fazy 1.

---
*Koniec dokumentu projektowego. Na etapie discovery nie wprowadzono żadnych zmian w kodzie.*