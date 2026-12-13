import json
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta

import pandas as pd

from utils.styles import plural

from utils.auth import check_password, hash_password, new_password
from utils.config import (
    CLASSES, COMPLETION_COLS, COMPLETIONS_FILE, HELP_FILE, QUESTION_BANK, RESPONSES_FILE,
    STUDENTS_FILE, STUDENT_COLS, SURVEYS_FILE, TEACHERS_FILE, TEACHER_COLS,
)
from utils.database import get_conn, init_db, log_action
from utils.secret_box import lock, unlock

init_db()  # makes sure data/visionmap.db and all tables exist

ANSWER_KEYS = list(QUESTION_BANK.keys())


class AlreadySubmitted(Exception):
    """Raised when a student tries to submit the same survey a second time."""


class SurveyNotAvailable(Exception):
    """Raised when a survey is closed, not published or not for this student's class."""


def require_host():
    """Server-side check (8 Dec): only a logged-in Admin session may change surveys. Streamlit keeps session_state on
    the server, so a student or teacher session can never pass this."""
    try:
        import streamlit as _st
        ok = bool(_st.session_state.get("host_ok"))
    except Exception:
        ok = False
    if not ok:
        raise NotAllowed("Only the School Administration can do this.")


class SurveyChanged(SurveyNotAvailable):
    """Raised when the school changed the questions while the student was answering (8 Dec)."""


class NotAllowed(Exception):
    """Raised when a Host action is not allowed in the survey's current state."""


# =====================================================================
#  READING: every table is returned as a pandas table with the same
#  columns the pages used with the old CSV files (+ a hidden "_id").
# =====================================================================
LOAD_SQL = {
    TEACHERS_FILE: """
        SELECT t.id AS _id, t.first_name, t.last_name, COALESCE(s.name, '') AS subject,
               COALESCE(t.email, '') AS email, COALESCE(t.username, '') AS username,
               COALESCE(t.password_hash, '') AS password,
               CASE t.active WHEN 1 THEN 'yes' ELSE 'no' END AS active, t.session_version
        FROM teachers t LEFT JOIN subjects s ON s.id = t.subject_id ORDER BY t.id""",
    STUDENTS_FILE: """
        SELECT st.id AS _id, st.first_name, st.last_name, COALESCE(c.name, '') AS class,
               COALESCE(st.gender, '') AS gender, COALESCE(st.email, '') AS email,
               COALESCE(st.username, '') AS username, COALESCE(st.password_hash, '') AS password,
               CASE st.active WHEN 1 THEN 'yes' ELSE 'no' END AS active, st.session_version
        FROM students st LEFT JOIN classes c ON c.id = st.class_id ORDER BY st.id""",
    SURVEYS_FILE: """
        SELECT sv.id AS survey_id, sv.title, COALESCE(sb.name, '') AS subject,
               COALESCE(t.first_name || ' ' || t.last_name, '') AS teacher,
               COALESCE(sv.topic, '') AS topic, sv.created_at AS created,
               COALESCE((SELECT GROUP_CONCAT(name, ',') FROM
                   (SELECT c.name FROM survey_classes sc JOIN classes c ON c.id = sc.class_id
                    WHERE sc.survey_id = sv.id ORDER BY c.name)), '') AS classes,
               COALESCE(sv.questions, '') AS questions, sv.status, COALESCE(sv.deadline, '') AS deadline
        FROM surveys sv LEFT JOIN subjects sb ON sb.id = sv.subject_id
        LEFT JOIN teachers t ON t.id = sv.teacher_id ORDER BY sv.created_at""",
    COMPLETIONS_FILE: """
        SELECT cp.id AS _id, cp.submitted_at AS timestamp,
               CASE WHEN st.id IS NULL THEN ''
                    ELSE st.first_name || ' ' || st.last_name || ' (' || COALESCE(sc.name, '') || ')' END AS student,
               COALESCE(c.name, '') AS class, COALESCE(sb.name, '') AS subject,
               COALESCE(cp.survey_id, '') AS survey_id
        FROM completions cp LEFT JOIN students st ON st.id = cp.student_id
        LEFT JOIN classes sc ON sc.id = st.class_id
        LEFT JOIN classes c ON c.id = cp.class_id LEFT JOIN subjects sb ON sb.id = cp.subject_id
        ORDER BY cp.submitted_at""",
    HELP_FILE: """
        SELECT h.id AS _id, h.created_on AS date,
               st.first_name || ' ' || st.last_name || ' (' || COALESCE(sc.name, '') || ')' AS student,
               COALESCE(c.name, '') AS class, COALESCE(sb.name, '') AS subject, h.status
        FROM help_requests h JOIN students st ON st.id = h.student_id
        LEFT JOIN classes sc ON sc.id = st.class_id
        LEFT JOIN classes c ON c.id = h.class_id LEFT JOIN subjects sb ON sb.id = h.subject_id
        WHERE h.to_role = 'admin' AND h.cancelled = 0
        ORDER BY h.id""",
    RESPONSES_FILE: """
        SELECT r.id AS _id, r.answered_on AS timestamp, COALESCE(c.name, '') AS class, '' AS student,
               COALESCE(sb.name, '') AS subject, COALESCE(t.first_name || ' ' || t.last_name, '') AS teacher,
               COALESCE(r.survey_id, '') AS survey_id, COALESCE(r.code_hash, '') AS code, r.answers
        FROM responses r LEFT JOIN classes c ON c.id = r.class_id
        LEFT JOIN subjects sb ON sb.id = r.subject_id LEFT JOIN teachers t ON t.id = r.teacher_id""",
}


def load_data(path, columns):
    """Reads one table from the database (old CSV path names are still used as names)."""
    if path in LOAD_SQL:
        conn = get_conn()
        df = pd.read_sql_query(LOAD_SQL[path], conn)
        conn.close()
        if path == RESPONSES_FILE:
            answers = pd.DataFrame([json.loads(a or "{}") for a in df["answers"]], index=df.index)
            df = pd.concat([df.drop(columns=["answers"]), answers], axis=1)
        df = df.astype(str).replace({"None": "", "nan": ""})
    elif os.path.exists(path) and os.path.getsize(path) > 0:
        df = pd.read_csv(path, dtype=str).fillna("")
    else:
        df = pd.DataFrame(columns=columns)
    for col in columns:
        if col not in df.columns:
            df[col] = ""
    return df


# =====================================================================
#  WRITING
# =====================================================================
def _ids(conn, table):
    return {r["name"]: r["id"] for r in conn.execute(f"SELECT id, name FROM {table}")}


def _get_or_add(conn, table, name):
    if not name:
        return None
    row = conn.execute(f"SELECT id FROM {table} WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    return conn.execute(f"INSERT INTO {table} (name) VALUES (?)", (name,)).lastrowid


def _teacher_ids(conn):
    return {f"{r['first_name']} {r['last_name']}": r["id"]
            for r in conn.execute("SELECT id, first_name, last_name FROM teachers")}


def _student_ids(conn):
    return {f"{r['first_name']} {r['last_name']} ({r['cls']})": r["id"] for r in conn.execute(
        "SELECT st.id, st.first_name, st.last_name, COALESCE(c.name, '') AS cls "
        "FROM students st LEFT JOIN classes c ON c.id = st.class_id")}


def _rows(df):
    df = df.copy()
    if "_id" not in df.columns:
        df["_id"] = ""
    return df.fillna("").astype(str).replace({"nan": "", "None": ""}).to_dict("records")


def _save_people(conn, df, table):
    """Teachers or students: update changed rows, add new rows, remove rows that are gone."""
    is_teacher = table == "teachers"
    kept = set()
    for r in _rows(df):
        active = 0 if r.get("active") == "no" else 1
        group = (_get_or_add(conn, "subjects", r.get("subject", "")) if is_teacher
                 else _get_or_add(conn, "classes", r.get("class", "")))
        group_col = "subject_id" if is_teacher else "class_id"
        email = r.get("email", "") if is_teacher else None
        if is_teacher:
            extra = {"email": email}
        else:
            extra = {"gender": r.get("gender", "") or None, "email": r.get("email", "") or None}
        if r["_id"]:
            pid = int(r["_id"])
            old = conn.execute(f"SELECT password_hash, {group_col} AS g FROM {table} WHERE id = ?",
                               (pid,)).fetchone()
            if old is None:
                continue
            new_pw = r.get("password", "") or None
            bump = 1 if (old["password_hash"] or None) != new_pw else 0  # new password = old logins end
            conn.execute(
                f"UPDATE {table} SET first_name = ?, last_name = ?, {group_col} = ?, username = ?, "
                f"password_hash = ?, active = ?, session_version = session_version + ?"
                + "".join(f", {c} = ?" for c in extra) + " WHERE id = ?",
                (r["first_name"], r["last_name"], group, r.get("username", "") or None, new_pw, active, bump)
                + tuple(extra.values()) + (pid,))
            if is_teacher and old["g"] != group:
                conn.execute("DELETE FROM teacher_classes WHERE teacher_id = ?", (pid,))
                _assign_all_classes(conn, pid, group)
        else:
            cols = ["first_name", "last_name", group_col, "username", "password_hash", "active"]
            vals = [r["first_name"], r["last_name"], group, r.get("username", "") or None,
                    r.get("password", "") or None, active]
            cols += list(extra)
            vals += list(extra.values())
            pid = conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                               vals).lastrowid
            if is_teacher:
                _assign_all_classes(conn, pid, group)
        kept.add(pid)
    for row in conn.execute(f"SELECT id FROM {table}").fetchall():
        if row["id"] not in kept:
            conn.execute(f"DELETE FROM {table} WHERE id = ?", (row["id"],))
    _tidy_identity(conn, table)


# ---------------------------------------------------------------------
#  Tidy names and emails (runs after every add / edit of a person)
# ---------------------------------------------------------------------
_DEMO_WORD = {"students": "Student", "teachers": "Teacher", "parents": "Parent"}


def _tidy_identity(conn, table):
    """Keeps the demo list neat, automatically:
    - an email is always saved without spaces and in small letters;
    - a name with the word "demo" in it (e.g. "Teacher Demo5") becomes "Teacher 4 Demo",
      using the next free number;
    - an EMPTY email gets a demo email like teacher4@example.com.
    An email the Admin typed is never replaced (teachers need their real email for reports)."""
    word = _DEMO_WORD[table]
    pattern = re.compile(rf"^{word} (\d+)$")
    rows = conn.execute(f"SELECT id, first_name, last_name, COALESCE(email, '') AS email FROM {table} "
                        "ORDER BY id").fetchall()
    used_names = {int(m.group(1)) for r in rows
                  if r["last_name"] == "Demo" and (m := pattern.match(r["first_name"] or ""))}
    used_mails = {r["email"].strip().lower() for r in rows}

    def free(used, start=1):
        n = start
        while n in used:
            n += 1
        return n

    for r in rows:
        first, last, email = r["first_name"] or "", r["last_name"] or "", r["email"].strip().lower()
        m = pattern.match(first)
        number = int(m.group(1)) if (m and last == "Demo") else None
        if number is None and "demo" in f"{first} {last}".lower():
            number = free(used_names)
            used_names.add(number)
            first, last = f"{word} {number}", "Demo"
        if not email:
            mail_numbers = {int(x[len(word):-len("@example.com")]) for x in used_mails
                            if re.match(rf"^{word.lower()}\d+@example\.com$", x)}
            n = number if number is not None else free(used_names | mail_numbers)
            while f"{word.lower()}{n}@example.com" in used_mails:
                n += 1
            used_names.add(n)
            email = f"{word.lower()}{n}@example.com"
            used_mails.add(email)
        if (first, last, email) != (r["first_name"], r["last_name"], r["email"]):
            conn.execute(f"UPDATE {table} SET first_name = ?, last_name = ?, email = ? WHERE id = ?",
                         (first, last, email, r["id"]))


