# EVOLVE — Implementation Roadmap

**Updated:** 2026-12-19
**Baseline:** local `main` at `934537b48c7b1ec058b127dee28a6617d45ab32e`
**Status:** active; synchronized with `origin/main` before implementation.

This roadmap turns [the product vision](EVOLVE_PRODUCT_VISION.md) into measurable delivery steps. Status is based on the code and checks actually reviewed in this working tree, not historical stage reports. Nutrition and Recovery are maintenance-only for this roadmap; keep existing data and behavior intact.

## Priorities and completion criteria

| Priority | Outcome | Completion criteria | Status |
|---|---|---|---|
| P0 — Restore access | Plan status reflects the equipment available on each scheduled training day, and valid plans no longer lock the Training flow. | Regression test covers day-specific equipment; an actually incompatible exercise remains reported; Plan and Training open for a compatible current plan. | **In progress** — equipment ID normalization, day/location resolution, and safe handling of inherited mismatches are implemented locally; focused API/E2E tests pass. Production deployment and browser confirmation remain pending. |
| P1 — EVOLVE Smart creator | One strength-only creation flow with schedule, time, location/equipment, muscle map, preview, library save and explicit activation. | No custom/sport mode in creator UI; per-day equipment matches generation and validation; generated plans reviewed on representative profiles; preview/save/activation and session snapshots verified. | **In progress** — UI/API preview uses isolated settings and does not persist plan/profile; API activation persists both together; browser confirmation and review of generated plan quality remain pending. |
| P1 — Active plan editor | Edit the active week and exercises safely; then add settings preview and current-vs-rebuild actions. | Actual active week loads; targeted substitutions and exercise parameter/order/add/remove edits; accepted updates preserve session snapshots and recoverable prior state; settings previews support adjust-current and rebuild-new. | **In progress** — an independent weekly exercise editor and targeted Atlas alternatives are implemented locally; settings preview/actions and browser verification remain. |
| P2 — Plan library and versions | Safely inspect, save, activate and remove saved plans; restore previous accepted versions. | Library details and activation flow verified; accepted plan changes can be restored; deleting a library item cannot delete active/history data. | **Not started** — current saved plan modal is present; its end-to-end behavior and ownership/version guarantees need verification. |
| P1 — Strength core loop | Deliver `Plan → Start → Log → Complete → History` reliably. | Focused API/UI/E2E checks confirm start, refresh/resume, planned-vs-actual set logging, completion, and user-scoped history; no plan-level false blocker. | **In progress** — existing session API/UI and persistence are present; real end-to-end verification is still needed. |
| P1 — Plan quality and equipment | Generated sessions match the equipment actually assigned to their day/location and remain practically executable. | Review the supplied 2026-12-17 export; reproduce its reported equipment cases; correct selection at source; regression checks cover profile-only and location-specific equipment, substitution, and time/volume constraints. | **Blocked on artifact** — no training-plan export file was found in the workspace; inspect as soon as it is available. |
| P1 — Progress screen | Make strength and basketball progress legible and usable on desktop and phone. | No clipped/overlapping content or broken typography; labels, units and period are clear; empty and populated data states work; values derive from canonical completed results. | **Not started** — UI/API inspection and runtime capture required. |
| P2 — Profile ownership | Remove redundant plan-creation controls from Profile while retaining shared user facts and dietary preferences. | Each setting has one source of truth; Plan reads its schedule/intensity/muscle priorities from the plan workflow; allergies, exclusions and food preferences remain preserved in Profile; no user data is dropped. | **Not started** — map each field through stored/read/used/UI before editing. |
| P2 — Basketball | Make the existing Sport area a coherent basketball workflow without introducing a second profile, schedule, session, or history system. | Basketball profile extends shared user profile; drill library and session logger use canonical sport/session records; shooting, ball handling, finishing and athletic results appear in progress; tests establish ownership and provenance. | **Not started** — audit existing paths before choosing a bounded first slice. |
| P3 — Today and integration | Make Today the useful daily hub and coordinate strength, basketball, activity and check-in. | Today presents schedule/status and links into existing sessions; check-in persists once per user/date and its saved values are read by recovery; completed activity is distinct from planned activity. | **Not started** — preserve current check-in placement and verify the existing end-to-end flow. |

## Current implementation slice

### Plan module — Stage 1 complete in code; runtime review pending

