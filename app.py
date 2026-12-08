import os
import re

from dotenv import load_dotenv
from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

import resend

# Load environment variables from .env
load_dotenv()

app = Flask(__name__)

# Flask configuration
app.config["SECRET_KEY"] = os.getenv(
    "SECRET_KEY",
    "change-this-secret-before-deploying"
)

# Automatically reload templates during development
app.config["TEMPLATES_AUTO_RELOAD"] = True

# Resend configuration
resend.api_key = os.getenv("RESEND_API_KEY")


def _send_owner_notification(name, email, phone, message):
    """
    Send contact form notification to site owner via Resend.
    This is the critical email — if it fails, the submission is treated as failed.
    Raises an exception on failure.
    """
    to_email = os.getenv("CONTACT_TO_EMAIL")
    if not to_email:
        raise ValueError("CONTACT_TO_EMAIL is not configured")

    from_email = os.getenv("SMTP_FROM_EMAIL", "onboarding@resend.dev")

    body = f"""New portfolio message

Name: {name}
Email: {email}
Phone: {phone or 'Not provided'}

Message:
{message}
"""

    resend.Emails.send({
        "from": from_email,
        "to": [to_email],
        "reply_to": email,          # Direct reply goes to form submitter
        "subject": f"Portfolio contact from {name}",
        "text": body,
    })


def _send_auto_reply(name, email, message):
    """
    Send confirmation email to the person who submitted the form.
    This is best-effort — failures are logged but do not break the submission.
    Raises an exception on failure (caller decides how to handle it).
    """
    from_email = os.getenv("SMTP_FROM_EMAIL", "onboarding@resend.dev")

    body = f"""Hi {name},

Thanks for reaching out! I've received your message and will reply within 24 hours.

--- Your message ---
{message}

Best,
Prince Anane
"""

    resend.Emails.send({
        "from": from_email,
        "to": [email],
        "subject": "I received your message — Prince Anane",
        "text": body,
    })


@app.get("/")
def home():
    return render_template("index.html")


@app.post("/contact")
def contact():

    # Honeypot spam protection
    if request.form.get("website", "").strip():
        return redirect(url_for("home") + "#contact")

    # Get form values
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    message = request.form.get("message", "").strip()

    # Validate required fields
    if not name or not email or not message:
        flash(
            "Please complete your name, email and message.",
            "error"
        )
        return redirect(url_for("home") + "#contact")

    # Validate email format
    email_pattern = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"

    if not re.match(email_pattern, email):
        flash(
            "Please enter a valid email address.",
            "error"
        )
        return redirect(url_for("home") + "#contact")

    # Prevent excessively long submissions
    if (
        len(name) > 100
        or len(email) > 254
        or len(phone) > 40
        or len(message) > 5000
    ):
        flash(
            "One or more fields are too long. Please shorten your message.",
            "error"
        )
        return redirect(url_for("home") + "#contact")

    # Check Resend configuration
    if not resend.api_key or not os.getenv("CONTACT_TO_EMAIL"):
        app.logger.warning(
            "Resend is not configured. Missing RESEND_API_KEY or CONTACT_TO_EMAIL"
        )
        flash(
            "The contact form is not connected to email yet. "
            "Please contact the site owner directly.",
            "error"
        )
        return redirect(url_for("home") + "#contact")

    # Step 1: Critical email to site owner
    try:
        _send_owner_notification(name, email, phone, message)
    except Exception:
        app.logger.exception(
            "Unable to send owner notification via Resend"
        )
        flash(
            "Sorry, your message could not be sent right now. "
            "Please try again later."
        )
        return redirect(url_for("home") + "#contact")

    # Step 2: Best-effort auto-reply to submitter
    # Failures here are logged but do not affect the overall submission.
    try:
        _send_auto_reply(name, email, message)
    except Exception:
        app.logger.warning(
            "Auto-reply to %s failed (likely Resend test-sender restriction). "
            "The owner notification was already sent successfully.",
            email,
            exc_info=True,
        )

    flash(
        "Thanks! Your message has been sent successfully.",
        "success"
    )
    return redirect(url_for("home") + "#contact")


# Development server
if __name__ == "__main__":

    debug_mode = os.getenv("FLASK_DEBUG", "1") == "1"

    app.run(
        host="127.0.0.1" if debug_mode else "0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
        debug=debug_mode,
        use_reloader=debug_mode,
    )