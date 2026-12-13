"""
VisionMapp database (SQLite).

SQLite keeps all data in ONE file: data/visionmap.db
It comes with Python, so nothing extra needs to be installed.

Privacy rule built into the tables:
  - completions = WHO submitted a survey (no answers)
  - responses   = WHAT was answered (no student, only the date)
  There is no column that links a response to a student.
"""
import json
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
    status     TEXT NOT NULL DEFAULT 'new'
               CHECK (status IN ('new', 'in_progress', 'waiting', 'resolved', 'closed')),
    category   TEXT NOT NULL DEFAULT 'Academic Support',
    description TEXT NOT NULL DEFAULT '',
    priority   TEXT NOT NULL DEFAULT 'Normal' CHECK (priority IN ('Low', 'Normal', 'High')),
    updated_at TEXT,
    title      TEXT NOT NULL DEFAULT '',          -- the student's short subject line
    to_role    TEXT NOT NULL DEFAULT 'admin' CHECK (to_role IN ('admin', 'teacher')),
    to_teacher_id INTEGER REFERENCES teachers(id) ON DELETE SET NULL,
    cancelled  INTEGER NOT NULL DEFAULT 0           -- cancelled by the student (kept for the school's records)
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
    status     TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'completed')),
    updated_at TEXT
);

