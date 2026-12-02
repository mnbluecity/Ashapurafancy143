import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

ROOT = Path(__file__).resolve().parent

# --- 1. Environment Variable Loader (.env support) ---
def load_dotenv():
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    try:
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip()
            if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
                v = v[1:-1]
            os.environ.setdefault(k, v)
    except Exception:
        pass

load_dotenv()

# --- 2. Production Storage & Persistent Mount Paths ---
# Supports Vercel serverless (/tmp), Render persistent disk (/var/data), or local development
IS_VERCEL = bool(os.environ.get("VERCEL"))

if IS_VERCEL:
    DATA_DIR = Path(os.environ.get("DATA_DIR") or "/tmp/data").resolve()
    UPLOADS_DIR = Path(os.environ.get("UPLOADS_DIR") or "/tmp/uploads").resolve()
    DATABASE_PATH = Path(os.environ.get("DATABASE_PATH") or (DATA_DIR / "ashapura.db")).resolve()
else:
    DATA_DIR = Path(os.environ.get("DATA_DIR") or os.environ.get("PERSISTENT_DATA_DIR") or (ROOT / "data")).resolve()
    UPLOADS_DIR = Path(os.environ.get("UPLOADS_DIR") or (DATA_DIR / "uploads" if os.environ.get("DATA_DIR") else ROOT / "uploads")).resolve()
    DATABASE_PATH = Path(os.environ.get("DATABASE_PATH") or (DATA_DIR / "ashapura.db")).resolve()

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

# Compatibility aliases
DATA = DATA_DIR
UPLOADS = UPLOADS_DIR

# Seed persistent storage if mounted on external volume (e.g. Render /var/data or Vercel /tmp)
def ensure_seed_data():
    seed_data_dir = ROOT / "data"
    if seed_data_dir.resolve() != DATA_DIR.resolve() and seed_data_dir.exists():
        for f in seed_data_dir.glob("*"):
            if f.is_file():
                target = DATA_DIR / f.name
                if not target.exists():
                    try:
                        target.write_bytes(f.read_bytes())
                    except Exception:
                        pass

    seed_uploads_dir = ROOT / "uploads"
    if seed_uploads_dir.resolve() != UPLOADS_DIR.resolve() and seed_uploads_dir.exists():
        for f in seed_uploads_dir.glob("*"):
            if f.is_file():
                target = UPLOADS_DIR / f.name
                if not target.exists():
                    try:
                        target.write_bytes(f.read_bytes())
                    except Exception:
                        pass
                if not target.exists():
                    try:
                        target.write_bytes(f.read_bytes())
                    except Exception:
                        pass

ensure_seed_data()

# --- 3. Flask Application & Security Initialization ---
app = Flask(__name__)

# Reverse Proxy Support for Production (Render, Vercel, HTTPS termination)
class VercelPathFix:
    """Normalizes PATH_INFO when Vercel serverless functions receive /api/index.py or /api/index."""
    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        # Only normalize Vercel serverless function entrypoints, never real app routes like /api/shipping-states
        for prefix in ["/api/index.py", "/api/index"]:
            if path == prefix:
                path = "/"
                break
            elif path.startswith(prefix + "/"):
                path = path[len(prefix):]
                break
        environ["PATH_INFO"] = path
        return self.wsgi_app(environ, start_response)

app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
app.wsgi_app = VercelPathFix(app.wsgi_app)

is_production = os.environ.get("FLASK_ENV") == "production" or os.environ.get("RENDER") is not None

# Secret Key Management
secret_env = os.environ.get("FLASK_SECRET_KEY")
secret_file = DATA_DIR / "secret.key"
if secret_env:
    app.secret_key = secret_env
elif secret_file.exists():
    app.secret_key = secret_file.read_text(encoding="utf-8").strip()
else:
    app.secret_key = secrets.token_hex(32)
    try:
        secret_file.write_text(app.secret_key, encoding="utf-8")
    except Exception:
        pass

# Production Cookie & Session Security
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024  # 8 MB max upload
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = is_production
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=14)
app.config["SESSION_COOKIE_NAME"] = "ashapura_admin"

# Allowed upload extensions
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "svg", "jfif"}

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

# --- Cloud Storage Abstraction (Cloudinary / Vercel Blob / S3) ---
CLOUDINARY_URL = os.environ.get("CLOUDINARY_URL")
BLOB_READ_WRITE_TOKEN = os.environ.get("BLOB_READ_WRITE_TOKEN")

