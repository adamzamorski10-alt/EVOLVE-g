from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

import pytest
import uvicorn

from main import app


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def browser_e2e_server():
    """Start uvicorn on an isolated SQLite DB migrated to alembic head."""
    tmpdir = Path(tempfile.mkdtemp(prefix="evolve_pts_e2e_"))
    db_path = tmpdir / "e2e.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["ENV"] = "development"

    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        env=env,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        import urllib.request

        deadline = time.time() + 20.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.0) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                time.sleep(0.2)
        else:
            raise RuntimeError("Timed out waiting for uvicorn test server")

        yield f"http://127.0.0.1:{port}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(tmpdir, ignore_errors=True)


@pytest.fixture(scope="module")
def pw_browser():
    playwright_sync = pytest.importorskip("playwright.sync_api")
    with playwright_sync.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        yield browser
        browser.close()


def _register_and_seed(base_url: str) -> tuple[str, dict]:
    import urllib.request

    email = f"e2e_{uuid.uuid4().hex[:8]}@example.com"
    req = urllib.request.Request(
        f"{base_url}/auth/register",
        data=json.dumps({"email": email, "password": "TestPassword123!", "name": "Tester E2E"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    token = data["access_token"]

    # Fetch profile
    prof_req = urllib.request.Request(
        f"{base_url}/app/profile",
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    with urllib.request.urlopen(prof_req, timeout=15) as resp:
        prof = json.loads(resp.read().decode("utf-8")).get("profile", {})

    return token, prof


def _open_authenticated_page(pw_browser, base_url: str, token: str, profile: dict):
    context = pw_browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    page = context.new_page()
    page.add_init_script(
        f"""
        localStorage.setItem('fitai_token', {json.dumps(token)});
        localStorage.setItem('fitai_profile', {json.dumps(json.dumps(profile))});
        localStorage.setItem('fitai_profiles', {json.dumps(json.dumps([profile]))});
        localStorage.setItem('fitai_active_profile_id', {json.dumps(profile.get('id', ''))});
        """
    )
    page.goto(f"{base_url}/", wait_until="load")
    page.wait_for_function("() => typeof window.showTab === 'function' && typeof window.evolveStartBasketballDrill === 'function'", timeout=15000)
    page.evaluate(
        """async () => {
            document.documentElement.classList.remove('auth-out', 'auth-loading');
            document.documentElement.classList.add('auth-in');
            document.getElementById('landingPage')?.classList.add('hidden');
            document.getElementById('dashboardPage')?.classList.remove('hidden');
            if (typeof syncProfileFromBackend === 'function') await syncProfileFromBackend();
        }"""
    )
    return context, page


def test_sport_drills_stay_in_sport_and_session_lifecycle(browser_e2e_server, pw_browser):
    """Flows 1, 2, 3:
    1. Sport -> Drille -> Trenuj stays in Sport, logs result into history without redirecting.
    2. Closing modal keeps active session banner in Sport -> Drille; resume & cancel empty session work.
    3. Active basketball session card NEVER appears in Plan siłowy (#panel-trening-plan).
    """
    token, prof = _register_and_seed(browser_e2e_server)
    context, page = _open_authenticated_page(pw_browser, browser_e2e_server, token, prof)
    try:
        # Navigate to Sport -> Drille and select Koszykówka
        page.locator('a[data-tab="basketball"]').click()
        page.wait_for_selector("#panel-sport-informacje.active", timeout=10000)
        page.evaluate("() => { window._selectedSportDrill = 'Koszykówka'; switchPlanTab('sport', 'drille'); }")
        page.wait_for_selector("#panel-sport-drille.active", timeout=10000)
        page.wait_for_selector('[data-basketball-action="start"]', timeout=10000)

        # Click "Trenuj" on first drill -> modal opens, STILL in Sport -> Drille!
        page.locator('[data-basketball-action="start"]').first.click()
        page.wait_for_selector("#evolveBasketballExecutionModal", timeout=10000)
        assert page.locator("#panel-sport-drille.active").is_visible()
        assert not page.locator("#panel-trening-plan.active").is_visible()
        assert page.locator("#tab-live-workout").is_hidden()

        # Close modal without logging -> active banner appears in Sport -> Drille
        page.locator("#bballCloseBtn").click()
        page.wait_for_selector("#evolveBasketballExecutionModal", state="detached", timeout=10000)
        page.wait_for_selector('#panel-sport-drille [data-bball-active-banner="1"]', timeout=10000)

        # Check Plan siłowy: NO basketball active banner!
        page.locator('a[data-tab="training"]').click()
        page.wait_for_selector("#panel-trening-plan.active", timeout=10000)
        page.wait_for_timeout(300)
        assert page.locator('#panel-trening-plan [data-bball-active-banner="1"]').count() == 0

        # Return to Sport -> Drille, resume, and cancel empty session
        page.locator('a[data-tab="basketball"]').click()
        page.evaluate("() => switchPlanTab('sport', 'drille')")
        page.wait_for_selector('#panel-sport-drille [data-bball-active-banner="1"]', timeout=10000)
        page.locator('#panel-sport-drille [data-bball-cancel-btn]').click()
        page.wait_for_selector('#panel-sport-drille [data-bball-active-banner="1"]', state="detached", timeout=10000)

        # Start again, log a result, complete session, and stay in Sport
        page.locator('[data-basketball-action="start"]').first.click()
        page.wait_for_selector("#evolveBasketballExecutionModal", timeout=10000)
        # Fill all required number/text fields in the dynamic schema form
        page.evaluate(
            """() => {
                const inputs = document.querySelectorAll('#bballResultForm [data-bball-field]');
                inputs.forEach(inp => {
                    const name = inp.getAttribute('data-bball-field');
                    const t = inp.getAttribute('data-bball-type');
                    if (t === 'str') inp.value = 'test';
                    else if (name === 'attempts') inp.value = '20';
                    else if (name === 'made') inp.value = '14';
                    else inp.value = '10';
                });
            }"""
        )
        page.locator("#bballSaveResultBtn").click()
        page.wait_for_selector("text=Zapisane wyniki w tej sesji (1)", timeout=10000)
        page.locator("#bballCompleteBtn").click()
        page.wait_for_selector("text=Sesja koszykarska zakończona i zapisana w historii", timeout=10000)
        assert page.locator("#panel-sport-drille.active").is_visible()
        page.locator("#bballCloseBtn").click()
    finally:
        context.close()


def test_trening_no_plan_sport_plan_routing_and_linked_session(browser_e2e_server, pw_browser):
    """Flows 4, 5, 6, 7:
    4. Entering Trening works with NO plan (does not auto-start).
    6a. Sport -> Plan rozwoju opens its own dashboard (#panel-sport-rozwoj.active) with empty state CTA.
    6b. CTA from Sport -> Plan rozwoju opens Plan -> Plan sportowy (#panel-trening-sport.active) generator.
    6c. After generating a plan, Sport -> Plan rozwoju shows the populated development dashboard (not wizard/editor).
    5 & 7. Generating a basketball plan displays schedule in Trening, and starting a sport activity
           from Trening preserves development_plan_link and stays in Trening.
    """
    token, prof = _register_and_seed(browser_e2e_server)
    context, page = _open_authenticated_page(pw_browser, browser_e2e_server, token, prof)
    try:
        # 4. Enter Trening with no plans (ensure no seeded local trainingPlan)
        page.evaluate("""() => {
            const p = typeof getCurrentProfile === 'function' ? getCurrentProfile() : null;
            if (p) { p.trainingPlan = {}; p.training_plan = {}; }
        }""")
        page.locator('a[data-tab="live-workout"]').click()
        page.wait_for_selector("#tab-live-workout:not(.hidden)", timeout=10000)
        page.wait_for_selector("#treningWeekStrip button", timeout=10000)
        page.wait_for_selector("#treningDayContent section", timeout=10000)
        assert page.locator("#liveWorkoutModal").count() == 0
        assert page.locator("#evolveBasketballExecutionModal").count() == 0

        # 6a. Sport -> Plan rozwoju opens dedicated dashboard (#panel-sport-rozwoj.active) with empty-state CTA
        page.locator('a[data-tab="basketball"]').click()
        page.wait_for_selector("#panel-sport-informacje.active", timeout=10000)
        page.locator('#planTopTabBar button:has-text("Plan rozwoju")').click()
        page.wait_for_selector("#panel-sport-rozwoj.active", timeout=10000)
        assert not page.locator("#panel-trening-sport.active").is_visible()
        page.wait_for_selector("#sportDevDashboardCreateBtn", timeout=10000)
        assert page.locator("#sportDevDashboardRoot #basketballDevPlanWizard").count() == 0

        # 6b. Empty-state CTA navigates to Plan -> Plan sportowy (#panel-trening-sport.active)
        page.locator("#sportDevDashboardCreateBtn").click()
        page.wait_for_selector("#panel-trening-sport.active", timeout=10000)
        assert page.locator("#basketballDevPlanRoot").count() == 1

        # Generate basketball development plan via wizard in Plan -> Plan sportowy
        page.locator("#bballDevPlanStartWizardBtn").click()
        page.wait_for_selector("#bballDevPlanConfirmGenerateBtn", timeout=10000)
        page.locator("#bballDevPlanConfirmGenerateBtn").click()
        page.wait_for_selector("text=Struktura tygodnia i konkretne drille", timeout=15000)

        # 6c. Return to Sport -> Plan rozwoju and verify populated dashboard (cycle, goal, priorities, upcoming, recommendations)
        page.locator('a[data-tab="basketball"]').click()
        page.wait_for_selector("#panel-sport-informacje.active", timeout=10000)
        page.locator('#planTopTabBar button:has-text("Plan rozwoju")').click()
        page.wait_for_selector("#panel-sport-rozwoj.active", timeout=10000)
        page.wait_for_selector("#panel-sport-rozwoj:has-text('Główny cel cyklu')", timeout=10000)
        assert page.locator("#panel-sport-rozwoj:has-text('Najważniejsze priorytety i uzasadnienie')").is_visible()
        assert page.locator("#panel-sport-rozwoj:has-text('Najbliższe zaplanowane aktywności')").is_visible()
        assert page.locator("#panel-sport-rozwoj:has-text('Najważniejsze wskazówki')").is_visible()
        assert page.locator("#panel-sport-rozwoj #bballEditScheduleBtn").count() == 0

        # 5 & 7. Go to Trening -> see scheduled sport activities, select a day with sport activity, start it
        page.locator('a[data-tab="live-workout"]').click()
        page.wait_for_selector("#tab-live-workout:not(.hidden)", timeout=10000)
        page.wait_for_selector("#treningWeekStrip button", timeout=10000)

        # Find a day button with basketball icon and click it
        sport_day_btn = page.locator('#treningWeekStrip button:has-text("🏀")').first
        sport_day_btn.click()
        page.wait_for_selector('#treningDayContent button:has-text("Rozpocznij sesję sportową")', timeout=10000)
        page.locator('#treningDayContent button:has-text("Rozpocznij sesję sportową")').first.click()

        # Execution modal opens in Trening context and shows Plan rozwoju badge
        page.wait_for_selector("#evolveBasketballExecutionModal", timeout=10000)
        assert page.locator('#evolveBasketballExecutionModal:has-text("Plan rozwoju:")').is_visible()
        assert page.locator("#tab-live-workout").is_visible()

        # Cancel empty session cleanly
        page.locator("#bballCancelBtn").click()
        page.wait_for_selector("#evolveBasketballExecutionModal", state="detached", timeout=10000)
    finally:
        context.close()


def test_plan_sportowy_modal_wizard_ten_priorities_and_error_preservation(browser_e2e_server, pw_browser):
    """Verify Plan -> Plan sportowy modal wizard UX, accessibility, 10 priorities, error handling, and schedule-focused view."""
    token, prof = _register_and_seed(browser_e2e_server)
    context, page = _open_authenticated_page(pw_browser, browser_e2e_server, token, prof)
    try:
        # 1. Open Plan -> Plan sportowy in empty state
        page.locator('a[data-tab="training"]').click()
        page.wait_for_selector("#panel-trening-plan.active", timeout=10000)
        page.locator('#planTopTabBar button:has-text("Plan sportowy")').click()
        page.wait_for_selector("#panel-trening-sport.active", timeout=10000)
        page.wait_for_selector("#bballDevPlanStartWizardBtn", timeout=10000)

        # Open wizard modal from empty state, test 10 priorities + manual override + reset
        page.locator("#bballDevPlanStartWizardBtn").click()
        modal = page.locator("#basketballDevPlanModal")
        modal.wait_for(state="visible", timeout=10000)
        assert modal.get_attribute("role") == "dialog"
        assert modal.get_attribute("aria-modal") == "true"
        assert page.evaluate("() => document.body.style.overflow") == "hidden"
        assert page.locator("[data-bball-priority-card]").count() == 10

        # Empty state remains intact behind modal
        assert page.locator("#basketballDevPlanContent #bballDevPlanStartWizardBtn").count() == 1

        # Close via Escape -> returns to empty state, restores overflow
        page.keyboard.press("Escape")
        modal.wait_for(state="hidden", timeout=10000)
        assert page.evaluate("() => document.body.style.overflow") == ""
        assert page.locator("#basketballDevPlanContent #bballDevPlanStartWizardBtn").is_visible()

        # Re-open, adjust a priority slider, reset it, adjust again, then generate plan
        page.locator("#bballDevPlanBtn, #bballDevPlanStartWizardBtn").first.click()
        modal.wait_for(state="visible", timeout=10000)

        ft_slider = page.locator('input[data-bball-priority-rating="free_throw"]')
        ft_rec = int(ft_slider.get_attribute("data-bball-recommended") or "5")
        new_val = 10 if ft_rec != 10 else 9
        ft_slider.fill(str(new_val))
        ft_slider.dispatch_event("input")
        assert page.locator('[data-bball-manual-badge="free_throw"]').is_visible()
        assert page.locator('[data-bball-reset-btn="free_throw"]').is_visible()

        # Test reset button restores recommended value
        page.locator('[data-bball-reset-btn="free_throw"]').click()
        assert int(ft_slider.input_value()) == ft_rec
        assert page.locator('[data-bball-manual-badge="free_throw"]').is_hidden()

        # Set free_throw to 8 and three_point to 10 and generate plan -> modal closes, schedule view renders
        ft_slider.fill("8")
        ft_slider.dispatch_event("input")
        tp_slider = page.locator('input[data-bball-priority-rating="three_point"]')
        tp_slider.fill("10")
        tp_slider.dispatch_event("input")
        page.locator("#bballDevPlanConfirmGenerateBtn").click()
        modal.wait_for(state="hidden", timeout=15000)
        page.wait_for_selector("text=Struktura tygodnia i konkretne drille", timeout=15000)

        # Verify Plan -> Plan sportowy does NOT render heavy dashboard cards
        assert page.locator("#basketballDevPlanContent:has-text('Wiarygodność i brakujące dane')").count() == 0
        assert page.locator("#basketballDevPlanContent:has-text('Priorytety umiejętności i uzasadnienie')").count() == 0
        assert page.locator("#basketballDevPlanContent:has-text('Etapy progresji')").count() == 0

        # 2. Open wizard on existing active plan: schedule remains visible behind modal, overwrite warning shown
        page.locator("#bballDevPlanWizardBtn").click()
        modal.wait_for(state="visible", timeout=10000)
        assert page.locator("#basketballDevPlanContent:has-text('Struktura tygodnia i konkretne drille')").count() == 1
        assert modal.locator("text=Wygenerowanie nowego planu zarchiwizuje obecny plan").is_visible()

        # Close via close button & Cancel button
        page.locator("#bballDevPlanModalCloseBtn").click()
        modal.wait_for(state="hidden", timeout=10000)
        assert page.locator("#basketballDevPlanContent:has-text('Struktura tygodnia i konkretne drille')").is_visible()

        page.locator("#bballDevPlanWizardBtn").click()
        modal.wait_for(state="visible", timeout=10000)
        page.locator("#bballDevPlanModalCancelBtn").click()
        modal.wait_for(state="hidden", timeout=10000)

        # 3. Error on generate keeps modal open and preserves edited slider values
        page.locator("#bballDevPlanWizardBtn").click()
        modal.wait_for(state="visible", timeout=10000)
        mid_slider = page.locator('input[data-bball-priority-rating="midrange"]')
        mid_slider.fill("8")
        mid_slider.dispatch_event("input")

        def _abort_generate(route):
            route.fulfill(
                status=500,
                content_type="application/json",
                body=json.dumps({"detail": "Symulowany błąd serwera"}),
            )

        page.route("**/app/basketball/development-plan/generate", _abort_generate)
        page.locator("#bballDevPlanConfirmGenerateBtn").click()
        page.wait_for_selector("#basketballDevPlanWizardError:not(.hidden)", timeout=10000)
        assert "Symulowany błąd serwera" in page.locator("#basketballDevPlanWizardError").inner_text()
        assert modal.is_visible()
        assert mid_slider.input_value() == "8"
        page.unroute("**/app/basketball/development-plan/generate")

        # Close cleanly
        page.locator("#bballDevPlanModalCloseBtn").click()
        modal.wait_for(state="hidden", timeout=10000)

        # 4. Drill detail modal opens on click from schedule without leaving Plan -> Plan sportowy
        first_drill_card = page.locator("[data-bball-drill-card]").first
        assert first_drill_card.is_visible()
        first_drill_card.click()
        detail_modal = page.locator("#bballPlanDrillDetailModal")
        detail_modal.wait_for(state="visible", timeout=10000)
        detail_modal.locator("#bballDrillSaveEditBtn").wait_for(state="visible", timeout=10000)
        detail_text = detail_modal.inner_text().upper()
        assert "CEL ĆWICZENIA I UZASADNIENIE DOBORU" in detail_text
        assert "DLACZEGO W PLANIE:" in detail_text
        assert "INSTRUKCJA WYKONANIA KROK PO KROKU" in detail_text
        assert "POMIAR I KRYTERIUM JAKOŚCI" in detail_text

        # 4b. Edit drill parameters inside modal and verify persistence
        detail_modal.locator("#bballDrillEditSets").fill("5 serii")
        detail_modal.locator("#bballDrillEditDuration").fill("12")
        detail_modal.locator("#bballDrillSaveEditBtn").click()
        detail_modal.wait_for(state="visible", timeout=10000)
        assert detail_modal.locator("#bballDrillEditSets").input_value() == "5 serii"

        # 4c. Load compatible alternatives and swap drill (must find & swap, never skip silently)
        orig_drill_name = detail_modal.locator("h3").inner_text().strip()
        detail_modal.locator("#bballLoadAlternativesBtn").click()
        alts_box = detail_modal.locator("#bballDrillAlternativesList")
        alts_box.wait_for(state="visible", timeout=10000)
        swap_btn = alts_box.locator("button:has-text('Zamień')").first
        swap_btn.wait_for(state="visible", timeout=10000)
        assert swap_btn.count() >= 1
        swap_btn.click()
        page.wait_for_function(
            "(orig) => { const h = document.querySelector('#bballPlanDrillDetailModal h3'); return h && h.textContent.trim() !== orig; }",
            arg=orig_drill_name,
            timeout=10000,
        )
        new_drill_name = detail_modal.locator("h3").inner_text().strip()
        assert new_drill_name and new_drill_name != orig_drill_name

        detail_modal.locator("button:has-text('Zamknij')").first.click()
        detail_modal.wait_for(state="hidden", timeout=10000)
        assert page.locator("#basketballDevPlanContent").locator(f"text={new_drill_name}").first.is_visible()

        # 4d. Start swapped drill in Trening directly from the schedule card
        page.locator("#basketballDevPlanContent").locator(f"[data-bball-drill-card]:has-text('{new_drill_name}')").first.locator("button:has-text('Wykonaj w Treningu')").click()
        exec_modal = page.locator("#evolveBasketballExecutionModal")
        exec_modal.wait_for(state="visible", timeout=10000)
        assert new_drill_name in exec_modal.inner_text()
        exec_modal.locator("#bballCancelBtn").click()
        exec_modal.wait_for(state="hidden", timeout=10000)

        # 5. Diagnostic export JSON & TXT buttons are visible and download valid files
        export_json_btn = page.locator("#bballDevPlanExportJsonBtn")
        export_txt_btn = page.locator("#bballDevPlanExportTxtBtn")
        assert export_json_btn.is_visible()
        assert export_txt_btn.is_visible()

        with page.expect_download() as dl_json_info:
            export_json_btn.click()
        dl_json = dl_json_info.value
        assert dl_json.suggested_filename.endswith(".json")
        json_content = json.loads(Path(dl_json.path()).read_text(encoding="utf-8"))
        assert "plan_info" in json_content
        assert "generator_diagnostics" in json_content
        assert len(json_content["priorities"]["all_categories"]) == 10

        with page.expect_download() as dl_txt_info:
            export_txt_btn.click()
        dl_txt = dl_txt_info.value
        assert dl_txt.suggested_filename.endswith(".txt")
        txt_content = Path(dl_txt.path()).read_text(encoding="utf-8")
        assert "EVOLVE — RAPORT DIAGNOSTYCZNY PLANU KOSZYKARSKIEGO" in txt_content
    finally:
        context.close()


def test_basketball_optional_spot_breakdown_and_history_browser(browser_e2e_server, pw_browser):
    token, prof = _register_and_seed(browser_e2e_server)
    context, page = _open_authenticated_page(pw_browser, browser_e2e_server, token, prof)
    try:
        # 1. Free throws drill must NOT expose spot breakdown toggle
        page.evaluate("window.evolveStartBasketballDrill('bball_free_throw_routine')")
        exec_modal = page.locator("#evolveBasketballExecutionModal")
        exec_modal.wait_for(state="visible", timeout=10000)
        assert exec_modal.locator("#bballToggleSpotsBtn").count() == 0
        exec_modal.locator("#bballCancelBtn").click()
        exec_modal.wait_for(state="detached", timeout=10000)

        # 2. Corner 3PT drill exposes 2 spots (NOT 5), allows optional breakdown, auto-syncs total, and renders in history
        page.evaluate("window.evolveStartBasketballDrill('bball_catch_shoot_corner')")
        exec_modal.wait_for(state="visible", timeout=10000)
        toggle_btn = exec_modal.locator("#bballToggleSpotsBtn")
        toggle_btn.wait_for(state="visible", timeout=5000)
        assert "2" in toggle_btn.inner_text()
        toggle_btn.click()

        spots_section = exec_modal.locator("#bballSpotsSection")
        spots_section.wait_for(state="visible", timeout=5000)
        assert spots_section.locator("[data-bball-spot-row]").count() == 2

        spots_section.locator("[data-bball-spot-made='left_corner']").fill("3")
        spots_section.locator("[data-bball-spot-attempts='left_corner']").fill("5")
        spots_section.locator("[data-bball-spot-made='right_corner']").fill("4")
        spots_section.locator("[data-bball-spot-attempts='right_corner']").fill("5")

        assert exec_modal.locator("[data-bball-field='made']").input_value() == "7"
        assert exec_modal.locator("[data-bball-field='attempts']").input_value() == "10"

        exec_modal.locator("#bballSaveResultBtn").click()
        exec_modal.locator("text=Lewy narożnik: 3/5").wait_for(state="visible", timeout=10000)
        assert "Prawy narożnik: 4/5" in exec_modal.inner_text()

        exec_modal.locator("#bballCompleteBtn").click()
        exec_modal.locator("text=Sesja koszykarska zakończona").wait_for(state="visible", timeout=10000)
        exec_modal.locator("#bballCloseBtn").click()
        exec_modal.wait_for(state="detached", timeout=10000)

        # 3. Verify Sport Logs shows spot count and detail modal shows breakdown
        page.locator('a[data-tab="basketball"]').click()
        page.evaluate("() => { if (typeof switchPlanTab === 'function') switchPlanTab('sport', 'logi'); if (typeof syncSportHistory === 'function') syncSportHistory(true); }")
        page.locator("#sportLogsContainer").locator("text=2 poz.").first.wait_for(state="visible", timeout=10000)
        page.locator("#sportLogsContainer [data-log-id]").first.click()
        detail_modal = page.locator("#sportLogDetailModal")
        detail_modal.wait_for(state="visible", timeout=10000)
        detail_text = detail_modal.inner_text()
        assert "ROZBICIE NA POZYCJE" in detail_text.upper()
        assert "Lewy narożnik" in detail_text
        assert "3/5" in detail_text
        assert "Prawy narożnik" in detail_text
        assert "4/5" in detail_text
    finally:
        context.close()
