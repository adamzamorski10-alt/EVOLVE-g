"""
FitAI Backend API v2.0 — Modularized FastAPI Application

Struktura:
- app/config.py — Settings, constants
- app/database.py — SQLModel engine, session management
- app/models.py — SQLModel definitions
- app/schemas.py — Pydantic request/response models
- app/auth/ — JWT, password, dependencies, auth routes
- app/fitness/ — Macros, progression, XP
- app/ai/ — LLM integration
- app/health/ — Status checks
- app/utils/ — Helpers, exceptions
"""

import os
from pathlib import Path

from fastapi import FastAPI, Depends, Request
from sqlmodel import Session
from app.auth import get_current_user
from app.database import get_session
from app.models import UserDB
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError, OperationalError
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.auth import _rate_limit_key
from app.auth.routes import router as auth_router
from app.assessment.routes import router as assessment_router
from app.health.routes import router as health_router
from app.goals.routes import router as goals_router
from app.config import (
    CORS_ORIGINS,
    APP_NAME,
    APP_VERSION,
    DEBUG,
    DISCORD_TOKEN,
    get_env,
    is_development,
    FEATURE_FLAGS,
)
from app.database import create_db_and_tables
from app.decision_routes import router as decision_router
from app.today_routes import router as today_router
from app.legacy_routes import router as legacy_router
from app.meta.routes import router as meta_router
from app.notifications.discord_bot import bot as discord_bot
from app.notifications.routes import router as notifications_router
from app.nutrition.routes import router as nutrition_router
from app.plan.routes import router as plan_router
from app.exercises.routes import router as exercises_router
from app.recovery.routes import router as recovery_router
from app.training.routes import router as training_router
from app.training.evaluation_routes import router as training_evaluation_router
from app.training.progress_routes import router as training_progress_router
from app.diagnostics.routes import router as diagnostics_router

# Eager bootstrap for normal application runtime; Alembic imports the models without mutating the target DB.
if os.getenv("EVOLVE_ALEMBIC_CONTEXT") != "1":
    create_db_and_tables()

# Initialize FastAPI app
_is_dev = is_development()
app = FastAPI(
    title=APP_NAME,
    version=APP_VERSION,
    description="FitAI Backend API v2.0 — Fitness, Nutrition, Progressive Overload",
    docs_url="/docs" if _is_dev else None,
    redoc_url="/redoc" if _is_dev else None,
    openapi_url="/openapi.json" if _is_dev else None,
)

# Rate limiting
from app.config import RATE_LIMIT_ENABLED
limiter = Limiter(key_func=_rate_limit_key, enabled=RATE_LIMIT_ENABLED)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth_router)
app.include_router(assessment_router)
app.include_router(health_router)
app.include_router(goals_router)
app.include_router(decision_router)
app.include_router(today_router)

# Import fitness routes
from app.fitness.routes import router as fitness_router
from app.fitness.game_routes import router as basketball_game_router
from app.ai.routes import router as ai_router

app.include_router(fitness_router)
app.include_router(basketball_game_router)
app.include_router(ai_router)
app.include_router(meta_router)
app.include_router(notifications_router)
app.include_router(nutrition_router)
app.include_router(plan_router)
app.include_router(exercises_router)
app.include_router(recovery_router)
app.include_router(training_router)
app.include_router(training_evaluation_router)
app.include_router(training_progress_router)
app.include_router(diagnostics_router)
app.include_router(legacy_router)


# Exception handlers
@app.exception_handler(SQLAlchemyError)
async def sqlalchemy_exception_handler(request, exc):
    """Handle SQLAlchemy errors with proper logging."""
    import logging
    _log = logging.getLogger("fitai.database")
    _log.error(
        "Database error on %s %s: %s",
        request.method,
        request.url.path,
        _safe_db_error_message(exc),
        exc_info=True,
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Database error — please try again later"},
    )


@app.exception_handler(OperationalError)
async def operational_error_handler(request, exc):
    """Handle database connection errors."""
    import logging
    _log = logging.getLogger("fitai.database")
    _log.error(
        "Database connection error on %s %s: %s",
        request.method,
        request.url.path,
        _safe_db_error_message(exc),
        exc_info=True,
    )
    return JSONResponse(
        status_code=503,
        content={"detail": "Database connection error — please try again"},
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request, exc):
    """Catch-all for unexpected errors."""
    import logging
    _log = logging.getLogger("fitai.app")
    _log.error(
        "Unhandled exception on %s %s: %s",
        request.method,
        request.url.path,
        _safe_error_message(exc),
        exc_info=True,
    )
    if DEBUG:
        return JSONResponse(
            status_code=500,
            content={"detail": str(exc), "type": type(exc).__name__},
        )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


def _safe_db_error_message(exc) -> str:
    """Zwraca bezpieczny, opisowy komunikat błędu bazy bez wycieku sekretów.

    W logach nie pojawiają się hasła, tokeny ani szczegółowe informacje
    o konfiguracji połączenia (np. user:password@host).
    """
    text = str(exc) or type(exc).__name__
    # Usuń ewentualne fragmenty URL z połączenia (user:pass@host)
    import re
    text = re.sub(r"[a-zA-Z][a-zA-Z0-9+.\-]*://[^@\s]+@([^\s]+)", r"\1", text)
    return text


def _safe_error_message(exc) -> str:
    """Bezpieczny komunikat do logów — bez wrażliwych danych."""
    text = str(exc) or type(exc).__name__
    return text[:500]


# ════════════════════════════════════════════════════════════════════════════════
# STATIC FILES — Serve HTML, CSS, JS, and SPA fallback
# ════════════════════════════════════════════════════════════════════════════════

# Define static directory (parent of app/ module)
STATIC_DIR = Path(__file__).parent.parent

# Mount public static files (if /public directory exists)
public_dir = STATIC_DIR / "public"
if public_dir.exists():
    app.mount("/public", StaticFiles(directory=str(public_dir), html=True), name="public")

def _insert_before_document_body_end(html: str, fragment: str) -> str:
    """Insert HTML before the real document close, not a </body> inside inline JS."""
    import re

    terminal_body = re.search(r"</body\s*>\s*</html\s*>\s*$", html, flags=re.IGNORECASE)
    if terminal_body:
        return html[:terminal_body.start()] + fragment + "\n" + html[terminal_body.start():]

    terminal_html = re.search(r"</html\s*>\s*$", html, flags=re.IGNORECASE)
    if terminal_html:
        return html[:terminal_html.start()] + fragment + "\n" + html[terminal_html.start():]

    pos = html.rfind("</body>")
    if pos != -1:
        return html[:pos] + fragment + "\n" + html[pos:]

    return html + fragment


