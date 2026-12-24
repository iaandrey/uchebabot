import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0) or None
MANAGER_USERNAME = os.getenv("MANAGER_USERNAME", "").strip().lstrip("@")
DATA_DIR = Path(os.getenv("DATA_DIR", "").strip() or (BASE_DIR / "data"))
DB_PATH = DATA_DIR / "orders.db"

PORT = int(os.getenv("PORT", "8080") or 8080)
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "").strip().rstrip("/")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip() or None
SKIP_SET_WEBHOOK = os.getenv("SKIP_SET_WEBHOOK", "") == "1"
_render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
if not WEBHOOK_URL and _render_url:
    WEBHOOK_URL = _render_url + "/webhook"
