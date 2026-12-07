"""
VisionMap AI – Notification Center data (7 Dec).

Password requests, help requests, messages (one system for students, teachers and parents)
and survey activity numbers. Every number comes from the database. Passwords are never
stored as plain text and never written into a message.
"""
import secrets
from datetime import datetime

import pandas as pd

from utils.database import get_conn, log_action
from utils.storage import ROLE_TABLES, NotAllowed, _run, reset_parent_password, reset_password
from utils.styles import plural


def request_password(role, username):
    """'Forgot your password?' A request is only stored when the account exists,
    but the person always sees the same answer (so nobody can test usernames)."""
    username = username.strip().lower()
    table = ROLE_TABLES.get(role)
    if not table or not username:
        return

    def action(conn):
        if conn.execute(f"SELECT 1 FROM {table} WHERE username = ?", (username,)).fetchone() and not \
           conn.execute("SELECT 1 FROM password_requests WHERE role = ? AND username = ? "
                        "AND status IN ('pending', 'approved')", (role, username)).fetchone():
            conn.execute("INSERT INTO password_requests (role, username) VALUES (?, ?)", (role, username))
    _run(action)


PW_STATUSES = ["pending", "approved", "rejected", "completed"]
HELP_STATUSES = ["new", "in_progress", "resolved", "closed"]
HELP_CATEGORIES = ["Academic Support", "Technical Problem", "Account Problem", "General Assistance", "Other"]
PRIORITIES = ["Low", "Normal", "High"]
MESSAGE_CATEGORIES = ["General Announcement", "Password Request Response", "Help Request Response",
                      "Academic Announcement", "Survey Reminder", "Important Notice"]
AI_REPORT = "AI Report"  # only made by send_teacher_report (not chosen by hand)


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def password_requests():
    """Every password request with the person's name and class (newest first). Never any password."""
    conn = get_conn()
    out = []
    for r in conn.execute("SELECT * FROM password_requests ORDER BY id DESC").fetchall():
        table = ROLE_TABLES[r["role"]]
        cls = ", (SELECT name FROM classes WHERE id = class_id) AS cls" if table == "students" else ", '' AS cls"
        p = conn.execute(f"SELECT id, first_name, last_name{cls} FROM {table} WHERE username = ?",
                         (r["username"],)).fetchone()
        out.append({**dict(r), "person_id": p["id"] if p else None,
                    "name": f"{p['first_name']} {p['last_name']}" if p else "Deleted account",
                    "class": (p["cls"] or "") if p else ""})
    conn.close()
    return out


def open_password_requests():
    """Requests that still need the Admin (pending)."""
    return [r for r in password_requests() if r["status"] == "pending" and r["person_id"]]


def _set_pw_status(conn, request_id, status):
    conn.execute("UPDATE password_requests SET status = ?, updated_at = ? WHERE id = ?",
                 (status, _now(), int(request_id)))


def approve_password_request(request_id, actor="host"):
    """Approve = a new password is made at once (old one stops working).
    Returns (name, username, password). The password is shown once to the Admin and never put in a message."""
    req = next((r for r in password_requests() if r["id"] == int(request_id)), None)
    if req is None or req["person_id"] is None:
        raise NotAllowed("This request or account does not exist any more.")
    if req["status"] != "pending":
        raise NotAllowed("Only pending requests can be approved.")
    if req["role"] == "parent":
        username, password = reset_parent_password(req["person_id"], actor)
    else:
        password = reset_password(ROLE_TABLES[req["role"]], req["person_id"], actor)
        username = req["username"]

    def action(conn):
        _set_pw_status(conn, request_id, "approved")
        log_action(conn, actor, "password_request", "request", request_id, "approved")
    _run(action)
    return req["name"], username, password


answer_password_request = approve_password_request  # older name, still used in a few places


def set_password_request_status(request_id, status, actor="host"):
    """Reject (only pending) or mark completed (only approved)."""
    allowed = {"rejected": ("pending",), "completed": ("approved",)}
    if status not in allowed:
        raise NotAllowed("Unknown status.")

    def action(conn):
        row = conn.execute("SELECT status FROM password_requests WHERE id = ?", (int(request_id),)).fetchone()
        if row is None:
            raise NotAllowed("This request does not exist any more.")
        if row["status"] not in allowed[status]:
            raise NotAllowed(f"This request is {row['status']}, so it cannot be marked as {status}.")
        _set_pw_status(conn, request_id, status)
        log_action(conn, actor, "password_request", "request", request_id, status)
    _run(action)


