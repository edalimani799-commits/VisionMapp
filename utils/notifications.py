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
HELP_STATUSES = ["new", "in_progress", "resolved", "closed"]  # 8 Dec: no "waiting" - one question, one answer
HELP_CATEGORIES = ["Academic Support", "Technical Problem", "Account Problem", "General Assistance", "Other"]
PRIORITIES = ["Low", "Normal", "High"]
MESSAGE_CATEGORIES = ["General Announcement", "Password Request Response", "Help Request Response",
                      "Academic Announcement", "Survey Reminder", "Important Notice"]
AI_REPORT = "AI Report"  # only made by send_teacher_report (not chosen by hand)


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def password_requests():
    """Every password request with the person's name and class (newest first). Never any password."""
    _require_host()  # 13 Dec QA: Admin only (checked on the server)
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


PW_NOTICE = {  # 13 Dec: the person is told about every decision (never with a password in the text)
    "approved": ("Password request approved",
                 "Your password request was approved. The School Administration made a new password and will give "
                 "it to you in person. Your old password no longer works."),
    "rejected": ("Password request rejected",
                 "Your password request was rejected. Your password was not changed. If you still cannot log in, "
                 "please talk to the School Administration."),
    "completed": ("Password request closed",
                  "Your password request is completed and closed. Use the new password you received from the "
                  "School Administration."),
}


def _set_pw_status(conn, request_id, status, notify=True):
    conn.execute("UPDATE password_requests SET status = ?, updated_at = ? WHERE id = ?",
                 (status, _now(), int(request_id)))
    if not notify or status not in PW_NOTICE:
        return
    req = conn.execute("SELECT role, username FROM password_requests WHERE id = ?", (int(request_id),)).fetchone()
    table = ROLE_TABLES.get(req["role"]) if req else None
    who = conn.execute(f"SELECT id FROM {table} WHERE username = ?", (req["username"],)).fetchone() if table else None
    if who is None:
        return  # the account does not exist (any more): nobody to tell
    title, body = PW_NOTICE[status]
    conn.execute("INSERT INTO messages (to_role, to_id, title, body, category, priority, sender, sender_role) "
                 "VALUES (?, ?, ?, ?, 'Password Request Update', 'Normal', 'School Admin', 'admin')",
                 (req["role"], who["id"], title, body))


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


def set_password_request_status(request_id, status, actor="host", notify=True):
    """Reject (only pending) or mark completed (only approved). The person gets a short notice (notify=False when
    the Admin already wrote them a message about it)."""
    _require_host()
    allowed = {"rejected": ("pending",), "completed": ("approved",)}
    if status not in allowed:
        raise NotAllowed("Unknown status.")

    def action(conn):
        row = conn.execute("SELECT status FROM password_requests WHERE id = ?", (int(request_id),)).fetchone()
        if row is None:
            raise NotAllowed("This request does not exist any more.")
        if row["status"] not in allowed[status]:
            raise NotAllowed(f"This request is {row['status']}, so it cannot be marked as {status}.")
        _set_pw_status(conn, request_id, status, notify)
        log_action(conn, actor, "password_request", "request", request_id, status)
    _run(action)


def dismiss_password_request(request_id):
    set_password_request_status(request_id, "rejected")


# ---- help requests ----
def help_requests(to_role=None, teacher_id=None):
    """Help requests with the student's name, username, class and recipient (newest first).
    to_role='teacher' + teacher_id: only the requests sent to that teacher (Teacher panel)."""
    # a request the student deleted (cancelled = 1) is never returned to the Admin or a teacher (8 Dec)
    where, args = "WHERE h.cancelled = 0", []
    if to_role == "teacher":
        where, args = "WHERE h.to_role = 'teacher' AND h.to_teacher_id = ? AND h.cancelled = 0", [int(teacher_id)]
    elif to_role == "admin":
        where = "WHERE h.to_role = 'admin' AND h.cancelled = 0"
    conn = get_conn()
    rows = conn.execute(
        "SELECT h.*, st.first_name || ' ' || st.last_name AS student, COALESCE(st.username, '') AS username, "
        "COALESCE(c.name, '') AS class, COALESCE(sb.name, '') AS subject, "
        "COALESCE(t.first_name || ' ' || t.last_name, '') AS teacher "
        "FROM help_requests h JOIN students st ON st.id = h.student_id "
        "LEFT JOIN classes c ON c.id = st.class_id LEFT JOIN subjects sb ON sb.id = h.subject_id "
        f"LEFT JOIN teachers t ON t.id = h.to_teacher_id {where} ORDER BY h.id DESC", args).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def student_teachers(student_id):
    """Active teachers who teach the student's class: the only teachers a student may send a request to."""
    conn = get_conn()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT DISTINCT t.id, t.first_name || ' ' || t.last_name AS name, sb.name AS subject "
            "FROM students st JOIN teacher_classes tc ON tc.class_id = st.class_id JOIN teachers t ON t.id = tc.teacher_id "
            "JOIN subjects sb ON sb.id = tc.subject_id WHERE st.id = ? AND t.active = 1 ORDER BY sb.name, name",
            (int(student_id),))]
    finally:
        conn.close()


NO_DESCRIPTION = "No description provided."


def _check_help_text(title, category, description, priority):
    title, description = (title or "").strip(), (description or "").strip()
    if category not in HELP_CATEGORIES:
        raise NotAllowed("Please choose a category.")
    if priority not in PRIORITIES:
        raise NotAllowed("Please choose a priority.")
    if not description:  # 8 Dec: an empty description is allowed and saved with a clear default text
        description = NO_DESCRIPTION
    if len(description) > 800 or len(title) > 100:
        raise NotAllowed("The subject can have 100 and the description 800 characters at most.")
    return title, description


