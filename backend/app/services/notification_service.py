import logging
import smtplib
from email.message import EmailMessage
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.events import event_broker
from app.models.entities import Notification
from app.models.enums import NotificationType

logger = logging.getLogger(__name__)
settings = get_settings()


def send_email_sync(to_email: str, subject: str, body: str) -> bool:
    """Send an email via SMTP when configured; otherwise log cleanly without failing."""
    if not settings.smtp_enabled:
        logger.info("[EMAIL-NOT-CONFIGURED] To=%s Subject=%s", to_email, subject)
        return False

    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = settings.SMTP_FROM_EMAIL
        msg["To"] = to_email
        msg.set_content(body)

        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
            if settings.SMTP_USE_TLS:
                server.starttls()
            if settings.SMTP_USERNAME and settings.SMTP_PASSWORD:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return True
    except Exception:
        logger.exception("Failed to send email to %s", to_email)
        return False


def create_notification(
    db: Session,
    *,
    user_id: UUID,
    title: str,
    message: str,
    notification_type: NotificationType = NotificationType.SYSTEM,
    metadata: dict[str, Any] | None = None,
    email_to: str | None = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        title=title,
        message=message,
        notification_type=notification_type,
        metadata_json=metadata or {},
    )
    db.add(notif)
    if email_to:
        send_email_sync(email_to, title, message)
    event_broker.publish("notification", {"user_id": str(user_id), "title": title})
    return notif
