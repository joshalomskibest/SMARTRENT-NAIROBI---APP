"""Admin page: only the one email named in Streamlit Secrets can open it."""
import streamlit as st

import auth
from feedback import load_feedback
from listing_store import LISTING_STATUSES
from listings import get_store, refresh
from resets import get_reset_store


def is_admin(user):
    """True only for the single email set as [admin] email in Streamlit Secrets."""
    try:
        admin_email = str(st.secrets["admin"]["email"]).strip().lower()
    except Exception:
        return False
    return bool(admin_email) and user.get("email", "").strip().lower() == admin_email


def render_admin(user):
    if not is_admin(user):  # checked again here, not only when the menu is drawn
        st.error("This page is only for the app owner.")
        return
    st.markdown("## Admin")
    store, error = get_store()
    if store is None:
        st.error(f"Listings storage is not available ({error}).")
        return
    try:
        listings = store.listings(LISTING_STATUSES, include_expired=True)
        reports = store.reports()
        feedback = load_feedback()
        users = auth.get_store()[0]
        user_count = max(len(users.ws.get_all_values()) - 1, 0) if users else 0
    except Exception as err:
        st.error(f"Could not load the data ({type(err).__name__}).")
        return

    if st.button("Refresh data"):
        refresh()
        st.rerun()

    a, b, c, d, e = st.columns(5)
    a.metric("Accounts", user_count)
    b.metric("Live listings", int(((listings["status"] == "active") & (listings["days_left"] > 0)).sum()))
    c.metric("Under review", int((listings["status"] == "under review").sum()))
    d.metric("Reports", len(reports))
    e.metric("Feedback", len(feedback))

    tab_l, tab_r, tab_f, tab_p = st.tabs(["Listings", "Reports", "Feedback", "Password resets"])

    with tab_l:
        if listings.empty:
            st.info("No listings yet.")
        else:
            shown = listings[["listing_id", "status", "days_left", "neighborhood", "bedrooms", "asking_rent",
                              "owner_name", "owner_email", "phone", "created_at"]]
            st.dataframe(shown, use_container_width=True, hide_index=True)
            counts = reports.groupby("listing_id").size() if not reports.empty else {}
            options = {
                row["listing_id"]: (f"{row['listing_id']}  |  {row['neighborhood']}, "
                                    f"{int(row['bedrooms'])} bed, KSh {row['asking_rent']:,.0f}  |  "
                                    f"{row['status']}  |  {int(counts.get(row['listing_id'], 0))} reports")
                for _, row in listings.iterrows()
            }
            pick = st.selectbox("Pick a listing", list(options), format_func=options.get)
            c1, c2, c3 = st.columns(3)
            for col, label, status in ((c1, "Remove", "removed"),
                                       (c2, "Restore (set active)", "active"),
                                       (c3, "Set under review", "under review")):
                if col.button(label, key=f"adm_{status}", use_container_width=True):
                    try:
                        store.admin_set_status(pick, status)
                        refresh()
                        st.success(f"Listing {pick} is now: {status}.")
                        st.rerun()
                    except Exception as err:
                        st.error(f"Could not change it ({type(err).__name__}).")
            st.caption("Removing hides a listing from the app. Photos stay in Cloudinary "
                       "until you delete them in its Media Library.")

    with tab_r:
        if reports.empty:
            st.info("No reports.")
        else:
            st.dataframe(reports.iloc[::-1], use_container_width=True, hide_index=True)

    with tab_f:
        if feedback.empty:
            st.info("No feedback yet.")
        else:
            kinds = ["All"] + sorted(feedback["type"].unique())
            kind = st.selectbox("Type", kinds)
            view = feedback if kind == "All" else feedback[feedback["type"] == kind]
            st.dataframe(view, use_container_width=True, hide_index=True)

    with tab_p:
        _render_resets(users)


def _render_resets(users):
    resets, error = get_reset_store()
    if users is None or resets is None:
        st.error(f"Password resets are not available ({error}).")
        return
    st.warning("Before giving anyone a temporary password, make sure it really is that person: "
               "call or message them on a number you already know, or meet them.")
    shown = st.session_state.get("temp_password")
    if shown:
        st.success(f"Temporary password for {shown[0]}. It is shown only now and is not saved "
                   "anywhere. Send it to them privately. They must choose a new one when they sign in.")
        st.code(shown[1], language=None)
        if st.button("Hide it"):
            st.session_state.pop("temp_password", None)
            st.rerun()

    try:
        pending = resets.pending()
    except Exception as err:
        st.error(f"Could not load requests ({type(err).__name__}).")
        return
    st.markdown("#### Waiting requests")
    if not pending:
        st.info("No requests waiting.")
    for item in pending:
        found = users.find_user(item["email"])
        name = found[1]["name"] if found else "(no account)"
        c1, c2 = st.columns([3, 1], vertical_alignment="center")
        c1.text(f"{name}  |  {item['email']}  |  asked {item['created_at']}")
        if c2.button("Reset", key=f"rs_{item['email']}"):
            _do_reset(users, resets, item["email"])

    st.markdown("#### Reset by email")
    with st.form("manual_reset"):
        email = st.text_input("Account email")
        go = st.form_submit_button("Create temporary password")
    if go and email.strip():
        _do_reset(users, resets, email)


def _do_reset(users, resets, email):
    try:
        ok, result = auth.admin_reset_password(users, email)
        if not ok:
            st.error(result)
            return
        resets.mark_done(email)
        st.session_state["temp_password"] = (email.strip().lower(), result)
        st.rerun()
    except Exception as err:
        st.error(f"Could not reset ({type(err).__name__}).")
