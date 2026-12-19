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


def test_active_plan_editor_requires_and_verifies_canonical_backend_save():
    html = INDEX_HTML.read_text(encoding="utf-8")
    start = html.index("async function epPersistCanonicalPlan(")
    end = html.index("// --- Remove ---", start)
    persist = html[start:end]
    save_start = html.index("async function saveEditedPlan()")
    save_end = html.index("// EDIT DIET MODAL", save_start)
    save = html[save_start:save_end]

    assert "if (!token) throw new Error" in persist
    assert "if (!window.API_BASE) throw new Error" in persist
    assert "find(entry => entry?.day === fullDay)" in persist
    assert "if (!previousDay" in persist
    assert "method: 'PUT'" in persist
    assert "const verified = await epFetchCanonicalPlan(token)" in persist
    assert "epDayMatchesDraft" in persist
    assert "return { previousPlan: currentPayload, savedPlan: verified }" in persist
    assert "const result = await epPersistCanonicalPlan(_editPlanDay" in save
    assert "p.trainingPlan = epTrainingPlanFromCanonical(result.savedPlan)" in save
    assert "showToast(error.message" in save
    assert "Plan zachowano lokalnie" not in save
    assert "window._suppressPlanPersist = true" in save
    replacement_start = html.index("function epReplaceWithAlternative(")
    replacement_end = html.index("async function epLoadAlternatives(", replacement_start)
    replacement = html[replacement_start:replacement_end]
    assert "sets: current.sets" in replacement
    assert "rest_seconds: current.rest_seconds" in replacement
    assert "weight_kg: alternative.weight_kg ?? 0" in replacement


def test_active_plan_editor_uses_more_space_with_mobile_internal_scrolling():
    html = INDEX_HTML.read_text(encoding="utf-8")
    start = html.index('<div id="editPlanModal"')
    end = html.index('<!-- ====== ADD CUSTOM EXERCISE MODAL ====== -->', start)
    modal = html[start:end]

    assert "max-w-6xl" in modal
    assert "height:min(92vh,840px)" in modal
    assert 'id="editPlanDayPanel"' in modal
    assert 'id="editPlanCatalogPanel"' in modal
    assert "overflow-y-auto" in modal
    assert "height: 94dvh" in html
    assert "flex-shrink-0" in modal
