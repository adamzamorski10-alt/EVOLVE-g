"""
FitAI Models — SQLModel definitions for database tables
"""

import json
import uuid as _uuid_mod
from datetime import datetime, date
from typing import TYPE_CHECKING, Optional

from sqlalchemy.orm import relationship
from sqlmodel import Field, Relationship, SQLModel
from sqlalchemy import Index, Text, UniqueConstraint, text

if TYPE_CHECKING:
    from app.fitness.calculations import _xp_to_level  # avoid circular import


class UserDB(SQLModel, table=True):
    __tablename__ = "users"

    id: Optional[str] = Field(
        default_factory=lambda: str(_uuid_mod.uuid4()),
        primary_key=True,
    )
    user_key: str = Field(unique=True, index=True)          # "web:<identity_id>" lub legacy user_id
    identity_id: Optional[str] = Field(default=None, index=True)
    email: Optional[str] = Field(default=None, index=True)
    nickname: Optional[str] = Field(default=None, unique=True, index=True)
    user_number: Optional[int] = Field(default=None, unique=True, index=True)
    name: str = ""
    age: Optional[int] = None
    height: Optional[float] = None
    weight: Optional[float] = None
    start_weight: Optional[float] = None
    target_weight: Optional[float] = None
    gender: Optional[str] = "mężczyzna"
    goal: Optional[str] = None
    frequency: Optional[str] = None
    diet: Optional[str] = None
    allergies: str = ""
    meals_per_day: int = 4
    notes: str = ""
    plan: str = "free"          # "free" | "pro"
    role: str = "free_user"
    calories_target: int = 0
    protein_target: int = 0
    streak_days: int = 0
    linked_discord_id: Optional[str] = None

    # ─── Discord Integration & Reminders ──────────────────────────────────────
    # Pola obsługują parowanie konta Discord (przez tymczasowy kod) oraz
    # harmonogram codziennych przypomnień o treningu wysyłanych przez DM.

    discord_user_id: Optional[str] = None
    # ID użytkownika Discord (snowflake jako string) po pomyślnym połączeniu kont.
    # None = konto nie połączone.

    discord_connect_code: Optional[str] = None
    # Tymczasowy kod parujący generowany przy żądaniu połączenia, np. "FIT-7K2M".
    # Użytkownik wpisuje go w kanale Discord; po weryfikacji pole jest zerowane.

    discord_connect_code_expires_at: Optional[datetime] = None
    # Czas wygaśnięcia kodu parującego (UTC). Typowo: now() + 10 minut.
    # Po wygaśnięciu kod jest traktowany jak nieistniejący.

    reminder_time: Optional[str] = None
    # Godzina wysyłania codziennego przypomnienia o treningu w formacie "HH:MM",
    # np. "18:00". Wartość None oznacza brak ustawionej godziny.

    reminder_enabled: bool = False
    # Czy przypomnienia Discord DM są aktywne dla tego konta.
    # Wymaga ustawionego discord_user_id oraz reminder_time.

    last_reminder_sent_date: Optional[date] = None
    # Data (bez czasu) ostatnio wysłanego przypomnienia.
    # Używana przez scheduler do deduplicacji — nie wysyłamy dwa razy tego samego dnia.

    # ─── JSON-encoded lists/dicts ─────────────────────────────────────────────
    # SQLite nie ma ARRAY
    sports_json: str = "[]"
    training_focus_json: str = "[]"
    improvement_areas_json: str = "[]"
    preferred_foods_json: str = "[]"
    avoid_foods_json: str = "[]"
    available_equipment_json: str = "[]"
    avoid_exercises_json: str = "[]"
    reminders_json: str = '{"email_enabled":true,"discord_enabled":false,"discord_channel_id":null}'
    weekly_plan_json: Optional[str] = None
    substitutes_history_json: str = "{}"
    # ─── Sports module ───────────────────────────────────────────────────────
    sport_focus: Optional[str] = None                  # np. "koszykówka"
    sport_specialization: Optional[str] = None         # np. "rzuty"
    sport_training_days_json: str = "[]"               # np. ["Środa", "Sobota"]
    training_availability_json: str = "{}"             # optional weekly day-level availability contract
    training_locations_json: str = Field(default="[]", sa_type=Text)                # user-defined places with catalog equipment
    sport_training_schedule_json: str = "{}"          # optional reserved sports-session time windows
    # ─── Auth (dodane w v2.1) ───────────────────────────────────────────────
    hashed_password: Optional[str] = None             # None = konto Netlify Identity (stare)
    is_active: bool = True                             # możliwość blokowania konta
    token_version: int = Field(default=1, nullable=False)  # wersja sesji/tokenów — inkrementowana przy zmianie hasła
    password_reset_token_hash: Optional[str] = None   # SHA-256 hash jednorazowego tokena resetu hasła
    password_reset_expires_at: Optional[datetime] = None  # Czas wygaśnięcia tokena resetu hasła
    # ─── Gamification & safety ───────────────────────────────────────────────
    total_xp: int = 0                                  # łączne punkty XP
    injuries: str = ""                                 # przecinkowy string: "kolano lewe,bark"
    last_weight_change: float = 0.0                    # delta wagi wzgl. poprzedniego wpisu [kg]
    # ─── Rozszerzony profil sportowy (v3.1) ─────────────────────────────────────
    basketball_position: Optional[str] = None           # "PG", "SG", "SF", "PF", "C"
    training_experience: Optional[str] = "intermediate" # "beginner"|"intermediate"|"advanced"|"elite" (legacy, zachowywane dla kompatybilności)
    # ── Siłowe doświadczenie treningowe (nowe, rozstrzygające dla generatora) ──
    # Nullable: brak wartości oznacza niezweryfikowane doświadczenie i aktywuje
    # programowanie bezpieczne dla początkujących. Nie nadpisuje legacy
    # training_experience ani nie wnosi wniosków z doświadczenia sportowego.
    strength_training_experience: Optional[str] = None  # "beginner"|"intermediate"|"advanced"|"elite"|None
    equipment: Optional[str] = "gym_full"               # "gym_full"|"gym_free"|"dumbbells"|"bodyweight"|"court"|"hybrid"
    health_limitations: Optional[str] = None            # pełen tekst ograniczeń zdrowotnych
    # ── Dumbbell capability (opcjonalne, None = nieznane/nieweryfikowane) ──
    # Wszystkie wartości są wyrażone na jeden hantel (per dumbbell), a nie na parę.
    dumbbell_type: Optional[str] = None                   # "fixed" | "adjustable" | None
    dumbbell_max_kg_per_dumbbell: Optional[float] = None  # maksymalny ładunek na jeden hantel [kg]
    dumbbell_increment_kg: Optional[float] = None         # dostępny skok wagowy [kg]
    basketball_profile_json: str = Field(default="{}", sa_type=Text)                # sport-only athlete profile and assessment
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)

    # ── Relacje ──────────────────────────────────────────────────────────────────
    logs: list["app.models.DailyLogDB"] = Relationship(
        sa_relationship=relationship(
            "app.models.DailyLogDB",
            back_populates="user",
            lazy="select",
        )
    )
    exercise_results: list["app.models.ExerciseResultDB"] = Relationship(
        sa_relationship=relationship(
            "app.models.ExerciseResultDB",
            back_populates="user",
            lazy="select",
        )
    )

    # Helpers
    def get_list(self, field: str) -> list:
        """Read a JSON array defensively; corrupt persisted JSON must not crash requests."""
        raw = getattr(self, field, "[]")
        try:
            value = json.loads(raw or "[]") if isinstance(raw, str) else raw
        except (TypeError, ValueError, json.JSONDecodeError):
            return []
        return value if isinstance(value, list) else []

    def set_list(self, field: str, value: list):
        setattr(self, field, json.dumps(value, ensure_ascii=False))

    def get_dict(self, field: str) -> dict:
        """Read a JSON object defensively; corrupt persisted JSON must not crash requests."""
        raw = getattr(self, field, "{}")
        try:
            value = json.loads(raw or "{}") if isinstance(raw, str) else raw
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}
        return value if isinstance(value, dict) else {}

    def set_dict(self, field: str, value: dict):
        setattr(self, field, json.dumps(value, ensure_ascii=False))

    @property
    def display_name(self) -> str:
        """Zwraca wyświetlaną nazwę: Użytkownik#0047 lub imię jeśli ustawione."""
        if self.user_number:
            return f"Użytkownik#{self.user_number:04d}"
        return self.name or "Użytkownik"

    def to_profile_dict(self) -> dict:
        from app.fitness.calculations import _xp_to_level
        
        return {
            "user_key": self.user_key,
            "identity_id": self.identity_id,
            "email": self.email,
            "nickname": self.nickname,
            "user_number": self.user_number,
            "display_name": self.display_name,
            "name": self.name,
            "age": self.age,
            "height": self.height,
            "weight": self.weight,
            "start_weight": self.start_weight,
            "target_weight": self.target_weight,
            "gender": self.gender,
            "goal": self.goal,
            "frequency": self.frequency,
            "diet": self.diet,
            "allergies": self.allergies,
            "meals_per_day": self.meals_per_day,
            "notes": self.notes,
            "plan": self.plan,
            "role": self.role,
            "calories_target": self.calories_target,
            "protein_target": self.protein_target,
            "streak_days": self.streak_days,
            "linked_discord_id": self.linked_discord_id,
            "sports": self.get_list("sports_json"),
            "training_focus": self.get_list("training_focus_json"),
            "improvement_areas": self.get_list("improvement_areas_json"),
            "preferred_foods": self.get_list("preferred_foods_json"),
            "avoid_foods": self.get_list("avoid_foods_json"),
            "available_equipment": self.get_list("available_equipment_json"),
            "avoid_exercises": self.get_list("avoid_exercises_json"),
            "reminders": self.get_dict("reminders_json"),
            "weekly_plan": self.get_dict("weekly_plan_json") if self.weekly_plan_json else None,
            "substitutes_history": self.get_dict("substitutes_history_json"),
            "sport_focus": self.sport_focus,
            "sport_specialization": self.sport_specialization,
            "sport_training_days": self.get_list("sport_training_days_json"),
            "training_availability": self.get_dict("training_availability_json"),
            "training_locations": self.get_list("training_locations_json"),
            "sport_training_schedule": self.get_dict("sport_training_schedule_json"),
            "total_xp": self.total_xp,
            "level": _xp_to_level(self.total_xp),
            "injuries": [i.strip() for i in self.injuries.split(",") if i.strip()],
            "health_limitations": self.health_limitations or "",
            "dumbbell_type": self.dumbbell_type,
            "dumbbell_max_kg_per_dumbbell": self.dumbbell_max_kg_per_dumbbell,
            "dumbbell_increment_kg": self.dumbbell_increment_kg,
            "basketball_profile": self.get_dict("basketball_profile_json"),
            "basketball_position": self.basketball_position or "",
            "training_experience": self.training_experience or "intermediate",
            "strength_training_experience": self.strength_training_experience,
            "equipment": self.equipment or "gym_full",
            "last_weight_change": self.last_weight_change,
            "created_at": self.created_at.isoformat(),  # Serialize datetime to ISO string
            "updated_at": self.updated_at.isoformat(),
        }


