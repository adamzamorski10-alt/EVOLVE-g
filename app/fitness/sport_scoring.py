"""Deterministic contextual sport ratings (1-100) calculated only from canonical attempts."""

from datetime import date, timedelta
from typing import Iterable

WINDOW_DAYS = 90
MIN_ATTEMPTS = 20
MIN_PHYSICAL_MEASUREMENTS = 2
CALIBRATION = {
    "speed": {"calibrated": False, "anchors": (12.0, 11.0, 10.0, 9.0)},
    "jump": {"calibrated": False, "anchors": (20.0, 35.0, 50.0, 65.0)},
}

# Category-specific (input_pct_anchors, rating_anchors_1_to_100)
_SKILL_CURVES: dict[str, tuple[tuple[float, ...], tuple[float, ...]]] = {
    "free": ((35.0, 55.0, 70.0, 82.0, 92.0), (20.0, 42.0, 65.0, 82.0, 95.0)),
    "layup": ((40.0, 60.0, 75.0, 88.0, 96.0), (20.0, 42.0, 65.0, 82.0, 95.0)),
    "mid": ((20.0, 35.0, 50.0, 65.0, 85.0), (20.0, 40.0, 60.0, 76.0, 95.0)),
    "three": ((15.0, 25.0, 35.0, 45.0, 55.0), (20.0, 45.0, 70.0, 88.0, 98.0)),
    "shot": ((35.0, 55.0, 70.0, 85.0, 95.0), (20.0, 42.0, 65.0, 82.0, 95.0)),
    "handle": ((65.0, 78.0, 88.0, 94.0, 98.0), (20.0, 45.0, 70.0, 85.0, 95.0)),
}
_PRESSURE_KEYWORDS = ("presj", "pressure", "obrońc", "obronc", "contested", "kontakt", "mecz", "game", "closeout", "1v1")


def _interpolate_curve(value: float, x_points: tuple[float, ...], y_points: tuple[float, ...], *, inverse: bool = False) -> float:
    xs = list(x_points)
    if inverse:
        xs = [-x for x in xs]
        value = -value
    if value <= xs[0]:
        return round(max(1.0, y_points[0]), 1)
    for index in range(1, len(xs)):
        if value <= xs[index]:
            ratio = (value - xs[index - 1]) / (xs[index] - xs[index - 1])
            return round(y_points[index - 1] + ratio * (y_points[index] - y_points[index - 1]), 1)
    return round(min(100.0, y_points[-1]), 1)


def _attempt_context_credit(row, category: str) -> tuple[float, str]:
    """Return contextual percentage-point difficulty credit and label for an attempt."""
    source = str(getattr(row, "source", "") or "").lower()
    text = f"{getattr(row, 'drill_name', '') or ''} {getattr(row, 'notes', '') or ''}".lower()
    if source == "game":
        credit = 12.0 if category in {"three", "mid"} else (10.0 if category == "layup" else 5.0)
        return credit, "meczowy"
    if any(kw in text for kw in _PRESSURE_KEYWORDS):
        credit = 8.0 if category in {"layup", "mid", "three", "shot"} else 5.0
        return credit, "pod presją"
    return 0.0, "bez presji"


def _contextual_score(category: str, effective_pct: float) -> float:
    x_pts, y_pts = _SKILL_CURVES.get(category, _SKILL_CURVES["shot"])
    return _interpolate_curve(effective_pct, x_pts, y_pts)


_CATEGORY_LABELS: dict[str, str] = {
    "free": "Rzuty wolne",
    "layup": "Layup / wykończenie",
    "mid": "Półdystans",
    "three": "Rzut za 3",
    "handle": "Kozłowanie",
    "speed": "Szybkość",
    "jump": "Wyskok",
    "defense": "Obrona",
    "condition": "Kondycja",
}

_POSITION_FOCUS: dict[str, set[str]] = {
    "PG": {"handle", "three", "free"},
    "SG": {"three", "mid", "free"},
    "SF": {"three", "layup", "defense"},
    "PF": {"layup", "mid", "defense"},
    "C": {"layup", "free", "defense"},
}


def _sample_confidence(category: str, detail: dict) -> str:
    if category in {"speed", "jump"}:
        measurements = int(detail.get("measurements") or 0)
        return "wysoka" if measurements >= 4 else "średnia"
    attempts = int(detail.get("attempts") or 0)
    if attempts >= 60:
        return "wysoka"
    if attempts >= 30:
        return "średnia"
    return "umiarkowana"


