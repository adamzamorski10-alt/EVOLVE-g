"""Plan Routes - weekly plan generation, current plan, and swaps."""

import hashlib
import json
import os
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlmodel import Session, select

from app.auth.dependencies import get_current_user
from app.database import get_session
from app.exercises.data import get_exercise, list_exercises
from app.legacy_routes import _is_profile_ready_for_plan
from app.plan.deterministic import _normalize_weekday, build_deterministic_plan
from app.plan.equipment_validator import (
    EquipmentCompatibilityResult,
    is_exercise_compatible,
    normalize_user_equipment,
    validate_plan_exercises,
)
from app.plan.progress_evidence import build_planning_progress_evidence
from app.training.history import list_completed_training_history
from app.training.progress import build_progress_evidence
from app.plan.rolling import build_rolling_horizon
from app.models import AssessmentDB, UserDB
from app.schemas import (
    PlanGenerationProfileOverrides,
    PlanGenerateRequest,
    PlanSwapRequest,
    TrainingAvailabilityRequest,
    WeeklyPlanSaveRequest,
)

# --- EVOLVE Training Intelligence Lab  -  diagnostyka generowania ---
from app.diagnostics.context import capture as _diag_capture, DiagnosticContext as _DiagCtx
from app.diagnostics.storage import save_trace as _diag_save_trace
from app.diagnostics.types import (
    TraceStatus,
    build_generation_trace,
)

router = APIRouter(prefix="/app/plan", tags=["plan"])

_EQUIPMENT_CATALOG = [
    {"id": "dumbbells", "label": "Hantle"},
    {"id": "bench", "label": "Ławka"},
    {"id": "barbell", "label": "Sztanga"},
    {"id": "kettlebell", "label": "Kettlebell"},
    {"id": "resistance-band", "label": "Gumy oporowe"},
    {"id": "pull-up-bar", "label": "Drążek"},
    {"id": "cable", "label": "Wyciąg / brama"},
    {"id": "cones", "label": "Pachołki"},
    {"id": "basketball-hoop", "label": "Kosz do koszykówki"},
    {"id": "basketball", "label": "Piłka do koszykówki"},
    {"id": "mat", "label": "Mata"},
    {"id": "table_or_low_bar", "label": "Stół / niski drążek"},
]


@router.get("/equipment-catalog", tags=["plan"])
def get_equipment_catalog(user: UserDB = Depends(get_current_user)):
    return {"items": _EQUIPMENT_CATALOG}


@router.get("/locations", tags=["plan"])
def get_training_locations(user: UserDB = Depends(get_current_user)):
    return {"locations": user.get_list("training_locations_json")}