-- messages from the Admin to a student, teacher or parent (shown in their Notifications)
-- the questions of a survey: COPIES (a later change in the question bank never changes a survey)
CREATE TABLE IF NOT EXISTS custom_questions (
    key        TEXT PRIMARY KEY,
    text       TEXT NOT NULL,
    type       TEXT NOT NULL CHECK (type IN ('choice', 'text', 'scale', 'yesno', 'multiple', 'paragraph')),
    options    TEXT,
    bank_id    INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- the Admin's question bank. An answered question is never changed: a new version is made instead.
CREATE TABLE IF NOT EXISTS question_bank (
    id          INTEGER PRIMARY KEY,
    category    TEXT NOT NULL,
    text        TEXT NOT NULL,
    type        TEXT NOT NULL CHECK (type IN ('choice', 'text', 'scale', 'yesno', 'multiple', 'paragraph')),
    options     TEXT,
    active      INTEGER NOT NULL DEFAULT 1,
    version     INTEGER NOT NULL DEFAULT 1,
    replaces_id INTEGER REFERENCES question_bank(id),
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- the survey form saves itself while the Admin types (one row per survey being written)
CREATE TABLE IF NOT EXISTS survey_autosave (
    id         TEXT PRIMARY KEY,
    data       TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- a student's answer codes, ENCRYPTED with a key made from the student's own password (7 Dec).
-- Only the logged-in student can read them; the database alone does not link students to answers.
CREATE TABLE IF NOT EXISTS student_vault (
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    survey_id  TEXT    NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
    token      TEXT    NOT NULL,
    PRIMARY KEY (student_id, survey_id)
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
    is_read    INTEGER NOT NULL DEFAULT 0,
    category   TEXT NOT NULL DEFAULT 'General Announcement',
    priority   TEXT NOT NULL DEFAULT 'Normal',
    sender     TEXT NOT NULL DEFAULT 'School Admin',
    batch_id   TEXT,                 -- one id for a message sent to a group (class, all students ...)
    batch_label TEXT,                -- e.g. "Class 1A (students)"
    read_at    TEXT,
    related_type TEXT,               -- e.g. 'help' when the message answers a help request
    related_id INTEGER,
    sender_role TEXT NOT NULL DEFAULT 'admin',   -- admin or teacher
    sender_id  INTEGER                            -- the teacher's id when a teacher sent it
);

-- messages from students and teachers to the School Administration (8 Dec). Only the Admin reads them.
CREATE TABLE IF NOT EXISTS admin_inbox (
    id         INTEGER PRIMARY KEY,
    from_role  TEXT NOT NULL CHECK (from_role IN ('student', 'teacher', 'parent')),
    from_id    INTEGER NOT NULL,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    is_read    INTEGER NOT NULL DEFAULT 0,
    read_at    TEXT,
    deleted    INTEGER NOT NULL DEFAULT 0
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


# The 25 ready-made questions of the question bank: (category, text, type, options)
SEED_QUESTIONS = [
    ("Understanding", "Which part of the lesson was the easiest for you?", "text", None),
    ("Understanding", "Which part of the lesson was the hardest for you?", "text", None),
    ("Understanding", "Which topic would you like to review again?", "text", None),
    ("Understanding", "How confident are you solving a similar problem on your own?", "choice",
     ["Very confident", "Somewhat confident", "Not confident"]),
    ("Understanding", "Could you explain today's topic to a friend?", "choice", ["Yes", "Partly", "No"]),
    ("Teaching style", "How clear were the explanations? (1 = not clear, 5 = very clear)", "scale", None),
    ("Teaching style", "Were there enough examples?", "choice", ["Yes", "Some", "No"]),
    ("Teaching style", "How was the pace of the lesson?", "choice", ["Too slow", "Just right", "Too fast"]),
    ("Teaching style", "Which methods helped you most?", "multiple",
     ["Examples", "Visuals", "Group work", "Practice exercises", "Discussion"]),
    ("Teaching style", "Does the teacher check whether you understood?", "choice", ["Always", "Sometimes", "Rarely"]),
    ("Participation", "Do you feel comfortable asking questions in class?", "choice", ["Yes", "Sometimes", "No"]),
    ("Participation", "Was there enough time to practise?", "choice", ["Yes", "Not enough", "No"]),
    ("Participation", "How engaged did you feel in this lesson? (1 = not at all, 5 = very)", "scale", None),
    ("Participation", "What made it hard to focus?", "multiple",
     ["Noise", "Pace", "Difficult topic", "Tiredness", "Other"]),
    ("Materials and homework", "How helpful were the lesson materials? (1 = not helpful, 5 = very helpful)",
     "scale", None),
    ("Materials and homework", "How was the amount of homework?", "choice", ["Too little", "Right", "Too much"]),
    ("Materials and homework", "Was the homework related to the lesson?", "choice", ["Yes", "Partly", "No"]),
    ("Materials and homework", "Which materials helped you most?", "multiple",
     ["Videos", "Worksheets", "Examples", "Quizzes", "Summary notes"]),
    ("Support", "Would you like extra practice on this topic?", "choice", ["Yes", "Maybe", "No"]),
    ("Support", "Would a short review before the next lesson help you?", "yesno", None),
    ("Support", "Which kind of support would help you?", "multiple",
     ["Extra examples", "Slower pace", "Small groups", "Extra exercises", "Individual help"]),
    ("Revision and exams", "How ready do you feel for a test on this topic? (1 = not ready, 5 = fully ready)",
     "scale", None),
    ("Revision and exams", "How do you usually revise for a test?", "multiple",
     ["My notes", "Textbook", "Practice exercises", "Videos", "Studying with friends"]),
    ("Revision and exams", "Do you have a plan for revising this topic before the exam?", "choice",
     ["Yes", "Partly", "No"]),
    ("Revision and exams", "Which topic should be revised before the exam?", "text", None),
    ("General", "How would you rate this lesson overall? (1 = poor, 5 = excellent)", "scale", None),
    ("General", "What did you like most about this lesson?", "text", None),
    ("General", "What could be improved?", "text", None),
    ("General", "Is there anything else you would like to say?", "text", None),
]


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
        # 9 Dec: an action plan is written for an AI report and sent to the School Administration. Like a message,
        # it can be changed or deleted only until the Admin has read it.
        ap_cols = [r["name"] for r in conn.execute("PRAGMA table_info(action_plans)")]
        for col, kind in (("insight_id", "INTEGER"), ("recipient", "TEXT NOT NULL DEFAULT 'School Administration'"),
                          ("is_read", "INTEGER NOT NULL DEFAULT 0"), ("read_at", "TEXT"), ("edited_at", "TEXT"),
                          ("deleted", "INTEGER NOT NULL DEFAULT 0")):
            if col not in ap_cols:
                conn.execute(f"ALTER TABLE action_plans ADD COLUMN {col} {kind}")
        if "published_at" not in [r["name"] for r in conn.execute("PRAGMA table_info(surveys)")]:
            conn.execute("ALTER TABLE surveys ADD COLUMN published_at TEXT")  # "Date assigned" (9 Dec)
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
        # question tables: allow every question type (checkboxes, paragraph ...). Old rows are copied over.
        for table in ("custom_questions", "question_bank"):
            sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
            if "'paragraph'" not in sql:
                old_cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]
                conn.execute("PRAGMA foreign_keys = OFF")
                conn.execute(f"ALTER TABLE {table} RENAME TO {table}_old")
                conn.executescript(SCHEMA)
                new_cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]
                cols = ", ".join(c for c in old_cols if c in new_cols)
                conn.execute(f"INSERT INTO {table} ({cols}) SELECT {cols} FROM {table}_old")
                conn.execute(f"DROP TABLE {table}_old")
                conn.execute("PRAGMA foreign_keys = ON")
        # Notification Center (7 Dec): new statuses for requests, categories for help and messages
        mcols = [r["name"] for r in conn.execute("PRAGMA table_info(messages)")]
        for col, kind in (("category", "TEXT NOT NULL DEFAULT 'General Announcement'"),
                          ("priority", "TEXT NOT NULL DEFAULT 'Normal'"),
                          ("sender", "TEXT NOT NULL DEFAULT 'School Admin'"), ("batch_id", "TEXT"),
                          ("batch_label", "TEXT"), ("read_at", "TEXT"), ("related_type", "TEXT"),
                          ("related_id", "INTEGER"), ("sender_role", "TEXT NOT NULL DEFAULT 'admin'"),
                          ("sender_id", "INTEGER")):
            if col not in mcols:
                conn.execute(f"ALTER TABLE messages ADD COLUMN {col} {kind}")
        # 8 Dec: edit / delete rules. edited_at = when the author changed it; messages.deleted = 1 when the Admin
        # deleted it (recipients see a note); admin_inbox.deleted: 1 = the writer deleted it, 2 = the Admin closed it
        for table, col, kind in (("messages", "edited_at", "TEXT"), ("messages", "deleted", "INTEGER NOT NULL DEFAULT 0"),
                                 ("admin_inbox", "edited_at", "TEXT"), ("help_requests", "edited_at", "TEXT"),
                                 ("ai_insights", "reviewed_at", "TEXT")):
            if col not in [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
        # 8 Dec: older help answers were sent without a link to their request: link each one to the newest request
        # (to the Admin) the same student made before the answer, so Admin and student see the same conversation
        for m in conn.execute("SELECT id, to_id, created_at FROM messages WHERE category = 'Help Request Response' "
                              "AND related_type IS NULL AND to_role = 'student' AND sender_role = 'admin'").fetchall():
            h = conn.execute("SELECT id FROM help_requests WHERE student_id = ? AND to_role = 'admin' AND cancelled = 0 "
                             "AND substr(created_on, 1, 16) <= ? ORDER BY substr(created_on, 1, 16) DESC, id DESC "
                             "LIMIT 1", (m["to_id"], m["created_at"][:16])).fetchone()
            if h:
                conn.execute("UPDATE messages SET related_type = 'help', related_id = ? WHERE id = ?", (h["id"], m["id"]))
        # 8 Dec: anonymous answers keep only the WEEK (Monday), not the day. Also for rows added by the demo builder.
        conn.execute("UPDATE responses SET answered_on = date(answered_on, '-6 days', 'weekday 1') "
                     "WHERE answered_on != date(answered_on, '-6 days', 'weekday 1')")
        conn.execute("CREATE TRIGGER IF NOT EXISTS responses_week_only AFTER INSERT ON responses BEGIN "
                     "UPDATE responses SET answered_on = date(NEW.answered_on, '-6 days', 'weekday 1') "
                     "WHERE id = NEW.id; END")
        # 13 Dec: a recipient can remove a received message from their own list (the sender's view does not change)
        if "hidden" not in [r["name"] for r in conn.execute("PRAGMA table_info(messages)")]:
            conn.execute("ALTER TABLE messages ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
        # 13 Dec: parents can write to the School Administration too: rebuild the inbox table with the new rule
        old = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'admin_inbox'").fetchone()
        if old and "'parent'" not in old["sql"]:
            conn.execute("ALTER TABLE admin_inbox RENAME TO admin_inbox_old")
            conn.execute("CREATE TABLE admin_inbox (id INTEGER PRIMARY KEY, "
                         "from_role TEXT NOT NULL CHECK (from_role IN ('student', 'teacher', 'parent')), "
                         "from_id INTEGER NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, "
                         "created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')), "
                         "is_read INTEGER NOT NULL DEFAULT 0, read_at TEXT, deleted INTEGER NOT NULL DEFAULT 0, "
                         "edited_at TEXT)")
            conn.execute("INSERT INTO admin_inbox (id, from_role, from_id, title, body, created_at, is_read, read_at, "
                         "deleted, edited_at) SELECT id, from_role, from_id, title, body, created_at, is_read, read_at, "
                         "deleted, edited_at FROM admin_inbox_old")
            conn.execute("DROP TABLE admin_inbox_old")
        # 8 Dec: one question -> one answer, so "Waiting for response" is gone: answered requests are Resolved
        conn.execute("UPDATE help_requests SET status = 'resolved' WHERE status = 'waiting'")
        # 8 Dec: each student keeps their own Light / Dark mode choice
        if "theme" not in [r["name"] for r in conn.execute("PRAGMA table_info(students)")]:
            conn.execute("ALTER TABLE students ADD COLUMN theme TEXT NOT NULL DEFAULT 'light'")
        if "theme" not in [r["name"] for r in conn.execute("PRAGMA table_info(teachers)")]:  # teachers too (8 Dec)
            conn.execute("ALTER TABLE teachers ADD COLUMN theme TEXT NOT NULL DEFAULT 'light'")
        if "theme" not in [r["name"] for r in conn.execute("PRAGMA table_info(parents)")]:  # and parents (13 Dec)
            conn.execute("ALTER TABLE parents ADD COLUMN theme TEXT NOT NULL DEFAULT 'light'")
        # Teacher Reports: the Admin reviews an AI analysis and sends it to the teacher
        icols = [r["name"] for r in conn.execute("PRAGMA table_info(ai_insights)")]
        for col in ("shared_at", "shared_batch", "data_hash"):  # data_hash: which answers the analysis was made from
            if col not in icols:
                conn.execute(f"ALTER TABLE ai_insights ADD COLUMN {col} TEXT")
        # 9 Dec: a survey's AI report can be sent to the teacher only ONCE (checked by the database itself;
        # created AFTER shared_at exists, so very old databases also update without an error)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_sent_report_per_survey ON ai_insights(survey_id) "
                     "WHERE shared_at IS NOT NULL")
        for table, marker, mapping in (
                ("password_requests", "'pending'", {"open": "pending", "handled": "completed", "dismissed": "rejected"}),
                ("help_requests", "'waiting'", {"open": "new", "handled": "resolved"})):
            sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
            if marker not in sql:
                old_cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]
                conn.execute("PRAGMA foreign_keys = OFF")
                conn.execute(f"ALTER TABLE {table} RENAME TO {table}_old")
                conn.executescript(SCHEMA)
                cols = ", ".join(c for c in old_cols if c != "status")
                case = "CASE status " + " ".join(f"WHEN '{a}' THEN '{b}'" for a, b in mapping.items()) + \
                       " ELSE status END"  # statuses that are already valid stay as they are
                conn.execute(f"INSERT INTO {table} ({cols}, status) SELECT {cols}, {case} FROM {table}_old")
                conn.execute(f"DROP TABLE {table}_old")
                conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("UPDATE help_requests SET description = 'Asked for extra help after a survey.' "
                     "WHERE description = '' AND survey_id IS NOT NULL")
        if conn.execute("SELECT 1 FROM question_bank").fetchone():  # 8 Dec: add new ready-made questions once
            have = {r[0] for r in conn.execute("SELECT text FROM question_bank")}
            for category, text, kind, options in SEED_QUESTIONS:
                if category == "Revision and exams" and text not in have:
                    conn.execute("INSERT INTO question_bank (category, text, type, options) VALUES (?, ?, ?, ?)",
                                 (category, text, kind, json.dumps(options) if options else None))
        if not conn.execute("SELECT 1 FROM question_bank").fetchone():
            for category, text, kind, options in SEED_QUESTIONS:
                conn.execute("INSERT INTO question_bank (category, text, type, options) VALUES (?, ?, ?, ?)",
                             (category, text, kind, json.dumps(options) if options else None))
    conn.close()


def log_action(conn, actor, action, target_type="", target_id="", details=""):
    """Writes one line to the audit log. Never put passwords or answers in details."""
    conn.execute(
        "INSERT INTO audit_log (actor, action, target_type, target_id, details) VALUES (?, ?, ?, ?, ?)",
        (actor, action, target_type, str(target_id), details),
    )
