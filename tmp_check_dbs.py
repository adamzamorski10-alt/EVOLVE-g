import sqlite3, os, json

for db_name in ['ci_test.db', 'fitai.db']:
    if os.path.exists(db_name):
        print('=== {} ==='.format(db_name))
        conn = sqlite3.connect(db_name)
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [r[0] for r in cur.fetchall()]
        print('Tables:', tables)
        conn.close()
    else:
        print('{}: NOT FOUND'.format(db_name))
