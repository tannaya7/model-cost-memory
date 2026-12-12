"""Domain models: Project, Job, Run, Recommendation, OutboxRow, CatalogEntry, Alert.

Mirrors the tables in db/schema.sql (and the Alembic baseline migration). A test fails if the
two ever drift apart. SQLAlchemy 2.x typed declarative style.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    REAL,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY as PG_ARRAY
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBEDDING_DIM = 384  # all-MiniLM-L6-v2
NOW = text("now()")
NEW_UUID = text("gen_random_uuid()")
Timestamp = TIMESTAMP(timezone=True)


class Base(DeclarativeBase):
    pass


class User(Base):
    """One Google account. No passwords are stored."""

    __tablename__ = "users"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    google_sub: Mapped[str] = mapped_column(Text, unique=True)  # Google's stable account id
    email: Mapped[str] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)
    picture_url: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    # Which first-visit guides this person has seen: only tour_seen and first_results_seen, as booleans.
    ui_flags: Mapped[dict[str, bool]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # Carried in the sign-in cookie; logout raises it, so a cookie copied earlier stops working (0034).
    session_epoch: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        Index("idx_projects_owner", "owner_user_id"),
        Index("idx_projects_key_hash", "api_key_hash"),
        Index("uq_projects_owner_slug", "owner_user_id", "slug", unique=True,
              postgresql_where=text("owner_user_id IS NOT NULL AND organisation_id IS NULL")),
        Index("uq_projects_ownerless_slug", "slug", unique=True,
              postgresql_where=text("owner_user_id IS NULL AND organisation_id IS NULL")),
        Index("uq_projects_org_slug", "organisation_id", "slug", unique=True, postgresql_where=text("organisation_id IS NOT NULL")),
        Index("idx_projects_org", "organisation_id", postgresql_where=text("organisation_id IS NOT NULL")),
        Index("idx_projects_team", "team_id", postgresql_where=text("team_id IS NOT NULL")),
        Index("idx_projects_contributes", "contributes_to_team_id", postgresql_where=text("contributes_to_team_id IS NOT NULL")),
        Index("uq_projects_seat", "owner_user_id", "seat_org_id", unique=True, postgresql_where=text("kind = 'seat' AND seat_org_id IS NOT NULL")),
        CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$' AND length(slug) BETWEEN 1 AND 40",
                        name="projects_slug_check"),
        CheckConstraint("content_retention_days BETWEEN 1 AND 3650", name="projects_retention_check"),
        CheckConstraint("billing_mode IN ('per_use','subscription','both')", name="projects_billing_mode_check"),
        CheckConstraint("plan IN ('free','pro')", name="projects_plan_check"),
        CheckConstraint("plan_fee_usd_month >= 0 AND plan_fee_usd_month <= 100000", name="projects_plan_fee_check"),
        CheckConstraint("cardinality(budget_alert_levels) <= 6 AND 0 < ALL (budget_alert_levels) AND 100 >= ALL (budget_alert_levels)",
                        name="projects_budget_levels_check"),
        CheckConstraint("monthly_budget_usd IS NULL OR monthly_budget_usd > 0", name="projects_budget_check"),
    )

    project_id: Mapped[str] = mapped_column(Text, primary_key=True)
    # The short readable name in the web address (/p/production). Stable; the API keeps using project_id.
    # Unique per owner (0022). Rows built without one (tests, the operator script) take their own id.
    slug: Mapped[str] = mapped_column(Text, default=lambda ctx: ctx.get_current_parameters()["project_id"])
    api_key_hash: Mapped[str] = mapped_column(Text)  # the key itself is shown once, never stored
    webhook_url: Mapped[str | None] = mapped_column(Text)
    billing_mode: Mapped[str] = mapped_column(Text, server_default=text("'per_use'"))  # (0021)
    # free or pro (0042). Existing rows are pro (grandfathered); the create path sets 'free' for a new project. See entitlements.py.
    plan: Mapped[str] = mapped_column(Text, server_default=text("'pro'"))
    plan_fee_usd_month: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))  # what they pay a month; input to an estimate (0041)
    plan_notice: Mapped[str | None] = mapped_column(Text)  # 'pro' or 'free' until the owner has seen that the plan changed (0047)
    otlp_first_event_at: Mapped[datetime | None] = mapped_column(Timestamp)  # a flat-plan tool first / last sent telemetry (0045)
    otlp_last_event_at: Mapped[datetime | None] = mapped_column(Timestamp)
    # Off unless an admin turns it on: automatic paid replays (a new model appears, the engine is unsure, a key is first added) (0032)
    auto_retests: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Budget alerts (0025). Always shown in the app; sent to the webhook only when budget_alert_webhook is on.
    budget_timezone: Mapped[str] = mapped_column(Text, server_default=text("'UTC'"))
    budget_alert_levels: Mapped[list[int]] = mapped_column(ARRAY(Integer), server_default=text("'{85,95}'"))
    budget_alert_projected: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    budget_alert_webhook: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    notice_alert_webhook: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))  # model notices to the webhook (0026): opt in
    # Opt-in (0027): may the computed figures of a recommendation be sent to an outside AI to write its summary.
    ai_summary_consent: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    store_tool_arguments: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))  # opt-in
    retest_monthly_cap_usd: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), server_default=text("10")
    )
    webhook_secret: Mapped[str | None] = mapped_column(Text)  # signs webhook payloads (HMAC-SHA256). Legacy plaintext: the app now writes only the encrypted columns below (0051)
    # The webhook address and signing secret, encrypted (0051). Read them through alerts/webhook_store.py, which falls back to the plaintext columns until they are copied.
    webhook_url_encrypted: Mapped[str | None] = mapped_column(Text)
    webhook_secret_encrypted: Mapped[str | None] = mapped_column(Text)
    retest_allowed: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))  # project-wide switch
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    # The person who made a personal project (organisation_id NULL), or who created a company project: for a company
    # project this is history only and grants nothing; membership decides access (0030).
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id"))
    organisation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"))
    # A company project belongs to one team; a personal project may count its TOTALS toward its owner's team (0044).
    team_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"))
    contributes_to_team_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"))
    name: Mapped[str | None] = mapped_column(Text)  # display name chosen in the web app
    key_prefix: Mapped[str | None] = mapped_column(Text)  # first characters of the live key, for display
    # Days a run keeps its prompt, answer, tool calls and answer key (retention.py; 0015).
    content_retention_days: Mapped[int] = mapped_column(Integer, default=30, server_default=text("30"))  # 30 = privacy.DEFAULT_RETENTION_DAYS; the DB default was 90 until 0051
    # Opt-in: may a few sample prompts be sent to an outside AI service to write a task summary (0019).
    task_summary_consent: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    monthly_budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))  # optional soft budget (0018)
    # May a COMPANY project's key read stored text? Off unless an admin or owner turns it on (0052). Existing company projects are
    # grandfathered: their current key keeps reading until the key is replaced or the setting is switched off.
    text_readable_by_key: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    key_text_grandfathered: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # 'normal', or 'seat': a person's private project made by the join command, counted toward their group only (0054).
    kind: Mapped[str] = mapped_column(Text, server_default=text("'normal'"))
    # The account (something the company pays a provider for) this project bills under (0055).
    account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("org_accounts.account_id"))
    # For a seat project: the company it was made for (0056). Never returned by a company-facing route.
    seat_org_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"))


class ProviderKey(Base):
    """The customer's key for re-tests, asked for when a re-test is first needed. Encrypted."""

    __tablename__ = "provider_keys"

    project_id: Mapped[str] = mapped_column(Text, ForeignKey("projects.project_id"), primary_key=True)
    provider: Mapped[str] = mapped_column(Text)  # matches model_catalog.provider
    base_url: Mapped[str] = mapped_column(Text)  # an OpenAI-compatible endpoint
    key_encrypted: Mapped[str] = mapped_column(Text)
    key_hint: Mapped[str] = mapped_column(Text)  # last four characters
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("project_id", "name"),
        CheckConstraint(
            "check_kind IN ('ANSWER_KEY','TEST_COMMAND','SCHEMA','LATE_LABEL','RULES')",
            name="jobs_check_kind_check",
        ),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    project_id: Mapped[str] = mapped_column(Text, ForeignKey("projects.project_id"))
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    check_kind: Mapped[str] = mapped_column(Text)
    check_config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    check_version: Mapped[int] = mapped_column(Integer, server_default=text("1"))  # raised on every edit of RULES (0043)
    retest_consent: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class CallGroup(Base):
    """A set of calls that share where they came from (call_site) and the keyed fingerprint of the developer's fixed instruction
    text. Calls sit here, outside every task statistic, until a person names the group (0040)."""

    __tablename__ = "call_groups"
    __table_args__ = (
        UniqueConstraint("project_id", "group_key"),
        CheckConstraint("status IN ('candidate','named','ignored','merged')", name="call_groups_status_check"),
        Index("idx_call_groups_project_status", "project_id", "status"),
    )

    group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    project_id: Mapped[str] = mapped_column(Text, ForeignKey("projects.project_id"))
    # HMAC of the client's fingerprint under a per-project key (security.keyed_group_hash). NULL once purged (unseen 90 days, not named).
    group_key: Mapped[str | None] = mapped_column(Text)
    key_id: Mapped[str] = mapped_column(Text, server_default=text("'v1'"))
    call_site: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    first_seen: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    last_seen: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    run_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    sample: Mapped[str | None] = mapped_column(Text)  # at most 500 characters, only when the app chose to send text
    status: Mapped[str] = mapped_column(Text, server_default=text("'candidate'"))
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.job_id"))
    merged_into: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("call_groups.group_id"))


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint("outcome IN ('PASS','FAIL','UNKNOWN')", name="runs_outcome_check"),
        CheckConstraint("run_kind IN ('PRODUCTION','RETEST')", name="runs_run_kind_check"),
        CheckConstraint(
            "price_status IS NULL OR price_status IN ('PRICED','PARTLY_PRICED','CALLER_COST','NO_USAGE',"
            "'UNPRICED_UNKNOWN_MODEL','UNPRICED_NOT_YET_EFFECTIVE','UNPRICED_EXPIRED')",
            name="runs_price_status_check"),
        CheckConstraint(
            "usage_shape IS NULL OR usage_shape IN ('anthropic_messages','openai_responses','openai_chat',"
            "'deepseek_chat','gemini','none')", name="runs_usage_shape_check"),
        CheckConstraint("memory_type IN ('EPISODIC','SEMANTIC')", name="runs_memory_type_check"),
        CheckConstraint(
            "state IN ('CAPTURED','CHECKED','INDEXED','CONSOLIDATED','ARCHIVED','INGESTION_FAILED')",
            name="runs_state_check",
        ),
        Index("idx_runs_job_model", "job_id", "model", "model_version"),
        Index("idx_runs_retest", "retest_id", postgresql_where=text("retest_id IS NOT NULL")),
        Index("idx_runs_job_created", "job_id", text("created_at DESC")),
        Index("idx_runs_prompt_hash", "prompt_hash"),
        Index(
            "idx_runs_embedding", "embedding", postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index(
            "idx_runs_embedding_cache", "project_id", "prompt_hash", "embedding_model",
            postgresql_where=text("embedding IS NOT NULL"),
        ),
        Index("idx_runs_project_trace", "project_id", "trace_id", postgresql_where=text("trace_id IS NOT NULL")),
        Index("idx_runs_project_feature", "project_id", "feature", postgresql_where=text("feature IS NOT NULL")),
        Index("idx_runs_span", "project_id", "trace_id", "span_id", postgresql_where=text("span_id IS NOT NULL")),
        CheckConstraint("job_id IS NOT NULL OR group_id IS NOT NULL", name="runs_job_or_group_check"),
        Index("idx_runs_group", "group_id", postgresql_where=text("group_id IS NOT NULL")),
        Index("idx_runs_content_kept", "created_at", postgresql_where=text("content_removed_at IS NULL")),
    )

    # Supplied by the SDK, so a retried send hits the same row (INSERT ... ON CONFLICT DO NOTHING).
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    # NULL only for a call held in an unnamed group (group_id is then set); naming the group fills it in (0040).
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.job_id"))
    group_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("call_groups.group_id"))
    project_id: Mapped[str] = mapped_column(Text, ForeignKey("projects.project_id"))
    prompt: Mapped[str | None] = mapped_column(Text)  # NULL once cleared by retention (content_removed_at)
    prompt_hash: Mapped[str] = mapped_column(Text)
    # 1 = the plain SHA-256 of the prompt (rows from before 0037, until it ran), 2 = keyed per project (see security.keyed_prompt_hash).
    hash_version: Mapped[int] = mapped_column(SmallInteger, server_default=text("2"))
    model: Mapped[str] = mapped_column(Text)
    model_version: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    effort: Mapped[str | None] = mapped_column(Text)  # reasoning effort the call asked for, e.g. "low" (0013)
    tokens_in: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    tokens_out: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    cache_read_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    cache_write_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))  # NULL = price unknown, never "free"
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    output: Mapped[str | None] = mapped_column(Text)
    tool_calls: Mapped[Any | None] = mapped_column(JSONB)
    outcome: Mapped[str] = mapped_column(Text, server_default=text("'UNKNOWN'"))
    outcome_reason: Mapped[str | None] = mapped_column(Text)
    check_source: Mapped[str | None] = mapped_column(Text)  # CLIENT_RULES or SERVER_RULES for a rule-checked run (0043)
    run_kind: Mapped[str] = mapped_column(Text, server_default=text("'PRODUCTION'"))
    memory_type: Mapped[str] = mapped_column(Text, server_default=text("'EPISODIC'"))
    importance_score: Mapped[float] = mapped_column(REAL, server_default=text("1.0"))
    stability: Mapped[float] = mapped_column(REAL, server_default=text("1.0"))  # days
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))  # set by the sync worker
    embedding_model: Mapped[str | None] = mapped_column(Text)  # which embedder wrote it
    state: Mapped[str] = mapped_column(Text, server_default=text("'CAPTURED'"))
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    invalid_at: Mapped[datetime | None] = mapped_column(Timestamp)
    retest_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("retests.retest_id"))
    expected: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # kept only for jobs with re-test consent
    provider: Mapped[str | None] = mapped_column(Text)  # who served the call; picks the price
    agent: Mapped[str | None] = mapped_column(Text)  # which agent or role made the call (0017)
    # The customer's own feature or workflow label, sent by their app (0038). Optional, not verified, never inferred from text.
    feature: Mapped[str | None] = mapped_column(Text)
    # Quality flags found when the call was recorded (data_quality.py, 0039). NULL = none found (and, for older calls, not checked).
    data_flags: Mapped[list[str] | None] = mapped_column(PG_ARRAY(Text))
    # Health signals (0046): 'something looks off' labels from a tool's telemetry. Display only, never evidence.
    health_flags: Mapped[list[str]] = mapped_column(PG_ARRAY(Text), server_default=text("'{}'"))
    trace_id: Mapped[str | None] = mapped_column(Text)  # shared by every call serving one user task (0017)
    span_id: Mapped[str | None] = mapped_column(Text)  # this call's own id, chosen by the app (0029)
    parent_span_id: Mapped[str | None] = mapped_column(Text)  # the span_id of the call that started this one (0029)
    tools_tokens: Mapped[int | None] = mapped_column(Integer)  # estimate: size of the tool definitions sent (0017)
    tool_call_count: Mapped[int | None] = mapped_column(Integer)  # tool calls in the response (0017)
    # The canonical token ledger (0023). NULL = not reported / unknown, which is different from 0.
    usage_shape: Mapped[str | None] = mapped_column(Text)  # which provider layout was read; 'none' = no usage block
    usage_raw: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # the usage block as numbers only
    reasoning_tokens: Mapped[int | None] = mapped_column(Integer)
    tool_use_input_tokens: Mapped[int | None] = mapped_column(Integer)  # Gemini; not priced
    # Which price priced this run (0024). NULL = recorded before price versions existed.
    price_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("price_versions.version_id"))
    price_status: Mapped[str | None] = mapped_column(Text)
    price_factor: Mapped[Decimal | None] = mapped_column(Numeric(6, 4))  # verified modifier, e.g. 0.5 for batch
    cache_write_1h_tokens: Mapped[int | None] = mapped_column(Integer)  # part of cache_write_tokens kept 1 hour
    # When retention cleared prompt, output, tool_calls, expected and embedding (retention.py; 0015).
    content_removed_at: Mapped[datetime | None] = mapped_column(Timestamp)


