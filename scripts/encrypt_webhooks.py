"""Lock up the alert webhook addresses and secrets that are still stored as plain text.

  python scripts/encrypt_webhooks.py            # only look: says how many would change, changes nothing
  python scripts/encrypt_webhooks.py --apply    # lock them up (encrypt them and clear the plain-text copy)

A Slack or Teams webhook address works like a password, so the server keeps it encrypted. New and edited addresses are encrypted
automatically; this script handles the ones saved before that. It is safe to run again: it only touches projects that still have
a plain-text copy. It never prints an address or a secret, only counts and project names.

Needs DATABASE_URL and SECRET_KEY, from the environment or from .env (use the same SECRET_KEY the server runs with).
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy import select

from agent_memory.alerts.webhook_store import get_secret, get_url
from agent_memory.config import get_settings, load_dotenv_file
from agent_memory.db import dispose_engine, session_factory
from agent_memory.models import Project
from agent_memory.security import encrypt_alert_text


async def run(apply: bool) -> int:
    key = get_settings().secret_key
    if apply and not key:
        print("SECRET_KEY is not set, so nothing can be locked up. Set it to the same value the server uses, then run this again.", file=sys.stderr)
        return 2
    locked = already_ok = 0
    try:
        async with session_factory()() as session:
            rows = (await session.execute(
                select(Project).where((Project.webhook_url.is_not(None)) | (Project.webhook_secret.is_not(None)))
                .order_by(Project.project_id))).scalars().all()
            for p in rows:
                names: list[str] = []
                if p.webhook_url is not None:
                    if not p.webhook_url_encrypted:  # an encrypted copy saved by the app is newer: keep it, just drop the plain text
                        p.webhook_url_encrypted = encrypt_alert_text(p.webhook_url, key)
                    p.webhook_url = None
                    names.append("address")
                if p.webhook_secret is not None:
                    if not p.webhook_secret_encrypted:
                        p.webhook_secret_encrypted = encrypt_alert_text(p.webhook_secret, key)
                    p.webhook_secret = None
                    names.append("secret")
                if apply:
                    print(f"  {p.project_id}: locked up the webhook {' and '.join(names)}")
                else:
                    print(f"  {p.project_id}: would lock up the webhook {' and '.join(names)}")
                locked += 1
            if apply:
                await session.flush()
                for p in rows:  # check each one reads back before saving anything
                    get_url(p, key), get_secret(p, key)
                await session.commit()
            else:
                await session.rollback()
            already_ok = len((await session.execute(
                select(Project.project_id).where(Project.webhook_url_encrypted.is_not(None)))).scalars().all())
    except Exception as exc:
        print(f"Could not finish ({type(exc).__name__}). Nothing was changed. Check that DATABASE_URL and SECRET_KEY are set, then run this again.", file=sys.stderr)
        return 1
    finally:
        await dispose_engine()
    if apply:
        print(f"Done. Locked up {locked} project(s). {already_ok} project(s) now keep their webhook address encrypted.")
    elif locked:
        print(f"{locked} project(s) still keep a webhook as plain text. Nothing was changed. To lock them up, run: python scripts/encrypt_webhooks.py --apply")
    else:
        print("Nothing to do: no webhook is stored as plain text.")
    return 0


if __name__ == "__main__":
    load_dotenv_file()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="really change the database (without this, it only shows what it would do)")
    sys.exit(asyncio.run(run(parser.parse_args().apply)))