def _format_evidence(category: str, detail: dict) -> str:
    attempts = int(detail.get("attempts") or 0)
    ctx = detail.get("context")
    if category in {"speed", "jump"} and detail.get("latest_value") is not None:
        unit = "s" if detail.get("unit") == "seconds" else (detail.get("unit") or "")
        return f"Ostatni wynik: {detail['latest_value']} {unit}".strip() + f" ({detail.get('measurements', 0)} pom.)"
    if category == "handle":
        errors = int(detail.get("errors") or 0)
        raw = detail.get("raw_pct")
        pct_text = f" · {raw:.1f}% czystości" if raw is not None else ""
        base = f"{errors} bł. / {attempts} prób{pct_text}"
    else:
        made = int(detail.get("made") or 0)
        raw = detail.get("raw_pct")
        pct_text = f" ({raw:.1f}%)" if raw is not None else ""
        base = f"{made}/{attempts}{pct_text}"
    return f"{base} · kontekst: {ctx}" if ctx else base


def derive_sport_insights(
    ratings_payload: dict,
    basketball_profile: dict | None = None,
) -> dict:
    """Derive strengths and development priorities strictly from reliable Part 1 ratings."""
    ratings = ratings_payload.get("ratings") or {}
    details = ratings_payload.get("details") or {}
    confidence = ratings_payload.get("confidence") or "niska"
    position = str((basketball_profile or {}).get("primary_position") or "").strip().upper()
    position_skills = _POSITION_FOCUS.get(position, set())

    rated_items: list[dict] = []
    insufficient_data: list[dict] = []

    for category, label in _CATEGORY_LABELS.items():
        rating = ratings.get(category)
        detail = details.get(category) or {}
        if rating is None:
            insufficient_data.append({
                "category": category,
                "label": label,
                "attempts": int(detail.get("attempts") or 0),
                "measurements": int(detail.get("measurements") or 0),
                "reason": detail.get("reason") or "brak wystarczających danych",
            })
            continue

        sample_conf = _sample_confidence(category, detail)
        evidence = _format_evidence(category, detail)
        rated_items.append({
            "category": category,
            "label": label,
            "rating": float(rating),
            "attempts": int(detail.get("attempts") or 0),
            "context": detail.get("context"),
            "sample_confidence": sample_conf,
            "evidence": evidence,
            "position_relevant": category in position_skills,
        })

    strengths = [
        {
            **item,
            "interpretation": (
                f"Wysoka powtarzalność w kategorii {item['label']} "
                f"(ocena {round(item['rating'])}/100, pewność próby: {item['sample_confidence']})."
            ),
        }
        for item in sorted(
            (x for x in rated_items if x["rating"] >= 75.0),
            key=lambda x: (-x["rating"], -x["attempts"]),
        )[:3]
    ]

    development_areas = [
        {
            **item,
            "interpretation": (
                f"Wynik {round(item['rating'])}/100 jest poniżej progu mocnej strony — "
                + (f"kluczowy obszar dla pozycji {position}." if item["position_relevant"] else "warto włączyć do najbliższych celów.")
            ),
            "suggested_goal": {
                "title": f"Poprawić: {item['label']}",
                "goal_type": "basketball",
                "metric_key": "sport_skill_rating",
                "skill_category": item["category"],
                "baseline_value": round(item["rating"], 1),
                "target_value": float(min(95, max(75, round(item["rating"] + 10)))),
            },
        }
        for item in sorted(
            (x for x in rated_items if x["rating"] < 70.0),
            key=lambda x: (0 if x["position_relevant"] else 1, x["rating"], -x["attempts"]),
        )[:3]
    ]

    rated_count = len(rated_items)
    if rated_count == 0:
        status = "insufficient_data"
        summary = "Za mało wiarygodnych pomiarów, aby wyznaczyć mocne strony i priorytety rozwojowe."
    elif rated_count < 3:
        status = "limited"
        summary = f"Częściowa analiza na podstawie {rated_count} ocenionych obszarów (pewność ogólna: {confidence})."
    else:
        status = "ready"
        summary = f"Analiza oparta na {rated_count} ocenionych obszarach (pewność ogólna: {confidence})."

    position_note = (
        f"Uwzględniono priorytety dla pozycji {position}."
        if position and position in _POSITION_FOCUS
        else None
    )

    return {
        "status": status,
        "summary": summary,
        "rated_count": rated_count,
        "strengths": strengths,
        "development_areas": development_areas,
        "insufficient_data": insufficient_data,
        "position_note": position_note,
    }


