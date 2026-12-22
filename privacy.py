"""Privacy notice and terms of use for SmartRent Nairobi."""
import streamlit as st

UPDATED = "December 2026"


def _contact_line():
    try:
        email = st.secrets["contact"]["email"]
        return f"Email **{email}** or use the Feedback page."
    except Exception:
        return "Use the Feedback page in the app."


def render_privacy():
    st.caption(f"Last updated: {UPDATED}")
    st.markdown(
        """
SmartRent Nairobi is a final year student project at Dedan Kimathi University of Technology.
This page explains what the app stores and the rules for using it.

### What we collect and why
| What | Why |
|---|---|
| Name, email and account type (Tenant or Property owner) | To run your account and show your name on ratings and listings |
| Password | Never saved as typed. Only a scrambled (hashed) version is stored |
| Sign-up and last sign-in time | To manage accounts |
| Listings you post: area, size, rent, description, phone number, photos | To show them to tenants |
| Ratings, comments and reports you submit | To show reviews and keep listings honest |
| Feedback you send, with your name and email | To improve the app and reply if you allow it |
| Your email, if you ask for a password reset | So the app owner can confirm it is you and help you |

The rent estimates you request are not saved. A PDF summary is created on your device only when you press the download button.

### Where it is kept
- Accounts, listings, ratings, reports and feedback are kept in a private Google Sheet that only the app owner can open.
- Listing photos are kept with Cloudinary, an image hosting service. Hidden data in photos, such as the camera's GPS location, is removed before upload.
- The app runs on Streamlit Community Cloud.

### Who can see what
- **Signed-in users** can see listings, including the owner's name and phone number, and ratings with the tenant's name.
- **The app owner** can see everything in the Google Sheet and Cloudinary, to manage the service.
- Your data is not sold and is not used for advertising.

### Your choices
You may ask to see, correct or delete your data, or to remove a listing or review, at any time. Under the Kenya Data Protection Act, 2019, you also have the right to object to how your data is used and to complain to the Office of the Data Protection Commissioner. Photos stay in Cloudinary until deleted, so ask us to remove them as well.

**Contact:** """ + _contact_line() + """

### Terms of use
1. **Estimates are guidance only.** They come from machine learning models trained on past listings. They are not a valuation, an offer or a promise. Real rents vary.
2. **Listings are unverified.** Owners post them and we have not checked them. Visit the property and confirm details before you pay any money. Never pay a deposit or rent for a property you have not seen.
3. **Owners are responsible** for the accuracy of their listings, for having the right to list the property, and for photos that show no people or vehicle number plates.
4. **Be honest and respectful.** Do not post false, misleading, offensive or illegal content, or spam. Ratings must reflect your own experience.
5. **We may remove** listings, ratings or accounts that break these rules or are reported by several users. Listings are hidden after 60 days unless the owner renews them.
6. **No payments** are handled in this app. Any agreement is between the tenant and the owner.
7. **Use by adults.** The app is meant for people aged 18 and over.
8. **Student project.** It is provided as is, without warranty, and may change or be taken offline. We are not liable for losses from relying on estimates or listings.
"""
    )
