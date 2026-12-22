"""Password-reset requests, kept in a 'reset_requests' tab of the Google Sheet."""
import streamlit as st

from auth import EMAIL_PATTERN, now_text

HEADER = ["created_at", "email", "status", "handled_at"]


class ResetStore:
    def __init__(self, worksheet):
        self.ws = worksheet

    def _rows(self):
        out = []
        for number, row in enumerate(self.ws.get_all_values()[1:], start=2):
            row = (row + [""] * len(HEADER))[: len(HEADER)]
            if row[1]:
                out.append((number, dict(zip(HEADER, row))))
        return out

    def pending(self):
        return [r for _, r in self._rows() if r["status"] == "pending"]

    def add(self, email):
        email = email.strip().lower()
        if any(r["email"].lower() == email for r in self.pending()):
            return  # one open request per account is enough
        self.ws.append_row([now_text(), email, "pending", ""], value_input_option="RAW")

    def mark_done(self, email):
        email = email.strip().lower()
        for number, row in self._rows():
            if row["email"].lower() == email and row["status"] == "pending":
                self.ws.update(range_name=f"C{number}:D{number}",
                               values=[["done", now_text()]], value_input_option="RAW")


@st.cache_resource
def _worksheet():
    import gspread

    client = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
    book = client.open_by_key(st.secrets["users_sheet"]["sheet_id"])
    try:
        ws = book.worksheet("reset_requests")
    except gspread.WorksheetNotFound:
        ws = book.add_worksheet("reset_requests", rows=500, cols=len(HEADER))
    if not ws.row_values(1):
        ws.update(range_name="A1:D1", values=[HEADER])
    return ws


def get_reset_store():
    try:
        return ResetStore(_worksheet()), None
    except Exception as error:
        return None, type(error).__name__


def request_reset(users, resets, email):
    """Record a request, but only for an email that has an account (nothing is revealed)."""
    email = email.strip().lower()
    if EMAIL_PATTERN.match(email) and users.find_user(email):
        resets.add(email)
