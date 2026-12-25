import hashlib
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from app.auth import DB_PATH, init_auth_db, list_all_owners
from app.database import init_db, save_review
from app.llm_generator import generate_review_response
from app.ml_inference import AspectClassifier
from app.rag_pipeline import index_brand_docs, retrieve_brand_context
from app.schemas import ReviewRequest


def _ensure_dedup_column() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(reviews)").fetchall()]
        if "external_review_id" not in cols:
            conn.execute("ALTER TABLE reviews ADD COLUMN external_review_id TEXT DEFAULT ''")
        conn.commit()


def _already_replied(owner_id: str, external_id: str) -> bool:
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT 1 FROM reviews WHERE owner_id = ? AND external_review_id = ? LIMIT 1",
            (owner_id, external_id),
        ).fetchone()
        return row is not None


def _mark_replied_id(owner_id: str, reviewer_name: str, review_text: str, external_id: str) -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            UPDATE reviews
            SET external_review_id = ?
            WHERE id = (
                SELECT id FROM reviews
                WHERE owner_id = ? AND reviewer_name = ? AND review_text = ?
                ORDER BY id DESC LIMIT 1
            )
            """,
            (external_id, owner_id, reviewer_name, review_text),
        )
        conn.commit()


def _update_last_checked(owner_id: str, timestamp: str) -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("UPDATE owners SET last_checked_at = ? WHERE user_id = ?", (timestamp, owner_id))
        conn.commit()


def fetch_new_reviews(owner: dict) -> list[dict]:
    """
    Fetches latest Google Maps reviews for an active business.
    If GOOGLE_PLACES_API_KEY is configured, plug in live Places API lookup here.
    Otherwise uses a safe deterministic sample batch for end-to-end verification.
    """
    api_key = os.getenv("GOOGLE_PLACES_API_KEY", "").strip()
    if api_key and owner.get("maps_url"):
        # Ready hook for live Google Places / Business Profile API polling
        pass

    sample_batch = [
        {
            "external_id": f"{owner['user_id']}_auto_001",
            "reviewer_name": "Kiran Deshmukh",
            "rating": 2,
            "review_text": "Order took 35 minutes and the coffee was lukewarm.",
        },
        {
            "external_id": f"{owner['user_id']}_auto_002",
            "reviewer_name": "Meera Joshi",
            "rating": 5,
            "review_text": "Loved the cozy vibe and super polite staff! Will visit again.",
        },
    ]
    return sample_batch


def run_daily_auto_reply() -> dict:
    init_auth_db()
    init_db()
    _ensure_dedup_column()
    index_brand_docs()
    classifier = AspectClassifier()

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    owners = list_all_owners()
    stats = {"owners_checked": 0, "owners_skipped_paused": 0, "new_replies": 0, "skipped_duplicates": 0}

    for owner in owners:
        owner_id = owner["user_id"]
        if not owner.get("is_active", 1):
            stats["owners_skipped_paused"] += 1
            print(f"[SKIPPED - PAUSED] {owner_id} ({owner['shop_name']})")
            continue

        stats["owners_checked"] += 1
        replier = owner.get("replier_name", "Shop Owner")
        incoming = fetch_new_reviews(owner)

        for item in incoming:
            ext_id = item.get("external_id") or hashlib.sha256(
                f"{owner_id}:{item['reviewer_name']}:{item['review_text']}".encode("utf-8")
            ).hexdigest()[:16]

            if _already_replied(owner_id, ext_id):
                stats["skipped_duplicates"] += 1
                continue

            req = ReviewRequest(
                business_name=owner["shop_name"],
                reviewer_name=item["reviewer_name"],
                rating=item["rating"],
                review_text=item["review_text"],
            )
            aspects, urgency = classifier.predict(req.review_text, req.rating)
            rag_ctx = retrieve_brand_context(f"{owner['shop_name']} {req.review_text}")
            combined_context = (
                f"Preferred Tone: {owner.get('tone', 'Warm, polite, and solution-oriented')}\n"
                f"MANDATORY SIGN-OFF: Always end the reply by signing off as '- {replier}'.\n"
                f"For 1-2 star complaints, automatically write a sincere, polite apology immediately.\n"
                f"{rag_ctx}"
            )
            result = generate_review_response(req, aspects, urgency, combined_context)
            final_reply = result.public_reply.strip()
            if replier.lower() not in final_reply.lower():
                final_reply = f"{final_reply}\n\n— {replier}"

            save_review(
                business_name=owner["shop_name"],
                reviewer_name=item["reviewer_name"],
                rating=item["rating"],
                review_text=item["review_text"],
                aspects=result.aspects,
                urgency=result.urgency,
                public_reply=final_reply,
                owner_alert=result.owner_whatsapp_alert,
                owner_id=owner_id,
            )
            _mark_replied_id(owner_id, item["reviewer_name"], item["review_text"], ext_id)
            stats["new_replies"] += 1
            print(f"[AUTO-REPLIED] {owner_id} -> {item['reviewer_name']} ({item['rating']}⭐)")

        _update_last_checked(owner_id, now_str)

    print("DAILY_AUTO_REPLY_SUMMARY:", stats)
    return stats


if __name__ == "__main__":
    run_daily_auto_reply()