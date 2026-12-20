"""SQLite user storage for local prototype authentication."""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app.paths import PROJECT_DIR


def auth_db_path() -> Path:
    configured = os.getenv("AUTH_DB_PATH", "data/auth/users.db")
    path = Path(configured).expanduser()
    return path if path.is_absolute() else PROJECT_DIR / path


@contextmanager
def _connect():
    path = auth_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_auth_db() -> None:
    """Create the schema if needed; never replace or clear an existing database."""
    with _connect() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                created_at TEXT NOT NULL
            )
        """)


def create_user(username: str, password_hash: str, role: str, is_active: bool = True) -> int:
    if role not in {"admin", "user"}:
        raise ValueError("Role must be admin or user.")
    init_auth_db()
    try:
        with _connect() as connection:
            cursor = connection.execute(
                "INSERT INTO users (username, password_hash, role, is_active, created_at) VALUES (?, ?, ?, ?, ?)",
                (username, password_hash, role, int(is_active), datetime.now(timezone.utc).isoformat()),
            )
            return int(cursor.lastrowid)
    except sqlite3.IntegrityError as error:
        raise ValueError("Username already exists.") from error


def get_user_by_username(username: str):
    init_auth_db()
    with _connect() as connection:
        row = connection.execute(
            "SELECT id, username, password_hash, role, is_active, created_at FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    return dict(row) if row else None


def get_user_by_id(user_id: int):
    init_auth_db()
    with _connect() as connection:
        row = connection.execute(
            "SELECT id, username, password_hash, role, is_active, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    return dict(row) if row else None
