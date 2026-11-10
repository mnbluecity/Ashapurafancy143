"""
Ashapura Jewels - Production Initialization and Readiness Check Script
Run this script to verify that database tables, directories, permissions,
and environment settings are properly configured before launching in production.

Usage:
    python scripts/init_production.py
"""

import os
import sys
import sqlite3
from pathlib import Path

# Set UTF-8 for console output on Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

try:
    from app import (
        app,
        DATA_DIR,
        UPLOADS_DIR,
        DATABASE_PATH,
        init_sqlite_db,
        ensure_seed_data
    )
except ImportError as e:
    print(f"[FAIL] Failed to import from app.py: {e}")
    sys.exit(1)


def check_python_version():
    print(f"Python version: {sys.version.split()[0]}")
    if sys.version_info < (3, 9):
        print("  [WARN] Python 3.9+ is recommended for modern Flask and Gunicorn.")
    else:
        print("  [OK] Python version supported.")


def check_directories():
    print("\nChecking directories and write permissions...")
    for label, path in [("Data directory", DATA_DIR), ("Uploads directory", UPLOADS_DIR)]:
        os.makedirs(path, exist_ok=True)
        test_file = os.path.join(path, ".write_test_tmp")
        try:
            with open(test_file, "w") as f:
                f.write("test")
            os.remove(test_file)
            print(f"  [OK] {label}: {path} (writable)")
        except Exception as e:
            print(f"  [FAIL] {label}: {path} (NOT writable: {e})")
            return False
    return True


def check_secret_key():
    print("\nChecking Secret Key configuration...")
    secret = app.secret_key
    insecure_defaults = [
        "super-secret-production-key-change-this",
        "dev-secret-key-change-in-production-ashapura-jewels",
        "change-me",
        "secret",
        ""
    ]
    if not secret or secret in insecure_defaults:
        print("  [WARN] FLASK_SECRET_KEY is using a default or insecure value!")
        print("         In production, set a strong random FLASK_SECRET_KEY in your environment variables.")
    else:
        print("  [OK] Custom FLASK_SECRET_KEY detected.")


def check_database():
    print("\nChecking SQLite database integrity...")
    ensure_seed_data()
    init_sqlite_db()

    if not os.path.exists(DATABASE_PATH):
        print(f"  [FAIL] Database file not found at: {DATABASE_PATH}")
        return False

    print(f"  [OK] Database file exists: {DATABASE_PATH}")
    try:
        conn = sqlite3.connect(DATABASE_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        tables = ["products", "orders", "settings", "shipping_states", "admin_users"]
        for table in tables:
            cursor.execute(f"SELECT COUNT(*) as cnt FROM {table}")
            cnt = cursor.fetchone()["cnt"]
            print(f"  [OK] Table '{table}': {cnt} records found.")

        conn.close()
        return True
    except Exception as e:
        print(f"  [FAIL] SQLite error: {e}")
        return False


def main():
    print("=" * 60)
    print("Ashapura Jewels - Production Readiness Verification")
    print("=" * 60)

    check_python_version()
    dirs_ok = check_directories()
    check_secret_key()
    db_ok = check_database()

    print("\n" + "=" * 60)
    if dirs_ok and db_ok:
        print("[SUCCESS] ALL PRODUCTION CHECKS PASSED!")
        print("Your application is ready to run with Gunicorn in production.")
        print("Command: gunicorn app:app --workers 2 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT")
    else:
        print("[FAIL] SOME CHECKS FAILED. Please review the errors above before deploying.")
    print("=" * 60)


if __name__ == "__main__":
    main()