class Retest(Base):
    """Replaying sampled past runs on a candidate model, under a budget."""

    __tablename__ = "retests"
    __table_args__ = (
        CheckConstraint("trigger IN ('MANUAL','NEW_MODEL','UNSURE','FIRST_KEY')", name="retests_trigger_check"),
        CheckConstraint(
            "status IN ('QUEUED','RUNNING','DONE','STOPPED_BUDGET','STOPPED_CAP','STOPPED_USER','FAILED')",
            name="retests_status_check",
        ),
        CheckConstraint("budget_usd > 0", name="retests_budget_usd_check"),
        Index("idx_retests_queued", "created_at", postgresql_where=text("status = 'QUEUED'")),
        Index("idx_retests_job", "job_id", text("created_at DESC")),
    )

    retest_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.job_id"))
    project_id: Mapped[str] = mapped_column(Text, ForeignKey("projects.project_id"))
    candidate_model: Mapped[str] = mapped_column(Text)
    trigger: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'QUEUED'"))
    budget_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    spent_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=text("0"))
    runs_planned: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    runs_done: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    passed: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    failed: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    message: Mapped[str | None] = mapped_column(Text)
    stop_requested_at: Mapped[datetime | None] = mapped_column(Timestamp)  # a person pressed Stop (0036)
    # What the person confirmed and what was recorded (0032). Never prompt text.
    confirmation_hash: Mapped[str | None] = mapped_column(Text, unique=True)
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    confirmed_at: Mapped[datetime | None] = mapped_column(Timestamp)
    preview: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    price_basis: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    evaluator: Mapped[str | None] = mapped_column(Text)
    provider_host: Mapped[str | None] = mapped_column(Text)
    sample_run_ids: Mapped[list[str] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    started_at: Mapped[datetime | None] = mapped_column(Timestamp)
    finished_at: Mapped[datetime | None] = mapped_column(Timestamp)


class Recommendation(Base):
    __tablename__ = "recommendations"
    __table_args__ = (
        CheckConstraint(
            "verdict IN ('SWITCH','HOLD','DOWNGRADE','INSUFFICIENT_EVIDENCE')",
            name="recommendations_verdict_check",
        ),
        Index("idx_rec_current", "job_id", postgresql_where=text("invalid_at IS NULL")),
    )

    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID
    )
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.job_id"))
    model: Mapped[str] = mapped_column(Text)
    model_version: Mapped[str] = mapped_column(Text)
    verdict: Mapped[str] = mapped_column(Text)
    weighted_pass_rate: Mapped[float | None] = mapped_column(REAL)
    mean_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    n_runs: Mapped[int] = mapped_column(Integer)
    evidence_weight: Mapped[float] = mapped_column(REAL)  # sum of R(t)
    consolidated_from: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), server_default=text("'{}'")
    )  # the proof
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("recommendations.recommendation_id")
    )
    # NEW_EVIDENCE | MODEL_UPGRADE | EVIDENCE_DECAYED | REGRESSION | MODEL_RETIRED
    supersession_reason: Mapped[str | None] = mapped_column(Text)
    current_model: Mapped[str | None] = mapped_column(Text)  # what production used when this was decided
    memory_type: Mapped[str] = mapped_column(Text, server_default=text("'SEMANTIC'"))
    valid_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    invalid_at: Mapped[datetime | None] = mapped_column(Timestamp)


