from __future__ import annotations

import json
import subprocess
import uuid
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.fitness.sport_scoring import calculate_sport_ratings
from main import app

client = TestClient(app)


def _headers(prefix: str = "assess") -> dict[str, str]:
    suffix = uuid.uuid4().hex[:8]
    response = client.post(
        "/auth/register",
        json={
            "email": f"{prefix}-{suffix}@example.com",
            "password": "SecurePassword123",
            "nickname": f"{prefix}_{suffix}",
            "name": "Assessment Tester",
            "age": 16,
            "height": 182.0,
            "weight": 72.0,
            "target_weight": 74.0,
            "gender": "mężczyzna",
            "goal": "performance",
            "frequency": "3-4 razy w tygodniu",
            "diet": "Balanced",
        },
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_assessment_persistence_repeated_runs_and_overall_top_level():
    headers = _headers("repeat")
    first_run = [
        {"date": date.today().isoformat(), "source": "test", "test_run_id": "run1", "category": "shot", "zone": "paint", "made": 18, "attempts": 20, "drill_name": "Rzuty spod kosza", "client_id": "run1:close"},
        {"date": date.today().isoformat(), "source": "test", "test_run_id": "run1", "category": "free", "zone": "ft", "made": 12, "attempts": 20, "drill_name": "Rzuty osobiste", "client_id": "run1:free"},
        {"date": date.today().isoformat(), "source": "test", "test_run_id": "run1", "category": "mid", "zone": "mid", "made": 8, "attempts": 20, "drill_name": "Mid range", "client_id": "run1:mid"},
        {"date": date.today().isoformat(), "source": "test", "test_run_id": "run1", "category": "layup", "zone": "paint", "made": 14, "attempts": 20, "drill_name": "Layup pod presją", "client_id": "run1:layup"},
    ]
    res1 = client.post("/app/sport/attempts", headers=headers, json={"attempts": first_run})
    assert res1.status_code == 200

    ratings1 = client.get("/app/sport/ratings", headers=headers)
    assert ratings1.status_code == 200
    body1 = ratings1.json()
    assert body1["overall"] is not None
    assert "overall" not in body1["ratings"]
    # Close-range shots ("shot") must NOT be merged into "layup"
    assert body1["details"]["layup"]["attempts"] == 20

    # Second assessment with better free-throw and midrange accuracy updates ratings
    second_run = [
        {"date": date.today().isoformat(), "source": "test", "test_run_id": "run2", "category": "free", "zone": "ft", "made": 19, "attempts": 20, "drill_name": "Rzuty osobiste", "client_id": "run2:free"},
        {"date": date.today().isoformat(), "source": "test", "test_run_id": "run2", "category": "mid", "zone": "mid", "made": 14, "attempts": 20, "drill_name": "Mid range", "client_id": "run2:mid"},
    ]
    res2 = client.post("/app/sport/attempts", headers=headers, json={"attempts": second_run})
    assert res2.status_code == 200
    body2 = client.get("/app/sport/ratings", headers=headers).json()
    assert body2["details"]["free"]["attempts"] == 40
    assert body2["ratings"]["free"] > body1["ratings"]["free"]
    assert body2["overall"] > body1["overall"]


def test_uncalibrated_speed_and_jump_never_produce_95_and_preserve_raw_rows():
    headers = _headers("uncal")
    payload = [
        {"date": date.today().isoformat(), "source": "test", "test_run_id": "run_u", "category": "speed", "value": 8.5, "unit": "seconds", "drill_name": "Sprint całe boisko", "client_id": "u:speed"},
        {"date": date.today().isoformat(), "source": "test", "test_run_id": "run_u", "category": "jump", "value": 75.0, "unit": "cm", "drill_name": "Wyskok z miejsca (historyczny)", "client_id": "u:jump"},
    ]
    res = client.post("/app/sport/attempts", headers=headers, json={"attempts": payload})
    assert res.status_code == 200

    ratings = client.get("/app/sport/ratings", headers=headers).json()
    assert ratings["ratings"]["speed"] is None
    assert ratings["ratings"]["jump"] is None
    assert "kalibracji" in ratings["details"]["speed"]["reason"]
    assert "kalibracji" in ratings["details"]["jump"]["reason"]
    assert ratings["details"]["speed"]["measurements"] == 1
    assert ratings["details"]["jump"]["measurements"] == 1
    assert ratings["overall"] is None

    # Raw measurements are preserved in /app/sport/attempts
    attempts = client.get("/app/sport/attempts", headers=headers).json()["attempts"]
    assert len(attempts) == 2
    assert {a["category"]: (a["value"], a["unit"]) for a in attempts} == {
        "speed": (8.5, "seconds"),
        "jump": (75.0, "cm"),
    }


def test_insufficient_data_and_partial_overall_calculation():
    today = date.today()
    rows = [
        SimpleNamespace(attempt_date=today, category="free", made=15, attempts=20, errors=0, value=None),
        SimpleNamespace(attempt_date=today, category="mid", made=10, attempts=20, errors=0, value=None),
        # Only 10 attempts for three -> insufficient (< 20)
        SimpleNamespace(attempt_date=today, category="three", made=5, attempts=10, errors=0, value=None),
        # Single speed & jump measurements -> uncalibrated
        SimpleNamespace(attempt_date=today, category="speed", made=None, attempts=None, errors=None, value=9.0),
        SimpleNamespace(attempt_date=today, category="jump", made=None, attempts=None, errors=None, value=70.0),
    ]
    # Only 2 measured categories (free, mid) -> overall must be None
    result_two = calculate_sport_ratings(rows, today=today)
    assert result_two["overall"] is None
    assert result_two["overall_reason"] == "brakuje: minimum 3 zmierzone umiejętności"
    assert result_two["ratings"]["three"] is None
    assert result_two["ratings"]["speed"] is None
    assert result_two["ratings"]["jump"] is None

    # Add 3rd sufficient category (handle, 30 attempts) -> overall averages only calibrated sufficient categories
    rows.append(SimpleNamespace(attempt_date=today, category="handle", made=None, attempts=30, errors=3, value=None))
    result_three = calculate_sport_ratings(rows, today=today)
    assert result_three["overall"] is not None
    expected = round((result_three["ratings"]["free"] + result_three["ratings"]["mid"] + result_three["ratings"]["handle"]) / 3, 1)
    assert result_three["overall"] == expected


def test_frontend_assessment_and_rating_sync_behavior():
    html = Path("index.html").read_text(encoding="utf-8")
    # Ensure undeclared ratings.vertical assignment is gone
    assert "ratings.vertical" not in html
    # Ensure dashboard reads top-level athlete.overall (with fallback)
    assert "athlete.overall != null ? athlete.overall : ratings.overall" in html
    # Ensure close-range shots are mapped to 'shot', not merged into 'layup'
    assert "['close', 'assessCloseMade', 20, 'shot', 'Rzuty spod kosza']" in html

    # Execute key frontend functions in Node.js to verify runtime behavior
    js_test = r"""
const fs = require('fs');
const vm = require('vm');
const html = fs.readFileSync('index.html', 'utf8').replace(/\r\n/g, '\n');

function extractSlice(startMarker, endMarker) {
  const s = html.indexOf(startMarker);
  const e = html.indexOf(endMarker, s);
  if (s === -1 || e === -1) throw new Error('Missing marker: ' + startMarker);
  return html.slice(s, e);
}

const elements = {};
function makeEl(id, val = '') {
  return {
    id,
    value: val,
    textContent: '',
    innerHTML: '',
    disabled: false,
    style: {},
    classList: { add() {}, remove() {} },
    remove() { delete elements[id]; },
    addEventListener() {},
  };
}
['sportOverviewOverall', 'sportOverviewOverallHint', 'sportOverviewStrengths', 'sportOverviewImprovements',
 'sportOverviewName', 'sportOverviewAvatar', 'sportOverviewPosition', 'sportOverviewHand', 'sportOverviewJump',
 'sportOverviewIdentity', 'sportOverviewStatus', 'sportOverviewShots', 'sportOverviewAccuracy', 'sportOverviewActivity',
 'sportOverviewNextTitle', 'sportOverviewNextText', 'sportOverviewNextAction', 'sportOverviewRecentActivity',
 'sportAthleteTitle', 'sportAthleteStatus', 'sportAthleteRatingGrid', 'sportAthleteDetails',
 'sportAssessmentFeedback', 'sportAssessmentSubmitBtn', 'sportAthleteAssessmentModal',
 'assessCloseMade', 'assessFreeMade', 'assessMidMade', 'assessDriveMade', 'assessLayupMade',
 'assessFullCourtSprint', 'assessInOutErrors', 'assessCrossErrors', 'assessVertical'
].forEach(id => { elements[id] = makeEl(id); });

elements.assessCloseMade.value = '16';
elements.assessFreeMade.value = '15';
elements.assessMidMade.value = '10';
elements.assessDriveMade.value = '14';
elements.assessLayupMade.value = '13';
elements.assessFullCourtSprint.value = '9.0';
elements.assessInOutErrors.value = '3';
elements.assessCrossErrors.value = '4';
elements.assessVertical.value = '68';

const storage = { fitai_token: 'tok_123', fitai_sport_v1: '{}' };
const fetchCalls = [];
let ratingFetchCount = 0;

const sandbox = {
  console,
  Math,
  Date,
  JSON,
  Number,
  String,
  Array,
  Object,
  Promise,
  setTimeout,
  window: {},
  localStorage: {
    getItem: k => storage[k] ?? null,
    setItem: (k, v) => { storage[k] = String(v); },
  },
  document: {
    getElementById: id => elements[id] || null,
    createElement: () => makeEl('modal'),
    body: { appendChild() {} },
  },
  getCurrentProfile: () => ({ age: 16, height: 182, weight: 72, full_name: 'Jan Test' }),
  showToast: () => {},
  syncAthleteProfile: () => {},
  syncSportHistory: () => {},
  openQuickShotModal: () => {},
  openSportGoalEditor: () => {},
  fetch: async (url, opts) => {
    fetchCalls.push({ url, method: (opts && opts.method) || 'GET', body: opts && opts.body ? JSON.parse(opts.body) : null });
    if (url.includes('/app/sport/attempts')) {
      return { ok: true, status: 200, json: async () => ({ status: 'ok', attempts: [] }) };
    }
    if (url.includes('/app/sport/ratings')) {
      ratingFetchCount++;
      return {
        ok: true,
        status: 200,
        json: async () => ({
          overall: 68.4,
          overall_reason: null,
          confidence: 'średnia',
          ratings: { free: 70.0, layup: 65.0, mid: 60.0, handle: 78.6, speed: null, jump: null },
          details: {
            speed: { rating: null, reason: 'brak kalibracji (surowy pomiar zachowany)' },
            jump: { rating: null, reason: 'brak kalibracji (surowy pomiar zachowany)' },
          },
          calibration: { speed: false, jump: false },
        }),
      };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  },
};
sandbox.window = sandbox;

vm.createContext(sandbox);
const scriptPart1 = extractSlice('    function loadSt() {', '    window.openSportGoalEditor = function () {');
const scriptPart2 = extractSlice('    var ATHLETE_SKILLS = [', '  // PERFORMANCE NUTRITION HELPERS').replace(/\n\s*\}\)\(\);\s*\/\/ ═+[\s\S]*$/, '');
vm.runInContext(scriptPart1 + '\n' + scriptPart2, sandbox);

(async () => {
  // Initial load syncs ratings once
  await sandbox.syncSportRatings();
  if (ratingFetchCount !== 1) throw new Error('Expected 1 initial ratings fetch, got ' + ratingFetchCount);

  // Saving assessment must await POST, map close->shot, not throw ReferenceError on vertical, and force-refresh ratings
  await sandbox.saveSportAthleteAssessment();
  const postCall = fetchCalls.find(c => c.url.includes('/app/sport/attempts') && c.method === 'POST');
  if (!postCall) throw new Error('Expected POST /app/sport/attempts');
  const byClient = Object.fromEntries(postCall.body.attempts.map(a => [a.client_id.split(':').pop(), a]));
  if (byClient.close.category !== 'shot') throw new Error('close must map to shot, got ' + byClient.close.category);
  if (byClient.drive.category !== 'layup') throw new Error('drive must map to layup');
  if (byClient.layup.category !== 'layup') throw new Error('layup must map to layup');
  if (byClient.speed.unit !== 'seconds') throw new Error('speed unit must be seconds');
  if (byClient.jump.unit !== 'cm') throw new Error('jump unit must be cm');
  if (ratingFetchCount !== 2) throw new Error('Expected forced ratings refresh after assessment, got ' + ratingFetchCount);
  if (elements.sportOverviewOverall.textContent !== '68') throw new Error('Expected overall 68 on dashboard, got ' + elements.sportOverviewOverall.textContent);

  // Reload / subsequent sync works cleanly
  await sandbox.syncSportRatings(true);
  if (ratingFetchCount !== 3) throw new Error('Expected forced reload sync, got ' + ratingFetchCount);

  // API error during save must NOT mark assessmentComplete or close modal
  storage.fitai_sport_v1 = JSON.stringify({ athlete: { assessmentComplete: false } });
  const origFetch = sandbox.fetch;
  sandbox.fetch = async (url, opts) => {
    if (url.includes('/app/sport/attempts')) {
      return { ok: false, status: 500, json: async () => ({ detail: 'DB error' }) };
    }
    return origFetch(url, opts);
  };
  await sandbox.saveSportAthleteAssessment();
  const afterFail = JSON.parse(storage.fitai_sport_v1).athlete;
  if (afterFail.assessmentComplete) throw new Error('assessmentComplete must remain false on API error');
  if (!elements.sportAssessmentFeedback.textContent.includes('DB error')) {
    throw new Error('Expected server error in feedback, got ' + elements.sportAssessmentFeedback.textContent);
  }
  console.log('JS_OK');
})().catch(err => {
  console.error(err);
  process.exit(1);
});
"""
    proc = subprocess.run(["node", "-e", js_test], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node test failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    assert "JS_OK" in proc.stdout
