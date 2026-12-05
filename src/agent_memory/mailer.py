"""Email: one place that queues and sends every message TokenHeron emails. No feature sends mail by itself.

Callers use `enqueue_email` (it writes a row to `email_outbox` and returns); the scheduler's `deliver_pending_emails` sends due rows
with retries, so a slow or failing mail provider never holds up a request. Nothing is sent at all while EMAIL_PROVIDER is "none".

Providers (Settings.email_provider): "none" sends nothing, "log" only writes the message to the server log (a laptop), "smtp" uses any
SMTP relay (STARTTLS, timeouts), "resend" posts to Resend's HTTP API. `send_message` never raises: it returns a SendResult saying
"sent", "retry" (try again later) or "failed" (do not try again).

Safety rules: a line break in a subject or address is refused (header injection); recipients must look like a real address; mail that is
not transactional carries an unsubscribe link, List-Unsubscribe and List-Unsubscribe-Post headers (RFC 8058) and the postal address;
an address that unsubscribed or bounced for good is never mailed non-transactional mail again; the total per day and the number per
address per day are capped. Secrets (SMTP_PASSWORD, RESEND_API_KEY) are never logged.
"""

from __future__ import annotations

import asyncio
import html as html_lib
import logging
import re
import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

import httpx
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from .alerts.notifier import backoff
from .config import Settings, get_settings
from .models import EmailOutbox, EmailSuppression
from .security import make_unsubscribe_token

log = logging.getLogger("agent_memory.mailer")

CATEGORIES = ("transactional", "alert", "digest")
MAX_BODY_CHARS = 20_000  # about 20 KB stored per body; longer text is cut with a note
MAX_SUBJECT_CHARS = 200
MAX_ATTEMPTS = 10  # same as webhook alerts: about a day and a half of retries, then give up
BATCH = 50
SMTP_TIMEOUT_SECONDS = 20
HTTP_TIMEOUT_SECONDS = 15
KEEP_SENT_DAYS = 30
RESEND_URL = "https://api.resend.com/emails"
_ADDRESS = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$")


@dataclass(frozen=True)
class SendResult:
    status: str  # "sent" | "retry" | "failed"
    reason: str = ""  # short, safe to store; never holds a secret
    bounced: bool = False  # the address itself was refused for good: stop mailing it


def clean_address(value: str) -> str | None:
    """The address lowercased, or None when it is not a plain single address (no names, no line breaks, no spaces, no list)."""
    if not isinstance(value, str) or _has_line_break(value):
        return None
    value = value.strip()
    if not value or len(value) > 254 or any(c in value for c in "\r\n\0 ,;<>\"") or not _ADDRESS.match(value):
        return None
    return value.lower()


def _has_line_break(value: str) -> bool:
    return "\r" in value or "\n" in value or "\0" in value


def cap_body(text: str | None, limit: int = MAX_BODY_CHARS) -> str | None:
    if text is None or len(text) <= limit:
        return text
    return text[: limit - 40].rstrip() + "\n\n[message shortened]"


def text_to_html(text: str) -> str:
    """Simple HTML from plain text: escaped, paragraphs on blank lines, line breaks kept."""
    paragraphs = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    return "".join(f"<p>{html_lib.escape(p).replace(chr(10), '<br>')}</p>" for p in paragraphs)


def unsubscribe_url(settings: Settings, email: str, category: str) -> str:
    token = make_unsubscribe_token(email, category, settings.secret_key)
    return f"{settings.public_url}/v1/email/unsubscribe/{token}"


def build_message(settings: Settings, *, to: str, subject: str, text: str, html: str | None, category: str) -> EmailMessage | None:
    """The finished message, or None when something would break the headers. Non-transactional mail gets the unsubscribe headers and footer."""
    sender = settings.email_from or "TokenHeron <tokenheron@localhost>"
    recipient = clean_address(to)
    if recipient is None or _has_line_break(subject) or _has_line_break(sender) or _has_line_break(settings.email_reply_to):
        return None
    body_text, body_html = text, html if html is not None else text_to_html(text)
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, recipient, subject[:MAX_SUBJECT_CHARS]
    if settings.email_reply_to:
        msg["Reply-To"] = settings.email_reply_to
    if category != "transactional":
        link = unsubscribe_url(settings, recipient, category)
        footer = f"\n\n--\nYou get this because of your TokenHeron account. Unsubscribe: {link}"
        if settings.email_postal_address:
            footer += f"\n{settings.email_postal_address}"
        body_text += footer
        body_html += ("<hr><p style=\"color:#666;font-size:12px\">You get this because of your TokenHeron account. "
                      f"<a href=\"{html_lib.escape(link)}\">Unsubscribe</a><br>{html_lib.escape(settings.email_postal_address)}</p>")
        msg["List-Unsubscribe"] = f"<{link}>"
        msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content(body_text)
    msg.add_alternative(body_html, subtype="html")
    return msg


