# Stage 20 — Core Loop Integration Audit

**Current disposition (2026-12-10): Stage 20 PR #50 is MERGED into main.** The branch `stage-20-core-loop-integration-audit` is an ancestor of the current public `main`; statements below that say the stage is isolated or unmerged are historical checkpoints, not current branch status. External browser verification EV-022 remains PENDING. The latest public-main CI run #845 is failing; see `docs/EVOLVE_CURRENT_STATE.md` for exact current results. The legacy job is not the only failure.

> The detailed entries below are preserved as a chronological audit log. Their per-checkpoint statuses describe the branch and date at which each entry was written; use the current disposition above and `docs/EVOLVE_CURRENT_STATE.md` for today's status.


**Current disposition (2026-12-10): Stage 20 PR #50 is MERGED into main.** The branch `stage-20-core-loop-integration-audit` is an ancestor of the current public `main`; statements below that say the stage is isolated or unmerged are historical checkpoints, not current branch status. External browser verification EV-022 remains PENDING. The latest public-main CI run #845 is failing; see `docs/EVOLVE_CURRENT_STATE.md` for exact current results. The legacy job is not the only failure.

## Objective

Verify the complete non-AI EVOLVE loop using one consistent, user-scoped source of truth:

Profile and initial assessment → deterministic plan → safe training execution → canonical completed-training history → progress evidence → planning continuity/adaptation → goals and TODAY decision.

Stage 20 is an integration audit, not a feature expansion. Preserve deterministic behavior, read-only decision/evidence layers, execution safety, and `insufficient_data` when evidence is inadequate.

## Confirmed architecture from current source

- `app/plan/deterministic.py` generates a weekly plan from profile, assessment, and optional canonical progress evidence.
- `app/training/routes.py` owns execution endpoints and resolves the base/effective adaptive plan.
- `app/training/history.py` reads completed `TrainingSessionDB` records and associates sets using both `session_id` and `user_id`.
- `app/training/progress.py` compares recent completed observations and emits explicit insufficient-data state when fewer than two observations exist.
- `app/plan/progress_evidence.py` translates canonical progress evidence into a read-only planning input.
- `app/plan/rolling.py` expands a weekly template into a date-scoped horizon and does not decide whether a session may start.
- `app/goals/training_state.py` joins goal definitions with supplied training snapshots without reading or mutating the database.
- `/app/today` aggregates decision, evidence, workout readiness, and safety state; tests assert that it is read-only and can block session start.
- Existing tests cover plan provenance staleness after availability changes, user-scoped history, deterministic planning evidence, missing goal evidence, and TODAY safety behavior.

## Stage 20A — hostile integration checks

1. **Execution → history**
   - Only completed canonical sessions count as completed history.
   - Active, incomplete, duplicate, or foreign-user set records cannot inflate another user's history or progress.
   - History data-quality flags must match the evidence actually available, not merely the presence of any set row.

2. **History → progress**
   - Progress uses completed sets with finite, meaningful values.
   - Missing, malformed, non-finite, or contradictory observations must not become a positive/negative progress conclusion.
   - Insufficient evidence must remain explicitly insufficient.

3. **Progress → planning**
   - Progress is continuity evidence only; it cannot inject decisions, recovery overrides, permissions, or direct plan mutations.
   - Identical inputs produce identical plan decisions.
   - Changed source evidence or scheduling constraints must correctly invalidate stale provenance.

4. **Training → goals**
   - Goal progress uses completed, user-scoped evidence only.
   - Missing or malformed evidence cannot fabricate a current value, trend, or on-track result.
   - Goal state building remains read-only and deterministic.

5. **TODAY / effective plan → execution**
   - Decision and recovery safety overrides must agree with the effective-plan/session-start contract.
   - A read-only summary cannot independently authorize execution.
   - Stale plans and unavailable sessions must not bypass execution gates.

6. **Rolling plan consistency**
   - Dated sessions, rest days, completed history, effective adaptive plan, and scheduling diagnostics must remain semantically consistent.
   - A rolling horizon is a projection, not a second source of truth.

## Stage 20A — findings and fixes in progress

Verified from code and covered by targeted regression tests:

