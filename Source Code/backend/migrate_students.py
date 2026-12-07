"""
One-time local migration for Students (Academic Administration).

Adds users.student_number / users.study_year and widens the users.role CHECK
constraint to allow 'student' (SQLite cannot ALTER a CHECK, so the stored table
SQL is rewritten and verified with PRAGMA integrity_check).

Run from backend/ with the server stopped:  python3 migrate_students.py
"""
import sqlite3
from db_path import sqlite_db_path

conn = sqlite3.connect(sqlite_db_path())
cur = conn.cursor()
cols = {r[1] for r in cur.execute("PRAGMA table_info(users)")}
if "student_number" not in cols:
    cur.execute("ALTER TABLE users ADD COLUMN student_number VARCHAR(40)")
    print("Added users.student_number")
if "study_year" not in cols:
    cur.execute("ALTER TABLE users ADD COLUMN study_year INTEGER")
    print("Added users.study_year")
if "student_group" not in cols:
    cur.execute("ALTER TABLE users ADD COLUMN student_group VARCHAR(20)")
    print("Added users.student_group")
cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_student_number ON users(student_number)")

tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
if "course_slots" in tables:
    slot_cols = {r[1] for r in cur.execute("PRAGMA table_info(course_slots)")}
    if "import_id" not in slot_cols:
        cur.execute("ALTER TABLE course_slots ADD COLUMN import_id INTEGER")
        print("Added course_slots.import_id")

sql = cur.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()[0]
old = "role IN ('admin','instructor','doctor')"
if old in sql:
    new = sql.replace(old, "role IN ('admin','instructor','doctor','student')")
    ver = cur.execute("PRAGMA schema_version").fetchone()[0]
    cur.execute("PRAGMA writable_schema=ON")
    cur.execute("UPDATE sqlite_master SET sql=? WHERE type='table' AND name='users'", (new,))
    cur.execute(f"PRAGMA schema_version={ver + 1}")
    cur.execute("PRAGMA writable_schema=OFF")
    print("Widened ck_user_role to allow 'student'")
else:
    print("ck_user_role already allows student (or has a different form); skipping")
conn.commit()
ok = conn.execute("PRAGMA integrity_check").fetchone()[0]
conn.close()
print("integrity_check:", ok)
