# EVOLVE

**EVOLVE** is a personal performance application focused on strength training and basketball development. Its core purpose is to understand a user's goals and constraints, generate a practical plan, guide daily execution, record results, and adapt future training from evidence.

> **Current repository status and architecture:** see [docs/EVOLVE_CURRENT_STATE.md](docs/EVOLVE_CURRENT_STATE.md).  
> **Documentation index:** [docs/README.md](docs/README.md).

## Product core loop

`PROFILE → GOALS → CONSTRAINTS → PLAN → TODAY → EXECUTE → LOG → RESULT → ANALYZE → ADAPT → NEW PLAN`

The core should remain deterministic, explainable and safety-first. AI integrations are supporting features, not a substitute for reliable planning, execution history and adaptation.

## Current architecture

| Area | Main location |
|---|---|
| Application entrypoint | `main.py` |
| FastAPI app, middleware and router registration | `app/__init__.py` |
| Configuration and environment validation | `app/config.py` |
| Database engine and sessions | `app/database.py` |
| SQLModel data models | `app/models.py` |
| API contracts | `app/schemas.py` |
| Plan API and persistence | `app/plan/routes.py` |
| Deterministic planner boundary | `app/plan/deterministic.py` |
| Generator v2 | `app/plan/generator_v2.py` |
| Weekly volume allocation | `app/plan/weekly_planner.py` |
| Load prescription and progression | `app/plan/progression_engine.py` |
| Training execution, history and adaptation | `app/training/` |
| Exercise catalog | `app/exercises/` |
| Recovery | `app/recovery/` |
| Goals and decision engine | `app/goals/`, `app/decision_engine.py`, `app/decision_service.py` |
| TODAY semantics | `app/today.py` |
| Migrations | `alembic/versions/` |
| Main web UI | root `index.html` |

The repository is a mature, evolving codebase with legacy components still present. The current FastAPI entrypoint is `main:app`; do not assume that old FitAI/Discord/JSON instructions describe the active application. Some legacy routes and helpers remain connected, so inspect call paths before removing them.

## Local development

Use Python 3.11 and install the repository dependencies:

```bash
python -m venv .venv
# Activate the virtual environment, then:
pip install -r requirements.txt
pip install -r requirements-test.txt
```

For local development, set explicit development configuration before starting the app:

**PowerShell**
```powershell
$env:ENV="development"
$env:DATABASE_URL="sqlite:///./evolve-dev.db"
$env:JWT_SECRET_KEY="local-development-secret-key-at-least-32-characters"
$env:CRON_SECRET="local-development-cron-secret"
$env:RATE_LIMIT_ENABLED="false"
uvicorn main:app --reload --port 8000
```

The app is then available at `http://localhost:8000`. Development API documentation is exposed at `/docs` when `ENV=development`.

Do not reuse development secrets in production. Production configuration is fail-closed and requires explicit database, JWT, cron and CORS settings. Deployment instructions are in [docs/DEPLOY_CHECKLIST.md](docs/DEPLOY_CHECKLIST.md) and [render.yaml](render.yaml).

## Tests

Run focused tests for the domain being changed first:

```bash
python -m pytest -q tests/test_generator_v2_splits.py
python -m pytest -q tests/test_progression_engine.py
python -m pytest -q tests/test_training_whole_plan_adaptation.py
```

The exact current regression command and CI jobs are defined in [`.github/workflows/tests.yml`](.github/workflows/tests.yml). Always report the exact command and result. A test file existing is not proof that its tests currently pass.

## Documentation

Start with [docs/README.md](docs/README.md), then read [docs/EVOLVE_CURRENT_STATE.md](docs/EVOLVE_CURRENT_STATE.md) before taking over a task. Historical Stage reports are useful for context but may contain outdated status statements; verify the current branch and code.

## Development principles

- Improve the existing product incrementally; do not propose a rewrite without evidence.
- Prioritize training-plan quality, safe execution, evidence-based progression and whole-plan adaptation.
- Respect user equipment, schedule, experience, recovery and health constraints.
- Preserve the distinction between planned and actual training data.
- Prefer deterministic and explainable decisions in the core.
- Avoid infrastructure or AI additions that do not improve the core loop.
- Keep changes narrow, test behavior, and document unresolved limitations.

## Current status note

The current public `main` snapshot was reviewed on 2026-12-10. Its latest observed CI run is failing; see the current-state report for the exact run, test counts and migration metadata issue. The local Training Intelligence Lab Phase 0 commit discussed in the development conversation was not present on public `main` at the time of this review and must be synchronized before other agents rely on it.