- **History quality flag:** history previously marked `sufficient_data` when any set row existed, including all-incomplete sets. It now requires at least one completed set.
- **Malformed Goal evidence:** the pure goal-state builder previously called `float()` on supplied values without validating the item, value, or date. It now skips malformed records, non-finite values, invalid dates, and boolean-as-number inputs; if nothing usable remains, it reports insufficient training evidence.
- **Progress set counts:** progress evidence previously counted all completed rows in an observation even when some rows had malformed/non-finite values. It now ignores malformed history/exercise/set containers and counts only valid completed set observations.
- **Metric-specific Goal snapshots:** cumulative Goal snapshots previously could reuse an old metric value on a later session with no fresh value for that metric. Snapshot generation now requires metric-specific evidence in the current session (e.g. an RPE for an average-RPE snapshot, or actual weight for a best-weight snapshot) and rejects non-finite/invalid numeric values.

Remaining Stage 20A verification:

- `/app/plan/rolling` takes diagnostics from the effective plan's `_planner` metadata. Confirm with an integration test that applying a valid adaptive revision preserves scheduling diagnostics.
- Continue checking the full execution → history → progress → goals → TODAY path for cross-user isolation, incomplete-session leakage, stale-plan safety, and agreement between read-only decisions and execution gates.

These changes are on the isolated Stage 20 branch and remain subject to the final CI gate.

## Required acceptance gate

- Targeted tests cover the five integration boundaries above and all newly fixed edge cases.
- Full current EVOLVE regression passes.
- Alembic clean-database integrity passes.
- Legacy regression remains informational and must be reported transparently.
- No changes are merged into `main` without separate review.
- No AI Coach/AI Manager integration is introduced in Stage 20.

## Stage 20B — adaptive rolling-diagnostics integration test

Added `test_rolling_plan_preserves_schedule_diagnostics_after_adaptation` in `test_training_next_effective_plan.py`.

The test seeds canonical planner diagnostics into a base plan, completes a session, applies the adaptive revision, and verifies both the persisted adaptive plan and `/app/plan/rolling` retain the exact diagnostics. It also asserts the rolling endpoint identifies the applied plan as adaptive, guarding against the UI silently losing the weekly-target explanation when adaptation is active.

### Verified CI checkpoint

- Commit: `47d713e02ede2085b584198810ced63510f44e94`
- Workflow run #621: [GitHub Actions](https://github.com/adamzamorski10-alt/EVOLVE-g/actions/runs/37966480624)
- Current EVOLVE regression: **304 passed, 7 warnings**
- Alembic clean-database integrity: **PASS**
- Legacy regression: **FAIL, informational / non-blocking**, as configured in the workflow
- Overall workflow: **SUCCESS**

This closes the specific adaptive rolling-diagnostics preservation check. The broader Stage 20 audit remains open until remaining integration boundaries and the final current-SHA gate are reviewed.

## Stage 20C — TODAY decision validation

The TODAY semantic mapper previously treated an unknown decision value as the default train-as-planned state. The execution endpoint independently enforced its safety gate, but the presentation contract could still become misleading if fed malformed or mismatched decision data.

The mapper now accepts only canonical Decision Engine values. Unknown strings, nulls, booleans, and other malformed values map to `insufficient_data`, block the TODAY start action, mark data quality insufficient, and emit `INVALID_DECISION_FAIL_CLOSED`. Hostile unit coverage verifies this even when the training payload otherwise reports that a workout can start. This does not replace the independent execution gate.

