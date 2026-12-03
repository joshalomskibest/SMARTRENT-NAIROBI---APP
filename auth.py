"""Demo sign-in gate for SmartRent Nairobi.

This is a demonstration login: it checks that the details are filled in properly,
but it does not verify them against any account list and it never stores or sends
the password. It controls the flow of the app, not who is allowed in.
"""
import re

import streamlit as st

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 6


def check_details(email, password, name=None, confirm=None):
    """Return a list of problems with the form entries (empty list = fine)."""
    problems = []
    if name is not None and not name.strip():
        problems.append("Enter your name.")
    if not EMAIL_PATTERN.match(email.strip()):
        problems.append("Enter an email in the form name@example.com.")
    if len(password) < MIN_PASSWORD:
        problems.append(f"Use a password of at least {MIN_PASSWORD} characters.")
    if confirm is not None and password != confirm:
        problems.append("The two passwords do not match.")
    return problems


def _display_name(email):
    local = email.split("@")[0]
    return re.sub(r"[._\-\d]+", " ", local).strip().title() or "Guest"


def _sign_in(name, email):
    # Only the name and email are kept, and only for this browser session.
    # The password is never saved.
    st.session_state["user"] = {"name": name, "email": email.strip().lower()}
    st.rerun()


def current_user():
    return st.session_state.get("user")


def sign_out():
    st.session_state.pop("user", None)
    st.session_state.pop("result", None)


def render_login():
    """Show the sign-in screen. Call st.stop() afterwards so the rest of the app stays hidden."""
    st.markdown("### Welcome")
    st.write("Sign in or create an account to estimate rents and view the market report.")

    tab_in, tab_new = st.tabs(["Sign in", "Create account"])

    with tab_in:
        with st.form("sign_in_form"):
            email = st.text_input("Email", key="si_email")
            password = st.text_input("Password", type="password", key="si_password")
            go = st.form_submit_button("Sign in", type="primary")
        if go:
            problems = check_details(email, password)
            if problems:
                for p in problems:
                    st.error(p)
            else:
                _sign_in(_display_name(email), email)

    with tab_new:
        with st.form("create_form"):
            name = st.text_input("Name", key="nw_name")
            email = st.text_input("Email", key="nw_email")
            password = st.text_input("Password", type="password", key="nw_password")
            confirm = st.text_input("Confirm password", type="password", key="nw_confirm")
            go = st.form_submit_button("Create account", type="primary")
        if go:
            problems = check_details(email, password, name=name, confirm=confirm)
            if problems:
                for p in problems:
                    st.error(p)
            else:
                _sign_in(name.strip(), email)

    st.caption(
        "Demo sign-in for a university project. Details are not checked against real accounts "
        "and passwords are never stored, so please do not use a password you use elsewhere."
    )