def _send_smtp(settings: Settings, msg: EmailMessage, factory: Callable[..., smtplib.SMTP] | None = None) -> SendResult:
    """Blocking SMTP send (run in a thread). 5xx answers are permanent, anything else is worth a retry."""
    make = factory or smtplib.SMTP
    try:
        with make(settings.smtp_host, settings.smtp_port, timeout=SMTP_TIMEOUT_SECONDS) as server:
            if settings.smtp_starttls:
                server.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        return SendResult("sent")
    except smtplib.SMTPRecipientsRefused:
        return SendResult("failed", "the mail server refused the recipient", bounced=True)
    except smtplib.SMTPAuthenticationError:
        return SendResult("retry", "the mail server refused the login")
    except smtplib.SMTPResponseException as exc:
        return SendResult("failed" if 500 <= exc.smtp_code < 600 else "retry", f"the mail server answered {exc.smtp_code}")
    except (smtplib.SMTPException, OSError) as exc:
        return SendResult("retry", f"the mail server could not be reached ({type(exc).__name__})")


async def _send_resend(settings: Settings, msg: EmailMessage, transport: httpx.AsyncBaseTransport | None) -> SendResult:
    payload = {"from": msg["From"], "to": [msg["To"]], "subject": msg["Subject"],
               "text": msg.get_body(("plain",)).get_content(), "html": msg.get_body(("html",)).get_content()}
    if msg["Reply-To"]:
        payload["reply_to"] = msg["Reply-To"]
    if msg["List-Unsubscribe"]:
        payload["headers"] = {"List-Unsubscribe": msg["List-Unsubscribe"], "List-Unsubscribe-Post": msg["List-Unsubscribe-Post"]}
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS, transport=transport, follow_redirects=False) as client:
            response = await client.post(RESEND_URL, json=payload, headers={"Authorization": f"Bearer {settings.resend_api_key}"})
    except httpx.HTTPError as exc:
        return SendResult("retry", f"Resend could not be reached ({type(exc).__name__})")
    code = response.status_code
    if 200 <= code < 300:
        return SendResult("sent")
    if code in (401, 403, 408, 409, 429) or code >= 500 or 300 <= code < 400:
        return SendResult("retry", f"Resend answered HTTP {code}")
    return SendResult("failed", f"Resend answered HTTP {code}")


async def send_message(settings: Settings, *, to: str, subject: str, text: str, html: str | None = None, category: str = "transactional",
                       transport: httpx.AsyncBaseTransport | None = None,
                       smtp_factory: Callable[..., smtplib.SMTP] | None = None) -> SendResult:
    """Send one message now through the configured provider. Never raises."""
    try:
        provider = settings.email_provider
        if provider == "none":
            return SendResult("failed", "email is switched off (EMAIL_PROVIDER=none)")
        msg = build_message(settings, to=to, subject=subject, text=text, html=html, category=category)
        if msg is None:
            return SendResult("failed", "the address or subject is not acceptable", bounced=False)
        if provider == "log":
            log.info("email (log provider, not sent)", extra={"to": msg["To"], "subject": msg["Subject"], "category": category})
            return SendResult("sent")
        if provider == "smtp":
            if not settings.smtp_host:
                return SendResult("retry", "SMTP_HOST is not set")
            return await asyncio.to_thread(_send_smtp, settings, msg, smtp_factory)
        if provider == "resend":
            if not settings.resend_api_key:
                return SendResult("retry", "RESEND_API_KEY is not set")
            return await _send_resend(settings, msg, transport)
        return SendResult("failed", f"unknown EMAIL_PROVIDER '{provider}'")
    except Exception as exc:  # a mail problem must never reach the caller
        log.warning("email send crashed", extra={"error": type(exc).__name__})
        return SendResult("retry", f"unexpected error ({type(exc).__name__})")


# --- The outbox ---------------------------------------------------------------------------------------

async def enqueue_email(session: AsyncSession, kind: str, to: str, subject: str, text: str, html: str | None = None, *,
                        category: str = "transactional", dedupe_key: str | None = None, project_id: str | None = None,
                        org_id=None) -> bool:
    """Queue one message. True when it was queued; False when it was refused (bad address, line break in the subject, unknown category)
    or the dedupe_key was already queued (so asking twice sends once). The caller commits. Queues even while email is off: nothing is
    sent until a provider is set, and old unsent rows then go out in order."""
    recipient = clean_address(to)
    if recipient is None or category not in CATEGORIES or _has_line_break(subject) or not subject.strip():
        log.warning("email not queued: unacceptable address, subject or category", extra={"kind": kind})
        return False
    row = {"kind": kind, "recipient_email": recipient, "subject": subject.strip()[:MAX_SUBJECT_CHARS], "body_text": cap_body(text) or "",
           "body_html": cap_body(html), "category": category, "dedupe_key": dedupe_key, "project_id": project_id, "org_id": org_id}
    result = await session.execute(pg_insert(EmailOutbox).values(**row).on_conflict_do_nothing(index_elements=["dedupe_key"]))
    return bool(result.rowcount)


