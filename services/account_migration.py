"""One-time migration from the existing Google Sheets user directory."""

import argparse
import asyncio
from getpass import getpass

from core.database import database, initialize_database
from services.account_store import create_account, import_audit_logs
from services.gas_client import _call_gas


async def import_accounts() -> int:
    """Import account metadata once without transferring password hashes."""
    initialize_database()
    with database() as conn:
        if conn.execute("SELECT 1 FROM metadata WHERE key = 'users_imported'").fetchone():
            return 0
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise ValueError("Database sudah berisi akun. Impor awal tidak dapat menimpa akun SQLite.")

    actor = {"username": "sqlite-migration", "role": "Admin", "user_id": "SYSTEM"}
    response = await _call_gas("POST", "manageUsers", {"op": "list", "actor": actor})
    if not response or not response.get("ok") or not isinstance(response.get("users"), list):
        raise ValueError("Daftar akun GAS tidak bisa diambil. Database belum dialihkan.")

    rows = []
    for user in response["users"]:
        user_id = str(user.get("user_id") or "").strip()
        username = str(user.get("username") or "").strip().lower()
        if not user_id or not username:
            raise ValueError("Daftar akun GAS berisi ID atau username kosong.")
        role = {"admin": "Admin", "pic": "PIC", "viewer": "Viewer"}.get(str(user.get("role")).lower())
        if not role:
            raise ValueError("Role akun GAS tidak dikenal.")
        status = "Active" if str(user.get("status")).strip().lower() == "active" else "Inactive"
        rows.append((
            user_id, username, str(user.get("nama_lengkap") or username), "",
            role, status, str(user.get("last_login") or ""), 1,
        ))
    if not any(row[4] == "Admin" and row[5] == "Active" for row in rows):
        raise ValueError("Impor dibatalkan karena tidak ada akun Admin aktif.")
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM metadata WHERE key = 'users_imported'").fetchone():
            return 0
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise ValueError("Database sudah berisi akun.")
        conn.executemany(
            """INSERT INTO users (user_id, username, nama_lengkap, password_hash,
                  role, status, last_login, legacy_gas) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            rows,
        )
        conn.execute("INSERT INTO metadata VALUES ('users_imported', '1')")
    return len(rows)


async def import_gas_audit(actor: dict | None = None) -> int:
    """Copy available operational audit entries to SQLite without deleting GAS history."""
    response = await _call_gas("POST", "getAuditLog", {
        "limit": 2000,
        "actor": actor or {"username": "sqlite-migration", "role": "Admin", "user_id": "SYSTEM"},
    })
    if not response or not response.get("ok") or not isinstance(response.get("items"), list):
        raise ValueError("Audit Log GAS tidak bisa diambil.")
    return import_audit_logs(response["items"])


def bootstrap_admin(username: str, name: str, password: str) -> None:
    initialize_database()
    if not username.strip() or not name.strip() or len(password) < 12:
        raise ValueError("Username dan nama wajib diisi. Password Admin minimal 12 karakter.")
    with database() as conn:
        if conn.execute("SELECT 1 FROM users WHERE role = 'Admin' AND status = 'Active'").fetchone():
            raise ValueError("Admin aktif sudah tersedia. Kelola akun melalui User Management.")
    create_account("system", username.strip().lower(), password, name.strip(), "Admin", "Active")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("import-gas", help="Import akun lama, lalu tingkatkan hash pada login pertama")
    sub.add_parser("import-audit", help="Salin riwayat audit dari Apps Script ke SQLite")
    bootstrap = sub.add_parser("bootstrap-admin", help="Buat Admin untuk instalasi baru")
    bootstrap.add_argument("--username", required=True)
    bootstrap.add_argument("--name", required=True)
    args = parser.parse_args()
    try:
        if args.command == "import-gas":
            count = asyncio.run(import_accounts())
            print(f"Impor SQLite selesai. {count} akun baru.")
        elif args.command == "import-audit":
            initialize_database()
            count = asyncio.run(import_gas_audit())
            print(f"Impor SQLite selesai. {count} log baru.")
        else:
            password = getpass("Password Admin: ")
            if password != getpass("Ulangi password: "):
                raise ValueError("Password tidak sama.")
            bootstrap_admin(args.username, args.name, password)
            print("Akun Admin SQLite berhasil dibuat.")
    except (ValueError, OSError):
        # Do not display exception details from external services.
        raise SystemExit("Migrasi gagal. Periksa konfigurasi, ketersediaan GAS, dan isi database.") from None


if __name__ == "__main__":
    main()
