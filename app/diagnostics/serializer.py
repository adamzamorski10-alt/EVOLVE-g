"""Serializacja trace do/z JSON oraz fingerprint do wykrywania zmian danych wejściowych."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, is_dataclass
from datetime import datetime
from typing import Any


def _default_serializer(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    if is_dataclass(obj):
        return asdict(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def serialize_trace(trace: Any) -> str:
    """Serializuje obiekt trace (dataclass) do canonical JSON string."""
    return json.dumps(
        asdict(trace) if is_dataclass(trace) else trace,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=_default_serializer,
    )


def deserialize_trace(json_str: str) -> dict[str, Any]:
    """Deserializuje JSON z powrotem do dict."""
    return json.loads(json_str)


def trace_fingerprint(value: Any) -> str:
    """Zwraca stabilny SHA-256 fingerprint wartości JSON-doowolnej."""
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def trace_to_dict(trace: Any) -> dict[str, Any]:
    """Konwertuje dataclass trace na dict gotowy do zapisu w bazie."""
    if is_dataclass(trace):
        return asdict(trace)
    return dict(trace)
