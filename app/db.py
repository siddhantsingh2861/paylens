import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def db_path() -> str:
    chosen = os.environ.get("PAYFAIR_DB") or os.environ.get("PAYLENS_DB")
    if chosen:
        return chosen
    old = ROOT / "paylens.db"
    return str(old if old.exists() and not (ROOT / "payfair.db").exists() else ROOT / "payfair.db")


EMPLOYEE_FIELDS = {
    "emp_id": ("text", True), "name": ("text", True), "country": ("text", True),
    "state": ("text", False), "location": ("text", True), "bu": ("text", True),
    "function": ("text", True), "designation": ("text", True), "position": ("text", True),
    "grade": ("text", True), "gender": ("text", True), "nationality": ("text", False),
    "birth_date": ("date", True), "hire_date": ("date", True), "skill_level": ("text", False),
    "weekly_hours": ("number", True), "currency": ("text", True),
    "base": ("number", True), "da": ("number", False), "allowances": ("number", False),
    "variable": ("number", False), "rating": ("number", False),
}

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS employees (
  {', '.join(f'"{k}" ' + ('REAL' if t == 'number' else 'TEXT') for k, (t, _) in EMPLOYEE_FIELDS.items())},
  PRIMARY KEY (emp_id)
);
CREATE TABLE IF NOT EXISTS pay_ranges (
  country TEXT, bu TEXT, grade TEXT, currency TEXT, min REAL, mid REAL, max REAL,
  PRIMARY KEY (country, bu, grade)
);
CREATE TABLE IF NOT EXISTS fx (currency TEXT PRIMARY KEY, inr_per_unit REAL);
CREATE TABLE IF NOT EXISTS users (
  username TEXT PRIMARY KEY, password_hash TEXT, role TEXT, country TEXT, bu TEXT, "function" TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS comp_history (
  emp_id TEXT, effective_date TEXT, event TEXT, grade_from TEXT, grade_to TEXT,
  fixed_before REAL, fixed_after REAL, pct REAL, note TEXT
);
CREATE INDEX IF NOT EXISTS comp_history_emp ON comp_history (emp_id, effective_date);
CREATE TABLE IF NOT EXISTS role_profiles (
  role TEXT PRIMARY KEY, "function" TEXT, jd TEXT DEFAULT '', overview TEXT DEFAULT '', scores TEXT DEFAULT '{{}}',
  evaluated_by TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS cycles (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, status TEXT, effective_date TEXT, eligibility_cutoff TEXT,
  matrix TEXT, country_budgets TEXT, created_by TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  kind TEXT DEFAULT 'salary_review', stages TEXT DEFAULT '{{}}', settings TEXT DEFAULT '{{}}'
);
CREATE TABLE IF NOT EXISTS pools (
  cycle_id INTEGER, country TEXT, "function" TEXT, currency TEXT, budget_pct REAL, amount REAL,
  owner TEXT, status TEXT, note TEXT, PRIMARY KEY (cycle_id, country, "function")
);
CREATE TABLE IF NOT EXISTS proposals (
  cycle_id INTEGER, emp_id TEXT, merit_pct REAL DEFAULT 0, promotion INTEGER DEFAULT 0, promotion_pct REAL DEFAULT 0,
  correction_pct REAL DEFAULT 0, comment TEXT DEFAULT '', updated_by TEXT, updated_at TEXT, award_pct REAL DEFAULT 0,
  PRIMARY KEY (cycle_id, emp_id)
);
CREATE TABLE IF NOT EXISTS awards (
  cycle_id INTEGER, emp_id TEXT, kind TEXT, effective_date TEXT, currency TEXT, target REAL, pct REAL, amount REAL,
  vesting TEXT DEFAULT '[]', PRIMARY KEY (cycle_id, emp_id)
);
CREATE INDEX IF NOT EXISTS awards_emp ON awards (emp_id);
CREATE TABLE IF NOT EXISTS requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT, emp_id TEXT, type TEXT, new_grade TEXT, pct REAL, effective_date TEXT,
  reason TEXT, status TEXT DEFAULT 'pending', requested_by TEXT, requested_at TEXT DEFAULT CURRENT_TIMESTAMP,
  decided_by TEXT, decided_at TEXT, decision_note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, username TEXT, expires REAL);
CREATE TABLE IF NOT EXISTS audit (at TEXT DEFAULT CURRENT_TIMESTAMP, username TEXT, action TEXT, detail TEXT);
"""


@contextmanager
def connect():
    con = sqlite3.connect(db_path())
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init():
    with connect() as con:
        con.executescript(SCHEMA)
        if "function" not in {r["name"] for r in con.execute("PRAGMA table_info(users)")}:
            con.execute('ALTER TABLE users ADD COLUMN "function" TEXT DEFAULT \'\'')
        cycle_cols = {r["name"] for r in con.execute("PRAGMA table_info(cycles)")}
        for col, default in (("kind", "'salary_review'"), ("stages", "'{}'"), ("settings", "'{}'")):
            if col not in cycle_cols:
                con.execute(f"ALTER TABLE cycles ADD COLUMN {col} TEXT DEFAULT {default}")
        if "award_pct" not in {r["name"] for r in con.execute("PRAGMA table_info(proposals)")}:
            con.execute("ALTER TABLE proposals ADD COLUMN award_pct REAL DEFAULT 0")


def audit(con, username, action, detail=""):
    con.execute("INSERT INTO audit (username, action, detail) VALUES (?,?,?)", (username, action, detail))


HISTORY_FIELDS = ["emp_id", "effective_date", "event", "grade_from", "grade_to", "fixed_before", "fixed_after", "pct", "note"]


def insert_history(con, rows):
    con.executemany(f"INSERT INTO comp_history VALUES ({','.join('?' * len(HISTORY_FIELDS))})",
                    [[r.get(c) for c in HISTORY_FIELDS] for r in rows])


def insert_employees(con, rows):
    cols = list(EMPLOYEE_FIELDS)
    sql = (f"INSERT OR REPLACE INTO employees ({','.join(chr(34)+c+chr(34) for c in cols)}) "
           f"VALUES ({','.join('?' * len(cols))})")
    con.executemany(sql, [[r.get(c) for c in cols] for r in rows])
