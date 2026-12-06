"""Scheduler process: runs the maintenance jobs on a timer (APScheduler, one instance by design).

  outbox-janitor   every minute   hands back stuck outbox rows, purges old finished ones
  decay            every hour     rescoring runs and archiving the ones that have faded
  consolidation    every 15 min   stores each changed verdict, superseding the previous one
  regression       every 15 min   version regressions and silent drops; raises alerts
  alert-delivery   every minute   posts due alerts to project webhooks, with backoff
  email-delivery   every minute   sends due emails from the outbox, with backoff and daily limits (mailer.py); nothing while EMAIL_PROVIDER=none
  retests          every 30 s     runs queued re-tests (budget and monthly cap checked before each call)
  retest-unsure    every hour     queues a re-test when the engine is unsure about a cheaper model
  catalog-sync     daily, and once directly at start   refreshes prices, statuses and shutdown dates; alerts
                                  for recommended models that were deprecated or retired, and
                                  re-tests for new models cheaper than what a job uses now
  news             every hour     fetches the AI news feeds (news/); the web app can ask sooner
  token-burst      every hour     alerts when the last hour's tokens are far above the usual hour (alerts/watch.py)
  budget-alerts    daily          soft alerts at 85% and 95% of the monthly budget, and when projected over it
  model-notices daily        reads the providers' own deprecation and pricing pages; tells projects about notices for models they use
  retirement-alerts daily         alerts when a model a project ran lately is retired or about to be
  retention        daily          also purges sent emails older than 30 days; clears the prompt, answer, tool calls and answer key of runs older
                                  than their project's retention (retention.py)

Every job leaves a heartbeat (heartbeat.py): GET /healthz/scheduler answers 503 when one is overdue,
and OPERATOR_WEBHOOK_URL, when set, hears about each failure.

Only one scheduler runs jobs at a time: it holds a Postgres advisory lock (become_leader); a second
one waits as a standby.

Run it with:  python -m agent_memory.scheduler
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from .alerts.notifier import deliver_pending
from .alerts.service import catalog_alerts
from .alerts.watch import check_budgets, check_call_outliers, check_limit_alerts, check_retirements, check_trial_budgets, check_token_bursts
from .catalog.official import sync_official_prices
from .notices.service import check_notices, sync_sources
from .catalog.sync import fetch_price_list, sync_catalog
from .config import Settings, check_startup, get_settings, load_dotenv_file, normalize_database_url
from .heartbeat import LEADER, record, tracked
from .logging_config import configure_logging
from .mailer import deliver_pending_emails, purge_sent_emails
from .pipeline.consolidation import consolidate_all
from .pipeline.decay import recompute
from .pipeline.janitor import run_janitor
from .pipeline.regression import sweep_all
from .news.service import refresh as news_refresh
from .retention import clear_old_content, purge_group_keys
from .retest.runner import run_queued, start_for_new_models, start_when_unsure

log = logging.getLogger("agent_memory.scheduler")


async def run_decay(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> None:
    async with sessions() as session:
        await recompute(session, settings=settings or get_settings())


async def run_consolidation(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> None:
    async with sessions() as session:
        await consolidate_all(session, settings=settings or get_settings())


async def run_regression_sweep(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> None:
    async with sessions() as session:
        await sweep_all(session, settings=settings or get_settings())


async def run_alert_delivery(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> None:
    async with sessions() as session:
        await deliver_pending(session)


async def run_email_delivery(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> None:
    async with sessions() as session:
        await deliver_pending_emails(session, settings=settings or get_settings())


async def run_retests(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> None:
    await run_queued(sessions, settings=settings or get_settings())


async def run_retest_unsure(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> None:
    async with sessions() as session:
        await start_when_unsure(session, settings=settings or get_settings())


async def run_retention(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> int:
    async with sessions() as session:
        cleared = await clear_old_content(session)
        await purge_group_keys(session)  # fingerprints of groups nobody named, unseen for 90 days
        await purge_sent_emails(session)  # sent emails older than 30 days
        return cleared


async def run_token_bursts(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> int:
    async with sessions() as session:
        return len(await check_token_bursts(session))


async def run_call_outliers(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> int:
    async with sessions() as session:
        return len(await check_call_outliers(session))


async def run_limit_alerts(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> int:
    async with sessions() as session:
        return len(await check_limit_alerts(session))


async def run_budget_alerts(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> int:
    async with sessions() as session:
        return len(await check_budgets(session)) + len(await check_trial_budgets(session))


async def run_model_notices(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> int:
    """Read the providers' own deprecation and pricing pages, then tell projects about notices for models they use.
    Information only: the pricing pages only feed the "as the maker states it" label beside the catalog's price."""
    settings = settings or get_settings()
    if not settings.model_notices_enabled:
        return 0
    async with sessions() as session:
        await sync_sources(session)
        await sync_official_prices(session)
        return len(await check_notices(session))


