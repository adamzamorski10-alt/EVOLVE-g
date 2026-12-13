import sqlite3, os, json

db_name = 'fitai.db'
conn = sqlite3.connect(db_name)
conn.row_factory = sqlite3.Row
cur = conn.cursor()

print('=== USERS ===')
cur.execute("SELECT id, user_key, nickname, name, age, weight, height, gender, goal, frequency, equipment, strength_training_experience, dumbbell_max_kg_per_dumbbell, dumbbell_increment_kg, available_equipment_json, training_availability_json, training_focus_json, improvement_areas_json, sport_focus, sport_training_days_json, training_locations_json, weekly_plan_json, updated_at FROM users")
users = cur.fetchall()
print('Number of users:', len(users))
for u in users:
    print()
    print('--- user id={} nickname={} name={} ---'.format(u['id'], u['nickname'], u['name']))
    print('  age={} weight={} height={} gender={}'.format(u['age'], u['weight'], u['height'], u['gender']))
    print('  goal={} frequency={}'.format(u['goal'], u['frequency']))
    print('  equipment={} strength_training_experience={}'.format(u['equipment'], u['strength_training_experience']))
    print('  dumbbell_max_kg_per_dumbbell={} dumbbell_increment_kg={}'.format(u['dumbbell_max_kg_per_dumbbell'], u['dumbbell_increment_kg']))
    print('  available_equipment_json={}'.format(u['available_equipment_json']))
    print('  training_availability_json={}'.format(u['training_availability_json']))
    print('  training_focus_json={}'.format(u['training_focus_json']))
    print('  improvement_areas_json={}'.format(u['improvement_areas_json']))
    print('  sport_focus={} sport_training_days_json={}'.format(u['sport_focus'], u['sport_training_days_json']))
    print('  training_locations_json={}'.format(u['training_locations_json']))
    print('  updated_at={}'.format(u['updated_at']))
    wpj = u['weekly_plan_json']
    if wpj:
        try:
            plan = json.loads(wpj)
            print('  weekly_plan_json: PRESENT, keys={}'.format(list(plan.keys())))
            print('    _planner:', plan.get('_planner', {}))
            print('    _evolve_core:', plan.get('_evolve_core', {}))
            days = plan.get('days', [])
            print('    days count: {}'.format(len(days)))
            for d in days:
                if d.get('day_type') == 'rest':
                    continue
                exs = d.get('workout', {}).get('exercises', [])
                if exs:
                    print('    {} ({}):'.format(d.get('day'), d.get('workout', {}).get('focus')))
                    for e in exs:
                        w = e.get('weight_kg')
                        print('      {}: {}x{} weight_kg={}'.format(e.get('name'), e.get('sets'), e.get('reps'), w))
        except json.JSONDecodeError as e:
            print('  weekly_plan_json: INVALID JSON: {}'.format(e))
    else:
        print('  weekly_plan_json: NULL/empty')

print()
print('=== EXERCISE PROGRESSIONS ===')
cur.execute("SELECT id, user_id, exercise_key, exercise_name, working_weight_kg, current_reps, target_reps_min, target_reps_max, target_rir, calibrated, last_session_date, created_at, updated_at FROM exercise_progressions")
rows = cur.fetchall()
print('Number of progression records:', len(rows))
for r in rows:
    print('  user_id={} key={} name={} working_weight_kg={} current_reps={} target_reps={}-{} target_rir={} calibrated={} last_session={} updated_at={}'.format(
        r['user_id'], r['exercise_key'], r['exercise_name'], r['working_weight_kg'], r['current_reps'],
        r['target_reps_min'], r['target_reps_max'], r['target_rir'], r['calibrated'], r['last_session_date'], r['updated_at']))

conn.close()
