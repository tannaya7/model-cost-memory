"""Project API keys: generation, hashing and reading them from a request.

A key is shown once, when the project is created, and only its SHA-256 hash is stored. Keys are
long random strings, so a plain fast hash is enough (there is nothing to brute-force).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

KEY_PREFIX = "th_live_"


def generate_key() -> str:
    """A new project key, for example `th_live_pT3k...`."""
    return KEY_PREFIX + secrets.token_urlsafe(24)


def generate_webhook_secret() -> str:
    """The shared secret a project's webhook payloads are signed with (HMAC-SHA256)."""
    return "whsec_" + secrets.token_urlsafe(24)


class SecretKeyMissing(RuntimeError):
    """The server has no SECRET_KEY, so it cannot store or read customer provider keys."""


def derive(secret_key: str, purpose: str) -> bytes:
    """A 32-byte key for one purpose, from SECRET_KEY (HMAC-SHA256 keyed by the secret, with the purpose
    as the message). The cookie signer and the provider-key cipher get different keys, so neither
    use can reveal or forge the other's."""
    return hmac.new(secret_key.encode(), purpose.encode(), hashlib.sha256).digest()


# Used only when the server has no SECRET_KEY (a laptop): hashes then stay stable between restarts but are guessable, because this
# string is public. A real server has a SECRET_KEY, and the product refuses to start in production without one.
NO_SECRET_PROMPT_KEY = "development only: SECRET_KEY is not set"


def prompt_hash_key(project_id: str, secret_key: str) -> bytes:
    """The key that makes one project's prompt hashes its own: another project, or anyone without the server's secret, cannot
    recompute or compare them."""
    return derive(secret_key or NO_SECRET_PROMPT_KEY, f"prompt-hash/v2/{project_id}")


def keyed_prompt_hash(project_id: str, plain_sha256_hex: str, secret_key: str) -> str:
    """HMAC-SHA256 of a prompt's plain SHA-256, under this project's key. It is built from the plain hash on purpose: a row stored
    before keying (which kept only the plain hash, its text possibly long deleted) converts to exactly the value a new call with
    the same prompt gets, so every match survives the change."""
    return hmac.new(prompt_hash_key(project_id, secret_key), plain_sha256_hex.encode(), hashlib.sha256).hexdigest()


GROUP_KEY_ID = "v1"  # which derivation keyed a stored group fingerprint; kept beside it so a key change can tell old from new


def group_fp_key(project_id: str, secret_key: str) -> bytes:
    """The key that makes one project's group fingerprints its own (see keyed_group_hash)."""
    return derive(secret_key or NO_SECRET_PROMPT_KEY, f"group-fp/{project_id}")


def keyed_group_hash(project_id: str, client_sha256_hex: str, secret_key: str) -> str:
    """HMAC-SHA256 of the client's fingerprint of the developer's fixed instruction text, under this project's key. What the server
    stores is never the value the client sent, so a leaked row cannot be compared with another project's, or guessed from a
    list of known prompts without the server's secret."""
    return hmac.new(group_fp_key(project_id, secret_key), client_sha256_hex.lower().encode(), hashlib.sha256).hexdigest()


def session_secret(secret_key: str) -> str:
    """The key that signs sign-in cookies."""
    return base64.urlsafe_b64encode(derive(secret_key, "mcm session cookie v1")).decode()


def _fernet(secret_key: str):
    """Encrypts with the provider-key key. Also reads keys stored before the keys were separated
    (encrypted with SHA-256 of SECRET_KEY itself); they are re-encrypted the next time they are saved."""
    from cryptography.fernet import Fernet, MultiFernet

    if not secret_key:
        raise SecretKeyMissing("set SECRET_KEY on the server to store provider keys")
    current = Fernet(base64.urlsafe_b64encode(derive(secret_key, "mcm provider keys v1")))
    legacy = Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret_key.encode()).digest()))
    return MultiFernet([current, legacy])


def encrypt(text: str, secret_key: str) -> str:
    """Encrypt a customer's provider key at rest (Fernet: AES-128-CBC with an HMAC)."""
    return _fernet(secret_key).encrypt(text.encode()).decode()