def ask_for_help(student_id, category, description, subject="", priority="Normal", title="", to_role="admin",
                 teacher_id=None):
    """A student sends a help request to the school Admin or to one of their own teachers.
    No survey answers are ever attached."""
    title, description = _check_help_text(title, category, description, priority)
    if to_role not in ("admin", "teacher"):
        raise NotAllowed("Please choose who should receive the request.")

    def action(conn):
        me = conn.execute("SELECT id, class_id FROM students WHERE id = ? AND active = 1", (int(student_id),)).fetchone()
        if me is None:
            raise NotAllowed("Your account is not active.")
        if conn.execute("SELECT COUNT(*) FROM help_requests WHERE student_id = ? AND status = 'new' AND cancelled = 0",
                        (me["id"],)).fetchone()[0] >= 3:
            raise NotAllowed("You already have 3 new requests. Please wait for an answer first.")
        tid = None
        if to_role == "teacher":  # checked on the server: the teacher must teach this student's class
            ok = conn.execute("SELECT 1 FROM teacher_classes tc JOIN teachers t ON t.id = tc.teacher_id "
                              "WHERE tc.teacher_id = ? AND tc.class_id = ? AND t.active = 1",
                              (int(teacher_id or 0), me["class_id"])).fetchone()
            if not ok:
                raise NotAllowed("Please choose one of your own teachers.")
            tid = int(teacher_id)
        sub = conn.execute("SELECT id FROM subjects WHERE name = ?", (subject,)).fetchone() if subject else None
        conn.execute("INSERT INTO help_requests (student_id, class_id, subject_id, created_on, category, description, "
                     "status, priority, title, to_role, to_teacher_id, updated_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, 'new', ?, ?, ?, ?, NULL)",
                     (me["id"], me["class_id"], sub["id"] if sub else None, datetime.now().strftime("%Y-%m-%d %H:%M"),
                      category, description, priority, title or category, to_role, tid))
    _run(action)


def student_edit_help(student_id, request_id, title, category, priority, description):
    """A student changes their OWN request, only while it is not resolved, closed or cancelled."""
    title, description = _check_help_text(title, category, description, priority)

    def action(conn):
        row = conn.execute("SELECT status FROM help_requests WHERE id = ? AND student_id = ? AND cancelled = 0",
                           (int(request_id), int(student_id))).fetchone()
        if row is None:
            raise NotAllowed("This request cannot be found.")
        if row["status"] != "new":  # 8 Dec: only until the school opens it
            raise NotAllowed(HELP_LOCKED_TEXT)
        status = row["status"]
        conn.execute("UPDATE help_requests SET title = ?, category = ?, priority = ?, description = ?, status = ?, "
                     "updated_at = ?, edited_at = ? WHERE id = ? AND student_id = ?",
                     (title or category, category, priority, description, status, _now(), _now(), int(request_id),
                      int(student_id)))  # shown as "EDITED" to the Admin / teacher; the New counter does not change
    _run(action)


HELP_LOCKED = ("in_progress", "resolved", "closed")  # 8 Dec: edit/delete only while New (nobody opened it yet)
HELP_LOCKED_TEXT = ("The school has already opened this request, so it cannot be changed or deleted any more. "
                    "It stays in your history.")


def student_cancel_help(student_id, request_id):
    """'Delete' for students = cancel: the request disappears from their list but the school keeps the record."""
    def action(conn):
        row = conn.execute("SELECT status FROM help_requests WHERE id = ? AND student_id = ? AND cancelled = 0",
                           (int(request_id), int(student_id))).fetchone()
        if row is None:
            raise NotAllowed("This request cannot be found.")
        if row["status"] in HELP_LOCKED:  # 8 Dec: opened or finished requests stay as history for everyone
            raise NotAllowed(HELP_LOCKED_TEXT)
        conn.execute("UPDATE help_requests SET cancelled = 1, status = 'closed', updated_at = ? "
                     "WHERE id = ? AND student_id = ?", (_now(), int(request_id), int(student_id)))
    _run(action)


def update_help_request(request_id, status=None, priority=None, actor="host", teacher_id=None, notify=True):
    """Admin (any request) or a teacher (only requests sent to them) changes the status or priority.
    When the status really changes, the student gets a short message linked to the request (notify=False when the
    same action already sends a written answer)."""
    if status is not None and status not in HELP_STATUSES:
        raise NotAllowed("Unknown status.")
    if priority is not None and priority not in PRIORITIES:
        raise NotAllowed("Unknown priority.")

    def action(conn):
        row = conn.execute("SELECT status, priority, to_role, to_teacher_id, cancelled FROM help_requests WHERE id = ?",
                           (int(request_id),)).fetchone()
        if row is None:
            raise NotAllowed("This help request does not exist any more.")
        if teacher_id is None:  # 9 Dec: without a teacher id only the Admin session may change a request
            _require_host()
        if teacher_id is not None and (row["to_role"] != "teacher" or row["to_teacher_id"] != int(teacher_id)):
            raise NotAllowed("This request was not sent to you.")
        if row["cancelled"]:
            raise NotAllowed("The student has cancelled this request.")
        if status == "closed" and teacher_id is not None and row["status"] not in ("in_progress", "resolved", "closed"):
            raise NotAllowed("Only In Progress or Resolved requests can be closed.")  # 9 Dec (teacher Close)
        conn.execute("UPDATE help_requests SET status = ?, priority = ?, updated_at = ? WHERE id = ?",
                     (status or row["status"], priority or row["priority"], _now(), int(request_id)))
        if notify and status and status != row["status"]:
            h = conn.execute("SELECT student_id, title, category FROM help_requests WHERE id = ?",
                             (int(request_id),)).fetchone()
            if teacher_id is not None:
                t = conn.execute("SELECT first_name || ' ' || last_name AS n FROM teachers WHERE id = ?",
                                 (int(teacher_id),)).fetchone()
                sender = ((t["n"] if t else "Teacher"), "teacher", int(teacher_id))
            else:
                sender = ("School Admin", "admin", None)
            label = {"new": "New", "in_progress": "In Progress",
                     "resolved": "Resolved", "closed": "Closed"}[status]
            conn.execute("INSERT INTO messages (to_role, to_id, title, body, category, priority, related_type, "
                         "related_id, sender, sender_role, sender_id) VALUES ('student', ?, ?, ?, "
                         "'Help Request Response', 'Normal', 'help', ?, ?, ?, ?)",
                         (h["student_id"], f"Status update: {h['title'] or h['category']}",
                          f"Your help request “{h['title'] or h['category']}” is now: {label}.", int(request_id),
                          *sender))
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


