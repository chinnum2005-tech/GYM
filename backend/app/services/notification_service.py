import logging
import smtplib
import ssl
from email.message import EmailMessage
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.events import event_broker
from app.models.entities import Notification
from app.models.enums import NotificationType

logger = logging.getLogger(__name__)


def send_email_sync(
    to_email: str,
    subject: str,
    body: str,
    *,
    html_body: str | None = None,
) -> bool:
    """Send an email via SMTP (e.g. Brevo) when configured; otherwise log safely."""
    cfg = get_settings()
    if not cfg.smtp_enabled:
        logger.info("[EMAIL-NOT-CONFIGURED] To=%s Subject=%s", to_email, subject)
        return False

    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = f"{cfg.APP_NAME} <{cfg.smtp_from_email}>"
        msg["To"] = to_email
        msg.set_content(body)
        if html_body:
            msg.add_alternative(html_body, subtype="html")

        port = int(cfg.SMTP_PORT)
        # smtplib does not verify server certificates unless given a context.
        tls = ssl.create_default_context()
        if port == 465:
            with smtplib.SMTP_SSL(cfg.SMTP_HOST.strip(), port, timeout=15, context=tls) as server:
                if cfg.smtp_username and cfg.smtp_password:
                    server.login(cfg.smtp_username, cfg.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(cfg.SMTP_HOST.strip(), port, timeout=15) as server:
                if cfg.SMTP_USE_TLS:
                    server.starttls(context=tls)
                if cfg.smtp_username and cfg.smtp_password:
                    server.login(cfg.smtp_username, cfg.smtp_password)
                server.send_message(msg)
        logger.info("Sent email via SMTP to %s Subject=%s", to_email, subject)
        return True
    except Exception as exc:
        logger.error("Failed to send email to %s (%s)", to_email, type(exc).__name__)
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
