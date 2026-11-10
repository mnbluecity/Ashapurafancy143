#!/usr/bin/env python3
"""
ASHAPURA JEWELS - DATABASE & MEDIA BACKUP UTILITY (scripts/backup_db.py)
Creates an automated, timestamped backup archive of:
- SQLite Database (ashapura.db)
- Data JSON files (products.json, orders.json, settings.json, shipping_states.json, admin.json)
- Uploaded media assets (uploads/)
"""

import os
import shutil
import tarfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or (ROOT / "data")).resolve()
UPLOADS_DIR = Path(os.environ.get("UPLOADS_DIR") or (DATA_DIR / "uploads" if os.environ.get("DATA_DIR") else ROOT / "uploads")).resolve()
BACKUPS_DIR = ROOT / "backups"


def create_backup():
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive_name = f"ashapura_backup_{timestamp}.tar.gz"
    archive_path = BACKUPS_DIR / archive_name

    print(f"[*] Starting backup to: {archive_path}")
    print(f"[*] Data directory: {DATA_DIR}")
    print(f"[*] Uploads directory: {UPLOADS_DIR}")

    with tarfile.open(archive_path, "w:gz") as tar:
        # 1. Backup SQLite database file
        db_file = DATA_DIR / "ashapura.db"
        if db_file.exists():
            tar.add(db_file, arcname="ashapura.db")
            print(f"  [+] Added SQLite database: {db_file.name} ({db_file.stat().st_size} bytes)")

        # 2. Backup all JSON data files
        if DATA_DIR.exists():
            for json_file in DATA_DIR.glob("*.json"):
                tar.add(json_file, arcname=f"data/{json_file.name}")
                print(f"  [+] Added data file: {json_file.name}")

        # 3. Backup uploaded media files
        if UPLOADS_DIR.exists():
            for media_file in UPLOADS_DIR.glob("*"):
                if media_file.is_file():
                    tar.add(media_file, arcname=f"uploads/{media_file.name}")
            print(f"  [+] Added uploaded media from: {UPLOADS_DIR}")

    file_size_kb = archive_path.stat().st_size / 1024
    print(f"[SUCCESS] Backup created successfully: {archive_name} ({file_size_kb:.2f} KB)")
    return archive_path


if __name__ == "__main__":
    create_backup()