- **Confirmed:** the frontend Plan Builder had a visible Smart/Custom mode switch, sport options for basketball/football/running, and per-day Sport selection. Its default state was basketball, so the local unauthenticated fallback could create sport sessions in the strength plan.
- **Changed:** removed the visible mode switch and sport configuration from the creation flow, set the creator default to strength-only, and retained the legacy editor/data/functions for compatibility. The muscle map remains interactive and now explains priority as relative emphasis rather than a volume command.
- **Changed:** added an explicit non-persisting preview option and typed plan input overrides to `POST /app/plan/generate`; EVOLVE Smart previews use an isolated profile copy without writing profile or availability. The user action to activate persists the accepted settings and plan in one database commit. Regression coverage proves preview isolation and explicit activation.
- **Confirmed equipment behavior:** generator v2 records `day_equipment_map`; `/app/plan/current` validates exercises against that persisted per-day map (commit `36235b0`). Location/day assignment remains available in EVOLVE Smart.
- **Remaining:** verify plan quality on representative generated profiles, ensure a real session starts from the activated plan, and confirm the preview/save/activation flow in a browser. Browser access was unavailable in this environment.

### Plan module — Stage 2 in progress

- **Confirmed:** the legacy editor scheduled server persistence with a debounce, showed success immediately, and refreshed status before server confirmation. `PUT /app/plan/current` also dropped the day from exercise validation and ignored the per-day location equipment map.
- **Implemented locally:** editor save now awaits the API write before showing success or refreshing plan status. If the server rejects/fails, the local draft is retained and the UI reports that synchronization failed. The saved plan carries its configured per-day equipment map; the API binds each exercise to its day and intersects that map with equipment from the account's saved locations, so client-supplied gear cannot bypass ownership/configuration.
- **Verification:** `.venv\\Scripts\\python.exe -m pytest tests/test_equipment_integration.py tests/test_plan_builder_ui.py tests/test_smart_plan_input_integrity.py tests/test_equipment_validator.py tests/test_plan_regression.py test_training_e2e_flow.py tests/test_training_focus_priority.py` → **65 passed**. `git diff --check` passes. Runtime browser verification remains unavailable.
- **Implemented locally:** the Edit action now opens an independent editor populated from `/app/plan/current`, with per-day drafts, exercise set/range/starting-weight/rest edits, safe replacement choices from the Atlas, adding/removing/reordering, and time/volume estimates. Canonical writes merge edited days into the current plan; an existing per-user local history snapshot is required before save, and writes await API confirmation. A regression verifies edits after session start leave `planned_snapshot_json` unchanged. The strength-only generation scope preserves sport profile fields but prevents those fields alone from creating sport workouts. Plan export now shows the user plan name separately from generator version.\n- **Verification:** `.venv\\Scripts\\python.exe -m pytest tests/test_smart_plan_input_integrity.py tests/test_equipment_integration.py tests/test_plan_export_txt.py tests/test_plan_builder_ui.py tests/test_plan_regression.py test_training_e2e_flow.py` → **45 passed**. `git diff --check` passes. These are focused tests, not full CI.\n- **Remaining:** editor settings are not yet loaded/edited, and the two separate settings actions (“Dostosuj obecny plan” / “Wygeneruj całkowicie nowy plan”) with preview and confirmation are not implemented. Browser interaction verification is unavailable in this environment.

### P0: Equipment status false blocker

- **Finding:** the generator stores `_planner.day_equipment_map`, but `/app/plan/current` previously validated every exercise only against the profile's global equipment list. That disagrees with generation for sessions assigned to a specific location and causes the UI's shared plan-status gate to block Training.
- **Implemented locally:** pass each exercise's day and the persisted day-equipment map into status validation. Manual plan save and exercise substitution continue to validate against the user's declared equipment unless their request explicitly supplies a trusted scheduling context.
- **Verification:** `.venv\Scripts\python.exe -m pytest tests/test_equipment_validator.py tests/test_equipment_integration.py` → **26 passed**. `.venv\Scripts\python.exe -m pytest tests/test_plan_regression.py test_training_e2e_flow.py test_training_ui.py test_progress_ui.py` → **34 passed, 2 failed**: one plan UI source-marker mismatch (`data.sport_training_schedule?.windows`) and one progress UI test assumes nonexistent `app/index.html` (the served frontend is root `index.html`). These failures are outside the equipment-status change; a pre-change baseline was not run. Browser confirmation remains pending.

### Zgłoszenie produkcyjne: zapis edycji blokowany przez sprzęt — 2026-12-19