def _require_host():
    """Server-side check (8 Dec): the Admin session must be logged in. Streamlit keeps session_state on the server,
    so a student or teacher session can never pass this, whatever it changes in the URL or the page."""
    try:
        import streamlit as _st
        ok = bool(_st.session_state.get("host_ok"))
    except Exception:
        ok = False
    if not ok:
        raise NotAllowed("Only the School Administration can do this.")


def send_messages(to, label, title, body, category="General Announcement", priority="Normal", actor="host",
                  related=None, sender=None, category_override=None):
    """Sends one message to every person in `to` (list of (role, id)). Returns how many were created.
    Never write a password into a message."""
    if sender is None:  # a message from the School Admin: only the Admin session may send it
        _require_host()
    title, body = (title or "").strip(), (body or "").strip()
    if not title or not body:
        raise NotAllowed("Please write a subject and a message.")
    if len(title) > 120 or len(body) > 2000:
        raise NotAllowed("The subject can have 120 and the message 2000 characters at most.")
    if category not in MESSAGE_CATEGORIES or priority not in PRIORITIES:
        raise NotAllowed("Please choose a category and a priority.")
    category = category_override or category  # teachers use their own categories (checked by the caller)
    to = list(dict.fromkeys((r, int(i)) for r, i in to))  # no duplicates
    if not to:
        raise NotAllowed("There is nobody to send this message to.")
    batch = secrets.token_hex(6)

    def action(conn):
        rel_type, rel_id = related or (None, None)  # e.g. ("help", 12): the answer to help request 12
        if rel_type in ("help", "inbox"):  # 8 Dec: one question -> ONE answer (like My Educare), no chatting
            if answered(conn, rel_type, rel_id):
                raise NotAllowed("This question has already been answered. Only one answer is allowed.")
        name, s_role, s_id = sender or ("School Admin", "admin", None)  # a teacher: ("Ana Demo", "teacher", 4)
        conn.executemany("INSERT INTO messages (to_role, to_id, title, body, category, priority, batch_id, batch_label, "
                         "related_type, related_id, sender, sender_role, sender_id) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         [(r, i, title, body, category, priority, batch, label, rel_type, rel_id, name, s_role, s_id)
                          for r, i in to])
        if rel_type == "help":  # answered -> Resolved by itself (Closed stays Closed)
            conn.execute("UPDATE help_requests SET status = 'resolved', updated_at = ? "
                         "WHERE id = ? AND status IN ('new', 'in_progress')", (_now(), int(rel_id)))
        log_action(conn, actor, "send_message", "batch", batch, f"{len(to)} recipients")  # the text is not logged
    _run(action)
    return len(to)


def answered(conn, kind, item_id):
    """True when the school already wrote an answer to this help request / message (status notes do not count)."""
    return conn.execute("SELECT 1 FROM messages WHERE related_type = ? AND related_id = ? AND deleted = 0 "
                        "AND title NOT LIKE 'Status update:%' LIMIT 1", (kind, int(item_id))).fetchone() is not None


def is_answered(kind, item_id):
    conn = get_conn()
    try:
        return answered(conn, kind, item_id)
    finally:
        conn.close()


def send_message(to_role, to_id, title, body, actor="host", category="General Announcement", priority="Normal"):
    people, label = recipients(to_role, to_id)
    return send_messages(people, label, title, body, category, priority, actor)


DELETED_NOTE = "This message was deleted by the School Administration."
TEACHER_DELETED_NOTE = "This message was deleted by the teacher."
PARENT_DELETED_NOTE = "This message was deleted by the parent."


def messages_for(role, person_id):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM messages WHERE to_role = ? AND to_id = ? AND COALESCE(hidden, 0) = 0 "
                        "ORDER BY id DESC", (role, int(person_id))).fetchall()
    conn.close()
    out = []
    for r in rows:
        r = dict(r)
        if r.get("deleted"):  # the text is never shown again, only a short note
            r.update(title="Message deleted",
                     body=TEACHER_DELETED_NOTE if r.get("sender_role") == "teacher" else
                     PARENT_DELETED_NOTE if r.get("sender_role") == "parent" else DELETED_NOTE)
        out.append(r)
    return out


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


def _batch_where(batch):
    if batch.startswith("m") and batch[1:].isdigit():
        return "id = ? AND batch_id IS NULL", (int(batch[1:]),)
    return "batch_id = ?", (batch,)


def _check_unread(conn, where, args):
    """8 Dec rule: a message can be changed or deleted only until someone has read it."""
    n = conn.execute(f"SELECT COALESCE(SUM(is_read), 0) FROM messages WHERE {where}", args).fetchone()[0]
    if n:
        raise NotAllowed(f"This message was already read by {n} "
                         f"{'person' if n == 1 else 'people'}, so it can no longer be changed or deleted.")