async def is_suppressed(session: AsyncSession, email: str, category: str) -> bool:
    """Transactional mail ignores unsubscribes; every other kind stops for an address that unsubscribed from it or from everything."""
    if category == "transactional":
        return False
    found = await session.scalar(select(EmailSuppression.email).where(
        EmailSuppression.email == email, or_(EmailSuppression.category == category, EmailSuppression.category == "all")).limit(1))
    return found is not None


async def suppress(session: AsyncSession, email: str, category: str, reason: str = "unsubscribed") -> None:
    """Never send non-transactional mail of this category to this address again (does nothing if already so). The caller commits."""
    await session.execute(pg_insert(EmailSuppression).values(email=email.strip().lower(), category=category, reason=reason)
                          .on_conflict_do_nothing())


def _day_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


async def deliver_pending_emails(session: AsyncSession, *, now: datetime | None = None, settings: Settings | None = None,
                                 transport: httpx.AsyncBaseTransport | None = None,
                                 smtp_factory: Callable[..., smtplib.SMTP] | None = None) -> tuple[int, int]:
    """Send every due message, one at a time, within the daily limits. Returns (sent, failed). Does nothing while EMAIL_PROVIDER=none.

    A failed attempt is retried after 1, 2, 4, ... minutes (at most 6 hours, as for webhook alerts); after MAX_ATTEMPTS it is given up.
    A permanent refusal is given up at once (and a refused address stops getting non-transactional mail). When the day's total is
    used up, the rest wait for tomorrow; an address that already got its share has its other messages moved to tomorrow."""
    settings = settings or get_settings()
    if settings.email_provider == "none":
        return 0, 0
    now = now or datetime.now(UTC)
    today = _day_start(now)
    tomorrow = today + timedelta(days=1)
    sent_today = await session.scalar(select(func.count()).select_from(EmailOutbox).where(EmailOutbox.sent_at >= today)) or 0
    per_recipient = dict((await session.execute(
        select(EmailOutbox.recipient_email, func.count()).where(EmailOutbox.sent_at >= today).group_by(EmailOutbox.recipient_email))).all())
    due = (await session.execute(
        select(EmailOutbox).where(EmailOutbox.status.in_(("pending", "failed")), EmailOutbox.next_attempt_at <= now)
        .order_by(EmailOutbox.created_at).limit(BATCH).with_for_update(skip_locked=True))).scalars().all()
    sent = failed = 0
    for row in due:
        if await is_suppressed(session, row.recipient_email, row.category):
            row.status = "suppressed"
            await session.commit()
            continue
        if sent_today >= settings.email_daily_limit:
            log.warning("email daily limit reached; the rest wait for tomorrow", extra={"limit": settings.email_daily_limit})
            break
        if per_recipient.get(row.recipient_email, 0) >= settings.email_per_recipient_daily:
            row.next_attempt_at = tomorrow
            await session.commit()
            continue
        result = await send_message(settings, to=row.recipient_email, subject=row.subject, text=row.body_text, html=row.body_html,
                                    category=row.category, transport=transport, smtp_factory=smtp_factory)
        row.attempts += 1
        if result.status == "sent":
            row.status, row.sent_at, row.last_error = "sent", now, None
            sent_today += 1
            per_recipient[row.recipient_email] = per_recipient.get(row.recipient_email, 0) + 1
            sent += 1
        else:
            failed += 1
            row.last_error = result.reason[:500]
            if result.status == "failed" or row.attempts >= MAX_ATTEMPTS:
                row.status = "given_up"
                if result.bounced:
                    await suppress(session, row.recipient_email, "all", "hard_bounce")
                log.warning("email given up", extra={"email_id": str(row.id), "attempts": row.attempts, "error": row.last_error})
            else:
                row.status, row.next_attempt_at = "failed", now + backoff(row.attempts)
                log.warning("email failed; will retry", extra={"email_id": str(row.id), "attempts": row.attempts, "error": row.last_error})
        await session.commit()
    return sent, failed


async def purge_sent_emails(session: AsyncSession, *, now: datetime | None = None, days: int = KEEP_SENT_DAYS) -> int:
    """Delete sent (and suppressed) messages older than `days`: the bodies are not kept longer than that."""
    cutoff = (now or datetime.now(UTC)) - timedelta(days=days)
    result = await session.execute(delete(EmailOutbox).where(
        or_((EmailOutbox.status == "sent") & (EmailOutbox.sent_at < cutoff),
            (EmailOutbox.status.in_(("suppressed", "given_up"))) & (EmailOutbox.created_at < cutoff))))
    await session.commit()
    return result.rowcount or 0


# --- The one built-in message --------------------------------------------------------------------------

async def enqueue_test_email(session: AsyncSession, to: str, *, dedupe_key: str | None = None) -> bool:
    """A short transactional message that proves email works end to end (scripts/send_test_email.py)."""
    return await enqueue_email(
        session, "test", to, "TokenHeron test email",
        "This is a test message from your TokenHeron server.\n\nIf you can read it, email is set up correctly.",
        category="transactional", dedupe_key=dedupe_key)
