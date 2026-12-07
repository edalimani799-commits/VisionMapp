"""
Creates DEMO data for the VisionMapp competition prototype, directly in data/visionmap.db.
Everything made here is sample data (the app shows a "Demo mode" warning).

Run it in the Terminal (inside the visionmapp folder):
    python3 make_demo.py

What it does:
  - keeps all students, teachers and the Host's own surveys
  - removes the old demo answers, completions, help requests and AI insights
  - adds one "Weekly check" survey per subject for each of the last 4 school weeks (closed)
  - lets the demo students answer those surveys AND the Host's published surveys

The same privacy rules as the real app are used:
  - completions = who answered which survey (no answers)
  - responses   = what was answered (no name, only the date, random ids)
  - help requests = only name, class, subject and date (no answers)
"""
import json
import random
import secrets
from datetime import datetime, timedelta

from utils.database import get_conn, init_db

random.seed(42)
WEEKS = 4
QUESTIONS = "understood,difficult_part,clarity,needs_example"

TOPICS = {
    "Turkish": ["Paragraph structure", "Verb tenses", "Essay writing", "Punctuation"],
    "Mathematics": ["Fractions", "Quadratic equations", "Word problems", "Reading graphs"],
    "English": ["Past perfect tense", "Phrasal verbs", "Reading comprehension", "Essay writing"],
}
DIFFICULT = {
    "Turkish": ["Paragraph questions", "Verb tenses", "Writing essays", "Punctuation rules"],
    "Mathematics": ["Fractions", "Quadratic equations", "Word problems", "Reading graphs"],
    "English": ["Past perfect tense", "Phrasal verbs", "Reading comprehension", "Writing essays"],
}

# Starting level of understanding, how it changes each school day, and class differences
BASE_YES = {"Turkish": 0.72, "Mathematics": 0.40, "English": 0.55}
TREND = {"Turkish": -0.012, "Mathematics": 0.012, "English": 0.004}
CLASS_SHIFT = {"1A": 0.05, "1B": -0.15, "2A": 0.0, "2B": 0.05, "3A": 0.10, "3B": -0.05, "4A": 0.0, "4B": -0.10}
# how often each class answers surveys (1.0 = very often): makes the participation map realistic
ENGAGE = {"1A": 1.0, "1B": 0.75, "2A": 0.9, "2B": 0.35, "3A": 0.95, "3B": 0.6, "4A": 0.8, "4B": 0.45}


def school_days(start, end):
    """Monday-Friday days from start to end (both included)."""
    day, days = start, []
    while day <= end:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def answer(subject, cls, days_from_start):
    """One realistic set of answers for this subject, class and moment."""
    p_yes = BASE_YES.get(subject, 0.5) + TREND.get(subject, 0) * days_from_start + CLASS_SHIFT.get(cls, 0)
    p_yes = min(max(p_yes, 0.1), 0.9)
    p_no = (1 - p_yes) * 0.3
    understood = random.choices(["Yes, completely", "Partly", "No"], [p_yes, 1 - p_yes - p_no, p_no])[0]
    answers = {
        "understood": understood,
        "clarity": str(min(max(round(random.gauss(2 + 3 * p_yes, 0.9)), 1), 5)),
        "needs_example": "Yes" if random.random() < (1 - p_yes + 0.1) else "No",
    }
    if understood != "Yes, completely":
        answers["difficult_part"] = random.choice(DIFFICULT.get(subject, ["General topic"]))
    return answers