async def run_retirement_alerts(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> int:
    async with sessions() as session:
        return len(await check_retirements(session))


async def run_news(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> bool:
    return (await news_refresh(sessions)).refreshed  # False only when every feed failed


async def run_catalog_sync(
    sessions: async_sessionmaker[AsyncSession],
    settings: Settings | None = None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bool:
    """Refresh the catalog. If the public list cannot be fetched the last known statuses are kept."""
    settings = settings or get_settings()
    try:
        data = await fetch_price_list(settings.catalog_source_url, transport=transport)
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("catalog sync skipped: could not fetch the price list (%s); keeping the last known statuses", exc)
        return False
    async with sessions() as session:
        result = await sync_catalog(session, data)
        if result.status_changes:
            await catalog_alerts(session, result.status_changes, now=datetime.now(UTC))
            await session.commit()
        if result.added_models:
            await start_for_new_models(session, result.added_models, settings=settings)
    return True


async def run_chat_alerts(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> int:
    from .auth.portal_chat_alerts import run_chat_alerts as run
    return await run(sessions, settings)


async def run_trend_refresh(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> int:
    from .insights.portal_trends import refresh_all
    return await refresh_all(sessions)


def build_scheduler(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> AsyncIOScheduler:
    settings = settings or get_settings()
    scheduler = AsyncIOScheduler()
    common = {"max_instances": 1, "coalesce": True, "replace_existing": True}
    jobs = [
        (run_janitor, {"seconds": 60}, "outbox-janitor"),
        (run_decay, {"hours": 1}, "decay"),
        (run_consolidation, {"minutes": 15}, "consolidation"),
        (run_regression_sweep, {"minutes": 15}, "regression"),
        (run_alert_delivery, {"seconds": 60}, "alert-delivery"),
        (run_email_delivery, {"seconds": 60}, "email-delivery"),
        (run_retests, {"seconds": 30}, "retests"),
        (run_retest_unsure, {"hours": 1}, "retest-unsure"),
        (run_news, {"hours": 1}, "news"),
        (run_token_bursts, {"hours": 1}, "token-burst"),
        (run_limit_alerts, {"hours": 1}, "limit-alerts"),
        (run_call_outliers, {"hours": 1}, "call-outliers"),
        (run_trend_refresh, {"hours": 1}, "trend-refresh"),
        (run_chat_alerts, {"minutes": 5}, "chat-alerts"),
    ]
    for fn, every, job_id in jobs:
        scheduler.add_job(tracked(job_id, fn), "interval", **every, args=[sessions, settings], id=job_id, **common)
    scheduler.add_job(tracked("catalog-sync", run_catalog_sync), "cron", hour=3, minute=30,
                      args=[sessions, settings], id="catalog-sync", **common)
    scheduler.add_job(tracked("retention", run_retention), "cron", hour=4, minute=0,
                      args=[sessions, settings], id="retention", **common)
    # Hourly, not daily: a threshold crossed at 06:00 is noticed within the hour. Each alert still fires once (deduped).
    scheduler.add_job(tracked("budget-alerts", run_budget_alerts), "interval", hours=1,
                      args=[sessions, settings], id="budget-alerts", **common)
    scheduler.add_job(tracked("model-notices", run_model_notices), "cron", hour=5, minute=15,
                      args=[sessions, settings], id="model-notices", **common)
    scheduler.add_job(tracked("retirement-alerts", run_retirement_alerts), "cron", hour=5, minute=30,
                      args=[sessions, settings], id="retirement-alerts", **common)
    return scheduler


LEADER_LOCK = "mcm:scheduler"
STANDBY_CHECK_SECONDS = 30


async def become_leader(engine: AsyncEngine, *, wait: bool = True) -> AsyncConnection | None:
    """Take the scheduler lock: a Postgres advisory lock held on its own connection for the life of the
    process. Only the holder runs jobs, so a second scheduler started by mistake can never double a
    re-test's spend. A standby checks every STANDBY_CHECK_SECONDS and takes over if the leader dies (its
    connection drops and Postgres releases the lock). Returns the connection holding the lock, or None
    when `wait` is False and another process holds it."""
    while True:
        conn = await engine.connect()
        got = (await conn.execute(text("SELECT pg_try_advisory_lock(hashtext(:k))"), {"k": LEADER_LOCK})).scalar()
        if got:
            await conn.commit()  # keep the connection idle; the lock belongs to the session, not a transaction
            return conn
        await conn.close()
        if not wait:
            return None
        log.info("another scheduler is running; standing by")
        await asyncio.sleep(STANDBY_CHECK_SECONDS)


async def _main() -> None:
    from .db import dispose_engine, session_factory

    load_dotenv_file()
    configure_logging()
    settings = get_settings()
    check_startup(settings)  # the scheduler makes the outbound calls, so it refuses unsafe settings too
    lock_engine = create_async_engine(normalize_database_url(settings.database_url), poolclass=NullPool)
    leader = await become_leader(lock_engine)
    sessions = session_factory()
    await record(sessions, LEADER)  # overdue checks count from now, not from a previous leader's last run
    # Prices first, called directly: as a one-off scheduled job it could be dropped as a misfire if
    # start-up took a moment, leaving a fresh server without prices.
    await tracked("catalog-sync", run_catalog_sync)(sessions, settings)
    scheduler = build_scheduler(sessions, settings)
    scheduler.start()
    log.info("scheduler started with jobs: %s", [j.id for j in scheduler.get_jobs()])
    try:
        await asyncio.Event().wait()  # run until interrupted
    finally:
        scheduler.shutdown(wait=False)
        await leader.close()
        await lock_engine.dispose()
        await dispose_engine()


if __name__ == "__main__":
    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        pass