- **Potwierdzona przyczyna w kodzie:** generator normalizuje ID lokalizacji (`pull-up-bar`, `resistance-band`) do kanonicznych ID (`pullup_bar`, `bands`), ale wcześniejszy PUT przecinał mapę dnia z surowymi ID lokalizacji. To usuwało skonfigurowany sprzęt i dawało fałszywe `equipment_incompatible`. Zgłoszone nazwy `negative_pullup` i `band_pushdown` odpowiadają dokładnie brakującym ID.
- **Naprawiono lokalnie:** wspólne `plan_equipment_by_day()` normalizuje identyfikatory, wiąże mapę dnia z lokalizacją przypisaną użytkownikowi i ogranicza ją do realnie skonfigurowanego sprzętu. GET/status, zapis PUT i alternatywy ćwiczeń korzystają z tej samej reguły. Sprzęt z innej lokalizacji/dnia nie jest dopuszczany.
- **Bezpieczna obsługa odziedziczonych błędów:** PUT porównuje ćwiczenia z aktualnym planem zapisanym dla użytkownika. Niezmienione ćwiczenie, które już wcześniej było niezgodne, nie blokuje niezwiązanej edycji; status GET nadal raportuje je jako niezgodne. Nowe lub zmienione niezgodne ćwiczenie nadal kończy się 422.
- **Testy:** dodano przypadek zamiany piątkowej ławki na pompki przy dwóch starszych błędach, ich dalsze raportowanie, odrzucenie nowego martwego ciągu bez sztangi, normalizację ID lokalizacji oraz brak przecieku sprzętu między lokalizacjami/dniami. Weryfikacja: `.venv\\Scripts\\python.exe -m pytest tests/test_equipment_validator.py tests/test_equipment_integration.py test_training_e2e_flow.py` — **42 passed** (300 ostrzeżeń); `git diff --check` czysty.
- **Ograniczenia:** brak bezpośredniego dostępu do danych profilu/DB produkcyjnej i logów wdrożenia; nie zmieniano danych użytkownika. Nie potwierdzono produkcyjnego SHA ani wdrożenia. Nie commitowano ani nie pushowano.

## Working sequence after P0

1. Finish Stage 1: make plan generation a non-mutating preview until the user saves or activates; verify the generated plan, per-day equipment, and browser preview/save/activation flow.
2. Finish active-plan settings: load and edit generator-used schedule/time/locations/equipment/priorities; implement separate adjust-current and rebuild-new preview/accept paths with idempotent writes and safe rollback.
3. Verify the complete strength session lifecycle and fix the first confirmed break in that path.
4. Complete library inspection/activation/version restore.
5. Inspect and repair Progress presentation, using canonical results and responsive states.
6. Audit Profile fields and remove only verified duplicates from the interface; preserve stored values and API compatibility.
7. Audit Sport's basketball profile, drill catalog, session recording and progress. Improve one connected user outcome using existing canonical systems.
8. Verify Today and check-in persistence/consumption, then improve its daily summary without expanding Nutrition or Recovery scope.

Each step closes only when its criteria have evidence (targeted tests and, where UI behavior changes, a real browser/runtime check). Update this file when evidence changes a status. Do not claim full CI or production behavior from focused checks.


### Korekta routingu edytora — 2026-12-19

- Porównanie `HEAD` (`c8a654c`) z working tree wykazało, że commit nie zawierał `openEditPlanModal()` mimo iż przycisk `#editPlanBtn` już ją wywoływał; stara `openPlanBuilderModal('edit')` nadal włączała Custom. Niezależny edytor znajdował się wyłącznie w niezacommitowanych zmianach z poprzedniego zadania. To wyjaśnia rozjazd między lokalnym kodem a interfejsem uruchamianym z commita/wdrożenia.
- Aktualny working tree ma niezależny edytor, a teraz każda próba `openPlanBuilderModal('edit')` przekierowuje do `openEditPlanModal()` i wraca przed renderowaniem konfiguratora. Tytuł i akcje kreatora są już wyłącznie dla tworzenia. Nie zmieniono logiki generatora.
- Test kontraktowy pilnuje routingu i braku przełączenia `edit` → `custom`; ukierunkowany zestaw 45 testów przeszedł. Przeglądarki nie można było uruchomić przez niedostępny host automatyzacji. Nie commitowano ani nie wdrażano zmian.


### Etap 2 — poprawa trwałości zapisu i przestrzeni edytora (2026-12-19)

- Usunięto ciche sukcesy, gdy brakowało auth/API, oraz ciche ignorowanie dnia, którego nie znaleziono w aktywnym planie. Zapis pobiera świeży plan, zmienia tylko wskazany dzień, wysyła `PUT`, ponownie pobiera plan i weryfikuje zapisane ćwiczenia/parametry przed zmianą lokalnego widoku. Błędy są pokazywane bez zamykania modala i draft pozostaje dostępny; request ma limit 20 s.
- Odpowiedź po zapisie zasila profil/UI. Zachowano poprzednią kopię w istniejącym rejestrze historii, a rozpoczęte sesje zachowują snapshot. Test integracyjny potwierdza piątkową zamianę po GET oraz niezmieniony poniedziałek.
- Zwiększono modal do max-width 6xl/840 px i poprawiono mobilny podział oraz wewnętrzne przewijanie.
- Weryfikacja: 27 testów celowanych passed, 17 osadzonych skryptów JS parsuje się poprawnie; brak ręcznego browser smoke testu i pełnego CI.