def _frontend_index_response(index_path: Path):
    """Serve the dashboard shell and inject the native EVOLVE Mój dzień integration."""
    from fastapi.responses import HTMLResponse

    html = index_path.read_text(encoding="utf-8")
    if not html.strip():
        fallback_path = STATIC_DIR / "fitai_dashboard.html"
        if fallback_path.exists():
            html = fallback_path.read_text(encoding="utf-8")

    dashboard_first_bootstrap = """<script id="evolve-auth-sync">
(function() {
  try {
    document.documentElement.classList.add('auth-loading');
    document.documentElement.classList.remove('auth-in', 'auth-out', 'evolve-dashboard-first');
  } catch(e) {
    document.documentElement.classList.add('auth-loading');
  }
})();
</script>
<style id="evolve-dashboard-first-style">
html.auth-in #landingPage { display: none !important; }
html.auth-in #dashboardPage { display: flex !important; }
html.auth-out #landingPage { display: block !important; }
html.auth-out #dashboardPage { display: none !important; }
html.auth-loading #landingPage,
html.auth-loading #dashboardPage { display: none !important; }
html.evolve-dashboard-first #landingPage { display: none !important; }
html.evolve-dashboard-first #dashboardPage { display: flex !important; }
html:not(.auth-in):not(.auth-out) #landingPage,
html:not(.auth-in):not(.auth-out) #dashboardPage { display: none !important; }
</style>"""

    evolve_shell_integration = """<script id="evolve-my-day-shell-integration">
(function () {
  window.apiErrorToast = window.apiErrorToast || function (error, context) {
    var status = error && error.status ? " (" + error.status + ")" : "";
    var message = error && error.message ? error.message : "Nie udało się pobrać danych.";
    console.warn("[EVOLVE] " + (context || "API") + status + ": " + message);
  };

  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (char) {
      return {"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;","'":"&#39;"}[char];
    });
  }

  function injectMyDayShell() {
    if (document.getElementById("tab-my-day")) return;

    var sidebar = document.querySelector(".sidebar");
    var profile = document.getElementById("nav-profile");
    if (sidebar && profile) {
      var legacyMyDay = document.getElementById("nav-myday");
      var legacyPlan = document.getElementById("nav-plan");
      if (legacyMyDay) legacyMyDay.remove();
      if (legacyPlan) legacyPlan.remove();

      profile.insertAdjacentHTML("beforebegin",
        '<button class="nav-btn" id="nav-my-day" data-tab="my-day" onclick="showTab(\\'my-day\\')">🎯<span class="nav-tooltip">Mój dzień</span></button>' +
        '<button class="nav-btn" id="nav-training" data-tab="training" onclick="showTab(\\'training\\')">🏋️<span class="nav-tooltip">Trening</span></button>' +
        '<button class="nav-btn" id="nav-basketball" data-tab="basketball" onclick="showTab(\\'basketball\\')">🏀<span class="nav-tooltip">Koszykówka</span></button>' +
        '<button class="nav-btn" id="nav-diet" data-tab="diet" onclick="showTab(\\'diet\\')">🥗<span class="nav-tooltip">Dieta</span></button>' +
        '<button class="nav-btn" id="nav-recovery" data-tab="recovery" onclick="showTab(\\'recovery\\')">😴<span class="nav-tooltip">Recovery</span></button>' +
        '<button class="nav-btn" id="nav-progress" data-tab="progress" onclick="showTab(\\'progress\\')">📈<span class="nav-tooltip">Postępy</span></button>'
      );
    }

    var content = document.querySelector(".content");
    var legacyPanel = document.getElementById("tab-myday");
    if (!content) return;

    var section =
      '<div class="tab-panel" id="tab-my-day">' +
        '<div class="sec-head">' +
          '<div><div style="font-family:\\'Syne\\',sans-serif;font-size:26px;font-weight:700;">Mój dzień 🎯</div>' +
          '<div style="font-size:13px;color:var(--muted);margin-top:4px;">Dzisiejszy plan, wykonanie i stan sesji w jednym miejscu.</div></div>' +
          '<div style="font-size:12px;color:var(--muted);" id="myDayDate">—</div>' +
        '</div>' +
        '<div id="myDayStatus" class="alert alert-hidden" style="margin-bottom:16px;"></div>' +
        '<div class="card" id="myDayActionCard" style="padding:20px;margin-bottom:16px;">' +
          '<div style="font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:1px;color:var(--muted);">DZISIAJ · REKOMENDOWANE DZIAŁANIE</div>' +
          '<div id="myDayActionTitle" style="font-size:24px;font-weight:700;margin-top:8px;">Ładowanie…</div>' +
          '<div id="myDayActionText" style="font-size:13px;color:var(--muted);margin-top:6px;">—</div>' +
          '<div id="myDayActionWhy" style="font-size:12px;color:var(--muted);margin-top:10px;">—</div>' +
        '</div>' +
        '<div class="grid-2" style="margin-bottom:16px;">' +
          '<div class="card" style="padding:20px;">' +
            '<div style="font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:1px;color:var(--muted);">DZISIAJ</div>' +
            '<div id="myDayWorkout" style="font-size:22px;font-weight:700;margin-top:8px;">Ładowanie…</div>' +
            '<div id="myDayPlanMeta" style="font-size:12px;color:var(--muted);margin-top:6px;">—</div>' +
            '<div style="margin-top:16px;display:flex;gap:8px;flex-wrap:wrap;">' +
              '<a id="myDayStartLink" class="btn btn-primary btn-sm" href="/app/training/session-ui">Rozpocznij trening</a>' +
              '<a class="btn btn-outline btn-sm" href="/app/training/dashboard">Analiza treningu</a>' +
              '<a class="btn btn-outline btn-sm" href="/app/plan/ui">Plan na 14 dni</a>' +
            '</div>' +
          '</div>' +
          '<div class="card" style="padding:20px;">' +
            '<div style="font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:1px;color:var(--muted);">WYKONANIE</div>' +
            '<div id="myDaySessionProgress" style="font-size:28px;font-weight:700;color:var(--cyan);margin-top:8px;">0%</div>' +
            '<div id="myDaySessionMeta" style="font-size:12px;color:var(--muted);margin-top:4px;">Brak aktywnej sesji</div>' +
            '<div class="prog-bar"><div class="prog-fill" id="myDaySessionBar" style="width:0%"></div></div>' +
          '</div>' +
        '</div>' +
        '<div class="card" style="padding:20px;">' +
          '<div class="sec-head" style="margin-bottom:12px;"><div style="font-weight:700;font-size:16px;">🏋️ Dzisiejszy trening</div><div id="myDayExerciseCount" style="font-size:12px;color:var(--muted);">—</div></div>' +
          '<div id="myDayExercises"><div class="spinner"></div></div>' +
        '</div>' +
      '</div>';

    content.insertAdjacentHTML("afterbegin", section);

    if (legacyPanel) legacyPanel.style.display = "none";
  }

  var myDayLoadSequence = 0;

  window.loadEvolveMyDay = async function () {
    var get = function (primary, fallback) {
      return document.getElementById(primary) || (fallback ? document.getElementById(fallback) : null);
    };
    var exercisesEl = document.getElementById("myDayExercises");
    if (!exercisesEl) return;
    var requestId = ++myDayLoadSequence;
    var statusEl = document.getElementById("myDayStatus");
    if (statusEl) {
      statusEl.className = "alert alert-hidden";
      statusEl.textContent = "";
    }
    exercisesEl.innerHTML = '<div class="spinner"></div>';

    var token = localStorage.getItem("fitai_token");
    if (!token) {
      var unauthWorkout = get("myDayWorkout", "myDayTrainingTitle");
      var unauthMeta = get("myDayPlanMeta", "myDayTrainingMeta");
      if (unauthWorkout) unauthWorkout.textContent = "Zaloguj się, aby zobaczyć dzisiejszy plan";
      if (unauthMeta) unauthMeta.textContent = "Dane treningowe są chronione przez uwierzytelnienie.";
      exercisesEl.innerHTML = '<div style="padding:20px;color:var(--muted);text-align:center;">Brak aktywnej sesji użytkownika.</div>';
      return;
    }

    try {
      var response = await fetch("/app/today", {
        headers: {Authorization: "Bearer " + token},
        cache: "no-store"
      });
      var data = await response.json();
      if (requestId !== myDayLoadSequence) return;
      if (!response.ok) throw new Error(data.detail || "Nie udało się pobrać danych Mój dzień");

      var dateEl = document.getElementById("myDayDate");
      if (dateEl) dateEl.textContent = data.workout && data.workout.day_label ? data.workout.day_label + ", " + data.date : (data.date || "—");
      var action = data.primary_action || {};
      var explanation = data.explanation || {};
      var actionTitle = document.getElementById("myDayActionTitle");
      var actionText = document.getElementById("myDayActionText");
      var actionWhy = document.getElementById("myDayActionWhy");
      if (actionTitle) actionTitle.textContent = action.title || data.status || "—";
      if (actionText) actionText.textContent = action.instruction || "—";
      if (actionWhy) actionWhy.textContent = explanation.text || "—";
      var workout = data.workout || {};
      var workoutTitle = get("myDayWorkout", "myDayTrainingTitle");
      var planMeta = get("myDayPlanMeta", "myDayTrainingMeta");
      if (workoutTitle) workoutTitle.textContent = workout.has_workout ? "Trening zaplanowany" : "Dzień bez treningu";
      if (planMeta) planMeta.textContent = workout.plan
        ? ((workout.plan.source === "adaptive" ? "Plan adaptacyjny" : "Plan bazowy") + (workout.plan.version ? " · wersja " + workout.plan.version : ""))
        : (workout.message || "Brak metadanych planu");

      var session = workout.session || {};
      var pct = Math.max(0, Math.min(100, Number(session.completion_pct || 0)));
      var sessionProgress = get("myDaySessionProgress", "myDaySessionStatus");
      var sessionMeta = get("myDaySessionMeta", "myDaySessionFraction");
      var sessionBar = get("myDaySessionBar", "myDaySessionProgressBar");
      if (sessionProgress && sessionProgress.id === "myDaySessionProgress" && sessionProgress.querySelector) {
        sessionProgress.classList.remove("hidden");
      } else if (sessionProgress) {
        sessionProgress.textContent = Math.round(pct) + "%";
      }
      if (sessionMeta) sessionMeta.textContent = session.id
        ? (session.completed_sets || 0) + " / " + (session.planned_sets || 0) + " serii"
        : "Brak aktywnej sesji";
      if (sessionBar) sessionBar.style.width = pct + "%";

      var startLink = get("myDayStartLink", "myDayStart");
      var canStartTraining = Boolean((data.primary_action || {}).can_start || session.id);
      if (startLink) startLink.textContent = session.id ? "Wznów trening" : (workout.has_workout ? "Rozpocznij trening" : "Brak treningu");
      if (startLink && canStartTraining) {
        startLink.href = "/app/training/session-ui";
        startLink.removeAttribute("aria-disabled");
        startLink.classList.remove("btn-ghost");
      } else if (startLink) {
        startLink.removeAttribute("href");
        startLink.setAttribute("aria-disabled", "true");
        startLink.classList.add("btn-ghost");
      }

      var exerciseCount = document.getElementById("myDayExerciseCount");
      if (exerciseCount) exerciseCount.textContent = (workout.exercises || []).length + " ćwiczeń";
      if (!workout.has_workout) {
        exercisesEl.innerHTML = '<div style="padding:20px;color:var(--muted);text-align:center;">Brak zaplanowanego treningu na dziś.</div>';
        return;
      }

      exercisesEl.innerHTML = (workout.exercises || []).map(function (exercise, index) {
        var sets = Number(exercise.sets || 0);
        var reps = escapeHtml(exercise.reps || "—");
        var name = escapeHtml(exercise.exercise_name || exercise.name || ("Ćwiczenie " + (index + 1)));
        var weight = exercise.weight_kg != null ? escapeHtml(exercise.weight_kg + " kg") : "";
        return '<div class="item-card" style="cursor:default;">' +
          '<div class="item-card-head"><div class="item-card-title">' + (index + 1) + ". " + name + '</div><div class="tag">' + sets + " serie</div></div>" +
          '<div class="item-card-meta">' + reps + " powtórzeń" + (weight ? " · " + weight : "") + "</div></div>";
      }).join("");
    } catch (error) {
      if (requestId !== myDayLoadSequence) return;
      var statusEl = document.getElementById("myDayStatus");
      if (statusEl) {
        statusEl.className = "alert alert-warn";
        statusEl.textContent = "⚠️ " + error.message;
      }
      var errorWorkout = get("myDayWorkout", "myDayTrainingTitle");
      var errorMeta = get("myDayPlanMeta", "myDayTrainingMeta");
      if (errorWorkout) errorWorkout.textContent = "Nie udało się pobrać planu";
      if (errorMeta) errorMeta.textContent = "Spróbuj ponownie po chwili.";
      exercisesEl.innerHTML = '<div style="padding:20px;color:var(--muted);text-align:center;">Błąd ładowania danych.</div>';
    }
  };

  (function () {
  var originalShowTab = window.showTab;
  if (typeof originalShowTab !== "function" || originalShowTab.__evolveNutritionWrapped) return;
  function wrappedShowTab(tab) {
    var result = originalShowTab.apply(this, arguments);
    if (tab === "diet" && typeof window.loadEvolveNutrition === "function") {
      window.loadEvolveNutrition();
    }
    return result;
  }
  wrappedShowTab.__evolveNutritionWrapped = true;
  window.showTab = wrappedShowTab;
})();

  function injectGoalsShell() {
    if (document.getElementById("goalsSummary")) return;
    var content = document.querySelector(".content");
    var profile = document.getElementById("nav-profile");
    if (!content) return;
    if (profile && !document.getElementById("nav-goals")) {
      profile.insertAdjacentHTML("beforebegin",
        '<button class="nav-btn" id="nav-goals" data-tab="goals" onclick="showTab(\\'goals\\')">🎯<span class="nav-tooltip">Cele</span></button>');
    }
    var legacy = document.getElementById("tab-goals");
    if (legacy) { legacy.id = "tab-goals-legacy"; legacy.style.display = "none"; }
    var section =
      '<div class="tab-panel" id="tab-goals">' +
        '<div class="sec-head"><div><div style="font-family:\\'Syne\\',sans-serif;font-size:26px;font-weight:700;">Cele 🎯</div><div style="font-size:13px;color:var(--muted);margin-top:4px;">Twoje cele, mierzalny postęp i terminy w jednym miejscu.</div></div><button class="btn btn-primary btn-sm" onclick="openEvolveGoalForm()">+ Nowy cel</button></div>' +
        '<div id="goalsStatus" class="alert alert-hidden" style="margin-bottom:16px;"></div>' +
        '<div id="goalsSummary" class="grid-2" style="margin-bottom:16px;"></div>' +
        '<div id="goalForm" class="card" style="padding:20px;margin-bottom:16px;display:none;"></div>' +
        '<div id="goalsList"></div>' +
        '<div id="goalDetail" style="margin-top:16px;"></div>' +
      '</div>';
    content.insertAdjacentHTML("afterbegin", section);
  }

  var goalsLoadSequence = 0;

  function goalEscape(value) { return escapeHtml(value == null ? "" : value); }
  function goalStatusLabel(status) {
    return status === "active" ? "Aktywny" : status === "completed" ? "Ukończony" : status === "cancelled" ? "Anulowany" : "Zarchiwizowany";
  }
  function goalCard(goal, progress) {
    var pct = progress && progress.progress_pct != null ? Math.max(0, Math.min(100, Number(progress.progress_pct))) : null;
    var metric = progress && progress.metric ? progress.metric.unit : "";
    var current = progress && progress.current_value != null ? progress.current_value : "—";
    var target = goal.target_value != null ? goal.target_value : "—";
    var bar = pct == null ? '<div style="font-size:12px;color:var(--muted);">Brak danych pomiarowych</div>' :
      '<div style="height:7px;background:var(--border);border-radius:99px;overflow:hidden;margin-top:10px;"><div style="height:100%;width:'+pct+'%;background:var(--cyan);border-radius:99px;"></div></div>';
    return '<div class="card" style="padding:20px;margin-bottom:12px;">' +
      '<div class="item-card-head"><div><div class="item-card-title">'+goalEscape(goal.title)+'</div><div class="item-card-meta">'+goalEscape(goal.goal_type)+' · '+goalStatusLabel(goal.status)+'</div></div>' +
      '<div style="display:flex;gap:6px;flex-wrap:wrap;"><button class="btn btn-ghost btn-sm" onclick="loadEvolveGoalDetail(\\''+goal.id+'\\')">Szczegóły</button><button class="btn btn-ghost btn-sm" onclick="editEvolveGoal(\\''+goal.id+'\\')">Edytuj</button>' +
      (goal.status === "active" ? '<button class="btn btn-outline btn-sm" onclick="updateEvolveGoalStatus(\\''+goal.id+'\\',\\'completed\\')">Ukończ</button>' : '') +
      (goal.status !== "archived" ? '<button class="btn btn-ghost btn-sm" onclick="archiveEvolveGoal(\\''+goal.id+'\\')">Archiwizuj</button>' : '')+'</div></div>' +
      '<div style="margin-top:14px;display:flex;justify-content:space-between;gap:12px;font-size:13px;"><span>'+goalEscape(current)+' '+goalEscape(metric)+'</span><span>cel: '+goalEscape(target)+' '+goalEscape(metric)+'</span></div>'+bar+
      '<div style="margin-top:9px;font-size:12px;color:var(--muted);">'+(pct == null ? "Postęp oczekuje na dane." : "Postęp: "+pct+"%")+' · termin: '+goalEscape(goal.target_date || "bez terminu")+'</div></div>';
  }

  window.openEvolveGoalForm = function(existing) {
    var form = document.getElementById("goalForm");
    if (!form) return;
    var g = existing || {};
    form.style.display = "block";
    form.innerHTML =
      '<div style="font-weight:700;font-size:17px;margin-bottom:14px;">'+(existing ? "Edytuj cel" : "Nowy cel")+'</div>' +
      '<div class="grid-2">' +
      '<label>Tytuł<input id="goalTitle" class="input" maxlength="200" value="'+goalEscape(g.title)+'"></label>' +
      '<label>Typ<select id="goalType" class="input"><option value="performance">performance</option><option value="skill">skill</option><option value="strength">strength</option><option value="basketball">basketball</option><option value="body_composition">body_composition</option><option value="habit">habit</option><option value="custom">custom</option></select></label>' +
      '<label>Metryka<select id="goalMetric" class="input"><option value="">Brak metryki</option><option value="best_weight_kg">best_weight_kg</option><option value="best_reps_at_best_weight">best_reps_at_best_weight</option><option value="total_volume_kg">total_volume_kg</option><option value="sessions">sessions</option><option value="training_days">training_days</option><option value="average_rpe">average_rpe</option><option value="sport_skill_rating">sport_skill_rating</option><option value="sport_raw_pct">sport_raw_pct</option><option value="sport_drill_reps">sport_drill_reps</option></select></label>' +
      '<label>Ćwiczenie (opcjonalnie)<input id="goalExercise" class="input" placeholder="np. squat" value="'+goalEscape((g.metadata||{}).exercise_key)+'"></label>' +
      '<label>Wartość bazowa<input id="goalBaseline" class="input" type="number" step="any" value="'+goalEscape(g.baseline_value)+'"></label>' +
      '<label>Wartość docelowa<input id="goalTarget" class="input" type="number" step="any" value="'+goalEscape(g.target_value)+'"></label>' +
      '<label>Data rozpoczęcia<input id="goalStart" class="input" type="date" value="'+goalEscape(g.start_date)+'"></label>' +
      '<label>Termin<input id="goalDeadline" class="input" type="date" value="'+goalEscape(g.target_date)+'"></label></div>' +
      '<div style="margin-top:14px;display:flex;gap:8px;"><button class="btn btn-primary btn-sm" onclick="saveEvolveGoal('+(existing ? "'"+existing.id+"'" : "null")+')">Zapisz</button><button class="btn btn-ghost btn-sm" onclick="closeEvolveGoalForm()">Anuluj</button></div>';
    form._existingMetadata = Object.assign({}, g.metadata || {});
    if (existing) {
      document.getElementById("goalType").value = g.goal_type || "custom";
      document.getElementById("goalMetric").value = g.metric_key || "";
    }
  };
  window.closeEvolveGoalForm = function(){ var f=document.getElementById("goalForm"); if(f){f.style.display="none";f.innerHTML="";} };
  window.saveEvolveGoal = async function(id) {
    var token=localStorage.getItem("fitai_token"); if(!token) return;
    var metric=document.getElementById("goalMetric").value;
    var form=document.getElementById("goalForm");
    var baseMeta=(form && form._existingMetadata) ? Object.assign({}, form._existingMetadata) : {};
    var exKey=document.getElementById("goalExercise").value.trim();
    if (exKey) baseMeta.exercise_key = exKey;
    var payload={title:document.getElementById("goalTitle").value,goal_type:document.getElementById("goalType").value,metric_key:metric||null,start_date:document.getElementById("goalStart").value||null,target_date:document.getElementById("goalDeadline").value||null,baseline_value:document.getElementById("goalBaseline").value===""?null:Number(document.getElementById("goalBaseline").value),target_value:document.getElementById("goalTarget").value===""?null:Number(document.getElementById("goalTarget").value),metadata:baseMeta};
    var response=await fetch(id?"/app/goals/"+encodeURIComponent(id):"/app/goals",{method:id?"PATCH":"POST",headers:{"Authorization":"Bearer "+token,"Content-Type":"application/json"},body:JSON.stringify(payload)});
    var body=await response.json(); if(!response.ok){showEvolveGoalError(body.detail||"Nie udało się zapisać celu");return;} closeEvolveGoalForm(); loadEvolveGoals();
  };
  function showEvolveGoalError(message){var s=document.getElementById("goalsStatus");if(s){s.className="alert alert-warn";s.textContent="⚠️ "+message;}}
  async function goalFetch(path, options){var token=localStorage.getItem("fitai_token");if(!token) throw new Error("Zaloguj się, aby zarządzać celami.");var response=await fetch(path,Object.assign({headers:{"Authorization":"Bearer "+token},cache:"no-store"},options||{}));var body=await response.json();if(!response.ok)throw new Error(body.detail||"Nie udało się pobrać danych celów.");return body;}
  window.loadEvolveGoals = async function(){
    injectGoalsShell(); var id=++goalsLoadSequence; var list=document.getElementById("goalsList"), summary=document.getElementById("goalsSummary"), status=document.getElementById("goalsStatus");
    if(!list)return; if(status){status.className="alert alert-hidden";status.textContent="";} list.innerHTML='<div class="spinner"></div>';
    try{
      var data=await goalFetch("/app/goals"); if(id!==goalsLoadSequence)return;
      var goals=data.goals||[], active=goals.filter(function(g){return g.status==="active";}), done=goals.filter(function(g){return g.status==="completed";}), archived=goals.filter(function(g){return g.status==="archived";}), cancelled=goals.filter(function(g){return g.status==="cancelled";});
      summary.innerHTML=progressMetricCard("AKTYWNE",active.length,"cele") + progressMetricCard("UKOŃCZONE",done.length,"cele") + progressMetricCard("ARCHIWUM",archived.length,"cele") + progressMetricCard("Z TERMINEM",active.filter(function(g){return g.target_date;}).length,"aktywne") + progressMetricCard("MIERZALNE",active.filter(function(g){return g.metric_key;}).length,"aktywne");
      var progress=await Promise.all(active.map(function(g){return goalFetch("/app/goals/"+encodeURIComponent(g.id)+"/progress").catch(function(){return null;});}));
      list.innerHTML=(active.concat(done).concat(cancelled).concat(archived)).map(function(g){var p=progress[active.indexOf(g)];return goalCard(g,p);}).join("") || '<div class="card" style="padding:28px;text-align:center;color:var(--muted);">Brak celów. Utwórz pierwszy cel, aby rozpocząć.</div>';
    }catch(e){showEvolveGoalError(e.message);list.innerHTML='<div class="card" style="padding:28px;text-align:center;color:var(--muted);">Nie udało się załadować celów.</div>';}
  };
  window.editEvolveGoal = async function(id){ try { var g=await goalFetch("/app/goals/"+encodeURIComponent(id)); openEvolveGoalForm(g); document.getElementById("goalForm").scrollIntoView({behavior:"smooth",block:"nearest"}); } catch(e) { showEvolveGoalError(e.message); } };
  window.loadEvolveGoalDetail = async function(id){
    var detail=document.getElementById("goalDetail");if(!detail)return;detail.innerHTML='<div class="spinner"></div>';
    try{var g=await goalFetch("/app/goals/"+encodeURIComponent(id)),p=await goalFetch("/app/goals/"+encodeURIComponent(id)+"/progress");
      detail.innerHTML='<div class="card" style="padding:20px;"><div class="sec-head"><div><div style="font-weight:700;font-size:18px;">'+goalEscape(g.title)+'</div><div style="font-size:12px;color:var(--muted);">'+goalStatusLabel(g.status)+' · '+goalEscape(g.description||"")+'</div></div><button class="btn btn-ghost btn-sm" onclick="document.getElementById(\\'goalDetail\\').innerHTML=\\'\\'">Zamknij</button></div><div style="margin-top:14px;">Aktualnie: <b>'+goalEscape(p.current_value==null?"—":p.current_value)+'</b> · Cel: <b>'+goalEscape(p.target_value==null?"—":p.target_value)+'</b> · Postęp: <b>'+goalEscape(p.progress_pct==null?"—":p.progress_pct+"%")+'</b></div><div style="margin-top:8px;color:var(--muted);">Trend: '+goalEscape(p.trend||"—")+' · Ostatnia aktualizacja: '+goalEscape(p.last_updated||"—")+' · Termin: '+goalEscape(p.deadline||"—")+'</div></div>';
      detail.scrollIntoView({behavior:"smooth",block:"nearest"});
    }catch(e){detail.innerHTML='<div class="alert alert-warn">'+goalEscape(e.message)+'</div>';}
  };
  window.updateEvolveGoalStatus = async function(id,status){try{await goalFetch("/app/goals/"+encodeURIComponent(id),{method:"PATCH",headers:{"Authorization":"Bearer "+localStorage.getItem("fitai_token"),"Content-Type":"application/json"},body:JSON.stringify({status:status})});loadEvolveGoals();}catch(e){showEvolveGoalError(e.message);}};
  window.archiveEvolveGoal = async function(id){if(!confirm("Zarchiwizować ten cel?"))return;try{await goalFetch("/app/goals/"+encodeURIComponent(id),{method:"DELETE"});loadEvolveGoals();}catch(e){showEvolveGoalError(e.message);}};

  function injectProgressShell() {
    if (document.getElementById("tab-progress")) return;
    var content = document.querySelector(".content") || document.getElementById("mainContent");
    if (!content) return;
    var legacyPanel = document.getElementById("tab-progress") || document.getElementById("tab-postepy");
    if (legacyPanel) {
      legacyPanel.id = "tab-progress-legacy";
      legacyPanel.style.display = "none";
    }
    var section =
      '<div class="tab-panel hidden" id="tab-progress">' +
      '<div class="prog-shell">' +
      '<header class="prog-head">' +
      '<div class="prog-head-body">' +
      '<div style="font-family:\\'Syne\\',sans-serif;font-size:28px;font-weight:800;letter-spacing:-0.02em;">Postępy 📈</div>' +
      '<div style="font-size:14px;color:var(--muted);margin-top:6px;">Analiza wyników koszykarskich i treningów siłowych oparta na ukończonych sesjach.</div>' +
      '</div>' +
      '<div id="progUpdatedAt" class="prog-head-date">—</div>' +
      '</header>' +
      '<div id="progStatus" class="alert alert-hidden" style="margin-bottom:20px;"></div>' +
      '<nav class="prog-subtabs" role="group" aria-label="Podzakładki postępów koszykarskich">' +
      '<button class="prog-tab prog-tab-active" data-bball-tab="summary" onclick="switchBasketballProgressTab(\\'summary\\')">Podsumowanie</button>' +
      '<button class="prog-tab" data-bball-tab="shooting" onclick="switchBasketballProgressTab(\\'shooting\\')">Rzuty</button>' +
      '<button class="prog-tab" data-bball-tab="skills" onclick="switchBasketballProgressTab(\\'skills\\')">Umiejętności</button>' +
      '<button class="prog-tab" data-bball-tab="physical" onclick="switchBasketballProgressTab(\\'physical\\')">Przygotowanie fizyczne</button>' +
      '<button class="prog-tab" data-bball-tab="drills" onclick="switchBasketballProgressTab(\\'drills\\')">Drille</button>' +
      '<button class="prog-tab" data-bball-tab="comparison" onclick="switchBasketballProgressTab(\\'comparison\\')">Porównanie okresów</button>' +
      '</nav>' +
      '<div id="bball-progress-summary" class="prog-panel prog-panel-active">' +
      '<div id="progBasketballSummary"></div>' +
      '<div id="progStrengthSummary">' +
      '<div id="progStrengthKpi"></div>' +
      '<div id="progStrengthTrends"></div>' +
      '<div id="progStrengthRecords"></div>' +
      '<div id="progStrengthAdaptationVersion"></div>' +
      '<div id="progStrengthAdaptation"></div>' +
      '<div id="progStrengthExercises"></div>' +
      '<div id="progStrengthConsistency"></div>' +
      '<div id="progStrengthHistory"></div>' +
      '<div id="progStrengthSessionDetail"></div>' +
      '<div id="progStrengthExerciseDetail"></div>' +
      '</div>' +
      '</div>' +
      '<div id="bball-progress-shooting" class="prog-panel" style="display:none;"></div>' +
      '<div id="bball-progress-skills" class="prog-panel" style="display:none;"></div>' +
      '<div id="bball-progress-physical" class="prog-panel" style="display:none;"></div>' +
      '<div id="bball-progress-drills" class="prog-panel" style="display:none;"></div>' +
      '<div id="bball-progress-comparison" class="prog-panel" style="display:none;"></div>' +
      '</div>' +
      '</div>';
    var header = content.querySelector("header");
    if (header) {
      header.insertAdjacentHTML("afterend", section);
    } else {
      content.insertAdjacentHTML("afterbegin", section);
    }
  }

  // ─── SVG chart helpers ─────────────────────────────────────────────

  function progSparkline(points, width, height, color) {
    if (!points || points.length < 2) return '<div style="height:' + (height || 36) + 'px;"></div>';
    var values = points.map(function(p){ return Number(p.value || 0); });
    var max = Math.max.apply(null, values), min = Math.min.apply(null, values);
    var span = max - min || 1;
    var h = height || 36, w = width || 120, pad = 6;
    var coords = values.map(function(v, i) {
      var x = pad + (i * (w - 2 * pad) / Math.max(1, values.length - 1));
      var y = h - pad - ((v - min) / span * (h - 2 * pad));
      return x.toFixed(1) + "," + y.toFixed(1);
    }).join(" ");
    var first = coords.split(" ")[0];
    var last = coords.split(" ").pop();
    return '<svg viewBox="0 0 ' + w + ' ' + h + '" preserveAspectRatio="none" style="width:100%;height:' + h + 'px;display:block;" role="img" aria-label="Trend">' +
      '<polyline points="' + coords + '" fill="none" stroke="' + (color || "#00E5FF") + '" stroke-width="2" vector-effect="non-scaling-stroke"></polyline>' +
      '<circle cx="' + first.split(",")[0] + '" cy="' + first.split(",")[1] + '" r="3" fill="' + (color || "#00E5FF") + '" opacity="0.9"></circle>' +
      '<circle cx="' + last.split(",")[0] + '" cy="' + last.split(",")[1] + '" r="3" fill="' + (color || "#00E5FF") + '" opacity="0.9"></circle>' +
      '</svg>';
  }

  function progBarChart(items, width, height, color) {
    if (!items || items.length === 0) return '<div style="height:' + (height || 120) + 'px;"></div>';
    var max = Math.max.apply(null, items.map(function(it){ return Number(it.value || 0); })) || 1;
    var h = height || 120, w = width || 200, pad = 34, barW = 16, gap = 8;
    var bars = '';
    var c = color || "#00E5FF";
    for (var i = 0; i < items.length; i++) {
      var v = Number(items[i].value || 0);
      var barH = Math.max(4, (v / max) * (h - pad - 24));
      var x = pad + i * (barW + gap);
      var y = h - pad - barH;
      var label = items[i].label || "";
      bars += '<g><rect x="' + x + '" y="' + y + '" width="' + barW + '" height="' + barH + '" fill="' + c + '" opacity="0.85" rx="2"></rect><text x="' + (x + barW / 2) + '" y="' + (h - pad + 14) + '" text-anchor="middle" font-size="10" fill="var(--muted)">' + escapeHtml(label) + '</text><text x="' + (x + barW / 2) + '" y="' + (y - 6) + '" text-anchor="middle" font-size="10" fill="' + c + '" font-weight="700">' + v + '</text></g>';
    }
    return '<svg viewBox="0 0 ' + w + ' ' + h + '" preserveAspectRatio="none" style="width:100%;height:' + h + 'px;display:block;" role="img" aria-label="Wykres słupkowy">' + bars + '</svg>';
  }

  function progTrendChip(change, label) {
    var dir = change > 0 ? "up" : change < 0 ? "down" : "stable";
    var color = change > 0 ? "#10B981" : change < 0 ? "#F43F5E" : "#9AAABE";
    var arrow = change > 0 ? "▲" : change < 0 ? "▼" : "▬";
    return '<span class="prog-trend-chip prog-trend-' + dir + '" style="color:' + color + '">' +
      arrow + ' ' + (change >= 0 ? "+" : "") + change.toFixed(1) + ' ' + escapeHtml(label) + '</span>';
  }

  var progressLoadSequence = 0;

  function progressMetricCard(label, value, meta) {
    return '<div class="prog-kpi-card"><div class="prog-kpi-label">' + escapeHtml(label) + '</div><div class="prog-kpi-value">' + escapeHtml(value) + '</div><div class="prog-kpi-meta">' + escapeHtml(meta || "") + '</div></div>';
  }

  function progressTrendLabel(value) {
    return value === "up" ? "↗ rośnie" : value === "down" ? "↘ spada" : value === "stable" ? "→ stabilnie" : "• nowa baza";
  }

  function progressSparkline(points) {
    var values = (points || []).map(function(point){ return Number(point.best_weight_kg || 0); }).reverse();
    if (values.length < 2) return '<div style="height:4px;"></div>';
    var max = Math.max.apply(null, values), min = Math.min.apply(null, values);
    var span = max - min || 1;
    var coords = values.map(function(value, index) {
      var x = 4 + (index * 92 / Math.max(1, values.length - 1));
      var y = 28 - ((value - min) / span * 24);
      return x.toFixed(1) + "," + y.toFixed(1);
    }).join(" ");
    return '<svg viewBox="0 0 100 32" preserveAspectRatio="none" style="width:100%;height:38px;margin-top:8px;display:block;" aria-label="Trend ciężaru"><polyline points="' + coords + '" fill="none" stroke="currentColor" stroke-width="2" vector-effect="non-scaling-stroke"></polyline></svg>';
  }

  window.switchBasketballProgressTab = function (tab) {
    document.querySelectorAll(".prog-panel").forEach(function(panel) { panel.style.display = "none"; });
    document.querySelectorAll(".prog-tab").forEach(function(button) {
      button.classList.toggle("prog-tab-active", button.getAttribute("data-bball-tab") === tab);
    });
    var panel = document.getElementById("bball-progress-" + tab);
    if (panel) panel.style.display = "block";
  };

  window.loadBasketballProgressPanels = async function (options) {
    var token = localStorage.getItem("fitai_token");
    if (!token) return;
    var params = new URLSearchParams();
    if (options) {
      if (options.periodStart) params.set("period_start", options.periodStart);
      if (options.periodEnd) params.set("period_end", options.periodEnd);
      if (options.comparisonStart) params.set("comparison_start", options.comparisonStart);
      if (options.comparisonEnd) params.set("comparison_end", options.comparisonEnd);
    }
    try {
      var response = await fetch("/app/basketball/analytics" + (params.toString() ? "?" + params.toString() : ""), {
        headers: {Authorization: "Bearer " + token},
        cache: "no-store"
      });
      var data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Nie udało się pobrać analizy koszykarskiej.");
      renderBasketballProgressPanels(data);
    } catch (error) {
      ["progBasketballSummary","bball-progress-shooting","bball-progress-skills","bball-progress-physical","bball-progress-drills","bball-progress-comparison"].forEach(function(id) {
        var el = document.getElementById(id);
        if (el) el.innerHTML = '<div class="alert alert-warn">' + escapeHtml(error.message) + '</div>';
      });
    }
  };

  function basketballProgressMetric(label, value, detail) {
    return '<div class="prog-kpi-card prog-kpi-card-small"><div class="prog-kpi-label">' +
      escapeHtml(label) + '</div><div class="prog-kpi-value">' + escapeHtml(value) + '</div>' +
      '<div class="prog-kpi-meta">' + escapeHtml(detail || "") + '</div></div>';
  }

  function renderBasketballProgressPanels(data) {
    var summary = data.summary || {};
    var training = summary.training_shooting || {};
    var latest = summary.latest_game;
    var games = data.shooting && data.shooting.games || [];
    var gameShooting = data.shooting && data.shooting.game || {};
    var missing = [];
    if (!summary.game_observations) missing.push("wyniki meczów");
    if (!training.observations) missing.push("rzuty treningowe");
    if (!summary.measurement_observations) missing.push("pomiary fizyczne");
    if (!summary.drill_observations) missing.push("wyniki drillów");

    var el = document.getElementById("progBasketballSummary");
    if (!el) return;

    var playerPointGames = games.filter(function(g){ return g.points != null; });
    var avgPlayerPoints = playerPointGames.length > 0
      ? (playerPointGames.reduce(function(s, g){ return s + g.points; }, 0) / playerPointGames.length).toFixed(1)
      : "—";
    var kpiHtml = '<div class="prog-kpi-row">' +
      '<div class="prog-kpi-card">' +
      '<div class="prog-kpi-label">Ostatni mecz</div>' +
      '<div class="prog-kpi-value">' + (latest && (latest.own_score != null || latest.opponent_score != null) ? (latest.own_score == null ? "—" : latest.own_score) + ":" + (latest.opponent_score == null ? "—" : latest.opponent_score) : "—") + '</div>' +
      '<div class="prog-kpi-meta">' + (latest ? escapeHtml(latest.opponent) + " · " + latest.date : "Brak danych") + '</div>' +
      '</div>' +
      '<div class="prog-kpi-card">' +
      '<div class="prog-kpi-label">Mecze w okresie</div>' +
      '<div class="prog-kpi-value">' + (summary.game_observations || 0) + '</div>' +
      '<div class="prog-kpi-meta">' + data.range.start + " – " + data.range.end + '</div>' +
      '</div>' +
      '<div class="prog-kpi-card">' +
      '<div class="prog-kpi-label">Śr. punkty/mecz</div>' +
      '<div class="prog-kpi-value">' + avgPlayerPoints + '</div>' +
      '<div class="prog-kpi-meta">' + (playerPointGames.length > 0 ? ("Box Score · " + playerPointGames.length + " meczów") : "Brak danych zawodnika") + '</div>' +
      '</div>' +
      '<div class="prog-kpi-card">' +
      '<div class="prog-kpi-label">Wyniki drillów</div>' +
      '<div class="prog-kpi-value">' + (summary.drill_observations || 0) + '</div>' +
      '<div class="prog-kpi-meta">' + (training.observations ? ("obserwacje wyników · shot tracker: " + (training.attempts || 0) + " prób") : "obserwacje wyników") + '</div>' +
      '</div>' +
      '</div>' +
      '<div style="font-size:12px;color:var(--muted);margin-top:12px;line-height:1.5;">' +
      (missing.length ? "Brakuje jeszcze: " + escapeHtml(missing.join(", ")) + ". Brak danych nie jest wynikiem zerowym." : "Dane są dostępne z wielu źródeł.") +
      '</div>' +
      '<div class="prog-grid prog-grid-2" style="margin-top:20px;">';

    kpiHtml += '<div class="prog-col prog-col-left">';
    kpiHtml += '<div class="prog-card prog-card-wide">';
    kpiHtml += '<div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Przegląd wydajności</div><div style="font-size:12px;color:var(--muted);">Ostatnie wyniki i forma</div></div>';
    kpiHtml += '<div class="prog-card-body" id="progSummaryOverview"></div></div>';

    var pointsData = playerPointGames.slice().reverse().map(function(g){ return {value: g.points, label: g.date}; });
    kpiHtml += '<div class="prog-card prog-card-tall">';
    kpiHtml += '<div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Trendy punktów</div><div style="font-size:12px;color:var(--muted);">Punkty zawodnika w kolejnych meczach (Box Score)</div></div>';
    kpiHtml += '<div class="prog-card-body">';
    kpiHtml += pointsData.length >= 2 ? progSparkline(pointsData, null, 100, "#00E5FF") : '<div style="color:var(--muted);font-size:12px;text-align:center;padding-top:30px;">Brak wystarczających danych do wyznaczenia trendu.</div>';
    kpiHtml += '</div></div>';

    var shootData = ["two","three","free_throw"].map(function(key){
      var item = gameShooting[key] || {};
      return {value: item.pct, label: key === "two" ? "2 pkt" : key === "three" ? "3 pkt" : "Rzuty wolne"};
    }).filter(function(d){ return d.value != null; });
    kpiHtml += '<div class="prog-card prog-card-tall">';
    kpiHtml += '<div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Skuteczność rzutowa</div><div style="font-size:12px;color:var(--muted);">2 punkty, 3 punkty, rzuty wolne</div></div>';
    kpiHtml += '<div class="prog-card-body">';
    kpiHtml += shootData.length > 0 ? progBarChart(shootData, null, 160, "#7C3AED") : '<div style="color:var(--muted);font-size:12px;text-align:center;padding-top:50px;">Brak danych rzutowych z meczów.</div>';
    kpiHtml += '</div></div>';
    kpiHtml += '</div>';

    kpiHtml += '<div class="prog-col prog-col-right">';
    kpiHtml += '<div class="prog-card prog-card-tall">';
    kpiHtml += '<div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Rozwój umiejętności</div><div style="font-size:12px;color:var(--muted);">Rzut, ball handling, wykończenie, obrona</div></div>';
    kpiHtml += '<div class="prog-card-body" id="progSummarySkills"></div></div>';
    kpiHtml += '<div class="prog-card prog-card-tall">';
    kpiHtml += '<div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Przygotowanie fizyczne</div><div style="font-size:12px;color:var(--muted);">Pomiary wyskoku i zasięgu</div></div>';
    kpiHtml += '<div class="prog-card-body" id="progSummaryPhysical"></div></div>';
    kpiHtml += '<div class="prog-card prog-card-wide">';
    kpiHtml += '<div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Historia aktywności</div><div style="font-size:12px;color:var(--muted);">Ostatnie mecze i treningi</div></div>';
    kpiHtml += '<div class="prog-card-body" id="progSummaryActivity"></div></div>';
    kpiHtml += '</div>';
    kpiHtml += '</div>';
    el.innerHTML = kpiHtml;

    var skillsEl = document.getElementById("progSummarySkills");
    if (skillsEl) {
      skillsEl.innerHTML = '<div class="prog-grid prog-grid-2" style="margin-top:8px;">' + (data.skills || []).map(function(skill) {
        return '<div class="prog-card" style="padding:0;"><div class="prog-card-body" style="padding:16px;"><div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start;"><strong>' + escapeHtml(skill.name) + '</strong><span class="prog-tag prog-tag-' + (skill.sufficient ? "ok" : "low") + '">' + (skill.sufficient ? "Wystarczająca próba" : "Za mało danych") + '</span></div><div style="font-size:12px;color:var(--muted);margin-top:8px;">' + escapeHtml(skill.detail) + '</div><div style="font-size:11px;color:var(--muted);margin-top:6px;">' + skill.observations + ' obserwacji · bez arbitralnej oceny 1–10</div></div></div>';
      }).join("") + '</div>';
    }

    var physicalEl = document.getElementById("progSummaryPhysical");
    if (physicalEl) {
      var physical = data.physical || {};
      var latest = physical.latest;
      var physHtml = '';
      if (latest) {
        physHtml += '<div style="margin-bottom:12px;"><div style="font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:0.08em;">Ostatni pomiar: ' + latest.date + '</div><div style="display:flex;gap:16px;margin-top:6px;">';
        if (latest.standing_jump_height != null) physHtml += '<div style="flex:1;"><div style="font-size:10px;color:var(--muted);">Wyskok z miejsca</div><div style="font-size:18px;font-weight:700;">' + latest.standing_jump_height + ' cm</div></div>';
        if (latest.approach_jump_height != null) physHtml += '<div style="flex:1;"><div style="font-size:10px;color:var(--muted);">Wyskok z rozbiegu</div><div style="font-size:18px;font-weight:700;">' + latest.approach_jump_height + ' cm</div></div>';
        physHtml += '</div></div>';
      } else { physHtml += '<div style="color:var(--muted);font-size:12px;text-align:center;padding-top:20px;">Brak pomiarów fizycznych.</div>'; }
      physHtml += '<div style="margin-top:12px;font-size:11px;color:var(--muted);">Pomiary: ' + physical.observations + ' testów · bez fikcyjnych wyników</div>';
      physicalEl.innerHTML = physHtml;
    }

    var activityEl = document.getElementById("progSummaryActivity");
    if (activityEl) {
      var actHtml = '';
      if (games.length > 0) {
        actHtml += '<div style="margin-bottom:12px;"><strong style="font-size:12px;color:var(--muted);">Ostatnie mecze</strong></div>';
        actHtml += games.slice(0, 5).map(function(g) {
          var resultClass = g.result === "win" ? "prog-result-win" : g.result === "loss" ? "prog-result-loss" : "prog-result-draw";
          var resultText = g.result === "win" ? "Wygrana" : g.result === "loss" ? "Przegrana" : "Remis";
          return '<div class="prog-item" style="padding:10px 0;border-bottom:1px solid var(--border);"><div style="display:flex;justify-content:space-between;gap:8px;"><div style="min-width:0;"><div style="font-weight:700;">' + escapeHtml(g.opponent) + '</div><div style="font-size:11px;color:var(--muted);">' + g.date + '</div></div><div class="prog-score ' + resultClass + '">' + (g.own_score || "—") + ":" + (g.opponent_score || "—") + '</div><span class="prog-tag prog-tag-' + g.result + '">' + resultText + '</span></div></div>';
        }).join("");
      } else { actHtml += '<div style="color:var(--muted);font-size:12px;text-align:center;padding-top:20px;">Brak zapisanych meczów.</div>'; }
      activityEl.innerHTML = actHtml;
    }

    var shootEl = document.getElementById("bball-progress-shooting");
    if (shootEl) {
      var shootHtml = '<div class="prog-kpi-row prog-kpi-row-compact" style="margin-bottom:20px;">' +
        ['two','three','free_throw'].map(function(key){
          var label = key === "two" ? "Rzuty za 2" : key === "three" ? "Rzuty za 3" : "Rzuty wolne";
          var item = gameShooting[key] || {};
          return '<div class="prog-kpi-card prog-kpi-card-small"><div class="prog-kpi-label">' + label + '</div><div class="prog-kpi-value">' + (item.pct == null ? "—" : item.pct + "%") + '</div><div class="prog-kpi-meta">' + (item.made || 0) + "/" + (item.attempts || 0) + " · Box Score" + '</div></div>';
        }).join("") +
        '<div class="prog-kpi-card prog-kpi-card-small"><div class="prog-kpi-label">Treningowy shot tracker</div><div class="prog-kpi-value">' + (training.pct == null ? "—" : training.pct + "%") + '</div><div class="prog-kpi-meta">' + training.attempts + " prób · " + (training.observations || 0) + " obserwacji" + '</div></div>' +
        '</div>';
      shootHtml += '<div class="prog-grid prog-grid-2" style="margin-bottom:20px;">';
      shootHtml += '<div class="prog-col prog-col-left">';
      shootHtml += '<div class="prog-card prog-card-tall"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Skuteczność w meczach</div><div style="font-size:12px;color:var(--muted);">2P, 3P, FT — trafienia i próby</div></div><div class="prog-card-body">';
      shootHtml += shootData.length > 0 ? progBarChart(shootData, null, 200, "#00E5FF") : '<div style="color:var(--muted);font-size:12px;text-align:center;padding-top:60px;">Brak danych rzutowych z meczów.</div>';
      shootHtml += '</div></div>';
      var zoneData = (training.zones || []).filter(function(z){ return z.pct != null; }).map(function(z){ return {value: z.pct, label: z.zone || "nieokreślona"}; });
      shootHtml += '<div class="prog-card prog-card-tall"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Skuteczność treningowa</div><div style="font-size:12px;color:var(--muted);">Strefy rzutowe z shot trackera</div></div><div class="prog-card-body">';
      shootHtml += zoneData.length > 0 ? progBarChart(zoneData, null, 200, "#7C3AED") : '<div style="color:var(--muted);font-size:12px;text-align:center;padding-top:60px;">Brak danych treningowych rzutów.</div>';
      shootHtml += '</div></div>';
      shootHtml += '</div>';
      shootHtml += '<div class="prog-col prog-col-right">';
      shootHtml += '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Historia rzutów meczowych</div><div style="font-size:12px;color:var(--muted);">Kolejne mecze z detalami Box Score</div></div><div class="prog-card-body" id="progShootHistory"></div></div>';
      shootHtml += '</div></div>';
      shootEl.innerHTML = shootHtml;

      var shootHistoryEl = document.getElementById("progShootHistory");
      if (shootHistoryEl) {
        if (games.length > 0) {
          shootHistoryEl.innerHTML = games.map(function(g) {
            return '<div class="prog-item" style="padding:10px 0;border-bottom:1px solid var(--border);"><div style="display:flex;justify-content:space-between;gap:8px;"><div style="min-width:0;"><div style="font-weight:700;">' + escapeHtml(g.opponent) + '</div><div style="font-size:11px;color:var(--muted);">' + g.date + " · " + (g.own_score || "—") + ":" + (g.opponent_score || "—") + '</div></div><div style="text-align:right;"><div style="font-size:11px;color:var(--muted);">Box Score</div></div></div></div>';
          }).join("");
        } else { shootHistoryEl.innerHTML = '<div style="color:var(--muted);font-size:12px;text-align:center;padding-top:30px;">Brak zapisanych meczów.</div>'; }
      }
    }

    var skillsPanelEl = document.getElementById("bball-progress-skills");
    if (skillsPanelEl) {
      skillsPanelEl.innerHTML = '<div class="prog-grid prog-grid-2">' + (data.skills || []).map(function(skill) {
        return '<div class="prog-card"><div class="prog-card-body" style="padding:16px;"><div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start;"><strong>' + escapeHtml(skill.name) + '</strong><span class="prog-tag prog-tag-' + (skill.sufficient ? "ok" : "low") + '">' + (skill.sufficient ? "Wystarczająca próba" : "Za mało danych") + '</span></div><div style="font-size:12px;color:var(--muted);margin-top:8px;">' + escapeHtml(skill.detail) + '</div><div style="font-size:11px;color:var(--muted);margin-top:6px;">' + skill.observations + ' obserwacji · bez arbitralnej oceny 1–10</div></div></div>';
      }).join("") + '</div>';
    }

    var physicalPanelEl = document.getElementById("bball-progress-physical");
    if (physicalPanelEl) {
      var physical = data.physical || {};
      var rows = (physical.history || []).map(function(row) {
        return '<tr><td>' + escapeHtml(row.date) + '</td><td>' + (row.standing_reach == null ? "—" : row.standing_reach + " cm") + '</td><td>' +
          (row.standing_jump_reach == null ? "—" : row.standing_jump_reach + " cm") + '</td><td>' +
          (row.standing_jump_height == null ? "—" : row.standing_jump_height + " cm") + '</td><td>' +
          (row.approach_jump_reach == null ? "—" : row.approach_jump_reach + " cm") + '</td><td>' +
          (row.approach_jump_height == null ? "—" : row.approach_jump_height + " cm") + '</td></tr>';
      }).join("");
      var physHtml = '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Historia pomiarów</div><div style="font-size:12px;color:var(--muted);">Zasięg stojąc, wyskok z miejsca i z rozbiegu</div></div><div class="prog-card-body">';
      if (rows) {
        physHtml += '<table class="prog-table" style="width:100%;margin-top:12px;font-size:12px;border-collapse:collapse;"><thead><tr><th>Data</th><th>Zasięg stojąc</th><th>Reach: miejsce</th><th>Wyskok: miejsce</th><th>Reach: rozbieg</th><th>Wyskok: rozbieg</th></tr></thead><tbody>' + rows + '</tbody></table>';
        physHtml += '<div style="font-size:11px;color:var(--muted);margin-top:8px;">* Wyliczone jako różnica reachu wyskokowego i zasięgu stojąc z tego samego testu.</div>';
      } else { physHtml += '<div style="font-size:12px;color:var(--muted);margin-top:20px;text-align:center;">Brak pomiarów. EVOLVE nie dodaje fikcyjnych testów ani wyników.</div>'; }
      physHtml += '</div></div>';

      var sjhData = physical.history.filter(function(r){ return r.standing_jump_height != null; }).map(function(r){ return {value: r.standing_jump_height, label: r.date}; });
      var ajhData = physical.history.filter(function(r){ return r.approach_jump_height != null; }).map(function(r){ return {value: r.approach_jump_height, label: r.date}; });
      var sjrData = physical.history.filter(function(r){ return r.standing_jump_reach != null; }).map(function(r){ return {value: r.standing_jump_reach, label: r.date}; });
      var ajrData = physical.history.filter(function(r){ return r.approach_jump_reach != null; }).map(function(r){ return {value: r.approach_jump_reach, label: r.date}; });

      physHtml += '<div class="prog-grid prog-grid-2" style="margin-top:16px;">';
      physHtml += '<div class="prog-col prog-col-left">';
      physHtml += '<div class="prog-card prog-card-tall"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Wyskok z miejsca</div><div style="font-size:12px;color:var(--muted);">Historia zmian w cm</div></div><div class="prog-card-body">';
      physHtml += sjhData.length > 0 ? progSparkline(sjhData, null, 100, "#00E5FF") : '<div style="color:var(--muted);font-size:12px;text-align:center;padding-top:30px;">Brak danych.</div>';
      physHtml += '</div></div>';
      physHtml += '<div class="prog-card prog-card-tall"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Wyskok z rozbiegu</div><div style="font-size:12px;color:var(--muted);">Historia zmian w cm</div></div><div class="prog-card-body">';
      physHtml += ajhData.length > 0 ? progSparkline(ajhData, null, 100, "#00E5FF") : '<div style="color:var(--muted);font-size:12px;text-align:center;padding-top:30px;">Brak danych.</div>';
      physHtml += '</div></div>';
      physHtml += '</div>';
      physHtml += '<div class="prog-col prog-col-right">';
      physHtml += '<div class="prog-card prog-card-tall"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Reach: z miejsca</div><div style="font-size:12px;color:var(--muted);">Zasięg wyskokowy z miejsca</div></div><div class="prog-card-body">';
      physHtml += sjrData.length > 0 ? progSparkline(sjrData, null, 100, "#7C3AED") : '<div style="color:var(--muted);font-size:12px;text-align:center;padding-top:30px;">Brak danych.</div>';
      physHtml += '</div></div>';
      physHtml += '<div class="prog-card prog-card-tall"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Reach: z rozbiegu</div><div style="font-size:12px;color:var(--muted);">Zasięg wyskokowy z rozbiegu</div></div><div class="prog-card-body">';
      physHtml += ajrData.length > 0 ? progSparkline(ajrData, null, 100, "#7C3AED") : '<div style="color:var(--muted);font-size:12px;text-align:center;padding-top:30px;">Brak danych.</div>';
      physHtml += '</div></div>';
      physHtml += '</div></div>';
      physicalPanelEl.innerHTML = physHtml;
    }

    var drillsPanelEl = document.getElementById("bball-progress-drills");
    if (drillsPanelEl) {
      var drills = (data.drills && data.drills.drills) || [];
      var drillsHtml = '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Historia wykonanych drillów</div><div style="font-size:12px;color:var(--muted);">Wyniki ćwiczeń koszykarskich powiązane z katalogiem</div></div><div class="prog-card-body" style="padding:0;">';
      if (drills.length) {
        drillsHtml += drills.map(function(drill) {
          var latest = drill.history[drill.history.length - 1] || {};
          var result;
          if (typeof window._formatBasketballAttemptSummary === "function") {
            result = window._formatBasketballAttemptSummary({
              result_type: latest.result_type || drill.result_type,
              made: latest.success_count,
              attempts: latest.total_attempts,
              errors: latest.errors,
              time_seconds: latest.time_seconds,
              distance_meters: latest.distance_meters,
              duration_seconds: latest.duration_seconds,
              value: latest.value,
              unit: latest.unit,
              rpe: latest.rpe,
              metrics: latest.metrics || {}
            });
          } else {
            result = latest.accuracy_pct != null ? latest.accuracy_pct + "%" : (latest.time_seconds != null ? latest.time_seconds + " s" : (latest.value != null ? latest.value + (latest.unit ? " " + latest.unit : "") : "Brak standaryzowanego wyniku"));
          }
          var sourceLabel = (drill.sources && drill.sources.length) ? (" · źródła: " + drill.sources.join(", ")) : "";
          return '<div class="prog-item" style="padding:12px;border-bottom:1px solid var(--border);"><div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start;"><div style="min-width:0;"><div style="font-weight:700;">' + escapeHtml(drill.name) + '</div><div style="font-size:11px;color:var(--muted);margin-top:2px;">' + escapeHtml(drill.category) + ' · ' + drill.observations + ' wykonanie/a' + escapeHtml(sourceLabel) + '</div></div><div style="text-align:right;"><div style="font-size:13px;font-weight:700;">' + escapeHtml(result) + '</div><span class="prog-tag prog-tag-' + (drill.sufficient ? "ok" : "low") + '" style="margin-top:4px;display:inline-block;">' + (drill.sufficient ? "wystarczająca próba" : "mała próba") + '</span></div></div></div>';
        }).join("");
      } else { drillsHtml += '<div style="font-size:12px;color:var(--muted);margin-top:20px;text-align:center;">Brak wykonanych drillów. Nie pokazujemy pustych wykresów ani wymyślonych trendów.</div>'; }
      drillsHtml += '</div></div>';
      drillsPanelEl.innerHTML = drillsHtml;
    }

    renderBasketballComparisonPanel(data);
  }

  function renderBasketballComparisonPanel(data) {
    var panel = document.getElementById("bball-progress-comparison");
    var comparison = data.comparison;
    panel.innerHTML = '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Porównanie okresów</div><div style="font-size:12px;color:var(--muted);margin-top:4px;">Domyślnie: ostatnie 30 dni vs poprzednie 30 dni.</div></div><div class="prog-card-body" style="padding:0;"><button class="btn btn-outline btn-sm" style="margin-bottom:16px;" onclick="loadBasketballProgressComparison()">Porównaj ostatnie 30 dni</button><div id="basketballComparisonResult" style="margin-top:12px;"></div></div></div>';
    if (comparison) {
      renderBasketballComparisonResult(comparison);
    }
  }

  window.loadBasketballProgressComparison = function () {
    var today = new Date();
    var end = today.toISOString().slice(0,10);
    var refStartDate = new Date(today); refStartDate.setDate(refStartDate.getDate() - 29);
    var previousEndDate = new Date(refStartDate); previousEndDate.setDate(previousEndDate.getDate() - 1);
    var previousStartDate = new Date(previousEndDate); previousStartDate.setDate(previousStartDate.getDate() - 29);
    loadBasketballProgressPanels({
      periodStart: refStartDate.toISOString().slice(0,10),
      periodEnd: end,
      comparisonStart: previousStartDate.toISOString().slice(0,10),
      comparisonEnd: previousEndDate.toISOString().slice(0,10)
    });
  };

  function renderBasketballComparisonResult(comparison) {
    var el = document.getElementById("basketballComparisonResult");
    if (!el) return;
    var ref = comparison.reference_training || {};
    var previous = comparison.training || {};
    var delta = ref.pct == null || previous.pct == null ? null : (ref.pct - previous.pct).toFixed(1);
    var sufficient = (ref.observations || 0) >= 3 && (previous.observations || 0) >= 3;
    var gameLabels = {two:'Rzuty za 2',three:'Rzuty za 3',free_throw:'Rzuty wolne'};
    var gameMetrics = ["two","three","free_throw"].map(function(key) {
      var oldValue = (comparison.game_shooting || {})[key] || {};
      var newValue = (comparison.reference_game_shooting || {})[key] || {};
      if (oldValue.pct == null || newValue.pct == null) return "";
      var change = (newValue.pct - oldValue.pct).toFixed(1);
      return basketballProgressMetric(gameLabels[key], (change >= 0 ? "+" : "") + change + " pkt proc.",
        "Mecze: " + comparison.game_observations + " → " + comparison.reference_game_observations +
        " · próby " + oldValue.attempts + " → " + newValue.attempts);
    }).join("");
    var drillMetrics = (comparison.drills || []).map(function(item) {
      var change = item.change;
      var color = change >= 0 ? "#10B981" : "#F43F5E";
      var sign = change >= 0 ? "+" : "";
      return '<div class="prog-item">' +
        '<div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start;">' +
        '<div style="min-width:0;">' +
        '<div style="font-weight:700;">' + escapeHtml(item.name) + ' · ' + escapeHtml(item.label) + '</div>' +
        '<div style="font-size:11px;color:var(--muted);margin-top:2px;">' +
        escapeHtml(item.source) + ' · obserwacje ' + item.previous_observations + ' → ' +
        item.reference_observations + ' · ' + (item.sufficient ? 'próba wystarczająca' : 'mała próba') +
        '</div></div>' +
        '<div style="text-align:right;">' +
        '<div style="font-size:13px;font-weight:700;color:' + color + '">' +
        sign + change + ' ' + escapeHtml(item.unit) +
        '</div></div></div></div>';
    }).join("");
    var measurementMetrics = (comparison.measurements || []).map(function(item) {
      var change = item.change;
      var color = change >= 0 ? "#10B981" : "#F43F5E";
      var sign = change >= 0 ? "+" : "";
      return '<div class="prog-item">' +
        '<div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start;">' +
        '<div style="min-width:0;">' +
        '<div style="font-weight:700;">' + escapeHtml(item.label) + '</div>' +
        '<div style="font-size:11px;color:var(--muted);margin-top:2px;">pomiary ' + item.previous_observations + ' → ' +
        item.reference_observations + ' · porównano ostatni pomiar z każdego okresu</div></div>' +
        '<div style="text-align:right;">' +
        '<div style="font-size:13px;font-weight:700;color:' + color + '">' +
        sign + change + ' ' + escapeHtml(item.unit) +
        '</div></div></div></div>';
    }).join("");
    el.innerHTML = (gameMetrics ? '<div class="prog-kpi-row prog-kpi-row-compact" style="margin-bottom:16px;">' + gameMetrics + '</div>' : "") +
      '<div class="prog-grid prog-grid-2" style="margin-bottom:16px;">' +
      '<div class="prog-kpi-card prog-kpi-card-small"><div class="prog-kpi-label">PORÓWNANY OKRES</div><div class="prog-kpi-value">' + (ref.pct == null ? "Brak danych" : ref.pct + "%") + '</div><div class="prog-kpi-meta">' + (ref.observations || 0) + " obserwacji · " + (ref.attempts || 0) + " prób" + '</div></div>' +
      '<div class="prog-kpi-card prog-kpi-card-small"><div class="prog-kpi-label">POPRZEDNI OKRES</div><div class="prog-kpi-value">' + (previous.pct == null ? "Brak danych" : previous.pct + "%") + '</div><div class="prog-kpi-meta">' + (previous.observations || 0) + " obserwacji · " + (previous.attempts || 0) + " prób" + '</div></div>' +
      '</div>' +
      '<div class="prog-card" style="padding:16px;margin-top:12px;"><strong>' + (delta == null ? "Brak porównywalnych danych." : "Zmiana: " + (delta >= 0 ? "+" : "") + delta + " pkt proc.") + '</strong><div style="font-size:12px;color:var(--muted);margin-top:6px;">' + (sufficient ? "Próba ma co najmniej 3 obserwacje w każdym okresie, ale wniosek pozostaje ostrożny." : "Próba jest za mała do mocnego wniosku o progresie.") + '</div></div>' +
      '<div style="margin-top:14px;"><strong>Porównywalne wyniki drillów</strong>' + (drillMetrics || '<div style="font-size:12px;color:var(--muted);margin-top:6px;">Brak tego samego drilla i metryki w obu okresach.</div>') + '</div>' +
      '<div style="margin-top:14px;"><strong>Porównywalne pomiary</strong>' + (measurementMetrics || '<div style="font-size:12px;color:var(--muted);margin-top:6px;">Brak tego samego typu pomiaru w obu okresach.</div>') + '</div>';
  }

  window.loadEvolveProgress = async function () {
    injectProgressShell();
    var requestId = ++progressLoadSequence;
    var token = localStorage.getItem("fitai_token");
    var status = document.getElementById("progStatus");
    if (!token) {
      if (status) { status.className = "alert alert-warn"; status.textContent = "Zaloguj się, aby zobaczyć swoje postępy."; }
      return;
    }
    ["progStrengthKpi","progStrengthTrends","progStrengthRecords","progStrengthAdaptation","progStrengthExercises","progStrengthConsistency","progStrengthHistory","progBasketballSummary","bball-progress-shooting","bball-progress-skills","bball-progress-physical","bball-progress-drills","bball-progress-comparison"].forEach(function(id) {
      var el=document.getElementById(id); if(el) el.innerHTML='<div class="spinner"></div>';
    });
    var strengthDone = false;
    var basketballDone = false;
    var loadBasketball = async function() {
      try {
        if (typeof window.loadBasketballProgressPanels === "function") await window.loadBasketballProgressPanels();
      } catch (e) {
        // loadBasketballProgressPanels handles its own error UI
      } finally {
        basketballDone = true;
        if (strengthDone && status) { status.className = "alert alert-hidden"; status.textContent = ""; }
      }
    };
    try {
      var headers = {Authorization: "Bearer " + token};
      var results = await Promise.all([
        fetch("/app/training/progress?limit=12", {headers:headers, cache:"no-store"}),
        fetch("/app/training/progress/trends?limit=12", {headers:headers, cache:"no-store"}),
        fetch("/app/training/progress/records?limit=52", {headers:headers, cache:"no-store"}),
        fetch("/app/training/progress/consistency?limit=52", {headers:headers, cache:"no-store"}),
        fetch("/app/training/sessions/history?limit=12", {headers:headers, cache:"no-store"}),
        fetch("/app/training/adaptive/next-effective-preview", {headers:headers, cache:"no-store"})
      ]);
      var data = await Promise.all(results.map(function(response) { return response.json().then(function(body){ return {response:response, body:body}; }); }));
      if (requestId !== progressLoadSequence) return;
      var failed = data.find(function(item){ return !item.response.ok; });
      if (failed) throw new Error(failed.body.detail || "Nie udało się pobrać danych postępów");
      var progress=data[0].body, trends=data[1].body, records=data[2].body, consistency=data[3].body, history=data[4].body, adaptation=data[5].body;
      document.getElementById("progUpdatedAt").textContent = new Date().toLocaleTimeString("pl-PL",{hour:"2-digit",minute:"2-digit"});
      document.getElementById("progStrengthKpi").innerHTML =
        '<div class="prog-kpi-row">' +
        progressMetricCard("SESJE", progress.period_sessions, "ukończone") +
        progressMetricCard("SERIE", progress.total_completed_sets, "ukończone") +
        progressMetricCard("WOLUMEN", progress.total_volume_kg + " kg", "łącznie") +
        progressMetricCard("ŚR. WYKONANIA", progress.average_session_completion_pct + "%", "na sesję") +
        '</div>';

      document.getElementById("progStrengthTrends").innerHTML = '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Trendy ćwiczeń</div><div style="font-size:12px;color:var(--muted);">ostatnia sesja vs baza</div></div><div class="prog-card-body" style="padding:0;">' + (trends.exercises || []).map(function(item) {
        var wc=item.weight.change_pct == null ? "—" : (item.weight.change_pct > 0 ? "+" : "") + item.weight.change_pct + "%";
        return '<button class="prog-item" style="padding:12px;border-bottom:1px solid var(--border);" onclick="loadEvolveProgressExercise(\\'' + encodeURIComponent(item.exercise_key) + '\\')"><div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start;"><div style="min-width:0;"><div style="font-weight:700;">' + escapeHtml(item.exercise_name) + '</div><div style="font-size:11px;color:var(--muted);margin-top:2px;">' + item.sessions + ' sesji</div></div><div style="text-align:right;"><div style="font-size:11px;color:var(--muted);">Ciężar ' + progressTrendLabel(item.weight.trend) + ' (' + wc + ')</div><div style="font-size:11px;color:var(--muted);">Wolumen ' + progressTrendLabel(item.volume.trend) + ' · RPE ' + progressTrendLabel(item.rpe.trend) + '</div></div></div></button>' + (item.history && item.history.length >= 2 ? '<div style="margin-top:8px;">' + progSparkline(item.history, null, 32, "#00E5FF") + '</div>' : '');
      }).join("") + '</div></div>' || '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Trendy ćwiczeń</div><div style="font-size:12px;color:var(--muted);">ostatnia sesja vs baza</div></div><div class="prog-card-body" style="padding:0;"><div style="color:var(--muted);font-size:12px;text-align:center;padding-top:20px;">Brak danych do wyznaczenia trendów.</div></div></div>';

      document.getElementById("progStrengthRecords").innerHTML = '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Rekordy osobiste</div></div><div class="prog-card-body" style="padding:0;">' + (records.exercises || []).map(function(item) {
        return '<div class="prog-item" style="padding:12px;border-bottom:1px solid var(--border);"><div style="display:flex;justify-content:space-between;gap:8px;"><div style="min-width:0;"><div style="font-weight:700;">' + escapeHtml(item.exercise_name) + '</div></div><div style="text-align:right;"><div style="font-size:12px;font-weight:700;">🏋️ ' + item.best_weight.value_kg + ' kg</div><div style="font-size:11px;color:var(--muted);">🔁 ' + item.best_reps.value + ' powt. · 📦 ' + item.best_session_volume.value_kg + ' kg/sesję</div></div></div></div>';
      }).join("") + '</div></div>' || '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Rekordy osobiste</div></div><div class="prog-card-body" style="padding:0;"><div style="color:var(--muted);font-size:12px;text-align:center;padding-top:20px;">Brak rekordów.</div></div></div>';

      var adaptationSummary = adaptation.summary || {};
      var adaptationCounts = Object.keys(adaptationSummary).map(function(key) {
        return escapeHtml(key) + ": " + escapeHtml(adaptationSummary[key]);
      }).join(" · ");
      var adaptationAction = !adaptation.has_data
        ? '<div style="color:var(--muted);padding:16px;">Ukończ trening, aby EVOLVE mógł zaproponować kolejny krok.</div>'
        : '<div style="display:flex;justify-content:space-between;gap:12px;align-items:center;flex-wrap:wrap;padding:16px;"><div><div style="font-weight:700;">' + (adaptation.unchanged ? "Brak nowej zmiany planu" : "Gotowa propozycja adaptacji") + '</div><div style="font-size:12px;color:var(--muted);margin-top:4px;">' + adaptationCounts + '</div></div><button class="btn btn-primary btn-sm" onclick="applyEvolveAdaptation()" ' + (adaptation.unchanged ? 'disabled' : '') + '>' + (adaptation.unchanged ? "Już zastosowano" : "Zastosuj zmianę") + '</button></div>';
      document.getElementById("progStrengthAdaptationVersion").textContent = adaptation.has_data ? "wersja " + adaptation.proposed_version : "brak propozycji";
      document.getElementById("progStrengthAdaptation").innerHTML = '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Adaptacja planu</div></div><div class="prog-card-body">' + adaptationAction + (adaptation.source_session_ids && adaptation.source_session_ids.length ? '<div style="font-size:11px;color:var(--muted);margin-top:10px;">Źródłowe sesje: ' + adaptation.source_session_ids.map(escapeHtml).join(", ") + '</div>' : '') + '</div></div>';

      document.getElementById("progStrengthExercises").innerHTML = '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Ćwiczenia</div><div style="font-size:12px;color:var(--muted);">kliknij, aby zobaczyć szczegóły</div></div><div class="prog-card-body" style="padding:0;">' + (progress.exercises || []).map(function(item) {
        return '<button class="prog-item" style="padding:12px;border-bottom:1px solid var(--border);" onclick="loadEvolveProgressExercise(\\'' + encodeURIComponent(item.exercise_key) + '\\')"><div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start;"><div style="min-width:0;"><div style="font-weight:700;">' + escapeHtml(item.exercise_name) + '</div><div style="font-size:11px;color:var(--muted);margin-top:2px;">' + item.sessions + ' sesji</div></div><div style="text-align:right;"><div style="font-size:11px;color:var(--muted);">' + item.total_volume_kg + ' kg wolumenu</div><div style="font-size:11px;color:var(--muted);">rekord ' + item.best_weight_kg + ' kg · śr. RPE ' + (item.average_rpe == null ? '—' : item.average_rpe) + '</div></div></div></button>';
      }).join("") + '</div></div>' || '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Ćwiczenia</div></div><div class="prog-card-body" style="padding:0;"><div style="color:var(--muted);font-size:12px;text-align:center;padding-top:20px;">Brak ukończonych danych treningowych.</div></div></div>';

      document.getElementById("progStrengthConsistency").innerHTML =
        '<div class="prog-kpi-row">' +
        progressMetricCard("DNI TRENINGOWE", consistency.training_days, "w analizowanym okresie") +
        progressMetricCard("SESJE / TYDZ.", consistency.average_sessions_per_week, "średnia") +
        progressMetricCard("BIEŻĄCA SERIA", consistency.current_streak_days + " dni", "kolejne dni treningowe") +
        progressMetricCard("NAJDŁUŻSZA SERIA", consistency.longest_streak_days + " dni", "kolejne dni treningowe") +
        '</div>';

      document.getElementById("progStrengthHistory").innerHTML = '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Historia sesji</div></div><div class="prog-card-body" style="padding:0;">' + (history.sessions || []).map(function(item) {
        return '<button class="prog-item" style="padding:12px;border-bottom:1px solid var(--border);" onclick="loadEvolveSessionDetail(\\'' + item.session_id + '\\')"><div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start;"><div style="min-width:0;"><div style="font-weight:700;">' + escapeHtml(item.session_date) + '</div><div style="font-size:11px;color:var(--muted);margin-top:2px;">' + item.completed_sets + '/' + item.planned_sets + ' serii · ' + item.exercise_count + ' ćwiczeń' + (item.final_rpe != null ? ' · RPE ' + item.final_rpe : '') + '</div></div><div style="text-align:right;"><div style="font-size:13px;font-weight:700;">' + item.completion_pct + '%</div></div></div></button>';
      }).join("") + '</div></div>' || '<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;font-size:16px;">Historia sesji</div></div><div class="prog-card-body" style="padding:0;"><div style="color:var(--muted);font-size:12px;text-align:center;padding-top:20px;">Brak ukończonych sesji.</div></div></div>';
      strengthDone = true;
      if (basketballDone && status) { status.className = "alert alert-hidden"; status.textContent = ""; }
    } catch (error) {
      if (requestId !== progressLoadSequence) return;
      strengthDone = true;
      if (basketballDone && status) { status.className = "alert alert-hidden"; status.textContent = ""; }
      if (status) { status.className = "alert alert-warn"; status.textContent = "⚠️ " + error.message; }
      // Clear strength spinners on error
      ["progStrengthKpi","progStrengthTrends","progStrengthRecords","progStrengthAdaptation","progStrengthExercises","progStrengthConsistency","progStrengthHistory"].forEach(function(id) {
        var el=document.getElementById(id); if(el && el.querySelector('.spinner')) el.innerHTML='<div class="alert alert-warn">' + escapeHtml(error.message) + '</div>';
      });
    }
    loadBasketball();
  };

  window.applyEvolveAdaptation = async function () {
    var token = localStorage.getItem("fitai_token");
    var target = document.getElementById("progStrengthAdaptation");
    if (!token || !target) return;
    target.innerHTML = '<div class="spinner"></div>';
    try {
      var response = await fetch("/app/training/adaptive/apply", {
        method: "POST",
        headers: {Authorization: "Bearer " + token, "Content-Type": "application/json"}
      });
      var data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Nie udało się zastosować adaptacji");
      target.innerHTML = '<div class="alert alert-success">' + escapeHtml(data.status === "unchanged" ? data.message : "Zapisano wersję planu v" + data.version + ".") + '</div>';
      window.loadEvolveProgress();
    } catch (error) {
      target.innerHTML = '<div class="alert alert-warn">' + escapeHtml(error.message) + '</div>';
    }
  };

  window.loadEvolveProgressExercise = async function (encodedKey) {
    var detail = document.getElementById("progStrengthExerciseDetail");
    if (!detail) return;
    try {
      detail.innerHTML='<div class="spinner"></div>';
      var token=localStorage.getItem("fitai_token");
      var response=await fetch("/app/training/progress/exercises/" + encodeURIComponent(decodeURIComponent(encodedKey)) + "?limit=12",{headers:{Authorization:"Bearer "+token},cache:"no-store"});
      var data=await response.json();
      if(!response.ok) throw new Error(data.detail || "Nie udało się pobrać progresu ćwiczenia");
      var rows=(data.history||[]).map(function(row){return '<div class="prog-item" style="cursor:default;padding:10px 0;border-bottom:1px solid var(--border);"><div style="display:flex;justify-content:space-between;gap:8px;"><div style="min-width:0;"><div style="font-weight:700;">'+escapeHtml(row.session_date)+'</div><div style="font-size:11px;color:var(--muted);margin-top:2px;">'+row.sets+' serii</div></div><div style="text-align:right;"><div style="font-size:11px;color:var(--muted);">'+row.best_weight_kg+' kg · '+row.best_reps_at_best_weight+' powt.</div><div style="font-size:11px;color:var(--muted);">'+row.total_volume_kg+' kg wolumenu'+(row.average_rpe!=null?' · RPE '+row.average_rpe:'')+'</div></div></div></div>';}).join("");
      detail.innerHTML='<div class="prog-card prog-card-wide"><div class="prog-card-head"><div style="font-weight:700;">'+escapeHtml(data.exercise_name||data.exercise_key)+'</div><div style="font-size:12px;color:var(--muted);">'+data.sessions+' sesji · rekord '+data.best_weight_kg+' kg · wolumen '+data.total_volume_kg+' kg</div></div><div class="prog-card-body" style="padding:0;"><button class="btn btn-ghost btn-sm" style="margin-bottom:10px;" onclick="document.getElementById(\\'progStrengthExerciseDetail\\').innerHTML=\\'\\'">Zamknij</button>'+(rows||'<div style="color:var(--muted);">Brak historii.</div>')+'</div></div>';
    } catch(error) { detail.innerHTML='<div class="alert alert-warn">'+escapeHtml(error.message)+'</div>'; }
  };

  window.loadEvolveSessionDetail = async function (sessionId) {
    var detail=document.getElementById("progStrengthSessionDetail");
    if(!detail) return;
    detail.innerHTML='<div class="prog-card prog-card-wide" style="padding:20px;"><div class="spinner"></div></div>';
    try {
      var token=localStorage.getItem("fitai_token");
      var response=await fetch("/app/training/sessions/history/"+encodeURIComponent(sessionId),{headers:{Authorization:"Bearer "+token},cache:"no-store"});
      var data=await response.json();
      if(!response.ok) throw new Error(data.detail || "Nie udało się pobrać sesji");
      var grouped={};
      (data.sets||[]).forEach(function(item){(grouped[item.exercise_name] ||= []).push(item);});
      var body=Object.keys(grouped).map(function(name){return '<div style="margin-bottom:14px;"><div style="font-weight:700;margin-bottom:6px;">'+escapeHtml(name)+'</div>'+grouped[name].map(function(item){return '<div style="font-size:13px;color:var(--muted);padding:4px 0;">Seria '+item.set_number+': '+item.actual_reps+' × '+item.actual_weight_kg+' kg'+(item.actual_rpe!=null?' · RPE '+item.actual_rpe:'')+'</div>';}).join("")+'</div>';}).join("");
      detail.innerHTML='<div class="prog-card prog-card-wide" style="padding:20px;margin-bottom:16px;"><div class="prog-card-head"><div style="font-weight:700;">Sesja '+escapeHtml(data.session_date)+'</div><div style="font-size:12px;color:var(--muted);">Ukończono: '+escapeHtml(data.completed_at||"—")+'</div></div><div class="prog-card-body"><button class="btn btn-ghost btn-sm" style="margin-bottom:10px;" onclick="document.getElementById(\\'progStrengthSessionDetail\\').innerHTML=\\'\\'">Zamknij</button>'+body+'</div></div>';
      detail.scrollIntoView({behavior:"smooth",block:"nearest"});
    } catch(error) { detail.innerHTML='<div class="alert alert-warn">'+escapeHtml(error.message)+'</div>'; }
  };

  function injectBasketballShell() {
    if (document.getElementById("basketballSummary")) return;
    var content = document.querySelector(".content");
    if (!content) return;
    var section =
      '<div class="tab-panel" id="tab-basketball">' +
        '<div class="sec-head">' +
          '<div>' +
            '<div style="font-family:\\'Syne\\',sans-serif;font-size:26px;font-weight:700;">Koszykówka & Skill Lab 🏀</div>' +
            '<div style="font-size:13px;color:var(--muted);margin-top:4px;">Rozwój rzutu, panowania nad piłką, gry w kontakcie i motoryki boiskowej.</div>' +
          '</div>' +
          '<button class="btn btn-primary btn-sm" onclick="openEvolveBasketballForm()">+ Zapisz sesję koszykarską</button>' +
        '</div>' +
        '<div id="basketballStatus" class="alert alert-hidden" style="margin-bottom:16px;"></div>' +
        '<div id="basketballSummary" class="grid-2" style="margin-bottom:16px;"></div>' +
        '<div id="basketballForm" class="card" style="padding:20px;margin-bottom:16px;display:none;"></div>' +
        '<div class="card" style="padding:20px;margin-bottom:16px;">' +
          '<div class="sec-head" style="margin-bottom:12px;">' +
            '<div style="font-weight:700;font-size:16px;">📋 Twoje sesje koszykarskie</div>' +
            '<div id="basketballHistoryCount" style="font-size:12px;color:var(--muted);">—</div>' +
          '</div>' +
          '<div id="basketballHistoryList"><div class="spinner"></div></div>' +
        '</div>' +
        '<div class="card" style="padding:20px;">' +
          '<div class="sec-head" style="margin-bottom:12px;">' +
            '<div style="font-weight:700;font-size:16px;">🏀 Rekomendowane drille EVOLVE</div>' +
            '<div style="display:flex;gap:6px;flex-wrap:wrap;">' +
              '<button class="btn btn-outline btn-sm" onclick="renderBasketballCatalog(\\'all\\')">Wszystkie</button>' +
              '<button class="btn btn-ghost btn-sm" onclick="renderBasketballCatalog(\\'rzuty\\')">Rzut</button>' +
              '<button class="btn btn-ghost btn-sm" onclick="renderBasketballCatalog(\\'drybling\\')">Drybling</button>' +
              '<button class="btn btn-ghost btn-sm" onclick="renderBasketballCatalog(\\'obrona\\')">Obrona</button>' +
              '<button class="btn btn-ghost btn-sm" onclick="renderBasketballCatalog(\\'kondycja\\')">Motoryka</button>' +
            '</div>' +
          '</div>' +
          '<div id="basketballDrillsCatalog"></div>' +
        '</div>' +
      '</div>';
    content.insertAdjacentHTML("afterbegin", section);
  }

  var basketballLoadSequence = 0;
  var EVOLVE_BBALL_DRILLS = [
    { name: "Catch and shoot z rogu", cat: "rzuty", target: 70, sets: "4 serie po 5 rzutów (20 prób)", desc: "Szybkie złożenie do rzutu po przyjęciu piłki w narożniku. Stabilne stopy i powtarzalny łuk." },
    { name: "Floater po koźle", cat: "rzuty", target: 65, sets: "4 serie po 5 rzutów (20 prób)", desc: "Miękkie wykończenie akcji nad rękami obrońcy po jednym koźle." },
    { name: "Mid-range pull-up", cat: "rzuty", target: 68, sets: "4 serie po 5 rzutów (20 prób)", desc: "Rzut z półdystansu po nagłym zatrzymaniu w równowadze." },
    { name: "Rzuty wolne z rytuałem", cat: "rzuty", target: 75, sets: "5 serii po 4 rzuty (20 prób)", desc: "Powtarzalna rutyna oddechowa i techniczna na linii rzutów wolnych." },
    { name: "Mikan drill (obie strony)", cat: "rzuty", target: 85, sets: "2 serie po 10 layupów (20 prób)", desc: "Szybkie wykończenie z lewej i prawej strony tablicy spod kosza." },
    { name: "Crossover na szybkość", cat: "drybling", target: 80, sets: "4 serie po 20 powtórzeń", desc: "Niska pozycja, dynamiczna zmiana ręki przed ciałem bez patrzenia na piłkę." },
    { name: "Between the legs & change tempo", cat: "drybling", target: 80, sets: "4 serie po 15 powtórzeń", desc: "Zmiana ręki między nogami ze zmianą rytmu i przyspieszeniem pierwszego kroku." },
    { name: "Euro step & layup w kontakcie", cat: "drybling", target: 75, sets: "4 serie po 8 powtórzeń", desc: "Zwód dwutaktem z minięciem obrońcy i ochroną piłki przy ciele." },
    { name: "Defensive slides & Closeout", cat: "obrona", target: 85, sets: "5 serii po 10 przesunięć", desc: "Niski środek ciężkości, praca nóg bez krzyżowania, aktywne ręce." },
    { name: "Jump rope & Vertical Touch", cat: "kondycja", target: 85, sets: "4 serie po 90s + 10 max skoków", desc: "Rytm stóp, eksplozywność wyskoku dosiężnego i tolerancja zmęczenia." },
    { name: "Mecz / Sparing 5v5", cat: "mecz", target: 100, sets: "Pełny mecz lub gra na punkty", desc: "Rywalizacja meczowa. Rejestruj minuty, intensywność RPE i uwagi techniczne." }
  ];

  window.renderBasketballCatalog = function(category) {
    var el = document.getElementById("basketballDrillsCatalog");
    if (!el) return;
    var filtered = EVOLVE_BBALL_DRILLS.filter(function(d) {
      return category === "all" || !category || d.cat.toLowerCase() === category.toLowerCase();
    });
    el.innerHTML = filtered.map(function(d) {
      return '<div class="item-card" style="margin-bottom:10px;">' +
        '<div class="item-card-head">' +
          '<div>' +
            '<div class="item-card-title">' + escapeHtml(d.name) + '</div>' +
            '<div class="item-card-meta">' + escapeHtml(d.sets) + ' · cel: ' + d.target + '%</div>' +
          '</div>' +
          '<button class="btn btn-outline btn-sm" onclick="openEvolveBasketballForm(\\'' + escapeHtml(d.name).replace(/'/g, "\\'") + '\\', \\'' + escapeHtml(d.cat) + '\\', ' + d.target + ')">+ Zapisz ten drill</button>' +
        '</div>' +
        '<div style="font-size:12px;color:var(--muted);margin-top:6px;">' + escapeHtml(d.desc) + '</div>' +
      '</div>';
    }).join("");
  };

  window.openEvolveBasketballForm = function(prefillName, prefillCat, prefillTarget) {
    var form = document.getElementById("basketballForm");
    if (!form) return;
    form.style.display = "block";
    var cat = prefillCat || "rzuty";
    form.innerHTML =
      '<div style="font-weight:700;font-size:17px;margin-bottom:14px;">Zapisz trening koszykarski 🏀</div>' +
      '<div class="grid-2">' +
        '<label>Nazwa ćwiczenia lub meczu' +
          '<input id="bballName" class="input" placeholder="np. Catch and shoot z rogu" value="' + escapeHtml(prefillName || "") + '">' +
        '</label>' +
        '<label>Kategoria' +
          '<select id="bballCategory" class="input">' +
            '<option value="Rzuty"' + (cat === "rzuty" ? " selected" : "") + '>🎯 Rzuty</option>' +
            '<option value="Drybling"' + (cat === "drybling" ? " selected" : "") + '>⚡ Drybling & Atak</option>' +
            '<option value="Obrona"' + (cat === "obrona" ? " selected" : "") + '>🛡️ Obrona & Kontakt</option>' +
            '<option value="Kondycja"' + (cat === "kondycja" ? " selected" : "") + '>🚀 Motoryka & Skoczność</option>' +
            '<option value="Mecz"' + (cat === "mecz" ? " selected" : "") + '>🏀 Mecz / Sparing</option>' +
          '</select>' +
        '</label>' +
        '<label>Trafienia (sukces)' +
          '<input id="bballSuccess" class="input" type="number" min="0" placeholder="np. 15" value="0">' +
        '</label>' +
        '<label>Wszystkie próby' +
          '<input id="bballAttempts" class="input" type="number" min="0" placeholder="np. 20" value="' + (prefillTarget ? '20' : '0') + '">' +
        '</label>' +
        '<label>Czas trwania (minuty)' +
          '<input id="bballDuration" class="input" type="number" min="1" value="20">' +
        '</label>' +
        '<label>Odczuwany wysiłek (RPE 1–10)' +
          '<input id="bballRpe" class="input" type="number" min="1" max="10" value="7">' +
        '</label>' +
        '<label style="grid-column:1/-1;">Notatki / obserwacje techniczne' +
          '<input id="bballNotes" class="input" placeholder="np. Rzut z pełnej równowagi, skupić się na pracy nadgarstka">' +
        '</label>' +
      '</div>' +
      '<div style="margin-top:14px;display:flex;gap:8px;">' +
        '<button class="btn btn-primary btn-sm" onclick="saveEvolveBasketballSession()">✓ Zapisz wynik</button>' +
        '<button class="btn btn-ghost btn-sm" onclick="closeEvolveBasketballForm()">Anuluj</button>' +
      '</div>';
    form.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };

  window.closeEvolveBasketballForm = function() {
    var form = document.getElementById("basketballForm");
    if (form) { form.style.display = "none"; form.innerHTML = ""; }
  };

  window.saveEvolveBasketballSession = async function() {
    var token = localStorage.getItem("fitai_token");
    if (!token) {
      alert("Zaloguj się, aby zapisać trening.");
      return;
    }
    var name = (document.getElementById("bballName").value || "").trim();
    if (!name) {
      alert("Podaj nazwę ćwiczenia lub meczu.");
      return;
    }
    var attempts = Number(document.getElementById("bballAttempts").value) || 0;
    var success = Number(document.getElementById("bballSuccess").value) || 0;
    var minutes = Number(document.getElementById("bballDuration").value) || 15;
    var rpe = Number(document.getElementById("bballRpe").value) || 7;
    var category = document.getElementById("bballCategory").value;
    var notes = (document.getElementById("bballNotes").value || "").trim();

    var payload = {
      drill_name: name,
      drill_category: category,
      drill_sport: "Koszykówka",
      success_count: success,
      total_attempts: attempts,
      target_pct: attempts > 0 ? Math.round((success / attempts) * 100) : null,
      rpe: Math.max(1, Math.min(10, rpe)),
      duration_seconds: minutes * 60,
      notes: notes
    };

    try {
      var res = await fetch("/app/drill-result", {
        method: "POST",
        headers: {
          "Authorization": "Bearer " + token,
          "Content-Type": "application/json"
        },
        body: JSON.stringify(payload)
      });
      var body = await res.json();
      if (!res.ok) throw new Error(body.detail || "Nie udało się zapisać sesji");
      closeEvolveBasketballForm();
      var s = document.getElementById("basketballStatus");
      if (s) {
        s.className = "alert alert-good";
        s.textContent = "✓ Zapisano sesję: " + name + (body.accuracy_pct != null ? " · Skuteczność: " + body.accuracy_pct + "%" : "") + " (+" + (body.xp_earned || 20) + " XP)";
      }
      loadEvolveBasketball();
    } catch (e) {
      var s = document.getElementById("basketballStatus");
      if (s) {
        s.className = "alert alert-warn";
        s.textContent = "⚠️ " + e.message;
      }
    }
  };

  window.loadEvolveBasketball = async function() {
    injectBasketballShell();
    var reqId = ++basketballLoadSequence;
    var historyEl = document.getElementById("basketballHistoryList");
    var summaryEl = document.getElementById("basketballSummary");
    var countEl = document.getElementById("basketballHistoryCount");
    renderBasketballCatalog("all");
    if (!historyEl) return;
    historyEl.innerHTML = '<div class="spinner"></div>';

    var token = localStorage.getItem("fitai_token");
    if (!token) {
      historyEl.innerHTML = '<div class="card" style="padding:24px;text-align:center;color:var(--muted);">Zaloguj się, aby rejestrować i przeglądać treningi koszykarskie.</div>';
      if (countEl) countEl.textContent = "Brak sesji";
      return;
    }

    try {
      var res = await fetch("/app/drill-history?limit=30", {
        headers: { "Authorization": "Bearer " + token },
        cache: "no-store"
      });
      var data = await res.json();
      if (reqId !== basketballLoadSequence) return;
      if (!res.ok) throw new Error(data.detail || "Nie udało się pobrać historii");

      var list = (data.results || []).filter(function(d) {
        var s = (d.drill_sport || "").toLowerCase();
        return !s || s.indexOf("kosz") !== -1 || s.indexOf("basket") !== -1;
      });

      var totalSessions = list.length;
      var totalAttempts = 0, totalSuccess = 0;
      list.forEach(function(d) {
        if (d.total_attempts) {
          totalAttempts += Number(d.total_attempts);
          totalSuccess += Number(d.success_count || 0);
        }
      });
      var avgPct = totalAttempts > 0 ? Math.round((totalSuccess / totalAttempts) * 100) : "—";

      summaryEl.innerHTML =
        progressMetricCard("SESJE KOSZYKÓWKI", totalSessions, "ukończone") +
        progressMetricCard("ŚREDNIA CELNOŚĆ", avgPct === "—" ? "—" : avgPct + "%", totalAttempts + " oddanych rzutów") +
        progressMetricCard("WYKONANE RZUTY", totalAttempts, "rejestrowane próby") +
        progressMetricCard("STATUS MOTORYCZNY", totalSessions > 0 ? "Aktywny" : "Start", "rejestr boiskowy");

      if (countEl) countEl.textContent = totalSessions + " sesji";

      if (!list.length) {
        historyEl.innerHTML = '<div class="card" style="padding:24px;text-align:center;color:var(--muted);">Brak zapisanych treningów koszykarskich. Kliknij powyżej „+ Zapisz sesję koszykarską”, aby dodać pierwszy wpis!</div>';
        return;
      }

      historyEl.innerHTML = list.map(function(item) {
        var acc = (item.total_attempts && item.total_attempts > 0)
          ? Math.round((item.success_count / item.total_attempts) * 100)
          : null;
        var accBadge = acc !== null
          ? '<span class="tag" style="background:rgba(0,229,255,.12);color:var(--cyan);font-weight:700;">' + item.success_count + '/' + item.total_attempts + ' (' + acc + '%)</span>'
          : '<span class="tag">' + escapeHtml(item.drill_category || "Sesja") + '</span>';
        var rpeBadge = item.rpe ? '<span class="tag">RPE ' + item.rpe + '</span>' : '';
        return '<div class="item-card" style="margin-bottom:10px;">' +
          '<div class="item-card-head">' +
            '<div>' +
              '<div class="item-card-title">' + escapeHtml(item.drill_name) + '</div>' +
              '<div class="item-card-meta">' + escapeHtml(item.session_date || "") + (item.duration_seconds ? ' · ' + Math.round(item.duration_seconds / 60) + ' min' : '') + '</div>' +
            '</div>' +
            '<div style="display:flex;gap:6px;align-items:center;">' + accBadge + rpeBadge + '</div>' +
          '</div>' +
          (item.notes ? '<div style="font-size:12px;color:var(--muted);margin-top:6px;">💬 ' + escapeHtml(item.notes) + '</div>' : '') +
        '</div>';
      }).join("");

    } catch (e) {
      if (reqId !== basketballLoadSequence) return;
      historyEl.innerHTML = '<div class="alert alert-warn">⚠️ ' + escapeHtml(e.message) + '</div>';
    }
  };

  function installMyDayRoutingHook() {
    if (window.__evolveMyDayRoutingHookInstalled) return;
    if (typeof window.showTab !== "function") return;
    var originalShowTab = window.showTab;
    window.showTab = function (tab) {
      var result = originalShowTab.apply(this, arguments);
      if (tab !== "postepy" && tab !== "progress") {
        var openProgressShell = document.getElementById("tab-progress");
        if (openProgressShell) {
          openProgressShell.classList.add("hidden");
          openProgressShell.style.display = "none";
        }
      }
      if (tab === "my-day") {
        if (typeof window.loadEvolveMyDay === "function") window.loadEvolveMyDay();
      } else if (tab === "progress") {
        if (typeof window.loadEvolveProgress === "function") window.loadEvolveProgress();
      } else if (tab === "postepy") {
        injectProgressShell();
        var legacyProgress = document.getElementById("tab-postepy") || document.getElementById("tab-progress-legacy");
        var progressShell = document.getElementById("tab-progress");
        if (legacyProgress) {
          legacyProgress.classList.add('hidden');
          legacyProgress.style.display = "none";
        }
        if (progressShell) {
          progressShell.classList.remove('hidden');
          progressShell.style.display = "block";
        }
        if (typeof window.loadEvolveProgress === "function") window.loadEvolveProgress();
      } else if (tab === "goals") {
        if (typeof window.loadEvolveGoals === "function") window.loadEvolveGoals();
      } else if (tab === "recovery") {
        if (typeof window.loadEvolveRecovery === "function") window.loadEvolveRecovery();
      } else if (tab === "basketball") {
        if (typeof window.loadEvolveBasketball === "function") window.loadEvolveBasketball();
      }
      return result;
    };
    window.__evolveMyDayRoutingHookInstalled = true;
  }

  function installHashRouting() {
    var raw = window.location.hash.replace("#", "");
    if (raw === "my-day" || raw === "training" || raw === "basketball" || raw === "diet" || raw === "recovery" || raw === "progress" || raw === "goals" || raw === "profile" || raw === "home") {
      if (typeof showTab === "function") showTab(raw);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    injectMyDayShell();
    injectProgressShell();
    injectGoalsShell();
    injectBasketballShell();
    installMyDayRoutingHook();
    installHashRouting();
  });
  window.addEventListener("hashchange", installHashRouting);
})();
</script>"""

    recovery_shell_integration = """<script id="evolve-recovery-shell-integration">
(function () {
  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (char) {
      return {"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;","'":"&#39;"}[char];
    });
  }
  var recoveryLoadSequence = 0;
  function injectRecoveryShell() {
    if (document.getElementById("recoverySummary")) return;
    var content = document.querySelector(".content");
    if (!content) return;
    content.insertAdjacentHTML("afterbegin",
      '<div class="tab-panel" id="tab-recovery">' +
      '<div class="sec-head"><div><div style="font-family:\\'Syne\\',sans-serif;font-size:26px;font-weight:700;">Recovery 😴</div><div style="font-size:13px;color:var(--muted);margin-top:4px;">Dzisiejsza gotowość i wpływ recovery na trening.</div></div><div id="recoveryDate" style="font-size:12px;color:var(--muted);">—</div></div>' +
      '<div id="recoveryStatus" class="alert alert-hidden" style="margin-bottom:16px;"></div>' +
      '<div id="recoverySummary" class="grid-2" style="margin-bottom:16px;"></div>' +
      '<div class="card" style="padding:20px;margin-bottom:16px;"><div style="font-weight:700;">Sygnały recovery</div><div id="recoverySignals" style="margin-top:12px;"></div></div>' +
      '<div class="card" style="padding:20px;"><div style="font-weight:700;">Historia 14 dni</div><div id="recoveryTrend" style="margin-top:12px;"></div><div id="recoveryHistory" style="margin-top:12px;"></div></div>' +
      '<div class="card" style="padding:20px;"><div style="font-weight:700;">Wpływ na trening</div><div id="recoveryEffect" style="margin-top:8px;color:var(--muted);">—</div><div id="recoveryMessage" style="margin-top:8px;"></div></div>' +
      '</div>');
  }
  window.loadEvolveRecovery = async function () {
    injectRecoveryShell();
    var token = localStorage.getItem("fitai_token");
    var status = document.getElementById("recoveryStatus");
    if (!token) {
      if (status) { status.className = "alert alert-warn"; status.textContent = "Zaloguj się, aby zobaczyć Recovery."; }
      return;
    }
    var requestId = ++recoveryLoadSequence;
    ["recoverySummary","recoverySignals","recoveryHistory","recoveryTrend"].forEach(function(id){ var el=document.getElementById(id); if(el) el.innerHTML='<div class="spinner"></div>'; });
    try {
      var responses = await Promise.all([
        fetch("/app/recovery/today", {headers:{Authorization:"Bearer " + token}, cache:"no-store"}),
        fetch("/app/recovery/history?days=14", {headers:{Authorization:"Bearer " + token}, cache:"no-store"})
      ]);
      var response = responses[0], historyResponse = responses[1];
      var data = await response.json();
      var historyData = await historyResponse.json();
      if (requestId !== recoveryLoadSequence) return;
      if (!response.ok) throw new Error(data.detail || "Nie udało się pobrać Recovery.");
      if (!historyResponse.ok) throw new Error(historyData.detail || "Nie udało się pobrać historii Recovery.");
      document.getElementById("recoveryDate").textContent = data.date || "—";
      var score = data.readiness_score == null ? "—" : data.readiness_score + "/100";
      var label = data.status === "ready" ? "Gotowy" : data.status === "caution" ? "Uwaga" : data.status === "recovery" ? "Recovery" : "Za mało danych";
      document.getElementById("recoverySummary").innerHTML =
        '<div class="card" style="padding:20px;"><div style="font-size:10px;font-weight:700;text-transform:uppercase;color:var(--muted);">GOTOWOŚĆ</div><div style="font-size:30px;font-weight:700;margin-top:8px;">'+esc(score)+'</div><div style="font-size:12px;color:var(--muted);margin-top:4px;">'+esc(label)+'</div></div>' +
        '<div class="card" style="padding:20px;"><div style="font-size:10px;font-weight:700;text-transform:uppercase;color:var(--muted);">SYGNAŁY</div><div style="font-size:30px;font-weight:700;margin-top:8px;">'+esc(data.signal_count || 0)+'</div><div style="font-size:12px;color:var(--muted);margin-top:4px;">uwzględnionych dziś</div></div>';
      var labels=data.signal_labels||{}, signals=data.signals||{};
      document.getElementById("recoverySignals").innerHTML = Object.keys(signals).map(function(key){
        return '<div class="item-card" style="cursor:default;margin-bottom:8px;"><div class="item-card-head"><div class="item-card-title">'+esc(labels[key]||key)+'</div><div class="tag">'+esc(signals[key])+'/100</div></div></div>';
      }).join("") || '<div style="color:var(--muted);">Brak wystarczających danych. Uzupełnij dzisiejszy check-in.</div>';
      var trend = historyData.summary || {};
      document.getElementById("recoveryTrend").innerHTML =
        '<div class="grid-2">' +
        '<div><div style="font-size:10px;color:var(--muted);text-transform:uppercase;">Średnia gotowość</div><div style="font-size:22px;font-weight:700;margin-top:4px;">'+esc(trend.average_readiness == null ? "—" : trend.average_readiness + "/100")+'</div></div>' +
        '<div><div style="font-size:10px;color:var(--muted);text-transform:uppercase;">Dni z redukcją</div><div style="font-size:22px;font-weight:700;margin-top:4px;">'+esc(trend.constrained_days || 0)+'</div></div>' +
        '</div>';
      document.getElementById("recoveryHistory").innerHTML = (historyData.history || []).map(function(item){
        var score = item.readiness_score == null ? "—" : item.readiness_score + "/100";
        var effect = item.constraint === "reduce_volume_50" ? "−50%" : item.constraint === "reduce_volume_25" ? "−25%" : item.status === "ready" ? "pełna objętość" : "brak danych";
        return '<div class="item-card" style="cursor:default;margin-bottom:8px;"><div class="item-card-head"><div class="item-card-title">'+esc(item.date)+'</div><div class="tag">'+esc(score)+'</div></div><div class="item-card-meta">'+esc(effect)+'</div></div>';
      }).join("");
      document.getElementById("recoveryEffect").textContent = data.plan_effect || "Brak automatycznej zmiany planu.";
      document.getElementById("recoveryMessage").textContent = data.message || "";
      if (status) { status.className = "alert alert-hidden"; status.textContent = ""; }
    } catch (error) {
      if (requestId !== recoveryLoadSequence) return;
      if (status) { status.className = "alert alert-warn"; status.textContent = "⚠️ " + error.message; }
    }
  };
})();
</script>"""
    nutrition_shell_integration = """<script id="evolve-nutrition-shell-integration">

(function () {
  function nutritionEscape(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (char) {
      return {"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;","'":"&#39;"}[char];
    });
  }
  var nutritionLoadSequence = 0;

  function injectNutritionShell() {
    if (document.getElementById("nutritionSummary")) return;
    var content = document.querySelector(".content");
    if (!content) return;
    var section =
      '<div class="tab-panel" id="tab-diet">' +
        '<div class="sec-head"><div><div style="font-family:\\'Syne\\',sans-serif;font-size:26px;font-weight:700;">Dieta 🥗</div>' +
        '<div style="font-size:13px;color:var(--muted);margin-top:4px;">Dzisiejsze spożycie, cele i reakcja systemu.</div></div>' +
        '<button class="btn btn-primary btn-sm" id="nutritionAddBtn" type="button">+ Dodaj posiłek</button></div>' +
        '<div id="nutritionStatus" class="alert alert-hidden" style="margin-bottom:16px;"></div>' +
        '<div id="nutritionSummary" class="grid-2" style="margin-bottom:16px;"></div>' +
        '<div id="nutritionResponse" class="card" style="padding:20px;margin-bottom:16px;"></div>' +
        '<div class="card" style="padding:20px;"><div class="sec-head" style="margin-bottom:12px;"><div style="font-weight:700;font-size:16px;">Dzisiejsze wpisy</div><div id="nutritionEntryCount" style="font-size:12px;color:var(--muted);">—</div></div>' +
        '<div id="nutritionEntries"><div class="spinner"></div></div></div>' +
      '</div>';
    content.insertAdjacentHTML("afterbegin", section);
    document.getElementById("nutritionAddBtn").addEventListener("click", function () {
      var name = window.prompt("Nazwa posiłku:");
      if (!name || !name.trim()) return;
      var kcal = Number(window.prompt("Kalorie (kcal):", "0"));
      var protein = Number(window.prompt("Białko (g):", "0"));
      if (!Number.isFinite(kcal) || kcal < 0 || !Number.isFinite(protein) || protein < 0) {
        window.alert("Podaj poprawne wartości.");
        return;
      }
      window.saveEvolveNutritionEntry({name:name.trim(), calories_kcal:kcal, protein_g:protein});
    });
  }

  window.loadEvolveNutrition = async function () {
    injectNutritionShell();
    var summaryEl = document.getElementById("nutritionSummary");
    var entriesEl = document.getElementById("nutritionEntries");
    var responseEl = document.getElementById("nutritionResponse");
    if (!summaryEl || !entriesEl || !responseEl) return;
    var requestId = ++nutritionLoadSequence;
    var token = localStorage.getItem("fitai_token");
    if (!token) {
      summaryEl.innerHTML = '<div class="card" style="padding:20px;">Zaloguj się, aby zobaczyć dietę.</div>';
      entriesEl.innerHTML = "";
      responseEl.innerHTML = "";
      return;
    }
    try {
      var headers = {Authorization: "Bearer " + token};
      var [todayResponse, responseSignal, adaptationResponse] = await Promise.all([
        fetch("/app/nutrition/today", {headers:headers, cache:"no-store"}),
        fetch("/app/nutrition/response?days=7", {headers:headers, cache:"no-store"}),
        fetch("/app/nutrition/adaptation?days=14", {headers:headers, cache:"no-store"})
      ]);
      var today = await todayResponse.json();
      var signal = await responseSignal.json();
      var adaptation = await adaptationResponse.json();
      if (requestId !== nutritionLoadSequence) return;
      if (!todayResponse.ok) throw new Error(today.detail || "Nie udało się pobrać diety.");
      if (!responseSignal.ok) throw new Error(signal.detail || "Nie udało się pobrać reakcji żywieniowej.");
      if (!adaptationResponse.ok) throw new Error(adaptation.detail || "Nie udało się pobrać propozycji adaptacji.");

      var totals = today.totals || {};
      var targets = today.targets || {};
      summaryEl.innerHTML =
        '<div class="card" style="padding:20px;"><div style="font-size:10px;font-weight:700;text-transform:uppercase;color:var(--muted);">KALORIE</div><div style="font-size:28px;font-weight:700;margin-top:8px;">' +
        nutritionEscape(totals.calories_kcal || 0) + ' / ' + nutritionEscape(targets.calories_kcal || 0) + ' kcal</div></div>' +
        '<div class="card" style="padding:20px;"><div style="font-size:10px;font-weight:700;text-transform:uppercase;color:var(--muted);">BIAŁKO</div><div style="font-size:28px;font-weight:700;margin-top:8px;">' +
        nutritionEscape(totals.protein_g || 0) + ' / ' + nutritionEscape(targets.protein_g || 0) + ' g</div></div>';
      document.getElementById("nutritionEntryCount").textContent = (today.entries || []).length + " wpisów";
      entriesEl.innerHTML = (today.entries || []).map(function (entry) {
        return '<div class="item-card" style="cursor:default;margin-bottom:8px;"><div class="item-card-head"><div class="item-card-title">' +
          nutritionEscape(entry.name) + '</div><button class="btn btn-ghost btn-sm" type="button" data-nutrition-delete="' + nutritionEscape(entry.id) + '">Usuń</button></div>' +
          '<div class="item-card-meta">' + nutritionEscape(entry.calories_kcal) + ' kcal · ' + nutritionEscape(entry.protein_g) + ' g białka</div></div>';
      }).join("") || '<div style="padding:20px;color:var(--muted);text-align:center;">Brak wpisów na dziś.</div>';

      responseEl.innerHTML = (signal.status === "insufficient_data"
        ? '<div style="font-weight:700;">Reakcja żywieniowa</div><div style="margin-top:8px;color:var(--muted);">' + nutritionEscape(signal.message) + '</div>'
        : '<div style="font-weight:700;">Reakcja żywieniowa</div><div style="margin-top:8px;">' + nutritionEscape(signal.message) + '</div>' +
          '<div style="margin-top:8px;color:var(--muted);">Średnio: ' + nutritionEscape(signal.averages.calories_kcal) + ' kcal · ' + nutritionEscape(signal.averages.protein_g) + ' g białka · ' + nutritionEscape(signal.logged_days) + ' dni danych</div>') +
        '<div style="border-top:1px solid var(--border);margin-top:16px;padding-top:16px;"><div style="font-weight:700;">Adaptacja celu</div>' +
        '<div style="margin-top:8px;color:var(--muted);">' + nutritionEscape(adaptation.reason || "Brak propozycji.") + '</div>' +
        '<div style="margin-top:8px;">' + nutritionEscape(adaptation.proposed_calories_kcal || today.targets.calories_kcal) + ' kcal · zmiana ' + nutritionEscape(adaptation.change_kcal || 0) + ' kcal</div>' +
        (adaptation.adaptation_allowed ? '<button class="btn btn-primary btn-sm" id="nutritionApplyAdaptation" type="button" style="margin-top:12px;">Zastosuj zmianę</button>' : '') +
        '</div>';
      var applyButton = document.getElementById("nutritionApplyAdaptation");
      if (applyButton) applyButton.addEventListener("click", async function () {
        applyButton.disabled = true;
        var applyResponse = await fetch("/app/nutrition/adaptation/apply?days=14", {method:"POST", headers:headers});
        var applyData = await applyResponse.json();
        if (!applyResponse.ok) {
          window.alert(applyData.detail || "Nie udało się zastosować zmiany.");
          applyButton.disabled = false;
          return;
        }
        window.loadEvolveNutrition();
      });

      Array.from(document.querySelectorAll("[data-nutrition-delete]")).forEach(function (button) {
        button.addEventListener("click", async function () {
          var deleteResponse = await fetch("/app/nutrition/entries/" + encodeURIComponent(button.getAttribute("data-nutrition-delete")), {
            method:"DELETE", headers:headers
          });
          if (!deleteResponse.ok) {
            var errorData = await deleteResponse.json();
            window.alert(errorData.detail || "Nie udało się usunąć wpisu.");
            return;
          }
          window.loadEvolveNutrition();
        });
      });
    } catch (error) {
      if (requestId !== nutritionLoadSequence) return;
      document.getElementById("nutritionStatus").className = "alert alert-warn";
      document.getElementById("nutritionStatus").textContent = "⚠️ " + error.message;
      entriesEl.innerHTML = '<div style="padding:20px;color:var(--muted);">Błąd ładowania danych.</div>';
    }
  };

  window.saveEvolveNutritionEntry = async function (payload) {
    var token = localStorage.getItem("fitai_token");
    if (!token) return;
    var response = await fetch("/app/nutrition/entries", {
      method:"POST",
      headers:{"Content-Type":"application/json", Authorization:"Bearer " + token},
      body:JSON.stringify(payload)
    });
    if (!response.ok) {
      var data = await response.json();
      window.alert(data.detail || "Nie udało się zapisać wpisu.");
      return;
    }
    window.loadEvolveNutrition();
  };
})();
</script>"""
    if 'id="evolve-my-day-shell-integration"' not in html:
        html = _insert_before_document_body_end(html, evolve_shell_integration)

    if 'id="evolve-recovery-shell-integration"' not in html:
        html = _insert_before_document_body_end(html, recovery_shell_integration)

    if 'id="evolve-nutrition-shell-integration"' not in html:
        html = _insert_before_document_body_end(html, nutrition_shell_integration)

    if 'id="evolve-dashboard-first-style"' not in html:
        pos = html.find("</head>")
        if pos != -1:
            html = html[:pos] + dashboard_first_bootstrap + html[pos:]
        else:
            html = dashboard_first_bootstrap + html

    dashboard_boot = """<script id="evolve-dashboard-first-boot">
document.addEventListener('DOMContentLoaded', function () {
  var token = localStorage.getItem('fitai_token');
  var hasToken = Boolean(token && token.length > 20);
  var landing = document.getElementById('landingPage');
  var dashboard = document.getElementById('dashboardPage');

  function setAuthState(authenticated) {
    document.documentElement.classList.remove('auth-loading');
    document.documentElement.classList.toggle('auth-in', authenticated);
    document.documentElement.classList.toggle('evolve-dashboard-first', authenticated);
    document.documentElement.classList.toggle('auth-out', !authenticated);
    if (landing) {
      landing.style.display = authenticated ? 'none' : 'block';
      landing.setAttribute('aria-hidden', authenticated ? 'true' : 'false');
    }
    if (dashboard) {
      dashboard.style.display = authenticated ? 'flex' : 'none';
      dashboard.setAttribute('aria-hidden', authenticated ? 'false' : 'true');
    }
  }

  function clearSessionAndShowLanding() {
    [
      'fitai_token', 'fitai_refresh_token', 'fitai_user_id',
      'fitai_display_name', 'fitai_name', 'fitai_role', 'fitai_plan',
      'fitai_user_number', 'fitai_kcal_target', 'fitai_protein_target'
    ].forEach(function(k) { localStorage.removeItem(k); });
    window.EVOLVE_AUTH_STATE = 'anonymous';
    setAuthState(false);
  }

  function validateAccessToken(accessToken) {
    return fetch('/app/profile', {
      headers: { Authorization: 'Bearer ' + accessToken },
      cache: 'no-store'
    }).then(function (response) {
      if (!response.ok) {
        var error = new Error('Session validation failed');
        error.status = response.status;
        throw error;
      }
      return response;
    });
  }

  function finishAuthenticatedBoot() {
    window.EVOLVE_AUTH_STATE = 'authenticated';
    setAuthState(true);
    if (typeof initApp === 'function') initApp();
    if (window.location.hash && typeof showTabFromHash === 'function') showTabFromHash();
    else if (typeof showTab === 'function') showTab('my-day');
  }

  window.EVOLVE_AUTH_STATE = 'loading';
  window.EVOLVE_AUTH_READY = (async function () {
    if (!hasToken) {
      clearSessionAndShowLanding();
      return;
    }

    try {
      await validateAccessToken(token);
      finishAuthenticatedBoot();
      return;
    } catch (error) {
      if ((error.status !== 401 && error.status !== 403) || !localStorage.getItem('fitai_refresh_token')) {
        clearSessionAndShowLanding();
        return;
      }
    }

    try {
      var refreshResponse = await fetch((window.API_BASE || '') + '/auth/refresh-access', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: localStorage.getItem('fitai_refresh_token') })
      });
      if (!refreshResponse.ok) throw new Error('Refresh failed');
      var refreshed = await refreshResponse.json();
      if (!refreshed || !refreshed.access_token || !refreshed.refresh_token) throw new Error('Invalid refresh response');
      localStorage.setItem('fitai_token', refreshed.access_token);
      localStorage.setItem('fitai_refresh_token', refreshed.refresh_token);
      await validateAccessToken(refreshed.access_token);
      finishAuthenticatedBoot();
    } catch (error) {
      clearSessionAndShowLanding();
    }
  })();
});
</script>"""
    if 'id="evolve-dashboard-first-boot"' not in html:
        html = _insert_before_document_body_end(html, dashboard_boot)

    return HTMLResponse(html, media_type="text/html")

