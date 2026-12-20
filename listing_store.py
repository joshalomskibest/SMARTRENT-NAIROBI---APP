"""Data layer for listings, ratings and reports (three worksheets in the Google Sheet).

No Streamlit code lives here, so it can be tested on its own. Everything is written
with RAW input so text typed by users can never be turned into a spreadsheet formula.
"""
import io
import re
import uuid
from urllib.parse import quote
from datetime import datetime, timedelta, timezone

import pandas as pd
from PIL import Image, ImageOps

NAIROBI = timezone(timedelta(hours=3))

LISTING_HEADER = [
    "listing_id", "created_at", "owner_email", "owner_name", "phone", "neighborhood",
    "bedrooms", "bathrooms", "size_sqm", "building_age", "security", "amenities",
    "asking_rent", "estimated_rent", "description", "photo_urls", "status", "renewed_at",
]
RATING_HEADER = ["listing_id", "tenant_email", "tenant_name", "stars", "comment", "created_at"]
REPORT_HEADER = ["created_at", "listing_id", "reporter_email", "reason"]

MAX_PHOTOS = 3
MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_SIDE = 1600
MAX_PIXELS = 40_000_000
MAX_ACTIVE_PER_OWNER = 10
REPORTS_TO_HIDE = 3
LISTING_STATUSES = ("active", "under review", "removed")
EDITABLE_FIELDS = {"phone", "asking_rent", "description", "status", "renewed_at"}
EXPIRY_DAYS = 60
EXPIRY_WARNING_DAYS = 7
PHONE_PATTERN = re.compile(r"^\+?[0-9][0-9 ]{7,16}$")
CLOUDINARY_PREFIX = "https://res.cloudinary.com/"


def whatsapp_number(phone):
    """Phone as digits for a WhatsApp link (country code first), or None if it can't be used."""
    text = str(phone).strip()
    international = text.startswith("+")
    digits = re.sub(r"\D", "", text)
    if re.fullmatch(r"0[17]\d{8}", digits):          # 0712 345 678
        return "254" + digits[1:]
    if re.fullmatch(r"[17]\d{8}", digits) and not international:   # 712 345 678
        return "254" + digits
    if re.fullmatch(r"254[17]\d{8}", digits):         # 254712345678 or +254...
        return digits
    if international and 8 <= len(digits) <= 15:      # another country's number
        return digits
    return None


def whatsapp_link(phone, message):
    number = whatsapp_number(phone)
    if not number:
        return None
    return f"https://wa.me/{number}?text={quote(message)}"


