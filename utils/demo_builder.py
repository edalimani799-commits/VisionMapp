"""
VisionMap AI – competition demo builder (7 Dec).

Builds a complete, realistic DEMO school in data/visionmap.db, with dates relative to TODAY,
so the jury sees a living system on any day:
  teachers, classes, students, parents (all "… Demo" names, example.com emails),
  6 weeks of closed weekly surveys with a story (Mathematics improves, Turkish needs attention),
  active surveys with low participation in some classes, a draft and an archived survey,
  help requests, password requests and messages.
AI analyses are made afterwards by the page (real AI calls, never invented text).

Before anything is deleted, ONE backup of the database is saved in data/backups/
(data/ is never uploaded to GitHub). Kept: Admin password and profile, school info, question bank, subjects.
Same privacy rules as the real app: completions = who answered (no answers),
responses = what was answered (no name, only the day, random ids).
"""
import json
import os
import random
import secrets
import sqlite3
from datetime import datetime, timedelta

import pandas as pd

from utils.auth import hash_password, new_password
from utils.database import ACADEMIC_YEAR, DB_PATH, get_conn, init_db, log_action

BACKUP = os.path.join("data", "backups", "visionmap_before_demo.db")
CLASSES = ["1A", "1B", "2A", "2B", "3A", "3B", "4A", "4B"]
WEEKS = 6
QUESTIONS = "understood,difficult_part,clarity,needs_example,enjoyed"

TEACHERS = [("Teacher 1", "Turkish"), ("Teacher 2", "Mathematics"), ("Teacher 3", "English"), ("Teacher 4", "IT")]
TOPICS = {
    "Turkish": ["Paragraph structure", "Verb tenses", "Essay writing", "Punctuation", "Poetry analysis", "Main idea"],
    "Mathematics": ["Fractions", "Percentages", "Linear equations", "Word problems", "Reading graphs", "Angles"],
    "English": ["Past perfect tense", "Phrasal verbs", "Reading comprehension", "Essay writing", "Reported speech",
                "Conditionals"],
    "IT": ["Variables", "If statements", "Loops", "Functions", "Lists", "Debugging"],
}
DIFFICULT = {
    "Turkish": ["Finding the main idea of a paragraph", "Verb tenses", "Writing the conclusion of an essay",
                "Comma rules", "Understanding the poem's message"],
    "Mathematics": ["Adding fractions with different denominators", "Word problems", "Moving terms to the other side",
                    "Reading values from the graph", "Percent increase and decrease"],
    "English": ["When to use past perfect", "Phrasal verbs with 'get'", "Long reading texts", "Essay paragraphs",
                "Changing tenses in reported speech"],
    "IT": ["Nested loops", "Indentation errors", "Return values of functions", "List indexes", "Finding the bug"],
}
ENJOYED = ["The examples on the board", "Working in groups", "The short quiz at the end", "The video",
           "Practising with a partner", "The real-life examples"]
# the story the jury sees: Mathematics improves, Turkish needs attention, English stays stable
BASE_YES = {"Turkish": 0.70, "Mathematics": 0.38, "English": 0.55, "IT": 0.60}
TREND = {"Turkish": -0.010, "Mathematics": 0.011, "English": 0.002, "IT": 0.004}  # per day
CLASS_SHIFT = {"1A": 0.05, "1B": -0.14, "2A": 0.02, "2B": 0.04, "3A": 0.10, "3B": -0.05, "4A": 0.0, "4B": -0.08}
ENGAGE = {"1A": 0.95, "1B": 0.75, "2A": 0.9, "2B": 0.4, "3A": 0.95, "3B": 0.65, "4A": 0.8, "4B": 0.5}
CLEAR_TABLES = ["demo_credentials", "student_vault", "messages", "password_requests", "help_requests", "action_plans", "ai_insights", "responses",
                "completions", "survey_classes", "surveys", "survey_autosave", "custom_questions", "parent_children",
                "parents", "teacher_classes", "students", "teachers", "deletion_history"]


def _school_days(start, end):
    day, out = start, []
    while day <= end:
        if day.weekday() < 5:
            out.append(day)
        day += timedelta(days=1)
    return out


def _answers(rng, subject, cls, days_from_start):
    p_yes = BASE_YES[subject] + TREND[subject] * days_from_start + CLASS_SHIFT.get(cls, 0)
    p_yes = min(max(p_yes, 0.12), 0.9)
    p_no = (1 - p_yes) * 0.3
    understood = rng.choices(["Yes, completely", "Partly", "No"], [p_yes, 1 - p_yes - p_no, p_no])[0]
    out = {"understood": understood,
           "clarity": str(min(max(round(rng.gauss(2 + 3 * p_yes, 0.9)), 1), 5)),
           "needs_example": "Yes" if rng.random() < (1 - p_yes + 0.1) else "No"}
    if understood != "Yes, completely" and rng.random() < 0.8:
        out["difficult_part"] = rng.choice(DIFFICULT[subject])
    if rng.random() < 0.45:
        out["enjoyed"] = rng.choice(ENJOYED)
    return out, understood