def calculate_sport_ratings(
    rows: Iterable,
    today: date | None = None,
    basketball_profile: dict | None = None,
) -> dict:
    today = today or date.today()
    cutoff = today - timedelta(days=WINDOW_DAYS)
    current = [row for row in rows if row.attempt_date >= cutoff and row.attempt_date <= today]
    previous = [row for row in rows if today - timedelta(days=180) <= row.attempt_date < cutoff]
    details: dict[str, dict] = {}
    ratings: dict[str, float | None] = {}
    weights: dict[str, float] = {}

    for category in ("free", "layup", "mid", "three", "handle", "speed", "jump", "defense", "condition"):
        matching = [row for row in current if row.category == category]
        count = sum((row.attempts or 0) for row in matching)
        made = None
        errors = None
        raw_pct = None
        latest_value = None
        unit = None
        context_labels: set[str] = set()

        if category in {"speed", "jump"}:
            values = [row.value for row in matching if row.value is not None]
            units = [getattr(row, "unit", None) for row in matching if row.value is not None]
            latest_value = values[-1] if values else None
            unit = units[-1] if units else None
            is_calibrated = bool(CALIBRATION[category]["calibrated"])
            sufficient = is_calibrated and len(values) >= MIN_PHYSICAL_MEASUREMENTS
            score = None
            if sufficient:
                average = sum(values) / len(values)
                score = _interpolate_curve(average, CALIBRATION[category]["anchors"], (25.0, 50.0, 75.0, 95.0), inverse=category == "speed")
            if score is not None:
                reason = None
            elif not values:
                reason = "brak testu"
            elif not is_calibrated:
                reason = "brak kalibracji (surowy pomiar zachowany)"
            else:
                reason = f"brakuje: {max(0, MIN_PHYSICAL_MEASUREMENTS - len(values))} pomiarów"
        else:
            made_sum = sum((row.made or 0) for row in matching)
            errors_sum = sum((row.errors or 0) for row in matching)
            denominator = count or sum((row.attempts or 0) for row in matching)
            sufficient = denominator >= MIN_ATTEMPTS
            if category == "handle":
                errors = errors_sum
                if denominator:
                    raw_pct = round(max(0.0, (1 - errors_sum / denominator) * 100), 1)
            else:
                made = made_sum
                if denominator:
                    raw_pct = round(made_sum / denominator * 100, 1)

            score = None
            if sufficient and denominator:
                weighted_eff_sum = 0.0
                for row in matching:
                    att = row.attempts or 0
                    if att <= 0:
                        continue
                    credit, ctx_label = _attempt_context_credit(row, category)
                    context_labels.add(ctx_label)
                    row_pct = max(0.0, (1 - (row.errors or 0) / att) * 100) if category == "handle" else ((row.made or 0) / att * 100)
                    weighted_eff_sum += min(100.0, row_pct + credit) * att
                effective_pct = weighted_eff_sum / denominator
                score = _contextual_score(category, effective_pct)
                weights[category] = min(1.0, denominator / 60.0)
            reason = None if score is not None else ("brak testu" if category in {"defense", "condition"} else f"brakuje: {max(0, MIN_ATTEMPTS - count)} prób")

        ratings[category] = score
        details[category] = {
            "attempts": count,
            "made": made,
            "errors": errors,
            "raw_pct": raw_pct,
            "latest_value": latest_value,
            "unit": unit,
            "context": " + ".join(sorted(context_labels)) if context_labels else None,
            "measurements": len(matching),
            "rating": score,
            "reason": reason,
        }

    measured_items = [(cat, val) for cat, val in ratings.items() if val is not None]
    if len(measured_items) >= 3:
        total_w = sum(weights.get(cat, 0.5) for cat, _ in measured_items)
        overall = round(sum(val * weights.get(cat, 0.5) for cat, val in measured_items) / total_w, 1) if total_w > 0 else None
    else:
        overall = None
    overall_reason = None if overall is not None else "brakuje: minimum 3 zmierzone umiejętności"
    total_attempts = sum(item["attempts"] for item in details.values())
    newest = max((row.attempt_date for row in current), default=None)
    days_old = (today - newest).days if newest else None
    confidence = "wysoka" if total_attempts >= 100 and len(measured_items) >= 4 and (days_old or 999) <= 30 else (
        "średnia" if total_attempts >= 40 and len(measured_items) >= 2 and (days_old or 999) <= 90 else "niska"
    )
    trend: dict[str, float | None] = {}
    for category in ratings:
        old = [row for row in previous if row.category == category]
        if not old or ratings[category] is None:
            trend[category] = None
            continue
        old_score = calculate_sport_ratings(old, today=cutoff - timedelta(days=1))["ratings"].get(category)
        trend[category] = round(ratings[category] - old_score, 1) if old_score is not None else None
    result = {
        "ratings": ratings,
        "details": details,
        "overall": overall,
        "overall_reason": overall_reason,
        "confidence": confidence,
        "trend": trend,
        "calibration": {"speed": False, "jump": False},
    }
    result["insights"] = derive_sport_insights(result, basketball_profile=basketball_profile)
    return result
