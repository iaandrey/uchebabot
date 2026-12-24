import json
import sqlite3
from datetime import datetime

import config

STATUS_LABELS = {
    "new": "🆕 Новый",
    "in_progress": "🛠 В работе",
    "done": "✅ Готов",
    "rejected": "❌ Отменён",
}


def _connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                full_name TEXT,
                service TEXT NOT NULL,
                subject TEXT NOT NULL,
                topic TEXT NOT NULL,
                volume TEXT NOT NULL,
                deadline TEXT NOT NULL,
                details TEXT,
                contact TEXT,
                shpora_kind TEXT,
                price REAL,
                cutout INTEGER NOT NULL DEFAULT 0,
                files TEXT,
                status TEXT NOT NULL DEFAULT 'new',
                created_at TEXT NOT NULL
            )
            """
        )
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(orders)")}
        if "price" not in columns:
            conn.execute("ALTER TABLE orders ADD COLUMN price REAL")
        if "contact" not in columns:
            conn.execute("ALTER TABLE orders ADD COLUMN contact TEXT")
        if "shpora_kind" not in columns:
            conn.execute("ALTER TABLE orders ADD COLUMN shpora_kind TEXT")
        if "cutout" not in columns:
            conn.execute("ALTER TABLE orders ADD COLUMN cutout INTEGER NOT NULL DEFAULT 0")
        if "files" not in columns:
            conn.execute("ALTER TABLE orders ADD COLUMN files TEXT")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )


def get_meta(key: str):
    with _connect() as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(key: str, value: str) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def create_order(
    user_id: int,
    username: str | None,
    full_name: str,
    service: str,
    subject: str,
    topic: str,
    volume: str,
    deadline: str,
    details: str | None,
    price: float | None = None,
    cutout: bool = False,
    files: list | None = None,
    contact: str | None = None,
    shpora_kind: str | None = None,
) -> int:
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO orders
                (user_id, username, full_name, service, subject, topic, volume, deadline,
                 details, contact, shpora_kind, price, cutout, files, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                username,
                full_name,
                service,
                subject,
                topic,
                volume,
                deadline,
                details,
                contact,
                shpora_kind,
                price,
                int(bool(cutout)),
                json.dumps(files or [], ensure_ascii=False),
                datetime.now().strftime("%d.%m.%Y %H:%M"),
            ),
        )
        return cur.lastrowid


def _row_to_order(row) -> dict:
    o = dict(row)
    try:
        o["files"] = json.loads(o.get("files") or "[]")
    except (TypeError, ValueError):
        o["files"] = []
    o["cutout"] = bool(o.get("cutout"))
    return o


def get_order(order_id: int):
    with _connect() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    return _row_to_order(row) if row else None


def get_user_orders(user_id: int, limit: int = 10):
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    return [_row_to_order(r) for r in rows]


def get_recent_orders(limit: int = 10):
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM orders ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [_row_to_order(r) for r in rows]


def set_status(order_id: int, status: str) -> None:
    with _connect() as conn:
        conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))


def get_stats() -> dict:
    with _connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        rows = conn.execute(
            "SELECT status, COUNT(*) AS n FROM orders GROUP BY status"
        ).fetchall()
    stats = {s: 0 for s in STATUS_LABELS}
    for row in rows:
        stats[row["status"]] = row["n"]
    stats["total"] = total
    return stats
