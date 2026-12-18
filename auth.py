"""Accounts for SmartRent Nairobi, stored in a Google Sheet.

Passwords are never saved as typed: only a salted PBKDF2 hash is stored.
The sheet lives in Google Drive and is reached through a service account whose
key is kept in Streamlit Secrets (never in GitHub).
"""
import hashlib
import hmac
import os
import re
from datetime import datetime, timedelta, timezone

import streamlit as st

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8
MAX_FAILED_ATTEMPTS = 5
ITERATIONS = 200_000
HEADER = ["created_at", "name", "email", "password_hash", "last_login", "role"]
ROLES = ["Tenant", "Property owner"]
NAIROBI = timezone(timedelta(hours=3))


def now_text():
    return datetime.now(NAIROBI).strftime("%Y-%m-%d %H:%M:%S")


# ---------- Passwords ----------
def hash_password(password, salt=None):
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    try:
        _, iterations, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, AttributeError):
        return False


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


# ---------- Storage (Google Sheet) ----------
class SheetStore:
    """Reads and writes the 'users' worksheet. One row per account."""

    def __init__(self, worksheet):
        self.ws = worksheet

    def find_user(self, email):
        """Return (row_number, record) for this email, or None."""
        email = email.strip().lower()
        for number, row in enumerate(self.ws.get_all_values()[1:], start=2):
            if len(row) >= 4 and row[2].strip().lower() == email:
                return number, dict(zip(HEADER, row))
        return None

    def add_user(self, name, email, password_hash, role):
        stamp = now_text()
        # RAW stops the sheet from treating typed text as a formula
        self.ws.append_row(
            [stamp, name, email, password_hash, stamp, role], value_input_option="RAW"
        )

    def record_login(self, row_number):
        self.ws.update_cell(row_number, HEADER.index("last_login") + 1, now_text())


@st.cache_resource
def _worksheet():
    import gspread

    client = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
    book = client.open_by_key(st.secrets["users_sheet"]["sheet_id"])
    try:
        sheet = book.worksheet("users")
    except gspread.WorksheetNotFound:
        sheet = book.add_worksheet("users", rows=1000, cols=len(HEADER))
    if sheet.col_count < len(HEADER):
        sheet.add_cols(len(HEADER) - sheet.col_count)  # older sheets only have 5 columns
    first_row = sheet.row_values(1)
    if not first_row:
        sheet.update(range_name="A1:F1", values=[HEADER])
    elif first_row == HEADER[:-1]:
        # an older sheet from before roles existed: add the new column heading
        sheet.update(range_name="F1", values=[["role"]])
    return sheet


def get_store():
    """Return (store, error_text). The error is shown on the login page if setup is wrong."""
    try:
        return SheetStore(_worksheet()), None
    except Exception as error:  # missing secrets, wrong sheet id, not shared, no internet...
        return None, type(error).__name__


# ---------- Account actions (no screen code, so they can be tested) ----------
def create_account(store, name, email, password, role="Tenant"):
    email = email.strip().lower()
    name = " ".join(name.split())[:60]
    if role not in ROLES:
        role = "Tenant"
    if store.find_user(email):
        return False, "An account with this email already exists. Sign in instead.", None
    store.add_user(name, email, hash_password(password), role)
    return True, "", {"name": name, "email": email, "role": role}


def sign_in_user(store, email, password):
    found = store.find_user(email)
    if not found or not verify_password(password, found[1]["password_hash"]):
        return False, (
            "We could not find an account with that email and password. "
            "If you are new, create an account first."
        ), None
    try:
        store.record_login(found[0])
    except Exception:
        pass  # the login time is nice to have, not essential
    record = found[1]
    role = record.get("role") if record.get("role") in ROLES else "Tenant"
    return True, "", {"name": record["name"], "email": record["email"], "role": role}


# ---------- Session ----------
def current_user():
    return st.session_state.get("user")


def sign_out():
    st.session_state.pop("user", None)
    st.session_state.pop("result", None)


def safe_md(text):
    """Escape characters that Streamlit would read as formatting."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!$<>|~])", r"\\\1", text)


def _start_session(user):
    st.session_state["user"] = user
    st.session_state["failed_attempts"] = 0
    st.rerun()


def render_login():
    """Show the sign-in screen. Call st.stop() afterwards so the rest of the app stays hidden."""
    st.markdown("### Welcome")
    st.write("Sign in to estimate rents and view the market report. New here? Create an account first.")

    store, setup_error = get_store()
    if store is None:
        st.error(
            f"Accounts are not available right now ({setup_error}). "
            "The app owner needs to check the account storage settings."
        )
        return

    tab_in, tab_new = st.tabs(["Sign in", "Create account"])

    with tab_in:
        locked = st.session_state.get("failed_attempts", 0) >= MAX_FAILED_ATTEMPTS
        with st.form("sign_in_form"):
            email = st.text_input("Email", key="si_email")
            password = st.text_input("Password", type="password", key="si_password")
            go = st.form_submit_button("Sign in", type="primary", disabled=locked)
        if locked:
            st.error("Too many unsuccessful attempts. Refresh the page to try again.")
        elif go:
            problems = check_details(email, password)
            if problems:
                for p in problems:
                    st.error(p)
            else:
                ok, message, user = sign_in_user(store, email, password)
                if ok:
                    _start_session(user)
                st.session_state["failed_attempts"] = st.session_state.get("failed_attempts", 0) + 1
                st.error(message)

    with tab_new:
        with st.form("create_form"):
            name = st.text_input("Name", key="nw_name")
            email = st.text_input("Email", key="nw_email")
            password = st.text_input("Password", type="password", key="nw_password")
            confirm = st.text_input("Confirm password", type="password", key="nw_confirm")
            role = st.radio("I am a", ROLES, horizontal=True, key="nw_role",
                            help="Property owners can post listings. Tenants can browse and rate them.")
            go = st.form_submit_button("Create account", type="primary")
        st.caption("We save your name and email to run this app. Your password is stored scrambled, never as typed. "
                   "By creating an account you agree to the Privacy and terms (open it below).")
        if go:
            problems = check_details(email, password, name=name, confirm=confirm)
            if problems:
                for p in problems:
                    st.error(p)
            else:
                ok, message, user = create_account(store, name, email, password, role)
                if ok:
                    _start_session(user)
                st.error(message)
