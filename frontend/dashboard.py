import os
import sys
import urllib.parse
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pandas as pd
import plotly.express as px
import streamlit as st

from app.auth import authenticate_owner, get_owner_profile, init_auth_db, register_owner, update_owner_guidelines
from app.database import clear_custom_reviews, init_db, load_all_reviews, save_review
from app.llm_generator import generate_review_response
from app.ml_inference import AspectClassifier
from app.rag_pipeline import index_brand_docs, retrieve_brand_context
from app.schemas import ReviewRequest
from app.url_parser import extract_shop_from_maps_url

st.set_page_config(page_title="ReputeAI — Smart Google Review Assistant", page_icon="⭐", layout="wide")


@st.cache_resource
def load_engine():
    init_auth_db()
    init_db()
    index_brand_docs()
    return AspectClassifier()


classifier = load_engine()

# --- Session State for Owner Auth ---
if "logged_in_owner" not in st.session_state:
    st.session_state.logged_in_owner = None

# =========================================================
# VIEW 1: CLEAN OWNER LOGIN / REGISTER PORTAL
# =========================================================
if not st.session_state.logged_in_owner:
    st.markdown("## ⭐ ReputeAI — Google Maps Review Assistant")
    st.caption("Automatically reply to your shop's Google Maps reviews politely using your own shop rules.")

    left_spacer, auth_col, right_spacer = st.columns([1, 1.4, 1])
    with auth_col:
        st.info("👋 **Quick Demo Login:** User ID: `demo_owner` | Password: `demo123`")
        login_tab, reg_tab = st.tabs(["🔐 Business Owner Login", "🆕 Create Shop Account"])

        with login_tab:
            with st.form("login_form"):
                uid = st.text_input("User ID", placeholder="e.g., demo_owner")
                pwd = st.text_input("Password", type="password", placeholder="Enter your password")
                submitted = st.form_submit_button("Login to My Shop Dashboard", type="primary", use_container_width=True)
                if submitted:
                    owner = authenticate_owner(uid, pwd)
                    if owner:
                        st.session_state.logged_in_owner = owner["user_id"]
                        st.rerun()
                    else:
                        st.error("Invalid User ID or Password. Try again or create a new shop account.")

        with reg_tab:
            with st.form("register_form"):
                new_uid = st.text_input("Choose User ID", placeholder="e.g., pune_cafe")
                new_pwd = st.text_input("Choose Password", type="password", placeholder="Minimum 4 characters")
                new_shop = st.text_input("Your Shop / Business Name", placeholder="e.g., Sai Krupa Snacks & Cafe")
                new_url = st.text_input("Google Maps Location URL (Optional)", placeholder="https://maps.google.com/...")
                reg_btn = st.form_submit_button("Create My Shop Account", type="primary", use_container_width=True)
                if reg_btn:
                    ok, msg = register_owner(new_uid, new_pwd, new_shop, new_url)
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)
    st.stop()

# =========================================================
# VIEW 2: LOGGED-IN BUSINESS OWNER WORKSPACE
# =========================================================
owner_id = st.session_state.logged_in_owner
profile = get_owner_profile(owner_id)

# --- Left Sidebar: Simple Shop Location & Reply Guidelines ---
with st.sidebar:
    st.markdown(f"### 🏪 {profile['shop_name']}")
    st.caption(f"Logged in as `{owner_id}`")
    if st.button("🚪 Logout", use_container_width=True):
        st.session_state.logged_in_owner = None
        st.rerun()

    st.divider()
    st.markdown("#### 📋 My Shop Guidelines")
    st.caption("Gemini follows these rules whenever replying to your customers.")

    shop_name_input = st.text_input("Shop Name", value=profile["shop_name"])
    maps_url_input = st.text_input(
        "Google Maps Shop URL",
        value=profile.get("maps_url", ""),
        placeholder="Paste your Google Maps shop link here",
    )
    tone_options = [
        "Warm, polite, and solution-oriented",
        "Professional & formal",
        "Friendly & energetic",
    ]
    current_tone = profile.get("tone") if profile.get("tone") in tone_options else tone_options[0]
    tone_input = st.selectbox("Reply Style", tone_options, index=tone_options.index(current_tone))

    guidelines_input = st.text_area(
        "Reply Rules & Offer Guidelines",
        value=profile.get("guidelines", ""),
        height=150,
        help="Example: Always reply politely in customer's language. Offer a free dessert on 1-2 star complaints.",
    )

    if st.button("💾 Save My Guidelines", type="primary", use_container_width=True):
        parsed_name, parsed_tone = extract_shop_from_maps_url(maps_url_input)
        final_shop_name = parsed_name if (parsed_name and maps_url_input != profile.get('maps_url', '')) else shop_name_input
        final_tone = parsed_tone if (parsed_name and maps_url_input != profile.get('maps_url', '')) else tone_input
        update_owner_guidelines(owner_id, final_shop_name, profile.get('replier_name', final_shop_name), maps_url_input, final_tone, guidelines_input)
        os.makedirs("data/brand_knowledge", exist_ok=True)
        policy_path = f"data/brand_knowledge/{owner_id}_policy.md"
        with open(policy_path, "w", encoding="utf-8") as f:
            f.write(
                f"# {shop_name_input} Reply Guidelines\n"
                f"- Maps URL: {maps_url_input}\n"
                f"- Tone: {tone_input}\n"
                f"- Guidelines: {guidelines_input}\n"
            )
        index_brand_docs()
        st.success("✅ Guidelines saved! Gemini will use these rules.")
        st.rerun()

