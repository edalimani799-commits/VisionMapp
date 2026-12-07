"""
VisionMap AI – the student's private answer-code vault (7 Dec).

After a survey, a student gets a private answer code. To let the student see their own answers later
WITHOUT the school being able to link students to answers, the code is encrypted with a key that is
made from the student's own password (PBKDF2). The key only exists in the student's open session.

  - Teachers never see anything of this.
  - Someone who reads the database (also the Admin) cannot decrypt it without the student's password.
  - If the Admin resets the password, the old entries can no longer be read: the student then uses the
    answer code itself, exactly as before.
"""
import base64
import hashlib

from utils.database import get_conn

ITERATIONS = 120_000


def make_key(password, student_id):
    """A key from the password. Called once at login; the key is kept only in the session."""
    raw = hashlib.pbkdf2_hmac("sha256", str(password).encode(), f"visionmap-vault-{int(student_id)}".encode(),
                              ITERATIONS)
    return base64.urlsafe_b64encode(raw).decode()


def _box(key):
    try:
        from cryptography.fernet import Fernet
        return Fernet(key.encode()) if key else None
    except (ImportError, ValueError):
        return None


def save_code(student_id, survey_id, code, key):
    box = _box(key)
    if box is None:
        return False
    conn = get_conn()
    try:
        with conn:
            conn.execute("INSERT INTO student_vault (student_id, survey_id, token) VALUES (?, ?, ?) "
                         "ON CONFLICT(student_id, survey_id) DO UPDATE SET token = excluded.token",
                         (int(student_id), survey_id, box.encrypt(code.encode()).decode()))
        return True
    finally:
        conn.close()


def read_code(student_id, survey_id, key):
    """The student's code for this survey, or '' (no entry, other password, or no key)."""
    box = _box(key)
    if box is None:
        return ""
    conn = get_conn()
    try:
        row = conn.execute("SELECT token FROM student_vault WHERE student_id = ? AND survey_id = ?",
                           (int(student_id), survey_id)).fetchone()
    finally:
        conn.close()
    if not row:
        return ""
    try:
        return box.decrypt(row["token"].encode()).decode()
    except Exception:
        return ""