def main():
    init_db()
    conn = get_conn()
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    this_monday = today - timedelta(days=today.weekday())
    first_day = this_monday - timedelta(weeks=WEEKS)

    subject_id = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM subjects")}
    class_id = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM classes")}
    teacher_of = {}  # first teacher of each subject
    for r in conn.execute("SELECT id, subject_id FROM teachers ORDER BY id"):
        teacher_of.setdefault(r["subject_id"], r["id"])
    students = conn.execute(
        "SELECT st.id, c.name AS cls FROM students st JOIN classes c ON c.id = st.class_id "
        "WHERE st.active = 1").fetchall()
    if not students:
        print("Stopped: there are no students yet. Add students in the Host Panel first.")
        return

    with conn:  # all or nothing
        # ---- 1) remove old demo data (the Host's own surveys, students and teachers stay) ----
        for table in ("ai_insights", "help_requests", "responses", "completions"):
            conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM surveys WHERE id LIKE 'DEMO-%'")

        # ---- 2) one closed "Weekly check" survey per subject for each past week ----
        for week in range(WEEKS, 0, -1):
            monday = this_monday - timedelta(weeks=week)
            friday = monday + timedelta(days=4)
            for subject in TOPICS:
                if subject not in subject_id:
                    continue
                sid = f"DEMO-{monday:%Y%m%d}-{subject}"
                conn.execute(
                    "INSERT INTO surveys (id, title, subject_id, teacher_id, topic, questions, status, "
                    "deadline, created_at) VALUES (?, ?, ?, ?, ?, ?, 'published', ?, ?)",
                    (sid, f"Weekly check · {subject} · {monday:%d %b}", subject_id[subject],
                     teacher_of.get(subject_id[subject]), TOPICS[subject][WEEKS - week], QUESTIONS,
                     f"{friday:%Y-%m-%d} 23:59", f"{monday:%Y-%m-%d} 08:00"))
                conn.executemany("INSERT INTO survey_classes VALUES (?, ?)",
                                 [(sid, cid) for cid in class_id.values()])

        # ---- 3) demo students answer every published survey (demo + the Host's own) ----
        surveys = conn.execute(
            "SELECT sv.id, sv.subject_id, sv.teacher_id, sv.created_at, sv.deadline, sb.name AS subject "
            "FROM surveys sv JOIN subjects sb ON sb.id = sv.subject_id WHERE sv.status = 'published'").fetchall()
        n_responses = n_completions = 0
        recent = []
        for sv in surveys:
            classes = {r["class_id"] for r in conn.execute(
                "SELECT class_id FROM survey_classes WHERE survey_id = ?", (sv["id"],))}
            start = max(datetime.strptime(sv["created_at"][:10], "%Y-%m-%d"), first_day)
            end = today - timedelta(days=1)
            if sv["deadline"]:
                end = min(end, datetime.strptime(sv["deadline"][:10], "%Y-%m-%d"))
            days = school_days(start, end)
            if not days:
                continue
            rate = random.uniform(0.6, 0.9)
            for st in students:
                if class_id[st["cls"]] not in classes or random.random() > rate * ENGAGE.get(st["cls"], 0.8):
                    continue  # this student did not answer this survey
                day = random.choice(days)
                moment = day.replace(hour=random.randint(9, 15), minute=random.randint(0, 59),
                                     second=random.randint(0, 59))
                conn.execute(
                    "INSERT INTO completions (survey_id, student_id, class_id, subject_id, submitted_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (sv["id"], st["id"], class_id[st["cls"]], sv["subject_id"], f"{moment:%Y-%m-%d %H:%M:%S}"))
                conn.execute(
                    "INSERT INTO responses (id, survey_id, class_id, subject_id, teacher_id, answered_on, answers) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (secrets.randbits(62), sv["id"], class_id[st["cls"]], sv["subject_id"], sv["teacher_id"],
                     f"{day:%Y-%m-%d}", json.dumps(answer(sv["subject"], st["cls"], (day - first_day).days))))
                n_completions += 1
                n_responses += 1
                if day >= today - timedelta(days=7):
                    recent.append((st["id"], class_id[st["cls"]], sv["subject_id"], sv["id"], f"{day:%Y-%m-%d}"))

        # ---- 4) a few sample help requests (no answers are stored here) ----
        random.shuffle(recent)
        for n, (stid, cid, sbid, sid, day) in enumerate(recent[:4]):
            conn.execute(
                "INSERT INTO help_requests (student_id, class_id, subject_id, survey_id, created_on, status) "
                "VALUES (?, ?, ?, ?, ?, ?)", (stid, cid, sbid, sid, day, "resolved" if n == 3 else "new"))

        conn.execute("INSERT INTO audit_log (actor, action, details) VALUES ('system', 'make_demo', ?)",
                     (f"{n_responses} demo responses",))

    conn.close()
    print(f"Done! Created {WEEKS * len(TOPICS)} weekly demo surveys, {n_responses} demo answers, "
          f"{n_completions} completion records and {min(len(recent), 4)} help requests.")


