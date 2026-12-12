"""The ORM describes the seven tables from the technical plan (no database needed)."""

from agent_memory.models import Base


def test_the_orm_tables_exist():
    assert set(Base.metadata.tables) == {
        "projects", "jobs", "runs", "recommendations", "outbox", "model_catalog", "alerts", "retests", "provider_keys",
        "users", "flow_events", "model_prices", "usage_limits", "recommendation_summaries", "scheduler_heartbeats",
        "news_items", "task_summaries", "price_versions", "notice_sources", "model_notices", "price_sources", "official_prices",
        "organisations", "memberships", "org_invites", "org_events", "org_notice_acks", "ingest_duplicates",
        "call_groups", "teams", "team_limits", "team_usage_archive",
        "health_pending", "health_daily", "plan_requests",
        # migrations 0050-0057: email, the company tree and privacy, accounts and the plan advisor, join codes
        "email_outbox", "email_suppressions", "org_node_closure", "org_node_roles", "org_privacy_changes", "team_extra_usage",
        "org_accounts", "org_account_nodes", "plan_catalog", "plan_advice_snapshots", "advisor_settings", "advisor_scenarios",
        "join_codes",
        # migrations 0058-0059: daily trends, in-app notification settings, snoozed or muted alerts
        "group_daily_trends", "org_notification_settings", "org_alert_mutes",
        # migration 0060: proven company email domains
        "org_domains",
        # migration 0061: Slack or Teams heads-ups
        "org_chat_channels", "org_chat_posts",
    }


def test_run_id_is_supplied_by_the_sdk_not_the_database():
    col = Base.metadata.tables["runs"].c.run_id
    assert col.primary_key
    assert col.server_default is None  # a retried send must hit the same row


def test_runs_belong_to_a_project_through_a_foreign_key():
    fks = {fk.target_fullname for fk in Base.metadata.tables["runs"].c.project_id.foreign_keys}
    assert fks == {"projects.project_id"}


def test_outbox_has_claim_columns_for_crashed_workers():
    cols = set(Base.metadata.tables["outbox"].c.keys())
    assert {"claimed_at", "updated_at", "retry_count", "last_error"} <= cols


def test_the_ui_columns_are_present():
    assert "outcome_reason" in Base.metadata.tables["runs"].c
    assert "description" in Base.metadata.tables["jobs"].c