def upload_to_cloud_storage(file_storage, filename):
    """Uploads file to external persistent cloud storage if configured; otherwise returns None."""
    # 1. Cloudinary Support
    if CLOUDINARY_URL:
        try:
            import urllib.parse
            import urllib.request
            import base64
            # Parse cloudinary://api_key:api_secret@cloud_name
            parsed = urllib.parse.urlparse(CLOUDINARY_URL)
            api_key = parsed.username
            api_secret = parsed.password
            cloud_name = parsed.hostname
            if api_key and api_secret and cloud_name:
                import hashlib
                timestamp = str(int(datetime.now().timestamp()))
                to_sign = f"timestamp={timestamp}{api_secret}"
                signature = hashlib.sha1(to_sign.encode("utf-8")).hexdigest()

                file_storage.seek(0)
                file_bytes = file_storage.read()
                file_storage.seek(0)

                # Multipart form upload
                boundary = "----CloudinaryBoundary" + secrets.token_hex(8)
                body = []
                fields = {
                    "api_key": api_key,
                    "timestamp": timestamp,
                    "signature": signature
                }
                for k, v in fields.items():
                    body.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8"))
                body.append(
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode("utf-8")
                    + file_bytes + b"\r\n"
                )
                body.append(f"--{boundary}--\r\n".encode("utf-8"))
                req = urllib.request.Request(
                    f"https://api.cloudinary.com/v1_1/{cloud_name}/image/upload",
                    data=b"".join(body),
                    headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    return data.get("secure_url")
        except Exception as e:
            print(f"Warning: Cloudinary upload failed, falling back to disk: {e}")

    # 2. Vercel Blob Support
    if BLOB_READ_WRITE_TOKEN:
        try:
            import urllib.request
            file_storage.seek(0)
            file_bytes = file_storage.read()
            file_storage.seek(0)
            req = urllib.request.Request(
                f"https://blob.vercel-storage.com/{filename}",
                data=file_bytes,
                headers={
                    "authorization": f"Bearer {BLOB_READ_WRITE_TOKEN}",
                    "x-api-version": "7"
                },
                method="PUT"
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data.get("url")
        except Exception as e:
            print(f"Warning: Vercel Blob upload failed, falling back to disk: {e}")

    return None

# --- 4. Database Abstraction Engine: SQLite (Local) & PostgreSQL (Production) ---
RAW_DB_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or os.environ.get("POSTGRESQL_URL")
if RAW_DB_URL and RAW_DB_URL.startswith("postgres://"):
    DATABASE_URL = RAW_DB_URL.replace("postgres://", "postgresql://", 1)
else:
    DATABASE_URL = RAW_DB_URL

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
    HAVE_POSTGRES = True
except ImportError:
    HAVE_POSTGRES = False

def is_postgres():
    return bool(DATABASE_URL and HAVE_POSTGRES)

def get_db_connection():
    if is_postgres():
        conn = psycopg2.connect(DATABASE_URL)
        return conn
    else:
        DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DATABASE_PATH)
        conn.row_factory = sqlite3.Row
        return conn

def init_sqlite_db():
    conn = get_db_connection()
    with conn:
        conn.execute("""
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
            )
        """)
        conn.execute("""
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
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS shipping_states (
                code TEXT PRIMARY KEY,
                name TEXT,
                type TEXT,
                regularCharge INTEGER,
                codCharge INTEGER,
                freeShippingEligible INTEGER,
                enabled INTEGER,
                raw_json TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS admin_users (
                username TEXT PRIMARY KEY,
                password_hash TEXT
            )
        """)

        # Non-destructive initial sync from JSON if SQLite tables are empty
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM products")
        if cur.fetchone()[0] == 0:
            json_prods = read_json_file("products.json", [])
            for p in json_prods:
                cur.execute(
                    "INSERT OR REPLACE INTO products VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (p.get("id"), p.get("name"), p.get("price", 0), p.get("comparePrice", 0),
                     p.get("category", ""), p.get("image", ""), p.get("description", ""),
                     p.get("material", ""), p.get("weight", ""), 1 if p.get("featured") else 0,
                     1 if p.get("inStock", True) else 0, json.dumps(p, ensure_ascii=False))
                )

        cur.execute("SELECT COUNT(*) FROM orders")
        if cur.fetchone()[0] == 0:
            json_orders = read_json_file("orders.json", [])
            for o in json_orders:
                cust = o.get("customer", {})
                cur.execute(
                    "INSERT OR REPLACE INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (o.get("id"), o.get("createdAt"), o.get("status"), o.get("orderType"),
                     cust.get("name", ""), cust.get("phone", ""), cust.get("whatsapp", ""), cust.get("state", ""),
                     o.get("subtotal", 0), o.get("shippingCharge", 0), o.get("advanceRequired", 0),
                     o.get("paidAmount", 0), o.get("remainingAmount", 0), o.get("paymentMethod", ""),
                     o.get("paymentStatus", ""), o.get("total", 0), json.dumps(o, ensure_ascii=False))
                )

        cur.execute("SELECT COUNT(*) FROM shipping_states")
        if cur.fetchone()[0] == 0:
            json_states = read_json_file("shipping_states.json", [])
            for st in json_states:
                cur.execute(
                    "INSERT OR REPLACE INTO shipping_states VALUES (?,?,?,?,?,?,?,?)",
                    (st.get("code"), st.get("name"), st.get("type"), st.get("regularCharge", 49),
                     st.get("codCharge", 69), 1 if st.get("freeShippingEligible") else 0,
                     1 if st.get("enabled") else 0, json.dumps(st, ensure_ascii=False))
                )

        cur.execute("SELECT COUNT(*) FROM settings")
        if cur.fetchone()[0] == 0:
            json_settings = read_json_file("settings.json", {})
            for k, v in json_settings.items():
                cur.execute(
                    "INSERT OR REPLACE INTO settings VALUES (?,?)",
                    (k, json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v))
                )

        cur.execute("SELECT COUNT(*) FROM admin_users")
        if cur.fetchone()[0] == 0:
            admin_data = read_json_file("admin.json", {})
            if admin_data:
                cur.execute("INSERT OR REPLACE INTO admin_users VALUES (?,?)",
                            (admin_data.get("username", "admin"), admin_data.get("password", "")))
    conn.close()

def init_postgres_db():
    try:
        conn = get_db_connection()
        with conn:
            with conn.cursor() as cur:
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
                cur.execute("SELECT COUNT(*) FROM products")
                if cur.fetchone()[0] == 0:
                    json_prods = read_json_file("products.json", [])
                    for p in json_prods:
                        cur.execute(
                            "INSERT INTO products VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
                            (p.get("id"), p.get("name"), p.get("price", 0), p.get("comparePrice", 0),
                             p.get("category", ""), p.get("image", ""), p.get("description", ""),
                             p.get("material", ""), p.get("weight", ""), 1 if p.get("featured") else 0,
                             1 if p.get("inStock", True) else 0, json.dumps(p, ensure_ascii=False))
                        )
                cur.execute("SELECT COUNT(*) FROM shipping_states")
                if cur.fetchone()[0] == 0:
                    json_states = read_json_file("shipping_states.json", [])
                    for st in json_states:
                        cur.execute(
                            "INSERT INTO shipping_states VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (code) DO NOTHING",
                            (st.get("code"), st.get("name"), st.get("type"), st.get("regularCharge", 49),
                             st.get("codCharge", 69), 1 if st.get("freeShippingEligible") else 0,
                             1 if st.get("enabled") else 0, json.dumps(st, ensure_ascii=False))
                        )
                cur.execute("SELECT COUNT(*) FROM settings")
                if cur.fetchone()[0] == 0:
                    json_settings = read_json_file("settings.json", {})
                    for k, v in json_settings.items():
                        cur.execute(
                            "INSERT INTO settings VALUES (%s,%s) ON CONFLICT (key) DO NOTHING",
                            (k, json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v))
                        )
                cur.execute("SELECT COUNT(*) FROM admin_users")
                if cur.fetchone()[0] == 0:
                    admin_data = read_json_file("admin.json", {})
                    if admin_data:
                        cur.execute("INSERT INTO admin_users VALUES (%s,%s) ON CONFLICT (username) DO NOTHING",
                                    (admin_data.get("username", "admin"), admin_data.get("password", "")))
        conn.close()
    except Exception as e:
        print(f"Warning: PostgreSQL table init: {e}")

def init_db():
    if is_postgres():
        init_postgres_db()
    else:
        init_sqlite_db()

def read_json_file(name, fallback):
    path = DATA_DIR / name
    if not path.exists():
        alt_path = ROOT / "data" / name
        if alt_path.exists():
            with alt_path.open(encoding="utf-8") as f:
                return json.load(f)
        return fallback
    with path.open(encoding="utf-8") as f:
        return json.load(f)

def read_json(name, fallback):
    if is_postgres():
        try:
            conn = get_db_connection()
            with conn.cursor() as cur:
                if name == "products.json":
                    cur.execute("SELECT raw_json FROM products")
                    rows = cur.fetchall()
                    if rows:
                        conn.close()
                        return [json.loads(r[0]) for r in rows]
                elif name == "orders.json":
                    cur.execute("SELECT raw_json FROM orders")
                    rows = cur.fetchall()
                    if rows:
                        conn.close()
                        return [json.loads(r[0]) for r in rows]
                elif name == "shipping_states.json":
                    cur.execute("SELECT raw_json FROM shipping_states")
                    rows = cur.fetchall()
                    if rows:
                        conn.close()
                        return [json.loads(r[0]) for r in rows]
                elif name == "settings.json":
                    cur.execute("SELECT key, value FROM settings")
                    rows = cur.fetchall()
                    if rows:
                        out = {}
                        for k, val in rows:
                            try:
                                out[k] = json.loads(val)
                            except Exception:
                                out[k] = val
                        conn.close()
                        return out
                elif name == "admin.json":
                    cur.execute("SELECT username, password_hash FROM admin_users LIMIT 1")
                    row = cur.fetchone()
                    if row:
                        conn.close()
                        return {"username": row[0], "password": row[1]}
            conn.close()
        except Exception:
            pass
    return read_json_file(name, fallback)

