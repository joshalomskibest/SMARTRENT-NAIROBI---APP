"""Accounts for SmartRent Nairobi, stored in a Google Sheet.

Passwords are never saved as typed: only a salted PBKDF2 hash is stored.
The sheet lives in Google Drive and is reached through a service account whose
key is kept in Streamlit Secrets (never in GitHub).
"""
import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

import streamlit as st

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8
MAX_FAILED_ATTEMPTS = 5
ITERATIONS = 200_000
HEADER = ["created_at", "name", "email", "password_hash", "last_login", "role", "must_change"]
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
                return number, dict(zip(HEADER, row + [""] * len(HEADER)))
        return None

    def add_user(self, name, email, password_hash, role):
        stamp = now_text()
        # RAW stops the sheet from treating typed text as a formula
        self.ws.append_row(
            [stamp, name, email, password_hash, stamp, role], value_input_option="RAW"
        )

    def record_login(self, row_number):
        self._set(row_number, "last_login", now_text())

    def set_password(self, row_number, password_hash, must_change):
        """Save a new password hash. must_change="yes" makes the user choose their own next."""
        self._set(row_number, "password_hash", password_hash)
        self._set(row_number, "must_change", "yes" if must_change else "")

    def _set(self, row_number, column, value):
        cell = f"{chr(65 + HEADER.index(column))}{row_number}"
        self.ws.update(range_name=cell, values=[[value]], value_input_option="RAW")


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
    if not first_row or (len(first_row) < len(HEADER) and first_row == HEADER[: len(first_row)]):
        # a new sheet, or an older one from before a column was added: write the full heading
        sheet.update(range_name=f"A1:{chr(64 + len(HEADER))}1", values=[HEADER])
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
    return True, "", {"name": name, "email": email, "role": role, "must_change": False}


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
    return True, "", {"name": record["name"], "email": record["email"], "role": role,
                      "must_change": record.get("must_change") == "yes"}


# ---------- Password changes and resets ----------
TEMP_ALPHABET = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no look-alike letters


def generate_temp_password(length=12):
    return "".join(secrets.choice(TEMP_ALPHABET) for _ in range(length))


def admin_reset_password(store, email):
    """Set a random temporary password. Returns (ok, temp_password_or_message)."""
    found = store.find_user(email)
    if not found:
        return False, "No account with that email."
    temp = generate_temp_password()
    store.set_password(found[0], hash_password(temp), must_change=True)
    return True, temp


def change_password(store, email, new_password, current_password=None):
    """Let a user choose a new password. Pass current_password except right after a reset."""
    found = store.find_user(email)
    if not found:
        return False, "Account not found."
    stored = found[1]["password_hash"]
    if current_password is not None and not verify_password(current_password, stored):
        return False, "The current password is not correct."
    if len(new_password) < MIN_PASSWORD:
        return False, f"Use a password of at least {MIN_PASSWORD} characters."
    if verify_password(new_password, stored):
        return False, "Choose a password different from the current one."
    store.set_password(found[0], hash_password(new_password), must_change=False)
    return True, ""


# ---------- Session ----------
def current_user():
    return st.session_state.get("user")


def sign_out():
    st.session_state.pop("user", None)
    st.session_state.pop("result", None)


def render_change_password(user, forced=False):
    """Change-password form. forced=True is shown right after an admin reset."""
    store, error = get_store()
    if store is None:
        st.error(f"Accounts are not available right now ({error}).")
        return
    with st.form("forced_pw_form" if forced else "change_pw_form", clear_on_submit=not forced):
        current = None if forced else st.text_input("Current password", type="password", key="cp_cur")
        new = st.text_input("New password", type="password", key="cp_new")
        confirm = st.text_input("Confirm new password", type="password", key="cp_conf")
        go = st.form_submit_button("Save new password", type="primary")
    if not go:
        return
    if st.session_state.get("failed_attempts", 0) >= MAX_FAILED_ATTEMPTS:
        st.error("Too many unsuccessful attempts. Sign out and try again later.")
    elif new != confirm:
        st.error("The two passwords do not match.")
    else:
        ok, message = change_password(store, user["email"], new, current)
        if ok:
            st.session_state["user"] = {**user, "must_change": False}
            st.session_state["failed_attempts"] = 0
            if forced:
                st.rerun()
            st.success("Your password has been changed.")
        else:
            if current is not None and "current" in message:
                st.session_state["failed_attempts"] = st.session_state.get("failed_attempts", 0) + 1
            st.error(message)


@st.dialog("Recover password")
def _recover_dialog():
    """Pop-up window for a password reset request."""
    from resets import get_reset_store, request_reset

    st.write("Enter the email of your account. The app owner will confirm it is you and give you "
             "a temporary password, which you must change when you sign in.")
    with st.form("forgot_form", clear_on_submit=True, border=False):
        email = st.text_input("Email", key="fp_email")
        go = st.form_submit_button("Send request", type="primary", use_container_width=True)
    if not go:
        return
    sent = st.session_state.get("reset_requests", 0)
    if not EMAIL_PATTERN.match(email.strip()):
        st.error("Enter an email in the form name@example.com.")
    elif sent >= 3:
        st.warning("You have already sent several requests. Please wait for the app owner.")
    else:
        users, _ = get_store()
        resets, _ = get_reset_store()
        try:
            if users is not None and resets is not None:
                request_reset(users, resets, email)
            st.session_state["reset_requests"] = sent + 1
            # same answer whether or not the account exists, so emails cannot be guessed
            st.success("If an account with that email exists, the app owner has been notified. "
                       "Contact them so they can confirm it is you.")
        except Exception as err:
            st.error(f"The request could not be sent ({type(err).__name__}). Try again later.")


def render_forgot_password():
    """A link-style button under the sign-in form that opens the recovery window."""
    try:
        clicked = st.button("Forgot your password?", type="tertiary", key="forgot_open")
    except Exception:  # older Streamlit without the link-style button
        clicked = st.button("Forgot your password?", key="forgot_open")
    if clicked:
        _recover_dialog()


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
        render_forgot_password()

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