def _assign_all_classes(conn, teacher_id, subject_id):
    """For now a teacher teaches their subject in every class (same as before)."""
    if subject_id is None:
        return
    for cid in _ids(conn, "classes").values():
        conn.execute("INSERT OR IGNORE INTO teacher_classes VALUES (?, ?, ?)", (teacher_id, cid, subject_id))


def _save_surveys(conn, df):
    teachers = _teacher_ids(conn)
    for r in _rows(df):
        status = r.get("status") if r.get("status") in ("draft", "published", "closed", "archived") else "draft"
        conn.execute(
            "INSERT INTO surveys (id, title, subject_id, teacher_id, topic, questions, status, deadline, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET title = excluded.title, "
            "subject_id = excluded.subject_id, teacher_id = excluded.teacher_id, topic = excluded.topic, "
            "questions = excluded.questions, status = excluded.status, deadline = excluded.deadline",
            (r["survey_id"], r["title"], _get_or_add(conn, "subjects", r.get("subject", "")),
             teachers.get(r.get("teacher", "")), r.get("topic", ""), r.get("questions", ""), status,
             r.get("deadline", "") or None, r.get("created", "") or datetime.now().strftime("%Y-%m-%d %H:%M")))
        conn.execute("DELETE FROM survey_classes WHERE survey_id = ?", (r["survey_id"],))
        for c in [c for c in r.get("classes", "").split(",") if c]:
            conn.execute("INSERT OR IGNORE INTO survey_classes VALUES (?, ?)",
                         (r["survey_id"], _get_or_add(conn, "classes", c)))