def decrypt(token: str, secret_key: str) -> str:
    return _fernet(secret_key).decrypt(token.encode()).decode()


def _alert_fernet(secret_key: str):
    """Encrypts the alert webhook address and its signing secret. Its key is separate from the provider-key key (the purpose label
    differs), so changing or leaking one use does not touch the other. With no SECRET_KEY (a laptop) the public development key is used,
    as for prompt hashes: a real server always has a SECRET_KEY."""
    from cryptography.fernet import Fernet

    return Fernet(base64.urlsafe_b64encode(derive(secret_key or NO_SECRET_PROMPT_KEY, "mcm alert channels v1")))


def encrypt_alert_text(text: str, secret_key: str) -> str:
    return _alert_fernet(secret_key).encrypt(text.encode()).decode()


def decrypt_alert_text(token: str, secret_key: str) -> str:
    return _alert_fernet(secret_key).decrypt(token.encode()).decode()


def _invite_fernet(secret_key: str):
    """Encrypts an invite token so an admin can be shown the link again. Its own purpose label keeps it apart from the provider-key
    and alert keys. With no SECRET_KEY (a laptop) the public development key is used, as for prompt hashes."""
    from cryptography.fernet import Fernet

    return Fernet(base64.urlsafe_b64encode(derive(secret_key or NO_SECRET_PROMPT_KEY, "mcm invite links v1")))


def encrypt_invite_token(token: str, secret_key: str) -> str:
    return _invite_fernet(secret_key).encrypt(token.encode()).decode()


def decrypt_invite_token(blob: str, secret_key: str) -> str:
    return _invite_fernet(secret_key).decrypt(blob.encode()).decode()


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf8")).hexdigest()


def extract_key(x_api_key: str | None, authorization: str | None) -> str | None:
    """Read the key from `X-API-Key`, or from `Authorization: Bearer <key>`."""
    if x_api_key and x_api_key.strip():
        return x_api_key.strip()
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            return value.strip()
    return None


UNSUBSCRIBE_VALID_SECONDS = 365 * 24 * 3600  # an unsubscribe link in an old email must keep working for a year
UNSUBSCRIBE_CATEGORIES = ("digest", "alert")


def _unsubscribe_mac(secret_key: str, payload: str) -> str:
    key = derive(secret_key or NO_SECRET_PROMPT_KEY, "mcm email unsubscribe v1")
    return base64.urlsafe_b64encode(hmac.new(key, payload.encode(), hashlib.sha256).digest()).decode().rstrip("=")


def make_unsubscribe_token(email: str, category: str, secret_key: str, *, now: float | None = None,
                           valid_seconds: int = UNSUBSCRIBE_VALID_SECONDS) -> str:
    """A signed, expiring link token for one address and one kind of mail: "<payload>.<signature>". It is signed (HMAC-SHA256 under a
    key derived from SECRET_KEY for this one purpose), not secret: it holds the address it unsubscribes, so anyone holding the link
    can do only that one thing."""
    import json
    import time

    expires = int((time.time() if now is None else now) + valid_seconds)
    raw = json.dumps({"e": email.strip().lower(), "c": category, "x": expires}, separators=(",", ":")).encode()
    payload = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return f"{payload}.{_unsubscribe_mac(secret_key, payload)}"


def read_unsubscribe_token(token: str, secret_key: str, *, now: float | None = None) -> tuple[str, str] | None:
    """(email, category) when the token is genuine and not expired; None for anything else (forged, edited, expired, malformed).
    The signature is checked in constant time before the payload is read."""
    import json
    import time

    if not isinstance(token, str) or len(token) > 1000 or token.count(".") != 1:
        return None
    payload, mac = token.split(".")
    if not hmac.compare_digest(_unsubscribe_mac(secret_key, payload), mac):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        email, category, expires = data["e"], data["c"], int(data["x"])
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(email, str) or category not in UNSUBSCRIBE_CATEGORIES or (time.time() if now is None else now) > expires:
        return None
    return email, category
