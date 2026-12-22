import json
from datetime import date

import altair as alt
import joblib
import pandas as pd
import streamlit as st

from about import render_about
from admin import is_admin, render_admin
from auth import current_user, render_change_password, render_login, safe_md, sign_out
from feedback import render_feedback_tab
from landing import hero_html, render_how_it_works, render_landing_info
from listings import render_listings_tab, render_post_form
from market import render_market_report
from privacy import render_privacy
from pdf_report import build_pdf

st.set_page_config(
    page_title="SmartRent Nairobi", page_icon="\U0001F3E0", layout="wide",
    initial_sidebar_state="expanded",
)

# Style: spacing, left menu, and hiding Streamlit's own toolbar and footer
st.markdown(
    """
    <style>
    /* hide Streamlit's top-right toolbar, menu, deploy button and footer */
    /* (the toolbar itself stays, because the menu-reopen arrow lives inside it) */
    [data-testid="stToolbarActions"], [data-testid="stMainMenu"], [data-testid="stDecoration"],
    [data-testid="stStatusWidget"], [data-testid="stAppDeployButton"], .stAppDeployButton,
    #MainMenu, footer, [class*="viewerBadge"] {display: none !important;}
    header[data-testid="stHeader"] {background: transparent;}
    /* always show the arrow that reopens the left menu */
    [data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] {
        display: flex !important; visibility: visible !important; opacity: 1 !important;}
    [data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] button {
        background: rgba(76,154,255,0.25); border-radius: 10px; color: #ffffff;}

    /* theme backup: same dark navy look even if config.toml is not picked up */
    :root {color-scheme: dark;}
    .stApp {background: #0e1a2b; color: #e6edf7;}
    section[data-testid="stSidebar"] {background: #14253b;}
    .stApp p, .stApp label, .stApp li, .stApp h1, .stApp h2, .stApp h3, .stApp h4,
    .stApp [data-testid="stMarkdownContainer"] {color: #e6edf7;}
    .stApp [data-baseweb="input"], .stApp [data-baseweb="input"] input,
    .stApp [data-baseweb="select"] > div, .stApp [data-baseweb="textarea"],
    .stApp textarea {background: #1b2f4b; color: #e6edf7;}
    .stApp [data-testid="stNumberInput"] button {background: #1b2f4b; color: #e6edf7;}

    /* more breathing room */
    .block-container {padding: 2.6rem 2.4rem 4rem 2.4rem; max-width: 1120px;}
    [data-testid="stVerticalBlock"] {gap: 1.15rem;}
    h2, h3, h4 {letter-spacing: -0.01em; margin-top: 0.6rem;}
    div[data-testid="stVerticalBlockBorderWrapper"] {border-radius: 16px; padding: 0.4rem;}
    div[data-testid="stMetric"] {background: rgba(128,128,128,0.10); padding: 14px 18px;
        border-radius: 14px;}
    div[data-testid="stForm"] {border-radius: 16px; padding: 1.4rem;}
    div[data-testid="stExpander"] {border-radius: 14px;}
    .stButton > button, .stDownloadButton > button {border-radius: 10px; font-weight: 600;
        padding: 0.55rem 1.2rem;}
    /* sign-in tabs */
    button[data-baseweb="tab"] {padding: 10px 18px; font-weight: 600;}
    div[data-testid="stTabs"] [role="tablist"] {gap: 10px;}

    /* left menu */
    section[data-testid="stSidebar"] {border-right: 1px solid rgba(128,128,128,0.2);}
    section[data-testid="stSidebar"] > div {padding: 1.4rem 0.9rem;}
    section[data-testid="stSidebar"] div[role="radiogroup"] {gap: 6px;}
    section[data-testid="stSidebar"] div[role="radiogroup"] label {
        padding: 11px 14px; border-radius: 12px; width: 100%; cursor: pointer;
        border-left: 4px solid transparent;}
    section[data-testid="stSidebar"] div[role="radiogroup"] label > div:first-child {display: none;}
    section[data-testid="stSidebar"] div[role="radiogroup"] label p {font-weight: 600; font-size: 1rem;}
    section[data-testid="stSidebar"] div[role="radiogroup"] label:hover {background: rgba(128,128,128,0.15);}
    section[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) {
        background: rgba(76,154,255,0.20); border-left: 4px solid #4c9aff;}
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------- Load the saved model and lookups (runs once) ----------
@st.cache_resource
def load_artifacts():
    model = joblib.load("smartrent_gb_model.joblib")
    columns = joblib.load("model_columns.joblib")
    distance_lookup = joblib.load("neighborhood_distance.joblib")
    lr_model = joblib.load("smartrent_lr_model.joblib")
    return model, columns, distance_lookup, lr_model


model, model_columns, distance_lookup, lr_model = load_artifacts()


@st.cache_data
def load_importance():
    return pd.read_csv("feature_importance.csv")


@st.cache_data
def load_neighborhood_stats():
    return pd.read_csv("neighborhood_stats.csv")


@st.cache_data
def load_error_profile():
    # Cross-validated error of the final model: {"mae": ..., "median_ape": ..., "p75_ape": ...}
    with open("model_error_blend.json") as f:
        return json.load(f)


@st.cache_data
def load_market_rows():
    return pd.read_csv("market_data.csv")


def market_snapshot(neighborhood, bedrooms):
    """Figures for the PDF: this area, same-bedroom apartments, and the whole market."""
    out = {}
    stats = load_neighborhood_stats()
    match = stats[stats["Neighborhood"] == neighborhood]
    if len(match):
        out["area"] = {"rent": float(match["Median_Rent"].iloc[0]),
                       "listings": int(match["Listings"].iloc[0])}
    market = load_market_rows()
    out["market"] = {"rent": float(market["Price_Ksh"].median()), "listings": int(len(market))}
    same = market[market["Bedrooms"] == bedrooms]
    if len(same) >= 20:
        label = "studios" if bedrooms == 0 else f"{bedrooms} bedroom" + ("" if bedrooms == 1 else "s")
        out["same_bedrooms"] = {"label": label, "rent": float(same["Price_Ksh"].median()),
                                "listings": int(len(same))}
    return out


# ---------- Options shown to the user ----------
AMENITIES = [
    "Gym",
    "Swimming pool",
    "Lift / elevator",
    "Backup generator",
    "Children's playground",
    "Dedicated parking",
]

# Label shown to the user -> category name the model was trained on
SECURITY_OPTIONS = {
    "Not specified": "Unknown",
    "Guard only": "Guard",
    "Gated + Guard": "Gated+Guard",
    "Gated + Guard + CCTV": "Gated+Guard+CCTV",
}

OTHER_LABEL = "Other (area not listed)"

error_profile = load_error_profile()
TYPICAL_ERROR = round(error_profile["mae"], -2)   # typical miss, in KSh
FAIR_BAND = error_profile["median_ape"]           # half of estimates are within this % of the real rent
CLEAR_BAND = error_profile["p75_ape"]             # three quarters are within this %
AGREE_GAP = error_profile["gap_p75"]              # the two models usually differ by less than this
WIDE_GAP = error_profile["gap_p90"]               # nine in ten listings differ by less than this

# The combined estimate: mostly Gradient Boosting, with Linear Regression as a second opinion
WEIGHT_GB = 0.8
WEIGHT_LR = 0.2


def judge_price(asking, predicted):
    """Return (verdict, strength, difference) comparing an asking rent with the estimate.

    verdict: "good", "fair" or "high"; strength: "clearly" beyond the wider band, else "".
    """
    difference = (asking - predicted) / predicted
    if abs(difference) <= FAIR_BAND:
        return "fair", "", difference
    strength = "clearly" if abs(difference) > CLEAR_BAND else ""
    return ("good" if difference < 0 else "high"), strength, difference

named_areas = sorted(n for n in distance_lookup if n != "Other")
neighborhood_options = named_areas + (["Other"] if "Other" in distance_lookup else [])


def neighborhood_label(name):
    return OTHER_LABEL if name == "Other" else name


# ---------- Turn the user's answers into the 31 columns the model expects ----------
def build_input(sq_mtrs, bedrooms, bathrooms, age, amenity_count,
                distance, neighborhood, security):
    row = pd.DataFrame(0.0, index=[0], columns=model_columns)

    numeric_values = {
        "sq_mtrs": sq_mtrs,
        "Bedrooms": bedrooms,
        "Bathrooms": bathrooms,
        "Building_Age_Years": age,
        "Amenity_Count": amenity_count,
        "Distance_to_CBD_km": distance,
    }
    for column, value in numeric_values.items():
        row.at[0, column] = float(value)

    # One-hot columns. The two baseline categories (Brookside and Gated+Guard)
    # have no column of their own, so for them every column stays 0.
    for column in (f"Neighborhood_final_{neighborhood}", f"Security_Level_{security}"):
        if column in row.columns:
            row.at[0, column] = 1.0

    return row


# ---------- Sign-in gate: nothing below shows until the user has signed in ----------
user = current_user()
if not user:
    # no menu before sign-in
    st.markdown(
        "<style>section[data-testid='stSidebar'],[data-testid='stSidebarCollapsedControl'],"
        "[data-testid='stExpandSidebarButton']{display:none !important;}</style>",
        unsafe_allow_html=True,
    )
    st.markdown(hero_html(), unsafe_allow_html=True)
    st.write("")
    form_col, info_col = st.columns([1, 1], gap="large")
    with form_col:
        render_login()
        with st.expander("Privacy and terms"):
            render_privacy()
    with info_col:
        render_landing_info(len(load_market_rows()), len(named_areas))
    st.write("")
    render_how_it_works()
    st.stop()

user.setdefault("role", "Tenant")

# After an admin reset the user must choose their own password before using the app
if user.get("must_change"):
    st.markdown(
        "<style>section[data-testid='stSidebar'],[data-testid='stSidebarCollapsedControl'],"
        "[data-testid='stExpandSidebarButton']{display:none !important;}</style>",
        unsafe_allow_html=True,
    )
    st.markdown(hero_html(), unsafe_allow_html=True)
    st.write("")
    st.markdown("## Choose a new password")
    st.write("You signed in with a temporary password. Choose your own to continue.")
    render_change_password(user, forced=True)
    if st.button("Sign out"):
        sign_out()
        st.rerun()
    st.stop()

# ---------- Left menu ----------
HOME, LISTINGS, MARKET, ABOUT, FEEDBACK, PRIVACY = (
    "\U0001F3E0  Home", "\U0001F3D8\uFE0F  Listings", "\U0001F4CA  Market report",
    "\u2139\uFE0F  About", "\U0001F4AC  Feedback", "\U0001F512  Privacy and terms",
)
with st.sidebar:
    st.markdown("### SmartRent Nairobi")
    st.caption("Nairobi rental intelligence")
    st.write("")
    ADMIN = "\U0001F6E0\uFE0F  Admin"
    menu = [HOME, LISTINGS, MARKET, ABOUT, FEEDBACK, PRIVACY] + ([ADMIN] if is_admin(user) else [])
    page = st.radio("Menu", menu, key="page",
                    label_visibility="collapsed")
    st.write("")
    st.divider()
    with st.expander("Change password"):
        render_change_password(user)
    st.markdown(f"**{safe_md(user['name'])}**")
    st.caption(f"Signed in as {user['role']}")
    if st.button("Sign out", use_container_width=True):
        sign_out()
        st.rerun()

if page == FEEDBACK:
    st.markdown("## Feedback")
    render_feedback_tab(user)

if page == ADMIN:
    render_admin(user)

if page == PRIVACY:
    st.markdown("## Privacy and terms")
    render_privacy()

if page == LISTINGS:
    st.markdown("## Listings")
    render_listings_tab(user, judge_price)

if page == MARKET:
    render_market_report()

if page == ABOUT:
    render_about()

if page == HOME:
    st.markdown(hero_html(), unsafe_allow_html=True)
    st.write("")
    st.markdown(f"## Welcome, {safe_md(user['name'])} \U0001F44B")
    st.write("Estimate the monthly rent of an apartment in Nairobi and its surroundings.")

    left, right = st.columns(2)

    with left:
        neighborhood = st.selectbox(
            "Neighborhood", neighborhood_options, format_func=neighborhood_label
        )
        bedrooms = st.number_input("Bedrooms (0 = studio)", min_value=0, max_value=6, value=2, step=1)
        bathrooms = st.number_input("Bathrooms", min_value=1, max_value=6, value=2, step=1)
        sq_mtrs = st.number_input("Size (sq m)", min_value=15, max_value=418, value=120, step=5)

    with right:
        security_label = st.selectbox("Security", list(SECURITY_OPTIONS.keys()), index=2)
        age = st.number_input("Building age (years)", min_value=0, max_value=33, value=5, step=1)
        amenities = st.multiselect(
            "Amenities",
            AMENITIES,
            help="Tick everything the building offers. The estimate uses how many you select.",
        )
        asking_rent = st.number_input(
            "Asking rent in KSh (optional)", min_value=0, value=0, step=1000
        )

    distance = float(distance_lookup[neighborhood])
    st.caption(
        f"Distance to the city centre is estimated at {distance:.1f} km, "
        "which is typical for this area."
    )

    if st.button("Estimate rent", type="primary"):
        row = build_input(
            sq_mtrs, bedrooms, bathrooms, age, len(amenities),
            distance, neighborhood, SECURITY_OPTIONS[security_label],
        )
        gb_pred = float(model.predict(row)[0])
        lr_pred = max(float(lr_model.predict(row)[0]), 0.0)
        predicted = WEIGHT_GB * gb_pred + WEIGHT_LR * lr_pred
        # Keep the result so the page (and the PDF button) survive the rerun a download triggers
        st.session_state["result"] = {
            "predicted": predicted,
            "gb_pred": gb_pred,
            "lr_pred": lr_pred,
            "asking": float(asking_rent),
            "neighborhood": neighborhood,
            "security": security_label,
            "bedrooms": int(bedrooms),
            "bathrooms": int(bathrooms),
            "size": int(sq_mtrs),
            "age": int(age),
            "amenities": list(amenities),
            "distance": distance,
        }

    result = st.session_state.get("result")
    if result and "gb_pred" not in result:
        result = None  # an older result from before the update
    if result:
        predicted = result["predicted"]
        asking_rent = result["asking"]
        low = predicted * (1 - FAIR_BAND)
        high = predicted * (1 + FAIR_BAND)

        st.subheader(f"Estimated rent: KSh {predicted:,.0f} per month")
        st.write(f"Likely range: KSh {low:,.0f} to KSh {high:,.0f}")
        st.caption(
            f"In testing, estimates were typically off by about KSh {TYPICAL_ERROR:,}. "
            "The range is where about half of real rents fell in testing."
        )

        # Second opinion: the two models side by side, and whether they agree
        gb_pred, lr_pred = result["gb_pred"], result["lr_pred"]
        gap = abs(gb_pred - lr_pred) / predicted
        col_gb, col_lr = st.columns(2)
        col_gb.metric("Gradient Boosting", f"KSh {gb_pred:,.0f}")
        col_lr.metric("Linear Regression", f"KSh {lr_pred:,.0f}")
        if gap <= AGREE_GAP:
            agreement = f"The two models agree: they differ by {gap:.0%}."
            st.caption(agreement)
        elif gap <= WIDE_GAP:
            agreement = f"The two models differ by {gap:.0%}, a little more than usual."
            st.caption(agreement)
        else:
            agreement = (f"The two models differ by {gap:.0%}, more than for 9 in 10 listings. "
                         "Treat this estimate with extra caution.")
            st.warning(agreement)

        verdict = None
        if asking_rent > 0 and predicted > 0:
            verdict, strength, difference = judge_price(asking_rent, predicted)
            size = f"{abs(difference):.0%}"

            if verdict == "fair":
                verdict_title = "Fair price"
                verdict_text = f"The asking rent is within the likely range ({difference:+.0%} from the estimate)."
                st.info(f"{verdict_title}. {verdict_text}")
            elif verdict == "good":
                verdict_title = "Clearly a good deal" if strength else "Good deal"
                verdict_text = (
                    f"The asking rent is {size} below the estimate. "
                    "Check why it is lower: the model cannot see the condition of the building "
                    "or features outside the form."
                )
                st.success(f"{verdict_title}. {verdict_text}")
            else:
                verdict_title = "Clearly overpriced" if strength else "Overpriced"
                verdict_text = (
                    f"The asking rent is {size} above the estimate. "
                    "It may be worth negotiating, or asking what extra the landlord is offering."
                )
                st.warning(f"{verdict_title}. {verdict_text}")

            # Where the asking rent sits compared with the estimate and its likely range
            axis_min = min(low, asking_rent) * 0.85
            axis_max = max(high, asking_rent) * 1.15
            scale = alt.Scale(domain=[axis_min, axis_max])
            x_axis = alt.Axis(format=",.0f", title="Monthly rent (KSh)")

            band = (
                alt.Chart(pd.DataFrame({"low": [low], "high": [high]}))
                .mark_rect(opacity=0.3, color="steelblue")
                .encode(x=alt.X("low:Q", scale=scale, axis=x_axis), x2="high:Q")
            )
            estimate_line = (
                alt.Chart(pd.DataFrame({"rent": [predicted]}))
                .mark_rule(color="steelblue", strokeWidth=3)
                .encode(x=alt.X("rent:Q", scale=scale))
            )
            asking_line = (
                alt.Chart(pd.DataFrame({"rent": [float(asking_rent)]}))
                .mark_rule(color="crimson", strokeWidth=3)
                .encode(x=alt.X("rent:Q", scale=scale))
            )
            st.altair_chart((band + estimate_line + asking_line).properties(height=90))
            st.caption("Blue line: estimate. Shaded band: likely range. Red line: the asking rent.")

        st.caption(
            "This result is for the details you had when you pressed Estimate rent. "
            "Change them and press the button again to update it."
        )

        # ---------- PDF summary ----------
        try:
            report = {
                "date": date.today().strftime("%d %B %Y"),
                "prepared_for": user["name"],
                "predicted": predicted, "low": low, "high": high,
                "typical_error": TYPICAL_ERROR,
                "gb_pred": gb_pred, "lr_pred": lr_pred, "agreement": agreement,
                "asking": asking_rent if verdict else 0,
                "verdict": verdict,
                "neighborhood": neighborhood_label(result["neighborhood"]),
                "security": result["security"],
                "bedrooms": result["bedrooms"], "bathrooms": result["bathrooms"],
                "size": result["size"], "age": result["age"],
                "amenities": result["amenities"], "distance": result["distance"],
                **market_snapshot(result["neighborhood"], result["bedrooms"]),
            }
            if verdict:
                report["verdict_title"] = verdict_title
                report["verdict_text"] = verdict_text
            st.download_button(
                "Download PDF summary",
                data=build_pdf(report),
                file_name="smartrent_estimate.pdf",
                mime="application/pdf",
            )
        except Exception as error:
            st.warning(f"The PDF summary could not be created ({type(error).__name__}).")

        if user["role"] == "Property owner":
            render_post_form(user, result, neighborhood_label)

    # ---------- Compare neighborhoods ----------
    LOW_DATA_THRESHOLD = 20  # areas with fewer listings than this get a caution note

    with st.expander("Compare neighborhoods"):
        stats = load_neighborhood_stats()
        available = [n for n in neighborhood_options if n in set(stats["Neighborhood"])]

        chosen = st.multiselect(
            "Pick two or three neighborhoods to compare",
            available,
            default=[neighborhood] if neighborhood in available else [],
            max_selections=3,
            format_func=neighborhood_label,
        )

        if len(chosen) < 2:
            st.info("Pick at least two neighborhoods to see the comparison.")
        else:
            picked = stats[stats["Neighborhood"].isin(chosen)].copy()
            picked["Area"] = picked["Neighborhood"].map(neighborhood_label)

            rent_chart = (
                alt.Chart(picked)
                .mark_bar()
                .encode(
                    x=alt.X("Median_Rent:Q", title="Typical monthly rent (KSh)", axis=alt.Axis(format=",.0f")),
                    y=alt.Y("Area:N", sort="-x", title=None),
                    tooltip=[
                        alt.Tooltip("Area:N"),
                        alt.Tooltip("Median_Rent:Q", title="Typical rent (KSh)", format=",.0f"),
                        alt.Tooltip("Listings:Q", title="Listings"),
                    ],
                )
            )
            st.altair_chart(rent_chart)

            table = pd.DataFrame({
                "Neighborhood": picked["Area"],
                "Typical rent (KSh)": picked["Median_Rent"].map(lambda v: f"{v:,.0f}"),
                "Typical bedrooms": picked["Median_Bedrooms"].map(lambda v: f"{v:g}"),
                "Distance to centre (km)": picked["Median_Distance_km"].map(lambda v: f"{v:.1f}"),
                "Listings": picked["Listings"],
            }).sort_values("Listings", ascending=False)
            st.dataframe(table, hide_index=True)

            thin = picked.loc[picked["Listings"] < LOW_DATA_THRESHOLD, "Area"].tolist()
            if thin:
                st.warning(
                    "Fewer than " + str(LOW_DATA_THRESHOLD) + " listings for: " + ", ".join(thin)
                    + ". Treat their figures with extra caution."
                )

            st.caption(
                "Typical means the median across all apartment sizes in that area, so areas with larger "
                "apartments look more expensive. The \"Other\" group mixes many smaller areas."
            )

    # ---------- What drives the estimate ----------
    with st.expander("What drives the estimate?"):
        importance = load_importance()
        chart = (
            alt.Chart(importance)
            .mark_bar()
            .encode(
                x=alt.X("Importance:Q", title="Share of the model's decision", axis=alt.Axis(format="%")),
                y=alt.Y("Feature:N", sort="-x", title=None),
                tooltip=["Feature", alt.Tooltip("Importance:Q", format=".1%")],
            )
        )
        st.altair_chart(chart)
        st.caption(
            "This shows how much the Gradient Boosting model, which carries 80% of the combined estimate, "
            "relied on each factor when it learned from 1,790 listings. "
            "It does not show whether a factor raises or lowers the rent. "
            "Amenities, distance to the city centre and security level matter most."
        )



if page == HOME:
    st.divider()
    st.caption(
        "This estimate combines two machine learning models (80% Gradient Boosting, 20% Linear Regression) "
        "trained on 1,790 Nairobi listings. "
        "The model was trained on a count of amenities per listing, so each amenity you tick "
        "counts equally. Real rents vary."
    )
