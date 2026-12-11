"""Build the made-up company "Northwind Labs" and, if you ask, load it into a database. Everything is in plain words.

  python scripts/seed_demo_company.py --dry-run                 # build it in memory and print a summary; saves nothing
  python scripts/seed_demo_company.py --database-url postgresql://user:pass@localhost:5432/name
                                                                # clear the old sample company, then load a fresh one
  python scripts/seed_demo_company.py --seed 7 --dry-run        # another random company, same shape
  python scripts/seed_demo_company.py --salt alice --org-id <uuid> [--owner-user-id <uuid>]
                                                                # a second, independent copy for one person's own account, next to the
                                                                # shared sample (which it never touches); the owner must already exist

Running it again clears and rebuilds ONLY the sample company (its own company row, its made-up people and their projects).
It never adds a model or a price to the shared model list: if a model the sample uses is missing it stops and names it.
It refuses a database that is not on this computer unless you add --i-know-this-is-the-demo-database.
Without --database-url it uses DATABASE_URL from the environment (and, only if that is empty, the .env file).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import uuid
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agent_memory.simulation.demo_company import DEFAULT_SEED, build_demo_company, summary  # noqa: E402

LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def is_local_database(url: str) -> bool:
    return (urlsplit(url).hostname or "").lower() in LOCAL_HOSTS


def describe(info: dict) -> list[str]:
    s = info["stories"]
    lines = [
        f"{info['company']} is a made-up company. Nothing here is real.",
        f"{info['people']} people in {info['departments']} departments, {info['teams']} teams and "
        f"{info['groups']} smaller groups; {info['projects']} projects; {info['accounts']} accounts.",
        f"{info['days']} days of use, {info['first_day']} to {info['last_day']}: {info['events']:,} daily "
        f"records, about ${info['total_list_cost_usd']:,.0f} at public list prices.",
        "List-price cost by department: "
        + ", ".join(f"{k} ${v:,.0f}" for k, v in info["list_cost_by_department_usd"].items()) + ".",
        "",
        "Stories planted for the demo:",
        f"  - Team over its weekly limit: {s['team_over_limit']['team_id']}.",
        f"  - Plan too big: {s['plan_too_big']['account_id']} (seat fees ${s['plan_too_big']['fee_per_month_usd']:,.0f} "
        f"a month; the same use at list price is about "
        f"${s['plan_too_big']['api_equivalent_per_month_usd']:,.0f}).",
        f"  - Plan too small: {s['plan_too_small']['account_id']} (use at list price about "
        f"${s['plan_too_small']['api_equivalent_per_month_usd']:,.0f} a month against seat fees of "
        f"${s['plan_too_small']['fee_per_month_usd']:,.0f}).",
        f"  - A spike: {s['spike']['day']} in {s['spike']['project_id']}.",
        f"  - One person dominates a group: {s['heavy_user_group']['group_id']} (no name is shown).",
        f"  - Hidden small groups: {', '.join(s['hidden_groups'])}.",
        f"  - A hidden group inside a shown team: {s['hidden_child_in_shown_parent']['hidden_child_id']} inside "
        f"{s['hidden_child_in_shown_parent']['parent_id']}.",
        f"  - A manager's department with two shown teams and one hidden: "
        f"{s['manager_department']['department_id']}.",
        f"  - Seats cost more than pay-per-use would: {s['subscription_saving']['account_id']} "
        f"(${s['subscription_saving']['fee_per_month_usd']:,.0f} fees against about "
        f"${s['subscription_saving']['api_equivalent_per_month_usd']:,.0f}).",
    ]
    for sv in s["savings"]:
        lines.append(f"  - Cheaper model: {sv['project_id']} from {sv['from_model']} to {sv['to_model']}, "
                     f"about ${sv['list_price_saving_per_30_days_usd']:,.0f} per 30 days at list price.")
    return lines


async def _load(url: str, company, org_id: uuid.UUID, owner_user_id: uuid.UUID | None = None) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from agent_memory.config import normalize_database_url
    from agent_memory.simulation.demo_loader import DemoLoadRefused, attach_owner, load_demo_company

    engine = create_async_engine(normalize_database_url(url))
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            await load_demo_company(session, company, org_id=org_id, say=print)
            if owner_user_id is not None:
                await attach_owner(session, org_id, owner_user_id, "admin")
                print(f"  Attached {owner_user_id} as an admin of this copy.")
    except DemoLoadRefused as exc:
        print(f"Stopped. {exc}")
        raise SystemExit(1) from exc
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the made-up company, and load it into a database if you give one.")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED, help="same number, same company")
    ap.add_argument("--dry-run", action="store_true", help="only build it in memory and print a summary; save nothing")
    ap.add_argument("--database-url", default="", help="the database to load into (default: DATABASE_URL)")
    ap.add_argument("--i-know-this-is-the-demo-database", action="store_true", dest="confirmed",
                    help="needed to load into a database that is not on this computer")
    ap.add_argument("--salt", default=None, help="build an independent copy that can live next to the shared sample (needs --org-id)")
    ap.add_argument("--org-id", default="", help="the company id to load under (required with --salt; must differ from the shared sample's)")
    ap.add_argument("--owner-user-id", default="", help="id of an existing user to attach as admin of the copy (never creates users)")
    args = ap.parse_args(argv)
    org_arg = None
    if args.salt is not None or args.org_id:
        if args.salt is None or not args.salt.strip() or not args.org_id:
            print("Use --salt and --org-id together (a copy needs both a salt and its own company id).")
            return 2
        try:
            org_arg = uuid.UUID(args.org_id)
            owner = uuid.UUID(args.owner_user_id) if args.owner_user_id else None
        except ValueError:
            print("--org-id and --owner-user-id must be ids (letters, digits and dashes, like 123e4567-e89b-12d3-a456-426614174000).")
            return 2
    else:
        owner = None
        if args.owner_user_id:
            print("--owner-user-id only works with --salt and --org-id.")
            return 2
    company = build_demo_company(seed=args.seed, today=date.today(), salt=args.salt)
    print("\n".join(describe(summary(company))))
    if args.dry_run:
        print("\nNothing was saved (dry run).")
        return 0

    url = args.database_url or os.environ.get("DATABASE_URL", "")
    if not url:
        from agent_memory.config import load_dotenv_file
        load_dotenv_file()
        url = os.environ.get("DATABASE_URL", "")
    if not url:
        print("\nNo database was given, so nothing was saved. Add --database-url, or use --dry-run to only see the summary.")
        return 2
    if not is_local_database(url) and not args.confirmed:
        print("\nStopped. That database is not on this computer. If it really is the database made only for the sample company, "
              "run again with --i-know-this-is-the-demo-database. Nothing was changed.")
        return 2
    from agent_memory.config import get_settings
    from agent_memory.simulation.demo_loader import DEMO_ORG_ID
    org_text = get_settings().demo_org_id
    shared = uuid.UUID(org_text) if org_text else DEMO_ORG_ID
    if org_arg is not None and org_arg in (shared, DEMO_ORG_ID):
        print("\nStopped. That --org-id is the shared sample company's own id; a copy needs a different one. Nothing was changed.")
        return 2
    print("\nLoading the sample company into the database. This takes a few minutes.\n")
    asyncio.run(_load(url, company, org_arg or shared, owner))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