def write_json(name, value):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / name
    try:
        with path.open("w", encoding="utf-8") as f:
            json.dump(value, f, indent=2, ensure_ascii=False)
    except Exception:
        pass

    # Sync to PostgreSQL if in production with PostgreSQL
    if is_postgres():
        try:
            conn = get_db_connection()
            with conn:
                with conn.cursor() as cur:
                    if name == "products.json" and isinstance(value, list):
                        cur.execute("DELETE FROM products")
                        for p in value:
                            cur.execute(
                                "INSERT INTO products VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO UPDATE SET raw_json=EXCLUDED.raw_json, price=EXCLUDED.price, inStock=EXCLUDED.inStock",
                                (p.get("id"), p.get("name"), p.get("price", 0), p.get("comparePrice", 0),
                                 p.get("category", ""), p.get("image", ""), p.get("description", ""),
                                 p.get("material", ""), p.get("weight", ""), 1 if p.get("featured") else 0,
                                 1 if p.get("inStock", True) else 0, json.dumps(p, ensure_ascii=False))
                            )
                    elif name == "orders.json" and isinstance(value, list):
                        cur.execute("DELETE FROM orders")
                        for o in value:
                            cust = o.get("customer", {})
                            cur.execute(
                                "INSERT INTO orders VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                                (o.get("id"), o.get("createdAt"), o.get("status"), o.get("orderType"),
                                 cust.get("name", ""), cust.get("phone", ""), cust.get("whatsapp", ""), cust.get("state", ""),
                                 o.get("subtotal", 0), o.get("shippingCharge", 0), o.get("advanceRequired", 0),
                                 o.get("paidAmount", 0), o.get("remainingAmount", 0), o.get("paymentMethod", ""),
                                 o.get("paymentStatus", ""), o.get("total", 0), json.dumps(o, ensure_ascii=False))
                            )
                    elif name == "shipping_states.json" and isinstance(value, list):
                        cur.execute("DELETE FROM shipping_states")
                        for st in value:
                            cur.execute(
                                "INSERT INTO shipping_states VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (code) DO UPDATE SET regularCharge=EXCLUDED.regularCharge, codCharge=EXCLUDED.codCharge, enabled=EXCLUDED.enabled",
                                (st.get("code"), st.get("name"), st.get("type"), st.get("regularCharge", 49),
                                 st.get("codCharge", 69), 1 if st.get("freeShippingEligible") else 0,
                                 1 if st.get("enabled") else 0, json.dumps(st, ensure_ascii=False))
                            )
                    elif name == "admin.json" and isinstance(value, dict):
                        cur.execute("DELETE FROM admin_users")
                        cur.execute("INSERT INTO admin_users VALUES (%s,%s)",
                                    (value.get("username", "admin"), value.get("password", "")))
                    elif name == "settings.json" and isinstance(value, dict):
                        for k, v in value.items():
                            cur.execute("INSERT INTO settings VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value",
                                        (k, json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)))
            conn.close()
        except Exception as e:
            print(f"Warning: PostgreSQL write sync: {e}")

    # Always sync to SQLite database safely as local/fallback
    try:
        conn = sqlite3.connect(DATABASE_PATH)
        with conn:
            cur = conn.cursor()
            if name == "products.json" and isinstance(value, list):
                cur.execute("DELETE FROM products")
                for p in value:
                    cur.execute(
                        "INSERT OR REPLACE INTO products VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (p.get("id"), p.get("name"), p.get("price", 0), p.get("comparePrice", 0),
                         p.get("category", ""), p.get("image", ""), p.get("description", ""),
                         p.get("material", ""), p.get("weight", ""), 1 if p.get("featured") else 0,
                         1 if p.get("inStock", True) else 0, json.dumps(p, ensure_ascii=False))
                    )
            elif name == "orders.json" and isinstance(value, list):
                cur.execute("DELETE FROM orders")
                for o in value:
                    cust = o.get("customer", {})
                    cur.execute(
                        "INSERT OR REPLACE INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (o.get("id"), o.get("createdAt"), o.get("status"), o.get("orderType"),
                         cust.get("name", ""), cust.get("phone", ""), cust.get("whatsapp", ""), cust.get("state", ""),
                         o.get("subtotal", 0), o.get("shippingCharge", 0), o.get("advanceRequired", 0),
                         o.get("paidAmount", 0), o.get("remainingAmount", 0), o.get("paymentMethod", ""),
                         o.get("paymentStatus", ""), o.get("total", 0), json.dumps(o, ensure_ascii=False))
                    )
            elif name == "shipping_states.json" and isinstance(value, list):
                cur.execute("DELETE FROM shipping_states")
                for st in value:
                    cur.execute(
                        "INSERT OR REPLACE INTO shipping_states VALUES (?,?,?,?,?,?,?,?)",
                        (st.get("code"), st.get("name"), st.get("type"), st.get("regularCharge", 49),
                         st.get("codCharge", 69), 1 if st.get("freeShippingEligible") else 0,
                         1 if st.get("enabled") else 0, json.dumps(st, ensure_ascii=False))
                    )
            elif name == "admin.json" and isinstance(value, dict):
                cur.execute("DELETE FROM admin_users")
                cur.execute("INSERT INTO admin_users VALUES (?,?)",
                            (value.get("username", "admin"), value.get("password", "")))
            elif name == "settings.json" and isinstance(value, dict):
                cur.execute("INSERT OR REPLACE INTO settings VALUES (?,?)",
                            ("store_settings", json.dumps(value, ensure_ascii=False)))
        conn.close()
    except Exception:
        pass

# Initialize database (SQLite locally, or PostgreSQL if configured)
init_db()

ADMIN_PASSWORD_MIGRATION = "kusum-950-2026-12"


def migrate_admin_password():
    """One-time set of the requested admin password on hosted and local databases."""
    try:
        current = settings()
        if current.get("admin_pw_rev") == ADMIN_PASSWORD_MIGRATION:
            return
        rec = admin_record()
        write_json(
            "admin.json",
            {
                "username": rec.get("username") or "admin",
                "password": generate_password_hash("Kusum@950"),
            },
        )
        current["admin_pw_rev"] = ADMIN_PASSWORD_MIGRATION
        write_json("settings.json", current)
    except Exception as e:
        print(f"Warning: admin password migration: {e}")