def expand():
    """ADDS demo data without deleting anything:
    - every class gets 15-20 demo students (Student N Demo, studentN@example.com, no login yet)
    - the Turkish, Mathematics and English teachers also teach the classes 3A-4B
    - the weekly demo surveys are also sent to 3A-4B, and students who have not answered yet
      answer them at a different rate per class (ENGAGE), so participation looks realistic."""
    init_db()
    conn = get_conn()
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    first_day = today - timedelta(days=today.weekday(), weeks=WEEKS)
    class_id = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM classes")}
    added_students = added_answers = 0
    with conn:
        # 1) 15-20 students in every class
        number = max([int(r["first_name"].split()[-1]) for r in conn.execute(
            "SELECT first_name FROM students WHERE first_name LIKE 'Student %'") if r["first_name"].split()[-1].isdigit()]
            or [0])
        for name, cid in sorted(class_id.items()):
            have = conn.execute("SELECT COUNT(*) FROM students WHERE class_id = ? AND active = 1", (cid,)).fetchone()[0]
            target = random.randint(15, 20)
            for _ in range(max(0, target - have)):
                number += 1
                conn.execute("INSERT INTO students (first_name, last_name, class_id, active, gender, email) "
                             "VALUES (?, 'Demo', ?, 1, ?, ?)", (f"Student {number}", cid,
                                                                 "Female" if number % 2 else "Male",
                                                                 f"student{number}@example.com"))
                added_students += 1
        # 2) every subject teacher of 1A also teaches its subject in all classes
        for r in conn.execute("SELECT DISTINCT teacher_id, subject_id FROM teacher_classes WHERE class_id = ?",
                              (class_id.get("1A"),)).fetchall():
            for cid in class_id.values():
                conn.execute("INSERT OR IGNORE INTO teacher_classes VALUES (?, ?, ?)", (r["teacher_id"], cid, r["subject_id"]))
        # 3) weekly demo surveys go to every class; missing students answer at their class rate
        students = conn.execute("SELECT st.id, c.name AS cls FROM students st JOIN classes c ON c.id = st.class_id "
                                "WHERE st.active = 1").fetchall()
        surveys = conn.execute("SELECT sv.id, sv.subject_id, sv.teacher_id, sv.created_at, sv.deadline, "
                               "sb.name AS subject FROM surveys sv JOIN subjects sb ON sb.id = sv.subject_id "
                               "WHERE sv.id LIKE 'DEMO-%'").fetchall()
        for sv in surveys:
            for cid in class_id.values():
                conn.execute("INSERT OR IGNORE INTO survey_classes VALUES (?, ?)", (sv["id"], cid))
            done = {r[0] for r in conn.execute("SELECT student_id FROM completions WHERE survey_id = ?", (sv["id"],))}
            start = datetime.strptime(sv["created_at"][:10], "%Y-%m-%d")
            end = min(today - timedelta(days=1), datetime.strptime(sv["deadline"][:10], "%Y-%m-%d"))
            days = school_days(start, end)
            if not days:
                continue
            for st in students:
                if st["id"] in done or random.random() > 0.85 * ENGAGE.get(st["cls"], 0.7):
                    continue
                day = random.choice(days)
                moment = day.replace(hour=random.randint(9, 15), minute=random.randint(0, 59))
                conn.execute("INSERT INTO completions (survey_id, student_id, class_id, subject_id, submitted_at) "
                             "VALUES (?, ?, ?, ?, ?)", (sv["id"], st["id"], class_id[st["cls"]], sv["subject_id"],
                                                        f"{moment:%Y-%m-%d %H:%M:%S}"))
                conn.execute("INSERT INTO responses (id, survey_id, class_id, subject_id, teacher_id, answered_on, answers) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (secrets.randbits(62), sv["id"], class_id[st["cls"]], sv["subject_id"], sv["teacher_id"],
                              f"{day:%Y-%m-%d}", json.dumps(answer(sv["subject"], st["cls"], (day - first_day).days))))
                added_answers += 1
        conn.execute("INSERT INTO audit_log (actor, action, details) VALUES ('system', 'make_demo', ?)",
                     (f"expanded: {added_students} demo students, {added_answers} demo responses",))
    conn.close()
    print(f"Done! Added {added_students} demo students and {added_answers} demo answers.")


if __name__ == "__main__":
    import sys
    expand() if "--expand" in sys.argv else main()
