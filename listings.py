"""Screens for property listings: owners post and manage, tenants browse, rate and report.

Photos go to Cloudinary (keys in Streamlit Secrets). Listings, ratings and reports go to
three extra worksheets in the same Google Sheet as the accounts.
"""
import streamlit as st

from auth import safe_md
from listing_store import (
    EXPIRY_DAYS, EXPIRY_WARNING_DAYS, LISTING_HEADER, MAX_ACTIVE_PER_OWNER, MAX_PHOTOS, PHONE_PATTERN, RATING_HEADER,
    REPORT_HEADER, ListingStore, photo_list, prepare_image, resize_url, whatsapp_link,
)

REPORT_REASONS = ["Wrong or misleading information", "Fake or spam listing",
                  "Inappropriate photos", "Already rented", "Other"]
PAGE_SIZE = 6
VERDICT_TEXT = {"good": "Good deal", "fair": "Fair price", "high": "Overpriced"}


# ---------- Setup ----------
@st.cache_resource
def _store():
    import gspread

    client = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
    book = client.open_by_key(st.secrets["users_sheet"]["sheet_id"])
    sheets = []
    for name, header in (("listings", LISTING_HEADER), ("ratings", RATING_HEADER),
                         ("reports", REPORT_HEADER)):
        try:
            ws = book.worksheet(name)
        except gspread.WorksheetNotFound:
            ws = book.add_worksheet(name, rows=1000, cols=len(header))
        if ws.col_count < len(header):
            ws.add_cols(len(header) - ws.col_count)  # a column was added in a later version
        first_row = ws.row_values(1)
        if first_row != header and (not first_row or first_row == header[: len(first_row)]):
            ws.update(range_name=f"A1:{chr(64 + len(header))}1", values=[header])
        sheets.append(ws)
    return ListingStore(*sheets)


def get_store():
    try:
        return _store(), None
    except Exception as error:
        return None, type(error).__name__


@st.cache_data(ttl=30, show_spinner=False)
def load_listings(_store_obj):
    return _store_obj.listings(("active",))


@st.cache_data(ttl=30, show_spinner=False)
def load_ratings(_store_obj):
    return _store_obj.ratings()


@st.cache_data(ttl=30, show_spinner=False)
def load_my_listings(_store_obj, email):
    df = _store_obj.listings(("active", "under review"), include_expired=True)
    return df[df["owner_email"].str.lower() == email.lower()].reset_index(drop=True)


def refresh():
    load_listings.clear()
    load_ratings.clear()
    load_my_listings.clear()


def upload_photos(files):
    """Clean each photo and upload it to Cloudinary. Returns the list of image links."""
    import cloudinary
    import cloudinary.uploader

    cfg = st.secrets["cloudinary"]
    cloudinary.config(cloud_name=cfg["cloud_name"], api_key=cfg["api_key"],
                      api_secret=cfg["api_secret"], secure=True)
    cleaned = [prepare_image(f.getvalue()) for f in files]  # validate all before uploading any
    urls, public_ids = [], []
    try:
        for data in cleaned:
            out = cloudinary.uploader.upload(data, folder="smartrent/listings",
                                             resource_type="image", tags=["smartrent"])
            urls.append(out["secure_url"])
            public_ids.append(out["public_id"])
    except Exception:
        for pid in public_ids:  # do not leave half a listing's photos behind
            try:
                cloudinary.uploader.destroy(pid)
            except Exception:
                pass
        raise
    return urls