def settings():
    data = read_json("settings.json", {})
    # Ensure all new defaults exist
    defaults = {
        "storeName": "Ashapura Jewels",
        "tagline": "Indian jewellery, made quietly.",
        "logo": "",
        "freeShippingPromoEnabled": True,
        "freeShippingPromoText": "FREE SHIPPING ON ORDERS ABOVE ₹499",
        "freeShippingThreshold": 499,
        "defaultShippingCharge": 49,
        "bookingEnabled": False,
        "bookingType": "percentage",
        "bookingValue": 10,
        "theme_primary": "#8a7348",
        "theme_secondary": "#6e5b38",
        "theme_header_bg": "#f7f6f3",
        "theme_footer_bg": "#f7f6f3",
        "theme_btn_bg": "#1c1c1c",
        "theme_btn_text": "#ffffff",
        "theme_text": "#1c1c1c",
        "theme_bg": "#f7f6f3",
        "accent": "#8a7348",
        "paymentCodEnabled": True,
        "paymentUpiEnabled": True,
        "paymentUpiId": "ashapurajewels@upi",
        "upiQrImage": "/static/images/default_upi_qr.svg",
        "defaultCodShippingCharge": 69,
        "codAdvancePercentage": 10.0,
        "paymentGatewayEnabled": False,
        "paymentGatewayName": "Razorpay",
        "paymentGatewayKey": "",
        "wholesaleEnabled": True,
        "wholesaleHeading": "Interested in placing a Wholesale Order?",
        "wholesaleMessage": "Thank you for your interest in wholesale purchasing! For wholesale pricing, bulk orders and special offers, please contact us directly using the contact numbers below.",
        "wholesalePhone1": "+91 98765 43210",
        "wholesalePhone2": "+91 98765 43211",
        "wholesaleWhatsapp": "919876543210",
        "wholesaleBtnWhatsapp": "Contact on WhatsApp",
        "wholesaleBtnCall": "Call Now",
        "wholesaleBtnBack": "Back to Order",
    }
    for k, v in defaults.items():
        data.setdefault(k, v)
    return data


