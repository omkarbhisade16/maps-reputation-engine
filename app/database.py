import sqlite3
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd

DB_PATH = Path("data/reputation.db")


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id TEXT DEFAULT 'demo_owner',
                business_name TEXT NOT NULL,
                reviewer_name TEXT NOT NULL,
                rating INTEGER NOT NULL,
                review_text TEXT NOT NULL,
                aspects TEXT NOT NULL,
                urgency TEXT NOT NULL,
                public_reply TEXT NOT NULL,
                owner_alert TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cols = [r[1] for r in conn.execute("PRAGMA table_info(reviews)").fetchall()]
        if "owner_id" not in cols:
            conn.execute("ALTER TABLE reviews ADD COLUMN owner_id TEXT DEFAULT 'demo_owner'")

        cur = conn.execute("SELECT COUNT(*) FROM reviews WHERE owner_id = 'demo_owner'")
        if cur.fetchone()[0] == 0:
            now_ts = datetime.now(timezone.utc).isoformat()
            seeds = [
                ("demo_owner", "Koregaon Brew & Bites", "Aarav", 1, "Waited 40 minutes for cold coffee and the table was sticky.", "service_speed, hygiene", "High", "Hi Aarav, we sincerely apologize for the 40-minute wait and the table condition. Please accept a complimentary coffee & dessert voucher on your next visit.", "URGENT (1-Star): Aarav reported slow service & sticky table.", now_ts),
                ("demo_owner", "Koregaon Brew & Bites", "Sneha", 5, "Amazing espresso and super friendly baristas!", "product_quality, staff_behavior", "Low", "Thank you so much Sneha! We are thrilled you loved the espresso and our team. See you soon!", "5-Star Praise from Sneha.", now_ts),
                ("demo_owner", "Koregaon Brew & Bites", "Rohan", 2, "Pasta was overpriced and took forever to arrive.", "pricing, service_speed", "High", "Hi Rohan, thank you for your feedback. We are sorry for the delay and value experience—we would love to make it right on your next visit.", "URGENT (2-Star): Rohan flagged pricing & delay.", now_ts),
                ("demo_owner", "Koregaon Brew & Bites", "Priya", 4, "Cozy ambience and great cold brew, slightly crowded on weekends.", "product_quality", "Low", "Thanks Priya! Glad you enjoyed the cold brew and ambience. We look forward to welcoming you again!", "4-Star Review from Priya.", now_ts),
                ("demo_owner", "Koregaon Brew & Bites", "Vikram", 2, "Washroom was not clean and staff seemed distracted.", "hygiene, staff_behavior", "High", "Hi Vikram, we deeply apologize for the hygiene lapse. Our manager has addressed this immediately—please allow us to host you with a complimentary treat.", "URGENT (2-Star): Vikram reported washroom hygiene issue.", now_ts),
            ]
            conn.executemany(
                """
                INSERT INTO reviews (owner_id, business_name, reviewer_name, rating, review_text, aspects, urgency, public_reply, owner_alert, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                seeds,
            )
        conn.commit()


def save_review(
    business_name: str,
    reviewer_name: str,
    rating: int,
    review_text: str,
    aspects: list[str],
    urgency: str,
    public_reply: str,
    owner_alert: str,
    owner_id: str = "demo_owner",
) -> None:
    init_db()
    created_at = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO reviews (
                owner_id, business_name, reviewer_name, rating, review_text,
                aspects, urgency, public_reply, owner_alert, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_id,
                business_name,
                reviewer_name,
                rating,
                review_text,
                ", ".join(aspects),
                urgency,
                public_reply,
                owner_alert,
                created_at,
            ),
        )
        conn.commit()


def load_all_reviews(owner_id: str | None = None) -> pd.DataFrame:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        if owner_id:
            df = pd.read_sql_query(
                "SELECT reviewer_name, rating, review_text, aspects, urgency, public_reply, created_at FROM reviews WHERE owner_id = ? ORDER BY id DESC",
                conn,
                params=(owner_id,),
            )
        else:
            df = pd.read_sql_query(
                "SELECT reviewer_name, rating, review_text, aspects, urgency, public_reply, created_at FROM reviews ORDER BY id DESC",
                conn,
            )
    return df


def clear_custom_reviews(owner_id: str = "demo_owner") -> None:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        if owner_id == "demo_owner":
            conn.execute(
                "DELETE FROM reviews WHERE owner_id = 'demo_owner' AND id NOT IN (SELECT id FROM reviews WHERE owner_id = 'demo_owner' ORDER BY id ASC LIMIT 5)"
            )
        else:
            conn.execute("DELETE FROM reviews WHERE owner_id = ?", (owner_id,))
        conn.commit()