class UserNumberSequenceDB(SQLModel, table=True):
    """Tabela-sekwencja do atomowego przydzielania user_number.

    INTEGER PRIMARY KEY w SQLite = AUTOINCREMENT — gwarantuje unikalność
    nawet przy równoczesnych requestach (race condition safe).
    """
    __tablename__ = "user_number_sequence"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: str = Field(foreign_key="users.id", unique=True)


class DailyLogDB(SQLModel, table=True):
    __tablename__ = "daily_logs"

    id: Optional[str] = Field(
        default_factory=lambda: str(_uuid_mod.uuid4()),
        primary_key=True,
    )
    user_id: str = Field(foreign_key="users.id", index=True)
    log_date: date = Field(index=True)           # Rzeczywista data, nie string
    food: str = ""
    workout: str = ""
    meals_json: str = "[]"
    workouts_json: str = "[]"
    custom_meals_json: str = "[]"
    mood: str = ""
    weight: Optional[float] = None
    water_liters: Optional[float] = None          # spożycie wody w litrach (inkrementowane)
    # ── Check-in rozszerzony (Mój Dzień v2) ──────────────────────────────
    sleep_hours: Optional[float] = None      # czas snu w godzinach (np. 7.5)
    sleep_quality: Optional[int] = None      # jakość snu 1-10
    sleep_start: Optional[str] = None        # godzina zaśnięcia "23:00"
    sleep_end: Optional[str] = None          # godzina wstania "07:00"
    energy_level: Optional[int] = None       # poziom energii 1-10
    stress_level: Optional[int] = None       # poziom stresu 1-10
    fatigue_score: Optional[int] = None      # zmęczenie 1-10
    mood_score: Optional[int] = None         # nastrój 1-5 (emoji scale)
    rpe: Optional[int] = None                # RPE treningu 1-10
    meals_eaten: Optional[int] = None        # liczba zjedzonych posiłków
    workouts_done: Optional[int] = None      # liczba wykonanych ćwiczeń
    notes: Optional[str] = None              # notatka do dnia
    sleep_duration_minutes: Optional[int] = None
    training_rpe: Optional[int] = None
    waist_cm: Optional[float] = None
    chest_cm: Optional[float] = None
    photo_path: Optional[str] = None
    eaten_meals_json: str = "[]"
    logged_at: datetime = Field(default_factory=datetime.now)  # Rzeczywisty datetime

    user: "app.models.UserDB" = Relationship(
        sa_relationship=relationship(
            "app.models.UserDB",
            back_populates="logs",
            lazy="select",
        )
    )

    def to_dict(self) -> dict:
        return {
            "date": self.log_date.isoformat(),  # Serialize to ISO format for API
            "food": self.food,
            "workout": self.workout,
            "meals_json": self.meals_json,
            "workouts_json": self.workouts_json,
            "custom_meals_json": self.custom_meals_json,
            "meals": self.get_meals(),
            "workouts": self.get_workouts(),
            "custom_meals": self.get_custom_meals(),
            "mood": self.mood,
            "weight": self.weight,
            "water_liters": self.water_liters,
            "sleep_hours": self.sleep_hours,
            "sleep_quality": self.sleep_quality,
            "sleep_start": self.sleep_start,
            "sleep_end": self.sleep_end,
            "energy_level": self.energy_level,
            "stress_level": self.stress_level,
            "fatigue_score": self.fatigue_score,
            "mood_score": self.mood_score,
            "rpe": self.rpe,
            "meals_eaten": self.meals_eaten,
            "workouts_done": self.workouts_done,
            "notes": self.notes,
            "logged_at": self.logged_at.isoformat(),
        }

    def _load_json_list(self, field_name: str) -> list:
        try:
            value = json.loads(getattr(self, field_name, "[]") or "[]")
            return value if isinstance(value, list) else []
        except (TypeError, json.JSONDecodeError):
            return []

    def _store_json_list(self, field_name: str, value: list) -> None:
        setattr(self, field_name, json.dumps(value or [], ensure_ascii=False))

    def get_meals(self) -> list:
        return self._load_json_list("meals_json")

    def set_meals(self, value: list) -> None:
        self._store_json_list("meals_json", value)

    def get_workouts(self) -> list:
        return self._load_json_list("workouts_json")

    def set_workouts(self, value: list) -> None:
        self._store_json_list("workouts_json", value)

    def get_custom_meals(self) -> list:
        return self._load_json_list("custom_meals_json")

    def set_custom_meals(self, value: list) -> None:
        self._store_json_list("custom_meals_json", value)







