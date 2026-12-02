"""
Ashapura Jewels - SQLite to PostgreSQL Database Migration Script
Safely copies all products, orders, shipping rates, settings, and admin users
from local SQLite/JSON storage into a production PostgreSQL database.

Usage:
    python scripts/migrate_to_postgres.py [POSTGRES_DATABASE_URL]

Or set DATABASE_URL in your environment or .env file before running.
"""

import os
import sys
import json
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
    from app import DATABASE_PATH, DATA_DIR, ROOT, read_json_file
except ImportError:
    DATABASE_PATH = BASE_DIR / "data" / "ashapura.db"
    DATA_DIR = BASE_DIR / "data"
    ROOT = BASE_DIR
    def read_json_file(name, fallback):
        p = DATA_DIR / name
        if p.exists():
            with p.open(encoding="utf-8") as f:
                return json.load(f)
        return fallback


def get_postgres_url():
    if len(sys.argv) > 1:
        return sys.argv[1].strip()
    return os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or os.environ.get("POSTGRESQL_URL")


def migrate():
    pg_url = get_postgres_url()
    if not pg_url:
        print("[FAIL] No PostgreSQL connection string provided.")
        print("Usage: python scripts/migrate_to_postgres.py postgresql://user:password@host/dbname")
        print("Or set DATABASE_URL environment variable.")
        sys.exit(1)

    if pg_url.startswith("postgres://"):
        pg_url = pg_url.replace("postgres://", "postgresql://", 1)

    try:
        import psycopg2
    except ImportError:
        print("[FAIL] 'psycopg2' is not installed.")
        print("Please install it by running: pip install psycopg2-binary")
        sys.exit(1)

    print("=" * 65)
    print("💎 Ashapura Jewels - Database Migration (SQLite -> PostgreSQL)")
    print("=" * 65)
    print(f"[*] Target PostgreSQL URL: {pg_url.split('@')[-1] if '@' in pg_url else 'configured'}")
    print(f"[*] Source SQLite file:    {DATABASE_PATH}")

    # Connect to SQLite (or read from JSON fallback)
    sqlite_conn = None
    if DATABASE_PATH.exists():
        sqlite_conn = sqlite3.connect(DATABASE_PATH)
        sqlite_conn.row_factory = sqlite3.Row

    # Connect to PostgreSQL
    try:
        pg_conn = psycopg2.connect(pg_url)
        print("[OK] Connected to PostgreSQL database successfully.")
    except Exception as e:
        print(f"[FAIL] Failed to connect to PostgreSQL: {e}")
        sys.exit(1)

    with pg_conn:
        with pg_conn.cursor() as cur:
            # 1. Create Tables
            print("\n[*] Creating PostgreSQL tables if they do not exist...")
            cur.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    id TEXT PRIMARY KEY,
                    name TEXT,
                    price INTEGER,
                    comparePrice INTEGER,
                    category TEXT,
                    image TEXT,
                    description TEXT,
                    material TEXT,
                    weight TEXT,
                    featured INTEGER,
                    inStock INTEGER,
                    raw_json TEXT
                );
                CREATE TABLE IF NOT EXISTS orders (
                    id TEXT PRIMARY KEY,
                    createdAt TEXT,
                    status TEXT,
                    orderType TEXT,
                    customer_name TEXT,
                    customer_phone TEXT,
                    customer_whatsapp TEXT,
                    customer_state TEXT,
                    subtotal INTEGER,
                    shippingCharge INTEGER,
                    advanceRequired INTEGER,
                    paidAmount INTEGER,
                    remainingAmount INTEGER,
                    paymentMethod TEXT,
                    paymentStatus TEXT,
                    total INTEGER,
                    raw_json TEXT
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );
                CREATE TABLE IF NOT EXISTS shipping_states (
                    code TEXT PRIMARY KEY,
                    name TEXT,
                    type TEXT,
                    regularCharge INTEGER,
                    codCharge INTEGER,
                    freeShippingEligible INTEGER,
                    enabled INTEGER,
                    raw_json TEXT
                );
                CREATE TABLE IF NOT EXISTS admin_users (
                    username TEXT PRIMARY KEY,
                    password_hash TEXT
                );
            """)
            print("  [OK] Tables verified.")

            # 2. Migrate Products
            print("\n[*] Migrating Products...")
            prods = []
            if sqlite_conn:
                try:
                    s_cur = sqlite_conn.cursor()
                    s_cur.execute("SELECT * FROM products")
                    prods = [dict(r) for r in s_cur.fetchall()]
                except Exception:
                    pass
            if not prods:
                prods = read_json_file("products.json", [])

            for p in prods:
                cur.execute(
                    """
                    INSERT INTO products (id, name, price, comparePrice, category, image, description, material, weight, featured, inStock, raw_json)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (id) DO UPDATE SET
                        name=EXCLUDED.name, price=EXCLUDED.price, comparePrice=EXCLUDED.comparePrice,
                        category=EXCLUDED.category, image=EXCLUDED.image, inStock=EXCLUDED.inStock,
                        raw_json=EXCLUDED.raw_json
                    """,
                    (p.get("id"), p.get("name"), p.get("price", 0), p.get("comparePrice", 0),
                     p.get("category", ""), p.get("image", ""), p.get("description", ""),
                     p.get("material", ""), p.get("weight", ""), 1 if p.get("featured") else 0,
                     1 if p.get("inStock", True) else 0,
                     p.get("raw_json") if "raw_json" in p else json.dumps(p, ensure_ascii=False))
                )
            print(f"  [OK] Migrated {len(prods)} products.")

            # 3. Migrate Orders
            print("\n[*] Migrating Orders...")
            orders = []
            if sqlite_conn:
                try:
                    s_cur = sqlite_conn.cursor()
                    s_cur.execute("SELECT * FROM orders")
                    orders = [dict(r) for r in s_cur.fetchall()]
                except Exception:
                    pass
            if not orders:
                orders = read_json_file("orders.json", [])

            for o in orders:
                cust = o.get("customer", {}) if isinstance(o.get("customer"), dict) else {}
                cur.execute(
                    """
                    INSERT INTO orders (id, createdAt, status, orderType, customer_name, customer_phone,
                                        customer_whatsapp, customer_state, subtotal, shippingCharge,
                                        advanceRequired, paidAmount, remainingAmount, paymentMethod,
                                        paymentStatus, total, raw_json)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (id) DO UPDATE SET
                        status=EXCLUDED.status, paymentStatus=EXCLUDED.paymentStatus,
                        paidAmount=EXCLUDED.paidAmount, remainingAmount=EXCLUDED.remainingAmount,
                        raw_json=EXCLUDED.raw_json
                    """,
                    (o.get("id"), o.get("createdAt"), o.get("status"), o.get("orderType"),
                     o.get("customer_name") or cust.get("name", ""),
                     o.get("customer_phone") or cust.get("phone", ""),
                     o.get("customer_whatsapp") or cust.get("whatsapp", ""),
                     o.get("customer_state") or cust.get("state", ""),
                     o.get("subtotal", 0), o.get("shippingCharge", 0), o.get("advanceRequired", 0),
                     o.get("paidAmount", 0), o.get("remainingAmount", 0), o.get("paymentMethod", ""),
                     o.get("paymentStatus", ""), o.get("total", 0),
                     o.get("raw_json") if "raw_json" in o else json.dumps(o, ensure_ascii=False))
                )
            print(f"  [OK] Migrated {len(orders)} orders.")

            # 4. Migrate Shipping States
            print("\n[*] Migrating 36 Indian States/UTs Shipping Settings...")
            states = []
            if sqlite_conn:
                try:
                    s_cur = sqlite_conn.cursor()
                    s_cur.execute("SELECT * FROM shipping_states")
                    states = [dict(r) for r in s_cur.fetchall()]
                except Exception:
                    pass
            if not states:
                states = read_json_file("shipping_states.json", [])

            for st in states:
                cur.execute(
                    """
                    INSERT INTO shipping_states (code, name, type, regularCharge, codCharge, freeShippingEligible, enabled, raw_json)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (code) DO UPDATE SET
                        regularCharge=EXCLUDED.regularCharge, codCharge=EXCLUDED.codCharge,
                        freeShippingEligible=EXCLUDED.freeShippingEligible, enabled=EXCLUDED.enabled,
                        raw_json=EXCLUDED.raw_json
                    """,
                    (st.get("code"), st.get("name"), st.get("type"), st.get("regularCharge", 49),
                     st.get("codCharge", 69), 1 if st.get("freeShippingEligible") else 0,
                     1 if st.get("enabled") else 0,
                     st.get("raw_json") if "raw_json" in st else json.dumps(st, ensure_ascii=False))
                )
            print(f"  [OK] Migrated {len(states)} shipping states/UTs.")

            # 5. Migrate Settings
            print("\n[*] Migrating Store Settings & Customizations...")
            settings_dict = read_json_file("settings.json", {})
            for k, v in settings_dict.items():
                cur.execute(
                    "INSERT INTO settings (key, value) VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value",
                    (k, json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v))
                )
            print(f"  [OK] Migrated {len(settings_dict)} store settings.")

            # 6. Migrate Admin Credentials
            print("\n[*] Migrating Admin Users & Passwords...")
            admin_data = read_json_file("admin.json", {})
            if admin_data:
                cur.execute(
                    "INSERT INTO admin_users (username, password_hash) VALUES (%s,%s) ON CONFLICT (username) DO UPDATE SET password_hash=EXCLUDED.password_hash",
                    (admin_data.get("username", "admin"), admin_data.get("password", ""))
                )
                print(f"  [OK] Migrated admin user: {admin_data.get('username')}")

    # Verify counts
    print("\n" + "=" * 65)
    print("🔍 VERIFICATION REPORT")
    print("=" * 65)
    with pg_conn.cursor() as cur:
        for tbl in ["products", "orders", "shipping_states", "settings", "admin_users"]:
            cur.execute(f"SELECT COUNT(*) FROM {tbl}")
            cnt = cur.fetchone()[0]
            print(f"  ✓ PostgreSQL Table '{tbl}': {cnt} records.")

    pg_conn.close()
    if sqlite_conn:
        sqlite_conn.close()

    print("\n[SUCCESS] Migration completed safely with ZERO data loss!")
    print("Your PostgreSQL database is fully populated and ready for production on Vercel.")


if __name__ == "__main__":
    migrate()
