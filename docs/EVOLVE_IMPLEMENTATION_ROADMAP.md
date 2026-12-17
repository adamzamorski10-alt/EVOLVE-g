# EVOLVE — Implementation Roadmap

**Updated:** 2026-12-17
**Baseline:** local `main` at `9ac2112181d7e34926de004a3c0a9b2153b81782`
**Status:** active; user changes in the working tree are preserved.

This roadmap turns [the product vision](EVOLVE_PRODUCT_VISION.md) into measurable delivery steps. Status is based on the code and checks actually reviewed in this working tree, not historical stage reports. Nutrition and Recovery are maintenance-only for this roadmap; keep existing data and behavior intact.

## Priorities and completion criteria

| Priority | Outcome | Completion criteria | Status |
|---|---|---|---|
| P0 — Restore access | Plan status reflects the equipment available on each scheduled training day, and valid plans no longer lock the Training flow. | Regression test covers day-specific equipment; an actually incompatible exercise remains reported; Plan and Training open for a compatible current plan. | **In progress** — endpoint behavior and equipment regression tests pass; browser confirmation of both navigation paths remains pending. |
| P1 — Strength core loop | Deliver `Plan → Start → Log → Complete → History` reliably. | Focused API/UI/E2E checks confirm start, refresh/resume, planned-vs-actual set logging, completion, and user-scoped history; no plan-level false blocker. | **In progress** — existing session API/UI and persistence are present; real end-to-end verification is still needed. |
| P1 — Plan quality and equipment | Generated sessions match the equipment actually assigned to their day/location and remain practically executable. | Review the supplied 2026-12-17 export; reproduce its reported equipment cases; correct selection at source; regression checks cover profile-only and location-specific equipment, substitution, and time/volume constraints. | **Blocked on artifact** — no training-plan export file was found in the workspace; inspect as soon as it is available. |
| P1 — Progress screen | Make strength and basketball progress legible and usable on desktop and phone. | No clipped/overlapping content or broken typography; labels, units and period are clear; empty and populated data states work; values derive from canonical completed results. | **Not started** — UI/API inspection and runtime capture required. |
| P2 — Profile ownership | Remove redundant plan-creation controls from Profile while retaining shared user facts and dietary preferences. | Each setting has one source of truth; Plan reads its schedule/intensity/muscle priorities from the plan workflow; allergies, exclusions and food preferences remain preserved in Profile; no user data is dropped. | **Not started** — map each field through stored/read/used/UI before editing. |
| P2 — Basketball | Make the existing Sport area a coherent basketball workflow without introducing a second profile, schedule, session, or history system. | Basketball profile extends shared user profile; drill library and session logger use canonical sport/session records; shooting, ball handling, finishing and athletic results appear in progress; tests establish ownership and provenance. | **Not started** — audit existing paths before choosing a bounded first slice. |
| P3 — Today and integration | Make Today the useful daily hub and coordinate strength, basketball, activity and check-in. | Today presents schedule/status and links into existing sessions; check-in persists once per user/date and its saved values are read by recovery; completed activity is distinct from planned activity. | **Not started** — preserve current check-in placement and verify the existing end-to-end flow. |

## Current implementation slice

### P0: Equipment status false blocker

- **Finding:** the generator stores `_planner.day_equipment_map`, but `/app/plan/current` previously validated every exercise only against the profile's global equipment list. That disagrees with generation for sessions assigned to a specific location and causes the UI's shared plan-status gate to block Training.
- **Implemented locally:** pass each exercise's day and the persisted day-equipment map into status validation. Manual plan save and exercise substitution continue to validate against the user's declared equipment unless their request explicitly supplies a trusted scheduling context.
- **Verification:** `.venv\Scripts\python.exe -m pytest tests/test_equipment_validator.py tests/test_equipment_integration.py` → **26 passed**. `.venv\Scripts\python.exe -m pytest tests/test_plan_regression.py test_training_e2e_flow.py test_training_ui.py test_progress_ui.py` → **34 passed, 2 failed**: one plan UI source-marker mismatch (`data.sport_training_schedule?.windows`) and one progress UI test assumes nonexistent `app/index.html` (the served frontend is root `index.html`). These failures are outside the equipment-status change; a pre-change baseline was not run. Browser confirmation remains pending.

## Working sequence after P0

1. Reproduce the user's exported plan and close the equipment/selection defect at the generator source; review plan practicality as well as validator output.
2. Verify the complete strength session lifecycle and fix the first confirmed break in that path.
3. Inspect and repair Progress presentation, using canonical results and responsive states.
4. Audit Profile fields and remove only verified duplicates from the interface; preserve stored values and API compatibility.
5. Audit Sport's basketball profile, drill catalog, session recording and progress. Improve one connected user outcome using existing canonical systems.
6. Verify Today and check-in persistence/consumption, then improve its daily summary without expanding Nutrition or Recovery scope.

Each step closes only when its criteria have evidence (targeted tests and, where UI behavior changes, a real browser/runtime check). Update this file when evidence changes a status. Do not claim full CI or production behavior from focused checks.