class OutboxRow(Base):
    __tablename__ = "outbox"
    __table_args__ = (
        CheckConstraint("op IN ('UPSERT','INVALIDATE','RETEST')", name="outbox_op_check"),
        CheckConstraint(
            "status IN ('PENDING','PROCESSING','DONE','FAILED')", name="outbox_status_check"
        ),
        Index("idx_outbox_pending", "status", "created_at", postgresql_where=text("status = 'PENDING'")),
        Index("idx_outbox_stuck", "claimed_at", postgresql_where=text("status = 'PROCESSING'")),
        Index("idx_outbox_done", "updated_at", postgresql_where=text("status = 'DONE'")),
    )

    outbox_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("runs.run_id"))
    op: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, server_default=text("'PENDING'"))
    retry_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    last_error: Mapped[str | None] = mapped_column(Text)
    claimed_at: Mapped[datetime | None] = mapped_column(Timestamp)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class CatalogEntry(Base):
    __tablename__ = "model_catalog"
    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE','DEPRECATED','RETIRED')", name="model_catalog_status_check"),
        CheckConstraint("source IN ('SYNC','MANUAL')", name="model_catalog_source_check"),
    )

    model: Mapped[str] = mapped_column(Text, primary_key=True)
    model_version: Mapped[str] = mapped_column(Text, primary_key=True)
    provider: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'ACTIVE'"))
    shutdown_date: Mapped[date | None] = mapped_column(Date)  # set when DEPRECATED
    price_in_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    price_out_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    source: Mapped[str] = mapped_column(Text, server_default=text("'SYNC'"))
    first_seen_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class ProviderPrice(Base):
    """One provider's price for a model. The catalog has one row per name; this has one per seller."""

    __tablename__ = "model_prices"

    model: Mapped[str] = mapped_column(Text, primary_key=True)
    provider: Mapped[str] = mapped_column(Text, primary_key=True)
    price_in_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    price_out_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    shutdown_date: Mapped[date | None] = mapped_column(Date)  # this provider's own date (0011)
    first_seen_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('VERSION_REGRESSION','SILENT_DROP','MODEL_DEPRECATED','TOKEN_BURST','BUDGET',"
            "'TRIAL_BUDGET','MODEL_RETIRING','MODEL_NOTICE','LIMIT_RISK','CALL_OUTLIER')", name="alerts_kind_check"
        ),
        Index("idx_alerts_open", "job_id", "dedupe_key", unique=True, postgresql_where=text("resolved_at IS NULL")),
        Index("idx_alerts_undelivered", "next_attempt_at", postgresql_where=text("delivered_at IS NULL")),
    )

    alert_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.job_id"))
    kind: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB)  # rates before/after, p-value, run ids
    delivered_at: Mapped[datetime | None] = mapped_column(Timestamp)  # null until the webhook accepts it
    resolved_at: Mapped[datetime | None] = mapped_column(Timestamp)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    dedupe_key: Mapped[str] = mapped_column(Text, server_default=text("''"))  # one open alert per finding
    delivery_attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    next_attempt_at: Mapped[datetime | None] = mapped_column(Timestamp)  # webhook retry with backoff
    last_error: Mapped[str | None] = mapped_column(Text)
    delivery_failed_at: Mapped[datetime | None] = mapped_column(Timestamp)  # gave up after MAX_ATTEMPTS (0014)


