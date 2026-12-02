import sys
import os
from pathlib import Path

# Add project root to sys.path so app and its templates/data are found
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Ensure VERCEL environment flag is set
os.environ["VERCEL"] = "1"

from app import app

# Vercel WSGI entry point compatibility
handler = app