class NutritionEntryDB(SQLModel, table=True):
    """User-owned nutrition intake entry.

    This is the canonical structured source for actual intake. Legacy
    DailyLogDB meal JSON remains supported for compatibility, but new
    nutrition analytics should consume this table.
    """
    __tablename__ = "nutrition_entries"

    id: Optional[str] = Field(
        default_factory=lambda: str(_uuid_mod.uuid4()),
        primary_key=True,
    )
    user_id: str = Field(foreign_key="users.id", index=True)
    consumed_at: datetime = Field(default_factory=datetime.now, index=True)
    meal_type: str = Field(default="other", index=True)
    name: str
    calories_kcal: float = Field(default=0, ge=0)
    protein_g: float = Field(default=0, ge=0)
    carbs_g: float = Field(default=0, ge=0)
    fat_g: float = Field(default=0, ge=0)
    fiber_g: float = Field(default=0, ge=0)
    water_liters: float = Field(default=0, ge=0)
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "consumed_at": self.consumed_at.isoformat(),
            "meal_type": self.meal_type,
            "name": self.name,
            "calories_kcal": self.calories_kcal,
            "protein_g": self.protein_g,
            "carbs_g": self.carbs_g,
            "fat_g": self.fat_g,
            "fiber_g": self.fiber_g,
            "water_liters": self.water_liters,
            "notes": self.notes,
        }