def dismiss_password_request(request_id):
    set_password_request_status(request_id, "rejected")


# ---- help requests ----
def help_requests():
    """Every help request with the student's name, username and class (newest first)."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT h.*, st.first_name || ' ' || st.last_name AS student, COALESCE(st.username, '') AS username, "
        "COALESCE(c.name, '') AS class, COALESCE(sb.name, '') AS subject "
        "FROM help_requests h JOIN students st ON st.id = h.student_id "
        "LEFT JOIN classes c ON c.id = st.class_id LEFT JOIN subjects sb ON sb.id = h.subject_id "
        "ORDER BY h.id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def ask_for_help(student_id, category, description, subject="", priority="Normal"):
    """A student sends a help request from their panel (no survey answers are attached)."""
    description = (description or "").strip()
    if category not in HELP_CATEGORIES:
        raise NotAllowed("Please choose a category.")
    if priority not in PRIORITIES:
        priority = "Normal"
    if len(description) < 5:
        raise NotAllowed("Please describe your problem in a few words.")
    if len(description) > 800:
        raise NotAllowed("Please write at most 800 characters.")

    def action(conn):
        me = conn.execute("SELECT id, class_id FROM students WHERE id = ? AND active = 1", (int(student_id),)).fetchone()
        if me is None:
            raise NotAllowed("Your account is not active.")
        if conn.execute("SELECT COUNT(*) FROM help_requests WHERE student_id = ? AND status = 'new'",
                        (me["id"],)).fetchone()[0] >= 3:
            raise NotAllowed("You already have 3 open requests. Please wait for an answer from the school.")
        sub = conn.execute("SELECT id FROM subjects WHERE name = ?", (subject,)).fetchone() if subject else None
        conn.execute("INSERT INTO help_requests (student_id, class_id, subject_id, created_on, category, description, "
                     "status, priority) VALUES (?, ?, ?, ?, ?, ?, 'new', ?)",
                     (me["id"], me["class_id"], sub["id"] if sub else None, datetime.now().strftime("%Y-%m-%d"),
                      category, description, priority))
    _run(action)


def update_help_request(request_id, status=None, priority=None, actor="host"):
    if status is not None and status not in HELP_STATUSES:
        raise NotAllowed("Unknown status.")
    if priority is not None and priority not in PRIORITIES:
        raise NotAllowed("Unknown priority.")

    def action(conn):
        row = conn.execute("SELECT status, priority FROM help_requests WHERE id = ?", (int(request_id),)).fetchone()
        if row is None:
            raise NotAllowed("This help request does not exist any more.")
        conn.execute("UPDATE help_requests SET status = ?, priority = ?, updated_at = ? WHERE id = ?",
                     (status or row["status"], priority or row["priority"], _now(), int(request_id)))
        log_action(conn, actor, "help_request", "request", request_id, status or priority)
    _run(action)


# ---- messages (one system for students, teachers and parents) ----
def recipients(kind, value=None):
    """Who gets a message. Returns (list of (role, id), label). Only active accounts.
    kind: student / teacher / parent (value = id), class (value = class name), class_parents,
          all_students, all_teachers, all_parents, selected (value = list of (role, id))."""
    conn = get_conn()
    try:
        if kind in ("student", "teacher", "parent"):
            table = ROLE_TABLES[kind]
            p = conn.execute(f"SELECT id, first_name, last_name FROM {table} WHERE id = ? AND active = 1",
                             (int(value),)).fetchone()
            return ([(kind, p["id"])], f"{p['first_name']} {p['last_name']}") if p else ([], "")
        if kind == "class":
            rows = conn.execute("SELECT st.id FROM students st JOIN classes c ON c.id = st.class_id "
                                "WHERE c.name = ? AND st.active = 1", (value,)).fetchall()
            return [("student", r["id"]) for r in rows], f"Class {value} (students)"
        if kind == "class_parents":
            rows = conn.execute("SELECT DISTINCT p.id FROM parents p JOIN parent_children pc ON pc.parent_id = p.id "
                                "JOIN students st ON st.id = pc.student_id JOIN classes c ON c.id = st.class_id "
                                "WHERE c.name = ? AND p.active = 1", (value,)).fetchall()
            return [("parent", r["id"]) for r in rows], f"Class {value} (parents)"
        if kind in ("all_students", "all_teachers", "all_parents"):
            role = kind[4:-1]
            rows = conn.execute(f"SELECT id FROM {ROLE_TABLES[role]} WHERE active = 1").fetchall()
            return [(role, r["id"]) for r in rows], f"All {role}s"
        if kind == "selected":
            out = []
            for role, pid in value or []:
                if conn.execute(f"SELECT 1 FROM {ROLE_TABLES[role]} WHERE id = ? AND active = 1",
                                (int(pid),)).fetchone():
                    out.append((role, int(pid)))
            return out, f"{plural(len(out), 'selected user')}"
    finally:
        conn.close()
    raise NotAllowed("Unknown recipient type.")


def send_messages(to, label, title, body, category="General Announcement", priority="Normal", actor="host",
                  related=None):
    """Sends one message to every person in `to` (list of (role, id)). Returns how many were created.
    Never write a password into a message."""
    title, body = (title or "").strip(), (body or "").strip()
    if not title or not body:
        raise NotAllowed("Please write a subject and a message.")
    if len(title) > 120 or len(body) > 2000:
        raise NotAllowed("The subject can have 120 and the message 2000 characters at most.")
    if category not in MESSAGE_CATEGORIES or priority not in PRIORITIES:
        raise NotAllowed("Please choose a category and a priority.")
    to = list(dict.fromkeys((r, int(i)) for r, i in to))  # no duplicates
    if not to:
        raise NotAllowed("There is nobody to send this message to.")
    batch = secrets.token_hex(6)

    def action(conn):
        rel_type, rel_id = related or (None, None)  # e.g. ("help", 12): the answer to help request 12
        conn.executemany("INSERT INTO messages (to_role, to_id, title, body, category, priority, batch_id, batch_label, "
                         "related_type, related_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         [(r, i, title, body, category, priority, batch, label, rel_type, rel_id) for r, i in to])
        log_action(conn, actor, "send_message", "batch", batch, f"{len(to)} recipients")  # the text is not logged
    _run(action)
    return len(to)


def send_message(to_role, to_id, title, body, actor="host", category="General Announcement", priority="Normal"):
    people, label = recipients(to_role, to_id)
    return send_messages(people, label, title, body, category, priority, actor)


def messages_for(role, person_id):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM messages WHERE to_role = ? AND to_id = ? ORDER BY id DESC",
                        (role, int(person_id))).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def mark_message_read(message_id, role=None, person_id=None):
    """Only the receiver can mark their own message (role and person_id are checked when given)."""
    def action(conn):
        if role is None:
            conn.execute("UPDATE messages SET is_read = 1, read_at = COALESCE(read_at, ?) WHERE id = ?",
                         (_now(), int(message_id)))
        else:
            conn.execute("UPDATE messages SET is_read = 1, read_at = COALESCE(read_at, ?) "
                         "WHERE id = ? AND to_role = ? AND to_id = ?", (_now(), int(message_id), role, int(person_id)))
    _run(action)


def mark_all_read(role, person_id):
    def action(conn):
        conn.execute("UPDATE messages SET is_read = 1, read_at = COALESCE(read_at, ?) "
                     "WHERE to_role = ? AND to_id = ? AND is_read = 0", (_now(), role, int(person_id)))
    _run(action)


def message_history():
    """One row per sent message (a message to a class is one row). Newest first."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT COALESCE(batch_id, 'm' || id) AS batch, MIN(id) AS first_id, MAX(created_at) AS created_at, "
        "title, body, category, priority, MAX(batch_label) AS batch_label, COUNT(*) AS sent, SUM(is_read) AS read, "
        "GROUP_CONCAT(DISTINCT to_role) AS roles, MIN(to_role) AS one_role, MIN(to_id) AS one_id "
        "FROM messages GROUP BY batch ORDER BY first_id DESC").fetchall()
    out = []
    for r in rows:
        r = dict(r)
        if not r["batch_label"]:
            p = conn.execute(f"SELECT first_name, last_name FROM {ROLE_TABLES[r['one_role']]} WHERE id = ?",
                             (r["one_id"],)).fetchone()
            r["batch_label"] = f"{p['first_name']} {p['last_name']}" if p else "Deleted account"
        out.append(r)
    conn.close()
    return out


