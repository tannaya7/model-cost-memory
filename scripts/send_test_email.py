"""Operator script: queue a test email, to check that email is set up.

  python scripts/send_test_email.py you@example.com

The message goes into the outbox; the scheduler sends it within a minute (EMAIL_PROVIDER must be smtp, resend or log).
Reads DATABASE_URL and the email settings from the environment or from .env.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from agent_memory.config import get_settings, load_dotenv_file
from agent_memory.db import dispose_engine, session_factory
from agent_memory.mailer import clean_address, enqueue_test_email


async def main(address: str) -> int:
    if clean_address(address) is None:
        print(f"'{address}' is not an email address.", file=sys.stderr)
        return 1
    settings = get_settings()
    try:
        async with session_factory()() as session:
            queued = await enqueue_test_email(session, address)
            await session.commit()
    finally:
        await dispose_engine()
    print(f"Queued a test email to {address}." if queued else "Not queued.")
    if settings.email_provider == "none":
        print("EMAIL_PROVIDER is none, so nothing will be sent until you set it (see .env.example).")
    return 0 if queued else 1


if __name__ == "__main__":
    load_dotenv_file()
    parser = argparse.ArgumentParser(description="Queue a test email.")
    parser.add_argument("address")
    sys.exit(asyncio.run(main(parser.parse_args().address)))
