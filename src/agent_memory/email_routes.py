"""Unsubscribe links in emails. No sign-in: the signed token in the link is the proof.

GET shows a confirmation page and changes nothing (mail scanners and link previews open links). POST does the unsubscribing: the page's
button sends one, and mail programs send one by themselves for the List-Unsubscribe-Post header (RFC 8058 one-click). The answer is the
same for every genuine link, whether or not the address was ever on a list, so it cannot be used to find out who has an account.
"""

from __future__ import annotations

import html

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import get_session
from .mailer import suppress
from .security import read_unsubscribe_token

router = APIRouter(prefix="/v1/email", tags=["email"])

LABELS = {"digest": "weekly summary emails", "alert": "alert emails"}


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    doc = (f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
           f"<meta name=\"robots\" content=\"noindex\"><title>{html.escape(title)}</title></head>"
           f"<body style=\"font-family:system-ui,sans-serif;max-width:32rem;margin:4rem auto;padding:0 1rem\"><h1>{html.escape(title)}</h1>{body}</body></html>")
    return HTMLResponse(doc, status_code=status, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


def _invalid() -> HTMLResponse:
    return _page("This link is not valid", "<p>The link is wrong or too old. Open the settings in TokenHeron to change which emails you get.</p>", 400)


@router.get("/unsubscribe/{token}", response_class=HTMLResponse, include_in_schema=True)
async def unsubscribe_page(token: str) -> HTMLResponse:
    """A confirmation page. Changes nothing."""
    found = read_unsubscribe_token(token, get_settings().secret_key)
    if found is None:
        return _invalid()
    email, category = found
    return _page("Unsubscribe?", f"<p>Stop {LABELS.get(category, 'these emails')} to {html.escape(email)}?</p>"
                 f"<form method=\"post\"><button type=\"submit\">Unsubscribe</button></form>")


@router.post("/unsubscribe/{token}", response_class=HTMLResponse)
async def unsubscribe(token: str, session: AsyncSession = Depends(get_session)) -> HTMLResponse:
    """Unsubscribe the address in the token (also the one-click POST a mail program sends)."""
    found = read_unsubscribe_token(token, get_settings().secret_key)
    if found is None:
        return _invalid()
    email, category = found
    await suppress(session, email, category)
    await session.commit()
    return _page("You are unsubscribed", f"<p>You will not get {LABELS.get(category, 'these emails')} at {html.escape(email)} any more.</p>")