# --- Main Clean Header ---
st.markdown(f"## ⭐ {profile['shop_name']} — Customer Review Assistant")
if profile.get("maps_url"):
    st.caption(f"📍 Connected Google Maps Location: {profile['maps_url']}")
else:
    st.caption("👈 Add your Google Maps Shop URL & Reply Guidelines in the left sidebar anytime.")

tab1, tab2 = st.tabs(["💬 Reply to Customer Review", "📊 My Shop Reviews & History"])

# --- TAB 1: SIMPLE 2-COLUMN REVIEW RESPONDER ---
with tab1:
    in_col, out_col = st.columns([1, 1.1], gap="large")

    with in_col:
        st.markdown("#### 1️⃣ Enter Customer Review")
        reviewer_name = st.text_input("Customer Name", value="Aarav")
        rating = st.slider("Customer Star Rating", 1, 5, 2)
        review_text = st.text_area(
            "What did the customer write on Google Maps?",
            value="Service thodi slow hoti pan food taste ekdam mast hoti!",
            height=120,
        )
        gen_btn = st.button("✨ Generate Polite Reply", type="primary", use_container_width=True)

    with out_col:
        st.markdown("#### 2️⃣ Ready-to-Post Polite Reply")
        if gen_btn and review_text.strip():
            with st.spinner("Crafting polite reply using your shop guidelines..."):
                req = ReviewRequest(
                    business_name=profile["shop_name"],
                    reviewer_name=reviewer_name,
                    rating=rating,
                    review_text=review_text,
                )
                aspects, urgency = classifier.predict(req.review_text, req.rating)
                rag_ctx = retrieve_brand_context(f"{profile['shop_name']} {req.review_text}")
                combined_context = (
                    f"Owner Custom Guidelines ({profile['shop_name']}): {profile['guidelines']}\n"
                    f"Preferred Tone: {profile['tone']}\n"
                    f"{rag_ctx}"
                )
                result = generate_review_response(req, aspects, urgency, combined_context)

                save_review(
                    business_name=profile["shop_name"],
                    reviewer_name=reviewer_name,
                    rating=rating,
                    review_text=review_text,
                    aspects=result.aspects,
                    urgency=result.urgency,
                    public_reply=result.public_reply,
                    owner_alert=result.owner_whatsapp_alert,
                    owner_id=owner_id,
                )

            st.success("✅ Reply generated & saved to your shop history!")
            st.markdown("**Copy & Paste this on Google Maps** *(click top-right copy icon)*:")
            st.code(result.public_reply, language=None)

            st.caption(f"Detected Topic: `{', '.join(result.aspects)}`  |  Priority: `{result.urgency}`")

            if result.urgency == "High":
                st.warning(f"⚠️ **Owner Alert:** {result.owner_whatsapp_alert}")

            wa_url = f"https://wa.me/?text={urllib.parse.quote(result.owner_whatsapp_alert)}"
            st.link_button("📲 Forward Alert to My WhatsApp", wa_url)
        else:
            st.info("👈 Enter a customer review on the left and click **✨ Generate Polite Reply**.")

# --- TAB 2: SIMPLE SHOP SUMMARY & HISTORY ---
with tab2:
    df = load_all_reviews(owner_id=owner_id)

    total_revs = len(df)
    avg_rating = round(float(df["rating"].mean()), 2) if total_revs else 0.0
    urgent_cnt = int((df["rating"] <= 2).sum()) if total_revs else 0

    m1, m2, m3 = st.columns(3)
    m1.metric("Total Replies Saved", f"{total_revs}")
    m2.metric("Average Rating", f"{avg_rating} / 5.0")
    m3.metric("Needs Attention (1–2 ⭐)", f"{urgent_cnt}")

    if not df.empty:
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
            title="Customer Star Rating Breakdown",
            color="Stars",
            text="Reviews",
        )
        fig.update_layout(showlegend=False, height=260, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig, use_container_width=True)

        st.dataframe(df, use_container_width=True)

        c1, c2 = st.columns([1, 1])
        with c1:
            st.download_button(
                "⬇️ Download Reply History (CSV)",
                data=df.to_csv(index=False).encode("utf-8"),
                file_name=f"{owner_id}_review_replies.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with c2:
            if st.button("🧹 Clear My Test Reviews", use_container_width=True):
                clear_custom_reviews(owner_id=owner_id)
                st.rerun()
    else:
        st.info("No reviews replied yet for your shop. Go to **💬 Reply to Customer Review** to create your first reply!")