def batch_recipients(batch):
    conn = get_conn()
    where = ("id = ?", (int(batch[1:]),)) if batch.startswith("m") and batch[1:].isdigit() else ("batch_id = ?", (batch,))
    out = []
    for m in conn.execute(f"SELECT to_role, to_id, is_read, read_at FROM messages WHERE {where[0]}", where[1]):
        p = conn.execute(f"SELECT first_name, last_name FROM {ROLE_TABLES[m['to_role']]} WHERE id = ?",
                         (m["to_id"],)).fetchone()
        out.append({"name": f"{p['first_name']} {p['last_name']}" if p else "Deleted account",
                    "role": m["to_role"].title(), "read": bool(m["is_read"]), "read_at": m["read_at"] or ""})
    conn.close()
    return out


def sent_messages(limit=30):
    return [{**m, "to_name": m["batch_label"], "is_read": m["read"] == m["sent"]} for m in message_history()[:limit]]


# ---- survey activity: assigned students and completions, per survey and class ----
def survey_activity():
    """One row per (survey, class): assigned = active students of the class now,
    completed = students of that class who submitted (each student once, UNIQUE in completions)."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT s.id AS survey_id, s.title, COALESCE(s.topic, '') AS topic, COALESCE(sb.name, '') AS subject, "
        "COALESCE(t.first_name || ' ' || t.last_name, '') AS teacher, s.status, COALESCE(s.deadline, '') AS deadline, "
        "s.created_at, c.name AS class, "
        "(SELECT COUNT(*) FROM students st WHERE st.class_id = c.id AND st.active = 1) AS assigned, "
        "(SELECT COUNT(*) FROM completions cp JOIN students st ON st.id = cp.student_id "
        "  WHERE cp.survey_id = s.id AND st.class_id = c.id AND st.active = 1) AS completed, "
        "(SELECT MIN(submitted_at) FROM completions cp WHERE cp.survey_id = s.id AND cp.class_id = c.id) AS first_at "
        "FROM surveys s JOIN survey_classes sc ON sc.survey_id = s.id JOIN classes c ON c.id = sc.class_id "
        "LEFT JOIN subjects sb ON sb.id = s.subject_id LEFT JOIN teachers t ON t.id = s.teacher_id "
        "WHERE s.status != 'draft' ORDER BY s.created_at DESC, c.name").fetchall()
    days = conn.execute(
        "SELECT cp.survey_id, c.name AS class, substr(cp.submitted_at, 1, 10) AS day, COUNT(*) AS n "
        "FROM completions cp JOIN classes c ON c.id = cp.class_id WHERE cp.survey_id IS NOT NULL "
        "GROUP BY cp.survey_id, c.name, day").fetchall()
    conn.close()
    df = pd.DataFrame([dict(r) for r in rows], columns=[
        "survey_id", "title", "topic", "subject", "teacher", "status", "deadline", "created_at", "class",
        "assigned", "completed", "first_at"])
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    if len(df):  # a published survey whose deadline has passed is closed for students (same rule as Surveys)
        df.loc[(df["status"] == "published") & (df["deadline"] != "") & (df["deadline"] < now), "status"] = "closed"
    df["completed"] = df[["completed", "assigned"]].min(axis=1) if len(df) else df["completed"]
    df["pending"] = (df["assigned"] - df["completed"]).clip(lower=0) if len(df) else df["completed"]
    return df, pd.DataFrame([dict(r) for r in days], columns=["survey_id", "class", "day", "n"])


def pending_students(survey_id, class_name):
    """Active students of a class who have not submitted this survey yet (for a reminder). Ids only."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT st.id FROM students st JOIN classes c ON c.id = st.class_id WHERE c.name = ? AND st.active = 1 "
        "AND st.id NOT IN (SELECT student_id FROM completions WHERE survey_id = ? AND student_id IS NOT NULL)",
        (class_name, survey_id)).fetchall()
    conn.close()
    return [("student", r["id"]) for r in rows]