def edit_message_batch(batch, title, body):
    """The Admin corrects a message it sent (all its copies). Teacher messages cannot be changed here."""
    _require_host()
    title, body = (title or "").strip(), (body or "").strip()
    if not title or not body:
        raise NotAllowed("Please write a subject and a message.")
    if len(title) > 120 or len(body) > 2000:
        raise NotAllowed("The subject can have 120 and the message 2000 characters at most.")
    where, args = _batch_where(batch)

    def action(conn):
        _check_unread(conn, where, args)
        cur = conn.execute(f"UPDATE messages SET title = ?, body = ?, edited_at = ? "
                           f"WHERE {where} AND sender_role = 'admin' AND deleted = 0",
                           (title, body, _now()) + args)  # recipients see "EDITED"
        if cur.rowcount == 0:
            raise NotAllowed("This message cannot be found.")
        log_action(conn, "host", "edit_message", "batch", batch, f"{cur.rowcount} copies")
    _run(action)


def delete_message_batch(batch):
    """The Admin deletes a message it sent: it disappears for every recipient."""
    _require_host()
    where, args = _batch_where(batch)

    def action(conn):
        _check_unread(conn, where, args)
        cur = conn.execute(f"UPDATE messages SET deleted = 1, edited_at = ? WHERE {where} AND sender_role = 'admin' "
                           "AND deleted = 0", (_now(),) + args)  # recipients see "deleted by the School Administration"
        if cur.rowcount == 0:
            raise NotAllowed("This message cannot be found.")
        log_action(conn, "host", "delete_message", "batch", batch, f"{cur.rowcount} copies")
    _run(action)


# ---- messages to the School Administration (students and teachers write, only the Admin reads) ----
def message_admin(role, person_id, title, body):
    """A student or teacher writes to the School Administration. The sender is the logged-in person (checked)."""
    if role not in ("student", "teacher", "parent"):  # 13 Dec: parents can write to the school too
        raise NotAllowed("Unknown sender.")
    title, body = (title or "").strip(), (body or "").strip()
    if not title or not body:
        raise NotAllowed("Please write a subject and a message.")
    if len(title) > 120 or len(body) > 2000:
        raise NotAllowed("The subject can have 120 and the message 2000 characters at most.")

    def action(conn):
        table = ROLE_TABLES[role]
        if conn.execute(f"SELECT 1 FROM {table} WHERE id = ? AND active = 1", (int(person_id),)).fetchone() is None:
            raise NotAllowed("Your account is not active.")
        last = conn.execute("SELECT created_at FROM admin_inbox WHERE from_role = ? AND from_id = ? ORDER BY id DESC "
                            "LIMIT 1", (role, int(person_id))).fetchone()
        if last and last["created_at"] >= _now()[:16] and conn.execute(
                "SELECT COUNT(*) FROM admin_inbox WHERE from_role = ? AND from_id = ? AND created_at >= ?",
                (role, int(person_id), _now()[:16])).fetchone()[0] >= 3:
            raise NotAllowed("Please wait a minute before sending another message.")
        conn.execute("INSERT INTO admin_inbox (from_role, from_id, title, body, created_at) VALUES (?, ?, ?, ?, ?)",
                     (role, int(person_id), title, body, _now()))
    _run(action)


def my_admin_messages(role, person_id):
    """What this student/teacher wrote to the School Administration (only their own messages)."""
    conn = get_conn()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT id, title, body, created_at, is_read, edited_at, deleted FROM admin_inbox WHERE from_role = ? "
            "AND from_id = ? AND deleted != 1 ORDER BY id DESC", (role, int(person_id)))]
    finally:
        conn.close()


def admin_inbox():
    """Messages to the School Administration, with the sender's name and class. Admin only."""
    _require_host()
    conn = get_conn()
    try:
        out = []
        for r in conn.execute("SELECT * FROM admin_inbox WHERE deleted = 0 ORDER BY id DESC"):
            r = dict(r)
            if r["from_role"] == "student":
                p = conn.execute("SELECT st.first_name || ' ' || st.last_name AS name, COALESCE(c.name, '') AS cls "
                                 "FROM students st LEFT JOIN classes c ON c.id = st.class_id WHERE st.id = ?",
                                 (r["from_id"],)).fetchone()
            else:
                table = "parents" if r["from_role"] == "parent" else "teachers"
                p = conn.execute(f"SELECT first_name || ' ' || last_name AS name, '' AS cls FROM {table} WHERE id = ?",
                                 (r["from_id"],)).fetchone()
            r["name"], r["cls"] = (p["name"], p["cls"]) if p else ("Deleted account", "")
            out.append(r)
        return out
    finally:
        conn.close()


def edit_admin_message(role, person_id, message_id, title, body):
    """The writer changes their message to the School Administration, only before the Admin has read it."""
    title, body = (title or "").strip(), (body or "").strip()
    if not title or not body:
        raise NotAllowed("Please write a subject and a message.")
    if len(title) > 120 or len(body) > 2000:
        raise NotAllowed("The subject can have 120 and the message 2000 characters at most.")

    def action(conn):
        row = conn.execute("SELECT is_read, deleted FROM admin_inbox WHERE id = ? AND from_role = ? AND from_id = ?",
                           (int(message_id), role, int(person_id))).fetchone()
        if row is None or row["deleted"]:
            raise NotAllowed("This message cannot be found.")
        if row["is_read"]:
            raise NotAllowed("The School Administration has already read this message, so it cannot be changed.")
        conn.execute("UPDATE admin_inbox SET title = ?, body = ?, edited_at = ? WHERE id = ?",
                     (title, body, _now(), int(message_id)))
    _run(action)