class RecommendationSummary(Base):
    """The optional two-sentence summary, written once per verdict (0014). `summary_key` identifies the
    verdict (the job, the summary model and prompt, and what the verdict says), not its exact figures,
    so new runs that leave the verdict unchanged do not pay for another call."""

    __tablename__ = "recommendation_summaries"
    __table_args__ = (Index("idx_summaries_attempted", "attempted_at"),)

    summary_key: Mapped[str] = mapped_column(Text, primary_key=True)
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.job_id", ondelete="CASCADE"))
    summary: Mapped[str | None] = mapped_column(Text)  # null while being written, or after a failed call
    prompt_version: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    attempted_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class TaskSummary(Base):
    """The optional AI summary of what a task does, one per job (0019). `fingerprint` identifies the sample
    calls it was written from, so it is written again only when they change."""

    __tablename__ = "task_summaries"
    __table_args__ = (Index("idx_task_summaries_attempted", "attempted_at"),)

    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.job_id", ondelete="CASCADE"),
                                              primary_key=True)
    fingerprint: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    attempted_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class FlowEvent(Base):
    """One step of a run through the pipeline, for the live data-flow view. Deleted after a day."""

    __tablename__ = "flow_events"
    __table_args__ = (
        CheckConstraint("stage IN ('sdk','api','check','index','consolidate')", name="flow_events_stage_check"),
        Index("idx_flow_events_project", "project_id", "event_id"),
        Index("idx_flow_events_ts", "ts"),
    )

    event_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(Text, ForeignKey("projects.project_id"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    stage: Mapped[str] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ts: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class UsageLimit(Base):
    """A usage limit the project works under: a window that resets (a 5-hour session, a 7-day week, a day's
    quota), how its use is measured, and optionally the one model it applies to (0013)."""

    __tablename__ = "usage_limits"
    __table_args__ = (
        CheckConstraint("measure IN ('USD','TOKENS','REQUESTS','PERCENT')", name="usage_limits_measure_check"),
        CheckConstraint("window_hours > 0", name="usage_limits_window_check"),
        CheckConstraint("measure = 'PERCENT' OR size > 0", name="usage_limits_size_check"),
        CheckConstraint("reported_used IS NULL OR (reported_used >= 0 AND reported_used <= 1)",
                        name="usage_limits_reported_check"),
        Index("idx_usage_limits_project", "project_id"),
    )

    limit_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    project_id: Mapped[str] = mapped_column(Text, ForeignKey("projects.project_id"))
    name: Mapped[str] = mapped_column(Text)
    window_hours: Mapped[int] = mapped_column(Integer)
    resets_at: Mapped[datetime] = mapped_column(Timestamp)  # the end of a window; later ones follow every window_hours
    measure: Mapped[str] = mapped_column(Text)
    size: Mapped[Decimal | None] = mapped_column(Numeric(16, 4))  # in the measure's unit; none for PERCENT
    model: Mapped[str | None] = mapped_column(Text)  # only this model family counts, e.g. a per-model limit
    reported_used: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))  # PERCENT: the share the user last saw
    reported_at: Mapped[datetime | None] = mapped_column(Timestamp)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class SchedulerHeartbeat(Base):
    """When each scheduled job last succeeded or failed (heartbeat.py; 0015). The row named 'scheduler'
    records when the running scheduler took the lead."""

    __tablename__ = "scheduler_heartbeats"

    job: Mapped[str] = mapped_column(Text, primary_key=True)
    last_ok_at: Mapped[datetime | None] = mapped_column(Timestamp)
    last_error: Mapped[str | None] = mapped_column(Text)
    last_error_at: Mapped[datetime | None] = mapped_column(Timestamp)


