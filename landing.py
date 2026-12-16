"""Banner, sign-in page extras and house artwork for SmartRent Nairobi."""
import glob
import os

import streamlit as st

HERE = os.path.dirname(os.path.abspath(__file__))


def _skyline():
    """Original line-art of apartment blocks and a house, drawn as inline SVG."""
    parts = []
    blocks = [(10, 60, 60, 80), (80, 30, 55, 110), (145, 75, 50, 65), (205, 45, 60, 95)]
    for x, y, w, h in blocks:
        parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="3"/>')
        for wy in range(y + 12, y + h - 14, 22):
            for wx in range(x + 9, x + w - 12, 18):
                parts.append(f'<rect x="{wx}" y="{wy}" width="8" height="10" rx="1" class="w"/>')
    parts.append('<polygon points="275,80 310,45 345,80"/>')
    parts.append('<rect x="283" y="80" width="54" height="60" rx="2"/>')
    parts.append('<rect x="303" y="106" width="14" height="34" rx="1" class="w"/>')
    parts.append('<rect x="289" y="90" width="10" height="10" rx="1" class="w"/>')
    parts.append('<rect x="321" y="90" width="10" height="10" rx="1" class="w"/>')
    return (
        '<svg viewBox="0 0 360 140" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" '
        'style="position:absolute;right:18px;bottom:0;height:78%;max-height:170px;opacity:.28">'
        '<style>rect,polygon{fill:#fff}.w{fill:#1b64be}</style>' + "".join(parts) + "</svg>"
    )


def hero_html(tagline="Know what a fair rent looks like before you sign."):
    return (
        '<div style="position:relative;overflow:hidden;background:linear-gradient(120deg,'
        '#0e3d7e 0%,#257de0 55%,#00b894 100%);padding:34px 30px;border-radius:18px;">'
        + _skyline() +
        '<div style="position:relative;font-size:12px;letter-spacing:2px;text-transform:uppercase;'
        'color:rgba(255,255,255,0.85);">Nairobi rental intelligence</div>'
        '<div role="heading" aria-level="1" style="position:relative;margin:8px 0 6px 0;color:#fff;'
        'font-size:2.3rem;font-weight:700;">SmartRent Nairobi</div>'
        f'<div style="position:relative;color:rgba(255,255,255,0.92);font-size:1.1rem;">{tagline}</div>'
        '</div>'
    )


CARD = ('<div style="background:rgba(128,128,128,0.10);border:1px solid rgba(128,128,128,0.22);'
        'border-radius:14px;padding:16px 18px;height:100%;">{}</div>')


def _photo_strip():
    """Show up to three of your own photos named home1.jpg, home2.jpg, ... if they exist."""
    paths = []
    for pattern in ("home*.jpg", "home*.jpeg", "home*.png", "home*.webp"):
        paths += sorted(glob.glob(os.path.join(HERE, pattern)))
    paths = paths[:3]
    if paths:
        for col, path in zip(st.columns(len(paths)), paths):
            col.image(path, use_container_width=True)


def render_landing_info(n_listings, n_areas):
    """The right-hand side of the sign-in page: what the app does, in plain words."""
    st.markdown("#### Why SmartRent Nairobi?")
    items = [
        ("Instant rent estimate", "Describe an apartment and get a likely monthly rent."),
        ("Fair price check", "See if an asking rent is a good deal, fair, or too high."),
        ("Two models, one answer", "Two machine learning models are combined and compared."),
        ("Real listings", "Browse homes posted by owners, with photos and tenant ratings."),
    ]
    for title, text in items:
        st.markdown(CARD.format(f"<b>{title}</b><br><span style='opacity:.8'>{text}</span>"),
                    unsafe_allow_html=True)
    a, b, c = st.columns(3)
    for col, big, small in ((a, f"{n_listings:,}", "listings studied"),
                            (b, str(n_areas), "areas covered"),
                            (c, "2", "models combined")):
        col.markdown(CARD.format(f"<div style='font-size:1.5rem;font-weight:700'>{big}</div>"
                                 f"<div style='opacity:.8;font-size:.85rem'>{small}</div>"),
                     unsafe_allow_html=True)


def render_how_it_works():
    st.markdown("#### How it works")
    cols = st.columns(3)
    steps = [("1. Create an account", "Choose Tenant or Property owner."),
             ("2. Describe the home", "Area, size, bedrooms, security and amenities."),
             ("3. Get your answer", "A rent estimate, a price check and a PDF summary.")]
    for col, (title, text) in zip(cols, steps):
        col.markdown(CARD.format(f"<b>{title}</b><br><span style='opacity:.8'>{text}</span>"),
                     unsafe_allow_html=True)
    _photo_strip()
    st.caption("SmartRent Nairobi is a student project. Estimates are guidance, not a valuation "
               "or an offer, and listings are unverified.")
