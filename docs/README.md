# Dokumentacja EVOLVE

Ten katalog zawiera dokumenty opisujące aktualną architekturę, wymagania domenowe, historyczne audyty i procedury weryfikacji.

## Zacznij tutaj

0. **[Docelowa wizja produktu i architektura UX](EVOLVE_PRODUCT_VISION.md)** — aktualnie uzgodniona nawigacja, zakres modułów, zasady integracji treningu siłowego i koszykówki oraz kolejność rozwoju. To nadrzędny dokument dla przyszłego UX.
1. **[Aktualny stan repozytorium i handoff dla AI](EVOLVE_CURRENT_STATE.md)** — główny raport: co istnieje, jak działa, jakie są ograniczenia, co wymaga naprawy i gdzie kolejne AI powinno zacząć pracę.
2. **[Roadmap rozwoju inteligencji treningowej](TRAINING_INTELLIGENCE_ROADMAP.md)** — aktywny plan wykonawczy, kolejność prac i bramki jakości.
3. **[Kierunek systemu treningu siłowego](STRENGTH_TRAINING_SYSTEM_DIRECTION.md)** — wymagania produktowe dotyczące generatora, ćwiczeń, obciążeń, progresji, bezpieczeństwa i walidacji.
4. **[Plan produktu EVOLVE](../EVOLVE_PRODUCT_PLAN.md)** — kierunek i kolejność rozwoju całej aplikacji.
5. **[Instrukcje dla agentów](../AGENTS.md)** — zasady bezpiecznej pracy z repozytorium.

**[Roadmapa implementacji](EVOLVE_IMPLEMENTATION_ROADMAP.md)** — bieżące priorytety wdrożeniowe, kryteria ukończenia i status potwierdzony w lokalnym kodzie.

**[Specyfikacja modułu Plan](EVOLVE_PLAN_MODULE_SPEC.md)** — zatwierdzone wymagania dla kreatora EVOLVE Smart, edytora, biblioteki i wersjonowania.

## Dokumenty techniczne według obszaru

### Generowanie planów i ćwiczenia
- [Przykładowe plany generatora v2](PLAN_SAMPLES_V2.md)
- [Audyt jakości planowania — Stage 7](STAGE_7_PLANNING_QUALITY_AUDIT.md)
- [Projekt progresji](PROGRESSION_DESIGN.md)
- [Audyt selekcji ćwiczeń](AUDIT_EXERCISE_SELECTION.md)
- [Eksport katalogu ćwiczeń](exercise_export.md)

### Wykonanie, adaptacja i historia
- [Discovery adaptacji — Stage 8A](STAGE_8A_ADAPTATION_DISCOVERY.md)
- [Integracja core loop — Stage 20](STAGE_20_CORE_LOOP_INTEGRATION_AUDIT.md)
- [Kontrakt konfliktów harmonogramu — Stage 19](stage-19-schedule-conflict-contract.md)

### Cele, decyzje i TODAY
- [Discovery Decision Engine — Stage 10](STAGE_10_DECISION_ENGINE_DISCOVERY.md)
- [Discovery Goals/Training — Stage 9](STAGE_9_GOALS_TRAINING_DISCOVERY.md)

### Bezpieczeństwo, wdrożenie i weryfikacja
- [Zewnętrzna weryfikacja](EXTERNAL_VERIFICATION.md)
- [Checklist wdrożenia](DEPLOY_CHECKLIST.md)
- [Weryfikacja backendu i migracji — Stage 20N](STAGE_20N_DATABASE_BACKEND_VERIFICATION.md)
- [Hostile audit — Stage 20P](STAGE_20P_HOSTILE_AUDIT.md)
- [Audyt integralności danych sportowych](../EVOLVE_SPORT_DATA_INTEGRITY_AUDIT.md)

## Jak czytać starsze audyty

Dokumenty oznaczone numerami Stage opisują stan z chwili przeprowadzania danego etapu. Mogą zawierać historyczne statusy typu „w trakcie”, „nie scalono” lub „pending”, które później się zmieniły.

**Aktualny stan kodu i bieżące blokery są opisane w `EVOLVE_CURRENT_STATE.md`.** Przed zmianą kodu sprawdź bieżący `main`, historię commitów i aktualny CI. Nie traktuj starego raportu jako potwierdzenia obecnego zachowania.
