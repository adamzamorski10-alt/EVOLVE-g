"""Generowanie czytelnych raportów (Markdown / HTML) z trace diagnostycznego."""

from __future__ import annotations

from typing import Any


def _esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _bullets(items: list[str]) -> str:
    if not items:
        return "_brak_"
    return "\n".join(f"- {_esc(i)}" for i in items)


def generation_report_md(trace: dict[str, Any]) -> str:
    """Raport Markdown dla trace generowania."""
    decisions = trace.get("decisions", []) or []
    inputs = trace.get("inputs", {}) or {}
    output = trace.get("output_summary", {}) or {}

    lines: list[str] = []
    lines.append(f"# Raport diagnostyczny — generowanie planu")
    lines.append("")
    lines.append(f"- **Trace ID:** {_esc(trace.get('trace_id', '-'))}")
    lines.append(f"- **Użytkownik:** {_esc(trace.get('user_id', '-'))}")
    lines.append(f"- **Timestamp:** {_esc(trace.get('timestamp', '-'))}")
    lines.append(f"- **Wersja kodu (git_sha):** {_esc(str(trace.get('git_sha')))}")
    lines.append(f"- **Generator:** {_esc(str(trace.get('generator_variant')))}")
    lines.append(f"- **Planer:** {_esc(str(trace.get('planner_version')))}")
    lines.append(f"- **Status:** {_esc(str(trace.get('status', {}).get('value', '-')))}")
    if trace.get("status", {}).get("reason"):
        lines.append(f"- **Przyczyna statusu:** {_esc(trace['status']['reason'])}")
    if trace.get("duration_ms") is not None:
        lines.append(f"- **Czas wykonania:** {trace['duration_ms']} ms")
    lines.append("")

    lines.append("## Dane wejściowe (snapshot)")
    lines.append("")
    lines.append(f"- profile_fingerprint: {_esc(str(inputs.get('profile_fingerprint')))}")
    lines.append(f"- assessment_fingerprint: {_esc(str(inputs.get('assessment_fingerprint')))}")
    lines.append(f"- progress_fingerprint: {_esc(str(inputs.get('progress_fingerprint')))}")
    lines.append("")

    lines.append("## Decyzje generatora")
    lines.append("")
    if decisions:
        for d in decisions:
            lines.append(f"### {_esc(d.get('stage', 'decision'))}")
            lines.append("")
            if d.get("decision"):
                lines.append(f"- **Decyzja:** {_esc(d['decision'])}")
            if d.get("reason_codes"):
                lines.append(f"- **Kody przyczyn:** {', '.join(_esc(c) for c in d['reason_codes'])}")
            if d.get("missing_data"):
                lines.append(f"- **Brakujące dane:** {', '.join(_esc(m) for m in d['missing_data'])}")
            if d.get("inputs"):
                lines.append(f"- **Wejścia:** `{_esc(str(d['inputs']))}`")
            if d.get("outputs"):
                lines.append(f"- **Wyjścia:** `{_esc(str(d['outputs']))}`")
            if d.get("considered_but_not_applied"):
                lines.append(f"- **Rozważane, nie zastosowane:** `{_esc(str(d['considered_but_not_applied']))}`")
            if d.get("error"):
                lines.append(f"- **Błąd instrumentacji:** {_esc(d['error'])}")
            lines.append("")
    else:
        lines.append("_brak zarejestrowanych decyzji_")
        lines.append("")

    lines.append("## Podsumowanie wyjścia")
    lines.append("")
    if output:
        for key, value in output.items():
            lines.append(f"- **{_esc(str(key))}:** {_esc(str(value))}")
    else:
        lines.append("_brak danych podsumowania_")
    lines.append("")

    gaps = trace.get("instrumentation_gaps", []) or []
    if gaps:
        lines.append("## Luki instrumentacji")
        lines.append("")
        lines.append(_bullets(gaps))
        lines.append("")

    lines.append("---\n*Wygenerowane przez EVOLVE Training Intelligence Lab (trace-schema-v1)*")
    return "\n".join(lines)


