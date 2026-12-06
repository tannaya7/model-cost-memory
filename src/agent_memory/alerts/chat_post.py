"""Post a short heads-up to a company's Slack or Microsoft Teams channel through an incoming webhook.

The address is a secret (anyone holding it can post), so it is checked against a strict allow-list before it is saved or used, and it is
never logged or returned. Only these shapes are accepted: Slack `https://hooks.slack.com/services/...`; Teams
`https://<name>.webhook.office.com/...` and the workflows style `https://<name>.logic.azure.com/workflows/...`. https only, the default
port, no sign-in part, no IP addresses. Redirects are never followed, the wait is short and the body is small. The HTTP transport is
injectable so tests never touch the network."""

from __future__ import annotations

import ipaddress
import logging
import re
from urllib.parse import urlsplit

import httpx

MAX_URL_CHARS = 600
TIMEOUT_SECONDS = 5.0
MAX_TEXT_CHARS = 400
_SEG = re.compile(r"^[A-Za-z0-9_\-.@]+$")


class _HideWebhookAddresses(logging.Filter):
    """httpx logs every request URL at INFO. A webhook address is a secret, so those lines are dropped before any handler sees them."""

    MARKERS = ("hooks.slack.com", ".webhook.office.com", ".logic.azure.com")

    def filter(self, record: logging.LogRecord) -> bool:
        text = record.getMessage()
        return not any(m in text for m in self.MARKERS)


for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).addFilter(_HideWebhookAddresses())


class BadAddress(ValueError):
    """The address is not an allowed Slack or Teams incoming-webhook address. The message is plain words for the settings card."""


def check_address(url: str) -> str:
    """Return 'slack' or 'teams' for an allowed address, else raise BadAddress."""
    url = (url or "").strip()
    if not url or len(url) > MAX_URL_CHARS:
        raise BadAddress("Paste the incoming-webhook address from Slack or Teams.")
    try:
        p = urlsplit(url)
        port = p.port
    except ValueError:
        raise BadAddress("That does not look like a web address.") from None
    host = (p.hostname or "").lower()
    if p.scheme != "https" or p.username or p.password or port not in (None, 443):
        raise BadAddress("The address must start with https:// and have no sign-in part or port.")
    try:
        ipaddress.ip_address(host)
        raise BadAddress("Use the address Slack or Teams gave you, not a number address.")
    except ValueError:
        pass
    if p.fragment:
        raise BadAddress("The address has an unexpected ending.")
    segs = [s for s in p.path.split("/") if s]
    if not segs or not all(_SEG.match(s) for s in segs) or ".." in segs:
        raise BadAddress("That address has an unexpected shape.")
    if host == "hooks.slack.com" and len(segs) == 4 and segs[0] == "services" and p.path.startswith("/services/"):
        return "slack"
    if host == "hooks.slack.com":
        raise BadAddress("A Slack address looks like https://hooks.slack.com/services/T.../B.../...")
    if host.endswith(".webhook.office.com") and len(host) > len(".webhook.office.com") and "." not in host[: -len(".webhook.office.com")] and segs[0].startswith("webhook"):
        return "teams"
    if host.endswith(".logic.azure.com") and len(host) > len(".logic.azure.com") and segs[0] == "workflows":
        return "teams"
    raise BadAddress("Only Slack (hooks.slack.com) and Microsoft Teams (webhook.office.com or logic.azure.com) addresses are allowed.")


def clean(text: str) -> str:
    """Plain text only: no mentions, links or markup a group name could smuggle in, and a length cap."""
    text = (text or "").replace("&", " and ")
    text = re.sub(r"[<>@`*_~|\\[\]]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_TEXT_CHARS]


async def post(url: str, text: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Send one message. Raises ChatPostFailed with plain words (never the address) when it does not go through."""
    try:
        check_address(url)
    except BadAddress as exc:
        raise ChatPostFailed(str(exc)) from None
    try:
        async with httpx.AsyncClient(follow_redirects=False, timeout=TIMEOUT_SECONDS, transport=transport) as c:
            r = await c.post(url, json={"text": clean(text)})
    except httpx.TimeoutException:
        raise ChatPostFailed("The channel did not answer in time.") from None
    except httpx.HTTPError:
        raise ChatPostFailed("Could not reach the channel.") from None
    if 300 <= r.status_code < 400:
        raise ChatPostFailed("The address sent us somewhere else, which is not allowed. Check the address.")
    if r.status_code in (400, 403, 404, 410):
        raise ChatPostFailed("Slack or Teams refused the address. It may have been removed: paste a new one.")
    if r.status_code == 429:
        raise ChatPostFailed("Slack or Teams asked us to slow down. We will try again later.")
    if r.status_code >= 400:
        raise ChatPostFailed(f"Slack or Teams answered with an error ({r.status_code}).")


class ChatPostFailed(Exception):
    """A post did not go through. The message is safe to show: plain words, no address."""
