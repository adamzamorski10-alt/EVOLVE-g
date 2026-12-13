# EVOLVE — Końcowa walidacja jakości generatora i systemu progresji/adaptacji

**Stan:** raport walidacyjny (etap weryfikacji, bez zmian w logice produkcyjnej)  
**Wersje rdzenia:** Training Quality 1.0, Progression & Adaptation 2.0, Training Evaluator 2.0, Multi-Week Training Benchmark 1.0, Training Intelligence Improvements 1.0 (`6133b99`)  
**Bazowy commit:** lokalny `main` z commitami `6133b99` i `7cca1f8` (nie wypchnięte na publiczne GitHub `main`)

---

## 1. Cel i metoda

Ustalić, czy EVOLVE generuje wartościowe, bezpieczne i praktyczne plany oraz czy sensownie prowadzi użytkownika przez kolejne tygodnie. Ocena z perspektywy doświadczonego trenera, a nie tylko zgodności z zakodowanymi regułami.

**Narzędzia użyte (rzeczywiste, produkcyjne, bez modyfikacji):**
- `app.plan.deterministic.build_deterministic_plan` — generator v2 (domyślny)
- `app.evaluation.training_quality.evaluate_plan` — ewaluator jakości (obszary A1–A7, bezpieczeństwo, wyniki 0–100)
- `tests/test_multiweek_benchmark.py` — symulacja 8 tygodni na 8 scenariuszach (generator → wykonanie → progresja → adaptacja całego planu → ocena)
- `pytest` — testy regresyjne (138 passed dla jakości/adaptacji/multiweek/tygodniowy planer)

**Zasada:** nie dopasowywano planów ani ewaluatora do wysokich wyników; nie wprowadzano nowej infrastruktury; nie naprawiano żadnych błędów samodzielnie. Wszystkie profile używają wyłącznie rzeczywistych pól obsługiwanych przez EVOLVE (`age`, `goal`, `frequency`, `strength_training_experience`, `training_availability_json`, `available_equipment_json`, `sport_training_days_json`, `recovery_score`, `training_focus_json` i analogiczne).

---

## 2. Profile i scenariusze poddane walidacji

Sgenerowano i oceniono rzeczywiste plany dla 7 profili:

| ID | Profil | Cel | Poziom | Dni | Sprzęt | Specyfika |
|----|--------|-----|--------|-----|--------|-----------|
| P1 | Początkujący, FBW | masa | początkujący | 3 | pełna siłownia | rec 6/10, brak sportu |
| P2 | Masa, priorytet klatka+ramiona | masa | średniozaawansowany | 4 | pełna siłownia | rec 7/10, focus: klatka, biceps, triceps |
| P3 | Siła | siła | zaawansowany | 3 | pełna siłownia | rec 6/10 |
| P4 | Koszykówka + siłownia | masa | średniozaawansowany | 3 | pełna siłownia | sport Wt+Sob (wymagający), rec 6/10 |
| P5 | Ograniczony sprzęt | rekompozycja | początkujący | 3 | hantle, ławka, mat, poręcze | bez sztangi/wyciągu, rec 6/10 |
| P6 | Ograniczona regeneracja | masa | średniozaawansowany | 3 | pełna siłownia | **rec 3/10** |
| P7 | Zaawansowany, masa | masa | zaawansowany | 5 | pełna siłownia | rec 7/10, split PPL |

Dodatkowo zweryfikowano zachowanie wielotygodniowe na 8 scenariuszach z `test_multiweek_benchmark.py`: S1 stabilny progres, S2 chwilowe pogorszenie (tydzień 3), S3 utrzymujące się zmęczenie, S4 stagnacja, S5 niska regeneracja, S6 dodatkowy sport, S7 brak danych, S8 ograniczenia sprzętowe, S9 mieszane nazwy sprzętu (PL+EN).

---

## 3. Przykłady wygenerowanych treningów (rzeczywiste dane)