@router.put("/locations", tags=["plan"])
def set_training_locations(
    payload: dict,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    locations = payload.get("locations")
    if not isinstance(locations, list) or len(locations) > 20:
        raise HTTPException(status_code=422, detail="locations musi być listą maksymalnie 20 miejsc.")
    valid_ids = {item["id"] for item in _EQUIPMENT_CATALOG}
    normalized = []
    seen = set()
    for location in locations:
        if not isinstance(location, dict):
            raise HTTPException(status_code=422, detail="Każde miejsce musi być obiektem.")
        name = str(location.get("name") or "").strip()
        equipment = location.get("equipment") or []
        if not name or len(name) > 80:
            raise HTTPException(status_code=422, detail="Nazwa miejsca jest wymagana i może mieć maksymalnie 80 znaków.")
        if not isinstance(equipment, list) or any(str(item) not in valid_ids for item in equipment):
            raise HTTPException(status_code=422, detail="Wybrano nieprawidłowy sprzęt.")
        key = name.casefold()
        if key in seen:
            raise HTTPException(status_code=422, detail="Miejsca muszą mieć różne nazwy.")
        seen.add(key)
        normalized.append({
            "id": str(location.get("id") or _fingerprint(name)[:12]),
            "name": name,
            "equipment": list(dict.fromkeys(str(item) for item in equipment)),
        })
    user.set_list("training_locations_json", normalized)
    user.updated_at = datetime.now()
    session.add(user)
    session.commit()
    session.refresh(user)
    return {"status": "ok", "locations": user.get_list("training_locations_json")}


@router.get("/availability", tags=["plan"])
def get_training_availability(user: UserDB = Depends(get_current_user)):
    """Return the current user's optional weekly training-day availability."""
    return user.get_dict("training_availability_json")


@router.put("/availability", tags=["plan"])
def set_training_availability(
    payload: TrainingAvailabilityRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Persist validated weekly availability; changes invalidate plan provenance."""
    normalized = [_normalize_weekday(day) for day in payload.days]
    if any(day is None for day in normalized):
        raise HTTPException(
            status_code=422,
            detail="Podaj prawidłowe dni tygodnia po polsku, np. Środa lub Sobota.",
        )
    canonical_days = list(dict.fromkeys(day for day in normalized if day is not None))
    if not canonical_days:
        raise HTTPException(status_code=422, detail="Wybierz co najmniej jeden dzień dostępności.")

    canonical_windows = {}
    for raw_day, window in payload.windows.items():
        day = _normalize_weekday(raw_day)
        if day is None or day not in canonical_days:
            raise HTTPException(
                status_code=422,
                detail="Okna godzinowe mogą dotyczyć wyłącznie prawidłowych, zaznaczonych dni.",
            )
        canonical_windows[day] = window.model_dump()
    user.set_dict(
        "training_availability_json",
        {
            "days": canonical_days,
            "windows": canonical_windows,
            "session_duration_minutes": payload.session_duration_minutes,
        },
    )
    user.updated_at = datetime.now()
    session.add(user)
    session.commit()
    session.refresh(user)
    return user.get_dict("training_availability_json")


def _profile_inputs(user: UserDB) -> dict:
    return {
        "goal": user.goal,
        "frequency": user.frequency,
        "age": user.age,
        "weight": user.weight,
        "target_weight": user.target_weight,
        "gender": user.gender,
        "sports": user.get_list("sports_json"),
        "training_focus": user.get_list("training_focus_json"),
        "improvement_areas": user.get_list("improvement_areas_json"),
        "available_equipment": user.get_list("available_equipment_json"),
        "avoid_exercises": user.get_list("avoid_exercises_json"),
        "sport_focus": user.sport_focus,
        "sport_specialization": user.sport_specialization,
        "sport_training_days": user.get_list("sport_training_days_json"),
        "training_availability": user.get_dict("training_availability_json"),
        "training_locations": user.get_list("training_locations_json"),
        "sport_training_schedule": user.get_dict("sport_training_schedule_json"),
        "basketball_position": user.basketball_position,
        "training_experience": user.training_experience,
        "strength_training_experience": getattr(user, "strength_training_experience", None),
        "dumbbell_type": getattr(user, "dumbbell_type", None),
        "dumbbell_max_kg_per_dumbbell": getattr(user, "dumbbell_max_kg_per_dumbbell", None),
        "dumbbell_increment_kg": getattr(user, "dumbbell_increment_kg", None),
        "equipment": user.equipment,
        "health_limitations": user.health_limitations,
        "injuries": getattr(user, "injuries", None),
    }


def _apply_plan_generation_overrides(
    user: UserDB,
    profile: PlanGenerationProfileOverrides | None,
    availability: TrainingAvailabilityRequest | None,
) -> None:
    """Apply validated Plan form inputs to an isolated user copy or commit target."""
    if profile is not None:
        if profile.frequency is not None:
            user.frequency = profile.frequency
        for field, storage_field in (
            ("training_focus", "training_focus_json"),
            ("improvement_areas", "improvement_areas_json"),
            ("available_equipment", "available_equipment_json"),
            ("training_locations", "training_locations_json"),
        ):
            value = getattr(profile, field)
            if value is not None:
                normalized = [
                    item.model_dump() if hasattr(item, "model_dump") else item
                    for item in value
                ]
                user.set_list(storage_field, normalized)
        if profile.dumbbell_max_kg_per_dumbbell is not None:
            user.dumbbell_max_kg_per_dumbbell = profile.dumbbell_max_kg_per_dumbbell
        if profile.dumbbell_increment_kg is not None:
            user.dumbbell_increment_kg = profile.dumbbell_increment_kg

    if availability is not None:
        normalized_days = [_normalize_weekday(day) for day in availability.days]
        if any(day is None for day in normalized_days):
            raise HTTPException(status_code=422, detail="Podaj prawidłowe dni tygodnia po polsku.")
        days = list(dict.fromkeys(day for day in normalized_days if day is not None))
        if not days:
            raise HTTPException(status_code=422, detail="Wybierz co najmniej jeden dzień dostępności.")
        windows: dict[str, dict] = {}
        for raw_day, window in availability.windows.items():
            day = _normalize_weekday(raw_day)
            if day is None or day not in days:
                raise HTTPException(
                    status_code=422,
                    detail="Okna godzinowe mogą dotyczyć wyłącznie zaznaczonych dni.",
                )
            windows[day] = window.model_dump()
        user.set_dict(
            "training_availability_json",
            {
                "days": days,
                "windows": windows,
                "session_duration_minutes": availability.session_duration_minutes,
            },
        )


def _assessment_inputs(assessment: AssessmentDB | None) -> dict | None:
    if assessment is None:
        return None
    return {
        "id": assessment.id,
        "version": assessment.assessment_version,
        "training_level": assessment.training_level,
        "training_experience_years": assessment.training_experience_years,
        "sessions_per_week": assessment.sessions_per_week,
        "availability_hours_per_week": assessment.availability_hours_per_week,
        "recovery_score": assessment.recovery_score,
        "basketball_level": assessment.basketball_level,
        "shooting_pct": assessment.shooting_pct,
        "free_throw_pct": assessment.free_throw_pct,
        "sprint_30m_seconds": assessment.sprint_30m_seconds,
        "vertical_jump_cm": assessment.vertical_jump_cm,
        "metrics": assessment.data(),
    }


def _fingerprint(value: object) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _get_git_sha() -> str | None:
    """Zwraca skrót commitu Git (z zmiennej env lub .git/HEAD) lub None."""
    import os as _os

    sha = _os.getenv("EVOLVE_GIT_SHA")
    if sha:
        return sha
    try:
        head_path = _os.path.join(_os.getcwd(), ".git", "HEAD")
        if _os.path.exists(head_path):
            with open(head_path, "r", encoding="utf-8") as f:
                ref = f.read().strip()
            if ref.startswith("ref: "):
                ref_path = _os.path.join(_os.getcwd(), ".git", ref[5:])
                if _os.path.exists(ref_path):
                    with open(ref_path, "r", encoding="utf-8") as f:
                        return f.read().strip()[:40]
            else:
                return ref[:40]
    except Exception:
        pass
    return None


def _planning_progress_fingerprint(progress_evidence: list[dict]) -> str:
    """Hash only stable evidence fields; exclude non-JSON temporal snapshots."""
    stable = [
        {
            "status": item.get("status"),
            "sufficient_data": item.get("sufficient_data"),
            "exercise_key": item.get("exercise_key"),
            "reason_codes": item.get("reason_codes") or [],
            "material_change": bool(item.get("material_change")),
            "changes": item.get("changes") or {},
        }
        for item in progress_evidence
        if isinstance(item, dict)
    ]
    return _fingerprint(stable)


def _planning_progress_evidence(session: Session, user_id: str) -> list[dict]:
    """Build user-scoped, read-only progress evidence for the planner."""
    history = list_completed_training_history(session, user_id, limit=100)
    exercise_keys = sorted({
        str(exercise.get("exercise_key"))
        for item in history
        for exercise in item.get("exercises", [])
        if exercise.get("exercise_key")
    })
    return [
        build_planning_progress_evidence(
            build_progress_evidence(history, exercise_key=exercise_key)
        )
        for exercise_key in exercise_keys
    ]


@router.get("/readiness", tags=["plan"])
def planning_readiness(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Explain exactly which core-loop inputs are ready for plan generation."""
    missing_profile = []
    if not user.name: missing_profile.append("name")
    if not user.goal: missing_profile.append("goal")
    if not user.frequency: missing_profile.append("frequency")
    if not user.weight: missing_profile.append("weight")
    if not user.target_weight: missing_profile.append("target_weight")
    assessment = session.exec(
        select(AssessmentDB)
        .where(AssessmentDB.user_id == user.id)
        .order_by(AssessmentDB.assessment_version.desc())
    ).first()
    profile_inputs = _profile_inputs(user)
    assessment_inputs = _assessment_inputs(assessment)
    current_plan = user.get_dict("weekly_plan_json") if user.weekly_plan_json else {}
    provenance = current_plan.get("_evolve_core", {}) if isinstance(current_plan, dict) else {}
    planning_progress = _planning_progress_evidence(session, user.id)
    progress_fingerprint = _planning_progress_fingerprint(planning_progress)
    profile_stale = bool(provenance.get("profile_fingerprint")) and provenance.get("profile_fingerprint") != _fingerprint(profile_inputs)
    assessment_stale = bool(provenance.get("assessment_fingerprint")) and provenance.get("assessment_fingerprint") != _fingerprint(assessment_inputs)
    progress_stale = bool(provenance.get("progress_fingerprint")) and provenance.get("progress_fingerprint") != progress_fingerprint
    plan_stale = bool(user.weekly_plan_json) and (profile_stale or assessment_stale or progress_stale)
    assessment_ready = assessment is not None
    return {
        "ready": not missing_profile,
        "profile_ready": not missing_profile,
        "missing_profile": missing_profile,
        "assessment_ready": assessment_ready,
        "assessment_version": assessment.assessment_version if assessment else None,
        "assessment_id": assessment.id if assessment else None,
        "plan_exists": bool(user.weekly_plan_json),
        "plan_stale": plan_stale,
        "profile_stale": profile_stale,
        "assessment_stale": assessment_stale,
        "progress_stale": progress_stale,
        "personalization_level": "assessed" if assessment else "profile_only",
        "next": "complete_profile" if missing_profile else ("regenerate_plan" if plan_stale else "generate_plan"),
    }


@router.get("/ui", response_class=HTMLResponse)
def plan_ui():
    return HTMLResponse("""<!doctype html><html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EVOLVE - Planowanie</title><style>
body{margin:0;background:#090b10;color:#f5f7fb;font:15px system-ui;padding:32px}main{width:min(900px,100%);margin:auto}
.card{background:#121620;border:1px solid #283041;border-radius:18px;padding:22px;margin-bottom:16px}h1{margin:0 0 8px}.muted{color:#aeb7c8}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}@media(max-width:700px){.grid{grid-template-columns:1fr}}
.k{font-size:12px;color:#8f9aae;text-transform:uppercase}.v{font-size:24px;font-weight:800;margin-top:4px}
button,a{border-radius:10px;padding:11px 14px;font-weight:800;text-decoration:none;display:inline-block}button{border:0;background:#8b5cf6;color:white;cursor:pointer}a{border:1px solid #30394a;color:#ddd}
#out{white-space:pre-wrap;color:#cbd3e1}.day{border-top:1px solid #293143;padding:14px 0}.ex{display:flex;justify-content:space-between;gap:12px;padding:6px 0;color:#cbd3e1}
</style></head><body><main><div class="card"><div class="k">EVOLVE - CORE LOOP</div><h1>Planowanie treningu</h1><p class="muted">Profil -> Assessment -> Plan. Generator pozostaje deterministyczny; assessment jest zapisywany jako wersjonowany punkt odniesienia.</p></div>
<div class="card"><div class="grid"><div><div class="k">Profil</div><div class="v" id="profile">-</div></div><div><div class="k">Assessment</div><div class="v" id="assessment">-</div></div><div><div class="k">Plan</div><div class="v" id="plan">-</div></div></div><div style="margin-top:18px;display:flex;gap:10px;flex-wrap:wrap"><button id="generate">Wygeneruj plan</button><a href="/app/assessment/ui">Assessment</a><a href="/app/training/today-ui">Mój dzień</a></div><div id="out"></div></div>
<div class="card"><strong>Stałe treningi sportowe</strong><p class="muted">Zarezerwuj dni i godziny treningów koszykarskich lub innego sportu. Plan potraktuje je jako sesje sportowe, a nie dodatkowe treningi siłowe.</p><div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px"><label>Sport<input id="sportFocus" maxlength="80" placeholder="np. koszykówka" style="display:block;width:100%;box-sizing:border-box;margin-top:6px;background:#090b10;color:#f5f7fb;border:1px solid #30394a;border-radius:8px;padding:10px"></label><label>Specjalizacja<input id="sportSpecialization" maxlength="80" placeholder="np. rzuty" style="display:block;width:100%;box-sizing:border-box;margin-top:6px;background:#090b10;color:#f5f7fb;border:1px solid #30394a;border-radius:8px;padding:10px"></label></div><div id="sportScheduleDays" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:14px 0"></div><div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap"><button id="saveSportSchedule" type="button">Zapisz treningi sportowe</button><span id="sportScheduleStatus" class="muted" role="status" aria-live="polite"></span></div></div>
<div class="card"><strong>Dostępność treningowa</strong><p class="muted">Wybierz dni, w których realnie możesz trenować. Plan nie będzie umieszczał sesji poza zaznaczonymi dniami. Jeśli wcześniej nie zapisano dostępności, nie obowiązują dodatkowe ograniczenia.</p><div id="availabilityDays" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:14px 0"></div><div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap"><label for="sessionDuration">Minimalny czas sesji</label><select id="sessionDuration" style="background:#090b10;color:#f5f7fb;border:1px solid #30394a;border-radius:8px;padding:10px"><option value="30">30 min</option><option value="45">45 min</option><option value="60" selected>60 min</option><option value="75">75 min</option><option value="90">90 min</option><option value="120">120 min</option></select><button id="saveAvailability" type="button">Zapisz dostępność</button><span id="availabilityStatus" class="muted" role="status" aria-live="polite"></span></div></div>
<div class="card"><strong>Aktualny plan tygodniowy</strong><div id="days" class="muted" style="margin-top:12px">Ładowanie...</div></div>
<div class="card"><strong>Najbliższe 14 dni</strong><p class="muted">Datowany widok planu. Ukończenie jest potwierdzane wyłącznie przez historię rzeczywistych sesji.</p><div id="rollingStatus" class="muted">Ładowanie horyzontu...</div><div id="rollingHorizon"></div><div style="margin-top:14px"><a href="/app/training/session-ui">Otwórz wykonanie treningu</a></div></div></main>
<script>
const token=localStorage.getItem("fitai_token"), H=()=>({Authorization:"Bearer "+token}), out=document.getElementById("out");
async function api(path,opt={}){return fetch(path,{...opt,headers:{...H(),...(opt.headers||{})}})}
const WEEKDAYS=["Poniedziałek","Wtorek","Środa","Czwartek","Piątek","Sobota","Niedziela"];
function renderSportSchedule(days,windows={},intensities={}){const el=document.getElementById("sportScheduleDays");el.innerHTML=WEEKDAYS.map(day=>{const w=windows[day]||{};const intMap={"light":"Lekki","moderate":"Umiarkowany","demanding":"Wymagający"};const intOpts=["light","moderate","demanding"].map(k=>'<option value="'+k+'" '+(intensities[day]===k?'selected':'')+'>'+intMap[k]+'</option>').join("");return '<div style="padding:10px;border:1px solid #30394a;border-radius:10px;display:grid;gap:8px"><label style="display:flex;align-items:center;gap:8px;font-weight:700"><input type="checkbox" name="sportDay" value="'+esc(day)+'" '+(days.includes(day)?'checked':'')+' style="accent-color:#8b5cf6;width:18px;height:18px"> '+esc(day)+'</label><div style="display:flex;gap:6px;align-items:center"><input aria-label="Sport '+esc(day)+' od" type="time" name="sportStart" data-day="'+esc(day)+'" value="'+esc(w.start||'')+'" style="min-width:0;width:50%;background:#090b10;color:#f5f7fb;border:1px solid #30394a;border-radius:6px;padding:5px"><span>-</span><input aria-label="Sport '+esc(day)+' do" type="time" name="sportEnd" data-day="'+esc(day)+'" value="'+esc(w.end||'')+'" style="min-width:0;width:50%;background:#090b10;color:#f5f7fb;border:1px solid #30394a;border-radius:6px;padding:5px"></div><label style="display:flex;align-items:center;gap:6px;font-size:12px;color:#aeb7c8">Intensywność<select name="sportIntensity" data-day="'+esc(day)+'" style="background:#090b10;color:#f5f7fb;border:1px solid #30394a;border-radius:6px;padding:4px 8px;font-size:12px">'+intOpts+'</select></label></div>'}).join("")}
async function loadSportSchedule(){const status=document.getElementById("sportScheduleStatus");try{const r=await api("/app/profile"),data=await r.json();if(!r.ok)throw new Error(data.detail||"Nie udało się pobrać profilu sportowego");document.getElementById("sportFocus").value=data.sport_focus||"";document.getElementById("sportSpecialization").value=data.sport_specialization||"";const sched=data.sport_training_schedule||{};renderSportSchedule(data.sport_training_days||[],sched.windows||{},sched.intensities||{});status.textContent=(data.sport_training_days||[]).length?"Zapisana konfiguracja sportowa":"Nie ustawiono stałych treningów sportowych."}catch(error){status.textContent="Błąd ładowania: "+error.message}}
document.getElementById("saveSportSchedule").onclick=async()=>{const status=document.getElementById("sportScheduleStatus"),days=Array.from(document.querySelectorAll('input[name="sportDay"]:checked')).map(el=>el.value),windows={},intensities={};const focus=document.getElementById("sportFocus").value.trim(),specialization=document.getElementById("sportSpecialization").value.trim();if(days.length&&!focus){status.textContent="Podaj nazwę sportu przed zapisaniem dni treningowych.";return}for(const day of days){const start=document.querySelector('input[name="sportStart"][data-day="'+day+'"]').value,end=document.querySelector('input[name="sportEnd"][data-day="'+day+'"]').value;if(Boolean(start)!==Boolean(end)){status.textContent="Uzupełnij obie godziny albo pozostaw oba pola puste: "+day+".";return}if(start&&end)windows[day]={start,end}const intEl=document.querySelector('select[name="sportIntensity"][data-day="'+day+'"]');if(intEl)intensities[day]=intEl.value}const button=document.getElementById("saveSportSchedule");button.disabled=true;status.textContent="Zapisywanie...";try{const r=await api("/app/sport-config",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({sport_focus:focus,sport_specialization:specialization,sport_training_days:days,sport_training_windows:windows,sport_training_intensities:intensities})}),data=await r.json();if(!r.ok)throw new Error(data.detail||"Nie udało się zapisać treningów sportowych");renderSportSchedule(data.sport_training_days||days,data.sport_training_windows||{},data.sport_training_intensities||{});status.textContent="Treningi sportowe zapisane. W razie zmian odśwież plan.";await load()}catch(error){status.textContent="Błąd zapisu: "+error.message}finally{button.disabled=false}};
function renderAvailability(days,windows={}){const el=document.getElementById("availabilityDays");el.innerHTML=WEEKDAYS.map(day=>{const w=windows[day]||{};return '<div style="padding:10px;border:1px solid #30394a;border-radius:10px;display:grid;gap:8px"><label style="display:flex;align-items:center;gap:8px;font-weight:700"><input type="checkbox" name="availabilityDay" value="'+esc(day)+'" '+(days.includes(day)?'checked':'')+' style="accent-color:#8b5cf6;width:18px;height:18px"> '+esc(day)+'</label><span class="muted" style="font-size:12px">Okno godzinowe (opcjonalne)</span><div style="display:flex;gap:6px;align-items:center"><input aria-label="'+esc(day)+' od" type="time" name="availabilityStart" data-day="'+esc(day)+'" value="'+esc(w.start||'')+'" style="min-width:0;width:50%;background:#090b10;color:#f5f7fb;border:1px solid #30394a;border-radius:6px;padding:5px"><span>-</span><input aria-label="'+esc(day)+' do" type="time" name="availabilityEnd" data-day="'+esc(day)+'" value="'+esc(w.end||'')+'" style="min-width:0;width:50%;background:#090b10;color:#f5f7fb;border:1px solid #30394a;border-radius:6px;padding:5px"></div></div>'}).join("")}
async function loadAvailability(){const status=document.getElementById("availabilityStatus");try{const r=await api("/app/plan/availability"),data=await r.json();if(!r.ok)throw new Error(data.detail||"Nie udało się pobrać dostępności");const days=Array.isArray(data.days)&&data.days.length?data.days:WEEKDAYS;renderAvailability(days,data.windows||{});const duration=document.getElementById("sessionDuration");if(duration)duration.value=String(data.session_duration_minutes||60);status.textContent=Array.isArray(data.days)&&data.days.length?"Zapisana dostępność":"Nie ustawiono ograniczeń - wszystkie dni są dostępne."}catch(error){status.textContent="Błąd ładowania: "+error.message}}
document.getElementById("saveAvailability").onclick=async()=>{const status=document.getElementById("availabilityStatus"),days=Array.from(document.querySelectorAll('input[name="availabilityDay"]:checked')).map(el=>el.value),windows={};if(!days.length){status.textContent="Zaznacz co najmniej jeden dzień.";return}for(const day of days){const start=document.querySelector('input[name="availabilityStart"][data-day="'+day+'"]').value,end=document.querySelector('input[name="availabilityEnd"][data-day="'+day+'"]').value;if(Boolean(start)!==Boolean(end)){status.textContent="Uzupełnij obie godziny albo pozostaw oba pola puste: "+day+".";return}if(start&&end)windows[day]={start,end}}const button=document.getElementById("saveAvailability");button.disabled=true;status.textContent="Zapisywanie...";try{const r=await api("/app/plan/availability",{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({days,windows,session_duration_minutes:Number(document.getElementById("sessionDuration").value)})}),data=await r.json();if(!r.ok)throw new Error(data.detail||"Nie udało się zapisać dostępności");renderAvailability(data.days||days,data.windows||{});status.textContent="Dostępność zapisana. Plan może wymagać ponownego wygenerowania.";await load()}catch(error){status.textContent="Błąd zapisu: "+error.message}finally{button.disabled=false}};
async function load(){if(!token){out.textContent="Zaloguj się, aby korzystać z planowania.";return}
 const rr=await api("/app/plan/readiness"), r=await rr.json(); document.getElementById("profile").textContent=r.profile_ready?"GOTOWY":"UZUPEŁNIJ"; document.getElementById("assessment").textContent=r.assessment_ready?"v"+r.assessment_version:"BRAK";
 const p=await (await api("/app/plan/current")).json(); document.getElementById("plan").textContent=p.days?.length? "GOTOWY":"BRAK"; render(p);
 await loadRolling();
 await loadAvailability();
 await loadSportSchedule();
}
function esc(v){return String(v==null?"":v).replace(/[&<>"']/g,function(ch){if(ch==="&")return "&amp;";if(ch==="<")return "&lt;";if(ch===">")return "&gt;";if(ch.charCodeAt(0)===34)return "&quot;";return "&#39;"})}
function render(p){const el=document.getElementById("days"); if(!p.days?.length){el.textContent="Brak planu. Wygeneruj pierwszy plan.";return} el.innerHTML=p.days.map(d=>'<div class="day"><b>'+esc(d.day)+'</b> - '+esc(d.workout?.title||'Trening')+'<div>'+((d.workout?.exercises||[]).map(e=>'<div class="ex"><span>'+esc(e.name)+'</span><span>'+(Number(e.sets)||0)+' x '+(Number(e.reps)||0)+(e.weight_kg?' - '+esc(e.weight_kg)+' kg':'')+'</span></div>').join(''))+'</div></div>').join('')}
async function loadRolling(){const status=document.getElementById("rollingStatus"),el=document.getElementById("rollingHorizon");try{const response=await api("/app/plan/rolling?horizon_days=14"),data=await response.json();if(!response.ok)throw new Error(data.detail||"Nie udało się pobrać horyzontu");status.textContent="Okres: "+data.horizon_start+" - "+data.horizon_end+" - "+(data.sufficient_data?"dane dostępne":"brak wystarczających danych")+" - plan: "+((data.effective_plan?.source==="adaptive"?"adaptacyjny v"+data.effective_plan.version:"bazowy")+(data.effective_plan?.stale?" - plan nieaktualny - odśwież go przed treningiem":""))+(data.schedule_diagnostics?" - treningi: "+data.schedule_diagnostics.scheduled_training_days+"/"+data.schedule_diagnostics.requested_training_days+(data.schedule_diagnostics.unmet_training_days>0?" - uwaga: plan nie spełnia pełnego celu tygodniowego":""):"");const upcoming=data.upcoming_sessions||[],plannedDays=data.planned_days||upcoming,completed=data.completed_sessions||[];const rows=plannedDays.map(item=>'<div class="day"><b>'+esc(item.scheduled_date)+'</b> - '+esc(item.day||"Trening")+' <span class="muted">- '+esc(item.status==="rest"?"odpoczynek":item.status==="completed"?"ukończono":"zaplanowany")+'</span><div style="margin-top:5px;font-weight:700">'+esc(item.workout?.title||(item.day_type==="rest"?"Regeneracja / odpoczynek":"Sesja treningowa"))+'</div>'+((item.workout?.scheduled_time?.start&&item.workout?.scheduled_time?.end)?'<div class="muted">Godzina: '+esc(item.workout.scheduled_time.start)+'-'+esc(item.workout.scheduled_time.end)+'</div>':'')+((item.workout?.exercises||[]).map(e=>'<div class="ex"><span>'+esc(e.name)+'</span><span>'+(Number(e.sets)||0)+' x '+(Number(e.reps)||0)+'</span></div>').join(''))+'</div>').join("");const done=completed.map(item=>'<div class="day"><b>'+esc(item.session_date||"")+'</b> - <span style="color:#86efac">Ukończono</span><div>'+esc(item.session_name||item.title||"Zarejestrowana sesja")+'</div></div>').join("");const diagnostics=data.schedule_diagnostics,reasonLabels={unavailable_day:"brak dostępności",insufficient_window:"za krótkie okno czasowe",invalid_constraint:"nieprawidłowe ustawienia harmonogramu",weekly_target_reached:"cel tygodniowy już osiągnięty"};const diagnosticHtml=diagnostics&&diagnostics.unmet_training_days>0?'<div class="day"><b>Dlaczego plan ma mniej treningów?</b>'+((diagnostics.excluded_days||[]).map(item=>'<div>'+esc(item.day)+' - '+esc(reasonLabels[item.reason_code]||"ograniczenie harmonogramu")+'</div>').join(''))+'</div>':"";el.innerHTML=diagnosticHtml+(plannedDays.length?rows:'<p class="muted">Brak zaplanowanych dni w tym horyzoncie.</p>')+(done?'<h3>Historia ukończonych sesji</h3>'+done:"");}catch(error){status.textContent="Nie udało się załadować horyzontu: "+error.message;el.textContent=""}}
document.getElementById("generate").onclick=async()=>{const r=await api("/app/plan/generate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({force:true})});const d=await r.json();out.textContent=r.ok?"Plan wygenerowany. Personalizacja: "+(d.personalization_level||"profile_only"):"Błąd: "+(d.detail||"nie udało się wygenerować");if(r.ok){render(d.plan);document.getElementById("plan").textContent="GOTOWY";await loadRolling()}};
load();
</script></body></html>""")



@router.get("/rolling", tags=["plan"])
def app_get_rolling_plan(
    horizon_days: int = 14,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return a fresh user-scoped rolling view; never treat planned items as completed."""
    # Resolve the same applied adaptive plan used by canonical execution, but do not
    # spread today's transient recovery-volume constraint across future scheduled days.
    from app.training.routes import _base_plan_is_stale, _effective_plan, _load_base_plan

    base_plan = _load_base_plan(user)
    effective_plan, plan_meta = _effective_plan(user, session, apply_recovery=False)
    completed_history = list_completed_training_history(session, user.id, limit=100)
    result = build_rolling_horizon(
        effective_plan if isinstance(effective_plan, dict) else None,
        horizon_start=datetime.now().date(),
        horizon_days=horizon_days,
        completed_sessions=completed_history,
    )
    result["effective_plan"] = {
        "source": plan_meta.get("source", "base"),
        "version": plan_meta.get("version", 0),
        "stale": _base_plan_is_stale(user, session, base_plan),
    }
    planner_meta = effective_plan.get("_planner", {}) if isinstance(effective_plan, dict) else {}
    result["schedule_diagnostics"] = (
        planner_meta.get("schedule_diagnostics")
        if isinstance(planner_meta, dict) else None
    )
    return result


@router.post("/generate", tags=["plan"])
def app_generate_plan(
    payload: PlanGenerateRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    # Rebuild a detached model instance instead of model_copy(): SQLAlchemy
    # instrumentation can otherwise keep the clone's attribute state tied to
    # the request session's ORM identity.
    planning_user = UserDB(
        **{field: getattr(user, field) for field in UserDB.model_fields}
    )
    object.__setattr__(planning_user, "_plan_scope", payload.plan_scope)
    _apply_plan_generation_overrides(
        planning_user,
        payload.profile_overrides,
        payload.availability,
    )
    if not _is_profile_ready_for_plan(planning_user):
        raise HTTPException(status_code=400, detail="Najpierw uzupełnij pełny profil.")

    assessment = session.exec(
        select(AssessmentDB)
        .where(AssessmentDB.user_id == user.id)
        .order_by(AssessmentDB.assessment_version.desc(), AssessmentDB.created_at.desc())
    ).first()

    profile_inputs = _profile_inputs(planning_user)
    assessment_inputs = _assessment_inputs(assessment)
    current = user.get_dict("weekly_plan_json") if user.weekly_plan_json else {}
    plan = current
    current_provenance = current.get("_evolve_core", {}) if isinstance(current, dict) else {}
    planning_progress = _planning_progress_evidence(session, user.id)
    progress_fingerprint = _planning_progress_fingerprint(planning_progress)
    current_git_sha = _get_git_sha()
    stale = (
        current_provenance.get("profile_fingerprint") != _fingerprint(profile_inputs)
        or current_provenance.get("assessment_fingerprint") != _fingerprint(assessment_inputs)
        or current_provenance.get("progress_fingerprint") != progress_fingerprint
        or (current_git_sha is not None and current_provenance.get("git_sha") != current_git_sha)
    )
    has_overrides = payload.profile_overrides is not None or payload.availability is not None
    reused_existing = (
        bool(user.weekly_plan_json)
        and not payload.force
        and not stale
        and not has_overrides
    )

    if not reused_existing:
        # --- Diagnostyka: otocz generowanie kontekstem trace ---
        import uuid as _uuid

        _run_id = str(_uuid.uuid4())
        _trace_id = str(_uuid.uuid4())
        _diag_ctx = _DiagCtx(
            run_id=_run_id,
            user_id=user.id,
            trace_id=_trace_id,
            git_sha=_get_git_sha(),
        )
        try:
            with _diag_capture(_diag_ctx):
                plan = build_deterministic_plan(planning_user, assessment, planning_progress)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        # Zbierz zdarzenia z kontekstu i zbuduj GenerationTrace
        _events = [e for e in (_diag_ctx.events or [])]
        _gen_trace = build_generation_trace(
            trace_id=_trace_id,
            user_id=user.id,
            run_id=_run_id,
            git_sha=_get_git_sha(),
            generator_variant=os.environ.get("PLAN_GENERATOR", "v2"),
            planner_version=plan.get("_planner", {}).get("version") if isinstance(plan.get("_planner"), dict) else None,
        )
        _gen_trace.status = TraceStatus("completed")
        _gen_trace.decisions = _events
        _gen_trace.output_summary = {
            "days_count": len(plan.get("days", [])),
            "weekly_summary": plan.get("_planner", {}).get("weekly_summary", {}),
            "volume_budget": plan.get("_planner", {}).get("volume_budget", {}),
            "schedule_diagnostics": plan.get("_planner", {}).get("schedule_diagnostics", {}),
            "diagnostics_count": len(plan.get("_planner", {}).get("notes", []) or []),
            "group_day_count": plan.get("_planner", {}).get("group_day_count", {}),
        }
        # Snapshot danych wejściowych
        _gen_trace.inputs.profile_fingerprint = _fingerprint(profile_inputs)
        _gen_trace.inputs.assessment_fingerprint = _fingerprint(assessment_inputs) if assessment_inputs else None
        _gen_trace.inputs.progress_fingerprint = progress_fingerprint
        _gen_trace.inputs.profile = profile_inputs
        _gen_trace.inputs.assessment = assessment_inputs

        # Zapisz trace (błędy zapisywania nie przerywają odpowiedzi)
        try:
            _diag_save_trace(
                session,
                user_id=user.id,
                trace_id=_trace_id,
                trace_type="generation",
                trace_dict=_gen_trace,
                run_id=_run_id,
            )
        except Exception:
            pass

        completed_history = list_completed_training_history(session, user.id, limit=100)
        plan["rolling_plan"] = build_rolling_horizon(
            plan,
            horizon_start=datetime.now().date(),
            completed_sessions=completed_history,
        )
        plan["generated_at"] = datetime.now().isoformat()
        plan["_evolve_core"] = {
            "schema_version": 2,
            "planning_source": "deterministic-v2",
            "git_sha": _get_git_sha(),
            "profile_inputs": profile_inputs,
            "profile_fingerprint": _fingerprint(profile_inputs),
            "assessment_id": assessment.id if assessment else None,
            "assessment_version": assessment.assessment_version if assessment else None,
            "assessment_inputs": assessment_inputs,
            "assessment_fingerprint": _fingerprint(assessment_inputs),
            "progress_fingerprint": progress_fingerprint,
            "progress_evidence_count": len(planning_progress),
        }
        if payload.plan_name and payload.plan_name.strip():
            plan["plan_name"] = payload.plan_name.strip()

        # Blokuj zapis planu z błędami walidacji krytycznymi (brak sprzętu,
        # brak ciągnięcia mimo dostępnego sprzętu, brak wzorców ruchowych,
        # posturalne jako ciągające). Stare plany bez metadanych walidacji
        # (passed niewystępujące) nie są blokowane wstecznie.
        plan_validation = plan.get("_planner", {}).get("plan_validation", {})
        if plan_validation.get("passed") is False:
            blocking_errors = plan_validation.get("errors", [])
            detail = "Plan nie przeszedł walidacji końcowej: " + "; ".join(blocking_errors)
            raise HTTPException(status_code=400, detail=detail) from None

        if not payload.preview:
            _apply_plan_generation_overrides(
                user,
                payload.profile_overrides,
                payload.availability,
            )
            user.set_dict("weekly_plan_json", plan)
            user.updated_at = datetime.now()
            try:
                session.add(user)
                session.commit()
                session.refresh(user)
            except SQLAlchemyError as exc:
                session.rollback()
                raise HTTPException(status_code=500, detail="Database error - please try again later") from exc

    elif payload.plan_name and payload.plan_name.strip() and not payload.preview:
        plan["plan_name"] = payload.plan_name.strip()
        user.set_dict("weekly_plan_json", plan)
        user.updated_at = datetime.now()
        try:
            session.add(user)
            session.commit()
            session.refresh(user)
        except SQLAlchemyError as exc:
            session.rollback()
            raise HTTPException(status_code=500, detail="Database error - please try again later") from exc

    result_plan = plan if payload.preview else user.get_dict("weekly_plan_json")

    return {
        "status": "ok",
        "plan": result_plan,
        "personalization_level": "assessed" if assessment else "profile_only",
        "reused_existing": reused_existing,
        "preview": payload.preview,
    }


@router.get("/current", tags=["plan"])
def app_get_plan(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """
    GET /app/plan

    Zwraca tygodniowy plan użytkownika.
    Gwarantuje klucze: days, diet, training, generated_at, weekly_goal
    - nawet gdy plan jest pusty - żeby frontend nigdy nie dostał KeyError.
    """
    _EMPTY: dict = {
        "days": [],
        "diet": "",
        "training": "",
        "generated_at": None,
        "weekly_goal": None,
        "source": "empty",
    }

    try:
        if not user.weekly_plan_json:
            print(f"[FitAI][app_get_plan] user_id={user.id} - brak weekly_plan_json, zwracam pustą strukturę")
            return _EMPTY

        raw = user.get_dict("weekly_plan_json")
        if not raw or not isinstance(raw, dict):
            print(f"[FitAI][app_get_plan] user_id={user.id} - weekly_plan_json jest null/pusty po deserializacji")
            return _EMPTY

        diet_by_day: dict = {}
        training_by_day: dict = {}

        for day_entry in raw.get("days", []):
            day_name = day_entry.get("day", "")
            if not day_name:
                continue
            diet_by_day[day_name] = day_entry.get("meals", [])
            training_by_day[day_name] = {
                "title": day_entry.get("workout", {}).get("title", ""),
                "focus": day_entry.get("workout", {}).get("focus", ""),
                "exercises": day_entry.get("workout", {}).get("exercises", []),
                "day_type": day_entry.get("day_type", ""),
                "macros": day_entry.get("macros", {}),
                "is_sport_session": day_entry.get("is_sport_session", False),
            }

        result = {
            **raw,
            "diet": diet_by_day if diet_by_day else {},
            "training": training_by_day if training_by_day else {},
            "source": "database",
            "validation": raw.get("_planner", {}).get("plan_validation", {}),
        }
        result.setdefault("days", [])
        result.setdefault("generated_at", None)
        result.setdefault("weekly_goal", None)

        # Ocena aktualności planu (provenance fingerprint)  -  inline, by uniknąć importu cyklicznego.
        provenance = raw.get("_evolve_core") if isinstance(raw, dict) else None
        plan_stale = True  # Domyślnie plan bez provenance jest stale
        if isinstance(provenance, dict):
            latest_assessment = session.exec(
                select(AssessmentDB)
                .where(AssessmentDB.user_id == user.id)
                .order_by(AssessmentDB.assessment_version.desc(), AssessmentDB.created_at.desc())
            ).first()
            current_assessment = _assessment_inputs(latest_assessment)

            plan_stale = False
            if provenance.get("assessment_id") != (latest_assessment.id if latest_assessment else None):
                plan_stale = True
            elif provenance.get("assessment_version") != (latest_assessment.assessment_version if latest_assessment else None):
                plan_stale = True
            elif (
                provenance.get("assessment_fingerprint")
                and provenance.get("assessment_fingerprint") != _fingerprint(current_assessment)
            ):
                plan_stale = True
            elif (
                provenance.get("profile_fingerprint")
                and provenance.get("profile_fingerprint") != _fingerprint(_profile_inputs(user))
            ):
                plan_stale = True

        result["plan_stale"] = plan_stale

        # Ocena kompatybilności sprzętowej wszystkich ćwiczeń w planie.
        all_exercises: list[dict] = []
        for day_entry in raw.get("days", []):
            workout = day_entry.get("workout") if isinstance(day_entry, dict) else None
            if isinstance(workout, dict):
                for ex in workout.get("exercises", []):
                    if isinstance(ex, dict):
                        all_exercises.append({**ex, "day": day_entry.get("day", "")})

        raw_day_equipment = (raw.get("_planner") or {}).get("day_equipment_map", {})
        equipment_by_day = {
            str(day): set(items)
            for day, items in raw_day_equipment.items()
            if isinstance(day, str) and isinstance(items, list)
        } if isinstance(raw_day_equipment, dict) else None
        compat_results = validate_plan_exercises(user, all_exercises, equipment_by_day)
        incompatible = [r for r in compat_results if not r.compatible]
        result["equipment_compatible"] = len(incompatible) == 0
        result["incompatible_exercises"] = [
            {
                "exercise_key": r.exercise_key,
                "exercise_name": r.exercise_name,
                "required_equipment": sorted(r.required_equipment),
                "missing_equipment": sorted(r.missing_equipment),
                "reason": r.reason,
            }
            for r in incompatible
        ]

        print(f"[FitAI][app_get_plan] user_id={user.id} - OK, dni={len(raw.get('days', []))}")
        return result

    except json.JSONDecodeError as exc:
        print(f"[FitAI][app_get_plan] ERROR user_id={user.id} - Uszkodzony JSON: {exc}")
        return {**_EMPTY, "error_hint": "corrupted_plan_json", "source": "error"}
    except SQLAlchemyError as exc:
        print(f"[FitAI][app_get_plan] DB ERROR user_id={user.id} - {type(exc).__name__}: {exc}")
        raise HTTPException(status_code=500, detail="Database error - please try again later") from exc
    except Exception as exc:
        print(f"[FitAI][app_get_plan] ERROR user_id={user.id} - {type(exc).__name__}: {exc}")
        return {**_EMPTY, "source": "error"}


def _export_value(value: object, empty: str = "—") -> str:
    if value is None:
        return empty
    if isinstance(value, (list, tuple, set)):
        items = [str(v) for v in value if v is not None]
        return empty if not items else ", ".join(items)
    text = str(value).strip()
    return text if text else empty


def _export_bool(value: object, true_label: str = "tak", false_label: str = "nie") -> str:
    return true_label if bool(value) else false_label


def _build_export_txt(plan: dict, user: UserDB) -> str:
    """Buduje czytelną zawartość pliku .txt z eksportem planu treningowego.

    Dane profilu pochodzą ze snapshotu `_evolve_core.profile_inputs` zapisanego
    w momencie generowania planu — nie z bieżącego profilu, który mógł się
    zmienić. Pola, których brak w snapshotcie (imię, płeć, wzrost), pokazano
    jako bieżące dane konta z wyraźnym oznaczeniem.
    """
    lines: list[str] = []

    core = plan.get("_evolve_core")
    if not isinstance(core, dict):
        core = {}
    profile_inputs = core.get("profile_inputs")
    if not isinstance(profile_inputs, dict):
        profile_inputs = {}
    assessment_inputs = core.get("assessment_inputs")
    if not isinstance(assessment_inputs, dict):
        assessment_inputs = {}
    planner = plan.get("_planner")
    if not isinstance(planner, dict):
        planner = {}

    days = plan.get("days")
    if not isinstance(days, list):
        days = []

    generated_at = plan.get("generated_at")
    plan_source = core.get("planning_source") or plan.get("source") or "nieznany"
    schema_version = core.get("schema_version")

    training_days = [
        d for d in days
        if isinstance(d, dict) and str(d.get("day_type", "")).lower() != "rest"
    ]
    rest_days = [
        d for d in days
        if isinstance(d, dict) and str(d.get("day_type", "")).lower() == "rest"
    ]

    # ----- Nagłówek -----
    lines.append("EVOLVE — EKSPORT PLANU TRENINGOWEGO")
    lines.append("=" * 44)
    lines.append("")
    lines.append(f"Data wygenerowania: {_export_value(generated_at)}")
    lines.append(f"Źródło danych: zapisany plan użytkownika (weekly_plan_json)")
    lines.append(f"Nazwa planu: {_export_value(plan.get('plan_name'), 'EVOLVE Plan')}")
    lines.append(f"Silnik planu: {plan_source}")
    lines.append(f"Wersja schematu planu: {_export_value(schema_version)}")
    git_sha = core.get("git_sha")
    if git_sha:
        lines.append(f"Kod źródłowy (git): {str(git_sha)[:10]}")
    lines.append("")
    lines.append("Wygenerowane przez EVOLVE — determinanty treningowe i zestawienie ćwiczeń.")
    lines.append("Plik zawiera wyłącznie dane planu i profilu; nie zawiera haseł ani innych poufnych danych dostępowych.")
    lines.append("")

    # ----- A. Informacje o użytkowniku -----
    lines.append("-" * 44)
    lines.append("A. INFORMACJE O UŻYTKOWNIKU")
    lines.append("-" * 44)
    lines.append("")
    lines.append("Dane użyte do wygenerowania planu (snapshot z momentu generowania):")
    lines.append(f"  Wiek: {_export_value(profile_inputs.get('age'))} lat")
    lines.append(f"  Płeć: {_export_value(profile_inputs.get('gender'))}")
    lines.append(f"  Wzrost: — cm (nie było w snapshotcie wejść generatora)")
    lines.append(f"  Masa ciała: {_export_value(profile_inputs.get('weight'))} kg")
    lines.append(f"  Docelowa masa ciała: {_export_value(profile_inputs.get('target_weight'))} kg")
    lines.append(f"  Cel treningowy: {_export_value(profile_inputs.get('goal'))}")
    lines.append(f"  Częstotliwość treningów: {_export_value(profile_inputs.get('frequency'))}")
    lines.append(f"  Poziom zaawansowania (trening_experience): {_export_value(profile_inputs.get('training_experience'))}")
    lines.append(f"  Doświadczenie siłowe (strength_training_experience): {_export_value(profile_inputs.get('strength_training_experience'))}")
    lines.append(f"  Priorytety mięśniowe: {_export_value(profile_inputs.get('training_focus'))}")
    lines.append(f"  Obszary do poprawy: {_export_value(profile_inputs.get('improvement_areas'))}")
    lines.append(f"  Dostępny sprzęt: {_export_value(profile_inputs.get('available_equipment'))}")
    lines.append(f"  Sprzęt profilu (equipment): {_export_value(profile_inputs.get('equipment'))}")
    lines.append(f"  Ćwiczenia do uniknięcia: {_export_value(profile_inputs.get('avoid_exercises'))}")
    lines.append(f"  Lokalizacje treningowe: {_export_value(profile_inputs.get('training_locations'))}")
    lines.append(f"  Dostępność treningowa (dni): {_export_value((profile_inputs.get('training_availability') or {}).get('days'))}")
    avail = profile_inputs.get('training_availability')
    if isinstance(avail, dict):
        lines.append(f"  Czas sesji: {_export_value(avail.get('session_duration_minutes'))} min")
        windows = avail.get('windows')
        if isinstance(windows, dict) and windows:
            lines.append("  Okna godzinowe:")
            for day, win in sorted(windows.items()):
                if isinstance(win, dict):
                    lines.append(f"    - {day}: {_export_value(win.get('start'))} - {_export_value(win.get('end'))}")
    lines.append(f"  Ograniczenia zdrowotne: {_export_value(profile_inputs.get('health_limitations'))}")
    lines.append(f"  Kontuzje: {_export_value(profile_inputs.get('injuries'))}")
    lines.append(f"  Sport: {_export_value(profile_inputs.get('sport_focus'))}")
    lines.append(f"  Specjalizacja sportowa: {_export_value(profile_inputs.get('sport_specialization'))}")
    lines.append(f"  Dni treningu sportowego: {_export_value(profile_inputs.get('sport_training_days'))}")
    sched = profile_inputs.get('sport_training_schedule')
    if isinstance(sched, dict):
        lines.append("  Harmonogram treningu sportowego:")
        for day, win in sorted(sched.items()):
            if isinstance(win, dict):
                lines.append(f"    - {day}: {_export_value(win.get('start'))} - {_export_value(win.get('end'))}")
    lines.append(f"  Pozycja w koszykówce: {_export_value(profile_inputs.get('basketball_position'))}")
    lines.append(f"  Typ hantli: {_export_value(profile_inputs.get('dumbbell_type'))}")
    lines.append(f"  Maksymalna waga jednej hantli: {_export_value(profile_inputs.get('dumbbell_max_kg_per_dumbbell'))} kg")
    lines.append(f"  Inkrement hantli: {_export_value(profile_inputs.get('dumbbell_increment_kg'))} kg")
    lines.append("")
    lines.append("Bieżące dane konta (imię, płeć i wzrost nie były częścią snapshotu wejść")
    lines.append("generatora; pokazano aktualne wartości — mogą się różnić od stanu przy generowaniu):")
    lines.append(f"  Imię: {_export_value(getattr(user, 'name', None))}")
    lines.append(f"  Płeć: {_export_value(getattr(user, 'gender', None))}")
    lines.append(f"  Wzrost: {_export_value(getattr(user, 'height', None))} cm")
    lines.append("")

    # ----- B. Informacje o planie -----
    lines.append("-" * 44)
    lines.append("B. INFORMACJE O PLANIE")
    lines.append("-" * 44)
    lines.append("")
    lines.append(f"Nazwa planu: {_export_value(plan.get('plan_name'), 'EVOLVE Plan')}")
    lines.append(f"Silnik / typ planu: {plan_source}")
    lines.append(f"Data wygenerowania: {_export_value(generated_at)}")
    lines.append(f"Liczba dni w planie: {len(days)}")
    lines.append(f"Liczba dni treningowych: {len(training_days)}")
    lines.append(f"Liczba dni regeneracji: {len(rest_days)}")
    non_strength_days = len(rest_days) if rest_days else max(0, 7 - len(training_days))
    lines.append(f"Liczba dni bez treningu siłowego w tygodniu: {non_strength_days}")
    lines.append("")
    lines.append("Podział treningowy (kolejność dni):")
    for idx, day in enumerate(days, start=1):
        if not isinstance(day, dict):
            continue
        day_name = _export_value(day.get("day"))
        day_type = str(day.get("day_type", "")).lower()
        workout = day.get("workout")
        title = _export_value(workout.get("title")) if isinstance(workout, dict) else "—"
        focus = _export_value(workout.get("focus")) if isinstance(workout, dict) else ""
        label = "trening" if day_type != "rest" else "regeneracja / odpoczynek"
        focus_text = f" — {focus}" if focus and focus != "—" else ""
        lines.append(f"  {idx}. {day_name} ({label}): {title}{focus_text}")
    lines.append("")

    weekly_summary = planner.get("weekly_summary")
    volume_budget = planner.get("volume_budget")
    notes = planner.get("notes")
    lines.append("Główne założenia planu:")
    lines.append(f"  Cel treningowy: {_export_value(profile_inputs.get('goal'))}")
    lines.append(f"  Częstotliwość: {_export_value(profile_inputs.get('frequency'))} treningów w tygodniu")
    if isinstance(weekly_summary, dict) and weekly_summary:
        lines.append(f"  Podsumowanie tygodnia (uwaga: sets_per_group = objętość efektywna grup nadrzędnych, nie same serie bezpośrednie): {weekly_summary}")
    day_eq_map = planner.get("day_equipment_map")
    if isinstance(day_eq_map, dict) and day_eq_map:
        lines.append("  Sprzęt rozwiązany dla sesji (per dzień):")
        for d_name, d_eq in day_eq_map.items():
            lines.append(f"    - {d_name}: {', '.join(d_eq) if isinstance(d_eq, list) else d_eq}")
    if isinstance(volume_budget, dict) and volume_budget:
        lines.append(f"  Budżet objętości: {volume_budget}")
        alloc_m = volume_budget.get("allocated_by_muscle") or {}
        ceil_m = volume_budget.get("ceiling_by_muscle") or {}
        dir_m = volume_budget.get("direct_sets") or {}
        sec_m = volume_budget.get("secondary_volume") or {}
        shortfalls = volume_budget.get("shortfall_reasons") or {}
        dir_sg_sess = (weekly_summary or {}).get("direct_sessions_per_subgroup") or {}
        sec_sg_sess = (weekly_summary or {}).get("secondary_sessions_per_subgroup") or {}
        if isinstance(alloc_m, dict) and alloc_m:
            lines.append("  Rozkład podgrup (bezpośrednie / pomocnicze / efektywne vs cel / sufit):")
            for sg_key in alloc_m:
                d_val = int(dir_m.get(sg_key, 0) or 0)
                s_val = float(sec_m.get(sg_key, 0.0) or 0.0)
                eff_val = round(d_val + s_val, 2)
                t_val = int(alloc_m.get(sg_key, 0) or 0)
                c_val = int(ceil_m.get(sg_key, 0) or 0)
                ds_cnt = int(dir_sg_sess.get(sg_key, 0) or 0)
                ss_cnt = int(sec_sg_sess.get(sg_key, 0) or 0)
                diff = d_val - t_val
                if c_val > 0 and eff_val > c_val:
                    status = f"PONAD SUFIT (+{eff_val - c_val:.2f})"
                else:
                    status = "ok" if diff == 0 else (f"+{diff}" if diff > 0 else f"{diff}")
                reason_txt = f" — powód: {shortfalls[sg_key]}" if sg_key in shortfalls else ""
                lines.append(
                    f"    - {sg_key}: bezp={d_val} ({ds_cnt} ses.), pom={s_val:.2f} (+{ss_cnt} ses. pom.), ef={eff_val:.2f} | cel={t_val}, sufit={c_val} ({status}){reason_txt}"
                )
    if isinstance(notes, list) and notes:
        lines.append("  Uwagi generatora:")
        for note in notes:
            lines.append(f"    - {note}")
    elif not weekly_summary and not volume_budget and not notes:
        lines.append("  Brak dodatkowych założeń zapisanych w planie.")
    lines.append("")

    # ----- Walidacja końcowa planu -----
    plan_validation = planner.get("plan_validation")
    if isinstance(plan_validation, dict):
        lines.append("Walidacja końcowa planu:")
        lines.append(f"  Status jakości treningowej: {_export_value(plan_validation.get('training_quality_status') or plan_validation.get('classification'))}")
        lines.append(f"  Walidacja strukturalna: {_export_bool(plan_validation.get('structural_validation_passed', plan_validation.get('passed')))}")
        errors = plan_validation.get("errors") or []
        warnings = plan_validation.get("warnings") or []
        if isinstance(errors, list) and errors:
            lines.append("  Błędy blokujące:")
            for err in errors:
                lines.append(f"    - {err}")
        if isinstance(warnings, list) and warnings:
            lines.append("  Ostrzeżenia jakości:")
            for warn in warnings:
                lines.append(f"    - {warn}")
    lines.append("")

    # ----- C. Szczegółowy plan treningowy -----
    lines.append("-" * 44)
    lines.append("C. SZCZEGÓŁOWY PLAN TRENINGOWY")
    lines.append("-" * 44)
    lines.append("")

    day_index = 0
    for day in days:
        if not isinstance(day, dict):
            continue
        day_index += 1
        day_name = _export_value(day.get("day"))
        day_type = str(day.get("day_type", "")).lower()
        is_sport = bool(day.get("is_sport_session"))
        workout = day.get("workout")
        if not isinstance(workout, dict):
            workout = {}
        title = _export_value(workout.get("title"))
        focus = _export_value(workout.get("focus"))
        estimated_minutes = _export_value(workout.get("estimated_minutes"))
        locations = workout.get("locations")
        if not isinstance(locations, list):
            locations = []
        location_names = ", ".join(
            str(loc.get("name")) for loc in locations if isinstance(loc, dict) and loc.get("name")
        ) if locations else ""

        if day_type == "rest":
            lines.append(f"Dzień {day_index} — {day_name}")
            lines.append("  Typ: regeneracja / odpoczynek")
            lines.append("")
            continue

        kind_label = "sesja sportowa / drille" if is_sport else "trening siłowy"
        lines.append(f"Dzień {day_index} — {day_name} ({kind_label})")
        lines.append(f"  Tytuł: {title}")
        if focus and focus != "—":
            lines.append(f"  Kierunek: {focus}")
        if estimated_minutes and estimated_minutes != "—":
            lines.append(f"  Szacowany czas: {estimated_minutes} min")
        if location_names:
            lines.append(f"  Lokalizacja/e: {location_names}")
        warmup_guidance = workout.get("warmup_guidance")
        if warmup_guidance:
            lines.append(f"  Rozgrzewka: {warmup_guidance}")
        lines.append("")

        exercises = workout.get("exercises")
        if not isinstance(exercises, list):
            exercises = []
        if not exercises:
            lines.append("  Brak przypisanych ćwiczeń.")
            lines.append("")
            continue

        lines.append("  Ćwiczenia (kolejność wykonania):")
        for ex_idx, ex in enumerate(exercises, start=1):
            if not isinstance(ex, dict):
                continue
            lines.append(f"    {ex_idx}. {_export_value(ex.get('name'))}")
            key = _export_value(ex.get("exercise_key"))
            if key and key != "—":
                lines.append(f"       Klucz ćwiczenia: {key}")
            sets = _export_value(ex.get("sets"))
            reps = _export_value(ex.get("reps"))
            reps_range = _export_value(ex.get("reps_range"))
            lines.append(f"       Serie: {sets}")
            rep_line = "       Zakres powtórzeń: "
            if reps_range and reps_range != "—":
                rep_line += reps_range
            elif reps and reps != "—":
                rep_line += reps
            else:
                rep_line += "—"
            lines.append(rep_line)

            weight_kg = ex.get("weight_kg")
            weight_basis = _export_value(ex.get("weight_basis"))
            weight_instruction = _export_value(ex.get("weight_instruction"))
            if weight_kg is not None:
                lines.append(f"       Sugerowany ciężar początkowy: {weight_kg} kg ({weight_basis})")
            elif weight_basis and weight_basis != "—":
                lines.append(f"       Ciężar początkowy: {weight_basis}")
            else:
                lines.append("       Sugerowany ciężar początkowy: —")
            if weight_instruction and weight_instruction != "—":
                lines.append(f"       Wskazówka doboru ciężaru: {weight_instruction}")

            target_rir = _export_value(ex.get("target_rir"))
            target_rpe = _export_value(ex.get("target_rpe"))
            intensity_parts = []
            if target_rir and target_rir != "—":
                if "zapas" in target_rir.lower() or str(ex.get("tempo") or "").lower() == "izometria":
                    intensity_parts.append(target_rir)
                else:
                    intensity_parts.append(f"RIR {target_rir}")
            if target_rpe and target_rpe != "—":
                intensity_parts.append(f"RPE {target_rpe}")
            lines.append("       Docelowe wysiłek: " + (" / ".join(intensity_parts) if intensity_parts else "—"))

            rest_seconds = ex.get("rest_seconds")
            if rest_seconds is not None:
                lines.append(f"       Przerwa między seriami: {rest_seconds} s")
            else:
                lines.append("       Przerwa między seriami: —")

            tempo = _export_value(ex.get("tempo"))
            if tempo and tempo != "—":
                lines.append(f"       Tempo: {tempo}")

            how_to = _export_value(ex.get("how_to"))
            notes_ex = _export_value(ex.get("notes"))
            if how_to and how_to != "—":
                lines.append(f"       Wskazówki wykonania (how_to): {how_to}")
            if notes_ex and notes_ex != "—" and notes_ex != how_to:
                lines.append(f"       Uwagi (notes): {notes_ex}")

            muscles = _export_value(ex.get("primary_muscles"))
            if muscles and muscles != "—":
                lines.append(f"       Partie mięśniowe: {muscles}")

            progression_rule = _export_value(ex.get("progression_rule"))
            if progression_rule and progression_rule != "—":
                lines.append(f"       Zasada progresji: {progression_rule}")
            effort = _export_value(ex.get("effort"))
            if effort and effort != "—":
                lines.append(f"       Wysiłek: {effort}")
            calibration = ex.get("calibration_required")
            if calibration is True:
                lines.append("       Kalibracja: wymagana na pierwszej sesji")
            lines.append("")
        lines.append("")

    # ----- D. Progresja i zalecenia -----
    lines.append("-" * 44)
    lines.append("D. PROGRESJA I ZALECENIA")
    lines.append("-" * 44)
    lines.append("")

    progression_rules: list[str] = []
    intensity_notes: list[str] = []
    recovery_notes: list[str] = []
    general_notes: list[str] = []

    for day in days:
        if not isinstance(day, dict):
            continue
        workout = day.get("workout")
        if not isinstance(workout, dict):
            continue
        for ex in workout.get("exercises", []):
            if not isinstance(ex, dict):
                continue
            rule = ex.get("progression_rule")
            if rule and rule not in progression_rules:
                progression_rules.append(str(rule))
            note = ex.get("notes")
            if note and note not in general_notes:
                general_notes.append(str(note))

    if isinstance(assessment_inputs, dict) and assessment_inputs:
        rec = assessment_inputs.get("recovery_score")
        if rec is not None:
            recovery_notes.append(f"Wynik regeneracji z oceny: {rec} / 10")
        else:
            recovery_notes.append("Wynik regeneracji z oceny: nie podano (zastosowano bezpieczne parametry bazowe).")

    seen_rirs: list[str] = []
    seen_rpes: list[str] = []
    seen_efforts: list[str] = []
    for day in training_days:
        w = day.get("workout") or {}
        for ex in (w.get("exercises") or []):
            if not isinstance(ex, dict):
                continue
            r_val = str(ex.get("target_rir") or "").strip()
            if r_val and "zapas" not in r_val.lower() and r_val not in seen_rirs:
                seen_rirs.append(r_val)
            p_val = str(ex.get("target_rpe") or "").strip()
            if p_val and p_val not in seen_rpes:
                seen_rpes.append(p_val)
            ef_val = str(ex.get("effort") or "").strip()
            if ef_val and ef_val not in seen_efforts:
                seen_efforts.append(ef_val)
    if seen_rirs or seen_rpes or seen_efforts:
        parts = []
        if seen_rirs:
            parts.append(f"RIR {', '.join(seen_rirs)}")
        if seen_rpes:
            parts.append(f"RPE {', '.join(seen_rpes)}")
        if seen_efforts:
            parts.append(f"wysiłek: {', '.join(seen_efforts)}")
        intensity_notes.append("Docelowa intensywność w sesjach: " + " | ".join(parts) + ".")

    lines.append("Zasady progresji:")
    if progression_rules:
        for rule in progression_rules:
            lines.append(f"  - {rule}")
    else:
        lines.append("  Brak zapisanych zasad progresji dla ćwiczeń.")
    lines.append("")

    lines.append("Warunki zwiększania ciężaru lub liczby powtórzeń:")
    if progression_rules:
        lines.append("  Postępuj zgodnie z zasadą progresji przypisaną do każdego ćwiczenia powyżej.")
        lines.append("  Zwiększaj ciężar lub liczbę powtórzeń tylko przy zachowaniu założonego RIR/RPE i techniki.")
    else:
        lines.append("  Brak szczegółowych warunków progresji w planie.")
    lines.append("")

    lines.append("Intensywność i regeneracja:")
    if recovery_notes:
        for note in recovery_notes:
            lines.append(f"  - {note}")
    if intensity_notes:
        for note in intensity_notes:
            lines.append(f"  - {note}")
    if not recovery_notes and not intensity_notes:
        lines.append("  Brak szczegółowych zapisów intensywności/regeneracji.")
    lines.append("")

    lines.append("Pozostałe zalecenia zapisane w planie:")
    if general_notes:
        for note in general_notes:
            lines.append(f"  - {note}")
    else:
        lines.append("  Brak dodatkowych notatek.")
    lines.append("")

    lines.append("-" * 44)
    lines.append("Koniec eksportu. Plik wygenerowany przez EVOLVE — nie zawiera poufnych danych dostępowych.")
    lines.append("")

    return "\n".join(lines)


@router.get("/export-txt", tags=["plan"])
def export_plan_txt(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Eksportuje aktualny zapisany plan treningowy do pliku .txt (UTF-8).

    Zawartość pochodzi z zapisanego planu (weekly_plan_json), w tym ze
    snapshotu profilu użytego przy generowaniu (_evolve_core.profile_inputs),
    a nie z bieżącego profilu użytkownika.
    """
    if not user.weekly_plan_json:
        raise HTTPException(status_code=404, detail="Nie wygenerowano jeszcze planu treningowego.")
    plan = user.get_dict("weekly_plan_json")
    if not isinstance(plan, dict) or not plan.get("days"):
        raise HTTPException(status_code=404, detail="Plan treningowy jest pusty lub uszkodzony.")

    content = _build_export_txt(plan, user)
    today = datetime.now().date().isoformat()
    filename = f"EVOLVE_Training_Plan_{today}.txt"

    return Response(
        content=content.encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.put("/current", tags=["plan"])
def app_save_plan(
    payload: WeeklyPlanSaveRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    if not isinstance(payload.plan, dict):
        raise HTTPException(status_code=422, detail="plan musi być obiektem JSON")

    plan = dict(payload.plan)
    plan.setdefault("days", [])
    plan.setdefault("diet", {})
    plan.setdefault("training", {})
    plan.setdefault("generated_at", datetime.now().isoformat())
    plan["source"] = "user_saved"

    # Walidacja kompatybilności sprzętowej wszystkich ćwiczeń przed zapisem.
    all_exercises: list[dict] = []
    raw_day_equipment = (plan.get("_planner") or {}).get("day_equipment_map", {})
    configured_equipment = {
        str(item).strip().lower()
        for location in user.get_list("training_locations_json")
        if isinstance(location, dict)
        for item in (location.get("equipment") or [])
    }
    configured_equipment.update(normalize_user_equipment(user))
    equipment_by_day = {
        str(day): {str(item).strip().lower() for item in items} & configured_equipment
        for day, items in raw_day_equipment.items()
        if isinstance(day, str) and isinstance(items, list)
    } if isinstance(raw_day_equipment, dict) else None
    for day_entry in plan.get("days", []):
        workout = day_entry.get("workout") if isinstance(day_entry, dict) else None
        if isinstance(workout, dict):
            for ex in workout.get("exercises", []):
                if isinstance(ex, dict):
                    all_exercises.append({**ex, "day": day_entry.get("day", "")})

    incompatible = [
        r for r in validate_plan_exercises(user, all_exercises, equipment_by_day) if not r.compatible
    ]
    if incompatible:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "equipment_incompatible",
                "message": "Plan zawiera ćwiczenia wymagające niedostępnego sprzętu.",
                "incompatible_exercises": [
                    {
                        "exercise_key": r.exercise_key,
                        "exercise_name": r.exercise_name,
                        "required_equipment": sorted(r.required_equipment),
                        "missing_equipment": sorted(r.missing_equipment),
                        "reason": r.reason,
                    }
                    for r in incompatible
                ],
            },
        )

    try:
        db_user = session.get(UserDB, user.id)
        if not db_user:
            raise HTTPException(status_code=404, detail="Użytkownik nie znaleziony")
        db_user.set_dict("weekly_plan_json", plan)
        db_user.updated_at = datetime.now()
        session.add(db_user)
        session.commit()
        session.refresh(db_user)
        return {"status": "ok", "plan": db_user.get_dict("weekly_plan_json")}
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Database error - please try again later") from exc


@router.get("/exercises/{exercise_key}/alternatives", tags=["plan"])
def app_exercise_alternatives(
    exercise_key: str,
    day: str,
    user: UserDB = Depends(get_current_user),
):
    """Return safe, equipment-matched replacements without mutating the plan."""
    current = get_exercise(exercise_key)
    if current is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono ćwiczenia w Atlasie.")

    plan = user.get_dict("weekly_plan_json") if user.weekly_plan_json else {}
    day_entry = next(
        (entry for entry in plan.get("days", []) if isinstance(entry, dict) and entry.get("day") == day),
        None,
    )
    if day_entry is None:
        raise HTTPException(status_code=404, detail="Dzień nie występuje w aktywnym planie.")

    raw_map = (plan.get("_planner") or {}).get("day_equipment_map", {})
    locations_equipment = {
        str(item).strip().lower()
        for location in user.get_list("training_locations_json")
        if isinstance(location, dict)
        for item in (location.get("equipment") or [])
    }
    locations_equipment.update(normalize_user_equipment(user))
    if isinstance(raw_map, dict) and isinstance(raw_map.get(day), list):
        day_equipment = {str(item).strip().lower() for item in raw_map[day]} & locations_equipment
    else:
        day_equipment = normalize_user_equipment(user)

    experience = str(user.strength_training_experience or user.training_experience or "beginner").lower()
    level_rank = {"beginner": 0, "początkujący": 0, "novice": 0,
                  "intermediate": 1, "średniozaawansowany": 1,
                  "advanced": 2, "zaawansowany": 2, "elite": 3}
    user_level = level_rank.get(experience, 0)
    blocked_text = f"{user.injuries or ''} {user.health_limitations or ''}".casefold()
    current_muscles = set(current.primary_muscles or [])
    secondary_muscles = set(current.secondary_muscles or [])
    candidates = []
    for candidate in list_exercises():
        if candidate.id == current.id or candidate.movement_pattern != current.movement_pattern:
            continue
        primary_overlap = len(current_muscles & set(candidate.primary_muscles or []))
        secondary_overlap = len((current_muscles | secondary_muscles) & set(candidate.secondary_muscles or []))
        reverse_overlap = len(secondary_muscles & set(candidate.primary_muscles or []))
        if not (primary_overlap or secondary_overlap or reverse_overlap):
            continue
        if level_rank.get(candidate.level, 0) > user_level:
            continue
        if any(term in blocked_text for term in (candidate.contraindications or [])):
            continue
        compatibility = is_exercise_compatible(user, candidate.id, day_equipment)
        if not compatibility.compatible:
            continue
        score = primary_overlap * 4 + reverse_overlap * 2 + secondary_overlap
        if candidate.type == current.type:
            score += 1
        candidates.append((score, candidate))

    candidates.sort(key=lambda item: (-item[0], item[1].name_pl.casefold(), item[1].id))
    return {
        "exercise_key": current.id,
        "day": day,
        "alternatives": [
            {
                "exercise_key": candidate.id,
                "name": candidate.name_pl,
                "description": candidate.description.summary,
                "primary_muscles": candidate.primary_muscles,
                "secondary_muscles": candidate.secondary_muscles,
                "movement_pattern": candidate.movement_pattern,
                "equipment": candidate.equipment,
                "level": candidate.level,
                "sets_range": candidate.sets_range,
                "reps_range": candidate.reps_range,
                "type": candidate.type,
            }
            for _, candidate in candidates[:5]
        ],
    }


@router.post("/swap", tags=["plan"])
def app_swap_plan_item(
    payload: PlanSwapRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        if not user.weekly_plan_json:
            raise HTTPException(status_code=404, detail="Plan nie został jeszcze wygenerowany")
        plan = user.get_dict("weekly_plan_json")
        days = plan.get("days", [])
        if not (0 <= payload.day_index < len(days)):
            raise HTTPException(status_code=400, detail="Niepoprawny day_index")
        day = days[payload.day_index]
        section = (payload.section or "").strip().lower()

        if section == "meal":
            items = day.get("meals", [])
            if not (0 <= payload.item_index < len(items)):
                raise HTTPException(status_code=400, detail="Niepoprawny item_index dla meal")
            item = items[payload.item_index]
            alts = item.get("alternatives", [])
            if not (0 <= payload.alternative_index < len(alts)):
                raise HTTPException(status_code=400, detail="Niepoprawny alternative_index")
            current = {"name": item["name"], "kcal": item["kcal"]}
            selected = alts[payload.alternative_index]
            item.update({"name": selected["name"], "kcal": selected["kcal"]})
            item["alternatives"] = [a for i, a in enumerate(alts) if i != payload.alternative_index] + [current]

        elif section == "exercise":
            exercises = day.get("workout", {}).get("exercises", [])
            if not (0 <= payload.item_index < len(exercises)):
                raise HTTPException(status_code=400, detail="Niepoprawny item_index dla exercise")
            item = exercises[payload.item_index]
            alts = item.get("alternatives", [])
            if not (0 <= payload.alternative_index < len(alts)):
                raise HTTPException(status_code=400, detail="Niepoprawny alternative_index")
            swap_fields = [
                "exercise_id", "name", "sets", "reps", "reps_range", "notes", "how_to",
                "target_rir", "target_rpe", "rest_seconds", "tempo", "progression_rule", "effort",
                "weight_kg", "weight_basis", "weight_instruction", "calibration_required",
            ]
            current = {k: item.get(k) for k in swap_fields if item.get(k) is not None}
            selected = alts[payload.alternative_index]

            # Walidacja kompatybilności sprzętowej wybranej alternatywy (per dzień, jeśli dostępny).
            selected_name = selected.get("name") or selected.get("exercise_name") or ""
            selected_key = selected.get("exercise_key") or selected.get("id") or selected.get("exercise_id") or selected_name
            day_name = day.get("day")
            day_eq_map = (plan.get("_planner") or {}).get("day_equipment_map") or {}
            if isinstance(day_eq_map, dict) and day_name in day_eq_map:
                from app.exercises.data import get_exercise as _get_ex
                from app.plan.generator_v2 import _exercise_allowed as _ex_allowed
                _sel_obj = _get_ex(selected_key or selected_name)
                _day_eq = set(day_eq_map.get(day_name) or [])
                if _sel_obj is not None and not _ex_allowed(_sel_obj.name_pl, _day_eq, []):
                    raise HTTPException(
                        status_code=422,
                        detail={
                            "code": "equipment_incompatible",
                            "message": f"Wybrane ćwiczenie nie pasuje do sprzętu dostępnego w dniu {day_name}.",
                        },
                    )
            compat = is_exercise_compatible(user, selected_key or selected_name)
            if not compat.compatible and not (isinstance(day_eq_map, dict) and day_name in day_eq_map):
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "equipment_incompatible",
                        "message": "Wybrane ćwiczenie wymaga niedostępnego sprzętu.",
                        "incompatible_exercises": [
                            {
                                "exercise_key": compat.exercise_key,
                                "exercise_name": compat.exercise_name,
                                "required_equipment": sorted(compat.required_equipment),
                                "missing_equipment": sorted(compat.missing_equipment),
                                "reason": compat.reason,
                            }
                        ],
                    },
                )

            for k in swap_fields:
                if k in selected:
                    item[k] = selected.get(k)
            if "exercise_id" not in selected and compat.exercise_key:
                item["exercise_id"] = compat.exercise_key
            # Jeśli alternatywa nie miała przeliczonego ciężaru początkowego, wyczyść
            # stary ciężar z poprzedniego ćwiczenia i oznacz potrzebę kalibracji.
            if "weight_kg" not in selected:
                item.pop("weight_kg", None)
                item["weight_basis"] = "estimated"
                item["calibration_required"] = True
                item["weight_instruction"] = "Dobierz obciążenie w pierwszej sesji (kalibracja)."
            item["alternatives"] = [a for i, a in enumerate(alts) if i != payload.alternative_index] + [current]
        else:
            raise HTTPException(status_code=400, detail="section musi być meal albo exercise")

        # get_current_user() returns a detached principal loaded in its own session.
        # Always re-load the canonical row in the request session before mutating it.
        db_user = session.get(UserDB, user.id)
        if not db_user:
            raise HTTPException(status_code=404, detail="Użytkownik nie znaleziony")
        db_user.set_dict("weekly_plan_json", plan)
        db_user.updated_at = datetime.now()
        session.add(db_user)
        session.commit()
        session.refresh(db_user)
        return {"status": "ok", "plan": db_user.get_dict("weekly_plan_json")}
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Database error - please try again later") from exc

