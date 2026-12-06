"""
VisionMapp database (SQLite).

SQLite keeps all data in ONE file: data/visionmap.db
It comes with Python, so nothing extra needs to be installed.

Privacy rule built into the tables:
  - completions = WHO submitted a survey (no answers)
  - responses   = WHAT was answered (no student, only the date)
  There is no column that links a response to a student.
"""
import os
import sqlite3

DB_PATH = os.path.join("data", "visionmap.db")
DEFAULT_CLASSES = ["1A", "1B", "2A", "2B", "3A", "3B", "4A", "4B"]
ACADEMIC_YEAR = "2026/2027"
# school subjects (Yahya Kemal College / North Macedonia curriculum). The Admin can use any of them.
DEFAULT_SUBJECTS = ["Mathematics", "Physics", "Chemistry", "Biology", "English", "Turkish", "German",
                    "Macedonian", "Albanian", "History", "Geography", "IT", "Programming", "Art", "Music",
                    "Physical Education"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS classes (
    id               INTEGER PRIMARY KEY,
    name             TEXT NOT NULL UNIQUE,   -- e.g. "1A"
    section          TEXT,                   -- e.g. "A"
    academic_year    TEXT,                   -- e.g. "2026-2027"
    class_teacher_id INTEGER REFERENCES teachers(id) ON DELETE SET NULL,
    status           TEXT DEFAULT 'active'
);

CREATE TABLE IF NOT EXISTS subjects (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS teachers (
    id              INTEGER PRIMARY KEY,
    first_name      TEXT NOT NULL,
    last_name       TEXT NOT NULL,
    email           TEXT,
    subject_id      INTEGER REFERENCES subjects(id),
    username        TEXT UNIQUE,
    password_hash   TEXT,
    active          INTEGER NOT NULL DEFAULT 1,
    session_version INTEGER NOT NULL DEFAULT 1,   -- +1 when password changes: old logins end
    created_at      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS students (
    id              INTEGER PRIMARY KEY,
    first_name      TEXT NOT NULL,
    last_name       TEXT NOT NULL,
    class_id        INTEGER REFERENCES classes(id),
    gender          TEXT,                     -- Female, Male, Other (optional)
    email           TEXT,
    username        TEXT UNIQUE,
    password_hash   TEXT,
    active          INTEGER NOT NULL DEFAULT 1,
    session_version INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- which teacher teaches which subject in which class
CREATE TABLE IF NOT EXISTS teacher_classes (
    teacher_id INTEGER NOT NULL REFERENCES teachers(id) ON DELETE CASCADE,
    class_id   INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id),
    PRIMARY KEY (teacher_id, class_id, subject_id)
);

CREATE TABLE IF NOT EXISTS surveys (
    id         TEXT PRIMARY KEY,
    title      TEXT NOT NULL,
    subject_id INTEGER REFERENCES subjects(id),
    teacher_id INTEGER REFERENCES teachers(id) ON DELETE SET NULL,
    topic      TEXT,
    questions  TEXT,                      -- question keys, e.g. "understood,clarity"
    status     TEXT NOT NULL DEFAULT 'draft'
               CHECK (status IN ('draft', 'published', 'closed', 'archived')),
    deadline   TEXT,                      -- "YYYY-MM-DD HH:MM"
    created_at TEXT NOT NULL,
    closed_at  TEXT
);

CREATE TABLE IF NOT EXISTS survey_classes (
    survey_id TEXT    NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
    class_id  INTEGER NOT NULL REFERENCES classes(id),
    PRIMARY KEY (survey_id, class_id)
);

-- WHO submitted (no answers). One student can submit one survey only once.
CREATE TABLE IF NOT EXISTS completions (
    id           INTEGER PRIMARY KEY,
    survey_id    TEXT    REFERENCES surveys(id) ON DELETE CASCADE,
    student_id   INTEGER REFERENCES students(id) ON DELETE SET NULL,
    class_id     INTEGER REFERENCES classes(id),
    subject_id   INTEGER REFERENCES subjects(id),
    submitted_at TEXT NOT NULL,
    UNIQUE (survey_id, student_id)
);

-- WHAT was answered (no student column on purpose). answers = JSON text.
CREATE TABLE IF NOT EXISTS responses (
    id          INTEGER PRIMARY KEY,
    survey_id   TEXT    REFERENCES surveys(id) ON DELETE CASCADE,
    class_id    INTEGER REFERENCES classes(id),
    subject_id  INTEGER REFERENCES subjects(id),
    teacher_id  INTEGER REFERENCES teachers(id) ON DELETE SET NULL,
    answered_on TEXT NOT NULL,            -- date only, no time
    code_hash   TEXT UNIQUE,              -- hashed private answer code
    answers     TEXT NOT NULL
);

-- students who ticked "I would like extra help" (name yes, answers no)
CREATE TABLE IF NOT EXISTS help_requests (
    id         INTEGER PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    class_id   INTEGER REFERENCES classes(id),
    subject_id INTEGER REFERENCES subjects(id),
    survey_id  TEXT REFERENCES surveys(id) ON DELETE SET NULL,
    created_on TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'handled'))
);

CREATE TABLE IF NOT EXISTS action_plans (
    id         INTEGER PRIMARY KEY,
    teacher_id INTEGER REFERENCES teachers(id) ON DELETE SET NULL,
    survey_id  TEXT    REFERENCES surveys(id) ON DELETE CASCADE,
    class_id   INTEGER REFERENCES classes(id),
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS ai_insights (
    id         INTEGER PRIMARY KEY,
    survey_id  TEXT    REFERENCES surveys(id) ON DELETE CASCADE,
    class_id   INTEGER REFERENCES classes(id),
    model      TEXT,
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- important Host actions (delete, close, reopen, reset passwords ...)
CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY,
    actor       TEXT NOT NULL,
    action      TEXT NOT NULL,
    target_type TEXT,
    target_id   TEXT,
    details     TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- parents: accounts are created only by the Admin (a parent cannot sign up)
CREATE TABLE IF NOT EXISTS parents (
    id              INTEGER PRIMARY KEY,
    first_name      TEXT NOT NULL,
    last_name       TEXT NOT NULL,
    relation        TEXT,                     -- Father, Mother, Grandmother, Other ...
    email           TEXT,
    username        TEXT UNIQUE,
    password_hash   TEXT,
    active          INTEGER NOT NULL DEFAULT 1,
    session_version INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- which parent may see which child (only links made by the Admin).
-- Deleting a parent or a child removes the link, never the child's data.
CREATE TABLE IF NOT EXISTS parent_children (
    parent_id  INTEGER NOT NULL REFERENCES parents(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    PRIMARY KEY (parent_id, student_id)
);

-- "Forgot your password?" requests. Only the Admin can make a new password.
CREATE TABLE IF NOT EXISTS password_requests (
    id         INTEGER PRIMARY KEY,
    role       TEXT NOT NULL CHECK (role IN ('student', 'teacher', 'parent')),
    username   TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    status     TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'handled', 'dismissed'))
);

-- messages from the Admin to a student, teacher or parent (shown in their Notifications)
CREATE TABLE IF NOT EXISTS custom_questions (
    key        TEXT PRIMARY KEY,
    text       TEXT NOT NULL,
    type       TEXT NOT NULL CHECK (type IN ('choice', 'text', 'scale', 'yesno')),
    options    TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY,
    to_role    TEXT NOT NULL CHECK (to_role IN ('student', 'teacher', 'parent')),
    to_id      INTEGER NOT NULL,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    is_read    INTEGER NOT NULL DEFAULT 0
);

-- limited record of deleted accounts (name can be removed -> "Deleted Student")
CREATE TABLE IF NOT EXISTS deletion_history (
    id           INTEGER PRIMARY KEY,
    display_name TEXT,
    role         TEXT NOT NULL CHECK (role IN ('student', 'teacher', 'survey', 'parent')),
    deleted_by   TEXT NOT NULL,
    deleted_at   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
"""


def get_conn(path=DB_PATH):
    """Opens the database. Use it like:  with get_conn() as conn: ..."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row            # rows can be read like row["name"]
    conn.execute("PRAGMA foreign_keys = ON")  # makes ON DELETE rules work
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db(path=DB_PATH):
    """Creates all tables if they do not exist yet. Safe to run many times."""
    conn = get_conn(path)
    with conn:
        conn.executescript(SCHEMA)
        # newer columns: added to older databases without touching their data
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(students)")]
        for col in ("gender", "email"):
            if col not in cols:
                conn.execute(f"ALTER TABLE students ADD COLUMN {col} TEXT")
        # classes: section, academic year, class teacher, status (added 6 Dec) + the 8 school classes
        have = [r["name"] for r in conn.execute("PRAGMA table_info(classes)")]
        for col, kind in (("section", "TEXT"), ("academic_year", "TEXT"),
                          ("class_teacher_id", "INTEGER REFERENCES teachers(id) ON DELETE SET NULL"),
                          ("status", "TEXT DEFAULT 'active'")):
            if col not in have:
                conn.execute(f"ALTER TABLE classes ADD COLUMN {col} {kind}")
        if not conn.execute("SELECT 1 FROM subjects WHERE name = 'Mathematics'").fetchone():
            conn.execute("UPDATE subjects SET name = 'Mathematics' WHERE name = 'Math'")
        for name in DEFAULT_SUBJECTS:
            conn.execute("INSERT OR IGNORE INTO subjects (name) VALUES (?)", (name,))
        for name in DEFAULT_CLASSES:
            conn.execute("INSERT OR IGNORE INTO classes (name) VALUES (?)", (name,))
        conn.execute("UPDATE classes SET section = substr(name, -1) WHERE section IS NULL")
        conn.execute("UPDATE classes SET academic_year = ? WHERE academic_year IS NULL", (ACADEMIC_YEAR,))
        conn.execute("UPDATE classes SET academic_year = replace(academic_year, '-', '/')")  # 2026-2027 -> 2026/2027
        conn.execute("UPDATE classes SET status = 'active' WHERE status IS NULL")
        # support plans: the Admin decides which action plans parents may see; parents' email setting
        if "visible_to_parents" not in [r["name"] for r in conn.execute("PRAGMA table_info(action_plans)")]:
            conn.execute("ALTER TABLE action_plans ADD COLUMN visible_to_parents INTEGER NOT NULL DEFAULT 0")
        if "email_notifications" not in [r["name"] for r in conn.execute("PRAGMA table_info(parents)")]:
            conn.execute("ALTER TABLE parents ADD COLUMN email_notifications INTEGER NOT NULL DEFAULT 1")
        # encrypted copy of new passwords, for the Admin's password safe (see utils/secret_box.py)
        for table in ("students", "teachers", "parents"):
            if "password_secret" not in [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN password_secret TEXT")
        # deletion_history must also accept 'parent' (older databases only knew student/teacher/survey)
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'deletion_history'").fetchone()[0]
        if "'parent'" not in sql:
            conn.execute("ALTER TABLE deletion_history RENAME TO deletion_history_old")
            conn.executescript(SCHEMA)  # creates the new deletion_history
            conn.execute("INSERT INTO deletion_history SELECT * FROM deletion_history_old")
            conn.execute("DROP TABLE deletion_history_old")
    conn.close()


def log_action(conn, actor, action, target_type="", target_id="", details=""):
    """Writes one line to the audit log. Never put passwords or answers in details."""
    conn.execute(
        "INSERT INTO audit_log (actor, action, target_type, target_id, details) VALUES (?, ?, ?, ?, ?)",
        (actor, action, target_type, str(target_id), details),
    )
