"""
Ashapura Jewels - Production Test Suite
Runs comprehensive verification checks on Flask app, security headers,
database integrity, routes, upload validation, and rate limiting.

Usage:
    python -m unittest tests/test_production.py
"""

import sys
import unittest
import json
import sqlite3
from pathlib import Path

# Add project root to path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app import (
    app,
    DATABASE_PATH,
    DATA_DIR,
    UPLOADS_DIR,
    allowed_file,
    is_ip_rate_limited,
    record_failed_login,
    FAILED_LOGINS
)


class ProductionDeploymentTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()

    def test_01_health_check_endpoint(self):
        """Verify /healthz returns 200 and valid JSON status."""
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode("utf-8"))
        self.assertEqual(data.get("status"), "healthy")
        self.assertEqual(data.get("database"), "connected")
        self.assertIn("timestamp", data)

    def test_02_security_headers_present(self):
        """Verify security headers are attached to responses."""
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertEqual(response.headers.get("X-XSS-Protection"), "1; mode=block")
        self.assertIn("strict-origin", response.headers.get("Referrer-Policy", ""))

    def test_03_storefront_routes(self):
        """Verify key public storefront pages load without errors."""
        routes = ["/", "/shop", "/cart", "/checkout", "/my-orders"]
        for route in routes:
            with self.subTest(route=route):
                res = self.client.get(route)
                self.assertEqual(res.status_code, 200, f"Route {route} failed")

    def test_04_product_detail_route(self):
        """Verify product detail page loads for existing product."""
        res = self.client.get("/shop/p1")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Ashapura", res.data)

    def test_05_custom_404_handler(self):
        """Verify 404 handler returns clean error page without tracebacks."""
        res = self.client.get("/non-existent-random-route-987654")
        self.assertEqual(res.status_code, 404)
        self.assertIn(b"404", res.data)

    def test_06_file_upload_extension_validator(self):
        """Verify allowed_file only permits safe image extensions."""
        safe_files = ["photo.png", "logo.jpg", "product.jpeg", "banner.webp", "icon.svg", "img.jfif"]
        dangerous_files = ["script.py", "shell.sh", "malware.exe", "index.php", "config.json", "data.db"]

        for f in safe_files:
            self.assertTrue(allowed_file(f), f"Expected {f} to be allowed")
        for f in dangerous_files:
            self.assertFalse(allowed_file(f), f"Expected {f} to be rejected")

    def test_07_rate_limiter_logic(self):
        """Verify IP brute-force rate limiter triggers after threshold."""
        test_ip = "192.0.2.99"
        # Clear any prior state
        FAILED_LOGINS.pop(test_ip, None)
        self.assertFalse(is_ip_rate_limited(test_ip))

        # Record 5 failures
        for _ in range(5):
            record_failed_login(test_ip)

        # Now should be rate limited
        self.assertTrue(is_ip_rate_limited(test_ip))
        # Clean up
        FAILED_LOGINS.pop(test_ip, None)

    def test_08_sqlite_database_tables_and_counts(self):
        """Verify SQLite database contains required tables and seeded records."""
        conn = sqlite3.connect(DATABASE_PATH)
        cur = conn.cursor()

        cur.execute("SELECT COUNT(*) FROM products")
        prods_count = cur.fetchone()[0]
        self.assertGreaterEqual(prods_count, 1, "Products table should have records")

        cur.execute("SELECT COUNT(*) FROM shipping_states")
        states_count = cur.fetchone()[0]
        self.assertEqual(states_count, 36, "All 36 Indian states/UTs should be present")

        cur.execute("SELECT COUNT(*) FROM admin_users")
        admin_count = cur.fetchone()[0]
        self.assertGreaterEqual(admin_count, 1, "Admin users table should have records")

        conn.close()

    def test_09_shipping_states_api(self):
        """Verify shipping states API returns all 36 Indian states/UTs."""
        res = self.client.get("/api/shipping-states")
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data.decode("utf-8"))
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 36)

    def test_10_wsgi_callable_exists(self):
        """Verify WSGI callable 'app' exists for Gunicorn."""
        self.assertTrue(callable(app))
        self.assertEqual(app.name, "app")

    def test_11_admin_panel_requires_login(self):
        """Verify admin dashboard redirects unauthenticated requests to login."""
        res = self.client.get("/admin", follow_redirects=False)
        self.assertIn(res.status_code, [302, 401])
        if res.status_code == 302:
            self.assertTrue(res.headers.get("Location", "").endswith("/admin/login"))

    def test_12_backup_script_execution(self):
        """Verify backup script creates valid backup archive."""
        import subprocess
        result = subprocess.run([sys.executable, "scripts/backup_db.py"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn("[SUCCESS]", result.stdout)


if __name__ == "__main__":
    unittest.main()
