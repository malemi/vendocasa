"""The sign-in email, sent over SMTP with the standard library.

`SMTP_SECURITY` is `starttls` (the default), `tls`, or `none` for a local mail
catcher. The two TLS modes check the server's certificate and host name, and
only then log in and hand over the message, which carries the link.
`check_configuration` refuses, at startup, anything else that would let either
leave in clear: `none` is accepted only for a site on loopback. The link's
origin is PUBLIC_URL and nothing else.

A delivery failure is logged by exception class only: smtplib's messages carry
the recipient's address.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from urllib.parse import urlsplit

from app.config import settings
from app.services.accounts import InvalidEmail, normalize_email

logger = logging.getLogger(__name__)

SECURITY_MODES = ("starttls", "tls", "none")
TIMEOUT_SECONDS = 20
MAX_CONCURRENT_SENDS = 4
_PORT = r"(?::[0-9]{1,5})?"
_LOOPBACK_ORIGIN = re.compile(rf"http://(?:127\.0\.0\.1|localhost){_PORT}/?")
_HTTPS_ORIGIN = re.compile(rf"https://[a-z0-9-]+(?:\.[a-z0-9-]+)*{_PORT}/?")

SUBJECT = "Il tuo link per entrare in VendoCasa"
TEXT_BODY = """Ciao,

apri questo link per entrare in VendoCasa:

{url}

Il link vale una sola volta e scade dopo {minutes} minuti.

Se non hai chiesto tu di entrare, ignora questa email: senza il link nessuno può accedere.
"""
HTML_BODY = """<!DOCTYPE html>
<html lang="it">
  <body style="font-family: sans-serif; line-height: 1.5; color: #1a1a2e;">
    <p>Ciao,</p>
    <p>apri questo link per entrare in VendoCasa:</p>
    <p><a href="{url}">Entra in VendoCasa</a></p>
    <p>Il link vale una sola volta e scade dopo {minutes} minuti.</p>
    <p>Se non hai chiesto tu di entrare, ignora questa email: senza il link nessuno può accedere.</p>
  </body>
</html>
"""

_sends = asyncio.Semaphore(MAX_CONCURRENT_SENDS)


class DeliveryFailed(Exception):
    """The email was not delivered. `certain` says that the server certainly did
    not accept the message: otherwise it may still arrive."""

    def __init__(self, reason: str, *, certain: bool) -> None:
        super().__init__(reason)
        self.certain = certain


# The server's answer, before any data, that it takes no message.
_REFUSALS = (smtplib.SMTPHeloError, smtplib.SMTPSenderRefused, smtplib.SMTPRecipientsRefused,
             smtplib.SMTPNotSupportedError)


def configured() -> bool:
    return bool(settings.public_url and settings.smtp_host and settings.smtp_sender)


def check_configuration() -> None:
    """Raise RuntimeError for a configuration that must not start, and put
    SMTP_SENDER in its canonical form."""
    if settings.smtp_security not in SECURITY_MODES:
        raise RuntimeError(f"SMTP_SECURITY must be one of {', '.join(SECURITY_MODES)}")
    local = _LOOPBACK_ORIGIN.fullmatch(settings.public_url) is not None
    if settings.public_url and not local and not _HTTPS_ORIGIN.fullmatch(settings.public_url):
        raise RuntimeError("PUBLIC_URL must be a bare https origin (http only on loopback)")
    if settings.smtp_sender:
        try:
            settings.smtp_sender = normalize_email(settings.smtp_sender)
        except InvalidEmail:
            raise RuntimeError("SMTP_SENDER must be a plain email address") from None
    if settings.smtp_security == "none" and not local:
        raise RuntimeError("SMTP_SECURITY=none is only for a site on loopback: "
                           "the message carries the sign-in link")
    if settings.smtp_security == "none" and (settings.smtp_user or settings.smtp_password):
        raise RuntimeError("SMTP_SECURITY=none would send the mail credential in clear")


def sign_in_url(token: str) -> str:
    """The link. The token is in the fragment, which browsers never send to a server."""
    return f"{settings.public_url.rstrip('/')}/#accesso={token}"


def compose(recipient: str, url: str) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = SUBJECT
    message["From"] = formataddr(("VendoCasa", settings.smtp_sender))
    message["To"] = recipient
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid(domain=urlsplit(settings.public_url).hostname)
    message["Auto-Submitted"] = "auto-generated"
    values = {"url": url, "minutes": settings.sign_in_link_minutes}
    message.set_content(TEXT_BODY.format(**values))
    message.add_alternative(HTML_BODY.format(**values), subtype="html")
    return message


def _connect() -> smtplib.SMTP:
    """A connection ready to take a message: TLS checked, logged in."""
    context = ssl.create_default_context()
    if settings.smtp_security == "tls":
        smtp: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS, context=context)
    else:
        smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS)
    try:
        if settings.smtp_security == "starttls":
            smtp.starttls(context=context)  # raises when the server does not offer it
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
    except BaseException:
        smtp.close()
        raise
    return smtp


def _deliver(message: EmailMessage, recipient: str) -> None:
    """Hand the message over, or raise DeliveryFailed. Runs in a worker thread."""
    try:
        smtp = _connect()
    except (smtplib.SMTPException, OSError, ValueError) as exc:
        raise DeliveryFailed(type(exc).__name__, certain=True) from None
    try:
        smtp.send_message(message, from_addr=settings.smtp_sender, to_addrs=[recipient])
    except _REFUSALS as exc:
        raise DeliveryFailed(type(exc).__name__, certain=True) from None
    except smtplib.SMTPDataError as exc:
        # smtplib raises this for any final reply but 250, a cut or garbled one
        # included. Only a 4xx or 5xx reply refuses the message.
        raise DeliveryFailed(type(exc).__name__, certain=400 <= exc.smtp_code <= 599) from None
    except (smtplib.SMTPException, OSError) as exc:
        # The connection broke while the message was being handed over: the
        # server may have taken it.
        raise DeliveryFailed(type(exc).__name__, certain=False) from None
    else:
        with contextlib.suppress(smtplib.SMTPException, OSError):
            smtp.quit()  # the message is already accepted
    finally:
        smtp.close()


async def send_sign_in_link(recipient: str, token: str) -> None:
    """Send the link to one normalized address, or raise DeliveryFailed."""
    try:
        message = compose(recipient, sign_in_url(token))
        message.as_bytes()
        intact = [address.addr_spec for address in message["To"].addresses] == [recipient]
    except Exception as exc:  # nothing has left yet, whatever went wrong
        logger.error("Sign-in email not composed: %s", type(exc).__name__)
        raise DeliveryFailed(type(exc).__name__, certain=True) from None
    if not intact:  # the header would not name exactly the recipient
        logger.error("Sign-in email not sent: its recipient does not survive the header")
        raise DeliveryFailed("recipient", certain=True)
    async with _sends:
        try:
            await asyncio.to_thread(_deliver, message, recipient)
        except DeliveryFailed as failed:
            logger.error("Sign-in email %s: %s", "not sent" if failed.certain else "outcome unknown", failed)
            raise
