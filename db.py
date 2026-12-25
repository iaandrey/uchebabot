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
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                visits INTEGER NOT NULL DEFAULT 0,
                actions INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                full_name TEXT,
                action TEXT NOT NULL,
                detail TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                full_name TEXT,
                rating INTEGER NOT NULL,
                comment TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_reviews_user ON reviews(user_id)")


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


def log_event(
    user_id: int,
    username: str | None,
    full_name: str | None,
    action: str,
    detail: str | None = None,
) -> None:
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    is_visit = action == "start"
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO events (user_id, username, full_name, action, detail, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, username, full_name, action, (detail or "")[:500], now),
        )
        conn.execute(
            """
            INSERT INTO users
                (user_id, username, full_name, first_seen, last_seen, visits, actions)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            ON CONFLICT(user_id) DO UPDATE SET
                username = COALESCE(excluded.username, users.username),
                full_name = excluded.full_name,
                last_seen = excluded.last_seen,
                visits = users.visits + ?,
                actions = users.actions + 1
            """,
            (
                user_id,
                username,
                full_name,
                now,
                now,
                1 if is_visit else 0,
                1 if is_visit else 0,
            ),
        )


def _user_row(row) -> dict:
    u = dict(row)
    u["username"] = u.get("username") or None
    u["full_name"] = u.get("full_name") or ""
    return u


def get_users(limit: int = 50):
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT u.*, (SELECT COUNT(*) FROM orders o WHERE o.user_id = u.user_id) AS orders
            FROM users u
            ORDER BY u.last_seen DESC, u.user_id
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [_user_row(r) for r in rows]


def get_user(user_id: int):
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT u.*, (SELECT COUNT(*) FROM orders o WHERE o.user_id = u.user_id) AS orders
            FROM users u WHERE u.user_id = ?
            """,
            (user_id,),
        ).fetchone()
    return _user_row(row) if row else None


def get_activity_stats() -> dict:
    today = datetime.now().strftime("%d.%m.%Y")
    with _connect() as conn:
        users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        visits = conn.execute("SELECT COALESCE(SUM(visits), 0) FROM users").fetchone()[0]
        events = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        active_today = conn.execute(
            "SELECT COUNT(DISTINCT user_id) FROM events WHERE created_at LIKE ?",
            (today + "%",),
        ).fetchone()[0]
        new_today = conn.execute(
            "SELECT COUNT(*) FROM users WHERE first_seen LIKE ?", (today + "%",)
        ).fetchone()[0]
        active_week = conn.execute(
            "SELECT COUNT(DISTINCT user_id) FROM events "
            "WHERE substr(created_at, 7, 4) || substr(created_at, 4, 2) || substr(created_at, 1, 2) "
            ">= strftime('%Y%m%d', 'now', '-6 days', 'localtime')"
        ).fetchone()[0]
    return {
        "users": users,
        "visits": visits,
        "events": events,
        "active_today": active_today,
        "active_week": active_week,
        "new_today": new_today,
    }


def get_recent_events(limit: int = 30):
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_user_events(user_id: int, limit: int = 20):
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM events WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def add_review(
    user_id: int,
    username: str | None,
    full_name: str | None,
    rating: int,
    comment: str,
) -> int:
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO reviews (user_id, username, full_name, rating, comment, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                user_id,
                username,
                full_name,
                int(rating),
                comment.strip(),
                datetime.now().strftime("%d.%m.%Y %H:%M"),
            ),
        )
        return int(cur.lastrowid)


_REVIEW_SELECT = (
    "SELECT r.*, EXISTS("
    "SELECT 1 FROM orders o WHERE o.user_id = r.user_id AND o.status = 'done'"
    ") AS verified FROM reviews r "
)


def get_reviews(limit: int = 5, offset: int = 0):
    with _connect() as conn:
        rows = conn.execute(
            _REVIEW_SELECT + "ORDER BY r.id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [dict(r) for r in rows]


def get_review(review_id: int):
    with _connect() as conn:
        row = conn.execute(
            _REVIEW_SELECT + "WHERE r.id = ?", (review_id,)
        ).fetchone()
    return dict(row) if row else None


def get_review_stats() -> dict:
    with _connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS count, AVG(rating) AS avg FROM reviews"
        ).fetchone()
    return {"count": row["count"], "avg": row["avg"]}


def delete_review(review_id: int) -> bool:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
        return cur.rowcount > 0
