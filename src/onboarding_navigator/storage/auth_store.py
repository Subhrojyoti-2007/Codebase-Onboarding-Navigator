"""SQLite-backed user account and session store for Navigator authentication."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return salt.hex(), digest.hex()


class AuthStore:
    """Persists registered users, GitHub OAuth accounts, and active sessions in navigator.db."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "navigator.db"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS auth_users (
                    user_id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    provider TEXT NOT NULL DEFAULT 'local',
                    github_login TEXT,
                    avatar_url TEXT,
                    password_salt TEXT,
                    password_hash TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS auth_sessions (
                    token TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    oauth_session TEXT,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES auth_users(user_id)
                )
                """
            )

    def register_local_user(self, email: str, name: str, password: str) -> dict[str, Any]:
        norm_email = email.strip().lower()
        clean_name = name.strip() or norm_email.split("@")[0]
        if "@" not in norm_email or len(norm_email) < 4:
            raise ValueError("Please enter a valid email address.")
        if len(password) < 6:
            raise ValueError("Password must be at least 6 characters.")

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT user_id FROM auth_users WHERE email = ?", (norm_email,)
            ).fetchone()
            if existing:
                raise ValueError("An account with this email already exists. Please sign in.")

            user_id = f"usr_{secrets.token_hex(8)}"
            salt_hex, hash_hex = _hash_password(password)
            now_iso = _utc_now().isoformat()
            conn.execute(
                """
                INSERT INTO auth_users (
                    user_id, email, name, provider, github_login, avatar_url,
                    password_salt, password_hash, created_at
                ) VALUES (?, ?, ?, 'local', NULL, NULL, ?, ?, ?)
                """,
                (user_id, norm_email, clean_name, salt_hex, hash_hex, now_iso),
            )
        return self.get_user_by_id(user_id)  # type: ignore[return-value]

    def authenticate_local_user(self, email: str, password: str) -> dict[str, Any]:
        norm_email = email.strip().lower()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM auth_users WHERE email = ?", (norm_email,)
            ).fetchone()
        if not row or not row["password_salt"] or not row["password_hash"]:
            raise ValueError("Invalid email or password.")

        _, candidate_hex = _hash_password(password, row["password_salt"])
        if not hmac.compare_digest(candidate_hex, row["password_hash"]):
            raise ValueError("Invalid email or password.")
        return self._row_to_user(row)

    def upsert_github_user(
        self,
        login: str,
        name: str | None = None,
        email: str | None = None,
        avatar_url: str | None = None,
    ) -> dict[str, Any]:
        clean_login = login.strip()
        synthetic_email = (email or f"{clean_login}@users.noreply.github.com").strip().lower()
        display_name = (name or clean_login).strip()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM auth_users WHERE github_login = ? OR email = ?",
                (clean_login, synthetic_email),
            ).fetchone()
            if row:
                conn.execute(
                    """
                    UPDATE auth_users
                    SET name = ?, avatar_url = COALESCE(?, avatar_url), github_login = ?
                    WHERE user_id = ?
                    """,
                    (display_name, avatar_url, clean_login, row["user_id"]),
                )
                user_id = row["user_id"]
            else:
                user_id = f"gh_{secrets.token_hex(8)}"
                conn.execute(
                    """
                    INSERT INTO auth_users (
                        user_id, email, name, provider, github_login, avatar_url,
                        password_salt, password_hash, created_at
                    ) VALUES (?, ?, ?, 'github', ?, ?, NULL, NULL, ?)
                    """,
                    (
                        user_id,
                        synthetic_email,
                        display_name,
                        clean_login,
                        avatar_url,
                        _utc_now().isoformat(),
                    ),
                )
        return self.get_user_by_id(user_id)  # type: ignore[return-value]

    def create_session(
        self, user_id: str, oauth_session: str | None = None, ttl_days: int = 14
    ) -> str:
        token = secrets.token_urlsafe(32)
        now = _utc_now()
        exp = now + timedelta(days=ttl_days)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO auth_sessions (token, user_id, oauth_session, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (token, user_id, oauth_session, now.isoformat(), exp.isoformat()),
            )
        return token

    def get_session(self, token: str) -> tuple[dict[str, Any], str | None] | None:
        if not token:
            return None
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT s.token, s.oauth_session, s.expires_at, u.*
                FROM auth_sessions s
                JOIN auth_users u ON u.user_id = s.user_id
                WHERE s.token = ?
                """,
                (token,),
            ).fetchone()
            if not row:
                return None
            exp = datetime.fromisoformat(row["expires_at"])
            if exp < _utc_now():
                conn.execute("DELETE FROM auth_sessions WHERE token = ?", (token,))
                return None
            return self._row_to_user(row), row["oauth_session"]

    def revoke_session(self, token: str) -> None:
        if not token:
            return
        with self._connect() as conn:
            conn.execute("DELETE FROM auth_sessions WHERE token = ?", (token,))

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM auth_users WHERE user_id = ?", (user_id,)
            ).fetchone()
        return self._row_to_user(row) if row else None

    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "user_id": row["user_id"],
            "email": row["email"],
            "name": row["name"],
            "provider": row["provider"],
            "github_login": row["github_login"],
            "avatar_url": row["avatar_url"],
            "created_at": row["created_at"],
        }