def shipping_states():
    default_states = [
        {"code": "AP", "name": "Andhra Pradesh", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "AR", "name": "Arunachal Pradesh", "type": "State", "regularCharge": 79, "codCharge": 99, "freeShippingEligible": True, "enabled": True},
        {"code": "AS", "name": "Assam", "type": "State", "regularCharge": 69, "codCharge": 89, "freeShippingEligible": True, "enabled": True},
        {"code": "BR", "name": "Bihar", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "CG", "name": "Chhattisgarh", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "GA", "name": "Goa", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "GJ", "name": "Gujarat", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "HR", "name": "Haryana", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "HP", "name": "Himachal Pradesh", "type": "State", "regularCharge": 59, "codCharge": 79, "freeShippingEligible": True, "enabled": True},
        {"code": "JH", "name": "Jharkhand", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "KA", "name": "Karnataka", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "KL", "name": "Kerala", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "MP", "name": "Madhya Pradesh", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "MH", "name": "Maharashtra", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "MN", "name": "Manipur", "type": "State", "regularCharge": 79, "codCharge": 99, "freeShippingEligible": True, "enabled": True},
        {"code": "ML", "name": "Meghalaya", "type": "State", "regularCharge": 79, "codCharge": 99, "freeShippingEligible": True, "enabled": True},
        {"code": "MZ", "name": "Mizoram", "type": "State", "regularCharge": 79, "codCharge": 99, "freeShippingEligible": True, "enabled": True},
        {"code": "NL", "name": "Nagaland", "type": "State", "regularCharge": 79, "codCharge": 99, "freeShippingEligible": True, "enabled": True},
        {"code": "OD", "name": "Odisha", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "PB", "name": "Punjab", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "RJ", "name": "Rajasthan", "type": "State", "regularCharge": 39, "codCharge": 59, "freeShippingEligible": True, "enabled": True},
        {"code": "SK", "name": "Sikkim", "type": "State", "regularCharge": 69, "codCharge": 89, "freeShippingEligible": True, "enabled": True},
        {"code": "TN", "name": "Tamil Nadu", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "TS", "name": "Telangana", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "TR", "name": "Tripura", "type": "State", "regularCharge": 79, "codCharge": 99, "freeShippingEligible": True, "enabled": True},
        {"code": "UP", "name": "Uttar Pradesh", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "UK", "name": "Uttarakhand", "type": "State", "regularCharge": 59, "codCharge": 79, "freeShippingEligible": True, "enabled": True},
        {"code": "WB", "name": "West Bengal", "type": "State", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "AN", "name": "Andaman and Nicobar Islands", "type": "Union Territory", "regularCharge": 99, "codCharge": 129, "freeShippingEligible": True, "enabled": True},
        {"code": "CH", "name": "Chandigarh", "type": "Union Territory", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "DH", "name": "Dadra and Nagar Haveli and Daman and Diu", "type": "Union Territory", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "DL", "name": "Delhi", "type": "Union Territory", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
        {"code": "JK", "name": "Jammu and Kashmir", "type": "Union Territory", "regularCharge": 69, "codCharge": 89, "freeShippingEligible": True, "enabled": True},
        {"code": "LA", "name": "Ladakh", "type": "Union Territory", "regularCharge": 89, "codCharge": 119, "freeShippingEligible": True, "enabled": True},
        {"code": "LD", "name": "Lakshadweep", "type": "Union Territory", "regularCharge": 99, "codCharge": 129, "freeShippingEligible": True, "enabled": True},
        {"code": "PY", "name": "Puducherry", "type": "Union Territory", "regularCharge": 49, "codCharge": 69, "freeShippingEligible": True, "enabled": True},
    ]
    data = read_json("shipping_states.json", None)
    if not data or not isinstance(data, list) or len(data) == 0:
        write_json("shipping_states.json", default_states)
        return default_states
    return data


def products():
    return read_json("products.json", [])


def orders():
    return read_json("orders.json", [])


def admin_record():
    rec = read_json("admin.json", {"username": "admin", "password": "ashapura123"})
    rec.setdefault("username", "admin")
    rec.setdefault("password", "ashapura123")
    return rec


migrate_admin_password()


def password_matches(stored, given):
    if not stored or not given:
        return False
    if stored.startswith(("pbkdf2:", "scrypt:", "argon2:")):
        return check_password_hash(stored, given)
    return secrets.compare_digest(stored, given)


def verify_admin(username, password):
    rec = admin_record()
    stored_user = (rec.get("username") or "admin").strip().lower()
    given_user = (username or "").strip().lower()

    # Allow stored username, or fallback 'admin' / 'ashapura' for default configuration
    valid_usernames = {stored_user}
    if stored_user in {"admin", "ashapura"}:
        valid_usernames.update({"admin", "ashapura"})

    if given_user not in valid_usernames:
        return False
    if not password_matches(rec.get("password", ""), password):
        return False
    if not rec["password"].startswith(("pbkdf2:", "scrypt:", "argon2:")):
        write_json("admin.json", {"username": rec.get("username", "admin"), "password": generate_password_hash(password)})
    return True


def product_by_id(pid):
    return next((p for p in products() if p["id"] == pid), None)


def rupee(n):
    try:
        return f"₹{int(n):,}"
    except (TypeError, ValueError):
        return "₹0"


def category_name(cid):
    cats = {c["id"]: c["name"] for c in settings().get("categories", [])}
    return cats.get(cid, cid or "")


app.jinja_env.globals["inr"] = rupee
app.jinja_env.globals["cat_name"] = category_name


@app.context_processor
def inject_site():
    all_o = orders()
    pending_pay = sum(1 for o in all_o if o.get("paymentStatus") == "Advance Payment Pending")
    return {"site": settings(), "pending_payment_count": pending_pay}


@app.route("/uploads/<path:filename>")
def uploaded(filename):
    clean_name = secure_filename(filename)
    if (UPLOADS_DIR / clean_name).exists():
        return send_from_directory(UPLOADS_DIR, clean_name)
    if (ROOT / "uploads" / clean_name).exists():
        return send_from_directory(ROOT / "uploads", clean_name)
    abort(404)


@app.get("/favicon.svg")
def favicon():
    return send_from_directory(ROOT / "static", "favicon.svg", mimetype="image/svg+xml")


@app.get("/manifest.webmanifest")
def shop_manifest():
    name = settings().get("storeName") or "Ashapura Jewels"
    return jsonify(
        {
            "name": name,
            "short_name": "Ashapura",
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "background_color": "#f7f6f3",
            "theme_color": "#f7f6f3",
            "icons": [
                {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            ],
        }
    )


@app.get("/admin/manifest.webmanifest")
def admin_manifest():
    return jsonify(
        {
            "name": "Ashapura Admin",
            "short_name": "Ashapura Admin",
            "start_url": "/admin",
            "scope": "/admin",
            "display": "standalone",
            "background_color": "#161616",
            "theme_color": "#161616",
            "icons": [
                {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            ],
        }
    )


@app.get("/sw.js")
def service_worker():
    return send_from_directory(ROOT / "static", "sw.js", mimetype="text/javascript")


@app.get("/admin/sw.js")
def admin_service_worker():
    return send_from_directory(ROOT / "static", "admin-sw.js", mimetype="text/javascript")


@app.errorhandler(404)
def not_found(_e):
    if request.path.startswith("/admin"):
        return render_template("admin_login.html") if not require_admin() else ("Not found", 404)
    return render_template("404.html"), 404


@app.errorhandler(403)
def forbidden(_e):
    return render_template("403.html"), 403


@app.get("/")
def home():
    catalog = products()
    featured = [p for p in catalog if p.get("featured")][:6]
    sections = []
    for cat in settings().get("categories", []):
        match = next((p for p in catalog if p.get("category") == cat["id"]), None)
        sections.append(
            {
                "id": cat["id"],
                "name": cat["name"],
                "image": (match or {}).get("image") or settings().get("heroImage"),
                "count": sum(1 for p in catalog if p.get("category") == cat["id"]),
            }
        )
    return render_template("home.html", featured=featured, sections=sections)


@app.get("/shop")
def shop():
    cat = request.args.get("cat", "all")
    items = products()
    if cat != "all":
        items = [p for p in items if p.get("category") == cat]
    return render_template("shop.html", items=items, cat=cat)


@app.get("/shop/<pid>")
def product_page(pid):
    product = product_by_id(pid)
    if not product:
        abort(404)
    return render_template("product.html", product=product)


@app.get("/about")
def about():
    return render_template("about.html")


@app.get("/contact")
def contact():
    return render_template("contact.html")


@app.get("/cart")
def cart_page():
    return render_template("cart.html")


@app.get("/checkout")
def checkout_page():
    return render_template("checkout.html", states=shipping_states())


@app.get("/api/shipping-states")
def api_shipping_states():
    return jsonify(shipping_states())


@app.get("/order/<oid>")
def order_success(oid):
    order = next((o for o in orders() if o.get("id") == oid), None)
    return render_template("success.html", oid=oid, order=order)


@app.get("/my-orders")
def my_orders_page():
    q = (request.args.get("q") or session.get("customer_phone") or session.get("customer_whatsapp") or "").strip()
    matched_orders = []
    if q:
        clean_q = "".join(filter(str.isalnum, q.lower()))
        for o in orders():
            cust = o.get("customer", {})
            phone = "".join(filter(str.isalnum, str(cust.get("phone", "")).lower()))
            whatsapp = "".join(filter(str.isalnum, str(cust.get("whatsapp", "")).lower()))
            email = str(cust.get("email", "")).strip().lower()
            oid = str(o.get("id", "")).strip().lower()
            if clean_q and (clean_q in phone or clean_q in whatsapp or clean_q in email or clean_q in oid):
                matched_orders.append(o)
    return render_template("my_orders.html", orders=matched_orders, query=q)


@app.post("/my-orders/lookup")
def my_orders_lookup():
    q = request.form.get("query", "").strip()
    if q:
        session["customer_phone"] = q
        return redirect(url_for("my_orders_page", q=q))
    return redirect(url_for("my_orders_page"))


@app.post("/api/orders")
def place_order():
    payload = request.get_json(silent=True) or {}
    customer = payload.get("customer") or {}
    items = payload.get("items") or []

    # Mandatory field validation
    name = str(customer.get("name") or "").strip()
    phone = str(customer.get("phone") or "").strip()
    whatsapp = str(customer.get("whatsapp") or "").strip()
    address = str(customer.get("address") or "").strip()

    if not name or not phone or not address:
        return jsonify({"error": "Full name, calling phone number, and delivery address are required."}), 400

    # Mandatory WhatsApp number validation (Feature 5)
    digits_wa = "".join(filter(str.isdigit, whatsapp))
    if not whatsapp or len(digits_wa) < 10:
        return jsonify({"error": "A valid WhatsApp number (minimum 10 digits) is mandatory for order updates and verification."}), 400

    if not items:
        return jsonify({"error": "Your bag is empty."}), 400

    catalog = {p["id"]: p for p in products()}
    resolved = []
    for item in items:
        product = catalog.get(item.get("id"))
        if not product or not product.get("inStock", True):
            return jsonify({"error": f"{item.get('name', 'A piece')} is unavailable."}), 400
        qty = max(1, int(item.get("qty") or 1))
        resolved.append(
            {
                "id": product["id"],
                "name": product["name"],
                "price": product["price"],
                "image": product["image"],
                "qty": qty,
            }
        )

    subtotal = sum(i["price"] * i["qty"] for i in resolved)

    # State-wise Shipping & Advance Calculation (Requirements 1 & 2)
    s = settings()
    free_threshold = int(s.get("freeShippingThreshold") or 499)
    default_shipping = int(s.get("defaultShippingCharge") or 49)
    default_cod_shipping = int(s.get("defaultCodShippingCharge") or 69)

    # Resolve delivery state from Indian states / UTs
    req_state = str(customer.get("state") or customer.get("stateCode") or "").strip().lower()
    all_states = shipping_states()
    matched_state = None
    if req_state:
        for st in all_states:
            if st["name"].lower() == req_state or st["code"].lower() == req_state:
                matched_state = st
                break
    if not matched_state and all_states:
        matched_state = next((st for st in all_states if st.get("enabled", True)), all_states[0])

    state_name = matched_state["name"] if matched_state else "Maharashtra"
    state_code = matched_state["code"] if matched_state else "MH"
    is_free_eligible = bool(matched_state.get("freeShippingEligible", True)) if matched_state else True
    reg_shipping = int(matched_state.get("regularCharge") or default_shipping) if matched_state else default_shipping
    cod_shipping = int(matched_state.get("codCharge") or default_cod_shipping) if matched_state else default_cod_shipping

    # Payment method handling (Feature 8 & Requirement 2)
    payment_method = str(payload.get("paymentMethod") or "COD").upper()
    transaction_ref = str(payload.get("transactionRef") or "").strip()

    # Rule: COD applies state-configured COD shipping charge. Prepaid orders receive FREE shipping if >= 499 & eligible.
    if payment_method == "COD":
        shipping_charge = cod_shipping
    else:
        if subtotal >= free_threshold and is_free_eligible:
            shipping_charge = 0
        else:
            shipping_charge = reg_shipping

    total = subtotal + shipping_charge

    # Advance Booking / Advance Payment Calculation (Requirement 2 & Feature 4)
    booking_enabled = bool(s.get("bookingEnabled", True))
    b_val = float(s.get("bookingValue") or 10)
    if s.get("bookingType") == "fixed":
        booking_amount = min(total, int(b_val))
    else:
        booking_amount = round((total * b_val) / 100)
    if booking_amount <= 0:
        booking_amount = min(total, round(total * 0.10) or 100)

    # Payment Status & Advance Payment Workflow (Requirement 2)
    # Important: Never mark as paid until verified. Keep in 'Advance Payment Pending' for QR payments.
    if payment_method in ["COD", "UPI", "BOOKING"]:
        advance_required = booking_amount if (payment_method == "COD" or booking_enabled) else total
        paid_amount = 0
        remaining_amount = total  # Remaining balance payable upon delivery / verification
        payment_status = "Advance Payment Pending"
    else:  # ONLINE
        advance_required = total
        paid_amount = total
        remaining_amount = 0
        payment_status = "Fully Paid"

    order = {
        "id": f"AJ-{datetime.now().strftime('%y%m%d')}-{secrets.token_hex(2).upper()}",
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": "pending",
        "orderType": str(payload.get("orderType") or "retail").lower(),
        "customer": {
            "name": name,
            "phone": phone,
            "whatsapp": whatsapp,
            "email": str(customer.get("email", "")).strip(),
            "address": address,
            "city": str(customer.get("city", "")).strip(),
            "state": state_name,
            "stateCode": state_code,
            "pincode": str(customer.get("pincode", "")).strip(),
        },
        "items": resolved,
        "subtotal": subtotal,
        "shippingCharge": shipping_charge,
        "advanceRequired": advance_required,
        "bookingAmount": booking_amount,
        "paidAmount": paid_amount,
        "remainingAmount": remaining_amount,
        "paymentMethod": payment_method,
        "paymentStatus": payment_status,
        "transactionRef": transaction_ref,
        "total": total,
        "notes": str(payload.get("notes") or "").strip(),
        "adminNote": "",
    }

    # Save to session for customer order tracking
    session["customer_phone"] = phone
    session["customer_whatsapp"] = whatsapp

    all_orders = orders()
    all_orders.insert(0, order)
    write_json("orders.json", all_orders)
    return jsonify(order), 201


def require_admin():
    return bool(session.get("admin"))


@app.get("/admin/login")
def admin_login():
    if require_admin():
        return redirect(url_for("admin_home"))
    return render_template("admin_login.html")


FAILED_LOGINS = {}

def is_ip_rate_limited(ip):
    record = FAILED_LOGINS.get(ip)
    if not record:
        return False
    if record.get("blocked_until"):
        if datetime.now() < record["blocked_until"]:
            return True
        else:
            FAILED_LOGINS.pop(ip, None)
            return False
    return False

def record_failed_login(ip):
    rec = FAILED_LOGINS.setdefault(ip, {"count": 0, "blocked_until": None})
    rec["count"] += 1
    if rec["count"] >= 5:
        rec["blocked_until"] = datetime.now() + timedelta(minutes=5)

def reset_failed_login(ip):
    FAILED_LOGINS.pop(ip, None)


@app.post("/admin/login")
def admin_login_post():
    client_ip = request.headers.get("X-Forwarded-For", request.remote_addr or "127.0.0.1").split(",")[0].strip()
    if is_ip_rate_limited(client_ip):
        flash("Too many failed login attempts. Please wait 5 minutes before trying again.")
        return redirect(url_for("admin_login"))

    username = request.form.get("username", "")
    password = request.form.get("password", "")
    if verify_admin(username, password):
        reset_failed_login(client_ip)
        session.clear()
        session.permanent = True
        session["admin"] = True
        return redirect(url_for("admin_home"))

    record_failed_login(client_ip)
    flash("Incorrect username or password. Please try again.")
    return redirect(url_for("admin_login"))


@app.get("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


@app.get("/admin")
def admin_home():
    if not require_admin():
        return redirect(url_for("admin_login"))
    all_orders = orders()
    revenue = sum(o["total"] for o in all_orders if o.get("status") != "cancelled")
    pending = sum(1 for o in all_orders if o.get("status") == "pending")
    return render_template(
        "admin_dashboard.html",
        orders=all_orders[:8],
        order_count=len(all_orders),
        pending=pending,
        revenue=revenue,
        product_count=len(products()),
    )


@app.get("/admin/orders")
def admin_orders():
    if not require_admin():
        return redirect(url_for("admin_login"))
    return render_template("admin_orders.html", orders=orders())


@app.get("/admin/orders/<oid>")
def admin_order_detail(oid):
    if not require_admin():
        return redirect(url_for("admin_login"))
    order = next((o for o in orders() if o["id"] == oid), None)
    if not order:
        abort(404)
    return render_template("admin_order.html", order=order)


@app.post("/admin/orders/<oid>")
def admin_order_update(oid):
    if not require_admin():
        return redirect(url_for("admin_login"))
    all_orders = orders()
    for order in all_orders:
        if order["id"] == oid:
            # Order fulfillment status
            status = request.form.get("status", order.get("status", "pending"))
            allowed = {"pending", "confirmed", "shipped", "delivered", "cancelled"}
            if status in allowed:
                order["status"] = status

            # Payment status update
            pay_status = request.form.get("paymentStatus", order.get("paymentStatus", "Pending"))
            if pay_status in {"Advance Payment Pending", "Pending", "Partially Paid", "Fully Paid", "Payment Failed"}:
                order["paymentStatus"] = pay_status

            # Paid & remaining amount updates
            if "paidAmount" in request.form:
                try:
                    paid = int(request.form.get("paidAmount") or 0)
                    order["paidAmount"] = paid
                    order["remainingAmount"] = max(0, int(order.get("total", 0)) - paid)
                    if order["remainingAmount"] == 0 and paid > 0:
                        order["paymentStatus"] = "Fully Paid"
                except (ValueError, TypeError):
                    pass

            order["adminNote"] = request.form.get("adminNote", order.get("adminNote", ""))
            write_json("orders.json", all_orders)
            flash("Order status and payment details updated successfully.")
            return redirect(url_for("admin_order_detail", oid=oid))
    abort(404)


@app.get("/admin/products")
def admin_products():
    if not require_admin():
        return redirect(url_for("admin_login"))
    return render_template("admin_products.html", items=products())


def save_uploaded_image(field_name="image_file", prefix="img"):
    file = request.files.get(field_name)
    if file and file.filename and allowed_file(file.filename):
        safe_name = secure_filename(file.filename)
        ext = safe_name.rsplit(".", 1)[1].lower() if "." in safe_name else "png"
        base = safe_name.rsplit(".", 1)[0][:30] if "." in safe_name else "upload"
        name = f"{prefix}-{int(datetime.now().timestamp())}-{base}.{ext}"

        # 1. Try persistent cloud storage if configured
        cloud_url = upload_to_cloud_storage(file, name)
        if cloud_url:
            return cloud_url

        # 2. Local disk fallback
        target = UPLOADS_DIR / name
        file.save(target)
        return f"/uploads/{name}"
    return None


def product_from_form(existing=None):
    existing = existing or {}
    uploaded = save_uploaded_image("image_file", "piece")
    image = uploaded or request.form.get("image") or existing.get("image", "")
    return {
        "id": existing.get("id") or f"p{int(datetime.now().timestamp())}",
        "name": request.form.get("name", "Untitled piece").strip(),
        "price": int(request.form.get("price") or 0),
        "comparePrice": int(request.form.get("comparePrice") or 0),
        "category": request.form.get("category", "necklaces"),
        "image": image,
        "description": request.form.get("description", ""),
        "material": request.form.get("material", ""),
        "weight": request.form.get("weight", ""),
        "featured": request.form.get("featured") == "on",
        "inStock": request.form.get("inStock") == "on",
    }


@app.get("/admin/products/new")
def admin_product_new():
    if not require_admin():
        return redirect(url_for("admin_login"))
    blank = {
        "id": "",
        "name": "",
        "price": "",
        "comparePrice": "",
        "category": "necklaces",
        "image": "",
        "description": "",
        "material": "",
        "weight": "",
        "featured": False,
        "inStock": True,
    }
    return render_template("admin_product_form.html", product=blank, is_new=True)


@app.post("/admin/products/new")
def admin_product_create():
    if not require_admin():
        return redirect(url_for("admin_login"))
    items = products()
    items.insert(0, product_from_form())
    write_json("products.json", items)
    flash("New jewellery piece added to catalogue.")
    return redirect(url_for("admin_products"))


@app.get("/admin/products/<pid>/edit")
def admin_product_edit(pid):
    if not require_admin():
        return redirect(url_for("admin_login"))
    product = product_by_id(pid)
    if not product:
        abort(404)
    return render_template("admin_product_form.html", product=product, is_new=False)


@app.post("/admin/products/<pid>/edit")
def admin_product_save(pid):
    if not require_admin():
        return redirect(url_for("admin_login"))
    items = products()
    for i, item in enumerate(items):
        if item["id"] == pid:
            items[i] = product_from_form(item)
            write_json("products.json", items)
            flash("Jewellery piece updated.")
            return redirect(url_for("admin_products"))
    abort(404)


@app.post("/admin/products/<pid>/delete")
def admin_product_delete(pid):
    if not require_admin():
        return redirect(url_for("admin_login"))
    write_json("products.json", [p for p in products() if p["id"] != pid])
    flash("Jewellery piece removed from catalogue.")
    return redirect(url_for("admin_products"))


@app.get("/admin/site")
def admin_site():
    if not require_admin():
        return redirect(url_for("admin_login"))
    return render_template(
        "admin_site.html",
        form=settings(),
        states=shipping_states(),
        admin_user=admin_record().get("username", "admin"),
    )


@app.post("/admin/site")
def admin_site_save():
    if not require_admin():
        return redirect(url_for("admin_login"))
    current = settings()

    # Standard text settings keys
    text_keys = [
        "storeName",
        "tagline",
        "announcement",
        "logo",
        "freeShippingPromoText",
        "freeShippingThreshold",
        "defaultShippingCharge",
        "defaultCodShippingCharge",
        "bookingType",
        "bookingValue",
        "heroTitle",
        "heroSubtitle",
        "heroCta",
        "heroImage",
        "featuredTitle",
        "featuredSubtitle",
        "aboutTitle",
        "aboutText",
        "aboutImage",
        "aboutStat1Value",
        "aboutStat1Label",
        "aboutStat2Value",
        "aboutStat2Label",
        "aboutStat3Value",
        "aboutStat3Label",
        "contactIntro",
        "phone",
        "email",
        "address",
        "hours",
        "instagram",
        "whatsapp",
        "footerNote",
        "accent",
        # Color Theme Keys
        "theme_primary",
        "theme_secondary",
        "theme_header_bg",
        "theme_footer_bg",
        "theme_btn_bg",
        "theme_btn_text",
        "theme_text",
        "theme_bg",
        # Payment Keys
        "paymentUpiId",
        "paymentGatewayName",
        "paymentGatewayKey",
        # Wholesale Keys
        "wholesaleHeading",
        "wholesaleMessage",
        "wholesalePhone1",
        "wholesalePhone2",
        "wholesaleWhatsapp",
        "wholesaleBtnWhatsapp",
        "wholesaleBtnCall",
        "wholesaleBtnBack",
    ]

    for key in text_keys:
        if key in request.form:
            val = request.form.get(key, "").strip()
            if key in ["freeShippingThreshold", "defaultShippingCharge", "defaultCodShippingCharge"]:
                try:
                    current[key] = int(val)
                except ValueError:
                    current[key] = 499 if "Threshold" in key else (69 if "Cod" in key else 49)
            elif key in ["bookingValue", "codAdvancePercentage"]:
                try:
                    current[key] = float(val)
                except ValueError:
                    current[key] = 10
            else:
                current[key] = val

    # Boolean checkbox keys
    current["freeShippingPromoEnabled"] = request.form.get("freeShippingPromoEnabled") == "on"
    current["bookingEnabled"] = request.form.get("bookingEnabled") == "on"
    current["paymentCodEnabled"] = request.form.get("paymentCodEnabled") == "on"
    current["paymentUpiEnabled"] = request.form.get("paymentUpiEnabled") == "on"
    current["paymentGatewayEnabled"] = request.form.get("paymentGatewayEnabled") == "on"
    current["wholesaleEnabled"] = request.form.get("wholesaleEnabled") == "on"

    # Logo upload & removal (Feature 1)
    if request.form.get("remove_logo") == "1":
        current["logo"] = ""
    else:
        logo_up = save_uploaded_image("logo_file", "logo")
        if logo_up:
            current["logo"] = logo_up

    # UPI QR Code upload & removal (Requirement 2.B)
    if request.form.get("remove_upi_qr") == "1":
        current["upiQrImage"] = "/static/images/default_upi_qr.svg"
    else:
        qr_up = save_uploaded_image("upi_qr_file", "upi_qr")
        if qr_up:
            current["upiQrImage"] = qr_up

    # Hero & About image uploads
    hero_up = save_uploaded_image("heroImage_file", "hero")
    if hero_up:
        current["heroImage"] = hero_up

    about_up = save_uploaded_image("aboutImage_file", "about")
    if about_up:
        current["aboutImage"] = about_up

    # Categories
    cat_ids = request.form.getlist("cat_id")
    cat_names = request.form.getlist("cat_name")
    cats = [{"id": i.strip(), "name": n.strip()} for i, n in zip(cat_ids, cat_names) if i.strip() and n.strip()]
    if cats:
        current["categories"] = cats

    # State-Wise Shipping Management save (Requirement 1)
    current_states = shipping_states()
    state_map = {s["code"]: s for s in current_states}
    has_state_updates = False
    for code, st in state_map.items():
        if f"reg_{code}" in request.form or f"cod_{code}" in request.form:
            has_state_updates = True
            reg_val = request.form.get(f"reg_{code}")
            cod_val = request.form.get(f"cod_{code}")
            free_val = request.form.get(f"free_{code}")
            en_val = request.form.get(f"en_{code}")
            if reg_val is not None:
                try:
                    st["regularCharge"] = max(0, int(reg_val))
                except ValueError:
                    pass
            if cod_val is not None:
                try:
                    st["codCharge"] = max(0, int(cod_val))
                except ValueError:
                    pass
            st["freeShippingEligible"] = (free_val == "1" or free_val == "on")
            st["enabled"] = (en_val == "1" or en_val == "on")
    if has_state_updates:
        write_json("shipping_states.json", list(state_map.values()))

    write_json("settings.json", current)
    flash("Website settings, logo, color theme, and payment rules saved successfully.")
    return redirect(url_for("admin_site"))


@app.post("/admin/theme/reset")
def admin_theme_reset():
    if not require_admin():
        return redirect(url_for("admin_login"))
    current = settings()
    current["theme_primary"] = "#8a7348"
    current["theme_secondary"] = "#6e5b38"
    current["theme_header_bg"] = "#f7f6f3"
    current["theme_footer_bg"] = "#f7f6f3"
    current["theme_btn_bg"] = "#1c1c1c"
    current["theme_btn_text"] = "#ffffff"
    current["theme_text"] = "#1c1c1c"
    current["theme_bg"] = "#f7f6f3"
    current["accent"] = "#8a7348"
    write_json("settings.json", current)
    flash("Website color theme reset to defaults.")
    return redirect(url_for("admin_site") + "#theme")


@app.post("/admin/shipping/states")
def admin_shipping_states_save():
    if not require_admin():
        return redirect(url_for("admin_login"))

    current_states = shipping_states()
    state_map = {s["code"]: s for s in current_states}

    for code, st in state_map.items():
        if f"reg_{code}" not in request.form and f"cod_{code}" not in request.form:
            continue
        reg_val = request.form.get(f"reg_{code}")
        cod_val = request.form.get(f"cod_{code}")
        free_val = request.form.get(f"free_{code}")
        en_val = request.form.get(f"en_{code}")

        if reg_val is not None:
            try:
                st["regularCharge"] = max(0, int(reg_val))
            except ValueError:
                pass
        if cod_val is not None:
            try:
                st["codCharge"] = max(0, int(cod_val))
            except ValueError:
                pass
        st["freeShippingEligible"] = (free_val == "1" or free_val == "on")
        st["enabled"] = (en_val == "1" or en_val == "on")

    write_json("shipping_states.json", list(state_map.values()))
    flash("State-wise shipping charges updated successfully for all 36 States and UTs.")
    return redirect(url_for("admin_site") + "#state-shipping")


@app.get("/admin/payments/verification")
def admin_payment_verification():
    if not require_admin():
        return redirect(url_for("admin_login"))
    all_orders = orders()
    pending_orders = [o for o in all_orders if o.get("paymentStatus") == "Advance Payment Pending"]
    return render_template("admin_payment_verification.html", orders=pending_orders)


@app.post("/admin/orders/<oid>/verify-payment")
def admin_order_verify_payment(oid):
    if not require_admin():
        return redirect(url_for("admin_login"))
    action = request.form.get("action", "verify")
    all_orders = orders()
    for o in all_orders:
        if o["id"] == oid:
            if action == "verify":
                adv = o.get("advanceRequired") or o.get("bookingAmount") or 0
                if adv == 0 or (o.get("paymentMethod") == "UPI" and not o.get("bookingAmount")):
                    adv = o.get("total", 0)
                o["paidAmount"] = adv
                o["remainingAmount"] = max(0, int(o.get("total", 0)) - adv)
                o["paymentStatus"] = "Fully Paid" if o["remainingAmount"] == 0 else "Partially Paid"
                o["status"] = "confirmed"
                o["paymentVerifiedAt"] = datetime.now().isoformat(timespec="seconds")
                o["verifiedBy"] = "Admin"
                flash(f"Advance payment verified for Order {oid}. Order is confirmed.")
            elif action == "reject":
                o["paymentStatus"] = "Payment Failed"
                o["status"] = "cancelled"
                flash(f"Payment marked as rejected for Order {oid}.")
            write_json("orders.json", all_orders)
            return redirect(request.referrer or url_for("admin_order_detail", oid=oid))
    abort(404)


@app.get("/admin/password")
def admin_password_page():
    if not require_admin():
        return redirect(url_for("admin_login"))
    return render_template("admin_password.html", admin_user=admin_record().get("username", "admin"))


@app.post("/admin/password")
def admin_password():
    if not require_admin():
        return redirect(url_for("admin_login"))
    rec = admin_record()
    back = url_for("admin_password_page")
    current_pw = request.form.get("currentPassword", "").strip()
    if not password_matches(rec.get("password", ""), current_pw):
        flash("Current password is incorrect.")
        return redirect(back)

    new_username = request.form.get("username", "").strip()
    new_pw = request.form.get("newPassword", "").strip()
    confirm_pw = request.form.get("confirmPassword", "").strip()

    updated_pw = rec.get("password", "")
    if new_pw:
        if len(new_pw) < 6:
            flash("New password must be at least 6 characters.")
            return redirect(back)
        if new_pw != confirm_pw:
            flash("New passwords do not match.")
            return redirect(back)
        updated_pw = generate_password_hash(new_pw)
    else:
        flash("Enter a new password.")
        return redirect(back)

    updated_user = rec.get("username", "admin")
    if new_username:
        if len(new_username) < 3:
            flash("Username must be at least 3 characters.")
            return redirect(url_for("admin_site") + "#credentials")
        updated_user = new_username

    write_json("admin.json", {"username": updated_user, "password": updated_pw})
    flash("Password updated. Use the new password the next time you sign in.")
    return redirect(back)


# --- 5. Production Health Check, Security Headers & Error Handlers ---
@app.get("/healthz")
def healthz():
    db_ok = True
    try:
        conn = get_db_connection()
        if is_postgres():
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        else:
            conn.execute("SELECT 1")
        conn.close()
    except Exception:
        db_ok = False
    return jsonify({
        "status": "healthy" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "engine": "postgresql" if is_postgres() else "sqlite",
        "app": "Ashapura Jewels",
        "environment": "production" if is_production else "development",
        "timestamp": datetime.now().isoformat()
    }), (200 if db_ok else 500)


@app.after_request
def set_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.errorhandler(404)
def handle_404(e):
    return render_template("404.html"), 404


@app.errorhandler(500)
def handle_500(e):
    return render_template("500.html"), 500


@app.errorhandler(413)
def handle_413(e):
    flash("The uploaded file exceeds the 8 MB maximum size limit.")
    return redirect(request.referrer or url_for("admin_home")), 413


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host="0.0.0.0", port=port, debug=debug)