Verification: [CI run #624](https://github.com/adamzamorski10-alt/EVOLVE-g/actions/runs/37972087577) passed the current regression (**305 passed, 7 warnings**) and Alembic integrity. The legacy regression remains a non-blocking informational failure. Commits: `2cc14cf873e3cfd40e648c58d178ced1c93c7820` and `5a27fb8694e8bd42cf32f34b3b654194e94f6ad4`.

## Stage 20D — TODAY and execution-gate consistency

The integration audit found that TODAY treated the canonical `insufficient_data` decision as a hard safety block, while the independent execution gate permits it. The execution contract explicitly distinguishes missing evidence for optimization from a contraindication to training. This caused the read-only summary to disagree with the actual session-start endpoint.

TODAY now preserves the `insufficient_data` state and insufficient data-quality marker, but permits starting an available planned workout when the canonical execution gate allows it. It does not imply that adaptation or progression is justified. Invalid or malformed decision values remain fail-closed: TODAY blocks start and reports `INVALID_DECISION_FAIL_CLOSED`.

Added:
- A semantic unit test that distinguishes canonical insufficient evidence from an invalid decision.
- An end-to-end integration test that supplies the same canonical `insufficient_data` decision to TODAY and the execution route, then verifies that both permit the planned session consistently.

This change aligns presentation with the existing execution policy rather than silently changing the safety policy itself. The Stage 20 final gate must still verify the latest branch SHA; Stage 20 remains open until that gate and the remaining audit review are complete.

## Stage 20E — stale-plan execution boundary

Added an integration regression that gives the current weekly plan provenance pointing to a no-longer-current assessment. It verifies that the training-today endpoint exposes `plan_stale=true` and `can_start=false`, the session-start endpoint rejects the stale plan with HTTP 409, and no active session is created. This complements the existing plan-readiness stale-state tests by exercising the actual execution boundary.

The test is included in the next current-SHA CI gate. Stage 20 remains open until the gate passes and the remaining integration review is complete.

## Stage 20 implementation acceptance checkpoint (historical; hostile audit continued afterward)

**Status at that checkpoint: implementation gate passed on `stage-20-core-loop-integration-audit`; this did not close the later hostile audit or external browser verification.**

Final verified commit before this documentation checkpoint: `c83f1b4fda4f8dadf3e0a40cfe97d007568bf979`.

- CI run #631: [GitHub Actions](https://github.com/adamzamorski10-alt/EVOLVE-g/actions/runs/37972958939)
- Current EVOLVE regression: **307 passed, 7 warnings**
- Alembic clean-database integrity: **PASS**
- Legacy regression: **FAIL, informational / non-blocking**
- The Stage 20D consistency test confirms TODAY and the independent execution endpoint agree for canonical `insufficient_data`.
- The Stage 20E test confirms stale plans remain blocked at the execution boundary and do not create an active session.
- Earlier gates cover malformed TODAY decisions, adaptive rolling diagnostics, completed-history quality, malformed progress evidence, and metric-specific Goal snapshots.
- No Stage 20 changes have been merged into `main`; the branch remains isolated pending a separate integration review.
- No AI Coach/AI Manager integration was introduced.

The Stage 20 acceptance gate is complete on this branch. The informational legacy regression failure remains visible and is not represented as passing.


## Stage 20F — recovery signal parsing hardening

The recovery signal normalizer now handles malformed numeric input defensively. Conversion failures (TypeError, ValueError, and OverflowError), non-finite values (NaN and infinities), and values outside the signal's accepted range are ignored rather than raising or contributing to recovery scoring.

Added `test_recovery_ignores_malformed_and_non_finite_signals`, which mixes one valid sleep-quality signal with malformed sleep hours and non-finite energy, stress, and fatigue values. It verifies that only the valid signal contributes, and that the resulting evidence remains `insufficient_data` with no recovery constraint.

Verification on current code/test SHA `9da1c4614558908c64671cea2d225b07e292d567`:
- CI run #634: [GitHub Actions](https://github.com/adamzamorski10-alt/EVOLVE-g/actions/runs/37974775621) — overall **SUCCESS**.
- Current EVOLVE regression: **PASS**.
- Alembic clean-database integrity: **PASS**.
- Legacy regression: **FAIL, informational / non-blocking**.

This closes the targeted malformed/non-finite recovery-signal check. It does not replace the pending external browser verification documented in `docs/EXTERNAL_VERIFICATION.md`, nor does it authorize merging Stage 20 into `main`.


## Stage 20G — Decision Engine execution-gate hostile input hardening

The execution permission helper now fails closed when the decision payload is not a dictionary, the `decision` field is absent, or the value is not a string in the canonical decision set. This avoids exceptions from unhashable malformed values and prevents a missing/null decision from being silently converted into `insufficient_data`.

A canonical explicit `insufficient_data` decision remains execution-eligible when other execution checks pass; this represents lack of optimization evidence, not a safety contraindication. The canonical `recover` decision remains blocked.

Added hostile tests for missing/null/boolean/dict/list/unknown decisions and coverage for every canonical decision state. The prior expectation that an empty dictionary was allowed was updated to match the fail-closed contract.

Verification on code/test SHA `807395601f8b4a7e7465f72a6b792447dacc40f1`:
- CI run #638: [GitHub Actions](https://github.com/adamzamorski10-alt/EVOLVE-g/actions/runs/37977890035) — overall **SUCCESS**.
- Current EVOLVE regression: **310 passed, 7 warnings**.
- Alembic clean-database integrity: **PASS**.
- Legacy regression: **FAIL, informational / non-blocking**.

This closes the targeted malformed execution-decision input check. It does not mark external browser verification complete and does not authorize merging Stage 20 into `main`.


## Stage 20H — resumed-session set ownership hardening

The hostile review found two resume paths that loaded set rows using the active session ID without also filtering by the authenticated user's ID: the normal resume path and the database-conflict recovery path. Although session IDs are unique in normal operation, this was inconsistent with the repository's explicit user-scoped data-access contract and could expose an incorrectly associated foreign-user row if the database contained inconsistent ownership data.

Both queries now require `TrainingSetResultDB.user_id == user.id`.

Added `test_resuming_session_serializes_only_sets_owned_by_session_user`, which deliberately seeds a foreign-user set against an owned session and verifies that the resume response serializes only the owner's set.

Verification for test commit `495710ccf5d2d3740c03f99b628e12482f75ba98`:
- CI run #641: [GitHub Actions](https://github.com/adamzamorski10-alt/EVOLVE-g/actions/runs/37979372184)
- Current EVOLVE regression: **311 passed, 7 warnings**
- Alembic clean-database integrity: **PASS**
- Legacy regression: **FAIL, informational / non-blocking**
- The full regression and migration jobs passed; the workflow's informational legacy job remains non-blocking.

Stage 20 remains isolated and is not merged into `main`. External browser verification is still pending; CI does not substitute for that check.


## Stage 20I — safe resume and close when recovery blocks execution

The active-session recovery path exposed a UX/safety gap: the start endpoint rejected every resume when the current Decision Engine result was `recover`, so the user could not reopen the active session UI to close it, even though set logging was correctly blocked and the completion endpoint is intentionally allowed to persist already-completed work.

The resume path now checks for an existing active session before rejecting a new session start. If an active session exists, it returns that owned session with `execution_blocked` and `execution_block_reason` metadata when the current decision disallows exercise. The session UI displays a recovery warning, disables set editing/logging controls, and keeps the completion action available for previously completed sets. If there is no active session, a recovery-blocked user still cannot start a new one. The set-logging API remains independently guarded by the canonical decision gate.

Regression coverage:
- An active session can be resumed in close-only mode when recovery changes to `recover`.
- Attempting to log another set remains blocked with `TRAINING_EXECUTION_BLOCKED`.
- A session with previously completed work can be safely completed and materialize its result despite a newly active recovery block.
- The UI disables editing controls when the resumed session reports `execution_blocked`.

CI for test commit `33a0d3697c2107966ef664b595b70118e649fa6b`:
- [GitHub Actions run #646](https://github.com/adamzamorski10-alt/EVOLVE-g/actions/runs/37983041303): overall **SUCCESS**
- Current EVOLVE regression: **311 passed, 7 warnings**
- Alembic clean-database integrity: **PASS**
- Legacy regression: **FAIL, informational / non-blocking**

The preceding implementation-only commit's run #645 failed because the then-current test still asserted the old 409-on-resume behavior; the test was updated to the intended safe-close-only contract and run #646 passed. Stage 20 remains unmerged. External browser verification remains open, particularly confirming that the disabled controls and safe completion UX behave correctly in a real browser.



## Stage 20J — atomic set-write gate against session completion

A review of the session lifecycle found a potential interleaving: set logging checked the ORM session status early, while completion independently changed the database status to `completed`. A set request could therefore pass the early check and attempt to persist after completion had already claimed the session. This was a code-level race hypothesis; it was not represented as a previously reproduced production failure.

The set endpoint now performs a conditional database update scoped to session ID, authenticated user ID, and `status == "active"` before mutating the set result. The write claim and set mutation share the same transaction. On databases with row-level locking, the conditional update holds the row lock through commit; on SQLite it participates in the database's write-lock semantics. If completion wins first, the conditional update affects no row and set logging returns HTTP 409. The integrity-conflict retry path reacquires the same gate after rollback, so it cannot bypass session closure.

Added `test_set_write_rechecks_session_status_after_initial_read`, a deterministic interleaving test that marks the session completed after the endpoint's initial status check and before the conditional claim, then verifies the set write is rejected and no set row is persisted.

Verification status at documentation time:
- Code commit: `261b98e1773eee519591f01654b457e26012fd42`
- Test commit: `5b64ec1b0a4b78876c5e788eabd91157f7ad17a9`
- The GitHub connector did not return workflow runs for the test commit through its PR-only workflow lookup. A successful CI result has **not** been confirmed here; test execution and workflow status remain pending verification.
- This change does not close external browser verification and does not authorize merging Stage 20 into `main`.

## Stage 20K — serialize concurrent session starts

A code review identified a possible check-then-insert race in `/sessions/start`: two requests could both observe no active session for the user/date and then insert separate active sessions. This was a code-level concurrency risk, not a confirmed production incident.

The start route now performs a same-value UPDATE on the authenticated user's row before querying for an active session. It uses `updated_at = UserDB.updated_at` so the lock claim does not semantically change the profile timestamp. The write claim, active-session recheck and any new-session insert remain in the same transaction. If the database rejects the claim, the route rolls back and returns HTTP 409 rather than continuing without the claim.

Added two focused tests:
- A fail-closed test simulates a database error during the user-row UPDATE and verifies HTTP 409 with no active session created.
- A parallel-request integration test releases two session-start requests together, permits only HTTP 200/409 responses, checks that successful responses do not return distinct session IDs, and asserts that the database contains at most one active session for that user/date.

Verification on exact code/test commit `c1e420551add9073d8553ff6e72e6916ccb54a1d`:
- [CI run #668](https://github.com/adamzamorski10-alt/EVOLVE-g/actions/runs/38030821394): overall **SUCCESS**.
- Current EVOLVE Stage 0–5 regression: **314 passed, 7 warnings**.
- Alembic clean-database integrity: **PASS**.
- Legacy regression: **FAIL, informational / non-blocking**; collection reports duplicate `users` table definitions in legacy tests and an outdated HTTP 200 expectation where the API returns 422.
- The test provides integration evidence for the configured CI database environment. It does not, by itself, establish identical lock semantics for every database backend; backend-specific behavior still requires confirmation against the supported deployment configuration.

Stage 20 remains unmerged. External browser verification remains open, and the PR must remain draft until the remaining transaction-safety review and external verification are complete.

## Stage 20L — database-backend compatibility gate

A repository-level deployment review found that the CI workflow explicitly runs the current regression and Alembic integrity jobs against SQLite (DATABASE_URL=sqlite:///...). The checked-in render.yaml does not declare DATABASE_URL, while app/config.py defaults it to sqlite:///fitai.db. The actual Render service may still set DATABASE_URL through dashboard/environment configuration; repository files alone cannot establish the deployed backend.

This distinction matters for Stage 20J/20K: the tests establish behavior in the configured SQLite CI environment, but do not establish the exact lock/error semantics of an independently configured production backend.

Static review confirms the intended defense-in-depth:
- Stage 20K claims a per-user write gate before rechecking for an active session, and fails closed if the claim errors or affects anything other than one row.
- The existing partial unique index uq_training_active_user_day independently prevents more than one active session for a user/date on backends that support the migration's partial-index syntax.
- Stage 20J claims the owned active-session row before changing set results; its integrity-conflict retry reacquires that gate.
- Neither static review nor SQLite CI is evidence that the deployed database has the expected schema/indexes or identical contention behavior.

Acceptance requirements before closing this gate:
1. Confirm the actual deployed DATABASE_URL backend without exposing credentials (backend/driver name is sufficient).
2. Verify alembic current --check-heads and confirm uq_training_active_user_day exists in that database.
3. Run two simultaneous start requests and the set-write-vs-completion scenario against that same backend; capture response status codes and final database state.
4. If production uses a backend other than SQLite, add/run a backend-specific integration job or provide reproducible external evidence before claiming compatibility.
5. Keep EV-022 pending until the real-browser checks are complete.

Current repository CI for head 9c5cc899e77c3a0ad8a5046b4d1b5c012e37f55b:
- Pull request workflow #672 (https://github.com/adamzamorski10-alt/EVOLVE-g/actions/runs/38031259124): current Stage 0–5 regression PASS; Alembic clean-database integrity PASS.
- Push workflow #671 (https://github.com/adamzamorski10-alt/EVOLVE-g/actions/runs/38031256087): current Stage 0–5 regression PASS; Alembic clean-database integrity PASS.
- Legacy regression fails in both runs but remains explicitly informational/non-blocking; it is not counted as a pass.

Stage 20L is an audit checkpoint, not a claim of production verification. Stage 20 remains isolated and must not be merged until the deployed backend and external EV-022 evidence are confirmed.

## Stage 20M — hostile transaction and ownership audit

The Stage 20M review re-read the session-start, set-write, and completion transaction paths against the existing invariants. It did not identify a new confirmed production defect in those reviewed paths. In particular, completion's canonical aggregation query is already scoped by both the owned session ID and the authenticated user's ID; the audit added an explicit hostile regression so that this ownership condition cannot be removed accidentally.

Added `test_completion_materializes_only_sets_owned_by_session_user` to `test_training_execution.py`. It seeds a deliberately inconsistent foreign-user set row linked to an owned session, completes the session, and asserts that the owner's canonical `ExerciseResultDB` contains only the owner's completed set (count, reps, and weight remain unaffected by the foreign row).

This is defense-in-depth test coverage, not a claim that a production data leak was observed.

Verification:
- Test commit: `e1eb026d66c700c9e002f5fc427c5e8c143fce69`.
- CI is running for this exact commit: push workflow #675 and PR workflow #676. Results must be checked before treating the test as accepted.
- Existing session lifecycle coverage also checks set-write rejection after completion wins, idempotent completion/materialization, empty-session rejection, partial completion, cross-user session access, and parallel session starts.
- The code-level concurrency test remains SQLite CI evidence only; the Stage 20L backend and EV-022 browser gates remain open.

Stage 20M is complete as a static review and test addition, conditional on the current-SHA CI gate. Do not merge Stage 20 until the current-SHA CI is green, the actual deployment backend has been checked, EV-022 is complete, and the final audit authorizes merge.


## Stage 20N — database backend verification and active-session invariant

### Repository verification completed

- The deployment manifest `render.yaml` does not declare `DATABASE_URL`; `app/config.py` defaults to SQLite. Therefore, repository configuration does **not** prove which backend the deployed Render service currently uses. The live service's environment/dashboard is not available through this repository connection, and no credentials or connection string were requested or exposed.
- The CI workflow explicitly sets `DATABASE_URL=sqlite:///...`; prior concurrency evidence is SQLite-only.
- A deeper migration-chain inspection found a concrete schema issue: migration `0d74b80a4276_evolve21_sync_models_with_migrations.py` drops `uq_training_active_user_day`, and the checked-in migration chain did not recreate it afterward. This meant the documented database-level defense-in-depth was not guaranteed to exist at the latest schema head. This is a repository finding, not evidence of a production incident.
- Added migration `evolve21active_session_unique` after `0d74b80a4276` to restore the partial unique index on `training_sessions(user_id, session_date)` where `status = 'active'`. It explicitly supports SQLite and PostgreSQL and fails closed on other dialects instead of silently omitting the concurrency invariant.
- Added a migration CI assertion that checks the SQLite schema after upgrade for the named unique partial index and its active-status predicate.

### Remaining external/deployment checks

These cannot be honestly marked complete from repository-only access:

1. Inspect the deployed service's configured database driver/backend (report only dialect/driver; never copy or publish credentials, host, or the full URL).
2. On that same backend, run `alembic current --check-heads` and inspect `uq_training_active_user_day`.
3. In a controlled test account/environment on that backend, run concurrent session-start requests and a set-write-vs-completion race; record HTTP status codes and final database state. Do not perform destructive/concurrent writes against real user data.
4. If the backend is neither SQLite nor PostgreSQL, stop and design/test a backend-appropriate invariant before deployment; the new migration intentionally fails closed.
5. Keep EV-022 pending until the browser/user-flow checks are run.

### Status

- Repository/static backend discovery: **COMPLETE**.
- Migration correction and CI schema assertion: **IMPLEMENTED; current-head CI verification pending**.
- Actual deployed backend and deployed schema: **BLOCKED — deployment environment access/evidence unavailable here**.
- Deployed-backend concurrency execution: **BLOCKED — requires a controlled environment using the actual backend**.
- EV-022 browser verification: **PENDING**.

Do not claim Stage 20N fully passed until the new current-head CI passes and the deployment-specific items above have evidence. Stage 20 remains isolated in draft PR #50 and must not be merged yet.
