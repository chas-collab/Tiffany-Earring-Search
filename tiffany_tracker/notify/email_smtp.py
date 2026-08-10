"""Email delivery over SMTP.

Written against plain SMTP so it works with Gmail app passwords, Fastmail,
iCloud, or a self-hosted relay without any provider SDK.
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

log = logging.getLogger(__name__)


class EmailError(RuntimeError):
    pass


def send_email(
    *,
    host: str,
    port: int,
    username: str,
    password: str,
    sender: str,
    recipients: list[str],
    subject: str,
    text_body: str,
    html_body: str,
    use_tls: bool = True,
) -> None:
    if not recipients:
        raise EmailError("no recipients configured")
    if not (host and username and password):
        raise EmailError("smtp host/username/password are all required")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender or username
    msg["To"] = ", ".join(recipients)
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=30) as smtp:
                smtp.login(username, password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=30) as smtp:
                if use_tls:
                    smtp.starttls()
                smtp.login(username, password)
                smtp.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        raise EmailError(
            "SMTP auth rejected. For Gmail you must use an App Password, "
            "not your account password."
        ) from exc
    except OSError as exc:
        raise EmailError(f"SMTP connection failed: {exc}") from exc

    log.info("digest emailed to %s", ", ".join(recipients))
