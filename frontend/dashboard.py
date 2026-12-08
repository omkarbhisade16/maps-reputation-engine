import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
import os
import urllib.parse
import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import plotly.express as px
from app.schemas import ReviewRequest
from app.ml_inference import AspectClassifier
from app.rag_pipeline import index_brand_docs, retrieve_brand_context
from app.llm_generator import generate_review_response
from app.database import clear_custom_reviews, init_db, load_all_reviews, save_review

st.set_page_config(page_title="Google Maps Reputation Engine", page_icon="⭐", layout="wide")

@st.cache_resource
def load_classifier():
    init_db()
    index_brand_docs()
    return AspectClassifier()

classifier = load_classifier()

if "trigger_review_submit" not in st.session_state:
    st.session_state.trigger_review_submit = False

def _on_review_enter():
    st.session_state.trigger_review_submit = True

# --- Sidebar: Custom Business Brand Policy Setup ---
with st.sidebar:
    st.header("🏢 Business Profile & Policy")
    st.caption("Customize recovery rules for any local business (indexed live into Qdrant RAG).")
    biz_name_cfg = st.text_input("Sidebar Business Name", value="Koregaon Brew & Bites", key="cfg_biz")
    tone_cfg = st.selectbox(
        "Brand Voice (Select or type your own)",
        ["Warm, empathetic, solution-oriented", "Professional & formal", "Friendly & energetic"],
        accept_new_options=True,
    )
    offer_cfg = st.text_area(
        "Recovery Offer & Escalation Rules",
        value="For 1-2 star reviews involving service_speed, hygiene, or product_quality, apologize sincerely without excuses and offer a complimentary specialty coffee or dessert voucher on their next visit.",
        height=130,
    )
    if st.button("💾 Save & Index Brand Policy"):
        os.makedirs("data/brand_knowledge", exist_ok=True)
        safe_slug = "".join(c.lower() if c.isalnum() else "_" for c in biz_name_cfg).strip("_")
        policy_path = f"data/brand_knowledge/{safe_slug}_policy.md"
        with open(policy_path, "w", encoding="utf-8") as f:
            f.write(f"# {biz_name_cfg} Brand & Recovery Policy\n- Tone: {tone_cfg}\n- Recovery Policy: {offer_cfg}\n")
        index_brand_docs()
        st.success(f"Indexed policy for {biz_name_cfg}!")

st.title("⭐ Google Maps Review & Local Reputation Engine")
st.caption("ML Aspect Classification (DistilBERT) + Brand Policy RAG (Qdrant) + GenAI Reply Synthesis (Gemini) + SQLite Persistence")

tab1, tab2 = st.tabs(["💬 Live Review Responder", "📊 Batch Root-Cause Audit"])

with tab1:
    col1, col2 = st.columns([1, 1])
    with col1:
        business_name = st.text_input("Business Name", value=biz_name_cfg)
        st.caption("⚡ One-Click Demo Presets (Click to auto-fill):")
        p1, p2, p3 = st.columns(3)
        if p1.button("1⭐ Speed Issue", use_container_width=True):
            st.session_state["demo_author"] = "Rahul Deshmukh"
            st.session_state["demo_rating"] = 1
            st.session_state["demo_text"] = "Waited 45 minutes for a cold burger and nobody at the counter cared."
            st.rerun()
        if p2.button("2⭐ Hinglish Hygiene", use_container_width=True):
            st.session_state["demo_author"] = "Snehal Patil"
            st.session_state["demo_rating"] = 2
            st.session_state["demo_text"] = "Biryani kadak hoti pan service khup slow hoti ani table pan ghaan hota."
            st.rerun()
        if p3.button("5⭐ Marathi Praise", use_container_width=True):
            st.session_state["demo_author"] = "Amit Kulkarni"
            st.session_state["demo_rating"] = 5
            st.session_state["demo_text"] = "Khup chhan taste ani staff pan khup polite aahe! Nakki parat yeu."
            st.rerun()

        reviewer_name = st.text_input("Reviewer Name", value=st.session_state.get("demo_author", "Aarav"))
        rating = st.slider("Star Rating", 1, 5, int(st.session_state.get("demo_rating", 1)))
        review_text = st.text_input(
            "Customer Google Review (Press Enter to generate & save)",
            value=st.session_state.get("demo_text", "Waited 40 minutes for cold coffee and the table was sticky."),
            on_change=_on_review_enter,
        )
        analyze_btn = st.button("Generate Reply & Alert", type="primary")

    components.html(
        """
        <script>
        (function() {
            const doc = window.parent.document;
            if (!doc._enterNavAttached) {
                doc._enterNavAttached = true;
                doc.addEventListener('keydown', function(e) {
                    if (e.key !== 'Enter') return;
                    const active = doc.activeElement;
                    if (!active || active.tagName !== 'INPUT') return;
                    const label = active.getAttribute('aria-label') || '';
                    if (label === 'Business Name') {
                        const next = doc.querySelector('input[aria-label="Reviewer Name"]');
                        if (next) {
                            e.preventDefault();
                            e.stopImmediatePropagation();
                            next.focus();
                            next.select();
                        }
                    } else if (label === 'Reviewer Name') {
                        const next = doc.querySelector('input[aria-label^="Customer Google Review"]');
                        if (next) {
                            e.preventDefault();
                            e.stopImmediatePropagation();
                            next.focus();
                            next.select();
                        }
                    }
                }, true);
            }
        })();
        </script>
        """,
        height=0,
    )

    should_run = analyze_btn or st.session_state.trigger_review_submit
    if should_run:
        st.session_state.trigger_review_submit = False

    with col2:
        if should_run and review_text.strip():
            with st.spinner("Running DistilBERT + Qdrant RAG + Gemini & saving to SQLite..."):
                req = ReviewRequest(
                    business_name=business_name,
                    reviewer_name=reviewer_name,
                    rating=rating,
                    review_text=review_text,
                )
                aspects, urgency = classifier.predict(req.review_text, req.rating)
                context = retrieve_brand_context(f"{req.business_name} {req.review_text}")
                result = generate_review_response(req, aspects, urgency, context)

                save_review(
                    business_name=business_name,
                    reviewer_name=reviewer_name,
                    rating=rating,
                    review_text=review_text,
                    aspects=result.aspects,
                    urgency=result.urgency,
                    public_reply=result.public_reply,
                    owner_alert=result.owner_whatsapp_alert,
                )

            st.subheader("1. Aspect & Urgency Classifier")
            st.write(f"**Detected Aspects:** `{', '.join(result.aspects)}` | **Urgency:** `{result.urgency}`")

            st.subheader("2. Ready-to-Post Google Maps Reply (Click top-right icon to copy)")
            st.code(result.public_reply, language=None)

            st.subheader("3. Owner WhatsApp Alert")
            if result.urgency == "High":
                st.error(result.owner_whatsapp_alert)
            else:
                st.info(result.owner_whatsapp_alert)

            wa_url = f"https://wa.me/?text={urllib.parse.quote(result.owner_whatsapp_alert)}"
            st.link_button("📲 Send Alert via WhatsApp", wa_url)
            st.caption("✅ Saved permanently to SQLite (`data/reputation.db`) & synced to Tab 2.")

