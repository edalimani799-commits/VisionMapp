"""
VisionMap AI – data for the Student panel (7 Dec).

Every function takes the logged-in student's id and only returns THAT student's data:
their class's surveys, their own completions (never their answers), their own help requests,
password requests and messages. Answers stay anonymous: they are only reachable with the
student's private answer code (see app_pages/student.py).
"""
import json
from datetime import datetime, timedelta

from utils.database import get_conn


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def student_profile(student_id):
    conn = get_conn()
    try:
        r = conn.execute(
            "SELECT st.id, st.first_name, st.last_name, st.username, COALESCE(st.email, '') AS email, "
            "COALESCE(st.gender, '') AS gender, COALESCE(c.name, '') AS class, st.created_at "
            "FROM students st LEFT JOIN classes c ON c.id = st.class_id WHERE st.id = ?", (int(student_id),)).fetchone()
        return dict(r) if r else None
    finally:
        conn.close()


def student_surveys(student_id):
    """Published and archived surveys of the student's CURRENT class, with this student's own status.
    state: done / open / due_soon / overdue (closed without an answer)."""
    now = _now()
    soon = (datetime.now() + timedelta(hours=48)).strftime("%Y-%m-%d %H:%M")
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT s.id AS survey_id, s.title, COALESCE(s.topic, '') AS topic, COALESCE(sb.name, '') AS subject, "
            "COALESCE(t.first_name || ' ' || t.last_name, '') AS teacher, s.status, COALESCE(s.deadline, '') AS deadline, "
            "s.created_at, s.questions, c.name AS class, cp.submitted_at "
            "FROM students st JOIN classes c ON c.id = st.class_id "
            "JOIN survey_classes sc ON sc.class_id = st.class_id JOIN surveys s ON s.id = sc.survey_id "
            "LEFT JOIN subjects sb ON sb.id = s.subject_id LEFT JOIN teachers t ON t.id = s.teacher_id "
            "LEFT JOIN completions cp ON cp.survey_id = s.id AND cp.student_id = st.id "
            "WHERE st.id = ? AND s.status IN ('published', 'archived') ORDER BY s.created_at DESC",
            (int(student_id),)).fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        r = dict(r)
        open_ = r["status"] == "published" and (not r["deadline"] or r["deadline"] >= now)
        if r["submitted_at"]:
            r["state"] = "done"
        elif open_ and r["deadline"] and r["deadline"] <= soon:
            r["state"] = "due_soon"
        elif open_:
            r["state"] = "open"
        else:
            r["state"] = "overdue"
        r["is_open"] = open_
        out.append(r)
    return out


def student_help_requests(student_id):
    """The student's OWN help requests (cancelled ones are hidden) with every answer from the school."""
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT h.id, h.created_on, h.category, h.description, h.status, h.priority, h.updated_at, h.title, "
            "h.to_role, COALESCE(t.first_name || ' ' || t.last_name, '') AS teacher, COALESCE(sb.name, '') AS subject "
            "FROM help_requests h LEFT JOIN subjects sb ON sb.id = h.subject_id "
            "LEFT JOIN teachers t ON t.id = h.to_teacher_id "
            "WHERE h.student_id = ? AND h.cancelled = 0 ORDER BY h.id DESC", (int(student_id),)).fetchall()
        out = []
        for r in rows:
            r = dict(r)
            r["sent_to"] = f"Teacher: {r['teacher']}" if r["to_role"] == "teacher" else "School Administrator"
            r["title"] = r["title"] or r["category"]
            r["responses"] = [dict(m) for m in conn.execute(
                "SELECT id, title, body, created_at, sender, sender_role, edited_at, deleted, category FROM messages "
                "WHERE to_role = 'student' "
                "AND to_id = ? AND related_type = 'help' AND related_id = ? ORDER BY id", (int(student_id), r["id"]))]
            r["response"] = r["responses"][-1] if r["responses"] else None
            out.append(r)
        # 8 Dec: older answers were sent as "Help Request Response" without a link to the request.
        # Such an answer belongs to the newest request to the same side (Admin) made before the answer.
        loose = conn.execute("SELECT id, title, body, created_at, sender, sender_role, edited_at, deleted, category "
                             "FROM messages "
                             "WHERE to_role = 'student' AND to_id = ? AND category = 'Help Request Response' "
                             "AND related_type IS NULL ORDER BY id", (int(student_id),)).fetchall()
        for m in loose:
            m = dict(m)
            side = "teacher" if m["sender_role"] == "teacher" else "admin"
            before = [r for r in out if r["to_role"] == side and str(r["created_on"])[:16] <= m["created_at"][:16]]
            if before:
                h = max(before, key=lambda r: (str(r["created_on"])[:16], r["id"]))
                h["responses"].append(m)
                h["responses"].sort(key=lambda x: x["created_at"])
                h["response"] = h["responses"][-1]
        for r in out:
            r["response_ids"] = [x.get("id") for x in r["responses"]]
        return out
    finally:
        conn.close()


