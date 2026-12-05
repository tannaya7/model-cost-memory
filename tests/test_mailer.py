"""The shared email sender: refusals, providers, the outbox with retries and limits, unsubscribe, and the start-up checks. No network."""

import json
import smtplib
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from agent_memory import mailer
from agent_memory.config import Settings, startup_problems
from agent_memory.mailer import (
    MAX_ATTEMPTS,
    SendResult,
    build_message,
    clean_address,
    deliver_pending_emails,
    enqueue_email,
    enqueue_test_email,
    purge_sent_emails,
    send_message,
)
from agent_memory.models import EmailOutbox, EmailSuppression
from agent_memory.security import make_unsubscribe_token, read_unsubscribe_token

KEY = "k" * 40
# rows get next_attempt_at = the database clock when queued, so "now" must not be earlier than the real clock
NOW = datetime.now(UTC).replace(microsecond=0) + timedelta(minutes=1)

@pytest.fixture(autouse=True)
def _fresh_now():
    """NOW is taken when each test starts, not when the file is loaded: a long run must not leave it behind the database clock."""
    global NOW
    NOW = datetime.now(UTC).replace(microsecond=0) + timedelta(minutes=1)
    yield
LOG = Settings(email_provider="log", email_from="TokenHeron <hello@mail.example>", email_postal_address="1 Example Road", secret_key=KEY,
               public_url="https://th.example")
RESEND = Settings(email_provider="resend", resend_api_key="re_test", email_from="hello@mail.example", email_postal_address="1 Example Road",
                  secret_key=KEY, public_url="https://th.example")


class FakeSMTP:
    sent: list = []
    fail: Exception | None = None

    def __init__(self, host, port, timeout=None):
        self.timeout = timeout

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        self.tls = True

    def login(self, user, password):
        pass

    def send_message(self, msg):
        if FakeSMTP.fail:
            raise FakeSMTP.fail
        FakeSMTP.sent.append(msg)


@pytest.fixture(autouse=True)
def reset_smtp():
    FakeSMTP.sent, FakeSMTP.fail = [], None


def http(status=200, calls=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        return httpx.Response(status, json={"id": "x"})
    return httpx.MockTransport(handler)


# --- Addresses and headers ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad", ["", "nobody", "a@b", "a b@example.com", "a@example.com\r\nBcc: x@y.com", "a@example.com,b@example.com",
                                 "Ana <a@example.com>", "a@@example.com", "x" * 300 + "@example.com", "a@example.com\n"])
def test_bad_addresses_are_refused(bad):
    assert clean_address(bad) is None


def test_a_good_address_is_lowercased():
    assert clean_address("  Ana.Lee+x@Example.COM ") == "ana.lee+x@example.com"


def test_a_line_break_in_the_subject_or_address_builds_no_message():
    assert build_message(LOG, to="a@example.com", subject="Hi\r\nBcc: evil@x.com", text="t", html=None, category="transactional") is None
    assert build_message(LOG, to="a@example.com\r\nBcc: e@x.com", subject="Hi", text="t", html=None, category="transactional") is None


async def test_send_message_refuses_header_injection_without_raising():
    result = await send_message(LOG, to="a@example.com", subject="Hi\nBcc: e@x.com", text="t")
    assert result.status == "failed"


