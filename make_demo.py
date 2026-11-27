import os
import random
from datetime import datetime, timedelta

import pandas as pd

random.seed(42)
os.makedirs("data", exist_ok=True)

CLASSES = ["1A", "1B", "2A", "2B"]
FIRST = ["Ali", "Zeynep", "Can", "Elif", "Deniz", "Mert", "Selin", "Burak", "Defne", "Kerem"]
LAST = ["Demir", "Sahin", "Celik", "Arslan", "Polat", "Aydin", "Koc", "Ozturk", "Yildiz", "Aksoy"]

TEACHERS = {"Turkish": "Ayse Yilmaz", "Math": "Mehmet Kaya", "English": "Emma Brown"}

DIFFICULT = {
    "Turkish": ["Paragraph questions", "Verb tenses", "Writing essays", "Punctuation rules"],
    "Math": ["Fractions", "Quadratic equations", "Word problems", "Reading graphs"],
    "English": ["Past perfect tense", "Phrasal verbs", "Reading comprehension", "Writing essays"],
}

# Starting level of understanding and how it changes each day
BASE_YES = {"Turkish": 0.70, "Math": 0.35, "English": 0.55}
TREND = {"Turkish": -0.04, "Math": 0.05, "English": 0.0}

# Same students as the demo button in the app
students = []
for ci, c in enumerate(CLASSES):
    for i in range(10):
        students.append((f"{FIRST[i]} {LAST[(i + ci) % 10]}", c))

rows = []
for days_ago in range(6, -1, -1):
    for subject, teacher in TEACHERS.items():
        p_yes = BASE_YES[subject] + TREND[subject] * (6 - days_ago)
        p_yes = min(max(p_yes, 0.1), 0.9)
        p_no = (1 - p_yes) * 0.3
        p_part = 1 - p_yes - p_no

        for name, cls in random.sample(students, random.randint(15, 25)):
            understood = random.choices(
                ["Yes, completely", "Partly", "No"], [p_yes, p_part, p_no])[0]
            clarity = round(random.gauss(2 + 3 * p_yes, 0.9))
            clarity = min(max(clarity, 1), 5)
            needs = "Yes" if random.random() < (1 - p_yes + 0.1) else "No"
            difficult = random.choice(DIFFICULT[subject]) if understood != "Yes, completely" else ""

            moment = datetime.now() - timedelta(days=days_ago)
            moment = moment.replace(hour=random.randint(9, 15), minute=random.randint(0, 59), second=0)

            rows.append({
                "timestamp": moment.strftime("%Y-%m-%d %H:%M:%S"),
                "class": cls,
                "student": f"{name} ({cls})",
                "subject": subject,
                "teacher": teacher,
                "understood": understood,
                "difficult_part": difficult,
                "clarity": str(clarity),
                "needs_example": needs,
            })

pd.DataFrame(rows).to_csv("data/responses.csv", index=False)
print("Done! Created", len(rows), "demo responses.")
