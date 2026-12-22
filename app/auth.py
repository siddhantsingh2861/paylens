import hashlib
import hmac
import secrets
import time

SESSION_SECONDS = 8 * 3600
ITERATIONS = 200_000


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt = stored.split("$")[0]
    return hmac.compare_digest(hash_password(password, salt), stored)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(con, username: str) -> str:
    token = secrets.token_urlsafe(32)
    con.execute("INSERT INTO sessions VALUES (?,?,?)", (_digest(token), username, time.time() + SESSION_SECONDS))
    return token


def user_for(con, token: str | None):
    if not token:
        return None
    row = con.execute(
        'SELECT u.username, u.role, u.country, u.bu, u."function" FROM sessions s JOIN users u USING (username) '
        'WHERE s.token_hash=? AND s.expires>?', (_digest(token), time.time())).fetchone()
    return dict(row) if row else None


def destroy_session(con, token: str):
    con.execute("DELETE FROM sessions WHERE token_hash=?", (_digest(token),))