class NutritionAdaptationDB(SQLModel, table=True):
    """Audit trail for bounded nutrition target adaptations."""
    __tablename__ = "nutrition_adaptations"

    id: Optional[str] = Field(default_factory=lambda: str(_uuid_mod.uuid4()), primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    created_at: datetime = Field(default_factory=datetime.now, index=True)
    evidence_days: int
    training_sessions: int
    base_calories_kcal: int
    proposed_calories_kcal: int
    base_protein_g: int
    proposed_protein_g: int
    direction: str
    reason: str
    status: str = "applied"

class TrainingSessionDB(SQLModel, table=True):
    __tablename__ = "training_sessions"
    __table_args__ = (
        Index(
            "uq_training_active_user_day",
            "user_id",
            "session_date",
            unique=True,
            sqlite_where=text("status = 'active'"),
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Optional[str] = Field(default_factory=lambda: str(_uuid_mod.uuid4()), primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    session_date: date = Field(index=True)
    status: str = Field(default="active", index=True)
    planned_snapshot_json: str
    started_at: datetime = Field(default_factory=datetime.now)
    completed_at: Optional[datetime] = None
    final_rpe: Optional[int] = Field(default=None, ge=1, le=10)
    notes: str = ""
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)

    def planned_snapshot(self) -> dict:
        return json.loads(self.planned_snapshot_json or "{}")


class TrainingSetResultDB(SQLModel, table=True):
    __tablename__ = "training_set_results"

    id: Optional[str] = Field(default_factory=lambda: str(_uuid_mod.uuid4()), primary_key=True)
    session_id: str = Field(foreign_key="training_sessions.id", index=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    client_id: Optional[str] = Field(default=None, index=True)
    exercise_key: str = Field(index=True)
    exercise_name: str
    set_number: int = Field(ge=1)
    planned_reps: Optional[int] = Field(default=None, ge=0)
    planned_weight_kg: Optional[float] = Field(default=None, ge=0)
    actual_reps: int = Field(ge=0)
    actual_weight_kg: float = Field(default=0, ge=0)
    actual_rpe: Optional[int] = Field(default=None, ge=1, le=10)
    completed: bool = True
    note: str = ""
    logged_at: datetime = Field(default_factory=datetime.now)
class ExerciseResultDB(SQLModel, table=True):
    """Historyczne wyniki ćwiczeń – serce systemu progresji."""
    __tablename__ = "exercise_results"

    id: Optional[str] = Field(
        default_factory=lambda: str(_uuid_mod.uuid4()),
        primary_key=True,
    )
    user_id: str = Field(foreign_key="users.id", index=True)
    # Provenance for results materialized from the deterministic training-session loop.
    # Nullable to preserve compatibility with legacy/manual ExerciseResult rows.
    source_session_id: Optional[str] = Field(default=None, foreign_key="training_sessions.id", index=True)
    source_exercise_key: Optional[str] = Field(default=None, index=True)
    exercise_name: str = Field(index=True)
    session_date: date = Field(index=True)       # Rzeczywista data
    sets: int
    reps: int
    weight_kg: float
    rpe: int = Field(ge=1, le=10)               # 1 = bardzo lekko, 10 = maksymalny wysiłek
    notes: str = ""
    logged_at: datetime = Field(default_factory=datetime.now)  # Rzeczywisty datetime

    user: Optional["app.models.UserDB"] = Relationship(
        sa_relationship=relationship(
            "app.models.UserDB",
            back_populates="exercise_results",
            lazy="select",
        )
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "exercise_name": self.exercise_name,
            "session_date": self.session_date.isoformat(),
            "sets": self.sets,
            "reps": self.reps,
            "weight_kg": self.weight_kg,
            "rpe": self.rpe,
            "notes": self.notes,
            "logged_at": self.logged_at.isoformat(),
        }

class GoalDB(SQLModel, table=True):
    """User-owned goal definition used by the deterministic Goal layer.

    Goal metrics and progress calculations are intentionally kept out of this
    foundation model; Stage 3C owns metric semantics. This table stores the
    goal identity and lifecycle only.
    """
    __tablename__ = "goals"

    id: Optional[str] = Field(
        default_factory=lambda: str(_uuid_mod.uuid4()),
        primary_key=True,
    )
    user_id: str = Field(foreign_key="users.id", index=True)
    goal_type: str = Field(index=True)
    title: str
    description: str = ""
    status: str = Field(default="active", index=True)
    start_date: date = Field(default_factory=date.today, index=True)
    target_date: Optional[date] = Field(default=None, index=True)
    completed_at: Optional[datetime] = None
    archived_at: Optional[datetime] = None
    priority: int = Field(default=0, ge=0, le=100)
    metadata_json: str = "{}"
    metric_key: Optional[str] = Field(default=None, index=True)
    baseline_value: Optional[float] = None
    target_value: Optional[float] = None
    created_at: datetime = Field(default_factory=datetime.now, index=True)
    updated_at: datetime = Field(default_factory=datetime.now, index=True)

    user: "app.models.UserDB" = Relationship(
        sa_relationship=relationship(
            "app.models.UserDB",
            lazy="select",
        )
    )

    def metadata_dict(self) -> dict:
        try:
            value = json.loads(self.metadata_json or "{}")
            return value if isinstance(value, dict) else {}
        except (TypeError, json.JSONDecodeError):
            return {}


class AdaptivePlanRevisionDB(SQLModel, table=True):
    """Audit trail for user-owned adaptive plan revisions."""
    __tablename__ = "adaptive_plan_revisions"
    __table_args__ = (
        Index("uq_adaptive_plan_revision_user_version", "user_id", "version", unique=True),
    )

    id: Optional[str] = Field(default_factory=lambda: str(_uuid_mod.uuid4()), primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    source_session_ids_json: str = "[]"
    previous_plan_json: str
    applied_plan_json: str
    decision_summary_json: str = "{}"
    version: int = Field(default=1, index=True)
    created_at: datetime = Field(default_factory=datetime.now, index=True)

    def source_session_ids(self) -> list[str]:
        try:
            value = json.loads(self.source_session_ids_json or "[]")
            return value if isinstance(value, list) else []
        except (TypeError, json.JSONDecodeError):
            return []

    def decision_summary(self) -> dict:
        try:
            value = json.loads(self.decision_summary_json or "{}")
            return value if isinstance(value, dict) else {}
        except (TypeError, json.JSONDecodeError):
            return {}


class DrillResultDB(SQLModel, table=True):
    """Wyniki sesji drilli sportowych – serce systemu progresji sportowej."""
    __tablename__ = "drill_results"

    id: Optional[str] = Field(
        default_factory=lambda: str(_uuid_mod.uuid4()),
        primary_key=True,
    )
    user_id: str = Field(foreign_key="users.id", index=True)
    drill_name: str = Field(index=True)
    drill_category: Optional[str] = None
    drill_sport: Optional[str] = None
    target_pct: Optional[int] = None
    session_date: date = Field(index=True)       # Rzeczywista data
    success_count: int = 0                      # trafienia / powtórzenia (rzuty)
    total_attempts: int = 0                     # łączna liczba prób (rzuty)
    rpe: int = Field(ge=1, le=10)              # 1 = bardzo lekko, 10 = maksymalny wysiłek
    notes: str = ""
    # ─── Pola dla typów drilli bieg/sprint ───────────────────────────────────
    time_seconds: Optional[float] = None        # czas w sekundach (Bieg/Sprint)
    distance_meters: Optional[float] = None     # dystans w metrach (Bieg/Sprint)
    # ─── Pola ogólne (Skill/Drill i Cardio/Sport) ─────────────────────────────
    duration_seconds: Optional[int] = None      # czas trwania ćwiczenia/meczu [s]
    weight_kg: Optional[float] = None           # obciążenie [kg] (np. weighted drill)
    logged_at: datetime = Field(default_factory=datetime.now)  # Rzeczywisty datetime

    def to_dict(self) -> dict:
        base = {
            "id": self.id,
            "drill_name": self.drill_name,
            "drill_category": self.drill_category,
            "drill_sport": self.drill_sport,
            "target_pct": self.target_pct,
            "session_date": self.session_date.isoformat(),
            "rpe": self.rpe,
            "notes": self.notes,
            "logged_at": self.logged_at.isoformat(),
        }
        # Rzuty: pola success/attempts
        if self.total_attempts:
            base["success_count"]  = self.success_count
            base["total_attempts"] = self.total_attempts
            base["accuracy_pct"]   = round(self.success_count / self.total_attempts * 100)
        # Bieg/Sprint: pola time/distance
        if self.time_seconds is not None:
            base["time_seconds"]   = self.time_seconds
        if self.distance_meters is not None:
            base["distance_meters"] = self.distance_meters
        if self.duration_seconds is not None:
            base["duration_seconds"] = self.duration_seconds
        if self.weight_kg is not None:
            base["weight_kg"] = self.weight_kg
        return base


class SportAttemptDB(SQLModel, table=True):
    """Canonical basketball measurements and shot attempts."""
    __tablename__ = "sport_attempts"
    __table_args__ = (
        UniqueConstraint("user_id", "client_id", name="uq_sport_attempts_user_client"),
        Index("ix_sport_attempts_user_date", "user_id", "attempt_date"),
    )

    id: Optional[str] = Field(default_factory=lambda: str(_uuid_mod.uuid4()), primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    session_id: Optional[str] = Field(default=None, foreign_key="training_sessions.id", index=True)
    drill_id: Optional[str] = Field(default=None, index=True)
    result_type: Optional[str] = Field(default=None, max_length=30)
    attempt_date: date = Field(default_factory=date.today, index=True)
    source: str = Field(default="manual", index=True)
    test_run_id: Optional[str] = Field(default=None, index=True)
    category: str = Field(index=True)
    zone: Optional[str] = Field(default=None, index=True)
    made: Optional[int] = None
    attempts: Optional[int] = None
    errors: Optional[int] = None
    time_seconds: Optional[float] = None
    distance_meters: Optional[float] = None
    duration_seconds: Optional[int] = None
    rpe: Optional[int] = Field(default=None, ge=1, le=10)
    value: Optional[float] = None
    unit: Optional[str] = None
    metrics_json: Optional[str] = Field(default=None, sa_type=Text)
    drill_name: Optional[str] = None
    notes: str = Field(default="", sa_type=Text)
    client_id: str = Field(index=True)
    created_at: datetime = Field(default_factory=datetime.now, index=True)

    def to_dict(self) -> dict:
        try:
            metrics = json.loads(self.metrics_json) if self.metrics_json else {}
        except (TypeError, ValueError):
            metrics = {}
        return {
            "id": self.id,
            "user_id": self.user_id,
            "session_id": self.session_id,
            "drill_id": self.drill_id,
            "result_type": self.result_type,
            "date": self.attempt_date.isoformat(),
            "source": self.source,
            "test_run_id": self.test_run_id,
            "category": self.category,
            "zone": self.zone,
            "made": self.made,
            "attempts": self.attempts,
            "errors": self.errors,
            "time_seconds": self.time_seconds,
            "distance_meters": self.distance_meters,
            "duration_seconds": self.duration_seconds,
            "rpe": self.rpe,
            "value": self.value,
            "unit": self.unit,
            "metrics": metrics,
            "drill_name": self.drill_name,
            "notes": self.notes,
            "client_id": self.client_id,
            "created_at": self.created_at.isoformat(),
        }


class BasketballMeasurementDB(SQLModel, table=True):
    """Immutable, user-owned basketball reach measurements grouped by test run."""
    __tablename__ = "basketball_measurements"
    __table_args__ = (
        UniqueConstraint("user_id", "client_id", name="uq_basketball_measurements_user_client"),
        Index("ix_basketball_measurements_user_date", "user_id", "measured_on"),
        Index("ix_basketball_measurements_user_run", "user_id", "test_run_id"),
    )

    id: Optional[str] = Field(default_factory=lambda: str(_uuid_mod.uuid4()), primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    test_run_id: str = Field(index=True)
    measurement_type: str = Field(index=True)
    value: float
    unit: str = Field(default="cm", max_length=10)
    measured_on: date = Field(default_factory=date.today, index=True)
    source: str = Field(default="manual", max_length=30)
    notes: str = Field(default="", sa_type=Text)
    client_id: str = Field(index=True)
    created_at: datetime = Field(default_factory=datetime.now, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "test_run_id": self.test_run_id,
            "measurement_type": self.measurement_type, "value": self.value,
            "unit": self.unit, "date": self.measured_on.isoformat(),
            "source": self.source, "notes": self.notes,
            "client_id": self.client_id, "created_at": self.created_at.isoformat(),
        }


class BasketballGameDB(SQLModel, table=True):
    """User-owned basketball game, separate from training and drill history."""

    __tablename__ = "basketball_games"
    __table_args__ = (
        UniqueConstraint("user_id", "client_id", name="uq_basketball_games_user_client"),
        Index("ix_basketball_games_user_date", "user_id", "game_date"),
    )

    id: Optional[str] = Field(default_factory=lambda: str(_uuid_mod.uuid4()), primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    opponent: str = Field(max_length=160)
    game_date: datetime = Field(index=True)
    venue: Optional[str] = Field(default=None, max_length=160)
    competition: Optional[str] = Field(default=None, max_length=160)
    team_name: Optional[str] = Field(default=None, max_length=160)
    category: Optional[str] = Field(default=None, max_length=120)
    opponent_observations_json: str = Field(default="[]", sa_type=Text)
    notes: str = Field(default="", sa_type=Text)
    status: str = Field(default="scheduled", max_length=20, index=True)
    own_score: Optional[int] = None
    opponent_score: Optional[int] = None
    source: str = Field(default="manual", max_length=20)
    client_id: Optional[str] = Field(default=None, index=True)
    source_fingerprint: Optional[str] = Field(default=None, max_length=64)
    source_totals_json: Optional[str] = Field(default=None, sa_type=Text)
    created_at: datetime = Field(default_factory=datetime.now, index=True)
    updated_at: datetime = Field(default_factory=datetime.now)


class BasketballBoxScoreDB(SQLModel, table=True):
    """Normalized player statistics imported for a user-owned basketball game."""

    __tablename__ = "basketball_box_scores"
    __table_args__ = (
        UniqueConstraint("game_id", "team_side", "row_index", name="uq_basketball_box_scores_game_team_row"),
        Index("ix_basketball_box_scores_user_game", "user_id", "game_id"),
    )

    id: Optional[str] = Field(default_factory=lambda: str(_uuid_mod.uuid4()), primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    game_id: str = Field(foreign_key="basketball_games.id", index=True)
    team_side: str = Field(max_length=12, index=True)
    team_name: Optional[str] = Field(default=None, max_length=160)
    row_index: int
    jersey_number: Optional[int] = None
    player_name: str = Field(max_length=120)
    is_user: bool = Field(default=False, index=True)
    minutes_seconds: Optional[int] = None
    points: int
    two_pm: int
    two_pa: int
    three_pm: int
    three_pa: int
    ftm: int
    fta: int
    def_rebounds: int
    off_rebounds: int
    rebounds: int
    assists: int
    blocks: int
    steals: int
    turnovers: int
    fouls: int
    efficiency: Optional[int] = None
    created_at: datetime = Field(default_factory=datetime.now, index=True)


class BasketballDevelopmentPlanDB(SQLModel, table=True):
    """User-owned 4-8 week basketball development plan with weekly adaptation state."""

    __tablename__ = "basketball_development_plans"
    __table_args__ = (
        Index("ix_basketball_dev_plans_user_status", "user_id", "status"),
    )

    id: Optional[str] = Field(default_factory=lambda: str(_uuid_mod.uuid4()), primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    status: str = Field(default="active", max_length=20, index=True)
    version: int = Field(default=1)
    horizon_weeks: int = Field(default=6)
    current_week: int = Field(default=1)
    primary_goal: str = Field(default="", max_length=240)
    plan_json: str = Field(default="{}", sa_type=Text)
    pending_adaptation_json: Optional[str] = Field(default=None, sa_type=Text)
    adaptation_history_json: str = Field(default="[]", sa_type=Text)
    source_fingerprint: Optional[str] = Field(default=None, max_length=64)
    last_reviewed_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.now, index=True)
    updated_at: datetime = Field(default_factory=datetime.now)



class AssessmentDB(SQLModel, table=True):
    """Versioned baseline assessment owned by one authenticated user."""

    __tablename__ = "assessments"
    __table_args__ = (UniqueConstraint("user_id", "assessment_version", name="uq_assessments_user_version"),)

    id: Optional[str] = Field(default_factory=lambda: str(_uuid_mod.uuid4()), primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    assessment_version: int = Field(default=1)
    status: str = Field(default="completed", index=True)
    assessment_date: date = Field(default_factory=date.today, index=True)
    training_level: Optional[str] = None
    training_experience_years: Optional[float] = Field(default=None, ge=0, le=80)
    sessions_per_week: Optional[int] = Field(default=None, ge=0, le=14)
    availability_hours_per_week: Optional[float] = Field(default=None, ge=0, le=168)
    recovery_score: Optional[int] = Field(default=None, ge=1, le=10)
    basketball_level: Optional[str] = None
    shooting_pct: Optional[float] = Field(default=None, ge=0, le=100)
    free_throw_pct: Optional[float] = Field(default=None, ge=0, le=100)
    sprint_30m_seconds: Optional[float] = Field(default=None, gt=0, le=30)
    vertical_jump_cm: Optional[float] = Field(default=None, ge=0, le=150)
    assessment_json: str = "{}"
    notes: str = ""
    created_at: datetime = Field(default_factory=datetime.now, index=True)

    def data(self) -> dict:
        try:
            value = json.loads(self.assessment_json or "{}")
            return value if isinstance(value, dict) else {}
        except (TypeError, json.JSONDecodeError):
            return {}


class ExerciseProgressionDB(SQLModel, table=True):
    """Stan progresji siłowej per użytkownik per ćwiczenie (podwójna progresja)."""
    __tablename__ = "exercise_progressions"
    __table_args__ = (
        UniqueConstraint("user_id", "exercise_key"),
    )

    id: Optional[str] = Field(default_factory=lambda: str(_uuid_mod.uuid4()), primary_key=True)
    user_id: str = Field(foreign_key="users.id", index=True)
    exercise_key: str = Field(index=True)   # klucz ćwiczenia (np. "barbell_bench_press")
    exercise_name: str = ""                  # nazwa dla UI

    # Aktualny stan progresji
    working_weight_kg: float = 0.0           # aktualny ciężar roboczy
    current_reps: int = 0                    # aktualna liczba powtórzeń w zakresie
    reps_at_current_weight: int = 0          # najlepsze reps przy aktualnym ciężarze
    sessions_without_progress: int = 0       # licznik sesji bez progresu

    # Granice (wypełniane z bazy ćwiczeń lub defaults)
    target_reps_min: int = 8                 # dolna granica zakresu reps
    target_reps_max: int = 12               # górna granica zakresu reps
    target_rir: int = 2                      # docelowy RIR (Reps In Reserve)

    # Metadane
    calibrated: bool = False                 # czy była kalibracja
    last_session_date: Optional[date] = Field(default=None, index=True)
    deload_count: int = 0
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class RefreshTokenDB(SQLModel, table=True):
    __tablename__ = "refresh_tokens"

    id: Optional[str] = Field(
        default_factory=lambda: str(_uuid_mod.uuid4()),
        primary_key=True,
    )
    user_id: str = Field(foreign_key="users.id", index=True)
    jti: str = Field(unique=True, index=True)
    expires_at: datetime
    revoked: bool = Field(default=False, index=True)
    created_at: datetime = Field(default_factory=datetime.now)


# ─── EVOLVE Training Intelligence Lab — diagnostyka śledzenia decyzyjnego ───
# Tabele diagnostyczne są osobne od danych użytkownika i planów treningowych.
# Wszystkie posiadają user_id (FK do users) i są odczytywane wyłącznie przez
# właściciela trace. Są append-only (miękkie TTL zamiast nadpisywania).


class DiagnosticTraceDB(SQLModel, table=True):
    """Główny rekord trace — jeden wpis na uruchomienie generowania/adaptacji."""

    __tablename__ = "diagnostic_traces"
    __table_args__ = (
        Index("ix_diagnostic_traces_user_created", "user_id", "created_at"),
        Index("ix_diagnostic_traces_user_run", "user_id", "run_id"),
        Index("ix_diagnostic_traces_type_created", "trace_type", "created_at"),
    )

    id: Optional[str] = Field(
        default_factory=lambda: str(_uuid_mod.uuid4()),
        primary_key=True,
    )
    user_id: str = Field(foreign_key="users.id", index=True)
    run_id: Optional[str] = Field(default=None, index=True)
    trace_type: str = Field(index=True)  # "generation" | "adaptation" | "decision"
    trace_json: str = Field(sa_type=Text)  # serializowany trace-schema-v1 JSON
    created_at: datetime = Field(default_factory=datetime.now, index=True)


class DiagnosticTraceEventDB(SQLModel, table=True):
    """Zdarzenie wewnątrz trace — np. wybór ćwiczenia, odrzucenie kandydata,
    decyzja adaptacji. Powiązane z DiagnosticTraceDB przez trace_id."""

    __tablename__ = "diagnostic_trace_events"
    __table_args__ = (
        Index("ix_diagnostic_trace_events_trace_stage", "trace_id", "stage"),
        Index("ix_diagnostic_trace_events_trace_timestamp", "trace_id", "timestamp"),
    )

    id: Optional[str] = Field(
        default_factory=lambda: str(_uuid_mod.uuid4()),
        primary_key=True,
    )
    trace_id: str = Field(foreign_key="diagnostic_traces.id", index=True)
    stage: str = Field(index=True)
    timestamp: datetime = Field(default_factory=datetime.now, index=True)
    event_json: str = Field(sa_type=Text)  # serializowany TraceEvent JSON


class DiagnosticTraceInputSnapshotDB(SQLModel, table=True):
    """Zamrożona kopia danych wejściowych (profile, assessment, progress evidence)
    do reprodukowalności przypadku. Powiązana z trace przez trace_id."""

    __tablename__ = "diagnostic_trace_input_snapshots"
    __table_args__ = (
        Index("ix_diagnostic_trace_snapshots_trace", "trace_id"),
    )

    id: Optional[str] = Field(
        default_factory=lambda: str(_uuid_mod.uuid4()),
        primary_key=True,
    )
    trace_id: str = Field(foreign_key="diagnostic_traces.id", index=True)
    profile_fingerprint: Optional[str] = None
    assessment_fingerprint: Optional[str] = None
    progress_fingerprint: Optional[str] = None
    snapshot_json: str = Field(sa_type=Text)  # TraceInputSnapshot serializowany
    created_at: datetime = Field(default_factory=datetime.now, index=True)