# ---------- Owner: post a listing right after an estimate ----------
def render_post_form(user, result, label_fn):
    st.divider()
    st.subheader("Post this property as a listing")
    store, error = get_store()
    if store is None:
        st.info(f"Listings are not available right now ({error}).")
        return
    if "cloudinary" not in st.secrets:
        st.info("Photo storage is not set up yet, so listings cannot be posted.")
        return
    if store.count_active_for(user["email"]) >= MAX_ACTIVE_PER_OWNER:
        st.warning(f"You already have {MAX_ACTIVE_PER_OWNER} active listings. "
                   "Remove one in the Listings tab to post another.")
        return
    st.caption("The details come from your estimate. Tenants will see them, the photos and "
               "your phone number (signed-in users only). Listings are shown as unverified.")
    with st.form("post_listing", clear_on_submit=True):
        asking = st.number_input("Rent you are asking (KSh per month)", min_value=1000,
                                 value=max(1000, int(round(result["predicted"], -3))), step=1000)
        phone = st.text_input("Contact phone", placeholder="0712 345 678", max_chars=20)
        description = st.text_area("Description", max_chars=600,
                                   placeholder="Floor, parking, water, nearby shops, move-in date...")
        files = st.file_uploader(f"Photos (up to {MAX_PHOTOS}, JPG or PNG, 5 MB each)",
                                 type=["jpg", "jpeg", "png"], accept_multiple_files=True)
        agree = st.checkbox("I am allowed to list this property, and the photos show no people "
                            "or vehicle number plates.")
        go = st.form_submit_button("Post listing", type="primary")
    if not go:
        return
    problems = []
    if not PHONE_PATTERN.match(phone.strip()):
        problems.append("Enter a valid phone number.")
    if not description.strip():
        problems.append("Add a short description.")
    if not files:
        problems.append("Add at least one photo.")
    if len(files) > MAX_PHOTOS:
        problems.append(f"Use at most {MAX_PHOTOS} photos.")
    if not agree:
        problems.append("Please tick the confirmation box.")
    if problems:
        for p in problems:
            st.error(p)
        return
    try:
        with st.spinner("Uploading photos..."):
            urls = upload_photos(files)
            store.add_listing({
                "owner_email": user["email"], "owner_name": user["name"], "phone": phone.strip(),
                "neighborhood": label_fn(result["neighborhood"]), "bedrooms": result["bedrooms"],
                "bathrooms": result["bathrooms"], "size_sqm": result["size"],
                "building_age": result["age"], "security": result["security"],
                "amenities": result["amenities"], "asking_rent": asking,
                "estimated_rent": result["predicted"], "description": description.strip(),
            }, urls)
        refresh()
        st.success("Your listing is live. Find it in the Listings tab.")
    except ValueError as error:
        st.error(str(error))
    except Exception as error:
        st.error(f"The listing could not be posted ({type(error).__name__}). Please try again.")


# ---------- Everyone: browse ----------
def _stars(value):
    full = int(round(value))
    return "\u2605" * full + "\u2606" * (5 - full)


def render_listings_tab(user, judge_price):
    store, error = get_store()
    if store is None:
        st.info(f"Listings are not available right now ({error}).")
        return
    is_owner = user.get("role") == "Property owner"
    try:
        df, ratings = load_listings(store), load_ratings(store)
    except Exception as error:
        st.warning(f"Listings could not be loaded ({type(error).__name__}).")
        return

    if is_owner:
        mine = load_my_listings(store, user["email"])
        soon = mine[(mine["status"] == "active") & (mine["days_left"] <= EXPIRY_WARNING_DAYS)]
        if len(soon):
            st.warning(f"{len(soon)} of your listings expire within {EXPIRY_WARNING_DAYS} days "
                       "or have expired. Open 'Manage your listings' to renew them.")
        _render_manage(store, user)

    st.write("Properties posted by owners. Listings are **unverified**: visit before you pay anything.")
    if df.empty:
        st.info("No listings yet.")
        return

    avg = ratings.groupby("listing_id")["stars"].agg(["mean", "count"])
    f1, f2, f3 = st.columns(3)
    area = f1.selectbox("Area", ["All"] + sorted(df["neighborhood"].unique()))
    beds = f2.selectbox("Bedrooms", ["Any"] + sorted(int(b) for b in df["bedrooms"].dropna().unique()))
    order = f3.selectbox("Sort by", ["Newest", "Lowest rent", "Highest rent", "Best rated"])
    if area != "All":
        df = df[df["neighborhood"] == area]
    if beds != "Any":
        df = df[df["bedrooms"] == beds]
    df = df.assign(_avg=df["listing_id"].map(avg["mean"]).fillna(0))
    if order == "Lowest rent":
        df = df.sort_values("asking_rent")
    elif order == "Highest rent":
        df = df.sort_values("asking_rent", ascending=False)
    elif order == "Best rated":
        df = df.sort_values("_avg", ascending=False)

    shown = st.session_state.get("listings_shown", PAGE_SIZE)
    for _, row in df.head(shown).iterrows():
        _render_card(store, user, row, ratings, avg, judge_price)
    if len(df) > shown and st.button("Show more"):
        st.session_state["listings_shown"] = shown + PAGE_SIZE
        st.rerun()