# Root route — serve index.html for SPA

@app.get("/app/export", tags=["export"])
def app_export(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Bezpieczny eksport danych zalogowanego użytkownika (B4)."""
    from app.auth.routes import _build_user_export
    return _build_user_export(user, session)

@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_root():
    """Serve main index.html for single-page app."""
    index_path = STATIC_DIR / "index.html"
    if index_path.exists():
        return _frontend_index_response(index_path)
    return JSONResponse({"error": "Frontend not found"}, status_code=404)


# Catch-all for SPA routing — serve index.html for any unmatched path
@app.api_route("/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "DELETE", "PATCH"], include_in_schema=False)
async def serve_spa(path: str, request: Request):
    """
    Fallback route for SPA routing. Serves static files if found in STATIC_DIR,
    otherwise serves index.html for client-side routing.
    """
    # Unmatched API or auth routes should return 404 JSON instead of HTML regardless of method
    if path in {"api", "auth"} or path.startswith("api/") or path.startswith("auth/") or (path.startswith("app/") and path not in {"app", "app/"} and not path.endswith((".html", ".htm"))):
        return JSONResponse({"error": "API route not found", "path": path}, status_code=404)

    if request.method not in ("GET", "HEAD"):
        return JSONResponse({"error": "Method not allowed"}, status_code=405)

    safe_path = Path(path)
    if ".." not in safe_path.parts:
        target = STATIC_DIR / safe_path
        if target.is_file():
            from fastapi.responses import FileResponse
            return FileResponse(target)
        # Check if asset was requested under /app/ subpath (e.g. app/fitai_seed_data.js)
        if len(safe_path.parts) > 1 and safe_path.parts[0] == "app":
            app_sub_target = STATIC_DIR / Path(*safe_path.parts[1:])
            if app_sub_target.is_file():
                from fastapi.responses import FileResponse
                return FileResponse(app_sub_target)

    # Skip API routes and known missing assets (return 404 JSON, never index.html)
    skip_exts = {".json", ".js", ".css", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".woff", ".woff2", ".map"}
    if any(path.endswith(ext) for ext in skip_exts):
        return JSONResponse({"error": "File not found"}, status_code=404)
    
    # For all other paths, serve index.html (SPA routing)
    index_path = STATIC_DIR / "index.html"
    if index_path.exists():
        return _frontend_index_response(index_path)
    
    return JSONResponse({"error": "Frontend not found"}, status_code=404)


# ─── Startup / Shutdown ───────────────────────────────────────────────────────

import asyncio

@app.on_event("startup")
async def on_startup():
    """Initialize database and start Discord bot (if token is configured)."""
    if create_db_and_tables():
        print(f"[{APP_NAME}] Database initialized at startup")
    else:
        print(f"[{APP_NAME}] Bootstrap bazy pominięty — schemat zarządzany przez Alembic")

    if DISCORD_TOKEN:
        async def _run_bot() -> None:
            try:
                await discord_bot.start(DISCORD_TOKEN)
            except Exception as exc:
                print(f"[{APP_NAME}] OSTRZEŻENIE: Bot Discord zakończył się błędem: {exc}")

        asyncio.create_task(_run_bot())
        print(f"[{APP_NAME}] Discord bot uruchomiony w tle.")
    else:
        print(f"[{APP_NAME}] OSTRZEŻENIE: DISCORD_TOKEN nie ustawiony — bot Discord nie startuje.")


@app.on_event("shutdown")
async def on_shutdown():
    """Graceful shutdown — zamknij połączenie bota Discord."""
    if DISCORD_TOKEN and not discord_bot.is_closed():
        await discord_bot.close()
        print(f"[{APP_NAME}] Discord bot zatrzymany.")