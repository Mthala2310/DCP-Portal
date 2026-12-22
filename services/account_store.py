"""SQLite storage for accounts and their authentication lifecycle."""

import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from datetime import datetime, timezone, timedelta
from typing import Any
from uuid import uuid4

from core.database import database


def timestamp() -> str:
    return datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d %H:%M:%S")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=32768, r=8, p=3, maxmem=64 * 1024 * 1024
    )
    return f"scrypt$32768$8$3${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, n, r, p, salt, digest = stored.split("$")
        if (algorithm, n, r, p) != ("scrypt", "32768", "8", "3"):
            return False
        calculated = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt),
            n=int(n), r=int(r), p=int(p), maxmem=64 * 1024 * 1024,
        )
        return hmac.compare_digest(calculated.hex(), digest)
    except (ValueError, TypeError):
        return False


def record_audit(
    username: str, action: str, target_sheet: str, record_id: str, summary: str,
    *, connection: sqlite3.Connection | None = None,
) -> None:
    values = (f"SQL-{uuid4().hex}", timestamp(), username, action, target_sheet, record_id, summary)
    statement = """INSERT INTO audit_logs (log_id, timestamp, username, action, target_sheet, record_id, summary_change)
                   VALUES (?, ?, ?, ?, ?, ?, ?)"""
    if connection is not None:
        connection.execute(statement, values)
        return
    with database() as conn:
        conn.execute(statement, values)


def list_accounts() -> list[dict[str, Any]]:
    with database() as conn:
        rows = conn.execute(
            """SELECT user_id, username, nama_lengkap, role, status, last_login
               FROM users ORDER BY username COLLATE NOCASE"""
        ).fetchall()
        return [dict(row) for row in rows]


def import_audit_logs(rows: list[dict[str, Any]]) -> int:
    """Persist GAS audit entries idempotently, including older IDs that may collide."""
    fields = ("log_id", "timestamp", "username", "action", "target_sheet", "record_id", "summary_change")
    with database() as conn:
        before = conn.total_changes
        for row in rows:
            values = [str(row.get(key) or "") for key in fields]
            fingerprint = hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()
            conn.execute(
                "INSERT OR IGNORE INTO audit_logs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("GAS-" + fingerprint, *values[1:], values[0]),
            )
        return conn.total_changes - before


def list_audit_logs() -> list[dict[str, Any]]:
    with database() as conn:
        rows = conn.execute("SELECT * FROM audit_logs ORDER BY timestamp DESC, rowid DESC").fetchall()
        return [dict(row, log_id=row["source_log_id"] or row["log_id"]) for row in rows]


def find_account(username: str) -> dict[str, Any] | None:
    with database() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return dict(row) if row else None


def finish_login(account: dict[str, Any], max_age: int, updated_hash: str | None = None) -> dict[str, Any] | None:
    """Record a verified login only if the account was not changed during verification."""
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (account["user_id"],)).fetchone()
        if not row or row["status"] != "Active":
            return None
        if row["password_hash"] != account["password_hash"] or row["legacy_gas"] != account["legacy_gas"]:
            return None
        if updated_hash:
            conn.execute(
                "UPDATE users SET password_hash = ?, legacy_gas = 0 WHERE user_id = ?",
                (updated_hash, row["user_id"]),
            )
        conn.execute("UPDATE users SET last_login = ? WHERE user_id = ?", (timestamp(), row["user_id"]))
        record_audit(row["username"], "LOGIN", "users", row["user_id"], "Login ke Workspace", connection=conn)
        user = {key: row[key] for key in ("user_id", "username", "nama_lengkap", "role")}
        user["session_token"] = _insert_session(conn, row["user_id"], max_age)
        return user


def create_account(actor: str, username: str, password: str, name: str, role: str, status: str) -> str:
    user_id = f"USR-{uuid4().hex[:12].upper()}"
    password_hash = hash_password(password)
    try:
        with database() as conn:
            conn.execute(
                """INSERT INTO users (user_id, username, nama_lengkap, password_hash, role, status)
                   VALUES (?, ?, ?, ?, ?, ?)""", (user_id, username, name, password_hash, role, status),
            )
            record_audit(actor, "CREATE_USER", "users", user_id, f"Tambah user: {username}", connection=conn)
    except sqlite3.IntegrityError as exc:
        raise ValueError("Username sudah terdaftar atau data akun tidak valid.") from exc
    return user_id


def update_account(actor: str, user_id: str, changes: dict[str, Any]) -> None:
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            raise ValueError("User tidak ditemukan.")
        name = changes.get("nama_lengkap", row["nama_lengkap"])
        role = changes.get("role", row["role"])
        if role == "PIC" and row["role"] != "PIC":
            raise ValueError("Role yang tersedia untuk akun ini adalah Admin dan Viewer.")
        status = changes.get("status", row["status"])
        password = changes.get("password")
        password_hash = hash_password(password) if password else row["password_hash"]
        conn.execute(
            """UPDATE users SET nama_lengkap = ?, role = ?, status = ?,
                 password_hash = ?, legacy_gas = ? WHERE user_id = ?""",
            (name, role, status, password_hash, 0 if password else row["legacy_gas"], user_id),
        )
        if password or role != row["role"] or status != row["status"]:
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        record_audit(actor, "UPDATE_USER", "users", user_id, f"Update user: {row['username']}", connection=conn)


def delete_account(actor: str, user_id: str) -> None:
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT username FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            raise ValueError("User tidak ditemukan.")
        conn.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
        record_audit(actor, "DELETE_USER", "users", user_id, f"Hapus user: {row['username']}", connection=conn)


def _insert_session(conn: sqlite3.Connection, user_id: str, max_age: int) -> str:
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    now = int(time.time())
    conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
    conn.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token_hash, user_id, now + max_age))
    return token


def create_session(user_id: str, max_age: int) -> str:
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT status FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not row or row["status"] != "Active":
            raise ValueError("Akun tidak aktif.")
        return _insert_session(conn, user_id, max_age)


def session_user(token: str) -> dict[str, Any] | None:
    if not token:
        return None
    with database() as conn:
        row = conn.execute(
            """SELECT u.user_id, u.username, u.nama_lengkap, u.role
               FROM sessions s JOIN users u ON u.user_id = s.user_id
               WHERE s.token_hash = ? AND s.expires_at > ? AND u.status = 'Active'""",
            (hashlib.sha256(token.encode()).hexdigest(), int(time.time())),
        ).fetchone()
        return dict(row) if row else None


def revoke_session(token: str) -> None:
    if not token:
        return
    with database() as conn:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        row = conn.execute(
            "SELECT u.user_id, u.username FROM sessions s JOIN users u ON u.user_id = s.user_id WHERE s.token_hash = ?",
            (token_hash,),
        ).fetchone()
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
        if row:
            record_audit(row["username"], "LOGOUT", "users", row["user_id"], "Logout dari Workspace", connection=conn)
