import hashlib
import os
import sqlite3
from pathlib import Path

DB_PATH = Path("data/reputation.db")


def _hash_password(password: str, salt: str | None = None) -> str:
    if salt is None:
        salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return f"{salt}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, _ = stored_hash.split("$", 1)
        return _hash_password(password, salt) == stored_hash
    except ValueError:
        return False


def init_auth_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS owners (
                user_id TEXT PRIMARY KEY,
                password_hash TEXT NOT NULL,
                shop_name TEXT NOT NULL,
                replier_name TEXT DEFAULT 'Shop Owner',
                maps_url TEXT DEFAULT '',
                tone TEXT DEFAULT 'Warm, polite, and solution-oriented',
                guidelines TEXT DEFAULT 'Thank positive reviewers warmly. For 1-2 star complaints, apologize sincerely without excuses and invite them back.',
                is_active INTEGER DEFAULT 1,
                last_checked_at TEXT DEFAULT 'Never'
            )
            """
        )
        # Safe migrations for existing databases
        cols = [r[1] for r in conn.execute("PRAGMA table_info(owners)").fetchall()]
        if "replier_name" not in cols:
            conn.execute("ALTER TABLE owners ADD COLUMN replier_name TEXT DEFAULT 'Shop Owner'")
        if "is_active" not in cols:
            conn.execute("ALTER TABLE owners ADD COLUMN is_active INTEGER DEFAULT 1")
        if "last_checked_at" not in cols:
            conn.execute("ALTER TABLE owners ADD COLUMN last_checked_at TEXT DEFAULT 'Never'")

        # Seed demo owner if not present
        cur = conn.execute("SELECT 1 FROM owners WHERE user_id = ?", ("demo_owner",))
        if cur.fetchone() is None:
            conn.execute(
                """
                INSERT INTO owners (user_id, password_hash, shop_name, replier_name, maps_url, tone, guidelines, is_active, last_checked_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, 'Ready')
                """,
                (
                    "demo_owner",
                    _hash_password("demo123"),
                    "Koregaon Brew & Bites",
                    "Team Koregaon Brew",
                    "https://maps.google.com/?q=Koregaon+Brew+and+Bites+Pune",
                    "Warm, polite, and solution-oriented",
                    "Always reply politely in the customer's language (English, Marathi, or Hinglish). For 1-2 star complaints, apologize sincerely and offer a complimentary coffee/dessert voucher on their next visit.",
                ),
            )
        conn.commit()


def register_owner(user_id: str, password: str, shop_name: str, replier_name: str = "Shop Owner", maps_url: str = "") -> tuple[bool, str]:
    init_auth_db()
    uid = user_id.strip().lower()
    if len(uid) < 3 or len(password) < 4 or not shop_name.strip():
        return False, "User ID (min 3 chars), Password (min 4 chars), and Shop Name are required."
    with sqlite3.connect(DB_PATH) as conn:
        exists = conn.execute("SELECT 1 FROM owners WHERE user_id = ?", (uid,)).fetchone()
        if exists:
            return False, "This User ID is already taken. Please choose another."
        conn.execute(
            "INSERT INTO owners (user_id, password_hash, shop_name, replier_name, maps_url, is_active) VALUES (?, ?, ?, ?, ?, 1)",
            (uid, _hash_password(password), shop_name.strip(), replier_name.strip() or shop_name.strip(), maps_url.strip()),
        )
        conn.commit()
    return True, "Account created! You can now log in."


def authenticate_owner(user_id: str, password: str) -> dict | None:
    init_auth_db()
    uid = user_id.strip().lower()
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM owners WHERE user_id = ?", (uid,)).fetchone()
        if row and _verify_password(password, row["password_hash"]):
            return dict(row)
    return None


def get_owner_profile(user_id: str) -> dict | None:
    init_auth_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM owners WHERE user_id = ?", (user_id,)).fetchone()
        return dict(row) if row else None


def update_owner_guidelines(user_id: str, shop_name: str, replier_name: str, maps_url: str, tone: str, guidelines: str) -> None:
    init_auth_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            UPDATE owners
            SET shop_name = ?, replier_name = ?, maps_url = ?, tone = ?, guidelines = ?
            WHERE user_id = ?
            """,
            (shop_name.strip(), replier_name.strip() or shop_name.strip(), maps_url.strip(), tone, guidelines.strip(), user_id),
        )
        conn.commit()


def list_all_owners() -> list[dict]:
    init_auth_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT user_id, shop_name, replier_name, maps_url, is_active, last_checked_at FROM owners ORDER BY user_id"
        ).fetchall()
        return [dict(r) for r in rows]


def set_owner_active_status(user_id: str, is_active: bool) -> None:
    init_auth_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("UPDATE owners SET is_active = ? WHERE user_id = ?", (1 if is_active else 0, user_id))
        conn.commit()