def delete_admin_message(role, person_id, message_id):
    """The writer deletes their message to the School Administration, only before the Admin has read it."""
    def action(conn):
        row = conn.execute("SELECT is_read, deleted FROM admin_inbox WHERE id = ? AND from_role = ? AND from_id = ?",
                           (int(message_id), role, int(person_id))).fetchone()
        if row is None or row["deleted"]:
            raise NotAllowed("This message cannot be found.")
        if row["is_read"]:
            raise NotAllowed("The School Administration has already read this message, so it cannot be deleted.")
        conn.execute("UPDATE admin_inbox SET deleted = 1 WHERE id = ?", (int(message_id),))
    _run(action)


def linked_answers(kind, item_id):
    """Answers the school sent for one help request ("help") or one message to the Admin ("inbox"). Admin only."""
    _require_host()
    conn = get_conn()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT id, title, body, created_at, sender, sender_role, deleted, edited_at, is_read FROM messages "
            "WHERE related_type = ? "
            "AND related_id = ? AND deleted = 0 ORDER BY id", (kind, int(item_id)))]
    finally:
        conn.close()


def set_inbox_read(message_id, read=True):
    _require_host()

    def action(conn):
        conn.execute("UPDATE admin_inbox SET is_read = ?, read_at = CASE WHEN ? THEN COALESCE(read_at, ?) END "
                     "WHERE id = ?", (int(read), int(read), _now(), int(message_id)))
    _run(action)


def delete_inbox_message(message_id):
    _require_host()

    def action(conn):
        conn.execute("UPDATE admin_inbox SET deleted = 2 WHERE id = ? AND deleted = 0", (int(message_id),))
        log_action(conn, "host", "delete_inbox_message", "message", message_id, "")  # the writer sees "Closed"
    _run(action)


def message_history():
    """One row per message the Admin sent (a message to a class is one row). Newest first."""
    _require_host()
    conn = get_conn()
    rows = conn.execute(
        "SELECT COALESCE(batch_id, 'm' || id) AS batch, MIN(id) AS first_id, MAX(created_at) AS created_at, "
        "title, body, category, priority, MAX(batch_label) AS batch_label, COUNT(*) AS sent, SUM(is_read) AS read, "
        "GROUP_CONCAT(DISTINCT to_role) AS roles, MIN(to_role) AS one_role, MIN(to_id) AS one_id, "
        "MAX(deleted) AS deleted, MAX(edited_at) AS edited_at, MAX(related_type) AS related_type, "
        "MAX(related_id) AS related_id "
        "FROM messages WHERE sender_role = 'admin' GROUP BY batch ORDER BY first_id DESC").fetchall()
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


def related_question(kind, item_id):
    """The question an answer belongs to: a help request ("help") or a message to the Admin ("inbox"). Admin only.
    Returns {"title", "text", "status", "from", "created_at"} or None."""
    _require_host()
    conn = get_conn()
    try:
        if kind == "help":
            r = conn.execute("SELECT title, category, description, status, created_on, cancelled FROM help_requests "
                             "WHERE id = ?", (int(item_id),)).fetchone()
            return r and {"kind": "help", "title": r["title"] or r["category"], "text": r["description"],
                          "status": "cancelled" if r["cancelled"] else r["status"], "created_at": r["created_on"]}
        if kind == "inbox":
            r = conn.execute("SELECT title, body, is_read, deleted, created_at FROM admin_inbox WHERE id = ?",
                             (int(item_id),)).fetchone()
            return r and {"kind": "inbox", "title": r["title"], "text": r["body"],
                          "status": "deleted" if r["deleted"] else "read", "created_at": r["created_at"]}
        return None
    finally:
        conn.close()


def batch_recipients(batch):
    _require_host()
    conn = get_conn()
    where = _batch_where(batch)
    out = []
    for m in conn.execute(f"SELECT to_role, to_id, is_read, read_at FROM messages WHERE {where[0]}", where[1]):
        p = conn.execute(f"SELECT first_name, last_name FROM {ROLE_TABLES[m['to_role']]} WHERE id = ?",
                         (m["to_id"],)).fetchone()
        out.append({"name": f"{p['first_name']} {p['last_name']}" if p else "Deleted account",
                    "role": m["to_role"].title(), "read": bool(m["is_read"]), "read_at": m["read_at"] or ""})
    conn.close()
    return out


def sent_messages(limit=30):
    _require_host()  # 13 Dec QA: Admin only (checked on the server)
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
    _require_host()  # 13 Dec QA: Admin only (checked on the server)
    conn = get_conn()
    rows = conn.execute(
        "SELECT s.id AS survey_id, s.title, COALESCE(s.topic, '') AS topic, COALESCE(sb.name, '') AS subject, "
        "s.status, s.created_at, s.teacher_id, COALESCE(t.first_name || ' ' || t.last_name, '') AS teacher, "
        "COALESCE(t.active, 0) AS teacher_active, COALESCE(s.deadline, '') AS deadline, "
        "(SELECT b.id FROM ai_insights b WHERE b.survey_id = s.id AND b.shared_at IS NOT NULL) AS sent_insight_id, "
        "(SELECT GROUP_CONCAT(c.name, ', ') FROM survey_classes sc JOIN classes c ON c.id = sc.class_id "
        " WHERE sc.survey_id = s.id) AS classes, "
        "(SELECT COUNT(*) FROM responses r WHERE r.survey_id = s.id) AS responses, "
        "a.id AS insight_id, a.created_at AS analysed_at, a.shared_at, a.shared_batch, a.reviewed_at, "
        "(SELECT MAX(b.shared_at) FROM ai_insights b WHERE b.survey_id = s.id) AS last_shared, "
        "(SELECT MIN(m.is_read) FROM messages m WHERE m.batch_id = "
        " (SELECT b.shared_batch FROM ai_insights b WHERE b.survey_id = s.id AND b.shared_at IS NOT NULL "
        "  ORDER BY b.id DESC LIMIT 1)) AS read "
        "FROM surveys s LEFT JOIN subjects sb ON sb.id = s.subject_id LEFT JOIN teachers t ON t.id = s.teacher_id "
        "LEFT JOIN ai_insights a ON a.id = (SELECT MAX(id) FROM ai_insights b WHERE b.survey_id = s.id) "
        "WHERE s.status != 'draft' ORDER BY s.created_at DESC").fetchall()
    conn.close()
    out = []
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    for r in rows:
        r = dict(r)
        r["closed"] = r["status"] == "closed" or (r["status"] == "published" and bool(r["deadline"])
                                                  and r["deadline"] < now)  # only then the report can be sent
        if r["last_shared"]:  # 8 Dec: once sent, the report stays Sent (newer minute-analyses do not reset it)
            r["state"] = "read" if r["read"] else "sent"
        elif r["responses"] < MIN_REPORT:
            r["state"] = "too_few"
        elif not r["insight_id"]:
            r["state"] = "not_analysed"
        elif not r["shared_at"] and r["reviewed_at"]:
            r["state"] = "reviewed"        # the Admin opened and read it, not sent yet
        elif not r["shared_at"]:
            r["state"] = "ready"           # new (or newer) analysis, not read by the Admin yet
        elif r["read"]:
            r["state"] = "read"
        else:
            r["state"] = "sent"
        out.append(r)
    return out