class NewsItem(Base):
    """One headline from a public AI news feed (news/feeds.py; 0016). Shared by every project."""

    __tablename__ = "news_items"
    __table_args__ = (Index("idx_news_published", text("published_at DESC")),)

    item_id: Mapped[str] = mapped_column(Text, primary_key=True)  # hash of the link
    source: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)  # lab, press or community
    title: Mapped[str] = mapped_column(Text)
    link: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text, server_default=text("''"))  # plain text, never HTML
    published_at: Mapped[datetime] = mapped_column(Timestamp)
    fetched_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class PriceVersion(Base):
    """One price a model had for a period. Written by a database trigger, never edited by the app.

    A run keeps the version that priced it (runs.price_version_id), so its cost can be recomputed exactly later
    even after the catalog moves on. These are public list prices, not anyone's negotiated or invoice price."""

    __tablename__ = "price_versions"
    __table_args__ = (
        CheckConstraint("scope IN ('catalog','provider')", name="price_versions_scope_check"),
        CheckConstraint("cache_basis IN ('FAMILY_FACTOR','EXPLICIT')", name="price_versions_cache_basis_check"),
        CheckConstraint("source_kind IN ('SYNC','MANUAL','BACKFILL')", name="price_versions_source_kind_check"),
        Index("uq_price_versions_open", "scope", "model", "model_version", "provider", unique=True,
              postgresql_where=text("effective_to IS NULL")),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    scope: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    model_version: Mapped[str] = mapped_column(Text, server_default=text("''"))
    provider: Mapped[str] = mapped_column(Text)
    input_per_mtok: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    output_per_mtok: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    cache_read_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    cache_write_5m_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    cache_write_1h_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    cache_basis: Mapped[str] = mapped_column(Text, server_default=text("'FAMILY_FACTOR'"))
    modifiers: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    effective_from: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    effective_to: Mapped[datetime | None] = mapped_column(Timestamp)
    source_kind: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime | None] = mapped_column(Timestamp)
    applicability: Mapped[str | None] = mapped_column(Text)


class NoticeSource(Base):
    """One provider page we read for deprecation and shutdown notices, and how the last reading went."""

    __tablename__ = "notice_sources"
    __table_args__ = (
        CheckConstraint("status IN ('NEVER','OK','UNREADABLE','FETCH_FAILED')", name="notice_sources_status_check"),
    )

    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'NEVER'"))
    last_checked_at: Mapped[datetime | None] = mapped_column(Timestamp)
    last_ok_at: Mapped[datetime | None] = mapped_column(Timestamp)
    detail: Mapped[str | None] = mapped_column(Text)
    notice_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class ModelNotice(Base):
    """What a provider's own page says about one model: its status, the date it lists and how it words that date.
    Informational: nothing is ever changed because of a notice."""

    __tablename__ = "model_notices"
    __table_args__ = (
        CheckConstraint("wording IN ('not_sooner_than','tentative','earliest_possible','scheduled')",
                        name="model_notices_wording_check"),
        Index("idx_model_notices_model", "model", postgresql_where=text("listed")),
    )

    notice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    source_id: Mapped[str] = mapped_column(Text, ForeignKey("notice_sources.source_id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    notice_date: Mapped[date | None] = mapped_column(Date)
    wording: Mapped[str] = mapped_column(Text)
    deprecated_on: Mapped[date | None] = mapped_column(Date)
    replacement: Mapped[str | None] = mapped_column(Text)
    section: Mapped[str | None] = mapped_column(Text)
    notice_url: Mapped[str] = mapped_column(Text)
    listed: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    first_seen_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    last_seen_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    checked_at: Mapped[datetime] = mapped_column(Timestamp)


class PriceSource(Base):
    """One maker's own pricing page we read: when, and whether it could be read (0028)."""

    __tablename__ = "price_sources"
    __table_args__ = (
        CheckConstraint("status IN ('NEVER','OK','UNREADABLE','FETCH_FAILED')", name="price_sources_status_check"),
    )

    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'NEVER'"))
    last_checked_at: Mapped[datetime | None] = mapped_column(Timestamp)
    last_ok_at: Mapped[datetime | None] = mapped_column(Timestamp)
    detail: Mapped[str | None] = mapped_column(Text)
    model_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class OfficialPrice(Base):
    """The standard price a maker's own page states for a model, as last read. NULL = the page does not state one number."""

    __tablename__ = "official_prices"

    provider: Mapped[str] = mapped_column(Text, primary_key=True)
    model: Mapped[str] = mapped_column(Text, primary_key=True)
    input_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    output_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    note: Mapped[str | None] = mapped_column(Text)
    read_at: Mapped[datetime] = mapped_column(Timestamp)


class Organisation(Base):
    """A company workspace. A person's personal workspace is implicit: their projects with no organisation (0030)."""

    __tablename__ = "organisations"

    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    name: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    deleted_at: Mapped[datetime | None] = mapped_column(Timestamp)
    # Privacy mode (0054): 'protected' (minimum group 5) or 'small' (owner-chosen, never below 3). is_synthetic marks the invented sample company.
    privacy_mode: Mapped[str] = mapped_column(Text, server_default=text("'protected'"))
    min_group: Mapped[int] = mapped_column(SmallInteger, server_default=text("5"))
    small_mode_activated_at: Mapped[datetime | None] = mapped_column(Timestamp)
    small_mode_activated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    small_mode_grace_days: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))  # 0057


