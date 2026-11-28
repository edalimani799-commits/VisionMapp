"""
Creates DEMO answers for the VisionMapp competition prototype.
Everything made here is sample data (the app shows a "Demo mode" warning).

It uses the real students, teachers and published surveys from the data folder
and follows the same privacy rules as the real app:
  - responses.csv     -> the answers: no names, only the date (no time), rows shuffled
  - completions.csv   -> who answered which survey: no answers
  - help_requests.csv -> a few sample help requests: no answers
"""
import os
import random
from datetime import datetime, timedelta

import pandas as pd

random.seed(42)
DATA = "data"

students = pd.read_csv(f"{DATA}/students.csv", dtype=str).fillna("")
teachers = pd.read_csv(f"{DATA}/teachers.csv", dtype=str).fillna("")
if os.path.exists(f"{DATA}/surveys.csv"):
    surveys = pd.read_csv(f"{DATA}/surveys.csv", dtype=str).fillna("")
else:
    surveys = pd.DataFrame(columns=["survey_id", "subject", "classes", "created", "status"])
published = surveys[surveys["status"] == "published"]

# one teacher per subject (the first one registered for that subject)
TEACHER = {}
for _, t in teachers.iterrows():
    TEACHER.setdefault(t["subject"], f"{t['first_name']} {t['last_name']}")

DIFFICULT = {
    "Turkish": ["Paragraph questions", "Verb tenses", "Writing essays", "Punctuation rules"],
    "Math": ["Fractions", "Quadratic equations", "Word problems", "Reading graphs"],
    "English": ["Past perfect tense", "Phrasal verbs", "Reading comprehension", "Writing essays"],
}

# Starting level of understanding, how it changes each school day, and class differences
BASE_YES = {"Turkish": 0.72, "Math": 0.40, "English": 0.55}
TREND = {"Turkish": -0.012, "Math": 0.012, "English": 0.004}
CLASS_SHIFT = {"1A": 0.05, "1B": -0.15, "2A": 0.0, "2B": 0.05}
# how often each class answers surveys (1.0 = very often): makes the participation map realistic
ENGAGE = {"1A": 1.0, "1B": 0.75, "2A": 0.9, "2B": 0.35}
DAYS = 28  # about four weeks of lessons

today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
responses, completions = [], []

for days_ago in range(DAYS, 0, -1):
    day = today - timedelta(days=days_ago)
    if day.weekday() >= 5:
        continue  # no school at the weekend
    day_s = day.strftime("%Y-%m-%d")

    for subject, teacher in TEACHER.items():
        # surveys of this subject that were already published on this day
        open_surveys = published[(published["subject"] == subject) & (published["created"].str[:10] <= day_s)]
        day_rate = random.uniform(0.55, 0.85)
        for _, s in students.iterrows():
            cls = s["class"]
            if random.random() > day_rate * ENGAGE.get(cls, 0.8):
                continue  # this student did not answer today
            survey_id = ""
            for _, sv in open_surveys.iterrows():
                if cls in sv["classes"].split(","):
                    survey_id = sv["survey_id"]

            p_yes = BASE_YES.get(subject, 0.5) + TREND.get(subject, 0) * (DAYS - days_ago) + CLASS_SHIFT.get(cls, 0)
            p_yes = min(max(p_yes, 0.1), 0.9)
            p_no = (1 - p_yes) * 0.3
            understood = random.choices(["Yes, completely", "Partly", "No"],
                                        [p_yes, 1 - p_yes - p_no, p_no])[0]
            clarity = min(max(round(random.gauss(2 + 3 * p_yes, 0.9)), 1), 5)
            needs = "Yes" if random.random() < (1 - p_yes + 0.1) else "No"
            difficult = ""
            if understood != "Yes, completely":
                difficult = random.choice(DIFFICULT.get(subject, ["General topic"]))

            # 1) anonymous answer: no name, only the date
            responses.append({
                "timestamp": day_s, "class": cls, "student": "", "subject": subject,
                "teacher": teacher, "understood": understood, "difficult_part": difficult,
                "clarity": str(clarity), "needs_example": needs,
            })
            # 2) completion record: who answered, but no answers
            moment = day.replace(hour=random.randint(9, 15), minute=random.randint(0, 59),
                                 second=random.randint(0, 59))
            completions.append({
                "timestamp": moment.strftime("%Y-%m-%d %H:%M:%S"),
                "student": f"{s['first_name']} {s['last_name']} ({cls})",
                "class": cls, "subject": subject, "survey_id": survey_id,
            })

# shuffle the answers so their order cannot be matched with completions.csv
answers = pd.DataFrame(responses).sample(frac=1, random_state=7)
answers.to_csv(f"{DATA}/responses.csv", index=False)
pd.DataFrame(completions).sort_values("timestamp").to_csv(f"{DATA}/completions.csv", index=False)

# 3) a few sample help requests (no answers are stored here)
helps = []
recent = sorted({c["timestamp"][:10] for c in completions})[-5:]
for n, (_, s) in enumerate(students.sample(3, random_state=3).iterrows()):
    helps.append({
        "date": random.choice(recent),
        "student": f"{s['first_name']} {s['last_name']} ({s['class']})",
        "class": s["class"], "subject": random.choice(list(TEACHER)),
        "status": "handled" if n == 2 else "open",
    })
pd.DataFrame(helps).to_csv(f"{DATA}/help_requests.csv", index=False)

print(f"Done! Created {len(answers)} demo answers, {len(completions)} completion records "
      f"and {len(helps)} help requests.")