def student_password_requests(username):
    conn = get_conn()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT id, created_at, status, updated_at FROM password_requests WHERE role = 'student' AND username = ? "
            "ORDER BY id DESC", (username,))]
    finally:
        conn.close()


# ---- notifications: events from the database + messages; read state kept per student ----
def _read_key(student_id):
    return f"student_notif_read_{int(student_id)}"


def read_notifications(student_id):
    conn = get_conn()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (_read_key(student_id),)).fetchone()
        return set(json.loads(row["value"])) if row else set()
    except ValueError:
        return set()
    finally:
        conn.close()


def mark_notifications_read(student_id, keys):
    """Remembers which notifications this student has read (kept in the database, survives a refresh)."""
    seen = read_notifications(student_id) | set(keys)
    conn = get_conn()
    try:
        with conn:
            conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET "
                         "value = excluded.value", (_read_key(student_id), json.dumps(sorted(seen)[-500:])))
    finally:
        conn.close()


def student_notifications(student_id, username, surveys, messages):
    """Events for this student, newest first: (key, when, category, title, text, icon, read)."""
    now = datetime.now()
    week_ago = (now - timedelta(days=7)).strftime("%Y-%m-%d")
    items = []
    for s in surveys:
        if s["created_at"][:10] >= week_ago:
            items.append((f"new_{s['survey_id']}", s["created_at"], "New survey", f"New survey: {s['title']}",
                          f"{s['subject']} · {s['teacher'] or 'School'} sent you a new survey.", "clipboard"))
        if s["state"] == "due_soon":
            items.append((f"due_{s['survey_id']}", (now - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M"),
                          "Deadline", f"Closes soon: {s['title']}",
                          f"This survey closes on {s['deadline']}. Answer it before then.", "clock"))
    for h in student_help_requests(student_id):
        if h["status"] != "new" and h["updated_at"]:
            items.append((f"help_{h['id']}_{h['status']}", h["updated_at"], "Help request",
                          f"Your help request is now {h['status'].replace('_', ' ')}",
                          f"{h['category']}: {h['description'][:80]}", "help"))
    for p in student_password_requests(username):
        if p["status"] != "pending" and p["updated_at"]:
            text = {"approved": "A new password was made. Collect it from the school administrator.",
                    "completed": "Your password request is completed.",
                    "rejected": "Your password request was not accepted. Please contact the school."}[p["status"]]
            items.append((f"pw_{p['id']}_{p['status']}", p["updated_at"], "Password request",
                          f"Password request {p['status']}", text, "key"))
    for m in messages:
        items.append((f"msg_{m['id']}", m["created_at"], m.get("category") or "Message", m["title"],
                      m["body"][:120], "message"))
    seen = read_notifications(student_id)
    out = []
    for key, when, cat, title, text, icon in items:
        read = (key in seen) if not key.startswith("msg_") else \
            bool(next(m["is_read"] for m in messages if f"msg_{m['id']}" == key))
        out.append({"key": key, "when": str(when)[:16], "category": cat, "title": title, "text": text,
                    "icon": icon, "read": read})
    return sorted(out, key=lambda n: n["when"], reverse=True)