class OrgPrivacyChange(Base):
    """A request to change the privacy mode (0057). Pending until everyone accepted the new notice, or the grace days passed."""

    __tablename__ = "org_privacy_changes"

    change_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"))
    changed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    from_mode: Mapped[str] = mapped_column(Text)
    to_mode: Mapped[str] = mapped_column(Text)
    min_group: Mapped[int] = mapped_column(SmallInteger)
    grace_days: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    notice_version_required: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    effective_at: Mapped[datetime | None] = mapped_column(Timestamp)
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"))


class Membership(Base):
    """A person in a company, with a role. Leaving or removal ends the row (status 'ended'); it is never reused silently."""

    __tablename__ = "memberships"
    __table_args__ = (
        CheckConstraint("role IN ('owner','admin','member','viewer')", name="memberships_role_check"),
        CheckConstraint("status IN ('active','ended')", name="memberships_status_check"),
        CheckConstraint("ended_reason IN ('left','removed')", name="memberships_ended_reason_check"),
        CheckConstraint("job_role IN ('engineering','product','data_science','operations','support','finance','legal','other')",
                        name="memberships_job_role_check"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'active'"))
    ended_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    joined_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    ended_at: Mapped[datetime | None] = mapped_column(Timestamp)
    # Optional, chosen by the person themselves from a fixed list (0031). Never inferred; never used for access.
    job_role: Mapped[str | None] = mapped_column(Text)
    # The team the member is in (one at most) and whether they count personal-project totals toward it (0044).
    team_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"))
    share_usage: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    connected_at: Mapped[datetime | None] = mapped_column(Timestamp)  # (0054)
    counted_via_join_at: Mapped[datetime | None] = mapped_column(Timestamp)


class Team(Base):
    """A named group inside a company, with the plan its members use as the admin typed it (0044). Groups nest (0053): parent_id NULL
    means directly under the company (depth 1). Only auth/tree.py writes parent_id, depth and org_node_closure."""

    __tablename__ = "teams"
    __table_args__ = (
        Index("uq_teams_org_parent_name", "org_id", text("COALESCE(parent_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
              text("lower(name)"), unique=True, postgresql_where=text("deleted_at IS NULL")),
        Index("idx_teams_parent", "parent_id", postgresql_where=text("parent_id IS NOT NULL")),
        CheckConstraint("parent_id IS NULL OR parent_id <> team_id", name="teams_no_self_parent"),
        CheckConstraint("depth BETWEEN 1 AND 6", name="teams_depth_check"),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"))
    name: Mapped[str] = mapped_column(Text)
    plan_name: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    deleted_at: Mapped[datetime | None] = mapped_column(Timestamp)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"))
    kind: Mapped[str | None] = mapped_column(Text)  # a display label: Department, Team, Project, Role, Client or the admin's own word
    depth: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class OrgNodeClosure(Base):
    """Every group with every group above it (and itself at depth 0). Derived from teams.parent_id by auth/tree.py only (0053)."""

    __tablename__ = "org_node_closure"
    __table_args__ = (
        Index("idx_org_node_closure_descendant", "descendant_id"),
        Index("idx_org_node_closure_org", "org_id"),
        CheckConstraint("depth BETWEEN 0 AND 5", name="org_node_closure_depth_check"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"))
    ancestor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"), primary_key=True)
    descendant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"), primary_key=True)
    depth: Mapped[int] = mapped_column(SmallInteger)


class OrgNodeRole(Base):
    """A manager limited to one group and the groups inside it. One per person per company (0053)."""

    __tablename__ = "org_node_roles"
    __table_args__ = (
        Index("idx_org_node_roles_node", "node_id"),
        CheckConstraint("role IN ('manager')", name="org_node_roles_role_check"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    node_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"))
    role: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))


class TeamLimit(Base):
    """The plan limit a team works under, as the admin states it. Mirrors UsageLimit so limits.py logic is reused (0044)."""

    __tablename__ = "team_limits"
    __table_args__ = (Index("uq_team_limits_window", "team_id", "window_hours", unique=True),)

    limit_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    team_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"))
    window_hours: Mapped[int] = mapped_column(Integer)
    resets_at: Mapped[datetime] = mapped_column(Timestamp)
    measure: Mapped[str] = mapped_column(Text)
    size: Mapped[Decimal | None] = mapped_column(Numeric(16, 4))
    reported_used: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    reported_at: Mapped[datetime | None] = mapped_column(Timestamp)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    seat_group_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("org_account_nodes.seat_group_id"))  # (0055)


class TeamUsageArchive(Base):
    """Weekly totals of people who left, with nobody attached: so a team's history does not shrink when someone goes (0044)."""

    __tablename__ = "team_usage_archive"

    team_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"), primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, primary_key=True)
    requests: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    tokens: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(14, 6), server_default=text("0"))


class OrgNoticeAck(Base):
    """A person was shown a version of a company's privacy notice. Proof of showing, not a legal consent."""

    __tablename__ = "org_notice_acks"

    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    version: Mapped[str] = mapped_column(Text, primary_key=True)
    acknowledged_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class OrgInvite(Base):
    """A single-use, expiring invite for one email address. Only a hash of the token is stored."""

    __tablename__ = "org_invites"
    __table_args__ = (CheckConstraint("role IN ('admin','member','viewer')", name="org_invites_role_check"),)

    invite_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"))
    email: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    expires_at: Mapped[datetime] = mapped_column(Timestamp)
    used_at: Mapped[datetime | None] = mapped_column(Timestamp)
    used_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    revoked_at: Mapped[datetime | None] = mapped_column(Timestamp)
    team_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"))  # joins this team on accepting (0044)
    token_enc: Mapped[str | None] = mapped_column(Text)  # the token, encrypted, so the link can be shown again; NULL for invites made before 0056
    refreshed_at: Mapped[datetime | None] = mapped_column(Timestamp)


class JoinCode(Base):
    """A single-use code a member swaps in a terminal for their private seat project and key (0056). Only the hash of the code is stored."""

    __tablename__ = "join_codes"
    __table_args__ = (
        Index("idx_join_codes_person", "org_id", "user_id", postgresql_where=text("used_at IS NULL AND withdrawn_at IS NULL")),
        CheckConstraint("role IN ('owner','admin','member','viewer')", name="join_codes_role_check"),
    )

    code_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    code_hash: Mapped[str] = mapped_column(Text, unique=True)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"))
    team_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(Text)
    made_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    intended_email: Mapped[str | None] = mapped_column(Text)
    intended_name: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    expires_at: Mapped[datetime] = mapped_column(Timestamp)
    used_at: Mapped[datetime | None] = mapped_column(Timestamp)
    withdrawn_at: Mapped[datetime | None] = mapped_column(Timestamp)


class OrgEvent(Base):
    """Who did what in a company. Labels and ids only: never prompt or run text."""

    __tablename__ = "org_events"

    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(Text)
    target_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class IngestDuplicate(Base):
    """How many times an already-recorded call was sent again, per project and UTC day (0039). The extra copy is ignored; this only counts it."""

    __tablename__ = "ingest_duplicates"

    project_id: Mapped[str] = mapped_column(Text, ForeignKey("projects.project_id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    duplicates: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    __table_args__ = (CheckConstraint("duplicates >= 0", name="ingest_duplicates_duplicates_check"),)


class HealthPending(Base):
    """A tool_result / api_error that arrived before its run (0046). Applied and deleted when the run is created; purged after 10 minutes."""

    __tablename__ = "health_pending"

    project_id: Mapped[str] = mapped_column(Text, ForeignKey("projects.project_id", ondelete="CASCADE"), primary_key=True)
    request_id: Mapped[str] = mapped_column(Text, primary_key=True)
    flag: Mapped[str] = mapped_column(Text, primary_key=True)
    received_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class HealthDaily(Base):
    """API errors and refusals that never got a run, per project, UTC day, source and flag (0046)."""

    __tablename__ = "health_daily"

    project_id: Mapped[str] = mapped_column(Text, ForeignKey("projects.project_id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    source: Mapped[str] = mapped_column(Text, primary_key=True)
    flag: Mapped[str] = mapped_column(Text, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    __table_args__ = (CheckConstraint("count >= 0", name="health_daily_count_check"),)


class PlanRequest(Base):
    """A project owner asking for Pro (0047). One open request per project; closed when the server owner switches the plan."""

    __tablename__ = "plan_requests"
    __table_args__ = (
        CheckConstraint("status IN ('pending','done','withdrawn')", name="plan_requests_status_check"),
        Index("uq_plan_requests_pending", "project_id", unique=True, postgresql_where=text("status = 'pending'")),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    project_id: Mapped[str] = mapped_column(Text, ForeignKey("projects.project_id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"))
    requested_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    resolved_at: Mapped[datetime | None] = mapped_column(Timestamp)


class EmailOutbox(Base):
    """One email waiting to be sent, or already handled (0050). Written by enqueue_email, sent by deliver_pending_emails with retries.
    Sent rows are purged after 30 days. Bodies are capped (mailer.MAX_BODY_CHARS)."""

    __tablename__ = "email_outbox"
    __table_args__ = (
        CheckConstraint("category IN ('transactional','alert','digest')", name="email_outbox_category_check"),
        CheckConstraint("status IN ('pending','sent','failed','given_up','suppressed')", name="email_outbox_status_check"),
        Index("idx_email_outbox_due", "next_attempt_at", postgresql_where=text("status IN ('pending','failed')")),
        Index("idx_email_outbox_sent", "sent_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    kind: Mapped[str] = mapped_column(Text)
    recipient_email: Mapped[str] = mapped_column(Text)  # lowercased
    subject: Mapped[str] = mapped_column(Text)
    body_text: Mapped[str] = mapped_column(Text)
    body_html: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    sent_at: Mapped[datetime | None] = mapped_column(Timestamp)
    dedupe_key: Mapped[str | None] = mapped_column(Text, unique=True)  # the same key is queued once, however often it is asked for
    project_id: Mapped[str | None] = mapped_column(Text, ForeignKey("projects.project_id", ondelete="SET NULL"))
    org_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id", ondelete="SET NULL"))


class EmailSuppression(Base):
    """An address that must not get non-transactional mail of one category again (0050): it unsubscribed, or the address bounced for good.
    category 'all' covers every non-transactional category."""

    __tablename__ = "email_suppressions"

    email: Mapped[str] = mapped_column(Text, primary_key=True)  # lowercased
    category: Mapped[str] = mapped_column(Text, primary_key=True)
    unsubscribed_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    reason: Mapped[str] = mapped_column(Text, server_default=text("'unsubscribed'"))


class PlanCatalog(Base):
    """A plan a provider sells, with its dated price. org_id NULL = a global default row; a company can add its own (0055)."""

    __tablename__ = "plan_catalog"
    __table_args__ = (
        Index("uq_plan_catalog_key", text("COALESCE(org_id, '00000000-0000-0000-0000-000000000000'::uuid)"), "plan_key", unique=True),
        CheckConstraint("seat_kind IN ('individual','team_standard','team_premium','enterprise','api')", name="plan_catalog_seat_kind_check"),
        CheckConstraint("allowance_source IN ('published','typed','calibrated','unknown')", name="plan_catalog_allowance_source_check"),
    )

    catalog_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    org_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"))
    plan_key: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    seat_kind: Mapped[str] = mapped_column(Text)
    fee_usd_month: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))  # NULL = not verified: the admin types the price
    fee_note: Mapped[str | None] = mapped_column(Text)
    multiple_of_reference: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    allowance_usd_week: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    allowance_usd_month: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    allowance_source: Mapped[str] = mapped_column(Text, server_default=text("'unknown'"))
    min_seats: Mapped[int | None] = mapped_column(Integer)
    max_seats: Mapped[int | None] = mapped_column(Integer)
    source_label: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    as_of: Mapped[date | None] = mapped_column(Date)
    label: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(Timestamp)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class OrgAccount(Base):
    """One thing a company pays a provider for: an API key or a group of subscription seats. Never a person's login (0055)."""

    __tablename__ = "org_accounts"
    __table_args__ = (
        Index("idx_org_accounts_org", "org_id", postgresql_where=text("archived_at IS NULL")),
        CheckConstraint("kind IN ('api_key','seat_group','other')", name="org_accounts_kind_check"),
        CheckConstraint("billing_cadence IN ('monthly','annual')", name="org_accounts_cadence_check"),
    )

    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"))
    name: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("plan_catalog.catalog_id"))
    seats: Mapped[int | None] = mapped_column(Integer)
    fee_usd_month_override: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    billing_cadence: Mapped[str] = mapped_column(Text, server_default=text("'monthly'"))
    renewal_date: Mapped[date | None] = mapped_column(Date)
    home_node_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"))
    archived_at: Mapped[datetime | None] = mapped_column(Timestamp)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class OrgAccountNode(Base):
    """How many of an account's seats sit in which group: a typed whole number, effective-dated (0055)."""

    __tablename__ = "org_account_nodes"
    __table_args__ = (
        Index("idx_org_account_nodes_node", "node_id"),
        Index("idx_org_account_nodes_account", "account_id"),
    )

    seat_group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("org_accounts.account_id"))
    node_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"))
    seats: Mapped[int] = mapped_column(Integer)
    effective_from: Mapped[date] = mapped_column(Date, server_default=text("CURRENT_DATE"))
    effective_to: Mapped[date | None] = mapped_column(Date)


class TeamExtraUsage(Base):
    """Extra usage a group paid beyond its plan in a month, as the admin typed it (0055)."""

    __tablename__ = "team_extra_usage"

    team_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"), primary_key=True)
    month: Mapped[date] = mapped_column(Date, primary_key=True)
    extra_usage_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    extra_price_vs_list: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))


class AdvisorSetting(Base):
    """The plan advisor's per-group knobs (0055)."""

    __tablename__ = "advisor_settings"

    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"), primary_key=True)
    team_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"), primary_key=True)
    skew_k: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default=text("1.6"))
    growth_pct: Mapped[Decimal] = mapped_column(Numeric(5, 1), server_default=text("25"))
    all_use_tracked_confirmed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class AdvisorScenario(Base):
    """An admin's saved plan choices per group. Applying one writes only the company's own records (0055)."""

    __tablename__ = "advisor_scenarios"
    __table_args__ = (Index("idx_advisor_scenarios_org", "org_id"),)

    scenario_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"))
    name: Mapped[str] = mapped_column(Text)
    choices: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class PlanAdviceSnapshot(Base):
    """What the advisor said about a group at a moment, with the rule version that produced it (0055)."""

    __tablename__ = "plan_advice_snapshots"
    __table_args__ = (Index("idx_plan_advice_snapshots_team", "team_id", "computed_at"),)

    snapshot_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id"))
    team_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id"))
    computed_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
    seat_group_ids: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    recommended_plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("plan_catalog.catalog_id"))
    cost_now: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    cost_recommended: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    saving_low: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    saving_base: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    saving_high: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    confidence: Mapped[str | None] = mapped_column(Text)
    reasons: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    inputs_hash: Mapped[str | None] = mapped_column(Text)
    rule_version: Mapped[str | None] = mapped_column(Text)
    applied_at: Mapped[datetime | None] = mapped_column(Timestamp)


class GroupDailyTrend(Base):
    """Daily list-price spend and calls per company group (0058), rebuilt from runs by insights/portal_trends.py. Sums only: no person."""

    __tablename__ = "group_daily_trends"
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id", ondelete="CASCADE"))
    group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    spend: Mapped[Decimal] = mapped_column(Numeric(14, 4), server_default=text("0"))
    calls: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    refreshed_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=text("now()"))


class OrgNotificationSettings(Base):
    """Which in-app heads-up kinds a company turned off, and its digest wish (0059). Nothing is emailed."""

    __tablename__ = "org_notification_settings"

    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id", ondelete="CASCADE"), primary_key=True)
    kinds_off: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    digest: Mapped[str] = mapped_column(Text, server_default="off")
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class OrgAlertMute(Base):
    """A heads-up snoozed until a time (mode snooze, until set), or a whole kind muted for the company (mode mute, until NULL). Kind, group and
    times only: no person, no figures (0059)."""

    __tablename__ = "org_alert_mutes"

    mute_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    group_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id", ondelete="CASCADE"))
    mode: Mapped[str] = mapped_column(Text)
    until: Mapped[datetime | None] = mapped_column(Timestamp)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class OrgDomain(Base):
    """A company's email domain, proved by a DNS TXT record (verified_at), with the owner's auto-join switch and landing group (0060).
    A domain, a token and times: no person."""

    __tablename__ = "org_domains"

    domain_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id", ondelete="CASCADE"))
    domain: Mapped[str] = mapped_column(Text)
    token: Mapped[str] = mapped_column(Text)
    verified_at: Mapped[datetime | None] = mapped_column(Timestamp)
    auto_join_enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    landing_group_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("teams.team_id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class OrgChatChannel(Base):
    """A company's Slack or Teams incoming webhook: the address encrypted, only its last 4 characters readable (0061)."""

    __tablename__ = "org_chat_channels"

    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id", ondelete="CASCADE"), primary_key=True)
    service: Mapped[str] = mapped_column(Text)
    url_encrypted: Mapped[str] = mapped_column(Text)
    url_last4: Mapped[str] = mapped_column(Text)
    fail_count: Mapped[int] = mapped_column(Integer, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text)
    last_ok_at: Mapped[datetime | None] = mapped_column(Timestamp)
    baseline_at: Mapped[datetime | None] = mapped_column(Timestamp)
    connected_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"))
    connected_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)


class OrgChatPost(Base):
    """One heads-up posted (or tried) to the channel, keyed by kind, group and week, so it is posted once (0061). No person, no figures."""

    __tablename__ = "org_chat_posts"

    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organisations.org_id", ondelete="CASCADE"), primary_key=True)
    alert_key: Mapped[str] = mapped_column(Text, primary_key=True)
    status: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    last_attempt_at: Mapped[datetime | None] = mapped_column(Timestamp)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=NOW)