### P1 — Początkujący FBW (masa, 3 dni, 44 serie, 125 min)
- Poniedziałek (full_body_a): przysiad goblet 3x6-12, RMD hantlami 3x6-12, wyciskanie sztangi leżąc 4x6-12, wiosłowanie máquina siedząc 4x6-12, prostowanie ramion wyciąg 3x10-20 (submaksymalnie)
- Środa (full_body_b): hip thrust hantel 3x6-12, wyciskanie hantli nad głowę 3x6-12, ściąganie wyciąg górny 3x6-12, rozpiętki kabel 3x10-20
- Piątek (full_body_a): leg press 3x6-12, wzniosy tułowia ławka rzymska 3x6-12, wyciskanie hantli skos dodatni 4x6-12, wiosłowanie hantlami ławka skośna 3x6-12, wspięcia na palce 2x10-20
- Ewaluator: quality 98/A, bezpieczeństwo brak. Uwagi: brak wzorca core, core bez objętości bezpośredniej.

### P2 — Masa, klatka i ramiona priorytet (4 dni, 90 serie, 249 min)
Split upper/lower. Klatka i barki 2×/tydzień (priorytet), ale **nogi otrzymują ~30 serii/tydzień** (przydział ok. 13–17, w suficie), mientras **klatka tylko 12 serii** (przydział 14). Przykład: Poniedziałek upper_a — wyciskanie sztangi 4x6-12, wiosłowanie 3x6-12, OHP hantlami 3x6-12, ściąganie 3x6-12, unoszenie bokiem 4x10-20, face pull 3x10-20, uginania wyciąg 4x10-20, prostowanie ramion 3x10-20.

### P3 — Siła (3 dni, 46 serie, 161 min)
Split upper/lower/full_body. Zakresy 3–6 dla złożonych (odpowiednie dla siły), ale przysiad ze sztangą pojawia się w środę i piątek (ciężki compound 2× w tygodniu blisko siebie) przy rec 6/10. Brak core (ewaluator: brak wzorca core, core zero objętości).

### P4 — Koszykówka + siłownia (3 dni, FBW pon/śr/pt, sport wt/sob)
- Poniedziałek (FBW): przysiad sztanga 4x6-12, RMD hantlami 3x6-12, wyciskanie 4x6-12, wiosłowanie 4x6-12, wspięcia 2x10-20
- Wtorek (FBW): RMD sztanga 3x6-12, OHP hantlami 3x6-12, ściąganie 3x6-12, rozpiętki 4x10-20, cobra 2x10-20
- Środa (FBW): przysiad goblet 3x6-12, hip thrust sztanga 3x6-12, wyciskanie skos 4x6-12, wiosłowanie sztangą 4x6-12, plank 2x45-60s
- **Problem:** koszykówka (wymagająca, obciąża nogi) we wtorek między treningiem nóg w poniedziałek a środę = 3 kolejne dni obciążenia dolnej partii. Ewaluator A4=90 (te same partie w dniach po sobie).

### P5 — Ograniczony sprzęt (3 dni, 43 serie, 108 min)
Wszystkie ćwiczenia na hantlach/ławce/macie/poręczach — bez sztangi i wyciągu. Przykład: przysiad goblet 3x8-12, RMD hantlami 3x8-10, wyciskanie hantli skos 4x8-10, wiosłowanie hantlami ławka skośna 4x10-12, wspięcia 2x15-20. Ewaluator: quality 100/A, brak uwag. Najlepiej dopasowany plan do ograniczeń.

### P6 — Ograniczona regeneracja (rec 3/10, 3 dni, 36 serie, 104 min)
Objętość zmniejszona vs P1 (36 vs 44 serie), ale **intensywność nie obniżona**: RIR 1–2 (blisko upadku) na przysiad sztangi, wyciskanie sztangi, RMD mimo rec 3/10. Ewaluator A4=100 ale odnotowuje flaw: „niski wynik regeneracji (3/10) — plan nie zawiera widocznej redukcji objętości/intensywności”. Brak core i brak horizontal_pull (tylko ściąganie górne, nie ma wiosłowania).

### P7 — Zaawansowany masa (5 dni, PPL, 94 serie, 262 min)
Split push/pull/legs + upper/lower. Nogi ~32 serie/tydzień (ewaluator A2=88: ryzyko przeciążenia grupy nadrzędnej), klatka 23 serie. Przykład poniedziałek upper_a: wyciskanie sztangi 4x6-12, wiosłowanie máquina 3x6-12, OHP hantlami 3x6-12, ściąganie 3x6-12, unoszenie bokiem 4x10-20, face pull 3x10-20, uginania wyciąg 3x10-20.