def report_row(survey_id):
    """The Teacher Reports AI record of one survey (the same record the table and the Send button use)."""
    return next((r for r in teacher_report_rows() if r["survey_id"] == survey_id), None)


def mark_report_reviewed(insight_id):
    """The Admin opened the AI report: its status becomes Reviewed (automatic, 8 Dec)."""
    _require_host()

    def action(conn):
        conn.execute("UPDATE ai_insights SET reviewed_at = COALESCE(reviewed_at, ?) WHERE id = ?",
                     (_now(), int(insight_id)))
    _run(action)


def send_teacher_report(survey_id, actor="host"):
    """Sends the newest AI analysis of one survey to the teacher of that survey only (as a notification)."""
    conn = get_conn()
    try:
        r = conn.execute(
            "SELECT s.id, s.title, COALESCE(s.topic, '') AS topic, COALESCE(sb.name, '') AS subject, s.teacher_id, "
            "s.status, COALESCE(s.deadline, '') AS deadline, "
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
    closed = r["status"] == "closed" or (r["status"] == "published" and r["deadline"]
                                         and r["deadline"] < datetime.now().strftime("%Y-%m-%d %H:%M"))
    if not closed:  # 9 Dec: like real survey systems, the teacher gets ONE final report after the survey closes
        raise NotAllowed("Close the survey first, so the teacher gets the final results.")
    if a is None:
        raise NotAllowed("There is no AI analysis for this survey yet. Create it first.")
    conn = get_conn()
    try:
        done = conn.execute("SELECT MAX(shared_at) FROM ai_insights WHERE survey_id = ?", (survey_id,)).fetchone()[0]
    finally:
        conn.close()
    if done:  # 8 Dec: one report per survey; the teacher already has it
        raise NotAllowed(f"You already sent this report to the teacher ({done[:16]}). It cannot be sent again.")
    batch = secrets.token_hex(6)
    title = f"AI report: {r['title']}"
    body = (f"Subject: {r['subject']} · Topic: {r['topic'] or '—'} · Classes: {r['classes'] or '—'} · "
            f"Based on {plural(r['n'], 'anonymous response')}.\n\n{a['text']}\n\n"
            "Your action plan: open Notifications and press the 🎯 Action plan icon of this report. "
            "The numbers are calculated by the app; the AI only explains them and can make mistakes.")

    def action(conn):  # one transaction: the message and the "sent" mark are saved together or not at all
        if conn.execute("SELECT 1 FROM ai_insights WHERE survey_id = ? AND shared_at IS NOT NULL",
                        (survey_id,)).fetchone():
            raise NotAllowed("This report was already sent to the teacher. It cannot be sent again.")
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


# ---- teachers write to the students of their own classes (7 Dec) ----
TEACHER_MESSAGE_CATEGORIES = ["Teacher Message", "Academic Announcement", "Important Notice", "General Message"]


def teacher_send_message(teacher_id, kind, value, title, body, category="Teacher Message"):
    """kind='student' (value = student id) or 'class' (value = class name).
    Checked on the server: the teacher must teach that class."""
    if category not in TEACHER_MESSAGE_CATEGORIES:
        raise NotAllowed("Please choose a category.")
    conn = get_conn()
    try:
        t = conn.execute("SELECT id, first_name || ' ' || last_name AS name FROM teachers WHERE id = ? AND active = 1",
                         (int(teacher_id),)).fetchone()
        if t is None:
            raise NotAllowed("Your account is not active.")
        if kind == "student":
            p = conn.execute("SELECT st.id, st.first_name || ' ' || st.last_name AS name FROM students st "
                             "JOIN teacher_classes tc ON tc.class_id = st.class_id "
                             "WHERE st.id = ? AND st.active = 1 AND tc.teacher_id = ?", (int(value), t["id"])).fetchone()
            if p is None:
                raise NotAllowed("You can only write to students of your own classes.")
            people, label = [("student", p["id"])], p["name"]
        elif kind == "parent":  # 13 Dec: one parent of a student in my classes
            p = conn.execute("SELECT DISTINCT p.id, p.first_name || ' ' || p.last_name AS name FROM parents p "
                             "JOIN parent_children pc ON pc.parent_id = p.id JOIN students st ON st.id = pc.student_id "
                             "JOIN teacher_classes tc ON tc.class_id = st.class_id "
                             "WHERE p.id = ? AND p.active = 1 AND tc.teacher_id = ?", (int(value), t["id"])).fetchone()
            if p is None:
                raise NotAllowed("You can only write to parents of students in your own classes.")
            people, label = [("parent", p["id"])], p["name"]
        elif kind == "class_parents":  # 13 Dec: all parents of one of my classes
            if not conn.execute("SELECT 1 FROM teacher_classes tc JOIN classes c ON c.id = tc.class_id "
                                "WHERE tc.teacher_id = ? AND c.name = ?", (t["id"], value)).fetchone():
                raise NotAllowed("You can only write to the parents of your own classes.")
            people = [("parent", r["id"]) for r in conn.execute(
                "SELECT DISTINCT p.id FROM parents p JOIN parent_children pc ON pc.parent_id = p.id "
                "JOIN students st ON st.id = pc.student_id JOIN classes c ON c.id = st.class_id "
                "WHERE c.name = ? AND p.active = 1", (value,))]
            if not people:
                raise NotAllowed("No parent is linked to this class yet.")
            label = f"Class {value} (parents)"
        elif kind == "class":
            if not conn.execute("SELECT 1 FROM teacher_classes tc JOIN classes c ON c.id = tc.class_id "
                                "WHERE tc.teacher_id = ? AND c.name = ?", (t["id"], value)).fetchone():
                raise NotAllowed("You can only write to your own classes.")
            people = [("student", r["id"]) for r in conn.execute(
                "SELECT st.id FROM students st JOIN classes c ON c.id = st.class_id WHERE c.name = ? AND st.active = 1",
                (value,))]
            label = f"Class {value} (students)"
        else:
            raise NotAllowed("Unknown recipient.")
    finally:
        conn.close()
    return send_messages(people, label, title, body, "General Announcement", "Normal", actor=f"teacher:{t['id']}",
                         sender=(t["name"], "teacher", t["id"]), category_override=category)


# ---- 8 Dec: the teacher's own sent messages (same rule as the Admin: change or delete only until someone reads it) ----
def teacher_sent_messages(teacher_id):
    """One row per message this teacher sent (a message to a class is one row). Only the teacher's own messages."""
    conn = get_conn()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT COALESCE(batch_id, 'm' || id) AS batch, MIN(id) AS id, MAX(created_at) AS created_at, title, body, "
            "category, MAX(batch_label) AS batch_label, COUNT(*) AS sent, SUM(is_read) AS read, "
            "MAX(deleted) AS deleted, MAX(edited_at) AS edited_at, MAX(related_type) AS related_type, "
            "MAX(related_id) AS related_id, MIN(to_id) AS one_id, MIN(to_role) AS to_role FROM messages "
            "WHERE sender_role = 'teacher' AND sender_id = ? "
            "GROUP BY batch ORDER BY id DESC", (int(teacher_id),))]
        for r in rows:  # older messages without a label: the real recipient's name from the database
            if not r["batch_label"]:
                p = conn.execute(f"SELECT first_name || ' ' || last_name AS n FROM {ROLE_TABLES.get(r['to_role'], 'students')} "
                                 "WHERE id = ?", (r["one_id"],)).fetchone()
                r["batch_label"] = p["n"] if p else ""
        return rows
    finally:
        conn.close()


