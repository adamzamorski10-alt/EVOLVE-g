"""UI contract for the currently scoped, strength-only Plan creator."""

from pathlib import Path


INDEX_HTML = Path(__file__).resolve().parents[1] / "index.html"


def test_plan_creator_exposes_one_strength_flow_without_legacy_edit_routing():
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
    assert 'id="pbCustomModeContainer"' in builder  # retained markup, not used as an edit route
    route_start = html.index("function openPlanBuilderModal(")
    route_end = html.index("function closePlanBuilderModal()", route_start)
    route = html[route_start:route_end]
    assert "if (mode === 'edit')" in route
    assert "void openEditPlanModal();" in route
    assert "setPlanBuilderMode('custom')" not in route
    assert "if (mode === 'edit') setPlanBuilderMode('custom')" not in html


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


def test_muscle_priority_slider_updates_locally_and_generates_after_change():
    html = INDEX_HTML.read_text(encoding="utf-8")
    handler_start = html.index("function onSmartMusclePriorityChange(")
    handler_end = html.index("function updateSmartAnatomyColors(", handler_start)
    handlers = html[handler_start:handler_end]
    slider_start = html.index('id="smartMusclePrioritySlider"')
    slider = html[slider_start:html.index(" />", slider_start)]

    assert "_smartPlanState.musclePriorities[key] = prio" in handlers
    assert "updateSmartAnatomyColors()" in handlers
    assert "renderSmartMuscleBadges()" not in handlers
    assert "generateSmartPlan" not in handlers.split("function commitSmartMusclePriorityChange()")[0]
    assert "oninput=\"onSmartMusclePriorityChange(this.value)\"" in slider
    assert "onchange=\"commitSmartMusclePriorityChange()\"" in slider
    assert "priorytet wpływa" not in html.lower()


def test_active_plan_editor_is_independent_and_supports_weekly_edits():
    html = INDEX_HTML.read_text(encoding="utf-8")
    start = html.index("async function openEditPlanModal()")
    end = html.index("function closeEditPlanModal()", start)
    editor_entry = html[start:end]

    assert "openPlanBuilderModal" not in editor_entry
    assert "'/app/plan/current'" in editor_entry
    assert 'id="epDaySelect"' in html
    assert "Przerwa s" in html
    assert "Trafne zamienniki" in html or "Pokaż trafne zamienniki" in html
    assert "epPersistCanonicalPlan" in html
    assert "fitai_plan_history_" in html
    assert "Zapisano plan. Wcześniejszy stan zachowano w historii." in html