---

## 4. Ocena jakości (skala 1–10, perspektywa trenera)

Oceny mają charakter ekspercki na podstawie rzeczywistych planów, nie wyników ewaluatora. Średnia = średnia z 9 kryteriów.

| Kryterium → Profil | 1 Cel | 2 Ćwiczenia | 3 Rozkład/częst. | 4 Objętość | 5 Intensyw./bezpieczeństwo | 6 Regen./sport | 7 Różnorodność | 8 Czas/praktyczność | 9 Progresja/adaptacja | Średnia |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 Początkujący FBW | 7 | 7 | 8 | 7 | 8 | 9 | 7 | 8 | 6 | **7,4** |
| P2 Masa klatka/ramiona | 8 | 8 | 7 | 6 | 8 | 9 | 8 | 7 | 6 | **7,4** |
| P3 Siła | 7 | 7 | 6 | 6 | 7 | 6 | 6 | 8 | 6 | **6,6** |
| P4 Koszykówka+silownia | 7 | 7 | 6 | 7 | 7 | 5 | 7 | 8 | 6 | **6,7** |
| P5 Ograniczony sprzęt | 8 | 8 | 8 | 7 | 9 | 9 | 8 | 9 | 6 | **8,0** |
| P6 Ograniczona regeneracja | 6 | 7 | 7 | 6 | 7 | 5 | 7 | 9 | 5 | **6,4** |
| P7 Zaawansowany masa | 8 | 8 | 8 | 6 | 8 | 7 | 9 | 7 | 6 | **7,4** |
| **Średnia ogólna** | **7,3** | **7,4** | **7,1** | **6,3** | **7,6** | **7,1** | **7,4** | **8,0** | **5,9** | **7,1** |

**Ewaluator (dla kontekstu, nie jako ocena końcowa):** wszystkie 7 plany w pasmie A (quality_score 98–100), bezpieczeństwo `brak` (brak CONFIRMED_THREAT w żadnym planie). Wysokie wyniki ewaluatora nie równają się ocenie trenera — patrz sekcja problemy.

---

## 5. Zachowanie wielotygodniowe (benchmark 8 tygodni × 8 scenariuszy)

Wszystkie scenariusze przechodzą testy asercyjne. Rzeczywiste zachowanie systemu:

| Scenariusz | Zachowanie | Ocena |
|------------|-----------|-------|
| S1 stabilny progres | `increase_volume` co tydzień, obciążenie rośnie stopniowo (np. back_squat 47,5 kg), quality 98→95/A | Poprawne |
| S2 chwilowe pogorszenie (tydzień 3) | Tydzień 3: `reduce_volume` (HIGH_RPE), tydzień 4: `maintain` (histereza), potem powrót do progresji — plan się nie zawala | Poprawne, histereza działa |
| S3 utrzymujące się zmęczenie | `reduce_volume` przez wszystkie 8 tygodni, obciążenie płaskie (brak progresji), quality stale 98/A | Poprawne adaptacyjne, ale quality_score nie odzwierciedla zmęczenia |
| S4 stagnacja | Tygodnie 1–4 progresja, 5–6 utrzymanie, 7–8 `reduce_volume`/deload (LONG_TERM_STAGNATION) po kilku tygodniach bez postępu | Poprawne wykrycie stagnacji |
| S5 niska regeneracja (rec 3) | `maintain` przez wszystkie tygodnie (LOW_RECOVERY_BLOCKS_INCREASE), brak `increase_volume` | Poprawne (fix z `6133b99`) |
| S6 dodatkowy sport (koszykówka) | `maintain` przez wszystkie tygodnie (SPORT_LOAD_BLOCKS_INCREASE) | Poprawne |
| S7 brak danych | `insufficient_data`, brak progresji, eventualny deload od tygodnia 3 (wagi → 0) | Poprawne — brak danych ≠ progresja |
| S8 ograniczenia sprzętowe | Stabilna progresja, rotacja tylko w obrębie dostępnego sprzętu | Poprawne |
| S9 nazwy sprzętu PL+EN | Poprawna normalizacja, plan nie obcinany do bandy F | Poprawne (fix z `6133b99`) |

