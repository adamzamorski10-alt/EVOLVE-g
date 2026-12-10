"""Anonimizacja danych diagnostycznych w raportach wychodzących poza kontekst właściciela."""

from __future__ import annotations

from typing import Any


# Pola uznawane za osobowe — usuwane/maskowane w anonimizowanych raportach.
_PERSONAL_FIELDS = {
    "user_id",
    "email",
    "nickname",
    "name",
    "identity_id",
    "user_key",
    "user_number",
    "linked_discord_id",
    "discord_user_id",
}


def anonymize_dict(data: dict[str, Any], *, drop_personal: bool = True) -> dict[str, Any]:
    """Zwraca kopię słownika z opcjonalnie usuniętymi polami osobowymi.

    Nie mutuje oryginału. Dla zagnieżdżonych struktur przetwarza rekurencyjnie
    tylko na poziomie dict — listy są kopiowane płytko (ich elementy dict też
    są anonimizowane).
    """
    if not isinstance(data, dict):
        return data
    result: dict[str, Any] = {}
    for key, value in data.items():
        if drop_personal and key in _PERSONAL_FIELDS:
            continue
        if isinstance(value, dict):
            result[key] = anonymize_dict(value, drop_personal=drop_personal)
        elif isinstance(value, list):
            result[key] = [
                anonymize_dict(item, drop_personal=drop_personal) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            result[key] = value
    return result


def anonymize_trace_dict(data: dict[str, Any], *, drop_personal: bool = True) -> dict[str, Any]:
    """Anonimizuje słownik trace — usuwa user_id i inne pola osobowe."""
    return anonymize_dict(data, drop_personal=drop_personal)
