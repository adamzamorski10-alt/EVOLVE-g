"""UI contract for the currently scoped, strength-only Plan creator."""

from pathlib import Path


INDEX_HTML = Path(__file__).resolve().parents[1] / "index.html"


def test_plan_creator_exposes_one_strength_flow_and_keeps_legacy_editor():
    html = INDEX_HTML.read_text(encoding="utf-8")
    start = html.index("<!-- ═══════════════ PLAN BUILDER MODAL ═══════════════ -->")
    end = html.index("<!-- ═══ KONIEC PLAN BUILDER MODAL ═══ -->", start)
    builder = html[start:end]

    assert 'id="pbModeCustomTab"' not in builder
    assert "Tryb Indywidualny (Własny)" not in builder
    assert "Przygotowanie Sportowe & Cele Dyscypliny" not in builder
    assert 'data-sport="football"' not in builder
    assert 'data-sport="running"' not in builder
    assert "setSmartDayType" not in builder

    assert 'id="anatomyFrontSvg"' in builder
    assert 'id="anatomyBackSvg"' in builder
    assert 'id="smartMusclePrioritySlider"' in builder
    assert 'id="smartDayLocationRows"' in builder
    assert 'id="smartPlanPreviewArea"' in builder
    assert 'id="pbCustomModeContainer"' in builder
    assert "setPlanBuilderMode('custom')" in html  # legacy edit entry remains available


def test_smart_creator_defaults_to_strength_only():
    html = INDEX_HTML.read_text(encoding="utf-8")
    state_start = html.index("const _smartPlanState = {")
    state_end = html.index("\n    };", state_start)
    smart_state = html[state_start:state_end]

    assert "sport: 'none'" in smart_state


def test_smart_preview_posts_overrides_without_writing_profile_first():
    html = INDEX_HTML.read_text(encoding="utf-8")
    start = html.index("async function _generateSmartPlanFromBackend(")
    end = html.index("\n    function generateSmartPlan(", start)
    generator = html[start:end]

    assert "profile_overrides: profileOverrides" in generator
    assert "profilePayload" not in generator
    assert "availability: { days: fullDays" in generator
    assert "preview: !persistPlan" in generator
    assert "fetch(base + '/app/profile'" not in generator
    assert "fetch(base + '/app/plan/availability'" not in generator