**Ważna obserwacja:** `quality_score` pozostaje wysokie (95–100, pasmo A) we wszystkich scenariuszach, w tym przy zmęczeniu, stagnacji i niskiej regeneracji. Ewaluator ocenia **strukturę planu**, a nie aktualne wykonanie/stan regeneracji (intencjonalna zmiana w `6133b99`). Trener czytający sam `quality_score` nie dowie się, że w danym tygodniu obciążenie powinno być zmniejszone — trzeba czytać decyzje adaptacji obok wyniku jakości.

---

## 6. Weryfikacja commitów `6133b99` i `7cca1f8` (współdziałanie)

`7cca1f8` (benchmark wielotygodniowy) wykrył problemy; `6133b99` (Training Intelligence 1.0) je naprawił. Zweryfikowano, że działają razem:

1. **A6-UNAVAILABLE_EQUIPMENT / aliasy sprzętu:** `7cca1f8` stwierdził, że polskie nazwy sprzętu („sztanga”, „hantle”) nie były tłumaczone na angielskie z katalogu, co cinało każdy plan do bandy F (39). `6133b99` wprowadził normalizację przez wspólne `_equipment_aliases` w ewaluatorze. Potwierdzone: scenariusze S8/S9 (sprzęt PL i PL+EN) otrzymują quality 100/A, nie 39/F.
2. **Adaptacja świadoma regeneracji i sportu:** `7cca1f8` stwierdził, że adaptacja całego planu nie uwzględnia recovery_score/sport_load. `6133b99` dodał bloki: niska regeneracja (<55) lub sport przy umiarkowanej regeneracji (<75) blokuje `increase_volume`; chronic_fatigue może wymusić `reduce_volume`; histereza po `reduce_volume`/deload blokuje natychmiastowy powrót do `increase_volume`. Potwierdzone: S5 blokuje increase_volume, S2 nie waha się (reduce → maintain → increase), S6 blokuje przy sporcie.
3. **Rozdzielenie jakości od tolerancji obciążenia:** A4 nie obniża już `quality_score` za recovery/sport (znalezienia pozostają, decyzja adaptacyjna osobna). Potwierdzone: S3 ma quality 98/A mimo redukcji objętości.

Wniosek: commity współdziałają poprawnie; problemy z `7cca1f8` zostały wyeliminowane przez `6133b99`.

---

## 7. Powtarzalność wyników

- Generowanie tego samego profilu dwa razy (P2) daje plan bajtowo identyczny (determinizm `build_deterministic_plan`).
- Benchmark wielotygodniowy S1 uruchomiony dwa razy: identyczne quality_score (`[98,98,98,98,98,98,97,95]`), identyczne końcowe wagi, identyczne decyzje adaptacji.
- Wszystkie funkcje potoku (generator, progresja `_unified_exercise_decision`, adaptacja `_whole_plan_adaptation_decision`, ewaluator) są czystymi funkcjami deterministycznymi → wyniki powtarzalne.

---

## 8. Najważniejsze wykryte problemy (z priorytetami, nie naprawione)

