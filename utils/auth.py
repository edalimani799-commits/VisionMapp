import hashlib
import hmac
import secrets

ITERATIONS = 120_000  # makes guessing passwords very slow for attackers
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i, so passwords are easy to read


def hash_password(password, salt=None):
    """Turns a password into a secure hash (PBKDF2). The real password is never stored."""
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS).hex()
    return f"pbkdf2${ITERATIONS}${salt}${digest}"


def check_password(password, stored):
    """Checks a typed password against the stored hash."""
    parts = str(stored or "").split("$")
    try:
        if len(parts) == 4 and parts[0] == "pbkdf2":
            _, rounds, salt, digest = parts
            test = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds)).hex()
            return hmac.compare_digest(test, digest)
        if len(parts) == 2:  # old format (before 28 Nov), kept so nothing breaks
            salt, digest = parts
            test = hashlib.sha256((salt + password).encode()).hexdigest()
            return hmac.compare_digest(test, digest)
    except ValueError:
        return False
    return False


def new_password(length=8):
    """Creates a random password like 'k7m2px9a'."""
    return "".join(secrets.choice(ALPHABET) for _ in range(length))
