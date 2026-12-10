# EVOLVE — aktywne priorytety

**Ostatnia aktualizacja:** 2026-12-10  
**Repozytorium:** [adamzamorski10-alt/EVOLVE-g](https://github.com/adamzamorski10-alt/EVOLVE-g)  
**Główny raport:** [docs/EVOLVE_CURRENT_STATE.md](docs/EVOLVE_CURRENT_STATE.md)

> Ten plik zastępuje nieaktualną listę zadań z października. Nie jest pełną listą wszystkich funkcji EVOLVE. Zawiera wyłącznie priorytety wynikające z aktualnego przeglądu publicznego `main`.

## P0 — wiarygodna baza projektu

- [ ] **Zsynchronizować Training Intelligence Lab Phase 0 z GitHub.** Commit `d1b1753` i pliki diagnostyki/evaluatora nie były obecne na publicznym `main` podczas analizy 2026-12-10. Po synchronizacji sprawdzić, czy dokumenty, migracja, testy i benchmark są kompletne.
- [ ] **Przywrócić zielony CI na aktualnym `main`.** Ostatni sprawdzony run #845 zakończył się niepowodzeniem: 437 passed, 33 failed, 5 skipped, 13 errors. Grupować błędy według przyczyn, naprawiać źródła, nie maskować testów.
- [ ] **Naprawić zgodność Alembic metadata.** `alembic check` wykrywa różnicę nullable dla `users.gender`. Po naprawie ponownie uruchomić SQLite i PostgreSQL migration-integrity jobs.

## P1 — rzeczywista używalność core loop

- [ ] **Dokończyć EV-022 browser verification.** Sprawdzić w kontrolowanym środowisku start równoległy, zapis serii kontra zakończenie sesji, wznowienie, historię i izolację użytkowników. CI nie zastępuje weryfikacji przeglądarkowej.
- [ ] **Zweryfikować jakość aktualnego generatora v2.** Wykorzystać istniejące narzędzia diagnostyczne po ich synchronizacji. Oceniać realne decyzje trenerskie, a nie tylko overall score evaluatora.
- [ ] **Zweryfikować przepływ preskrypcji RIR/RPE.** Generator tworzy pola `target_rir` i `target_rpe`; sprawdzić ich przejście przez API, zapis i UI oraz zgodność z kontraktem evaluatora.
- [ ] **Naprawiać potwierdzone problemy generatora i adaptacji w kolejności ich wpływu na użytkownika:** dobór ćwiczeń i cel, objętość/intensywność, recovery i obciążenie sportowe, progresja oraz adaptacja całego planu.

## P2 — utrzymywalność, tylko gdy blokuje rozwój

- [ ] Ograniczać odpowiedzialności dużych modułów `generator_v2.py`, `training/routes.py` i `app/__init__.py` wyłącznie przy konkretnych zmianach funkcjonalnych.
- [ ] Stopniowo zmniejszać zależności nowego planera od `legacy_routes.py), jeśli utrudniają poprawność lub testowanie.
- [ ] Utrzymywać dokumentację w zgodzie z kodem i przenosić statusy historycznych etapów do aktualnego raportu, zamiast tworzyć kolejne równoległe listy.

## Odroczone

- AI Coach / AI Manager i autonomiczne zespoły agentów.
- Nowa platforma benchmarkowa lub kolejny evaluator.
- Przepisanie frontendu i generalny refaktor architektury.
- Rozbudowa niezwiązanych modułów, integracji i gamifikacji.

## Zasada kolejności

Najpierw stabilność i wiarygodność aktualnego repozytorium. Następnie realna jakość generowania oraz adaptacji treningu. Każdy etap ma rozwiązywać konkretny problem użytkownika; nie tworzymy narzędzi ani infrastruktury tylko dlatego, że można je dodać.