def _render_card(store, user, row, ratings, avg, judge_price):
    lid = row["listing_id"]
    photos = photo_list(row["photo_urls"])
    with st.container(border=True):
        c1, c2 = st.columns([1, 2])
        if photos:
            c1.image(resize_url(photos[0], 500))
        verdict, _, _ = judge_price(row["asking_rent"], row["estimated_rent"])
        beds = int(row["bedrooms"])
        c2.markdown(f"**{'Studio' if beds == 0 else f'{beds} bedroom'} in {safe_md(row['neighborhood'])}**")
        c2.markdown(f"### KSh {row['asking_rent']:,.0f} / month")
        c2.caption(f"{VERDICT_TEXT[verdict]} compared with the model estimate of "
                   f"KSh {row['estimated_rent']:,.0f}  |  Unverified  |  "
                   f"Posted or renewed {max(EXPIRY_DAYS - int(row['days_left']), 0)} days ago")
        if lid in avg.index:
            c2.write(f"{_stars(avg.loc[lid, 'mean'])} {avg.loc[lid, 'mean']:.1f} "
                     f"({int(avg.loc[lid, 'count'])} ratings)")
        else:
            c2.caption("No ratings yet")
        with st.expander("Details, photos and reviews"):
            if photos:
                for col, url in zip(st.columns(len(photos)), photos):
                    col.image(resize_url(url, 800))
            st.write(f"{int(row['bathrooms'])} bathrooms, {int(row['size_sqm'])} sq m, "
                     f"building age {int(row['building_age'])} years, security: {row['security']}")
            if row["amenities"]:
                st.write(f"Amenities: {row['amenities']}")
            st.text(row["description"])
            st.write(f"Posted by {safe_md(row['owner_name'])}. Phone: {row['phone']}")
            mine = row["owner_email"].lower() == user["email"].lower()
            for _, r in ratings[ratings["listing_id"] == lid].iterrows():
                st.markdown(f"{_stars(r['stars'])} **{safe_md(r['tenant_name'])}**")
                if r["comment"]:
                    st.text(r["comment"])
            if mine:
                st.caption("This is your listing.")
            else:
                link = whatsapp_link(
                    row["phone"],
                    f"Hello, I saw your listing on SmartRent Nairobi: "
                    f"{'studio' if beds == 0 else f'{beds} bedroom'} in {row['neighborhood']}, "
                    f"KSh {row['asking_rent']:,.0f} per month. Is it still available?",
                )
                if link:
                    st.link_button("Chat on WhatsApp", link)
                else:
                    st.caption("Call the number above to reach the owner.")
                _rating_form(store, user, lid)
                _report_form(store, user, lid)


def _rating_form(store, user, lid):
    with st.form(f"rate_{lid}"):
        stars = st.radio("Your rating", [5, 4, 3, 2, 1], horizontal=True,
                         format_func=lambda n: "\u2605" * n, key=f"stars_{lid}")
        comment = st.text_input("Comment (optional)", max_chars=300, key=f"cmt_{lid}")
        if st.form_submit_button("Submit rating"):
            try:
                store.rate(lid, user["email"], user["name"], stars, comment.strip())
                refresh()
                st.success("Thanks for rating.")
            except Exception as error:
                st.error(f"Could not save your rating ({type(error).__name__}).")


def _report_form(store, user, lid):
    with st.popover("Report this listing"):
        reason = st.selectbox("Reason", REPORT_REASONS, key=f"rr_{lid}")
        if st.button("Send report", key=f"rb_{lid}"):
            try:
                store.report(lid, user["email"], reason)
                refresh()
                st.success("Report received.")
            except Exception as error:
                st.error(f"Could not send the report ({type(error).__name__}).")


# ---------- Owner: manage own listings ----------
def _render_manage(store, user):
    mine = load_my_listings(store, user["email"])
    with st.expander(f"Manage your listings ({len(mine)})"):
        if mine.empty:
            st.caption("You have no listings. Get an estimate, then post it from the Estimate tab.")
        for _, row in mine.iterrows():
            lid = row["listing_id"]
            left = int(row["days_left"])
            if row["status"] != "active":
                note = row["status"]
            elif left <= 0:
                note = "expired, hidden from tenants"
            else:
                note = f"active, expires in {left} days"
            st.markdown(f"**{safe_md(row['neighborhood'])}**, {int(row['bedrooms'])} bed ({note})")
            if row["status"] == "active" and left <= EXPIRY_WARNING_DAYS * 2:
                if st.button(f"Renew for {EXPIRY_DAYS} days", key=f"renew_{lid}"):
                    try:
                        store.renew_listing(lid, user["email"])
                        refresh()
                        st.rerun()
                    except Exception as error:
                        st.error(f"Could not renew ({type(error).__name__}).")
            with st.form(f"edit_{lid}"):
                rent = st.number_input("Asking rent (KSh)", min_value=1000,
                                       value=int(row["asking_rent"]), step=1000)
                phone = st.text_input("Phone", value=row["phone"], max_chars=20)
                desc = st.text_area("Description", value=row["description"], max_chars=600)
                save, remove = st.columns(2)
                do_save = save.form_submit_button("Save changes")
                do_remove = remove.form_submit_button("Remove listing")
            try:
                if do_save:
                    if not PHONE_PATTERN.match(phone.strip()) or not desc.strip():
                        st.error("Enter a valid phone number and a description.")
                    else:
                        store.update_listing(lid, user["email"], asking_rent=rent,
                                             phone=phone.strip(), description=desc.strip())
                        refresh()
                        st.success("Saved.")
                if do_remove:
                    store.update_listing(lid, user["email"], status="removed")
                    refresh()
                    st.rerun()
            except Exception as error:
                st.error(f"Could not update ({type(error).__name__}).")