def _teacher_batch(conn, teacher_id, batch):
    where, args = _batch_where(batch)
    where = f"{where} AND sender_role = 'teacher' AND sender_id = ?"
    args = args + (int(teacher_id),)
    if conn.execute(f"SELECT 1 FROM messages WHERE {where} AND deleted = 0", args).fetchone() is None:
        raise NotAllowed("This message cannot be found.")
    return where, args


def teacher_edit_message(teacher_id, batch, title, body):
    """A teacher corrects their own message, only until a student has read it (checked on the server)."""
    title, body = (title or "").strip(), (body or "").strip()
    if not title or not body:
        raise NotAllowed("Please write a subject and a message.")
    if len(title) > 120 or len(body) > 2000:
        raise NotAllowed("The subject can have 120 and the message 2000 characters at most.")

    def action(conn):
        where, args = _teacher_batch(conn, teacher_id, batch)
        _check_unread(conn, where, args)
        conn.execute(f"UPDATE messages SET title = ?, body = ?, edited_at = ? WHERE {where}",
                     (title, body, _now()) + args)
        log_action(conn, f"teacher:{int(teacher_id)}", "edit_message", "batch", batch, "")
    _run(action)


def teacher_delete_message(teacher_id, batch):
    """A teacher deletes their own message, only until a student has read it. Students then see a short note."""
    def action(conn):
        where, args = _teacher_batch(conn, teacher_id, batch)
        _check_unread(conn, where, args)
        conn.execute(f"UPDATE messages SET deleted = 1, edited_at = ? WHERE {where}", (_now(),) + args)
        log_action(conn, f"teacher:{int(teacher_id)}", "delete_message", "batch", batch, "")
    _run(action)


def teacher_help_answers(teacher_id, request_id):
    """The answers to one help request that was sent to THIS teacher (nobody else's)."""
    conn = get_conn()
    try:
        if conn.execute("SELECT 1 FROM help_requests WHERE id = ? AND to_role = 'teacher' AND to_teacher_id = ?",
                        (int(request_id), int(teacher_id))).fetchone() is None:
            raise NotAllowed("This request was not sent to you.")
        return [dict(r) for r in conn.execute(
            "SELECT id, title, body, created_at, sender, sender_role, deleted, edited_at, is_read FROM messages "
            "WHERE related_type = 'help' AND related_id = ? AND deleted = 0 ORDER BY id", (int(request_id),))]
    finally:
        conn.close()


