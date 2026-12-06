"""The project's alert webhook address and signing secret: stored encrypted, shown masked.

A Slack or Teams webhook address works like a password (anyone holding it can post to the channel), so it is encrypted at rest like a
provider key. The app writes only the encrypted columns and clears the plaintext ones; reads use the encrypted value and fall back to
the old plaintext column until `scripts/encrypt_webhooks.py --apply` has copied it.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from ..config import get_settings
from ..models import Project
from ..security import decrypt_alert_text, encrypt_alert_text


class WebhookUnreadable(Exception):
    """The stored webhook could not be decrypted (the server's SECRET_KEY changed). Re-save the address to fix it."""


def get_url(project: Project, secret_key: str | None = None) -> str | None:
    key = get_settings().secret_key if secret_key is None else secret_key
    if project.webhook_url_encrypted:
        try:
            return decrypt_alert_text(project.webhook_url_encrypted, key)
        except Exception as exc:
            raise WebhookUnreadable("the saved webhook address cannot be read: save it again in Settings") from exc
    return project.webhook_url


def get_secret(project: Project, secret_key: str | None = None) -> str | None:
    key = get_settings().secret_key if secret_key is None else secret_key
    if project.webhook_secret_encrypted:
        try:
            return decrypt_alert_text(project.webhook_secret_encrypted, key)
        except Exception as exc:
            raise WebhookUnreadable("the saved webhook secret cannot be read: save the address again in Settings") from exc
    return project.webhook_secret


def has_url(project: Project) -> bool:
    return bool(project.webhook_url_encrypted or project.webhook_url)


def set_url(project: Project, url: str | None, secret_key: str | None = None) -> None:
    """Save (or, with None, remove) the address. Only the encrypted column is written; the plaintext one is cleared."""
    key = get_settings().secret_key if secret_key is None else secret_key
    project.webhook_url = None
    project.webhook_url_encrypted = encrypt_alert_text(url, key) if url else None


def set_secret(project: Project, secret: str | None, secret_key: str | None = None) -> None:
    key = get_settings().secret_key if secret_key is None else secret_key
    project.webhook_secret = None
    project.webhook_secret_encrypted = encrypt_alert_text(secret, key) if secret else None


def mask_url(url: str | None) -> str | None:
    """The host and the last four characters, for example `hooks.slack.com/…aB3d`. Never the path that holds the token."""
    if not url:
        return None
    host = urlsplit(url).hostname or "webhook"
    return f"{host}/…{url[-4:]}"


def mask_secret(secret: str | None) -> str | None:
    """`whsec_…` and the last four characters."""
    if not secret:
        return None
    return f"whsec_…{secret[-4:]}"


def masked_host(masked: str | None) -> str | None:
    return masked.split("/", 1)[0] if masked else None