with tab2:
    st.subheader("Monthly Operational Complaint Breakdown & Batch Reply Generator")
    uploaded = st.file_uploader("Upload Google Maps Reviews CSV (columns: reviewer_name, rating, review_text)", type=["csv"])
    df = pd.read_csv(uploaded) if uploaded else load_all_reviews()

    # Executive KPIs
    total_revs = len(df)
    avg_rating = round(float(df["rating"].mean()), 2) if total_revs else 0.0
    low_ratings = int((df["rating"] <= 2).sum()) if total_revs else 0
    k1, k2, k3 = st.columns(3)
    k1.metric("Total Tracked Reviews", f"{total_revs}")
    k2.metric("Average Star Rating", f"{avg_rating} / 5.0")
    k3.metric("Critical (1-2 Star) Reviews", f"{low_ratings}")

    if not df.empty and "rating" in df.columns:
        rating_counts = (
            df["rating"]
            .value_counts()
            .reindex([1, 2, 3, 4, 5], fill_value=0)
            .reset_index()
        )
        rating_counts.columns = ["Stars", "Reviews"]
        rating_counts["Stars"] = rating_counts["Stars"].astype(str) + " ⭐"
        fig = px.bar(
            rating_counts,
            x="Stars",
            y="Reviews",
            title="Star Rating Distribution (1⭐ to 5⭐)",
            color="Stars",
            text="Reviews",
        )
        fig.update_layout(showlegend=False, height=280, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig, use_container_width=True)

    st.dataframe(df, use_container_width=True)
    if uploaded is None and st.button("🧹 Clear Live Saved Reviews (Keep Default 5)"):
        clear_custom_reviews()
        st.rerun()

    generate_all_replies = st.checkbox("Also draft AI replies & WhatsApp alerts for every row in CSV", value=False)

    if st.button("Run Root-Cause Audit", type="primary"):
        aspect_counts = {}
        enriched_rows = []
        progress = st.progress(0)

        for idx, row in df.iterrows():
            rev_text = str(row["review_text"])
            rev_rating = int(row["rating"])
            rev_name = str(row.get("reviewer_name", "Customer"))

            aspects, urgency = classifier.predict(rev_text, rev_rating)
            for a in aspects:
                aspect_counts[a] = aspect_counts.get(a, 0) + 1

            reply_text = ""
            alert_text = ""
            if generate_all_replies:
                req = ReviewRequest(
                    business_name=biz_name_cfg,
                    reviewer_name=rev_name,
                    rating=rev_rating,
                    review_text=rev_text,
                )
                ctx = retrieve_brand_context(f"{biz_name_cfg} {rev_text}")
                res = generate_review_response(req, aspects, urgency, ctx)
                reply_text = res.public_reply
                alert_text = res.owner_whatsapp_alert

            enriched_rows.append({
                "reviewer_name": rev_name,
                "rating": rev_rating,
                "review_text": rev_text,
                "detected_aspects": ", ".join(aspects),
                "urgency": urgency,
                "drafted_reply": reply_text,
                "owner_alert": alert_text,
            })
            progress.progress((idx + 1) / len(df))

        chart_df = pd.DataFrame(
            list(aspect_counts.items()), columns=["Operational Issue", "Complaint Count"]
        ).sort_values("Complaint Count", ascending=False)
        st.bar_chart(chart_df.set_index("Operational Issue"))

        audit_df = pd.DataFrame(enriched_rows)
        st.dataframe(audit_df, use_container_width=True)
        st.download_button(
            "⬇️ Download Full Audit & Replies (CSV)",
            data=audit_df.to_csv(index=False).encode("utf-8"),
            file_name="reputation_audit_report.csv",
            mime="text/csv",
        )