def teacher_admin_answers(teacher_id, inbox_id):
    """The School Administration's answers to one message this teacher wrote to it."""
    conn = get_conn()
    try:
        if conn.execute("SELECT 1 FROM admin_inbox WHERE id = ? AND from_role = 'teacher' AND from_id = ?",
                        (int(inbox_id), int(teacher_id))).fetchone() is None:
            raise NotAllowed("This message is not yours.")
        return [dict(r) for r in conn.execute(
            "SELECT id, title, body, created_at, sender, sender_role, deleted, edited_at, is_read FROM messages "
            "WHERE related_type = 'inbox' AND related_id = ? AND deleted = 0 ORDER BY id", (int(inbox_id),))]
    finally:
        conn.close()


# ---- 13 Dec: parents and teachers write to each other (private: the Admin does not read these) ----
def parent_teachers(parent_id):
    """The active teachers of the classes of this parent's linked children (the only teachers they may write to)."""
    conn = get_conn()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT DISTINCT t.id, t.first_name || ' ' || t.last_name AS name, COALESCE(sb.name, '') AS subject, "
            "c.name AS class FROM parent_children pc JOIN students st ON st.id = pc.student_id "
            "JOIN teacher_classes tc ON tc.class_id = st.class_id JOIN teachers t ON t.id = tc.teacher_id "
            "JOIN classes c ON c.id = st.class_id LEFT JOIN subjects sb ON sb.id = tc.subject_id "
            "WHERE pc.parent_id = ? AND t.active = 1 ORDER BY c.name, sb.name", (int(parent_id),))]
    finally:
        conn.close()


def teacher_parents(teacher_id):
    """Parents of students in this teacher's classes (name and class only)."""
    conn = get_conn()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT DISTINCT p.id, p.first_name || ' ' || p.last_name AS name, c.name AS class "
            "FROM teacher_classes tc JOIN students st ON st.class_id = tc.class_id "
            "JOIN parent_children pc ON pc.student_id = st.id JOIN parents p ON p.id = pc.parent_id "
            "JOIN classes c ON c.id = st.class_id WHERE tc.teacher_id = ? AND p.active = 1 ORDER BY c.name, name",
            (int(teacher_id),))]
    finally:
        conn.close()


def parent_write_teacher(parent_id, teacher_id, title, body):
    """A parent writes to a teacher of their own child's class. Checked on the server."""
    title, body = (title or "").strip(), (body or "").strip()
    if not title or not body:
        raise NotAllowed("Fill the blanks: Subject, Message.")
    if len(title) > 120 or len(body) > 2000:
        raise NotAllowed("The subject can have 120 and the message 2000 characters at most.")
    if not any(t["id"] == int(teacher_id) for t in parent_teachers(parent_id)):
        raise NotAllowed("You can only write to the teachers of your own child's class.")
    conn = get_conn()
    try:
        p = conn.execute("SELECT first_name || ' ' || last_name AS n FROM parents WHERE id = ? AND active = 1",
                         (int(parent_id),)).fetchone()
        t = conn.execute("SELECT first_name || ' ' || last_name AS n FROM teachers WHERE id = ?",
                         (int(teacher_id),)).fetchone()
    finally:
        conn.close()
    if p is None:
        raise NotAllowed("Your account is not active.")

    def action(conn):
        conn.execute("INSERT INTO messages (to_role, to_id, title, body, category, priority, batch_id, batch_label, "
                     "sender, sender_role, sender_id) VALUES ('teacher', ?, ?, ?, 'Parent Message', 'Normal', ?, ?, ?, "
                     "'parent', ?)", (int(teacher_id), title, body, secrets.token_hex(6), t["n"], p["n"], int(parent_id)))
        log_action(conn, f"parent:{int(parent_id)}", "send_message", "teacher", teacher_id, "1 recipient")
    _run(action)


def parent_sent_messages(parent_id):
    """What this parent wrote to teachers (only their own messages)."""
    conn = get_conn()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT id, COALESCE(batch_id, 'm' || id) AS batch, title, body, created_at, is_read, edited_at, deleted, "
            "batch_label FROM messages WHERE sender_role = 'parent' AND sender_id = ? ORDER BY id DESC",
            (int(parent_id),))]
    finally:
        conn.close()


def _parent_own_unread(conn, parent_id, message_id):
    row = conn.execute("SELECT is_read, deleted FROM messages WHERE id = ? AND sender_role = 'parent' AND sender_id = ?",
                       (int(message_id), int(parent_id))).fetchone()
    if row is None or row["deleted"]:
        raise NotAllowed("This message cannot be found.")
    if row["is_read"]:
        raise NotAllowed("The teacher has already read this message, so it can no longer be changed or deleted.")


def parent_edit_message(parent_id, message_id, title, body):
    title, body = (title or "").strip(), (body or "").strip()
    if not title or not body:
        raise NotAllowed("Fill the blanks: Subject, Message.")

    def action(conn):
        _parent_own_unread(conn, parent_id, message_id)
        conn.execute("UPDATE messages SET title = ?, body = ?, edited_at = ? WHERE id = ?",
                     (title, body, _now(), int(message_id)))
    _run(action)


def parent_delete_message(parent_id, message_id):
    def action(conn):
        _parent_own_unread(conn, parent_id, message_id)
        conn.execute("UPDATE messages SET deleted = 1, edited_at = ? WHERE id = ?", (_now(), int(message_id)))
    _run(action)


def hide_received_message(role, person_id, message_id):
    """13 Dec: the recipient deletes a received message from THEIR list (only messages addressed to them)."""
    def action(conn):
        cur = conn.execute("UPDATE messages SET hidden = 1 WHERE id = ? AND to_role = ? AND to_id = ?",
                           (int(message_id), role, int(person_id)))
        if cur.rowcount == 0:
            raise NotAllowed("This message cannot be found.")
    _run(action)