def adaptation_report_md(trace: dict[str, Any]) -> str:
    """Raport Markdown dla trace adaptacji."""
    decisions = trace.get("decisions", []) or []
    considered = trace.get("considered_but_not_applied", []) or []
    summary = trace.get("summary", {}) or {}

    lines: list[str] = []
    lines.append(f"# Raport diagnostyczny — adaptacja planu")
    lines.append("")
    lines.append(f"- **Trace ID:** {_esc(trace.get('trace_id', '-'))}")
    lines.append(f"- **Użytkownik:** {_esc(trace.get('user_id', '-'))}")
    lines.append(f"- **Timestamp:** {_esc(trace.get('timestamp', '-'))}")
    lines.append(f"- **Algorytm:** {_esc(str(trace.get('algorithm')))}")
    lines.append(f"- **Status:** {_esc(str(trace.get('status', {}).get('value', '-')))}")
    lines.append(f"- **Wersja kodu (git_sha):** {_esc(str(trace.get('git_sha')))}")
    lines.append(f"- **Sesje źródłowe:** {', '.join(_esc(s) for s in (trace.get('source_session_ids') or [])) or 'brak'}")
    lines.append(f"- **Dzień źródłowy:** {_esc(str(trace.get('source_day')))}")
    lines.append(f"- **Fingerprint planu bazowego:** {_esc(str(trace.get('base_plan_fingerprint')))}")
    lines.append(f"- **ID rewizji:** {_esc(str(trace.get('revision_id')))}")
    if trace.get("duration_ms") is not None:
        lines.append(f"- **Czas wykonania:** {trace['duration_ms']} ms")
    lines.append("")

    lines.append("## Podsumowanie decyzji")
    lines.append("")
    if summary:
        for key, value in summary.items():
            lines.append(f"- **{_esc(str(key))}:** {_esc(str(value))}")
    else:
        lines.append("_brak podsumowania_")
    lines.append("")

    lines.append("## Decyzje per ćwiczenie")
    lines.append("")
    if decisions:
        for d in decisions:
            lines.append(f"### {_esc(d.get('stage', 'exercise'))} — {_esc(str(d.get('inputs', {}).get('exercise_key', '-')))}")
            lines.append("")
            if d.get("decision"):
                lines.append(f"- **Decyzja:** {_esc(d['decision'])}")
            if d.get("reason_codes"):
                lines.append(f"- **Kody przyczyn:** {', '.join(_esc(c) for c in d['reason_codes'])}")
            if d.get("missing_data"):
                lines.append(f"- **Brakujące dane:** {', '.join(_esc(m) for m in d['missing_data'])}")
            if d.get("considered_but_not_applied"):
                lines.append(f"- **Rozważane, nie zastosowane:** `{_esc(str(d['considered_but_not_applied']))}`")
            if d.get("error"):
                lines.append(f"- **Błąd instrumentacji:** {_esc(d['error'])}")
            lines.append("")
    else:
        lines.append("_brak zarejestrowanych decyzji_")
        lines.append("")

    if considered:
        lines.append("## Rozważane, ale nie zastosowane (cały plan)")
        lines.append("")
        lines.append(_bullets([str(c) for c in considered]))
        lines.append("")

    gaps = trace.get("instrumentation_gaps", []) or []
    if gaps:
        lines.append("## Luki instrumentacji")
        lines.append("")
        lines.append(_bullets(gaps))
        lines.append("")

    lines.append("---\n*Wygenerowane przez EVOLVE Training Intelligence Lab (trace-schema-v1)*")
    return "\n".join(lines)


def generation_report_html(trace: dict[str, Any]) -> str:
    """Raport HTML dla trace generowania (prostym, bez zewnętrznych zależności)."""
    md = generation_report_md(trace)
    # Bardzo prosta konwersja Markdown -> HTML (nagłówki, listy, pogrubienia)
    html_lines = ["<html><head><meta charset='utf-8'><title>Raport diagnostyczny — generowanie</title>",
                  "<style>body{font-family:system-ui,sans-serif;padding:24px;line-height:1.6} "
                  "h1{font-size:24px;border-bottom:1px solid #ccc}h2{font-size:20px} "
                  "h3{font-size:16px}code{background:#f4f4f4;padding:2px 4px;border-radius:3px} "
                  "pre{background:#f4f4f4;padding:10px;border-radius:4px;overflow:auto} "
                  "ul{padding-left:20px}</style></head><body>"]
    for line in md.split("\n"):
        if line.startswith("# "):
            html_lines.append(f"<h1>{_esc(line[2:])}</h1>")
        elif line.startswith("## "):
            html_lines.append(f"<h2>{_esc(line[3:])}</h2>")
        elif line.startswith("### "):
            html_lines.append(f"<h3>{_esc(line[4:])}</h3>")
        elif line.startswith("- "):
            html_lines.append(f"<li>{_esc(line[2:])}</li>")
        elif line == "":
            html_lines.append("")
        else:
            html_lines.append(f"<p>{_esc(line)}</p>")
    html_lines.append("</body></html>")
    return "\n".join(html_lines)


def adaptation_report_html(trace: dict[str, Any]) -> str:
    """Raport HTML dla trace adaptacji."""
    md = adaptation_report_md(trace)
    html_lines = ["<html><head><meta charset='utf-8'><title>Raport diagnostyczny — adaptacja</title>",
                  "<style>body{font-family:system-ui,sans-serif;padding:24px;line-height:1.6} "
                  "h1{font-size:24px;border-bottom:1px solid #ccc}h2{font-size:20px} "
                  "h3{font-size:16px}code{background:#f4f4f4;padding:2px 4px;border-radius:3px} "
                  "pre{background:#f4f4f4;padding:10px;border-radius:4px;overflow:auto} "
                  "ul{padding-left:20px}</style></head><body>"]
    for line in md.split("\n"):
        if line.startswith("# "):
            html_lines.append(f"<h1>{_esc(line[2:])}</h1>")
        elif line.startswith("## "):
            html_lines.append(f"<h2>{_esc(line[3:])}</h2>")
        elif line.startswith("### "):
            html_lines.append(f"<h3>{_esc(line[4:])}</h3>")
        elif line.startswith("- "):
            html_lines.append(f"<li>{_esc(line[2:])}</li>")
        elif line == "":
            html_lines.append("")
        else:
            html_lines.append(f"<p>{_esc(line)}</p>")
    html_lines.append("</body></html>")
    return "\n".join(html_lines)


def report_for_trace(trace: dict[str, Any], *, format: str = "md") -> str:
    """Zwraca raport w żądanym formacie na podstawie typu trace."""
    trace_type = trace.get("trace_type", "generation")
    if format == "html":
        if trace_type == "adaptation":
            return adaptation_report_html(trace)
        return generation_report_html(trace)
    if trace_type == "adaptation":
        return adaptation_report_md(trace)
    return generation_report_md(trace)
