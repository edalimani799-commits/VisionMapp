import os
import streamlit as st

DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)

TEACHERS_FILE = f"{DATA_DIR}/teachers.csv"
STUDENTS_FILE = f"{DATA_DIR}/students.csv"
RESPONSES_FILE = f"{DATA_DIR}/responses.csv"
SURVEYS_FILE = f"{DATA_DIR}/surveys.csv"
SURVEY_COLS = ["survey_id", "title", "subject", "teacher", "topic", "created", "classes", "questions", "status", "deadline"]
COMPLETIONS_FILE = f"{DATA_DIR}/completions.csv"
COMPLETION_COLS = ["timestamp", "student", "class", "subject", "survey_id"]
HELP_FILE = f"{DATA_DIR}/help_requests.csv"
HELP_COLS = ["date", "student", "class", "subject", "status"]


TEACHER_COLS = ["first_name", "last_name", "subject", "email", "username", "password", "active"]
STUDENT_COLS = ["first_name", "last_name", "class", "username", "password"]
RESPONSE_COLS = ["timestamp", "class", "student", "subject", "teacher",
                 "understood", "difficult_part", "clarity", "needs_example",
                 "organised", "enjoyed", "repeat", "survey_id", "code"]
def _load_classes():
    """Class names come from the database (Admin > Classes). The list is changed in place
    when the Admin adds or removes a class, so every page sees the new list at once."""
    from utils.database import get_conn, init_db
    init_db()
    conn = get_conn()
    names = [r["name"] for r in conn.execute("SELECT name FROM classes ORDER BY name")]
    conn.close()
    return names


CLASSES = _load_classes()
def _load_subjects():
    """Subjects come from the database: the 16 school subjects first, then any others."""
    from utils.database import DEFAULT_SUBJECTS, get_conn
    conn = get_conn()
    names = [r["name"] for r in conn.execute("SELECT name FROM subjects")]
    conn.close()
    return [s for s in DEFAULT_SUBJECTS if s in names] + sorted(s for s in names if s not in DEFAULT_SUBJECTS)


SUBJECTS = _load_subjects()

# Ready-made questions the host can pick from
QUESTION_BANK = {
    "understood": {  # the saved answers keep the old values; students and reports see the labels
        "text": "How well did you understand this lesson?",
        "type": "choice",
        "options": ["Yes, completely", "Partly", "No"],
        "labels": {"Yes, completely": "Fully understood", "Partly": "Partially understood",
                   "No": "Did not understand"},
    },
    "difficult_part": {
        "text": "Which part of the lesson did you find difficult?",
        "type": "text",
    },
    "clarity": {
        "text": "Was the teacher's explanation clear? (1 = not clear, 5 = very clear)",
        "type": "scale",
    },
    "needs_example": {
        "text": "Do you need another example on this topic?",
        "type": "yesno",
    },
    "organised": {
        "text": "Was the lesson organised and easy to follow?",
        "type": "yesno",
    },
    "enjoyed": {
        "text": "Which part of the lesson did you enjoy most?",
        "type": "text",
    },
    "repeat": {
        "text": "What would you like the teacher to explain again?",
        "type": "text",
    },
}



def _load_custom_questions():
    """Questions the Admin wrote in the survey builder are added to the bank (kept in the database)."""
    import json
    from utils.database import get_conn
    conn = get_conn()
    for r in conn.execute("SELECT key, text, type, options FROM custom_questions"):
        QUESTION_BANK[r["key"]] = {"text": r["text"], "type": r["type"], "custom": True,
                                   **({"options": json.loads(r["options"] or "[]")}
                                      if r["type"] in ("choice", "multiple") else {})}
    conn.close()


_load_custom_questions()

DEFAULT_QUESTIONS = ["understood", "difficult_part", "clarity", "needs_example"]
MAX_ANSWER_CHARS = 500
HOST_PASSWORD = st.secrets["HOST_PASSWORD"]






def answer_label(key, value):
    """How an answer is shown on screen (e.g. 'Yes, completely' -> 'Fully understood')."""
    return QUESTION_BANK.get(key, {}).get("labels", {}).get(value, value)
