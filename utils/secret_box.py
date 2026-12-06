"""
Password safe for the Admin (decided 6 Dec).

Logins are still checked with the one-way hash (PBKDF2) like before.
In addition, every NEW password is kept ENCRYPTED (Fernet / AES), so that the
Admin can look it up again later - only after typing the Admin password again,
and every look-up is written to the audit log.

  - The key is in .streamlit/secrets.toml (PASSWORD_KEY), which is never uploaded to GitHub.
  - Without the key, the database alone shows no password.
  - Needs the 'cryptography' package:  ./venv/bin/pip install cryptography
"""
import streamlit as st


def _box():
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        return None
    key = st.secrets.get("PASSWORD_KEY", "")
    if not key:
        return None
    try:
        return Fernet(key.encode())
    except ValueError:
        return None


def available():
    return _box() is not None


def lock(password):
    """Encrypts a password. Returns None when the safe is not set up (then nothing is kept)."""
    box = _box()
    return box.encrypt(password.encode()).decode() if box else None


def unlock(token):
    """Decrypts a stored password. Returns '' if it cannot be read."""
    box = _box()
    if not box or not token:
        return ""
    try:
        return box.decrypt(token.encode()).decode()
    except Exception:
        return ""
