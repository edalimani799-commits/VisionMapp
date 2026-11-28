"""
ONE-TIME script: copies the old CSV files in data/ into the new database data/visionmap.db.

Run it in the Terminal (inside the visionmapp folder):
    python3 migrate_csv.py

The CSV files are NOT changed or deleted.
If the database already has students, the script stops, so nothing is copied twice.
"""
import json
import os
import re
import sys

import pandas as pd

from utils.database import DB_PATH, get_conn, init_db

DATA = "data"
CLASSES = ["1A", "1B", "2A", "2B"]
SUBJECTS = ["Turkish", "Math", "English"]
ANSWER_KEYS = ["understood", "difficult_part", "clarity", "needs_example",
               "organised", "enjoyed", "repeat"]


def read(name):
    path = os.path.join(DATA, name)
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return pd.DataFrame()
    return pd.read_csv(path, dtype=str).fillna("")


def main():
    init_db()
    conn = get_conn()
    if conn.execute("SELECT COUNT(*) FROM students").fetchone()[0] > 0:
        print(f"Stopped: {DB_PATH} already has data. Nothing was copied.")
        sys.exit(0)

    teachers, students = read("teachers.csv"), read("students.csv")
    surveys, completions = read("surveys.csv"), read("completions.csv")
    responses, helps = read("responses.csv"), read("help_requests.csv")
    report = {}

    with conn:  # everything in one transaction: all or nothing
        # ---- classes and subjects ----
        classes = list(CLASSES)
        for c in list(students.get("class", [])) + ",".join(surveys.get("classes", [])).split(","):
            if c and c not in classes:
                classes.append(c)
        subjects = list(SUBJECTS)
        for s in list(teachers.get("subject", [])) + list(surveys.get("subject", [])):
            if s and s not in subjects:
                subjects.append(s)
        conn.executemany("INSERT INTO classes (name) VALUES (?)", [(c,) for c in classes])
        conn.executemany("INSERT INTO subjects (name) VALUES (?)", [(s,) for s in subjects])
        class_id = {r["name"]: r["id"] for r in conn.execute("SELECT * FROM classes")}
        subject_id = {r["name"]: r["id"] for r in conn.execute("SELECT * FROM subjects")}

        # ---- teachers (+ each teacher teaches their subject in every class, as before) ----
        teacher_id = {}
        for _, t in teachers.iterrows():
            cur = conn.execute(
                "INSERT INTO teachers (first_name, last_name, email, subject_id, username, password_hash, active) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (t["first_name"], t["last_name"], t["email"], subject_id.get(t["subject"]),
                 t["username"] or None, t["password"] or None, 0 if t["active"] == "no" else 1))
            teacher_id[f"{t['first_name']} {t['last_name']}"] = cur.lastrowid
            if t["subject"] in subject_id:
                conn.executemany(
                    "INSERT INTO teacher_classes (teacher_id, class_id, subject_id) VALUES (?, ?, ?)",
                    [(cur.lastrowid, class_id[c], subject_id[t["subject"]]) for c in CLASSES])
        report["teachers"] = len(teacher_id)

        # ---- students ----
        student_id = {}
        for _, s in students.iterrows():
            cur = conn.execute(
                "INSERT INTO students (first_name, last_name, class_id, username, password_hash) "
                "VALUES (?, ?, ?, ?, ?)",
                (s["first_name"], s["last_name"], class_id.get(s["class"]),
                 s["username"] or None, s["password"] or None))
            student_id[f"{s['first_name']} {s['last_name']} ({s['class']})".lower()] = cur.lastrowid
        report["students"] = len(student_id)

        # ---- surveys ----
        survey_ids = set()
        for _, s in surveys.iterrows():
            status = s["status"] if s["status"] in ("draft", "published", "closed", "archived") else "draft"
            conn.execute(
                "INSERT INTO surveys (id, title, subject_id, teacher_id, topic, questions, status, deadline, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (s["survey_id"], s["title"], subject_id.get(s["subject"]), teacher_id.get(s["teacher"]),
                 s["topic"], s["questions"], status, s["deadline"] or None, s["created"]))
            for c in [c for c in s["classes"].split(",") if c in class_id]:
                conn.execute("INSERT INTO survey_classes VALUES (?, ?)", (s["survey_id"], class_id[c]))
            survey_ids.add(s["survey_id"])
        report["surveys"] = len(survey_ids)

        # ---- completions (who submitted) ----
        added = skipped = 0
        for _, c in completions.iterrows():
            cur = conn.execute(
                "INSERT OR IGNORE INTO completions (survey_id, student_id, class_id, subject_id, submitted_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (c["survey_id"] if c["survey_id"] in survey_ids else None,
                 student_id.get(c["student"].strip().lower()), class_id.get(c["class"]),
                 subject_id.get(c["subject"]), c["timestamp"]))
            added += cur.rowcount
            skipped += 1 - cur.rowcount
        report["completions"] = added
        report["completions skipped (duplicates)"] = skipped

        # ---- responses (what was answered, no student) ----
        for _, r in responses.iterrows():
            answers = {k: r[k] for k in ANSWER_KEYS if k in r and r[k] != ""}
            conn.execute(
                "INSERT INTO responses (survey_id, class_id, subject_id, teacher_id, answered_on, code_hash, answers) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (r["survey_id"] if r.get("survey_id", "") in survey_ids else None,
                 class_id.get(r["class"]), subject_id.get(r["subject"]), teacher_id.get(r["teacher"]),
                 r["timestamp"][:10], r.get("code", "") or None, json.dumps(answers)))
        report["responses"] = len(responses)

        # ---- help requests (only students that exist) ----
        added = skipped = 0
        for _, h in helps.iterrows():
            sid = student_id.get(h["student"].strip().lower())
            if sid is None:
                skipped += 1
                continue
            conn.execute(
                "INSERT INTO help_requests (student_id, class_id, subject_id, created_on, status) "
                "VALUES (?, ?, ?, ?, ?)",
                (sid, class_id.get(h["class"]), subject_id.get(h["subject"]), h["date"],
                 h["status"] if h["status"] in ("open", "handled") else "open"))
            added += 1
        report["help requests"] = added
        report["help requests skipped (student not found)"] = skipped

        conn.execute("INSERT INTO audit_log (actor, action, details) VALUES ('system', 'migrate_csv', ?)",
                     (json.dumps(report),))

    conn.close()
    print(f"Done! Copied into {DB_PATH}:")
    for key, value in report.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
