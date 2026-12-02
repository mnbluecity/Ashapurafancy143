# Ashapura Jewels - E-Commerce Web Application (Production & Local Ready)

A full-featured jewelry e-commerce platform built with **Python Flask**, **SQLite / PostgreSQL**, and **HTML5 / CSS3 / JavaScript**.

This folder is self-contained and pre-configured for **local Windows BAT execution** and **1-click cloud deployment on Vercel** (or Render).

---

## 📋 Table of Contents
1. [Project Overview](#project-overview)
2. [Dual Environment Architecture](#dual-environment-architecture)
3. [Local Development (Windows BAT Launcher)](#local-development-windows-bat-launcher)
4. [GitHub Upload Guide (Under 100 Files)](#github-upload-guide-under-100-files)
5. [Vercel Deployment Guide](#vercel-deployment-guide)
6. [External Database Setup (PostgreSQL Migration)](#external-database-setup-postgresql-migration)
7. [Persistent Image Storage (Cloudinary / Vercel Blob)](#persistent-image-storage-cloudinary--vercel-blob)
8. [Automated Testing & Verification](#automated-testing--verification)

---

## 1. Project Overview

- **Frontend:** Vanilla HTML5, CSS3, JavaScript (mobile, tablet, and desktop responsive).
- **Backend:** Python Flask with WSGI compatibility for local dev and cloud serverless.
- **Database:** Local SQLite (`data/ashapura.db`) and Production PostgreSQL (`psycopg2-binary`) via unified abstraction.
- **Shipping:** Dynamic 36 Indian States & Union Territories rates calculation with free shipping rules.
- **Payment & Booking:** UPI QR code generation with transaction verification and Cash-on-Delivery advance collection.
- **Admin Panel:** Secured with scrypt password hashing and brute-force IP rate limiting.

---

## 2. Dual Environment Architecture

| Feature | Local Development | Vercel Production |
| :--- | :--- | :--- |
| **Launcher** | `RUN_LOCAL.bat` or `launch.bat` | Vercel Serverless Function (`api/index.py`) |
| **Database** | SQLite (`data/ashapura.db`) | PostgreSQL (via `DATABASE_URL` / Supabase / Neon) |
| **Media / Uploads** | Local disk (`uploads/`) | Cloud Storage (Cloudinary / Vercel Blob) + bundled fallback |
| **Internet Required** | **NO** (works 100% offline) | Yes (cloud hosted) |
| **Port** | `5000` | Cloud dynamic port |

---

## 3. Local Development (Windows BAT Launcher)

To launch the website on your local computer:

1. Double-click **`RUN_LOCAL.bat`** (or `open_shop.bat`).
2. The script will automatically:
   - Check Python 3.9+.
   - Set development environment variables.
   - Start the local Flask web server.
   - Open your browser to `http://127.0.0.1:5000/`.
3. To access the Admin Panel directly, double-click **`open_admin.bat`** or visit `http://127.0.0.1:5000/admin`.
4. To test on mobile devices on the same Wi-Fi network, run **`mobile_access.bat`**.

---

## 4. GitHub Upload Guide (Under 100 Files)

GitHub's web uploader has a limit of 100 files per drag-and-drop batch. This folder has been structured to contain **only 65 essential files** (all templates, CSS, JS, database records, and product assets included).

### Method A: Direct Web Upload (No Terminal Needed)
1. Go to [github.com](https://github.com) and create a new repository (e.g. `ashapura-jewels`).
2. Click **"uploading an existing file"**.
3. Select all files and folders inside this directory and drag-and-drop them into GitHub.
4. Click **"Commit changes"**.

### Method B: Via Git Command Line
```bash
git init
git add .
git commit -m "feat: production ready deployment for Ashapura Jewels"
git branch -M main
git remote add origin https://github.com/<your-username>/ashapura-jewels.git
git push -u origin main
```

---

## 5. Vercel Deployment Guide

1. Log in to your [Vercel Dashboard](https://vercel.com).
2. Click **Add New...** > **Project**.
3. Select your GitHub repository (`ashapura-jewels`) and click **Import**.
4. In the **Configure Project** screen:
   - **Framework Preset:** Leave as *Other* (Vercel automatically detects `vercel.json`).
   - **Root Directory:** `./`
   - **Environment Variables:**
     - `FLASK_SECRET_KEY`: *(Generate a secure random string, e.g. `ashapura-secret-key-prod-2026`)*
     - `FLASK_ENV`: `production`
5. Click **Deploy**.
6. Within 60 seconds, your website will be live at `https://<your-project>.vercel.app`.

---

## 6. External Database Setup (PostgreSQL Migration)

While SQLite runs locally, Vercel functions have an ephemeral filesystem. For production data persistence (new customer orders, admin settings), connect an external PostgreSQL database.

### Step 1: Create a Free PostgreSQL Database
You can get a free PostgreSQL database from any of these providers:
- **Neon:** [neon.tech](https://neon.tech) (Free tier, 500MB, instant setup)
- **Supabase:** [supabase.com](https://supabase.com) (Free tier, 500MB)
- **Vercel Postgres:** (Directly inside Vercel Dashboard under the *Storage* tab)

### Step 2: Copy your Connection String
Your connection string will look like:
```text
postgresql://username:password@ep-cool-lake-123456.us-east-2.aws.neon.tech/neondb?sslmode=require
```

### Step 3: Run the Non-Destructive Migration Script
From your local computer, transfer all existing products, orders, shipping states, settings, and admin users into PostgreSQL:
```bash
python scripts/migrate_to_postgres.py "postgresql://username:password@your-host/neondb?sslmode=require"
```
The script will copy all records and verify table counts with zero data loss.

### Step 4: Add `DATABASE_URL` to Vercel
In Vercel Dashboard > **Project Settings** > **Environment Variables**:
- **Key:** `DATABASE_URL`
- **Value:** *(Your PostgreSQL connection string)*
- Click **Save**.

Your online store will now automatically read and write permanently to PostgreSQL.

---

## 7. Persistent Image Storage (Cloudinary / Vercel Blob)

All existing product photos and logos in `uploads/` are already bundled and visible online immediately.

For new image uploads by administrators online:
1. Create a free account at [Cloudinary](https://cloudinary.com) (25GB free tier).
2. In your Cloudinary dashboard, copy your **API Environment variable**:
   `CLOUDINARY_URL=cloudinary://<api_key>:<api_secret>@<cloud_name>`
3. Add `CLOUDINARY_URL` to your Vercel Project Environment Variables.
4. All future admin-uploaded logos, product images, and QR codes will automatically upload to Cloudinary and return permanent CDN URLs.

---

## 8. Automated Testing & Verification

Run the included verification suite at any time:

```bash
# Verify SQLite and directory permissions
python scripts/init_production.py

# Run the 12-point automated test suite
python -m unittest tests/test_production.py
```

### Verified Test Scenarios:
- [x] Homepage (`/`) returns HTTP 200 with full styles and fonts.
- [x] Product catalog (`/shop`) and product details (`/shop/p1`) return HTTP 200.
- [x] Cart and Checkout pages load with 36-state dynamic shipping calculation.
- [x] Health check endpoint (`/healthz`) returns HTTP 200 with JSON status.
- [x] File upload validator restricts files to safe images (`.png, .jpg, .jpeg, .webp, .svg, .jfif`).
- [x] Brute-force rate limiter blocks malicious login attempts on `/admin/login`.
- [x] Custom 404 handler renders error page cleanly without stack trace leakage.
- [x] Dual-database engine supports SQLite and PostgreSQL.
- [x] Total files in folder is strictly under 100 files for GitHub web drag-and-drop.