def _save_completions(conn, df):
    students = _student_ids(conn)
    for r in _rows(df):
        if r["_id"]:
            continue  # already in the database
        conn.execute(
            "INSERT INTO completions (survey_id, student_id, class_id, subject_id, submitted_at) VALUES (?, ?, ?, ?, ?)",
            (r.get("survey_id", "") or None, students.get(r.get("student", "")),
             _get_or_add(conn, "classes", r.get("class", "")), _get_or_add(conn, "subjects", r.get("subject", "")),
             r.get("timestamp", "") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")))


def _new_response_id(conn):
    """Random ids, so the order of responses can never be matched to the order of completions."""
    while True:
        rid = secrets.randbits(62)
        if not conn.execute("SELECT 1 FROM responses WHERE id = ?", (rid,)).fetchone():
            return rid


def week_start(day):
    """8 Dec: an anonymous answer keeps only the Monday of its week, never the exact day (so it can never be
    matched with the time a student submitted)."""
    try:
        d = datetime.strptime(str(day)[:10], "%Y-%m-%d")
    except ValueError:
        d = datetime.now()
    return (d - timedelta(days=d.weekday())).strftime("%Y-%m-%d")


def _insert_response(conn, survey_id, class_id, subject_id, teacher_id, day, code_hash, answers):
    day = week_start(day)
    conn.execute(
        "INSERT INTO responses (id, survey_id, class_id, subject_id, teacher_id, answered_on, code_hash, answers) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (_new_response_id(conn), survey_id or None, class_id, subject_id, teacher_id, day,
         code_hash or None, json.dumps(answers)))


def _save_responses(conn, df):
    teachers = _teacher_ids(conn)
    old = {str(r["id"]): r["answers"] for r in conn.execute("SELECT id, answers FROM responses")}
    for r in _rows(df):
        answers = {k: r[k] for k in QUESTION_BANK if r.get(k, "") != ""}  # also the Admin's own questions
        if r["_id"]:
            if r["_id"] in old and json.loads(old[r["_id"]]) != answers:
                conn.execute("UPDATE responses SET answers = ? WHERE id = ?", (json.dumps(answers), int(r["_id"])))
        else:
            _insert_response(conn, r.get("survey_id", ""), _get_or_add(conn, "classes", r.get("class", "")),
                             _get_or_add(conn, "subjects", r.get("subject", "")),
                             teachers.get(r.get("teacher", "")), r.get("timestamp", "")[:10],
                             r.get("code", ""), answers)


def _save_help(conn, df):
    students = _student_ids(conn)
    for r in _rows(df):
        status = r.get("status") if r.get("status") in ("new", "in_progress", "waiting", "resolved", "closed") else "new"
        if r["_id"]:
            conn.execute("UPDATE help_requests SET status = ? WHERE id = ?", (status, int(r["_id"])))
        elif students.get(r.get("student", "")):
            conn.execute(
                "INSERT INTO help_requests (student_id, class_id, subject_id, created_on, status) VALUES (?, ?, ?, ?, ?)",
                (students[r["student"]], _get_or_add(conn, "classes", r.get("class", "")),
                 _get_or_add(conn, "subjects", r.get("subject", "")), r.get("date", ""), status))


SAVERS = {
    TEACHERS_FILE: lambda conn, df: _save_people(conn, df, "teachers"),
    STUDENTS_FILE: lambda conn, df: _save_people(conn, df, "students"),
    SURVEYS_FILE: _save_surveys,
    COMPLETIONS_FILE: _save_completions,
    RESPONSES_FILE: _save_responses,
    HELP_FILE: _save_help,
}


def save_data(df, path):
    """Saves a table into the database. Everything is saved together or not at all."""
    if path not in SAVERS:
        df.to_csv(path, index=False)
        return
    conn = get_conn()
    try:
        with conn:
            SAVERS[path](conn, df)
    finally:
        conn.close()


# =====================================================================
#  STUDENT ACTIONS (checked on the server every time)
# =====================================================================
def _open_survey_for(conn, student_id, survey_id, now_s):
    """Returns the survey row if this student may answer it right now, otherwise raises."""
    row = conn.execute(
        "SELECT sv.*, st.class_id AS student_class FROM surveys sv, students st "
        "WHERE sv.id = ? AND st.id = ? AND st.active = 1", (survey_id, student_id)).fetchone()
    if row is None or row["status"] != "published":
        raise SurveyNotAvailable("Survey not found.")
    if not conn.execute("SELECT 1 FROM survey_classes WHERE survey_id = ? AND class_id = ?",
                        (survey_id, row["student_class"])).fetchone():
        raise SurveyNotAvailable("This survey is no longer assigned to your class.")
    if row["deadline"] and now_s > row["deadline"]:
        raise SurveyNotAvailable("This survey is closed. You can no longer submit a response.")
    return row


def submit_survey(username, survey_id, answers, wants_help, code_hash, seen_questions=None):
    """Saves one survey submission: who answered (completions), what was answered (responses)
    and an optional help request. All three are saved together, or nothing is saved.
    seen_questions: the question list the student had on screen. If the school changed the questions in the
    meantime (other questions, or another order), nothing is saved and SurveyChanged is raised."""
    now = datetime.now()
    conn = get_conn()
    try:
        with conn:
            me = conn.execute("SELECT id, class_id FROM students WHERE username = ? AND active = 1",
                              (username,)).fetchone()
            if me is None:
                raise SurveyNotAvailable("Your account is not active.")
            sv = _open_survey_for(conn, me["id"], survey_id, now.strftime("%Y-%m-%d %H:%M"))
            if seen_questions is not None and str(seen_questions) != str(sv["questions"]):
                raise SurveyChanged("The school changed this survey while you were answering. "
                                    "Please check the questions again.")
            try:
                conn.execute(
                    "INSERT INTO completions (survey_id, student_id, class_id, subject_id, submitted_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (survey_id, me["id"], me["class_id"], sv["subject_id"], now.strftime("%Y-%m-%d %H:%M:%S")))
            except sqlite3.IntegrityError:
                raise AlreadySubmitted("You have already submitted this survey.")
            clean = {k: str(v).strip() for k, v in answers.items() if k in QUESTION_BANK and v not in (None, "")}
            _insert_response(conn, survey_id, me["class_id"], sv["subject_id"], sv["teacher_id"],
                             now.strftime("%Y-%m-%d"), code_hash, clean)
            if wants_help:
                conn.execute(
                    "INSERT INTO help_requests (student_id, class_id, subject_id, survey_id, created_on) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (me["id"], me["class_id"], sv["subject_id"], survey_id, now.strftime("%Y-%m-%d")))
    finally:
        conn.close()


def check_answer_code(code_hash, survey_id):
    """Server-side check before the Edit window opens (8 Dec): the code must belong to THIS survey and the survey must
    still be open. Returns nothing; raises SurveyNotAvailable otherwise. The old answers are never returned."""
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M")
    conn = get_conn()
    try:
        row = conn.execute("SELECT sv.status, sv.deadline FROM responses r JOIN surveys sv ON sv.id = r.survey_id "
                           "WHERE r.code_hash = ? AND r.survey_id = ?", (code_hash, survey_id)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise SurveyNotAvailable("This code does not belong to this survey. Please check it and try again.")
    if row["status"] != "published" or (row["deadline"] and now_s > row["deadline"]):
        raise SurveyNotAvailable("This survey is closed, so your answers can no longer be changed.")


def update_answers(code_hash, answers, survey_id=None):
    """Changes the answers that belong to a private answer code, only while the survey is open.
    With survey_id the code must also belong to that survey (the Edit icon of one survey)."""
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M")
    conn = get_conn()
    try:
        with conn:
            row = conn.execute(
                "SELECT r.id, r.survey_id, sv.status, sv.deadline FROM responses r JOIN surveys sv ON sv.id = r.survey_id "
                "WHERE r.code_hash = ?", (code_hash,)).fetchone()
            if row is None or (survey_id is not None and row["survey_id"] != survey_id):
                raise SurveyNotAvailable("No answers found for this code.")
            if row["status"] != "published" or (row["deadline"] and now_s > row["deadline"]):
                raise SurveyNotAvailable("This survey is closed, so your answers can no longer be changed.")
            clean = {k: str(v).strip() for k, v in answers.items() if k in QUESTION_BANK and v not in (None, "")}
            conn.execute("UPDATE responses SET answers = ? WHERE id = ?", (json.dumps(clean), row["id"]))
    finally:
        conn.close()


def student_theme(student_id):
    """'light' or 'dark': the student's own choice."""
    conn = get_conn()
    try:
        row = conn.execute("SELECT theme FROM students WHERE id = ?", (int(student_id),)).fetchone()
        return (row["theme"] if row else "light") or "light"
    finally:
        conn.close()


def set_student_theme(student_id, theme):
    """Saves the logged-in student's own Light / Dark mode choice (the panel passes the student's own id)."""
    if theme not in ("light", "dark"):
        raise NotAllowed("Unknown theme.")

    def action(conn):
        conn.execute("UPDATE students SET theme = ? WHERE id = ?", (theme, int(student_id)))
    _run(action)


def teacher_theme(teacher_id):
    """'light' or 'dark': the teacher's own choice (8 Dec)."""
    conn = get_conn()
    try:
        row = conn.execute("SELECT theme FROM teachers WHERE id = ?", (int(teacher_id),)).fetchone()
        return (row["theme"] if row else "light") or "light"
    finally:
        conn.close()


def parent_theme(parent_id):
    conn = get_conn()
    try:
        row = conn.execute("SELECT theme FROM parents WHERE id = ?", (int(parent_id),)).fetchone()
        return (row["theme"] if row else "light") or "light"
    finally:
        conn.close()


def set_parent_theme(parent_id, theme):
    if theme not in ("light", "dark"):
        raise NotAllowed("Unknown theme.")

    def action(conn):
        conn.execute("UPDATE parents SET theme = ? WHERE id = ?", (theme, int(parent_id)))
    _run(action)


def set_teacher_theme(teacher_id, theme):
    if theme not in ("light", "dark"):
        raise NotAllowed("Unknown theme.")

    def action(conn):
        conn.execute("UPDATE teachers SET theme = ? WHERE id = ?", (theme, int(teacher_id)))
    _run(action)


def session_ok(row, saved_version):
    """A login stays valid only while the account is active and the password was not changed."""
    return row.get("active", "yes") != "no" and str(row.get("session_version", "")) == str(saved_version)


def load_demo_data():
    """DEMO ONLY: generic sample people (Teacher 1 Demo, Student 1 Demo ...)."""
    teachers = pd.DataFrame([
        {"first_name": "Teacher 1", "last_name": "Demo", "subject": "Turkish", "email": "teacher1@example.com"},
        {"first_name": "Teacher 2", "last_name": "Demo", "subject": "Mathematics", "email": "teacher2@example.com"},
        {"first_name": "Teacher 3", "last_name": "Demo", "subject": "English", "email": "teacher3@example.com"},
    ])
    rows = []
    for ci, c in enumerate(CLASSES):
        for i in range(10):
            n = ci * 10 + i + 1
            rows.append({"first_name": f"Student {n}", "last_name": "Demo", "class": c,
                         "gender": "Female" if n % 2 else "Male"})
    save_data(teachers, TEACHERS_FILE)
    save_data(pd.DataFrame(rows), STUDENTS_FILE)


def make_username(first, last, taken):
    """Creates a username like ali.demir, adds a number if it is already used."""
    base = f"{first}.{last}".lower().replace(" ", "")
    name = base
    counter = 2
    while name in taken:
        name = f"{base}{counter}"
        counter += 1
    return name


def create_logins(df, path, columns, reset=False):
    """Gives a username and password to everyone who does not have one yet.
    With reset=True, everyone gets a new password (usernames stay the same).
    Returns the new logins. They are NOT saved in any file: the Host downloads them once."""
    taken = set(df["username"].tolist())
    new_logins = []
    for i, row in df.iterrows():
        if row["username"] and not reset:
            continue
        username = row["username"]
        if not username:
            username = make_username(row["first_name"], row["last_name"], taken)
            taken.add(username)
        password = new_password()
        df.at[i, "username"] = username
        df.at[i, "password"] = hash_password(password)
        new_logins.append({"name": f"{row['first_name']} {row['last_name']}",
                           "username": username, "password": password})
    save_data(df, path)
    _keep_secrets("teachers" if path == TEACHERS_FILE else "students",
                  [(x["username"], x["password"]) for x in new_logins])
    return pd.DataFrame(new_logins)


def _keep_secrets(table, pairs):
    """Stores the encrypted copy of new passwords (nothing is stored if the safe is not set up)."""
    conn = get_conn()
    with conn:
        for username, password in pairs:
            conn.execute(f"UPDATE {table} SET password_secret = ? WHERE username = ?", (lock(password), username))
    conn.close()


def saved_passwords(table, log=True, actor="host"):
    """{id: password} for the Admin's password safe. Opening the safe goes into the audit log."""
    require_host()  # 8 Dec: Admin only, checked on the server
    assert table in ("students", "teachers", "parents")
    conn = get_conn()
    with conn:
        rows = conn.execute(f"SELECT id, password_secret FROM {table}").fetchall()
        if log:
            log_action(conn, actor, "view_passwords", table[:-1], "", f"{plural(len(rows), 'account')}")
    conn.close()
    return {str(r["id"]): unlock(r["password_secret"]) for r in rows}


# =====================================================================
#  SURVEY MANAGEMENT (Host). Every action is checked here on the server
#  and written to the audit log.
# =====================================================================
def _now_s():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def survey_state(row, now_s=None):
    """draft / open / closed / archived (closed = published but the deadline has passed)."""
    now_s = now_s or _now_s()
    status = row["status"]
    if status == "published":
        return "closed" if row["deadline"] and now_s > row["deadline"] else "open"
    return status if status in ("draft", "archived") else "draft"


def teacher_students(teacher_id, class_name=None):
    """9 Dec: the students of the classes assigned to THIS teacher (read-only list). Checked on the server.
    Only id, first and last name, gender, class and account status are returned: never email, username,
    password, parents, survey participation, answers or help requests."""
    conn = get_conn()
    try:
        mine = [r["name"] for r in conn.execute(
            "SELECT DISTINCT c.name FROM teacher_classes tc JOIN classes c ON c.id = tc.class_id "
            "JOIN teachers t ON t.id = tc.teacher_id WHERE tc.teacher_id = ? AND t.active = 1 ORDER BY c.name",
            (int(teacher_id),))]
        if class_name is not None and class_name not in mine:
            raise NotAllowed("You can only see the students of your own classes.")
        wanted = [class_name] if class_name else mine
        if not wanted:
            return []
        marks = ",".join("?" * len(wanted))
        return [dict(r) for r in conn.execute(
            "SELECT st.id, st.first_name, st.last_name, COALESCE(st.gender, '') AS gender, c.name AS class, "
            f"CASE WHEN st.active = 1 THEN 'Active' ELSE 'Inactive' END AS status FROM students st "
            f"JOIN classes c ON c.id = st.class_id WHERE c.name IN ({marks}) "
            "ORDER BY c.name, st.last_name, st.first_name", wanted)]
    finally:
        conn.close()


def survey_assigned_dates():
    """{survey_id: the date it was published (assigned to classes), or the date it was created for older surveys}"""
    conn = get_conn()
    try:
        return {r["id"]: (r["published_at"] or r["created_at"] or "")[:16]
                for r in conn.execute("SELECT id, published_at, created_at FROM surveys")}
    finally:
        conn.close()


def survey_response_counts():
    """{survey_id: number of students who submitted it}"""
    conn = get_conn()
    counts = {r["survey_id"]: r["n"] for r in conn.execute(
        "SELECT survey_id, COUNT(*) AS n FROM completions WHERE survey_id IS NOT NULL GROUP BY survey_id")}
    conn.close()
    return counts


def _survey(conn, survey_id):
    row = conn.execute("SELECT * FROM surveys WHERE id = ?", (survey_id,)).fetchone()
    if row is None:
        raise NotAllowed("Survey not found.")
    return row


def _answers_count(conn, survey_id):
    return conn.execute("SELECT COUNT(*) FROM completions WHERE survey_id = ?", (survey_id,)).fetchone()[0]


def _check_future(deadline):
    if not deadline or deadline <= _now_s():
        raise NotAllowed("The deadline must be in the future.")


def _run(action):
    conn = get_conn()
    try:
        with conn:
            return action(conn)
    finally:
        conn.close()


def publish_survey(survey_id, new_deadline=None, actor="host"):
    require_host()
    def action(conn):
        if new_deadline:
            conn.execute("UPDATE surveys SET deadline = ? WHERE id = ?", (new_deadline, survey_id))
        sv = _survey(conn, survey_id)
        if sv["status"] != "draft":
            raise NotAllowed("Only draft surveys can be published.")
        if not [q for q in (sv["questions"] or "").split(",") if q in QUESTION_BANK]:
            raise NotAllowed("This survey has no questions. Edit it and add questions first.")
        if not conn.execute("SELECT 1 FROM survey_classes WHERE survey_id = ?", (survey_id,)).fetchone():
            raise NotAllowed("This survey is not sent to any class. Edit it and choose classes first.")
        _check_future(sv["deadline"])
        conn.execute("UPDATE surveys SET status = 'published', closed_at = NULL, "
                     "published_at = COALESCE(published_at, ?) WHERE id = ?",
                     (datetime.now().strftime("%Y-%m-%d %H:%M"), survey_id))  # the date it was assigned
        log_action(conn, actor, "publish_survey", "survey", survey_id, sv["title"])
    _run(action)


def close_survey(survey_id, actor="host"):
    require_host()
    def action(conn):
        sv = _survey(conn, survey_id)
        if survey_state(sv) != "open":
            raise NotAllowed("Only open surveys can be closed.")
        # the deadline is moved one minute into the past, so the survey counts as closed right away
        past = (datetime.now() - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M")
        conn.execute("UPDATE surveys SET deadline = ?, closed_at = ? WHERE id = ?", (past, _now_s(), survey_id))
        log_action(conn, actor, "close_survey", "survey", survey_id, sv["title"])
    _run(action)


def reopen_survey(survey_id, new_deadline, actor="host"):
    """Students who already answered stay Completed and cannot answer again (database rule)."""
    require_host()
    def action(conn):
        sv = _survey(conn, survey_id)
        if survey_state(sv) != "closed":
            raise NotAllowed("Only closed surveys can be reopened.")
        _check_future(new_deadline)
        conn.execute("UPDATE surveys SET deadline = ?, closed_at = NULL WHERE id = ?", (new_deadline, survey_id))
        log_action(conn, actor, "reopen_survey", "survey", survey_id, f"{sv['title']} until {new_deadline}")
    _run(action)


def archive_survey(survey_id, actor="host"):
    require_host()
    def action(conn):
        sv = _survey(conn, survey_id)
        if sv["status"] == "archived":
            raise NotAllowed("This survey is already archived.")
        conn.execute("UPDATE surveys SET status = 'archived' WHERE id = ?", (survey_id,))
        log_action(conn, actor, "archive_survey", "survey", survey_id, sv["title"])
    _run(action)


def restore_survey(survey_id, actor="host"):
    """A restored survey becomes a Draft without a deadline: the Host sets a new one before publishing."""
    require_host()
    def action(conn):
        sv = _survey(conn, survey_id)
        if sv["status"] != "archived":
            raise NotAllowed("Only archived surveys can be restored.")
        conn.execute("UPDATE surveys SET status = 'draft', deadline = NULL, closed_at = NULL WHERE id = ?",
                     (survey_id,))
        log_action(conn, actor, "restore_survey", "survey", survey_id, sv["title"])
    _run(action)


def update_survey(survey_id, title, topic, classes, questions, deadline, actor="host"):
    """Edit a survey. Only possible while NO student has answered it (after that it is locked)."""
    require_host()
    def action(conn):
        sv = _survey(conn, survey_id)
        if sv["status"] == "archived":
            raise NotAllowed("Restore this survey before editing it.")
        if sv["status"] != "draft":  # 8 Dec: a sent survey is never changed (students may be answering it)
            raise NotAllowed("Only Draft surveys can be edited. This survey was already sent to students.")
        if _answers_count(conn, survey_id) > 0:
            raise NotAllowed("Students have already answered this survey, so it is locked. "
                             "Close it and create a new survey to change the questions.")
        if not title.strip() or not topic.strip():
            raise NotAllowed("Please fill in the title and the topic.")
        keys = [q for q in questions if q in QUESTION_BANK]
        if not keys:
            raise NotAllowed("Please choose at least one question.")
        if len(keys) > 10:
            raise NotAllowed("A survey can have at most 10 questions.")
        if not classes:
            raise NotAllowed("Please choose at least one class.")
        _check_future(deadline)
        conn.execute("UPDATE surveys SET title = ?, topic = ?, questions = ?, deadline = ? WHERE id = ?",
                     (title.strip(), topic.strip(), ",".join(keys), deadline, survey_id))
        conn.execute("DELETE FROM survey_classes WHERE survey_id = ?", (survey_id,))
        for c in classes:
            conn.execute("INSERT INTO survey_classes VALUES (?, ?)", (survey_id, _get_or_add(conn, "classes", c)))
        log_action(conn, actor, "edit_survey", "survey", survey_id, title.strip())
    _run(action)


def survey_is_active(survey_id):
    """True while students can answer the survey (published and the deadline has not passed)."""
    conn = get_conn()
    try:
        sv = _survey(conn, survey_id)
        return survey_state(sv) == "open"
    finally:
        conn.close()


def delete_survey(survey_id, actor="host"):
    """Permanently deletes an ARCHIVED survey with its responses, reports and AI analyses."""
    require_host()
    def action(conn):
        sv = _survey(conn, survey_id)
        if sv["status"] != "archived":
            raise NotAllowed("Only archived surveys can be deleted permanently.")
        n = conn.execute("SELECT COUNT(*) FROM responses WHERE survey_id = ?", (survey_id,)).fetchone()[0]
        conn.execute("DELETE FROM surveys WHERE id = ?", (survey_id,))  # responses, completions, AI: deleted too
        conn.execute("INSERT INTO deletion_history (display_name, role, deleted_by) VALUES (?, 'survey', ?)",
                     (sv["title"], actor))
        log_action(conn, actor, "delete_survey", "survey", survey_id, f"{sv['title']} ({plural(n, 'response')})")
        return n
    return _run(action)


# =====================================================================
#  AI INSIGHTS (saved, so the AI is not asked again on every page load)
# =====================================================================
def survey_data_hash(survey_id):
    """A fingerprint of a survey's answers: it changes when a response is added or changed."""
    import hashlib
    conn = get_conn()
    try:
        rows = conn.execute("SELECT id, answers FROM responses WHERE survey_id = ? ORDER BY id", (survey_id,)).fetchall()
    finally:
        conn.close()
    return hashlib.sha256("|".join(f"{r['id']}:{r['answers']}" for r in rows).encode()).hexdigest()[:16]


def survey_responses(survey_id):
    """All anonymous responses of one survey, as a table."""
    data = load_data(RESPONSES_FILE, [])
    return data[data["survey_id"] == survey_id]


def save_insight(survey_id, model, text, actor="host", data_hash=None):
    def action(conn):
        _survey(conn, survey_id)
        conn.execute("INSERT INTO ai_insights (survey_id, model, text, data_hash) VALUES (?, ?, ?, ?)",
                     (survey_id, model, text, data_hash or survey_data_hash(survey_id)))
        log_action(conn, actor, "ai_insight", "survey", survey_id, model)
    _run(action)


def latest_insights():
    """{survey_id: {"text", "model", "created_at"}} with the newest analysis of each survey."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT a.survey_id, a.text, a.model, a.created_at FROM ai_insights a "
        "WHERE a.id = (SELECT MAX(b.id) FROM ai_insights b WHERE b.survey_id = a.survey_id)").fetchall()
    conn.close()
    return {r["survey_id"]: {"text": r["text"], "model": r["model"], "created_at": r["created_at"]} for r in rows}


# =====================================================================
#  TEACHER: assigned classes and action plans
# =====================================================================
def teacher_classes(teacher_id):
    """Names of the classes this teacher is assigned to (rule 91)."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT DISTINCT c.name FROM teacher_classes tc JOIN classes c ON c.id = tc.class_id "
        "WHERE tc.teacher_id = ? ORDER BY c.name", (int(teacher_id),)).fetchall()
    conn.close()
    return [r["name"] for r in rows]


def class_sizes():
    """{class name: number of active students}"""
    conn = get_conn()
    rows = conn.execute("SELECT c.name, COUNT(st.id) AS n FROM classes c LEFT JOIN students st "
                        "ON st.class_id = c.id AND st.active = 1 GROUP BY c.id").fetchall()
    conn.close()
    return {r["name"]: r["n"] for r in rows}


def completions_by_survey_class():
    """{(survey_id, class name): number of students who submitted}"""
    conn = get_conn()
    rows = conn.execute("SELECT cp.survey_id, c.name AS cls, COUNT(*) AS n FROM completions cp "
                        "JOIN classes c ON c.id = cp.class_id WHERE cp.survey_id IS NOT NULL "
                        "GROUP BY cp.survey_id, c.name").fetchall()
    conn.close()
    return {(r["survey_id"], r["cls"]): r["n"] for r in rows}


def add_action_plan(teacher_id, survey_id, class_name, text):
    """A teacher writes what they will do after reading the feedback (T2)."""
    text = (text or "").strip()
    if not text:
        raise NotAllowed("Please write your action plan first.")
    if len(text) > 1000:
        raise NotAllowed("An action plan can have at most 1000 characters.")

    def action(conn):
        sv = _survey(conn, survey_id)
        if sv["teacher_id"] != int(teacher_id):
            raise NotAllowed("You can only add plans to your own surveys.")
        cid = None
        if class_name:
            row = conn.execute("SELECT c.id FROM classes c JOIN teacher_classes tc ON tc.class_id = c.id "
                               "WHERE c.name = ? AND tc.teacher_id = ?", (class_name, int(teacher_id))).fetchone()
            if row is None:
                raise NotAllowed("You are not assigned to this class.")
            cid = row["id"]
        conn.execute("INSERT INTO action_plans (teacher_id, survey_id, class_id, text) VALUES (?, ?, ?, ?)",
                     (int(teacher_id), survey_id, cid, text))
        log_action(conn, f"teacher:{teacher_id}", "add_action_plan", "survey", survey_id)
    _run(action)


def _plan_text(text):
    text = (text or "").strip()
    if not text:
        raise NotAllowed("Please write your action plan first.")
    if len(text) > 1000:
        raise NotAllowed("An action plan can have at most 1000 characters.")
    return text


def add_report_plan(teacher_id, message_id, text, recipient="School Administration"):
    """9 Dec: the teacher writes an action plan for an AI report the Admin sent to THEM. Checked on the server:
    the report message must be addressed to this teacher, and its survey must be this teacher's own survey."""
    text = _plan_text(text)
    if recipient != "School Administration":
        raise NotAllowed("Action plans can only be sent to the School Administration.")

    def action(conn):
        m = conn.execute("SELECT batch_id FROM messages WHERE id = ? AND to_role = 'teacher' AND to_id = ? "
                         "AND category = 'AI Report' AND deleted = 0", (int(message_id), int(teacher_id))).fetchone()
        if m is None:
            raise NotAllowed("This AI report was not sent to you.")
        ins = conn.execute("SELECT id, survey_id FROM ai_insights WHERE shared_batch = ?", (m["batch_id"],)).fetchone()
        if ins is None:
            raise NotAllowed("This AI report cannot be found any more.")
        sv = _survey(conn, ins["survey_id"])
        if sv["teacher_id"] != int(teacher_id):
            raise NotAllowed("You can only add plans to your own surveys.")
        if conn.execute("SELECT 1 FROM action_plans WHERE teacher_id = ? AND insight_id = ? AND deleted = 0",
                        (int(teacher_id), ins["id"])).fetchone():  # 13 Dec QA: one plan per report per teacher
            raise NotAllowed("You already wrote an action plan for this report. You can change it in Action Plans "
                             "until the School Administration reads it.")
        conn.execute("INSERT INTO action_plans (teacher_id, survey_id, class_id, text, insight_id, recipient, created_at) "
                     "VALUES (?, ?, NULL, ?, ?, ?, ?)", (int(teacher_id), ins["survey_id"], text, ins["id"], recipient,
                                                        datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        log_action(conn, f"teacher:{teacher_id}", "add_action_plan", "survey", ins["survey_id"])
    _run(action)


def _own_unread_plan(conn, teacher_id, plan_id):
    row = conn.execute("SELECT is_read FROM action_plans WHERE id = ? AND teacher_id = ? AND deleted = 0",
                       (int(plan_id), int(teacher_id))).fetchone()
    if row is None:
        raise NotAllowed("This action plan cannot be found.")
    if row["is_read"]:
        raise NotAllowed("The School Administration has already read this plan, so it can no longer be changed "
                         "or deleted.")


def edit_action_plan(teacher_id, plan_id, text):
    """Like a message: only the writer, and only until the Admin has read it."""
    text = _plan_text(text)

    def action(conn):
        _own_unread_plan(conn, teacher_id, plan_id)
        conn.execute("UPDATE action_plans SET text = ?, edited_at = ? WHERE id = ?",
                     (text, datetime.now().strftime("%Y-%m-%d %H:%M"), int(plan_id)))
        log_action(conn, f"teacher:{teacher_id}", "edit_action_plan", "action_plan", plan_id)
    _run(action)


def delete_action_plan(teacher_id, plan_id):
    def action(conn):
        _own_unread_plan(conn, teacher_id, plan_id)
        conn.execute("UPDATE action_plans SET deleted = 1 WHERE id = ?", (int(plan_id),))
        log_action(conn, f"teacher:{teacher_id}", "delete_action_plan", "action_plan", plan_id)
    _run(action)


def plans_for_admin():
    """Action plans sent to the School Administration (Messages → Inbox). Admin only."""
    require_host()
    conn = get_conn()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT ap.id, ap.teacher_id, ap.text, ap.created_at, ap.is_read, ap.read_at, ap.edited_at, sv.title, "
            "ap.visible_to_parents, (SELECT GROUP_CONCAT(c.name, ', ') FROM survey_classes sc JOIN classes c "
            "ON c.id = sc.class_id WHERE sc.survey_id = ap.survey_id) AS classes, "
            "COALESCE(t.first_name || ' ' || t.last_name, 'Deleted account') AS teacher FROM action_plans ap "
            "JOIN surveys sv ON sv.id = ap.survey_id LEFT JOIN teachers t ON t.id = ap.teacher_id "
            "WHERE ap.deleted = 0 AND ap.recipient = 'School Administration' ORDER BY ap.id DESC")]
    finally:
        conn.close()


def mark_plan_read(plan_id):
    require_host()

    def action(conn):
        conn.execute("UPDATE action_plans SET is_read = 1, read_at = COALESCE(read_at, ?) WHERE id = ?",
                     (datetime.now().strftime("%Y-%m-%d %H:%M"), int(plan_id)))
    _run(action)


def planned_reports(teacher_id):
    """13 Dec QA: the AI report messages (batch ids) this teacher already wrote an action plan for."""
    conn = get_conn()
    try:
        rows = conn.execute("SELECT ai.shared_batch FROM action_plans ap JOIN ai_insights ai ON ai.id = ap.insight_id "
                            "WHERE ap.teacher_id = ? AND ap.deleted = 0", (int(teacher_id),)).fetchall()
    finally:
        conn.close()
    return {r["shared_batch"] for r in rows if r["shared_batch"]}


def action_plans(teacher_id):
    """All action plans of one teacher, newest first."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT ap.id, ap.survey_id, sv.title, COALESCE(c.name, 'All my classes') AS cls, ap.text, ap.created_at, "
        "ap.recipient, ap.is_read, ap.read_at, ap.edited_at, ap.insight_id "
        "FROM action_plans ap JOIN surveys sv ON sv.id = ap.survey_id LEFT JOIN classes c ON c.id = ap.class_id "
        "WHERE ap.teacher_id = ? AND ap.deleted = 0 ORDER BY ap.id DESC", (int(teacher_id),)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# =====================================================================
#  ACCOUNTS (Host): class assignment, edit, delete, deletion history
# =====================================================================
def set_teacher_classes(teacher_id, class_names, actor="host"):
    """Which classes a teacher teaches (their own subject)."""
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        t = conn.execute("SELECT id, subject_id, first_name, last_name FROM teachers WHERE id = ?",
                         (int(teacher_id),)).fetchone()
        if t is None:
            raise NotAllowed("Teacher not found.")
        if t["subject_id"] is None:
            raise NotAllowed("Choose a subject for this teacher first.")
        conn.execute("DELETE FROM teacher_classes WHERE teacher_id = ?", (t["id"],))
        for name in class_names:
            conn.execute("INSERT OR IGNORE INTO teacher_classes VALUES (?, ?, ?)",
                         (t["id"], _get_or_add(conn, "classes", name), t["subject_id"]))
        log_action(conn, actor, "assign_classes", "teacher", t["id"], ",".join(class_names))
    _run(action)


def update_student(student_id, first_name, last_name, class_name, active, gender=None, email=None, actor="host"):
    require_host()  # 8 Dec: Admin only, checked on the server
    if not first_name.strip() or not last_name.strip():
        raise NotAllowed("Please fill in the first and last name.")

    def action(conn):
        old = conn.execute("SELECT active FROM students WHERE id = ?", (int(student_id),)).fetchone()
        if old is None:
            raise NotAllowed("Student not found.")
        conn.execute("UPDATE students SET first_name = ?, last_name = ?, class_id = ?, active = ?, "
                     "gender = COALESCE(?, gender), email = COALESCE(?, email) WHERE id = ?",
                     (first_name.strip(), last_name.strip(), _get_or_add(conn, "classes", class_name),
                      1 if active else 0, gender or None, email, int(student_id)))
        _tidy_identity(conn, "students")
        log_action(conn, actor, "edit_student", "student", student_id,
                   "disabled" if (old["active"] and not active) else "")
    _run(action)


def reset_password(table, person_id, actor="host"):
    """New password for one student or teacher. Their open logins end. Returns the new password."""
    require_host()  # 8 Dec: Admin only, checked on the server
    assert table in ("students", "teachers")
    password = new_password()

    def action(conn):
        if conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (int(person_id),)).fetchone() is None:
            raise NotAllowed("Account not found.")
        conn.execute(f"UPDATE {table} SET password_hash = ?, password_secret = ?, "
                     "session_version = session_version + 1 WHERE id = ?",
                     (hash_password(password), lock(password), int(person_id)))
        log_action(conn, actor, "reset_password", table[:-1], person_id)
    _run(action)
    return password


def deletion_summary(table, person_id):
    """What will be deleted and what will be kept, for the confirmation box (rule 55)."""
    conn = get_conn()
    pid = int(person_id)
    if table == "students":
        info = {"submitted": conn.execute("SELECT COUNT(*) FROM completions WHERE student_id = ?", (pid,)).fetchone()[0],
                "help": conn.execute("SELECT COUNT(*) FROM help_requests WHERE student_id = ?", (pid,)).fetchone()[0]}
    else:
        info = {"classes": conn.execute("SELECT COUNT(DISTINCT class_id) FROM teacher_classes WHERE teacher_id = ?",
                                        (pid,)).fetchone()[0],
                "surveys": conn.execute("SELECT COUNT(*) FROM surveys WHERE teacher_id = ?", (pid,)).fetchone()[0],
                "plans": conn.execute("SELECT COUNT(*) FROM action_plans WHERE teacher_id = ?", (pid,)).fetchone()[0]}
    conn.close()
    return info


def delete_person(table, person_id, actor="host"):
    """Permanently deletes a student or teacher (rules 59-66).
    Deleted: name, login, profile (and for teachers: class assignments and action plans).
    Kept: their earlier survey answers / results, as anonymous class statistics, with NO link to them."""
    require_host()  # 8 Dec: Admin only, checked on the server
    assert table in ("students", "teachers")
    role = table[:-1]

    def action(conn):
        p = conn.execute(f"SELECT first_name, last_name FROM {table} WHERE id = ?", (int(person_id),)).fetchone()
        if p is None:
            raise NotAllowed("Account not found.")
        name = f"{p['first_name']} {p['last_name']}"
        if role == "teacher":
            conn.execute("DELETE FROM action_plans WHERE teacher_id = ?", (int(person_id),))
        # students: completions lose the link (ON DELETE SET NULL), help requests are deleted (CASCADE)
        # teachers: class assignments deleted (CASCADE), surveys and responses lose the link (SET NULL)
        conn.execute(f"DELETE FROM {table} WHERE id = ?", (int(person_id),))
        conn.execute("INSERT INTO deletion_history (display_name, role, deleted_by) VALUES (?, ?, ?)",
                     (name, role, actor))
        log_action(conn, actor, f"delete_{role}", role, person_id)  # no name in the log (rule 113)
        return name
    return _run(action)


def deletion_history():
    require_host()  # 13 Dec QA: Admin only (checked on the server)
    conn = get_conn()
    rows = conn.execute("SELECT id, display_name, role, deleted_by, deleted_at FROM deletion_history "
                        "ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def remove_history_name(history_id, actor="host"):
    """Rule 71-72: the name is removed; the record then only says 'Deleted Student' / 'Deleted Teacher'."""
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        conn.execute("UPDATE deletion_history SET display_name = NULL WHERE id = ?", (int(history_id),))
        log_action(conn, actor, "remove_deleted_name", "deletion_history", history_id)
    _run(action)


def recent_actions(limit=50):
    require_host()  # 13 Dec QA: Admin only (checked on the server)
    conn = get_conn()
    rows = conn.execute("SELECT actor, action, target_type, target_id, details, created_at FROM audit_log "
                        "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def log_report_sent(teacher_id, actor="host"):
    """Writes the sending of a report to the audit log (no email address in the log)."""
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        log_action(conn, actor, "send_report", "teacher", teacher_id)
    _run(action)


# =====================================================================
#  PARENT LINKS AND DEMO NAMES (added 6 Dec)
# =====================================================================
def parents_of(student_id):
    """Parents the Admin linked to this student."""
    conn = get_conn()
    rows = conn.execute("SELECT p.id, p.first_name, p.last_name, COALESCE(p.relation, '') AS relation, "
                        "COALESCE(p.email, '') AS email FROM parents p JOIN parent_children pc ON pc.parent_id = p.id "
                        "WHERE pc.student_id = ? ORDER BY p.first_name", (int(student_id),)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def all_parents():
    require_host()  # 13 Dec QA: Admin only (checked on the server)
    conn = get_conn()
    rows = conn.execute("SELECT id, first_name, last_name, COALESCE(relation, '') AS relation FROM parents "
                        "ORDER BY first_name, last_name").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def link_parent(parent_id, student_id, actor="host"):
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        conn.execute("INSERT OR IGNORE INTO parent_children VALUES (?, ?)", (int(parent_id), int(student_id)))
        log_action(conn, actor, "link_parent", "student", student_id)
    _run(action)


def unlink_parent(parent_id, student_id, actor="host"):
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        conn.execute("DELETE FROM parent_children WHERE parent_id = ? AND student_id = ?",
                     (int(parent_id), int(student_id)))
        log_action(conn, actor, "unlink_parent", "student", student_id)
    _run(action)


def parent_link_counts():
    """{student_id: number of linked parents}"""
    conn = get_conn()
    rows = conn.execute("SELECT student_id, COUNT(*) AS n FROM parent_children GROUP BY student_id").fetchall()
    conn.close()
    return {str(r["student_id"]): r["n"] for r in rows}


def use_generic_demo_names(actor="host"):
    """DEMO ONLY: everyone gets a generic name, username and demo email:
    Student 1 Demo / student1 / student1@example.com (same for teachers and parents).
    Passwords do NOT change. Survey answers are not touched. Returns how many accounts were renamed.
    (example.com is a reserved test domain, so no real person can ever get these emails.)"""
    require_host()  # 8 Dec: Admin only, checked on the server
    count = 0

    def action(conn):
        nonlocal count
        for table, word in (("students", "Student"), ("teachers", "Teacher"), ("parents", "Parent")):
            rows = conn.execute(f"SELECT id FROM {table} ORDER BY id").fetchall()
            conn.execute(f"UPDATE {table} SET username = NULL")  # free the names first (they are unique)
            for n, row in enumerate(rows, start=1):
                conn.execute(f"UPDATE {table} SET first_name = ?, last_name = 'Demo', username = ?, email = ? "
                             "WHERE id = ?", (f"{word} {n}", f"{word.lower()}{n}",
                                              f"{word.lower()}{n}@example.com", row["id"]))
                if table == "students":
                    conn.execute("UPDATE students SET gender = COALESCE(gender, ?) WHERE id = ?",
                                 ("Female" if n % 2 else "Male", row["id"]))
                count += 1
        conn.execute("UPDATE deletion_history SET display_name = NULL WHERE role IN ('student', 'teacher', 'parent')")
        log_action(conn, actor, "demo_names", "", "", f"{plural(count, 'account')}")
    _run(action)
    return count

# =====================================================================
#  PARENTS (Admin only). A parent never sees any survey answer.
# =====================================================================
RELATIONS = ["Father", "Mother", "Grandmother", "Grandfather", "Guardian", "Other"]


def load_parents():
    require_host()  # 13 Dec QA: Admin only (checked on the server)
    conn = get_conn()
    df = pd.read_sql_query(
        "SELECT p.id AS _id, p.first_name, p.last_name, COALESCE(p.relation, '') AS relation, "
        "COALESCE(p.email, '') AS email, COALESCE(p.username, '') AS username, "
        "CASE p.active WHEN 1 THEN 'yes' ELSE 'no' END AS active, "
        "(SELECT COUNT(*) FROM parent_children pc WHERE pc.parent_id = p.id) AS children "
        "FROM parents p ORDER BY p.id", conn)
    conn.close()
    return df.astype(str)


def save_parent(first_name, last_name, relation, email, active=True, parent_id=None, actor="host"):
    """Adds a new parent (parent_id=None) or updates one."""
    require_host()  # 8 Dec: Admin only, checked on the server
    if not first_name.strip() or not last_name.strip():
        raise NotAllowed("Please fill in the first and last name.")

    def action(conn):
        vals = (first_name.strip(), last_name.strip(), relation.strip() or None, email.strip() or None,
                1 if active else 0)
        if parent_id is None:
            pid = conn.execute("INSERT INTO parents (first_name, last_name, relation, email, active) "
                               "VALUES (?, ?, ?, ?, ?)", vals).lastrowid
            log_action(conn, actor, "add_parent", "parent", pid)
        else:
            old = conn.execute("SELECT active FROM parents WHERE id = ?", (int(parent_id),)).fetchone()
            if old is None:
                raise NotAllowed("Parent not found.")
            bump = 1 if (old["active"] and not active) else 0  # disabled: open logins end
            conn.execute("UPDATE parents SET first_name = ?, last_name = ?, relation = ?, email = ?, active = ?, "
                         "session_version = session_version + ? WHERE id = ?", vals + (bump, int(parent_id)))
            log_action(conn, actor, "edit_parent", "parent", parent_id)
        _tidy_identity(conn, "parents")
    _run(action)


def children_of(parent_id):
    conn = get_conn()
    rows = conn.execute("SELECT st.id, st.first_name, st.last_name, COALESCE(c.name, '') AS class "
                        "FROM students st JOIN parent_children pc ON pc.student_id = st.id "
                        "LEFT JOIN classes c ON c.id = st.class_id WHERE pc.parent_id = ? "
                        "ORDER BY st.first_name", (int(parent_id),)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_parent(parent_id, actor="host"):
    """Deletes the parent account and its links. The children's data is NOT touched."""
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        p = conn.execute("SELECT first_name, last_name FROM parents WHERE id = ?", (int(parent_id),)).fetchone()
        if p is None:
            raise NotAllowed("Parent not found.")
        conn.execute("DELETE FROM parents WHERE id = ?", (int(parent_id),))  # links go too (CASCADE)
        conn.execute("INSERT INTO deletion_history (display_name, role, deleted_by) VALUES (?, 'parent', ?)",
                     (f"{p['first_name']} {p['last_name']}", actor))
        log_action(conn, actor, "delete_parent", "parent", parent_id)
    _run(action)


def parent_logins(reset=False, actor="host"):
    """Gives parents a username and password (only missing ones, or everyone with reset=True).
    Passwords are shown once and never saved in a file."""
    require_host()  # 8 Dec: Admin only, checked on the server
    logins = []

    def action(conn):
        taken = {r["username"] for r in conn.execute("SELECT username FROM parents WHERE username IS NOT NULL")}
        for p in conn.execute("SELECT id, first_name, last_name, username FROM parents ORDER BY id").fetchall():
            if p["username"] and not reset:
                continue
            username = p["username"] or make_username(p["first_name"], p["last_name"], taken)
            taken.add(username)
            password = new_password()
            conn.execute("UPDATE parents SET username = ?, password_hash = ?, password_secret = ?, "
                         "session_version = session_version + 1 WHERE id = ?",
                         (username, hash_password(password), lock(password), p["id"]))
            logins.append({"name": f"{p['first_name']} {p['last_name']}", "username": username,
                           "password": password})
        if logins:
            log_action(conn, actor, "parent_logins", "parent", "", f"{len(logins)} logins")
    _run(action)
    return pd.DataFrame(logins)


def reset_parent_password(parent_id, actor="host"):
    require_host()  # 8 Dec: Admin only, checked on the server
    password = new_password()

    def action(conn):
        p = conn.execute("SELECT username, first_name, last_name FROM parents WHERE id = ?",
                         (int(parent_id),)).fetchone()
        if p is None:
            raise NotAllowed("Parent not found.")
        username = p["username"]
        if not username:
            taken = {r["username"] for r in conn.execute("SELECT username FROM parents WHERE username IS NOT NULL")}
            username = make_username(p["first_name"], p["last_name"], taken)
        conn.execute("UPDATE parents SET username = ?, password_hash = ?, password_secret = ?, "
                     "session_version = session_version + 1 WHERE id = ?",
                     (username, hash_password(password), lock(password), int(parent_id)))
        log_action(conn, actor, "reset_password", "parent", parent_id)
        return username
    username = _run(action)
    return username, password


# =====================================================================
#  TEACHER ASSIGNMENTS: which class + subject a teacher teaches (Admin)
# =====================================================================
def assignments_of(teacher_id):
    conn = get_conn()
    rows = conn.execute("SELECT c.name AS class, s.name AS subject FROM teacher_classes tc "
                        "JOIN classes c ON c.id = tc.class_id JOIN subjects s ON s.id = tc.subject_id "
                        "WHERE tc.teacher_id = ? ORDER BY c.name, s.name", (int(teacher_id),)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def assignment_counts():
    """{teacher_id: (number of classes, number of subjects, number of assignments)}"""
    conn = get_conn()
    rows = conn.execute("SELECT teacher_id, COUNT(DISTINCT class_id) AS c, COUNT(DISTINCT subject_id) AS s, "
                        "COUNT(*) AS n FROM teacher_classes GROUP BY teacher_id").fetchall()
    conn.close()
    return {str(r["teacher_id"]): (r["c"], r["s"], r["n"]) for r in rows}


def add_assignment(teacher_id, class_name, subject_name, actor="host"):
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        if conn.execute("SELECT 1 FROM teachers WHERE id = ?", (int(teacher_id),)).fetchone() is None:
            raise NotAllowed("Teacher not found.")
        conn.execute("INSERT OR IGNORE INTO teacher_classes VALUES (?, ?, ?)",
                     (int(teacher_id), _get_or_add(conn, "classes", class_name),
                      _get_or_add(conn, "subjects", subject_name)))
        log_action(conn, actor, "assign_classes", "teacher", teacher_id, f"+{class_name} {subject_name}")
    _run(action)


def remove_assignment(teacher_id, class_name, subject_name, actor="host"):
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        conn.execute("DELETE FROM teacher_classes WHERE teacher_id = ? AND class_id = "
                     "(SELECT id FROM classes WHERE name = ?) AND subject_id = (SELECT id FROM subjects WHERE name = ?)",
                     (int(teacher_id), class_name, subject_name))
        log_action(conn, actor, "assign_classes", "teacher", teacher_id, f"-{class_name} {subject_name}")
    _run(action)


# =====================================================================
#  CLASSES (Admin): academic year, class teacher, status
# =====================================================================
def load_classes():
    conn = get_conn()
    df = pd.read_sql_query(
        "SELECT c.id AS _id, c.name, COALESCE(c.section, '') AS section, "
        "COALESCE(c.academic_year, '') AS academic_year, COALESCE(c.status, 'active') AS status, "
        "COALESCE(c.class_teacher_id, '') AS class_teacher_id, "
        "COALESCE(t.first_name || ' ' || t.last_name, '') AS class_teacher, "
        "(SELECT COUNT(*) FROM students st WHERE st.class_id = c.id) AS students, "
        "(SELECT COUNT(*) FROM students st WHERE st.class_id = c.id AND st.active = 1) AS active_students, "
        "(SELECT COUNT(DISTINCT teacher_id) FROM teacher_classes tc WHERE tc.class_id = c.id) AS teachers, "
        "(SELECT COUNT(*) FROM survey_classes sc WHERE sc.class_id = c.id) AS surveys "
        "FROM classes c LEFT JOIN teachers t ON t.id = c.class_teacher_id ORDER BY c.name", conn)
    conn.close()
    return df.astype(str)


def academic_year_text(text):
    """'2026', '2026/', '2026-', '2026/27', '2026-2027' and '2026/2027' all become '2026/2027'.
    Anything else is returned unchanged (and is refused when saving)."""
    import re
    m = re.fullmatch(r"\s*(\d{4})\s*(?:[-/]\s*(\d{2}|\d{4})?)?\s*", str(text or ""))
    if not m:
        return str(text or "").strip()
    start = int(m.group(1))
    end = m.group(2)
    if end and len(end) == 4:
        return f"{start}/{end}"          # checked when saving: must be the next year
    return f"{start}/{start + 1}"


def save_class(level, section, academic_year, class_teacher_id, status, class_id=None, actor="host"):
    """Adds or edits a class. The name is level + section, e.g. '3A' (must be unique)."""
    require_host()  # 8 Dec: Admin only, checked on the server
    name = f"{str(level).strip()}{str(section).strip()}".upper()
    academic_year = academic_year_text(academic_year)
    if not str(level).strip() or not str(section).strip():
        raise NotAllowed("Please choose the class level and the section.")
    if not academic_year.strip():
        raise NotAllowed("Please write the academic year, e.g. 2026 / 2027.")
    import re
    m = re.fullmatch(r"(\d{4})/(\d{4})", academic_year)
    if not m or int(m.group(2)) != int(m.group(1)) + 1:
        raise NotAllowed("Please write the academic year like 2026 / 2027 (the second year is the next year).")

    def action(conn):
        same = conn.execute("SELECT id FROM classes WHERE name = ?", (name,)).fetchone()
        if same and (class_id is None or same["id"] != int(class_id)):
            raise NotAllowed(f"Class {name} already exists.")
        vals = (name, section.strip().upper(), academic_year.strip(),
                int(class_teacher_id) if class_teacher_id else None, status)
        if class_id is None:
            cid = conn.execute("INSERT INTO classes (name, section, academic_year, class_teacher_id, status) "
                               "VALUES (?, ?, ?, ?, ?)", vals).lastrowid
            log_action(conn, actor, "add_class", "class", cid, name)
            return None, name
        old = conn.execute("SELECT name FROM classes WHERE id = ?", (int(class_id),)).fetchone()
        if old is None:
            raise NotAllowed("Class not found.")
        conn.execute("UPDATE classes SET name = ?, section = ?, academic_year = ?, class_teacher_id = ?, status = ? "
                     "WHERE id = ?", vals + (int(class_id),))
        log_action(conn, actor, "edit_class", "class", class_id, name)
        return old["name"], name
    old_name, new_name = _run(action)
    # keep the shared class list (utils.config.CLASSES) up to date for every page
    if old_name in CLASSES:
        CLASSES[CLASSES.index(old_name)] = new_name
    elif new_name not in CLASSES:
        CLASSES.append(new_name)
    CLASSES.sort()


def delete_class(class_id, actor="host"):
    """Only empty classes (no students, no surveys) can be deleted."""
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        c = conn.execute("SELECT name FROM classes WHERE id = ?", (int(class_id),)).fetchone()
        if c is None:
            raise NotAllowed("Class not found.")
        if conn.execute("SELECT 1 FROM students WHERE class_id = ?", (int(class_id),)).fetchone() or \
           conn.execute("SELECT 1 FROM survey_classes WHERE class_id = ?", (int(class_id),)).fetchone() or \
           conn.execute("SELECT 1 FROM responses WHERE class_id = ?", (int(class_id),)).fetchone():
            raise NotAllowed(f"Class {c['name']} has students or survey results, so it cannot be deleted. "
                             "Set its status to Inactive instead.")
        conn.execute("DELETE FROM teacher_classes WHERE class_id = ?", (int(class_id),))
        conn.execute("DELETE FROM classes WHERE id = ?", (int(class_id),))
        log_action(conn, actor, "delete_class", "class", class_id, c["name"])
        return c["name"]
    name = _run(action)
    if name in CLASSES:
        CLASSES.remove(name)


# =====================================================================
#  NOTIFICATIONS: forgotten passwords and messages from the Admin
# =====================================================================
ROLE_TABLES = {"student": "students", "teacher": "teachers", "parent": "parents"}


# Password requests, help requests and messages are in utils/notifications.py (Notification Center, 7 Dec).


def student_id_by_label(label):
    """Help requests show 'Name (Class)'. Returns that student's id or None."""
    conn = get_conn()
    ids = _student_ids(conn)
    conn.close()
    return ids.get(label)


# =====================================================================
#  PARENT PANEL DATA. Every function checks on the server that the child
#  is really linked to this parent. Survey answers are never returned.
# =====================================================================
class NotYourChild(Exception):
    """Raised when a parent asks for a child that is not linked to them."""


def _check_child(conn, parent_id, student_id):
    if not conn.execute("SELECT 1 FROM parent_children WHERE parent_id = ? AND student_id = ?",
                        (int(parent_id), int(student_id))).fetchone():
        raise NotYourChild("This child is not linked to your account.")


def parent_child_info(parent_id, student_id):
    conn = get_conn()
    try:
        _check_child(conn, parent_id, student_id)
        row = conn.execute(
            "SELECT st.id, st.first_name, st.last_name, COALESCE(c.name, '') AS class, "
            "COALESCE(c.academic_year, '') AS academic_year, "
            "COALESCE(t.first_name || ' ' || t.last_name, '') AS class_teacher "
            "FROM students st LEFT JOIN classes c ON c.id = st.class_id "
            "LEFT JOIN teachers t ON t.id = c.class_teacher_id WHERE st.id = ?", (int(student_id),)).fetchone()
        return dict(row)
    finally:
        conn.close()


def parent_child_surveys(parent_id, student_id, now_s=None):
    """Surveys sent to the child's class: title, subject, teacher, deadline and status
    (Completed / Pending / Closed). No questions and no answers."""
    now_s = now_s or _now_s()
    conn = get_conn()
    try:
        _check_child(conn, parent_id, student_id)
        rows = conn.execute(
            "SELECT sv.id, sv.title, COALESCE(sb.name, '') AS subject, "
            "COALESCE(t.first_name || ' ' || t.last_name, '') AS teacher, COALESCE(sv.deadline, '') AS deadline, "
            "sv.status, (SELECT cp.submitted_at FROM completions cp WHERE cp.survey_id = sv.id AND cp.student_id = st.id) "
            "AS submitted FROM students st JOIN survey_classes sc ON sc.class_id = st.class_id "
            "JOIN surveys sv ON sv.id = sc.survey_id LEFT JOIN subjects sb ON sb.id = sv.subject_id "
            "LEFT JOIN teachers t ON t.id = sv.teacher_id "
            "WHERE st.id = ? AND sv.status IN ('published', 'closed') ORDER BY sv.created_at DESC",
            (int(student_id),)).fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        r = dict(r)
        open_now = r["status"] == "published" and (not r["deadline"] or now_s <= r["deadline"])
        r["state"] = "Completed" if r["submitted"] else ("Pending" if open_now else "Closed")
        out.append(r)
    return out


def parent_class_overview(parent_id, student_id, minimum=5):
    """Grouped understanding per subject for the child's whole class. Fewer than 5 answers: hidden."""
    conn = get_conn()
    try:
        _check_child(conn, parent_id, student_id)
        cls = conn.execute("SELECT class_id FROM students WHERE id = ?", (int(student_id),)).fetchone()["class_id"]
        rows = conn.execute("SELECT COALESCE(sb.name, '') AS subject, r.answers FROM responses r "
                            "LEFT JOIN subjects sb ON sb.id = r.subject_id WHERE r.class_id = ?", (cls,)).fetchall()
    finally:
        conn.close()
    groups = {}
    for r in rows:
        understood = json.loads(r["answers"] or "{}").get("understood", "")
        if understood:
            groups.setdefault(r["subject"], []).append(understood)
    result = []
    for subject, vals in sorted(groups.items()):
        n = len(vals)
        if n < minimum:
            result.append({"subject": subject, "responses": n, "hidden": True})
            continue
        pct = lambda v: round(sum(1 for x in vals if x == v) / n * 100)
        result.append({"subject": subject, "responses": n, "hidden": False,
                       "Fully understood": pct("Yes, completely"), "Partially": pct("Partly"),
                       "Did not understand": pct("No")})
    return result


def parent_class_trend(parent_id, student_id, period="W", minimum=5):
    """13 Dec: understanding of the child's OWN class over time (grouped by week "W" or month "M").
    The class comes from the parent ↔ child link on the server, never from the request. Periods with fewer than
    5 answers are left out. No single answers, no names."""
    conn = get_conn()
    try:
        _check_child(conn, parent_id, student_id)
        cls = conn.execute("SELECT class_id FROM students WHERE id = ?", (int(student_id),)).fetchone()["class_id"]
        rows = conn.execute("SELECT answered_on, answers FROM responses WHERE class_id = ?", (cls,)).fetchall()
    finally:
        conn.close()
    groups = {}
    for r in rows:
        understood = json.loads(r["answers"] or "{}").get("understood", "")
        if not understood:
            continue
        day = str(r["answered_on"])[:10]
        key = day[:7] if period == "M" else day  # answered_on is already the Monday of the week
        groups.setdefault(key, []).append(understood)
    out = []
    for key in sorted(groups):
        vals = groups[key]
        if len(vals) < minimum:
            continue
        pct = lambda v: round(sum(1 for x in vals if x == v) / len(vals) * 100)
        out.append({"period": key, "responses": len(vals), "Fully understood": pct("Yes, completely"),
                    "Partially": pct("Partly"), "Did not understand": pct("No")})
    return out


def parent_support_plans(parent_id, student_id):
    """Only plans the Admin marked 'Visible to parents', for the child's class (or all classes)."""
    conn = get_conn()
    try:
        _check_child(conn, parent_id, student_id)
        cls = conn.execute("SELECT class_id FROM students WHERE id = ?", (int(student_id),)).fetchone()["class_id"]
        rows = conn.execute(
            "SELECT ap.text, ap.created_at, sv.title, COALESCE(sb.name, '') AS subject FROM action_plans ap "
            "JOIN surveys sv ON sv.id = ap.survey_id LEFT JOIN subjects sb ON sb.id = sv.subject_id "
            "JOIN survey_classes sc ON sc.survey_id = sv.id AND sc.class_id = ? "
            "WHERE ap.visible_to_parents = 1 AND ap.deleted = 0 AND (ap.class_id IS NULL OR ap.class_id = ?) "
            "ORDER BY ap.id DESC", (cls, cls)).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def all_action_plans():
    """For the Admin: every action plan, to choose which ones parents may see."""
    require_host()
    conn = get_conn()
    rows = conn.execute(
        "SELECT ap.id, ap.text, ap.created_at, ap.visible_to_parents, sv.title, "
        "COALESCE(c.name, 'All classes') AS cls, COALESCE(t.first_name || ' ' || t.last_name, '') AS teacher "
        "FROM action_plans ap JOIN surveys sv ON sv.id = ap.survey_id LEFT JOIN classes c ON c.id = ap.class_id "
        "LEFT JOIN teachers t ON t.id = ap.teacher_id WHERE ap.deleted = 0 ORDER BY ap.id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def set_plan_visible(plan_id, visible, actor="host"):
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        conn.execute("UPDATE action_plans SET visible_to_parents = ? WHERE id = ?", (1 if visible else 0, int(plan_id)))
        log_action(conn, actor, "plan_visibility", "action_plan", plan_id, "visible" if visible else "hidden")
    _run(action)


def get_setting(key, default=""):
    conn = get_conn()
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    conn.close()
    return row["value"] if row else default


def set_setting(key, value, actor="host"):
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, str(value)))
        log_action(conn, actor, "setting", "setting", key, str(value))
    _run(action)


def log_answers_view(survey_id, class_name, shown=0, actor="host"):
    """Every time the Admin opens the anonymous individual answers, it is written to the log:
    who, which survey, which class, how many answers were shown, and when (created_at)."""
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        log_action(conn, actor, "view_answers", "survey", survey_id, f"class: {class_name}; answers shown: {shown}")
    _run(action)


QUESTION_TYPES = ("choice", "text", "scale", "yesno", "multiple", "paragraph")


def add_custom_question(text, qtype, options=None, bank_id=None, actor="host"):
    """Saves ONE COPY of a question for a survey and returns its key (e.g. c_3fa9b2).
    Copies never change, so a later change in the question bank cannot change a survey."""
    require_host()  # 8 Dec: Admin only, checked on the server
    text = (text or "").strip()[:300]
    options = [o.strip()[:80] for o in (options or []) if o.strip()] if qtype in ("choice", "multiple") else []
    if not text:
        raise NotAllowed("A question needs some text.")
    if qtype not in QUESTION_TYPES:
        raise NotAllowed("Unknown question type.")
    if qtype in ("choice", "multiple") and len(options) < 2:
        raise NotAllowed("A multiple-choice question needs at least 2 options.")
    if len(set(options)) != len(options):
        raise NotAllowed("Two answer options are the same.")
    for key, q in QUESTION_BANK.items():  # an identical copy exists already: use it again (it never changes)
        if q.get("custom") and q["text"] == text and q["type"] == qtype and list(q.get("options", [])) == options:
            return key
    key = "c_" + secrets.token_hex(4)

    def action(conn):
        conn.execute("INSERT INTO custom_questions (key, text, type, options, bank_id) VALUES (?, ?, ?, ?, ?)",
                     (key, text, qtype, json.dumps(options) if options else None, bank_id))
        log_action(conn, actor, "add_question", "question", key, text[:60])
    _run(action)
    QUESTION_BANK[key] = {"text": text, "type": qtype, "custom": True, **({"options": options} if options else {})}
    return key


# =====================================================================
#  QUESTION BANK (Admin)
# =====================================================================
def bank_questions(include_inactive=False):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM question_bank" + ("" if include_inactive else " WHERE active = 1")
                        + " ORDER BY category, id").fetchall()
    conn.close()
    return [dict(r, options=json.loads(r["options"]) if r["options"] else []) for r in rows]


def bank_question_used(bank_id):
    """True if a survey with answers uses a copy of this bank question."""
    conn = get_conn()
    keys = [r["key"] for r in conn.execute("SELECT key FROM custom_questions WHERE bank_id = ?", (int(bank_id),))]
    used = False
    for sv in conn.execute("SELECT id, questions FROM surveys").fetchall():
        if set((sv["questions"] or "").split(",")) & set(keys) and \
                conn.execute("SELECT 1 FROM responses WHERE survey_id = ?", (sv["id"],)).fetchone():
            used = True
            break
    conn.close()
    return used


def save_bank_question(category, text, qtype, options, bank_id=None, actor="host"):
    """Adds a bank question, or changes one. A question that already has answers is NOT changed:
    a new version is created and the old one is switched off (so results never mix)."""
    require_host()  # 8 Dec: Admin only, checked on the server
    text = (text or "").strip()[:300]
    category = (category or "General").strip()[:40]
    options = [o.strip()[:80] for o in (options or []) if o.strip()] if qtype in ("choice", "multiple") else []
    if not text:
        raise NotAllowed("Please write the question.")
    if qtype not in QUESTION_TYPES:
        raise NotAllowed("Unknown question type.")
    if qtype in ("choice", "multiple") and len(options) < 2:
        raise NotAllowed("Please give at least 2 answer options.")
    new_version = bank_id is not None and bank_question_used(bank_id)

    def action(conn):
        data = (category, text, qtype, json.dumps(options) if options else None)
        if bank_id is None:
            conn.execute("INSERT INTO question_bank (category, text, type, options) VALUES (?, ?, ?, ?)", data)
            log_action(conn, actor, "bank_add", "question_bank", "", text[:60])
        elif new_version:
            old = conn.execute("SELECT version FROM question_bank WHERE id = ?", (int(bank_id),)).fetchone()
            conn.execute("UPDATE question_bank SET active = 0 WHERE id = ?", (int(bank_id),))
            conn.execute("INSERT INTO question_bank (category, text, type, options, version, replaces_id) "
                         "VALUES (?, ?, ?, ?, ?, ?)", data + ((old["version"] if old else 1) + 1, int(bank_id)))
            log_action(conn, actor, "bank_new_version", "question_bank", bank_id, text[:60])
        else:
            conn.execute("UPDATE question_bank SET category = ?, text = ?, type = ?, options = ? WHERE id = ?",
                         data + (int(bank_id),))
            log_action(conn, actor, "bank_edit", "question_bank", bank_id, text[:60])
    _run(action)
    return "new_version" if new_version else "saved"


def set_bank_question_active(bank_id, active, actor="host"):
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        conn.execute("UPDATE question_bank SET active = ? WHERE id = ?", (1 if active else 0, int(bank_id)))
        log_action(conn, actor, "bank_active", "question_bank", bank_id, str(bool(active)))
    _run(action)


# =====================================================================
#  SURVEY LIFECYCLE HELPERS (Admin Surveys page)
# =====================================================================
def survey_delete_summary(survey_id):
    """How much would be deleted together with a survey (shown before a permanent delete)."""
    conn = get_conn()
    sv = conn.execute("SELECT questions FROM surveys WHERE id = ?", (survey_id,)).fetchone()
    count = lambda sql: conn.execute(sql, (survey_id,)).fetchone()[0]
    out = {"questions": len([q for q in ((sv["questions"] if sv else "") or "").split(",") if q]),
           "responses": count("SELECT COUNT(*) FROM responses WHERE survey_id = ?"),
           "submissions": count("SELECT COUNT(*) FROM completions WHERE survey_id = ?"),
           "AI analyses": count("SELECT COUNT(*) FROM ai_insights WHERE survey_id = ?"),
           "reports sent to the teacher": count("SELECT COUNT(*) FROM ai_insights WHERE survey_id = ? AND shared_at "
                                                "IS NOT NULL"),
           "action plans": count("SELECT COUNT(*) FROM action_plans WHERE survey_id = ?"),
           "help requests": count("SELECT COUNT(*) FROM help_requests WHERE survey_id = ?")}
    conn.close()
    return out


def duplicate_survey(survey_id, actor="host"):
    """Copies a survey as a new Draft (same questions, no answers, no deadline). Returns the new id."""
    require_host()
    new_id = datetime.now().strftime("%Y%m%d%H%M%S") + secrets.token_hex(1)

    def action(conn):
        sv = _survey(conn, survey_id)
        conn.execute("INSERT INTO surveys (id, title, subject_id, teacher_id, topic, questions, status, deadline, "
                     "created_at) VALUES (?, ?, ?, ?, ?, ?, 'draft', NULL, ?)",
                     (new_id, (sv["title"] + " (copy)")[:120], sv["subject_id"], sv["teacher_id"], sv["topic"],
                      sv["questions"], _now_s()))
        conn.execute("INSERT INTO survey_classes SELECT ?, class_id FROM survey_classes WHERE survey_id = ?",
                     (new_id, survey_id))
        log_action(conn, actor, "duplicate_survey", "survey", new_id, f"copy of {survey_id}")
    _run(action)
    return new_id


def class_subject_teachers():
    """Which subject each class has, and who teaches it there (Admin > Teachers > Manage)."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT c.name AS class, s.name AS subject, t.first_name || ' ' || t.last_name AS teacher "
        "FROM teacher_classes tc JOIN classes c ON c.id = tc.class_id JOIN subjects s ON s.id = tc.subject_id "
        "JOIN teachers t ON t.id = tc.teacher_id WHERE t.active = 1 ORDER BY c.name, s.name").fetchall()
    conn.close()
    return pd.DataFrame([dict(r) for r in rows], columns=["class", "subject", "teacher"])


# =====================================================================
#  AUTOSAVE of the survey form, and changing subject / teacher of a draft
# =====================================================================
def autosave_survey_form(form_id, data):
    def action(conn):
        conn.execute("INSERT INTO survey_autosave (id, data, updated_at) VALUES (?, ?, datetime('now', 'localtime')) "
                     "ON CONFLICT(id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
                     (form_id, json.dumps(data)))
    _run(action)


def autosaved_survey_forms():
    require_host()  # 13 Dec QA: Admin only (checked on the server)
    conn = get_conn()
    rows = conn.execute("SELECT id, data, updated_at FROM survey_autosave ORDER BY updated_at DESC").fetchall()
    conn.close()
    return [{"id": r["id"], "data": json.loads(r["data"]), "updated_at": r["updated_at"]} for r in rows]


def delete_autosave(form_id):
    def action(conn):
        conn.execute("DELETE FROM survey_autosave WHERE id = ?", (form_id,))
    _run(action)


def set_survey_owner(survey_id, subject, teacher_name, actor="host"):
    """Changes the subject and teacher of a survey that nobody has answered yet."""
    require_host()  # 8 Dec: Admin only, checked on the server
    def action(conn):
        if _survey(conn, survey_id)["status"] != "draft":  # 8 Dec: the same rule as every other edit
            raise NotAllowed("Only Draft surveys can be edited. This survey was already sent to students.")
        teacher_id = _teacher_ids(conn).get(teacher_name)
        if teacher_id is None:
            raise NotAllowed("Please choose a teacher.")
        conn.execute("UPDATE surveys SET subject_id = ?, teacher_id = ? WHERE id = ?",
                     (_get_or_add(conn, "subjects", subject), teacher_id, survey_id))
    _run(action)


# =====================================================================
#  SETTINGS: school information, the Admin's own account, all user accounts
# =====================================================================
SCHOOL_OPTIONS = ["Yahya Kemal College – Tetovo", "Yahya Kemal College – Struga", "Yahya Kemal College – Skopje"]
ACADEMIC_YEARS = ["2026/2027", "2027/2028", "2028/2029", "2029/2030", "2030/2031"]
SCHOOL_DEFAULTS = {"school_name": SCHOOL_OPTIONS[0], "school_email": "info@ykc.edu.mk", "school_website": "www.ykc.edu.mk",
                   "academic_year": ACADEMIC_YEARS[0]}


def school_info():
    return {k: get_setting(k, v) or v for k, v in SCHOOL_DEFAULTS.items()}


def save_school_info(name, email, website, year, actor="host"):
    require_host()  # 8 Dec: Admin only, checked on the server
    import re
    email, website = (email or "").strip(), (website or "").strip()
    if name not in SCHOOL_OPTIONS:
        raise NotAllowed("Please choose the school.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise NotAllowed("Please enter a valid school email address.")
    if website and not re.fullmatch(r"(https?://)?[\w.-]+\.[a-z]{2,}(/\S*)?", website, re.I):
        raise NotAllowed("Please enter a valid website address, e.g. www.ykc.edu.mk")
    if year not in ACADEMIC_YEARS:
        raise NotAllowed("Please choose the academic year.")

    def action(conn):
        for key, value in (("school_name", name), ("school_email", email), ("school_website", website),
                           ("academic_year", year)):
            conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                         "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
        log_action(conn, actor, "setting", "setting", "school_info", name)
    _run(action)


# ---- the Admin's own account (one Admin; no second admin record is created) ----
ADMIN_DEFAULTS = {"admin_first_name": "Admin", "admin_last_name": "User", "admin_full_name": "Admin User",
                  "admin_email": "", "admin_gender": ""}


def admin_profile():
    return {k[6:]: get_setting(k, v) or v for k, v in ADMIN_DEFAULTS.items()}


def save_admin_profile(full_name, first_name, last_name, email, gender, actor="host"):
    require_host()  # 8 Dec: Admin only, checked on the server
    import re
    first_name, last_name = (first_name or "").strip(), (last_name or "").strip()
    full_name = (full_name or "").strip() or f"{first_name} {last_name}".strip()
    email = (email or "").strip().lower()
    if not first_name or not last_name:
        raise NotAllowed("Please fill in the first and last name.")
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise NotAllowed("Please enter a valid email address.")

    def action(conn):
        for key, value in (("admin_full_name", full_name[:80]), ("admin_first_name", first_name[:40]),
                           ("admin_last_name", last_name[:40]), ("admin_email", email[:120]),
                           ("admin_gender", gender or "")):
            conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                         "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
        log_action(conn, actor, "edit_admin_profile", "admin", "", "")
    _run(action)


def check_admin_password(password):
    """The Admin password: a secure hash in the database once it was changed in the app,
    otherwise the HOST_PASSWORD from secrets.toml (as before)."""
    import hmac
    stored = get_setting("admin_password_hash", "")
    if stored:
        return check_password(password or "", stored)
    from utils.config import HOST_PASSWORD
    return hmac.compare_digest(str(password or "").encode(), str(HOST_PASSWORD).encode())


def change_admin_password(current, new, confirm, actor="host"):
    require_host()  # 8 Dec: Admin only, checked on the server
    if not check_admin_password(current):
        raise NotAllowed("The current password is not correct.")
    if len(new or "") < 8:
        raise NotAllowed("The new password must have at least 8 characters.")
    if new != confirm:
        raise NotAllowed("The new password and the confirmation do not match.")
    if new == current:
        raise NotAllowed("The new password must be different from the current one.")

    def action(conn):  # only the hash is stored, never the password itself
        conn.execute("INSERT INTO settings (key, value) VALUES ('admin_password_hash', ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (hash_password(new),))
        log_action(conn, actor, "admin_password", "admin", "", "changed")
    _run(action)


# ---- accounts of students, teachers and parents ----
def update_account(table, person_id, first_name, last_name, username, email, active, class_name=None,
                   actor="host"):
    """Admin edits an account (name, username, email, class, status). Usernames stay unique."""
    require_host()  # 8 Dec: Admin only, checked on the server
    import re
    assert table in ("students", "teachers", "parents")
    first_name, last_name = (first_name or "").strip(), (last_name or "").strip()
    username, email = (username or "").strip().lower(), (email or "").strip().lower()
    if not first_name or not last_name:
        raise NotAllowed("Please fill in the first and last name.")
    if username and not re.fullmatch(r"[a-z0-9._-]{3,30}", username):
        raise NotAllowed("A username has 3-30 characters: small letters, numbers, dot, dash or underscore.")
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise NotAllowed("Please enter a valid email address.")

    def action(conn):
        old = conn.execute(f"SELECT active FROM {table} WHERE id = ?", (int(person_id),)).fetchone()
        if old is None:
            raise NotAllowed("Account not found.")
        if username and conn.execute(f"SELECT 1 FROM {table} WHERE username = ? AND id != ?",
                                     (username, int(person_id))).fetchone():
            raise NotAllowed(f"The username “{username}” is already used. Please choose another one.")
        bump = 1 if (old["active"] and not active) else 0  # switched off: open logins end
        conn.execute(f"UPDATE {table} SET first_name = ?, last_name = ?, username = ?, email = ?, active = ?, "
                     "session_version = session_version + ? WHERE id = ?",
                     (first_name, last_name, username or None, email or None, 1 if active else 0, bump,
                      int(person_id)))
        if table == "students" and class_name:
            conn.execute("UPDATE students SET class_id = ? WHERE id = ?",
                         (_get_or_add(conn, "classes", class_name), int(person_id)))
        _tidy_identity(conn, table)
        log_action(conn, actor, f"edit_{table[:-1]}", table[:-1], person_id, "account settings")
    _run(action)


def all_accounts():
    """One list of every student, teacher and parent account (no passwords)."""
    require_host()  # 13 Dec QA: Admin only (checked on the server)
    conn = get_conn()
    rows = conn.execute("""
        SELECT 'Student' AS role, st.id AS _id, st.first_name, st.last_name, COALESCE(st.username, '') AS username,
               COALESCE(st.email, '') AS email, COALESCE(c.name, '') AS detail, st.active,
               CASE WHEN st.password_hash IS NULL OR st.password_hash = '' THEN 0 ELSE 1 END AS has_password
        FROM students st LEFT JOIN classes c ON c.id = st.class_id
        UNION ALL
        SELECT 'Teacher', t.id, t.first_name, t.last_name, COALESCE(t.username, ''), COALESCE(t.email, ''),
               COALESCE(s.name, ''), t.active,
               CASE WHEN t.password_hash IS NULL OR t.password_hash = '' THEN 0 ELSE 1 END
        FROM teachers t LEFT JOIN subjects s ON s.id = t.subject_id
        UNION ALL
        SELECT 'Parent', p.id, p.first_name, p.last_name, COALESCE(p.username, ''), COALESCE(p.email, ''),
               COALESCE(p.relation, ''), p.active,
               CASE WHEN p.password_hash IS NULL OR p.password_hash = '' THEN 0 ELSE 1 END
        FROM parents p""").fetchall()
    conn.close()
    return pd.DataFrame([dict(r) for r in rows],
                        columns=["role", "_id", "first_name", "last_name", "username", "email", "detail", "active",
                                 "has_password"])
