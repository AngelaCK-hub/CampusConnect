"""In-app notification and optional SMTP email delivery service."""

from email.message import EmailMessage
import smtplib

from flask import current_app

from app.extensions import db
from app.models import Notification, Registration, User


def _try_send_smtp_email(recipient_email: str, subject: str, body: str) -> bool:
    """Send an email via SMTP when MAIL_SERVER is configured; return True on delivery."""
    mail_server = (current_app.config.get("MAIL_SERVER") or "").strip()
    if not mail_server or current_app.config.get("TESTING"):
        return False

    msg = EmailMessage()
    msg["Subject"] = f"[CampusConnect] {subject}"
    msg["From"] = current_app.config.get("MAIL_DEFAULT_SENDER", "noreply@campusconnect.local")
    msg["To"] = recipient_email
    msg.set_content(body)

    try:
        port = int(current_app.config.get("MAIL_PORT", 587))
        use_tls = bool(current_app.config.get("MAIL_USE_TLS", True))
        username = current_app.config.get("MAIL_USERNAME") or ""
        password = current_app.config.get("MAIL_PASSWORD") or ""

        with smtplib.SMTP(mail_server, port, timeout=10) as server:
            if use_tls:
                server.starttls()
            if username and password:
                server.login(username, password)
            server.send_message(msg)
        return True
    except OSError:
        current_app.logger.warning("SMTP delivery failed for %s", recipient_email)
        return False


def create_notification(
    *,
    user_id: int,
    title: str,
    message: str,
    category: str = "info",
    link_url: str | None = None,
    send_email: bool = True,
    commit: bool = False,
) -> Notification:
    """Create an in-app notification and optionally dispatch SMTP email."""
    user = db.session.get(User, user_id)
    emailed = False
    if send_email and user is not None:
        emailed = _try_send_smtp_email(user.email, title, message)

    notification = Notification(
        user_id=user_id,
        title=title[:160],
        message=message,
        category=category,
        link_url=link_url,
        emailed=emailed,
    )
    db.session.add(notification)
    if commit:
        db.session.commit()
    return notification


def notify_event_participants(
    *,
    event_id: int,
    title: str,
    message: str,
    category: str = "info",
    link_url: str | None = None,
    include_waitlisted: bool = True,
) -> int:
    """Send notifications to all active (and optionally waitlisted) event registrants."""
    statuses = [Registration.STATUS_REGISTERED]
    if include_waitlisted:
        statuses.append(Registration.STATUS_WAITLISTED)

    registrations = db.session.scalars(
        db.select(Registration).where(
            Registration.event_id == event_id,
            Registration.status.in_(statuses),
        )
    ).all()

    for reg in registrations:
        create_notification(
            user_id=reg.user_id,
            title=title,
            message=message,
            category=category,
            link_url=link_url,
            send_email=True,
            commit=False,
        )
    return len(registrations)
