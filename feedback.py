"""Feedback / contact box. Messages go to a 'feedback' tab of the same Google Sheet."""
import time

import streamlit as st

from listing_store import now_text

HEADER = ["created_at", "name", "email", "type", "stars", "message", "reply_ok"]
KINDS = ["Suggestion", "Problem or bug", "Question", "Compliment"]
MAX_PER_SESSION = 5
COOLDOWN_SECONDS = 20


@st.cache_resource
def _worksheet():
    import gspread

    client = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
    book = client.open_by_key(st.secrets["users_sheet"]["sheet_id"])
    try:
        ws = book.worksheet("feedback")
    except gspread.WorksheetNotFound:
        ws = book.add_worksheet("feedback", rows=1000, cols=len(HEADER))
    if not ws.row_values(1):
        ws.update(range_name=f"A1:{chr(64 + len(HEADER))}1", values=[HEADER])
    return ws


def load_feedback():
    import pandas as pd

    rows = _worksheet().get_all_values()[1:]
    padded = [(r + [""] * len(HEADER))[: len(HEADER)] for r in rows]
    return pd.DataFrame(padded, columns=HEADER).iloc[::-1].reset_index(drop=True)


def save_feedback(user, kind, stars, message, reply_ok):
    _worksheet().append_row(
        [now_text(), user["name"], user["email"], kind, stars or "", message, "yes" if reply_ok else "no"],
        value_input_option="RAW",
    )


def render_feedback_tab(user):
    st.write("Tell us what works, what doesn't, and what you would like to see. "
             "Every message is read.")
    with st.form("feedback_form", clear_on_submit=True):
        kind = st.selectbox("What is this about?", KINDS)
        stars = st.radio("How would you rate SmartRent Nairobi? (optional)", [0, 5, 4, 3, 2, 1],
                         horizontal=True,
                         format_func=lambda n: "Skip" if n == 0 else "★" * n)
        message = st.text_area("Your message", max_chars=1000,
                               placeholder="Write here. Please do not include passwords.")
        reply_ok = st.checkbox(f"You may reply to me at {user['email']}")
        go = st.form_submit_button("Send feedback", type="primary")
    if not go:
        return
    sent = st.session_state.get("feedback_sent", 0)
    last = st.session_state.get("feedback_last", 0.0)
    if not message.strip():
        st.error("Please write a message first.")
    elif sent >= MAX_PER_SESSION:
        st.warning("You have sent several messages already. Thank you, we have them.")
    elif time.time() - last < COOLDOWN_SECONDS:
        st.warning("Please wait a few seconds before sending another message.")
    else:
        try:
            save_feedback(user, kind, stars, message.strip(), reply_ok)
            st.session_state["feedback_sent"] = sent + 1
            st.session_state["feedback_last"] = time.time()
            st.success("Thank you! Your feedback has been sent.")
        except Exception as error:
            st.error(f"Your message could not be sent ({type(error).__name__}). Please try again later.")
    contact = st.secrets.get("contact", {}).get("email") if "contact" in st.secrets else None
    if contact:
        st.caption(f"You can also email us at {contact}.")
