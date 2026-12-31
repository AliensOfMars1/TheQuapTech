import os
import re
import time
import logging
from collections import defaultdict, deque
from threading import Lock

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

# ---------------------------------------------------------------------------
# Spam protection configuration
# ---------------------------------------------------------------------------

# Minimum time (ms) between page render and form submit.
# Humans take longer than this; bots submit almost instantly.
MIN_FORM_FILL_MS = 3000

# Spam score threshold — submissions at or above this are silently dropped.
SPAM_SCORE_THRESHOLD = 4

# Rate limit: max submissions per IP per window (seconds)
RATE_LIMIT_MAX = 5
RATE_LIMIT_WINDOW = 3600  # 1 hour

# Keywords strongly associated with cold outreach / SEO spam.
SPAM_KEYWORDS = (
    "seo",
    "backlink",
    "backlinks",
    "guest post",
    "link building",
    "rank higher",
    "ai search optimization",
    "local seo",
    "web design services",
    "digital marketing agency",
    "lead generation",
    "cold email",
    "outreach",
    "i noticed your website",
    "quick question about your website",
    "i can help you",
    "i wanted to reach out",
    "one last time",
    "share work example",
    "pricing and audit",
    "audit report",
    "custom chatbot",
    "custom ai tool",
    "repetitive stuff off your plate",
    "extra set of hands",
    "poke around",
    "bounce ideas around",
)

# Disposable / suspicious email domains (extend as you see them).
BAD_EMAIL_DOMAINS = (
    "mailinator.com",
    "guerrillamail.com",
    "tempmail.com",
    "10minutemail.com",
    "throwawaymail.com",
    "yopmail.com",
)

# In-memory rate limiter (per-process). Fine for a single gunicorn worker;
# if you scale to multiple workers, swap for Redis later.
_rate_lock = Lock()
_rate_buckets = defaultdict(deque)


def _client_ip():
    """Best-effort client IP, honoring Railway / proxy headers."""
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "unknown"


def _rate_limited(ip):
    """Return True if this IP has exceeded the submission limit."""
    now = time.time()
    with _rate_lock:
        bucket = _rate_buckets[ip]
        # Drop timestamps outside the window
        while bucket and now - bucket[0] > RATE_LIMIT_WINDOW:
            bucket.popleft()
        if len(bucket) >= RATE_LIMIT_MAX:
            return True
        bucket.append(now)
        return False


def _spam_score(name, email, phone, message):
    """Heuristic spam score. Higher = more likely spam."""
    score = 0
    text = f"{name} {email} {phone} {message}".lower()

    # Keyword hits
    for word in SPAM_KEYWORDS:
        if word in text:
            score += 2

    # Too many links in the message
    links = re.findall(r"https?://\S+", message)
    if len(links) >= 2:
        score += 3
    elif len(links) == 1:
        score += 1

    # Phone number + sales-ish language
    if re.search(r"\+?\d[\d\s\-]{7,}", message) and any(
        w in text for w in ("call", "text", "reach me", "whatsapp", "cell")
    ):
        score += 2

    # Disposable email domain
    if any(email.lower().endswith("@" + d) for d in BAD_EMAIL_DOMAINS):
        score += 5

    # All-caps shouting name or message (weak signal)
    if name and name.isupper() and len(name) > 3:
        score += 1

    # Very long message with no question mark (broadcast-style)
    if len(message) > 1200 and "?" not in message:
        score += 1

    return score


def _silent_reject():
    """
    Pretend success so bots don't learn they were blocked.
    Does NOT send any email or log the submission as legitimate.
    """
    flash("Thanks! Your message has been sent successfully.", "success")
    return redirect(url_for("home") + "#contact")


# ---------------------------------------------------------------------------
# Email helpers (unchanged behaviour)
# ---------------------------------------------------------------------------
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

    body = f"""New enquiry from your portfolio

Name: {name}
Email: {email}
Phone: {phone or 'Not provided'}

Message:
{message}
"""

    resend.Emails.send({
        "from": from_email,
        "to": [to_email],
        "reply_to": email,
        "subject": f"New enquiry from {name} — TheQuapTech",
        "text": body,
    })


def _send_auto_reply(name, email, message):
    """
    Send confirmation email to the person who submitted the form.
    Best-effort — failures are logged but do not break the submission.
    """
    from_email = os.getenv("SMTP_FROM_EMAIL", "onboarding@resend.dev")

    body = f"""Hi {name},

Thank you for getting in touch. This is a quick note to confirm that your enquiry has been sent.

You'll get a reply in less than 24 hours. If there’s anything else you’d like to add in the meantime, simply reply to this email.

--- Your message ---
{message}

Kind regards,
Prince Anane - TheQuapTech Development Hub
"""

    resend.Emails.send({
        "from": from_email,
        "to": [email],
        "subject": "Enquiry received — TheQuapTech Development Hub",
        "text": body,
    })

# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/")
def home():
    return render_template("index.html")


@app.post("/contact")
def contact():

    # 1. Honeypot fields — bots fill these, humans don't see them
    if request.form.get("website", "").strip():
        return _silent_reject()
    if request.form.get("company", "").strip():
        return _silent_reject()

    # 2. Timestamp check — form submitted too fast = bot
    try:
        ts = int(request.form.get("form_ts", "0") or "0")
    except (ValueError, TypeError):
        ts = 0

    if ts > 0:
        elapsed_ms = (time.time() * 1000) - ts
        # Reject if submitted in under MIN_FORM_FILL_MS, or if the timestamp
        # is nonsensically in the future (clock tampering).
        if elapsed_ms < MIN_FORM_FILL_MS or elapsed_ms > 1000 * 60 * 60 * 24:
            return _silent_reject()
    # If no timestamp at all (JS disabled / old client), fall through —
    # other signals will catch most bots.

    # 3. Rate limit per IP
    if _rate_limited(_client_ip()):
        return _silent_reject()

    # 4. Get form values
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    message = request.form.get("message", "").strip()

    # 5. Validate required fields
    if not name or not email or not message:
        flash(
            "Please complete your name, email and message.",
            "error"
        )
        return redirect(url_for("home") + "#contact")

    # 6. Validate email format
    email_pattern = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    if not re.match(email_pattern, email):
        flash(
            "Please enter a valid email address.",
            "error"
        )
        return redirect(url_for("home") + "#contact")

    # 7. Prevent excessively long submissions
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

    # 8. Content-based spam scoring
    score = _spam_score(name, email, phone, message)
    if score >= SPAM_SCORE_THRESHOLD:
        app.logger.info(
            "Spam flagged (score=%s) from %s <%s>: %s",
            score, name, email, message[:200].replace("\n", " "),
        )
        return _silent_reject()

    # 9. Check Resend configuration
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

    # 10. Critical email to site owner
    try:
        _send_owner_notification(name, email, phone, message)
    except Exception:
        app.logger.exception("Unable to send owner notification via Resend")
        flash(
            "Sorry, your message could not be sent right now. "
            "Please try again later."
        )
        return redirect(url_for("home") + "#contact")

    # 11. Best-effort auto-reply to submitter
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


# ---------------------------------------------------------------------------
# Development server
# ---------------------------------------------------------------------------

if __name__ == "__main__":

    debug_mode = os.getenv("FLASK_DEBUG", "1") == "1"

    app.run(
        host="127.0.0.1" if debug_mode else "0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
        debug=debug_mode,
        use_reloader=debug_mode,
    )