import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime

DELIVERY = "delivery"
ADMINISTRATOR = "administrator"
ROLES = frozenset({DELIVERY, ADMINISTRATOR})
SESSION_COOKIE = "balancebot_session"
DELIVERY_USER_ID = "11111111-1111-4111-8111-111111111111"
ADMIN_USER_ID = "22222222-2222-4222-8222-222222222222"
SIGN_IN_REQUIRED = "Sign in required."
FORBIDDEN = "You do not have permission to do that."
UNKNOWN_CREDENTIALS = "Those credentials are not recognized."

_DEFAULT_USERS = (
    (DELIVERY_USER_ID, "delivery", "delivery", DELIVERY, "Ada"),
    (ADMIN_USER_ID, "admin", "admin", ADMINISTRATOR, "Administrator"),
)
_DUMMY_HASH = "pbkdf2_sha256$" + ("00" * 16) + "$" + ("00" * 32)


def ensure_auth_schema(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            name TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS station_edits (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            document TEXT NOT NULL
        )
        """
    )
    count = connection.execute("SELECT COUNT(*) AS count FROM users").fetchone()["count"]
    if count:
        return
    for user_id, username, password, role, name in _DEFAULT_USERS:
        connection.execute(
            """
            INSERT INTO users (id, username, password_hash, role, name)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, username, hash_password(password), role, name),
        )


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = secrets.token_bytes(16) if salt is None else salt
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 120_000)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, _digest = stored.split("$", 2)
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    return hmac.compare_digest(hash_password(password, salt), stored)


def authenticate(connection: sqlite3.Connection, username: str, password: str) -> dict | None:
    cleaned = username.strip() if isinstance(username, str) else ""
    row = connection.execute("SELECT * FROM users WHERE username = ?", (cleaned,)).fetchone()
    stored = row["password_hash"] if row is not None else _DUMMY_HASH
    if not isinstance(password, str) or not verify_password(password, stored) or row is None:
        return None
    return _public_user(row)


def start_session(connection: sqlite3.Connection, user_id: str, at: datetime) -> str:
    token = secrets.token_urlsafe(32)
    connection.execute(
        "INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
        (token, user_id, at.isoformat(timespec="seconds")),
    )
    connection.commit()
    return token


def end_session(connection: sqlite3.Connection, token: str | None) -> None:
    if token:
        connection.execute("DELETE FROM sessions WHERE token = ?", (token,))
        connection.commit()


def user_for_token(connection: sqlite3.Connection, token: str | None) -> dict | None:
    if not token:
        return None
    row = connection.execute(
        """
        SELECT users.id, users.username, users.role, users.name
        FROM sessions
        JOIN users ON users.id = sessions.user_id
        WHERE sessions.token = ?
        """,
        (token,),
    ).fetchone()
    if row is None:
        return None
    return _public_user(row)


def _public_user(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "username": row["username"],
        "role": row["role"],
        "name": row["name"],
    }