def test_non_transactional_mail_has_unsubscribe_headers_and_footer_but_transactional_does_not():
    digest = build_message(LOG, to="a@example.com", subject="s", text="t", html=None, category="digest")
    assert digest["List-Unsubscribe"].startswith("<https://th.example/v1/email/unsubscribe/")
    assert digest["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert "1 Example Road" in digest.get_body(("plain",)).get_content()
    plain = build_message(LOG, to="a@example.com", subject="s", text="t", html=None, category="transactional")
    assert plain["List-Unsubscribe"] is None and "1 Example Road" not in plain.get_body(("plain",)).get_content()


def test_html_is_derived_from_text_and_escaped():
    msg = build_message(LOG, to="a@example.com", subject="s", text="<b>hi</b>\n\nsecond", html=None, category="transactional")
    body = msg.get_body(("html",)).get_content()
    assert "&lt;b&gt;" in body and "<p>second</p>" in body


# --- Providers ---------------------------------------------------------------------------------------

async def test_provider_none_sends_nothing(session):
    assert await enqueue_test_email(session, "a@example.com")
    await session.commit()
    assert await deliver_pending_emails(session, settings=Settings(email_provider="none"), now=NOW) == (0, 0)
    row = (await session.execute(select(EmailOutbox))).scalar_one()
    assert row.status == "pending" and row.attempts == 0


async def test_log_provider_logs_and_marks_sent(session, caplog):
    await enqueue_test_email(session, "a@example.com")
    await session.commit()
    with caplog.at_level("INFO", logger="agent_memory.mailer"):
        assert await deliver_pending_emails(session, settings=LOG, now=NOW) == (1, 0)
    assert any("log provider" in r.message for r in caplog.records)
    row = (await session.execute(select(EmailOutbox))).scalar_one()
    assert row.status == "sent" and row.sent_at == NOW


async def test_smtp_provider_uses_starttls_and_classifies_errors():
    smtp = Settings(email_provider="smtp", smtp_host="smtp.example", smtp_user="u", smtp_password="p", email_from="hello@mail.example",
                    secret_key=KEY)
    assert (await send_message(smtp, to="a@example.com", subject="s", text="t", smtp_factory=FakeSMTP)).status == "sent"
    assert FakeSMTP.sent[0]["To"] == "a@example.com"
    FakeSMTP.fail = smtplib.SMTPRecipientsRefused({"a@example.com": (550, b"no")})
    refused = await send_message(smtp, to="a@example.com", subject="s", text="t", smtp_factory=FakeSMTP)
    assert refused.status == "failed" and refused.bounced
    FakeSMTP.fail = smtplib.SMTPResponseException(451, "try later")
    assert (await send_message(smtp, to="a@example.com", subject="s", text="t", smtp_factory=FakeSMTP)).status == "retry"
    FakeSMTP.fail = TimeoutError()
    assert (await send_message(smtp, to="a@example.com", subject="s", text="t", smtp_factory=FakeSMTP)).status == "retry"


async def test_resend_provider_posts_json_with_bearer_key_and_unsubscribe_headers():
    calls: list = []
    result = await send_message(RESEND, to="a@example.com", subject="s", text="t", category="digest", transport=http(200, calls))
    assert result.status == "sent"
    request = calls[0]
    assert str(request.url) == "https://api.resend.com/emails" and request.headers["authorization"] == "Bearer re_test"
    body = json.loads(request.content)
    assert body["to"] == ["a@example.com"] and body["headers"]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


@pytest.mark.parametrize("status,expected", [(200, "sent"), (429, "retry"), (500, "retry"), (302, "retry"), (422, "failed")])
async def test_resend_answers_are_classified(status, expected):
    assert (await send_message(RESEND, to="a@example.com", subject="s", text="t", transport=http(status))).status == expected


async def test_a_network_error_is_a_retry_not_an_exception():
    def boom(request):
        raise httpx.ConnectError("down")
    assert (await send_message(RESEND, to="a@example.com", subject="s", text="t", transport=httpx.MockTransport(boom))).status == "retry"


# --- The outbox ----------------------------------------------------------------------------------------

async def test_enqueue_refuses_bad_input_and_dedupes(session):
    assert not await enqueue_email(session, "x", "nope", "s", "t")
    assert not await enqueue_email(session, "x", "a@example.com", "s\r\nBcc: e@x.com", "t")
    assert not await enqueue_email(session, "x", "a@example.com", "s", "t", category="spam")
    assert await enqueue_email(session, "x", "A@Example.com", "s", "t", dedupe_key="once")
    assert not await enqueue_email(session, "x", "a@example.com", "s", "t", dedupe_key="once")
    await session.commit()
    assert await session.scalar(select(func.count()).select_from(EmailOutbox)) == 1
    assert (await session.execute(select(EmailOutbox.recipient_email))).scalar_one() == "a@example.com"


async def test_stored_bodies_are_capped(session):
    await enqueue_email(session, "x", "a@example.com", "s", "x" * 50_000, "<p>" + "y" * 50_000)
    await session.commit()
    row = (await session.execute(select(EmailOutbox))).scalar_one()
    assert len(row.body_text) <= mailer.MAX_BODY_CHARS and len(row.body_html) <= mailer.MAX_BODY_CHARS


async def test_a_failed_send_is_retried_with_backoff_then_given_up(session):
    await enqueue_test_email(session, "a@example.com")
    await session.commit()
    down = http(500)
    sent, failed = await deliver_pending_emails(session, settings=RESEND, now=NOW, transport=down)
    assert (sent, failed) == (0, 1)
    row = (await session.execute(select(EmailOutbox))).scalar_one()
    assert row.status == "failed" and row.attempts == 1 and "HTTP 500" in row.last_error
    assert NOW + timedelta(minutes=1) <= row.next_attempt_at <= NOW + timedelta(minutes=1, seconds=13)
    # not due yet: nothing is tried
    assert await deliver_pending_emails(session, settings=RESEND, now=NOW + timedelta(seconds=30), transport=down) == (0, 0)
    row.attempts = MAX_ATTEMPTS - 1
    await session.commit()
    await deliver_pending_emails(session, settings=RESEND, now=NOW + timedelta(hours=7), transport=down)
    await session.refresh(row)
    assert row.status == "given_up" and row.attempts == MAX_ATTEMPTS


async def test_a_refused_address_is_given_up_and_never_mailed_digests(session):
    smtp = Settings(email_provider="smtp", smtp_host="s.example", email_from="hello@mail.example", secret_key=KEY)
    await enqueue_test_email(session, "gone@example.com")
    await session.commit()
    FakeSMTP.fail = smtplib.SMTPRecipientsRefused({"gone@example.com": (550, b"no")})
    await deliver_pending_emails(session, settings=smtp, now=NOW, smtp_factory=FakeSMTP)
    assert (await session.execute(select(EmailOutbox.status))).scalar_one() == "given_up"
    assert await mailer.is_suppressed(session, "gone@example.com", "digest")
    assert not await mailer.is_suppressed(session, "gone@example.com", "transactional")


async def test_daily_total_limit(session):
    settings = Settings(email_provider="log", email_daily_limit=2, email_per_recipient_daily=5, secret_key=KEY)
    for i in range(4):
        await enqueue_email(session, "x", f"u{i}@example.com", "s", "t")
    await session.commit()
    assert await deliver_pending_emails(session, settings=settings, now=NOW) == (2, 0)
    assert await session.scalar(select(func.count()).select_from(EmailOutbox).where(EmailOutbox.status == "pending")) == 2
    assert await deliver_pending_emails(session, settings=settings, now=NOW) == (0, 0)  # used up today
    assert await deliver_pending_emails(session, settings=settings, now=NOW + timedelta(days=1)) == (2, 0)  # tomorrow they go


async def test_per_recipient_limit_moves_the_rest_to_tomorrow(session):
    settings = Settings(email_provider="log", email_daily_limit=100, email_per_recipient_daily=2, secret_key=KEY)
    for i in range(3):
        await enqueue_email(session, "x", "a@example.com", f"s{i}", "t")
    await enqueue_email(session, "x", "b@example.com", "other", "t")
    await session.commit()
    assert await deliver_pending_emails(session, settings=settings, now=NOW) == (3, 0)  # two to a, one to b
    waiting = (await session.execute(select(EmailOutbox).where(EmailOutbox.status == "pending"))).scalar_one()
    assert waiting.recipient_email == "a@example.com" and waiting.next_attempt_at == datetime.combine(NOW.date() + timedelta(days=1), datetime.min.time(), tzinfo=UTC)


async def test_digest_is_suppressed_for_an_unsubscribed_address_but_transactional_is_not(session):
    await mailer.suppress(session, "a@example.com", "digest")
    await enqueue_email(session, "weekly", "a@example.com", "digest", "t", category="digest")
    await enqueue_email(session, "test", "a@example.com", "test", "t", category="transactional")
    await enqueue_email(session, "alert", "a@example.com", "alert", "t", category="alert")
    await session.commit()
    assert await deliver_pending_emails(session, settings=LOG, now=NOW) == (2, 0)
    statuses = dict((await session.execute(select(EmailOutbox.kind, EmailOutbox.status))).all())
    assert statuses == {"weekly": "suppressed", "test": "sent", "alert": "sent"}


async def test_sent_rows_older_than_30_days_are_purged(session):
    await enqueue_email(session, "old", "a@example.com", "s", "t")
    await enqueue_email(session, "new", "b@example.com", "s", "t")
    await session.commit()
    rows = {r.kind: r for r in (await session.execute(select(EmailOutbox))).scalars()}
    for kind, age in (("old", 31), ("new", 2)):
        rows[kind].status, rows[kind].sent_at = "sent", NOW - timedelta(days=age)
    await session.commit()
    assert await purge_sent_emails(session, now=NOW) == 1
    assert (await session.execute(select(EmailOutbox.kind))).scalar_one() == "new"


# --- Unsubscribe ---------------------------------------------------------------------------------------

def test_unsubscribe_token_valid_expired_and_forged():
    token = make_unsubscribe_token("A@Example.com", "digest", KEY, now=1000)
    assert read_unsubscribe_token(token, KEY, now=2000) == ("a@example.com", "digest")
    assert read_unsubscribe_token(token, KEY, now=1000 + 366 * 86400) is None  # expired
    assert read_unsubscribe_token(token, "z" * 40, now=2000) is None  # another server's key
    payload, mac = token.split(".")
    assert read_unsubscribe_token(payload + "." + mac[:-2] + "AA", KEY, now=2000) is None
    assert read_unsubscribe_token("garbage", KEY) is None
    assert read_unsubscribe_token(make_unsubscribe_token("a@example.com", "everything", KEY, now=1000), KEY, now=2000) is None


async def test_get_does_not_unsubscribe_and_post_does(client, session, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", KEY)
    token = make_unsubscribe_token("ana@example.com", "digest", KEY)
    url = f"/v1/email/unsubscribe/{token}"
    page = await client.get(url)
    assert page.status_code == 200 and "<form" in page.text and "ana@example.com" in page.text
    assert await session.scalar(select(func.count()).select_from(EmailSuppression)) == 0
    done = await client.post(url, content="List-Unsubscribe=One-Click", headers={"content-type": "application/x-www-form-urlencoded"})
    assert done.status_code == 200 and "unsubscribed" in done.text
    assert await mailer.is_suppressed(session, "ana@example.com", "digest")
    assert (await client.post(url)).status_code == 200  # again: same answer, no error
    stranger = make_unsubscribe_token("nobody@example.com", "digest", KEY)
    unknown = await client.post(f"/v1/email/unsubscribe/{stranger}")
    assert unknown.status_code == 200 and unknown.text.replace("nobody", "ana") == done.text  # same page for an unknown address


async def test_a_forged_or_expired_link_changes_nothing(client, session, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", KEY)
    for token in ("forged.token", make_unsubscribe_token("ana@example.com", "digest", KEY, now=1000)):
        assert (await client.get(f"/v1/email/unsubscribe/{token}")).status_code == 400
        assert (await client.post(f"/v1/email/unsubscribe/{token}")).status_code == 400
    assert await session.scalar(select(func.count()).select_from(EmailSuppression)) == 0


# --- Start-up checks -----------------------------------------------------------------------------------

def test_startup_guard_for_email():
    pub = {"public_url": "https://th.example", "secret_key": KEY}
    assert startup_problems(Settings(**pub)) == []  # provider none: fine
    assert startup_problems(Settings(**pub, email_provider="log")) == []
    assert any("EMAIL_PROVIDER must be one of" in p for p in startup_problems(Settings(email_provider="carrier-pigeon")))
    resend = startup_problems(Settings(**pub, email_provider="resend", resend_api_key="k"))
    assert any("EMAIL_FROM" in p for p in resend) and any("EMAIL_POSTAL_ADDRESS" in p for p in resend)
    assert startup_problems(Settings(**pub, email_provider="resend", resend_api_key="k", email_from="a@mail.example",
                                     email_postal_address="1 Road")) == []
    assert any("SMTP_HOST" in p for p in startup_problems(Settings(**pub, email_provider="smtp", email_from="a@mail.example",
                                                                    email_postal_address="1 Road")))


def test_a_send_result_is_small_and_plain():
    assert SendResult("sent") == SendResult("sent", "", False)