### P1 (wysoki) — Niedopasowanie objętości do priorytetów mięśniowych
W P2 (priorytet #1 klatka) klatka otrzymuje 12 serii (przydział 14), podczas gdy nogi (niższy priorytet) ~30 serii (przydział ok. 13–17, w suficie). W P7 (masa) nogi ~32 serie (ewaluator A2=88: „maksymalna objętość 32 serii na grupę nogi — ryzyko przeciążenia”), klatka 23. **Przykład:** P2 poniedziałek upper_a zawiera 8 ćwiczeń i 27 serii, z dużym udziałem nóg w całym tygodniu, a klatka (zadeklarowany priorytet) jest niedotrenowana względem przydziału. Ewaluator wykrywa nadmierną objętość grupy (A2) i零 priorytetowej pracy (A1), ale nie łączy ich w jeden wniosek „priorytet niedotrenowany kosztem niepriorytetu”.

### P2 (wysoki) — Słaba integracja obciążenia sportowego (P4, koszykarz)
Koszykówka we wtorek (wymagająca, obciąża nogi) między treningiem nóg w poniedziałek a środę (oba FBW z przysiadami/RMD). Trzy kolejne dni obciążenia dolnej partii bez redukcji objętości nóg w dni sąsiednie do sportu. **Przykład:** P4 poniedziałek przysiad sztangi 4x6-12, wtorek koszykówka, środa przysiad goblet 3x6-12 + hip thrust sztanga 3x6-12. Ewaluator A4=90 (te same partie w dniach po sobie), ale plan nie redukuje objętości nóg wokół dni sportowych. Dla trenera to realny ryzyko przeciążenia i spadek wydajności na boisku.

### P3 (wysoki) — Intensywność nie dostosowana do niskiej regeneracji w samym planie (P6)
Użytkownik z rec 3/10 otrzymuje plan z RIR 1–2 (blisko upadku) na ciężkich złożonych: przysiad sztangi 4x6-12, wyciskanie sztangi 4x6-12, RMD sztanga 3x6-12. Ewaluator A4=100 odnotowuje flaw („plan nie zawiera widocznej redukcji objętości/intensywności”), ale nie obniża wyniku. W wielotygodniu adaptacja blokuje `increase_volume` (S5), ale **jednostkowy plan nie zmienia swojej intensywności** (RIR/RPE) w odpowiedzi na słabą regenerację. Trener przy rec 3/10 zaleciłby RIR 3–4 i deload, a nie blisko-upadkowe serie.

### P4 (średni) — Brak wyznaczonej wagi startowej na pierwszym planie
Wszystkie wygenerowane plany pokazują `weight_kg = ?` (brak kalibracji). Plan nie jest diretamente wykonalny bez poprzedniej sesji kalibracyjnej. Ewaluator nie sprawdza obecności wagi startowej. To luka użyteczności, nie bezpieczeństwa.

### P5 (średni) — Brak jawnego schematu progresji w outputcie planu
Plany zawierają RIR/RPE i `how_to`, ale nie ma czytelnej reguły progresji typu „dodaj 2,5 kg gdy wykonasz wszystkie serie w górnym końcu zakresu”. Użytkownik otrzymuje plan na jeden tydzień bez wskazówki, jak rozwijać obciążenie w kolejnych tygodniach. Zgłoszone już w raporcie B3.26.

### P6 (średni) — Braki wzorców ruchowych w planach FBW
P1 i P3 nie mają wzorca `core` (ewaluator A1=96, A2=95: „brak kluczowych wzorców ruchu: core”, „core bez objętości bezpośredniej”). P6 nie ma `horizontal_pull` (tylko ściąganie górne) ani core. Dla celu masa/rekompozycja to realna luka w zrównoważeniu.

### P7 (średni, obserwacja) — `quality_score` nie odzwierciedla stanu wykonania/regeneracji
W scenariuszach zmęczenia (S3), stagnacji (S4) i niskiej regeneracji (S5) quality_score zostaje na 95–100/A. To cecha projektowa (ekwaluator ocenia strukturę), ale może wprowadzić w błąd: sam wynik jakości sugeruje „plan dobry”, podczas gdy adaptacja jednocześnie redukuje objętość. Trener musi czytać oba wyniki razem.

Uwaga: żaden z powyższych problemów nie jest zagrożeniem bezpieczeństwa (brak CONFIRMED_THREAT w żadnym z 7 planów i w żadnym scenariuszu wielotygodniowym).

---

## 9. Wyniki testów i powtarzalności

- `test_training_quality.py`, `test_training_whole_plan_adaptation.py`, `test_multiweek_benchmark.py`, `test_weekly_planner.py`: **138 passed**.
- `test_multiweek_benchmark.py` (8 scenariuszy × 8 tygodni): **17 passed**, wszystkie asercje behawioralne spełnione.
- Determinizm: potwierdzony (plan identyczny przy powtórnym wygenerowaniu; benchmark wielotygodniowy identyczny przy dwukrotnym uruchomieniu).
- Kontekst CI (publiczne GitHub `main`, commit `e128836`, przed scaleniowymi commitami lokalnymi): **FAILURE**, 437 passed / 33 failed / 5 skipped / 13 errors, w tym regresje planowania i adaptacji oraz rozbieżność Alembic (`users.gender` nullable). To osobny problem techniczny do rozwiązania przed wdrożeniem, nie wynik tej walidacji jakościowej.

---

## 10. Ograniczenia tej walidacji

1. Ocena oparta na planach, nie na rzeczywistych danych wykonania użytkowników (brak prawdziwych RPE, postępów, kontuzji). `quality_score` mierzy strukturę planu, nie skuteczność fizjologiczną.
2. Profile symulowane (SimpleNamespace), nie prawdziwi użytkownicy w bazie; nie testowano pełnego flow HTTP/UI (EV-022 pending).
3. Nie zweryfikowano wszystkich możliwych kombinacji profili — tylko 7 reprezentatywnych + 8 scenariuszy wielotygodniowych.
4. Nie regresovano problemów już rozwiązanych, jeśli nie było dowodów na ich występowanie (zgodnie z zasadą walidacji).
5. CI na publicznym `main` jest czerwone — stan techniczny repozytorium wymaga osobnej naprawy przed zamknięciem etapu wdrożeniowego.

---

## 11. Klasyfikacja końcowa

**READY WITH LIMITATIONS — można zamknąć etap rozwoju głównego rdzenia treningowego, ale trzeba jawnie odnotować niekrytyczne ograniczenia.**

**Uzasadnienie:**
- Rdzeń treningowy jest **funkcjonalny, bezpieczny i deterministyczny**: generuje poprawne plany dla wszystkich zweryfikowanych profili (brak CONFIRMED_THREAT, ćwiczenia dopasowane do sprzętu i poziomu), adaptacja wielotygodniowa działa poprawnie we wszystkich 8 scenariuszach (progresja, chwilowe pogorszenie, zmęczenie, stagnacja, niska regeneracja, sport, brak danych, ograniczenia sprzętowe), commity `6133b99` i `7cca1f8` współdziałają poprawnie, wyniki są powtarzalne.
- Jednak z perspektywy doświadczonego trenera jakość decyzji jest **dobre, ale nie doskonała** (średnia ogólna 7,1/10). Istnieją niekrytyczne, ale realne ograniczenia: niedopasowanie objętości do priorytetów (nogi przeciążone kosztem priorytetowych partii), słaba integracja obciążenia sportowego z planem nóg, intensywność nie dostosowana do niskiej regeneracji w jednostkowym planie, brak wagi startowej i jawnej progresji w outputcie, `quality_score` nie odzwierciedla stanu wykonania/regeneracji.
- Te ograniczenia nie blokują zamknięcia tego etapu, ale powinny być jawnie odnotowane i rozwiązane w kolejnej iteracji jakościowej (nie w ramach tej walidacji, która jest etapy weryfikacji, nie implementacji).

**Nie uznawać projektu za gotowy tylko na podstawie zielonych testów** — testy potwierdzają poprawność techniczną i determinizm, ale nie zastępują oceny trenerskiej, która wykazała powyższe limity.

---

## 12. Kolejny konkretny krok (rekomendacja, nie implementacja w tym etapie)

W kolejnej iteracji jakościowej (nie teraz, bo to etap walidacji) rozważyć:
1. Transfer objętości między partiami w ramach jednej sesji — priorytetowe partie poniżej podłogi kosztem niepriorytetowych powyżej sufitu (zachowując wzorce ruchu).
2. Sufity objętości per grupę podsumowującą (np. „nogi”), nie tylko per podgrupa.
3. Dostosowanie intensywności (RIR) i objętości jednostkowego planu do aktualnej regeneracji (nie tylko w adaptacji wielotygodniowej).
4. Redukcja objętości nóg w dniach sąsiednich do wymagającego sportu dolnej części ciała.
5. Wyznaczenie wagi startowej i jawna reguła progresji w outputcie planu.

---
*Raport przygotowany wyłącznie na podstawie analizy kodu i rzeczywistych wygenerowanych planów. Nie wprowadzono żadnych zmian w logice produkcyjnej, generatorze, progresji, adaptacji ani ewaluatorze.*