def backup_database():
    """One copy of the current database (overwritten each time). Uses SQLite's own backup."""
    os.makedirs(os.path.dirname(BACKUP), exist_ok=True)
    src, dst = sqlite3.connect(DB_PATH), sqlite3.connect(BACKUP)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return BACKUP


def build_competition_demo(actor="host", seed=None):
    """Replaces all school data with the demo school. Returns a summary dict:
    {"logins": DataFrame, "ai_surveys": [survey ids to analyse], "counts": {...}, "backup": path}."""
    init_db()
    backup = backup_database()
    rng = random.Random(seed)
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    this_monday = today - timedelta(days=today.weekday())
    first_day = this_monday - timedelta(weeks=WEEKS)
    logins = []

    def person(table, first, last, username, extra_cols, extra_vals):
        password = new_password()
        cols = ["first_name", "last_name", "username", "password_hash", "active"] + extra_cols
        vals = [first, last, username, hash_password(password), 1] + extra_vals
        cur = conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
        conn.execute("INSERT OR REPLACE INTO demo_credentials (role, person_id, username, password) VALUES (?, ?, ?, ?)",
                     (table[:-1], cur.lastrowid, username, password))  # DEMO accounts only
        return cur.lastrowid, password

    conn = get_conn()
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        with conn:
            # ---- 1) empty the school (Admin, settings, question bank and subjects stay) ----
            for table in CLEAR_TABLES:
                conn.execute(f"DELETE FROM {table}")
            subject_id = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM subjects")}
            for name in TEACHERS:
                conn.execute("INSERT OR IGNORE INTO subjects (name) VALUES (?)", (name[1],))
            subject_id = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM subjects")}
            for name in CLASSES:
                conn.execute("INSERT OR IGNORE INTO classes (name) VALUES (?)", (name,))
            conn.execute(f"DELETE FROM classes WHERE name NOT IN ({', '.join('?' * len(CLASSES))})", CLASSES)
            conn.execute("UPDATE classes SET status = 'active', class_teacher_id = NULL, academic_year = ?, "
                         "section = substr(name, -1)", (ACADEMIC_YEAR,))
            class_id = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM classes")}

            # ---- 2) teachers, their classes, class teachers ----
            teacher_of = {}
            for n, (first, subject) in enumerate(TEACHERS, start=1):
                tid, pw = person("teachers", first, "Demo", f"teacher{n}", ["email", "subject_id"],
                                 [f"teacher{n}@example.com", subject_id[subject]])
                teacher_of[subject] = tid
                logins.append(("Teacher", f"{first} Demo", subject, f"teacher{n}", pw))
                for cls in (CLASSES if subject != "IT" else CLASSES[4:]):
                    conn.execute("INSERT INTO teacher_classes VALUES (?, ?, ?)", (tid, class_id[cls], subject_id[subject]))
            for cls, subject in (("1A", "Turkish"), ("2A", "Mathematics"), ("3A", "English"), ("4A", "IT")):
                conn.execute("UPDATE classes SET class_teacher_id = ? WHERE id = ?", (teacher_of[subject], class_id[cls]))

            # ---- 3) students: 15-20 per class ----
            students, number = [], 0
            for cls in CLASSES:
                for _ in range(rng.randint(15, 20)):
                    number += 1
                    sid, pw = person("students", f"Student {number}", "Demo", f"student{number}",
                                     ["class_id", "gender", "email"],
                                     [class_id[cls], "Female" if number % 2 else "Male", f"student{number}@example.com"])
                    students.append((sid, cls, number))
                    logins.append(("Student", f"Student {number} Demo", cls, f"student{number}", pw))

            # ---- 4) parents: 10, each linked to one or two children ----
            for n in range(1, 11):
                pid, pw = person("parents", f"Parent {n}", "Demo", f"parent{n}", ["relation", "email"],
                                 ["Mother" if n % 2 else "Father", f"parent{n}@example.com"])
                kids = rng.sample(students, 2 if n <= 3 else 1)
                for sid, _, _ in kids:
                    conn.execute("INSERT OR IGNORE INTO parent_children VALUES (?, ?)", (pid, sid))
                logins.append(("Parent", f"Parent {n} Demo", ", ".join(f"Student {k[2]}" for k in kids),
                               f"parent{n}", pw))

            # ---- 5) surveys ----
            surveys = []  # (id, subject, classes, start, deadline, status, answer rate)
            for week in range(WEEKS, 0, -1):
                monday = this_monday - timedelta(weeks=week)
                for subject in ("Turkish", "Mathematics", "English"):
                    surveys.append((f"DEMO-{monday:%Y%m%d}-{subject}", f"Weekly check · {subject} · {monday:%d %b}",
                                    subject, TOPICS[subject][WEEKS - week], CLASSES, monday,
                                    monday + timedelta(days=4, hours=16), "published", 0.85))
                if week <= 3:
                    surveys.append((f"DEMO-{monday:%Y%m%d}-IT", f"Weekly check · IT · {monday:%d %b}", "IT",
                                    TOPICS["IT"][3 - week], CLASSES[4:], monday,
                                    monday + timedelta(days=4, hours=16), "published", 0.85))
            # the oldest English week is archived (kept with all answers)
            surveys = [s if s[0] != f"DEMO-{first_day:%Y%m%d}-English" else s[:7] + ("archived", s[8]) for s in surveys]
            start = max(today - timedelta(days=3), this_monday)
            open_until = max(today + timedelta(days=7), datetime(2026, 12, 14))
            surveys += [
                (f"LIVE-{today:%Y%m%d}-1", "Linear equations check", "Mathematics", "Linear equations",
                 ["1A", "1B", "2A", "2B"], start, open_until.replace(hour=23, minute=59), "published", 0.55),
                (f"LIVE-{today:%Y%m%d}-2", "Reported speech feedback", "English", "Reported speech", CLASSES,
                 start, open_until.replace(hour=23, minute=59), "published", 0.45),
                (f"LIVE-{today:%Y%m%d}-3", "Poetry lesson feedback", "Turkish", "Poetry analysis", CLASSES[4:],
                 start, open_until.replace(hour=23, minute=59), "published", 0.35),
                (f"LIVE-{today:%Y%m%d}-4", "Python loops – first steps", "IT", "Loops", ["3A", "3B"],
                 today, open_until.replace(hour=23, minute=59), "published", 0.0),
                (f"DRAFT-{today:%Y%m%d}-1", "Geometry: angles", "Mathematics", "Angles", ["3A", "3B"],
                 today, None, "draft", 0.0),
            ]
            by_class = {}
            for sid, cls, _ in students:
                by_class.setdefault(cls, []).append(sid)
            responses = help_from_survey = 0
            for sid, title, subject, topic, classes, created, deadline, status, rate in surveys:
                conn.execute("INSERT INTO surveys (id, title, subject_id, teacher_id, topic, questions, status, "
                             "deadline, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             (sid, title, subject_id[subject], teacher_of[subject], topic, QUESTIONS, status,
                              f"{deadline:%Y-%m-%d %H:%M}" if deadline else None, f"{created:%Y-%m-%d} 08:00"))
                conn.executemany("INSERT INTO survey_classes VALUES (?, ?)", [(sid, class_id[c]) for c in classes])
                if not rate:
                    continue
                last = min(deadline, today - timedelta(days=1)) if deadline < today else today
                days = _school_days(created, last) or [today]
                for cls in classes:
                    for stid in by_class[cls]:
                        if rng.random() > rate * ENGAGE[cls]:
                            continue
                        day = rng.choice(days)
                        moment = day.replace(hour=rng.randint(9, 16), minute=rng.randint(0, 59))
                        answers, understood = _answers(rng, subject, cls, (day - first_day).days)
                        conn.execute("INSERT INTO completions (survey_id, student_id, class_id, subject_id, "
                                     "submitted_at) VALUES (?, ?, ?, ?, ?)",
                                     (sid, stid, class_id[cls], subject_id[subject], f"{moment:%Y-%m-%d %H:%M:%S}"))
                        conn.execute("INSERT INTO responses (id, survey_id, class_id, subject_id, teacher_id, "
                                     "answered_on, answers) VALUES (?, ?, ?, ?, ?, ?, ?)",
                                     (secrets.randbits(62), sid, class_id[cls], subject_id[subject],
                                      teacher_of[subject], f"{day:%Y-%m-%d}", json.dumps(answers)))
                        responses += 1
                        if understood == "No" and day >= today - timedelta(days=14) and help_from_survey < 4 \
                                and rng.random() < 0.3:
                            conn.execute("INSERT INTO help_requests (student_id, class_id, subject_id, survey_id, "
                                         "created_on, category, description, status) VALUES (?, ?, ?, ?, ?, "
                                         "'Academic Support', 'Asked for extra help after a survey.', ?)",
                                         (stid, class_id[cls], subject_id[subject], sid, f"{day:%Y-%m-%d}",
                                          "new" if help_from_survey < 2 else "resolved"))
                            help_from_survey += 1

            # ---- 6) requests and messages (Notification Center) ----
            pick = lambda cls: rng.choice(by_class[cls])
            for stid, category, text, status, prio in (
                    (pick("1B"), "Technical Problem", "The survey page does not open on my phone after I log in.",
                     "new", "High"),
                    (pick("2B"), "Account Problem", "I changed my class this year but I still see the surveys of "
                                                    "my old class.", "in_progress", "Normal"),
                    (pick("3B"), "Academic Support", "I would like extra exercises for fractions before the test.",
                     "new", "Normal"),
                    (pick("4A"), "General Assistance", "Where can I see when the next survey closes?", "resolved",
                     "Low")):
                conn.execute("INSERT INTO help_requests (student_id, class_id, subject_id, created_on, category, "
                             "description, status, priority) VALUES (?, (SELECT class_id FROM students WHERE id = ?), "
                             "NULL, ?, ?, ?, ?, ?)", (stid, stid, f"{today - timedelta(days=rng.randint(0, 4)):%Y-%m-%d}",
                                                      category, text, status, prio))
            # one request sent to a teacher, already answered by the teacher (Teacher panel → Help Requests)
            stid = pick("1A")
            cur = conn.execute("INSERT INTO help_requests (student_id, class_id, created_on, category, title, description, "
                               "status, priority, to_role, to_teacher_id, updated_at) VALUES (?, ?, ?, 'Academic Support', "
                               "'Problems understanding equations', 'I can solve easy equations but I get lost when the "
                               "x is on both sides.', 'waiting', 'High', 'teacher', ?, ?)",
                               (stid, class_id["1A"], f"{today - timedelta(days=2):%Y-%m-%d} 15:10",
                                teacher_of["Mathematics"], f"{today - timedelta(days=1):%Y-%m-%d} 12:30"))
            conn.execute("INSERT INTO messages (to_role, to_id, title, body, category, batch_id, batch_label, created_at, "
                         "related_type, related_id, sender, sender_role, sender_id) VALUES ('student', ?, ?, ?, "
                         "'Help Request Response', ?, 'Student', ?, 'help', ?, 'Teacher 2 Demo', 'teacher', ?)",
                         (stid, "About your help request: Problems understanding equations",
                          "Thank you for asking! Which exercise was the most difficult? Write the page number and we "
                          "will practise it together on Monday.", secrets.token_hex(6),
                          f"{today - timedelta(days=1):%Y-%m-%d} 12:30", cur.lastrowid, teacher_of["Mathematics"]))
            for role, username, status, days_ago in (("student", "student7", "pending", 0),
                                                     ("parent", "parent3", "pending", 1),
                                                     ("teacher", "teacher4", "completed", 6)):
                conn.execute("INSERT INTO password_requests (role, username, status, created_at) VALUES (?, ?, ?, ?)",
                             (role, username, status, f"{today - timedelta(days=days_ago):%Y-%m-%d} 10:{rng.randint(10, 59)}"))
            batch = secrets.token_hex(6)
            welcome = (f"{today - timedelta(days=WEEKS * 7):%Y-%m-%d} 09:00")
            for stid, cls, _ in students:
                conn.execute("INSERT INTO messages (to_role, to_id, title, body, category, priority, batch_id, "
                             "batch_label, created_at, is_read) VALUES ('student', ?, ?, ?, 'General Announcement', "
                             "'Normal', ?, 'All students', ?, ?)",
                             (stid, "Welcome to VisionMap AI",
                              "After some lessons you will get a short survey. Your answers are anonymous: your teacher "
                              "only sees grouped results. Thank you for helping us improve every lesson!",
                              batch, welcome, 1 if rng.random() < 0.8 else 0))

            log_action(conn, actor, "demo_build", "school", "", f"competition demo: {len(students)} students, "
                                                                f"{responses} anonymous responses")
        conn.execute("PRAGMA foreign_keys = ON")
    finally:
        conn.close()

    ai_surveys = [f"DEMO-{this_monday - timedelta(weeks=1):%Y%m%d}-{s}" for s in ("Mathematics", "Turkish", "English")]
    return {"logins": pd.DataFrame(logins, columns=["Role", "Name", "Class / subject / children", "Username",
                                                     "Password"]),
            "ai_surveys": ai_surveys, "backup": backup,
            "counts": {"teachers": len(TEACHERS), "students": len(students), "parents": 10,
                       "surveys": len(surveys), "responses": responses}}


def demo_action_plan(survey_id):
    """After the Mathematics report was sent: the teacher's action plan (visible to parents)."""
    conn = get_conn()
    try:
        with conn:
            sv = conn.execute("SELECT teacher_id FROM surveys WHERE id = ?", (survey_id,)).fetchone()
            if sv:
                conn.execute("INSERT INTO action_plans (teacher_id, survey_id, class_id, text, visible_to_parents) "
                             "VALUES (?, ?, NULL, ?, 1)",
                             (sv["teacher_id"], survey_id, "Next week I will start each lesson with two worked "
                              "examples and give a short practice sheet on the most difficult part."))
    finally:
        conn.close()
