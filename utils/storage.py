import os

import pandas as pd

from utils.auth import hash_password, new_password
from utils.config import (
    CLASSES, COMPLETION_COLS, COMPLETIONS_FILE, STUDENTS_FILE,
    STUDENT_COLS, TEACHERS_FILE, TEACHER_COLS,
)

def load_data(path, columns):
    if os.path.exists(path):
        df = pd.read_csv(path, dtype=str).fillna("")
        for col in columns:
            if col not in df.columns:
                df[col] = ""
        return df
    return pd.DataFrame(columns=columns)


def save_data(df, path):
    df.to_csv(path, index=False)


def load_demo_data():
    teachers = pd.DataFrame([
        {"first_name": "Ayse", "last_name": "Yilmaz", "subject": "Turkish", "email": "ayse@example.com"},
        {"first_name": "Mehmet", "last_name": "Kaya", "subject": "Math", "email": "mehmet@example.com"},
        {"first_name": "Emma", "last_name": "Brown", "subject": "English", "email": "emma@example.com"},
    ])
    first = ["Ali", "Zeynep", "Can", "Elif", "Deniz", "Mert", "Selin", "Burak", "Defne", "Kerem"]
    last = ["Demir", "Sahin", "Celik", "Arslan", "Polat", "Aydin", "Koc", "Ozturk", "Yildiz", "Aksoy"]
    rows = []
    for ci, c in enumerate(CLASSES):
        for i in range(10):
            rows.append({"first_name": first[i], "last_name": last[(i + ci) % 10], "class": c})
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
    return pd.DataFrame(new_logins)
