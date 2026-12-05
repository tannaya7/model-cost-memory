"""Load the dated default plan catalog (plans_seed.json) into the global rows of plan_catalog (org_id NULL).

Safe to run any number of times: a row is matched on its plan key, so a second run changes nothing but fields the file itself changed.
A plan the file no longer lists is archived (never deleted: accounts may point at it). A company's own rows are never touched.

Only rows we checked carry a price. A row without one must say "type the price" in its label, so the screen asks the admin instead of
showing a made-up number; this loader refuses a file that breaks that rule.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

SEED_PATH = Path(__file__).with_name("plans_seed.json")
TYPE_THE_PRICE = "type the price"
ZERO = "00000000-0000-0000-0000-000000000000"

_UPSERT = text(f"""
INSERT INTO plan_catalog (org_id, plan_key, provider, name, seat_kind, fee_usd_month, fee_note, multiple_of_reference,
                          allowance_usd_month, allowance_source, min_seats, max_seats, source_label, source_url, as_of, label, archived_at)
VALUES (NULL, :plan_key, :provider, :name, :seat_kind, :fee, :fee_note, :multiple, :allowance_month, :allowance_source,
        :min_seats, :max_seats, :source_label, :source_url, :as_of, :label, NULL)
ON CONFLICT (COALESCE(org_id, '{ZERO}'::uuid), plan_key) DO UPDATE SET
    provider = EXCLUDED.provider, name = EXCLUDED.name, seat_kind = EXCLUDED.seat_kind, fee_usd_month = EXCLUDED.fee_usd_month,
    fee_note = EXCLUDED.fee_note, multiple_of_reference = EXCLUDED.multiple_of_reference,
    allowance_usd_month = EXCLUDED.allowance_usd_month, allowance_source = EXCLUDED.allowance_source,
    min_seats = EXCLUDED.min_seats, max_seats = EXCLUDED.max_seats, source_label = EXCLUDED.source_label,
    source_url = EXCLUDED.source_url, as_of = EXCLUDED.as_of, label = EXCLUDED.label, archived_at = NULL
""")


def read_seed(path: Path | None = None) -> list[dict]:
    """The plans in the file, checked. Raises ValueError (in plain words) on a row that breaks the price rule."""
    data = json.loads((path or SEED_PATH).read_text(encoding="utf8"))
    plans = data["plans"]
    keys = [p["plan_id"] for p in plans]
    if len(set(keys)) != len(keys):
        raise ValueError("The plan list names the same plan twice")
    for p in plans:
        if p.get("fee_usd_month") is None and (p.get("label") or "").lower() != TYPE_THE_PRICE:
            raise ValueError(f"{p['plan_id']} has no price, so its label must say \"{TYPE_THE_PRICE}\"")
        if p.get("fee_usd_month") is not None and p.get("label") == TYPE_THE_PRICE:
            raise ValueError(f"{p['plan_id']} has a price but is labelled \"{TYPE_THE_PRICE}\"")
    return plans


async def load_plan_seed(session: AsyncSession, path: Path | None = None, *, commit: bool = True) -> int:
    """Put the file's plans into the global catalog. Returns how many plans the file holds."""
    plans = read_seed(path)
    for p in plans:
        await session.execute(_UPSERT, {
            "plan_key": p["plan_id"], "provider": p["provider"], "name": p["name"], "seat_kind": p["seat_kind"],
            "fee": None if p.get("fee_usd_month") is None else Decimal(str(p["fee_usd_month"])), "fee_note": p.get("fee_note"),
            "multiple": None if p.get("multiple_of_reference") is None else Decimal(str(p["multiple_of_reference"])),
            "allowance_month": None if p.get("allowance_usd_month") is None else Decimal(str(p["allowance_usd_month"])),
            "allowance_source": p.get("allowance_source") or "unknown", "min_seats": p.get("min_seats"), "max_seats": p.get("max_seats"),
            "source_label": p.get("source_label"), "source_url": p.get("source_url"),
            "as_of": date.fromisoformat(p["as_of"]) if p.get("as_of") else None, "label": p.get("label"),
        })
    await session.execute(text("UPDATE plan_catalog SET archived_at = now() WHERE org_id IS NULL AND archived_at IS NULL AND NOT (plan_key = ANY(:keys))"),
                          {"keys": [p["plan_id"] for p in plans]})
    if commit:
        await session.commit()
    return len(plans)