def days_left(created_at, renewed_at, now=None):
    """Whole days before a listing expires. 0 or less means it has expired."""
    start_text = (str(renewed_at).strip() or str(created_at).strip())
    try:
        start = datetime.strptime(start_text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return EXPIRY_DAYS  # unreadable date: do not hide the listing by mistake
    now = now or datetime.now(NAIROBI).replace(tzinfo=None)
    return EXPIRY_DAYS - int((now - start).total_seconds() // 86400)


def now_text():
    return datetime.now(NAIROBI).strftime("%Y-%m-%d %H:%M:%S")


def col_letter(number):
    return chr(64 + number)  # all our sheets have fewer than 26 columns


# ---------- Photos ----------
def prepare_image(data):
    """Check an uploaded photo and return clean JPEG bytes.

    The photo is re-saved from its pixels only, which drops hidden data such as the
    GPS location a phone camera records, fixes the rotation, and shrinks big files.
    """
    if len(data) > MAX_PHOTO_BYTES:
        raise ValueError("Each photo must be 5 MB or smaller.")
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ("JPEG", "PNG"):
            raise ValueError("Photos must be JPG or PNG files.")
        if img.width * img.height > MAX_PIXELS:
            raise ValueError("This photo has too many pixels. Please use a smaller one.")
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            background = Image.new("RGB", img.size, "white")
            background.paste(img, mask=img.split()[-1])
            img = background
        else:
            img = img.convert("RGB")
    except ValueError:
        raise
    except Exception:
        raise ValueError("This file is not a valid JPG or PNG image.")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue()


def resize_url(url, width):
    """Ask Cloudinary for a smaller copy of an image (faster pages)."""
    if url.startswith(CLOUDINARY_PREFIX) and "/upload/" in url:
        return url.replace("/upload/", f"/upload/w_{width},c_limit,q_auto,f_auto/", 1)
    return url


def photo_list(cell):
    """Photo links stored in a sheet cell, keeping only our own Cloudinary links."""
    return [u.strip() for u in str(cell).split(",") if u.strip().startswith(CLOUDINARY_PREFIX)]


# ---------- Sheet access ----------
def _frame(worksheet, header):
    rows = worksheet.get_all_values()[1:]
    padded = [(r + [""] * len(header))[: len(header)] for r in rows]
    return pd.DataFrame(padded, columns=header)


class ListingStore:
    def __init__(self, listings_ws, ratings_ws, reports_ws):
        self.listings_ws = listings_ws
        self.ratings_ws = ratings_ws
        self.reports_ws = reports_ws

    # ----- listings -----
    def listings(self, statuses=("active",), include_expired=False):
        """Listings with the given statuses. Expired ones are left out unless asked for."""
        df = _frame(self.listings_ws, LISTING_HEADER)
        for col in ("bedrooms", "bathrooms", "size_sqm", "building_age", "asking_rent", "estimated_rent"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df = df[df["status"].isin(statuses) & df["listing_id"].ne("")].copy()
        df["days_left"] = [days_left(c, r) for c, r in zip(df["created_at"], df["renewed_at"])]
        if not include_expired:
            df = df[df["days_left"] > 0]
        return df.sort_values("created_at", ascending=False).reset_index(drop=True)

    def renew_listing(self, listing_id, owner_email):
        """Owner renews a listing: it stays visible for another EXPIRY_DAYS days."""
        self.update_listing(listing_id, owner_email, renewed_at=now_text())

    def count_active_for(self, owner_email):
        df = self.listings(("active", "under review"))
        return int((df["owner_email"].str.lower() == owner_email.strip().lower()).sum())

    def add_listing(self, d, photo_urls):
        listing_id = uuid.uuid4().hex[:8]
        row = [
            listing_id, now_text(), d["owner_email"].strip().lower(), d["owner_name"], d["phone"],
            d["neighborhood"], d["bedrooms"], d["bathrooms"], d["size_sqm"], d["building_age"],
            d["security"], "; ".join(d["amenities"]), round(d["asking_rent"]),
            round(d["estimated_rent"]), d["description"], ", ".join(photo_urls), "active",
            now_text(),
        ]
        self.listings_ws.append_row(row, value_input_option="RAW")
        return listing_id

    def _find_row(self, worksheet, matches):
        """1-based sheet row of the first data row where every (column index -> value) matches."""
        for number, row in enumerate(worksheet.get_all_values()[1:], start=2):
            row = row + [""] * 8
            if all(row[i].strip().lower() == v.strip().lower() for i, v in matches.items()):
                return number
        return None

    def _write_cell(self, worksheet, header, row_number, column, value):
        cell = f"{col_letter(header.index(column) + 1)}{row_number}"
        worksheet.update(range_name=cell, values=[[value]], value_input_option="RAW")

    def update_listing(self, listing_id, owner_email, **fields):
        """Change fields of a listing, only if it belongs to this owner."""
        row = self._find_row(self.listings_ws, {0: listing_id, 2: owner_email})
        if row is None:
            raise PermissionError("Listing not found for this owner.")
        for column, value in fields.items():
            if column not in EDITABLE_FIELDS:
                raise ValueError(f"{column} cannot be edited.")
            self._write_cell(self.listings_ws, LISTING_HEADER, row, column, value)

    def _set_status(self, listing_id, status):
        row = self._find_row(self.listings_ws, {0: listing_id})
        if row is not None:
            self._write_cell(self.listings_ws, LISTING_HEADER, row, "status", status)

    def admin_set_status(self, listing_id, status):
        """Used only by the admin page: set any listing to active, under review or removed."""
        if status not in LISTING_STATUSES:
            raise ValueError("Unknown status.")
        row = self._find_row(self.listings_ws, {0: listing_id})
        if row is None:
            raise KeyError("Listing not found.")
        self._write_cell(self.listings_ws, LISTING_HEADER, row, "status", status)

    def reports(self):
        df = _frame(self.reports_ws, REPORT_HEADER)
        return df[df["listing_id"].ne("")].reset_index(drop=True)

    # ----- ratings -----
    def ratings(self):
        df = _frame(self.ratings_ws, RATING_HEADER)
        df["stars"] = pd.to_numeric(df["stars"], errors="coerce")
        return df[df["listing_id"].ne("")]

    def rate(self, listing_id, tenant_email, tenant_name, stars, comment):
        stars = int(stars)
        if not 1 <= stars <= 5:
            raise ValueError("Stars must be between 1 and 5.")
        values = [listing_id, tenant_email.strip().lower(), tenant_name, stars, comment, now_text()]
        row = self._find_row(self.ratings_ws, {0: listing_id, 1: tenant_email})
        if row is None:
            self.ratings_ws.append_row(values, value_input_option="RAW")
        else:
            last = col_letter(len(RATING_HEADER))
            self.ratings_ws.update(range_name=f"A{row}:{last}{row}", values=[values],
                                   value_input_option="RAW")

    # ----- reports -----
    def report(self, listing_id, reporter_email, reason):
        """Record a report. Returns how many different people have reported this listing."""
        rows = [r for r in self.reports_ws.get_all_values()[1:] if r and r[1] == listing_id]
        people = {r[2].strip().lower() for r in rows if len(r) > 2}
        email = reporter_email.strip().lower()
        if email not in people:
            self.reports_ws.append_row([now_text(), listing_id, email, reason], value_input_option="RAW")
            people.add(email)
        if len(people) >= REPORTS_TO_HIDE:
            self._set_status(listing_id, "under review")
        return len(people)