# =====================================================================
#  TEACHER REPORTS: AI analysis -> Admin reviews -> sent to that survey's teacher only
# =====================================================================
MIN_REPORT = 5  # same privacy rule as everywhere: fewer than 5 responses -> no report


def teacher_report_rows():
    """One row per survey (not drafts) with responses, the newest AI analysis and its sharing state."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT s.id AS survey_id, s.title, COALESCE(s.topic, '') AS topic, COALESCE(sb.name, '') AS subject, "
        "s.status, s.created_at, s.teacher_id, COALESCE(t.first_name || ' ' || t.last_name, '') AS teacher, "
        "COALESCE(t.active, 0) AS teacher_active, "
        "(SELECT GROUP_CONCAT(c.name, ', ') FROM survey_classes sc JOIN classes c ON c.id = sc.class_id "
        " WHERE sc.survey_id = s.id) AS classes, "
        "(SELECT COUNT(*) FROM responses r WHERE r.survey_id = s.id) AS responses, "
        "a.id AS insight_id, a.created_at AS analysed_at, a.shared_at, a.shared_batch, "
        "(SELECT MAX(b.shared_at) FROM ai_insights b WHERE b.survey_id = s.id) AS last_shared, "
        "(SELECT MIN(m.is_read) FROM messages m WHERE m.batch_id = "
        " (SELECT b.shared_batch FROM ai_insights b WHERE b.survey_id = s.id AND b.shared_at IS NOT NULL "
        "  ORDER BY b.id DESC LIMIT 1)) AS read "
        "FROM surveys s LEFT JOIN subjects sb ON sb.id = s.subject_id LEFT JOIN teachers t ON t.id = s.teacher_id "
        "LEFT JOIN ai_insights a ON a.id = (SELECT MAX(id) FROM ai_insights b WHERE b.survey_id = s.id) "
        "WHERE s.status != 'draft' ORDER BY s.created_at DESC").fetchall()
    conn.close()
    out = []
    for r in rows:
        r = dict(r)
        if r["responses"] < MIN_REPORT:
            r["state"] = "too_few"
        elif not r["insight_id"]:
            r["state"] = "not_analysed"
        elif not r["shared_at"]:
            r["state"] = "ready"           # new (or newer) analysis, not sent yet
        elif r["read"]:
            r["state"] = "read"
        else:
            r["state"] = "sent"
        out.append(r)
    return out


def send_teacher_report(survey_id, actor="host"):
    """Sends the newest AI analysis of one survey to the teacher of that survey only (as a notification)."""
    conn = get_conn()
    try:
        r = conn.execute(
            "SELECT s.id, s.title, COALESCE(s.topic, '') AS topic, COALESCE(sb.name, '') AS subject, s.teacher_id, "
            "t.active, (SELECT COUNT(*) FROM responses x WHERE x.survey_id = s.id) AS n, "
            "(SELECT GROUP_CONCAT(c.name, ', ') FROM survey_classes sc JOIN classes c ON c.id = sc.class_id "
            " WHERE sc.survey_id = s.id) AS classes "
            "FROM surveys s LEFT JOIN subjects sb ON sb.id = s.subject_id LEFT JOIN teachers t ON t.id = s.teacher_id "
            "WHERE s.id = ?", (survey_id,)).fetchone()
        a = conn.execute("SELECT id, text FROM ai_insights WHERE survey_id = ? ORDER BY id DESC LIMIT 1",
                         (survey_id,)).fetchone()
    finally:
        conn.close()
    if r is None:
        raise NotAllowed("This survey does not exist any more.")
    if not r["teacher_id"] or not r["active"]:
        raise NotAllowed("This survey has no active teacher. Assign a teacher first.")
    if r["n"] < MIN_REPORT:
        raise NotAllowed(f"At least {MIN_REPORT} responses are needed for a report (student privacy).")
    if a is None:
        raise NotAllowed("There is no AI analysis for this survey yet. Create it first.")
    batch = secrets.token_hex(6)
    title = f"AI report: {r['title']}"
    body = (f"Subject: {r['subject']} · Topic: {r['topic'] or '—'} · Classes: {r['classes'] or '—'} · "
            f"Based on {plural(r['n'], 'anonymous response')}.\n\n{a['text']}\n\n"
            "Charts and your action plan: open “My Surveys” and choose this survey. "
            "The numbers are calculated by the app; the AI only explains them and can make mistakes.")

    def action(conn):
        teacher = conn.execute("SELECT first_name || ' ' || last_name AS n FROM teachers WHERE id = ?",
                               (r["teacher_id"],)).fetchone()["n"]
        conn.execute("INSERT INTO messages (to_role, to_id, title, body, category, priority, batch_id, batch_label) "
                     "VALUES ('teacher', ?, ?, ?, ?, 'Normal', ?, ?)",
                     (r["teacher_id"], title, body, AI_REPORT, batch, teacher))
        conn.execute("UPDATE ai_insights SET shared_at = ?, shared_batch = ? WHERE id = ?", (_now(), batch, a["id"]))
        log_action(conn, actor, "send_ai_report", "survey", survey_id, "AI report to teacher")
    _run(action)
    return r["title"]


def latest_shared_insights():
    """{survey_id: newest AI analysis the Admin has SENT to the teacher}. Teachers only see these."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT a.survey_id, a.text, a.model, a.created_at, a.shared_at FROM ai_insights a WHERE a.id = "
        "(SELECT MAX(b.id) FROM ai_insights b WHERE b.survey_id = a.survey_id AND b.shared_at IS NOT NULL)").fetchall()
    conn.close()
    return {r["survey_id"]: dict(r) for r in rows}
