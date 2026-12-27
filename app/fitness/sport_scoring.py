"""Deterministic sport ratings calculated only from canonical attempts."""

from datetime import date, timedelta
from typing import Iterable

RATING_ANCHORS = (25.0, 50.0, 75.0, 95.0)
WINDOW_DAYS = 90
MIN_ATTEMPTS = 20
MIN_PHYSICAL_MEASUREMENTS = 2
CALIBRATION = {
    "speed": {"calibrated": False, "anchors": (12.0, 11.0, 10.0, 9.0)},
    "jump": {"calibrated": False, "anchors": (20.0, 35.0, 50.0, 65.0)},
}


def _interpolate(value: float, anchors: tuple[float, ...], *, inverse: bool = False) -> float:
    points = list(anchors)
    if inverse:
        points = [-point for point in points]
        value = -value
    if value <= points[0]:
        return RATING_ANCHORS[0]
    for index in range(1, len(points)):
        if value <= points[index]:
            ratio = (value - points[index - 1]) / (points[index] - points[index - 1])
            return round(RATING_ANCHORS[index - 1] + ratio * 20, 1)
    return RATING_ANCHORS[-1]


def _shot_score(category: str, percentage: float) -> float:
    """Return transparent performance percentage (0-100) without inflated benchmark interpolation."""
    return round(max(0.0, min(100.0, percentage)), 1)


def calculate_sport_ratings(rows: Iterable, today: date | None = None) -> dict:
    today = today or date.today()
    cutoff = today - timedelta(days=WINDOW_DAYS)
    current = [row for row in rows if row.attempt_date >= cutoff and row.attempt_date <= today]
    previous = [row for row in rows if today - timedelta(days=180) <= row.attempt_date < cutoff]
    details: dict[str, dict] = {}
    ratings: dict[str, float | None] = {}
    for category in ("free", "layup", "mid", "three", "handle", "speed", "jump", "defense", "condition"):
        matching = [row for row in current if row.category == category]
        count = sum((row.attempts or 0) for row in matching)
        made = None
        errors = None
        latest_value = None
        unit = None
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
                score = _interpolate(average, CALIBRATION[category]["anchors"], inverse=category == "speed")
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
            percentage = (made_sum / denominator * 100) if denominator else None
            if category == "handle":
                errors = errors_sum
                if denominator:
                    percentage = max(0.0, (1 - errors_sum / denominator) * 100)
            else:
                made = made_sum
            score = _shot_score(category, percentage) if sufficient and percentage is not None else None
            reason = None if score is not None else ("brak testu" if category in {"defense", "condition"} else f"brakuje: {max(0, MIN_ATTEMPTS - count)} prób")
        ratings[category] = score
        details[category] = {
            "attempts": count,
            "made": made,
            "errors": errors,
            "latest_value": latest_value,
            "unit": unit,
            "measurements": len(matching),
            "rating": score,
            "reason": reason,
        }

    measured = [value for value in ratings.values() if value is not None]
    overall = round(sum(measured) / len(measured), 1) if len(measured) >= 3 else None
    overall_reason = None if overall is not None else "brakuje: minimum 3 zmierzone umiejętności"
    total_attempts = sum(item["attempts"] for item in details.values())
    newest = max((row.attempt_date for row in current), default=None)
    days_old = (today - newest).days if newest else None
    confidence = "wysoka" if total_attempts >= 100 and len(measured) >= 4 and (days_old or 999) <= 30 else (
        "średnia" if total_attempts >= 40 and len(measured) >= 2 and (days_old or 999) <= 90 else "niska"
    )
    trend: dict[str, float | None] = {}
    for category in ratings:
        old = [row for row in previous if row.category == category]
        if not old or ratings[category] is None:
            trend[category] = None
            continue
        old_score = calculate_sport_ratings(old, today=cutoff - timedelta(days=1))["ratings"].get(category)
        trend[category] = round(ratings[category] - old_score, 1) if old_score is not None else None
    return {
        "ratings": ratings,
        "details": details,
        "overall": overall,
        "overall_reason": overall_reason,
        "confidence": confidence,
        "trend": trend,
        "calibration": {"speed": False, "jump": False},
    }
