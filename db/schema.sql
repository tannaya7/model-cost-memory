-- TokenHeron: database schema (PostgreSQL 16+)
-- Source of truth: docs/ARCHITECTURE.md. Migrations (Alembic) will be generated from this in Week 2.
-- This file runs ONLY when the database volume is empty (first start). Editing it later changes
-- nothing on an existing database; from Week 2 on, Alembic migrations are the only way to change
-- the schema. Development uses Neon: apply this file to an empty database with `psql`.
-- gen_random_uuid() is built in from PostgreSQL 13, so the base tables need no extension. Similar-run
-- search uses pgvector (CREATE EXTENSION vector), available on Neon and in the pgvector/pgvector image.
--           CREATE EXTENSION IF NOT EXISTS vector;    (pgvector, once approved)

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE users (                                -- Google sign-in; no passwords are stored
    user_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    google_sub  TEXT NOT NULL UNIQUE,               -- Google's stable account id
    email       TEXT NOT NULL,
    name        TEXT,
    picture_url TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    ui_flags    JSONB NOT NULL DEFAULT '{}'::jsonb,     -- first-visit guides seen: only tour_seen, first_results_seen
    session_epoch INTEGER NOT NULL DEFAULT 0            -- raised by logout, so copied sign-in cookies stop working (0034)
);

CREATE TABLE organisations (                        -- a company workspace (0030); a personal workspace is implicit
    org_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        TEXT NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
    created_by  UUID REFERENCES users(user_id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at  TIMESTAMPTZ,
    privacy_mode TEXT NOT NULL DEFAULT 'protected' CONSTRAINT organisations_privacy_mode_check CHECK (privacy_mode IN ('protected','small')),  -- (0054)
    min_group   SMALLINT NOT NULL DEFAULT 5 CONSTRAINT organisations_min_group_check CHECK (min_group >= 3),  -- smallest group whose figures show (0054)
    small_mode_activated_at TIMESTAMPTZ,
    small_mode_activated_by UUID REFERENCES users(user_id) ON DELETE SET NULL,
    small_mode_grace_days SMALLINT NOT NULL DEFAULT 0 CONSTRAINT organisations_grace_days_check CHECK (small_mode_grace_days BETWEEN 0 AND 14),  -- (0057)
    is_synthetic BOOLEAN NOT NULL DEFAULT false         -- true only for the invented sample company (0054)
);

CREATE TABLE teams (                                -- a named group in a company, with the plan its members use (0044)
    team_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id      UUID NOT NULL REFERENCES organisations(org_id),
    name        TEXT NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 60),
    plan_name   TEXT CHECK (plan_name IS NULL OR length(plan_name) <= 80),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at  TIMESTAMPTZ,
    parent_id   UUID REFERENCES teams(team_id),         -- the group this one sits inside; NULL = directly under the company (0053)
    kind        TEXT CONSTRAINT teams_kind_check CHECK (kind IS NULL OR length(btrim(kind)) BETWEEN 1 AND 40),  -- a display label (0053)
    depth       SMALLINT NOT NULL DEFAULT 1 CONSTRAINT teams_depth_check CHECK (depth BETWEEN 1 AND 6),  -- 1 = directly under the company (0053)
    position    INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT teams_no_self_parent CHECK (parent_id IS NULL OR parent_id <> team_id)
);
CREATE INDEX idx_teams_parent ON teams (parent_id) WHERE parent_id IS NOT NULL;
CREATE UNIQUE INDEX uq_teams_org_parent_name ON teams (org_id, COALESCE(parent_id, '00000000-0000-0000-0000-000000000000'::uuid), lower(name)) WHERE deleted_at IS NULL;

CREATE TABLE org_node_closure (                      -- every group with every group above it, and itself at depth 0; written only by auth/tree.py (0053)
    org_id        UUID NOT NULL REFERENCES organisations(org_id),
    ancestor_id   UUID NOT NULL REFERENCES teams(team_id),
    descendant_id UUID NOT NULL REFERENCES teams(team_id),
    depth         SMALLINT NOT NULL CHECK (depth BETWEEN 0 AND 5),
    PRIMARY KEY (ancestor_id, descendant_id)
);
CREATE INDEX idx_org_node_closure_descendant ON org_node_closure (descendant_id);
CREATE INDEX idx_org_node_closure_org ON org_node_closure (org_id);

CREATE FUNCTION mcm_team_self_closure() RETURNS trigger AS $fn$   -- a group made by any code path gets its own closure row; auth/tree.py adds the rows above it (0053)
BEGIN
    INSERT INTO org_node_closure (org_id, ancestor_id, descendant_id, depth) VALUES (NEW.org_id, NEW.team_id, NEW.team_id, 0)
    ON CONFLICT DO NOTHING;
    RETURN NEW;
END
$fn$ LANGUAGE plpgsql;
CREATE TRIGGER mcm_team_self_closure_ins AFTER INSERT ON teams FOR EACH ROW EXECUTE FUNCTION mcm_team_self_closure();

CREATE TABLE org_node_roles (                        -- a manager limited to one group and the groups inside it; one per person per company (0053)
    org_id     UUID NOT NULL REFERENCES organisations(org_id),
    user_id    UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    node_id    UUID NOT NULL REFERENCES teams(team_id),
    role       TEXT NOT NULL CONSTRAINT org_node_roles_role_check CHECK (role IN ('manager')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_by UUID REFERENCES users(user_id) ON DELETE SET NULL,
    PRIMARY KEY (org_id, user_id)
);
CREATE INDEX idx_org_node_roles_node ON org_node_roles (node_id);

CREATE TABLE team_limits (                          -- the plan limit a team works under, as the admin states it (0044)
    limit_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    team_id       UUID NOT NULL REFERENCES teams(team_id),
    window_hours  INTEGER NOT NULL CHECK (window_hours > 0),
    resets_at     TIMESTAMPTZ NOT NULL,
    measure       TEXT NOT NULL CHECK (measure IN ('USD','TOKENS','REQUESTS','PERCENT')),
    size          NUMERIC(16,4),
    reported_used NUMERIC(5,4) CHECK (reported_used IS NULL OR (reported_used >= 0 AND reported_used <= 1)),
    reported_at   TIMESTAMPTZ,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (measure = 'PERCENT' OR size > 0)
);
CREATE UNIQUE INDEX uq_team_limits_window ON team_limits (team_id, window_hours);

CREATE TABLE team_usage_archive (                   -- weekly totals of people who left, nobody attached (0044)
    team_id     UUID NOT NULL REFERENCES teams(team_id),
    week_start  DATE NOT NULL,
    requests    BIGINT NOT NULL DEFAULT 0 CHECK (requests >= 0),
    tokens      BIGINT NOT NULL DEFAULT 0 CHECK (tokens >= 0),
    cost_usd    NUMERIC(14,6) NOT NULL DEFAULT 0 CHECK (cost_usd >= 0),
    PRIMARY KEY (team_id, week_start)
);

CREATE TABLE memberships (                          -- who is in which company; leaving or removal ends the row
    org_id        UUID NOT NULL REFERENCES organisations(org_id),
    user_id       UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    role          TEXT NOT NULL CHECK (role IN ('owner','admin','member','viewer')),
    status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','ended')),
    ended_reason  TEXT CHECK (ended_reason IN ('left','removed')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    joined_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    ended_at      TIMESTAMPTZ,
    job_role      TEXT CONSTRAINT memberships_job_role_check CHECK (job_role IN ('engineering','product','data_science','operations','support','finance','legal','other')),
    team_id       UUID REFERENCES teams(team_id),   -- the team the member is in (0044)
    share_usage   BOOLEAN NOT NULL DEFAULT false,   -- counts personal-project totals toward the team (0044)
    connected_at  TIMESTAMPTZ,                      -- (0054)
    counted_via_join_at TIMESTAMPTZ,
    PRIMARY KEY (org_id, user_id),
    CHECK ((status = 'active') = (ended_at IS NULL))
);
CREATE INDEX idx_memberships_user ON memberships (user_id) WHERE status = 'active';
CREATE INDEX idx_memberships_team ON memberships (team_id) WHERE team_id IS NOT NULL;

CREATE TABLE org_notice_acks (                     -- a person was shown a version of a company's notice (0031); not a legal consent
    org_id           UUID NOT NULL REFERENCES organisations(org_id),
    user_id          UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    version          TEXT NOT NULL,
    acknowledged_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (org_id, user_id, version)
);

CREATE TABLE org_privacy_changes (                  -- a request to change the privacy mode, and the wait for the new notice (0057)
    change_id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                  UUID NOT NULL REFERENCES organisations(org_id),
    changed_by              UUID REFERENCES users(user_id) ON DELETE SET NULL,
    from_mode               TEXT NOT NULL CONSTRAINT org_privacy_changes_from_check CHECK (from_mode IN ('protected','small')),
    to_mode                 TEXT NOT NULL CONSTRAINT org_privacy_changes_to_check CHECK (to_mode IN ('protected','small')),
    min_group               SMALLINT NOT NULL CONSTRAINT org_privacy_changes_k_check CHECK (min_group >= 3),
    grace_days              SMALLINT NOT NULL DEFAULT 0 CONSTRAINT org_privacy_changes_grace_check CHECK (grace_days BETWEEN 0 AND 14),
    notice_version_required TEXT NOT NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    effective_at            TIMESTAMPTZ,
    status                  TEXT NOT NULL DEFAULT 'pending' CONSTRAINT org_privacy_changes_status_check CHECK (status IN ('pending','active','cancelled'))
);
CREATE UNIQUE INDEX uq_org_privacy_changes_pending ON org_privacy_changes (org_id) WHERE status = 'pending';
CREATE INDEX idx_org_privacy_changes_org ON org_privacy_changes (org_id, created_at DESC);

CREATE TABLE org_invites (                          -- single-use, expiring; only a hash of the token is stored
    invite_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id      UUID NOT NULL REFERENCES organisations(org_id),
    email       TEXT NOT NULL,
    role        TEXT NOT NULL CHECK (role IN ('admin','member','viewer')),
    token_hash  TEXT NOT NULL UNIQUE,
    created_by  UUID REFERENCES users(user_id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ NOT NULL,
    used_at     TIMESTAMPTZ,
    used_by     UUID REFERENCES users(user_id) ON DELETE SET NULL,
    revoked_at  TIMESTAMPTZ,
    team_id     UUID REFERENCES teams(team_id)      -- joins this team on accepting (0044)
);
CREATE INDEX idx_org_invites_org ON org_invites (org_id, created_at DESC);

CREATE TABLE org_events (                           -- who did what in a company; never prompt or run text
    event_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          UUID NOT NULL REFERENCES organisations(org_id),
    actor_user_id   UUID REFERENCES users(user_id) ON DELETE SET NULL,
    action          TEXT NOT NULL,
    target_user_id  UUID REFERENCES users(user_id) ON DELETE SET NULL,
    detail          JSONB NOT NULL DEFAULT '{}'::jsonb,
    at              TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_org_events_org ON org_events (org_id, at DESC);

CREATE TABLE projects (
    project_id    TEXT PRIMARY KEY,
    slug          TEXT NOT NULL                     -- short readable name in the web address; stable (0022)
        CONSTRAINT projects_slug_check CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$' AND length(slug) BETWEEN 1 AND 40),
    api_key_hash  TEXT NOT NULL,                    -- the key itself is shown once, never stored
    webhook_url   TEXT,                             -- regression alerts; optional
    billing_mode  TEXT NOT NULL DEFAULT 'per_use'   -- how the project pays for AI (0021)
        CONSTRAINT projects_billing_mode_check CHECK (billing_mode IN ('per_use','subscription','both')),
    plan          TEXT NOT NULL DEFAULT 'pro'       -- free or pro; existing rows are pro, new projects get free in code (0042)
        CONSTRAINT projects_plan_check CHECK (plan IN ('free','pro')),
    plan_fee_usd_month NUMERIC(10,2)                -- what the owner pays a month; an input to an estimate (0041)
        CONSTRAINT projects_plan_fee_check CHECK (plan_fee_usd_month >= 0 AND plan_fee_usd_month <= 100000),
    plan_notice   TEXT                              -- 'pro' or 'free' until the owner has seen the plan change (0047)
        CONSTRAINT projects_plan_notice_check CHECK (plan_notice IN ('pro','free')),
    otlp_first_event_at TIMESTAMPTZ,                -- a flat-plan tool (Claude Code) first sent telemetry (0045)
    otlp_last_event_at TIMESTAMPTZ,                 -- and most recently
    budget_timezone TEXT NOT NULL DEFAULT 'UTC',    -- IANA timezone the budget month and days are counted in (0025)
    budget_alert_levels INTEGER[] NOT NULL DEFAULT '{85,95}'  -- percent of the budget that raise an in-app alert (0025)
        CONSTRAINT projects_budget_levels_check CHECK (cardinality(budget_alert_levels) <= 6
            AND 0 < ALL (budget_alert_levels) AND 100 >= ALL (budget_alert_levels)),
    budget_alert_projected BOOLEAN NOT NULL DEFAULT TRUE,      -- raise a projected-over-budget warning (0025)
    budget_alert_webhook BOOLEAN NOT NULL DEFAULT FALSE,       -- also send budget alerts to the webhook: opt in (0025)
    notice_alert_webhook BOOLEAN NOT NULL DEFAULT FALSE,       -- also send model notices to the webhook: opt in (0026)
    ai_summary_consent BOOLEAN NOT NULL DEFAULT FALSE,         -- figures may be sent to an outside AI for a summary: opt in (0027)
    store_tool_arguments BOOLEAN NOT NULL DEFAULT false,  -- opt in to keeping tool-call arguments
    retest_monthly_cap_usd NUMERIC(8,2) NOT NULL DEFAULT 10,
    webhook_secret TEXT,                            -- signs webhook payloads (HMAC-SHA256). Legacy plaintext; the app writes the encrypted column (0051)
    webhook_url_encrypted TEXT,                     -- the webhook address, encrypted (0051)
    webhook_secret_encrypted TEXT,                  -- the signing secret, encrypted (0051)
    retest_allowed BOOLEAN NOT NULL DEFAULT true,   -- project-wide switch, on top of each job's consent
    auto_retests BOOLEAN NOT NULL DEFAULT false,    -- automatic paid replays: opt in (0032)
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    owner_user_id UUID REFERENCES users(user_id),   -- NULL = created by the operator script
    organisation_id UUID REFERENCES organisations(org_id),  -- NULL = a personal project; set = a company project (0030)
    team_id       UUID REFERENCES teams(team_id),   -- the one team a company project belongs to (0044)
    contributes_to_team_id UUID REFERENCES teams(team_id),  -- a personal project whose TOTALS count toward its owner's team (0044)
    name          TEXT,                             -- display name chosen in the web app
    key_prefix    TEXT,                             -- first characters of the live key, for display
    content_retention_days INTEGER NOT NULL DEFAULT 30  -- days runs keep their prompt and answer (0015)
        CONSTRAINT projects_retention_check CHECK (content_retention_days BETWEEN 1 AND 3650),
    monthly_budget_usd NUMERIC(12,2)                -- optional soft budget; alerts only (0018)
        CONSTRAINT projects_budget_check CHECK (monthly_budget_usd IS NULL OR monthly_budget_usd > 0),
    task_summary_consent BOOLEAN NOT NULL DEFAULT false,  -- opt in to an AI-written task summary (0019)
    text_readable_by_key BOOLEAN NOT NULL DEFAULT false,  -- a company project's key may read stored text: an audited setting (0052)
    key_text_grandfathered BOOLEAN NOT NULL DEFAULT false, -- existing company projects: the current key still reads text until it is replaced (0052)
    kind          TEXT NOT NULL DEFAULT 'normal' CONSTRAINT projects_kind_check CHECK (kind IN ('normal','seat'))  -- seat = a person's private project made by the join command (0054)
);
CREATE FUNCTION mcm_clear_encrypted_webhook() RETURNS trigger AS $fn$   -- a removal that only clears the plaintext also clears the encrypted copy (0051)
BEGIN
    IF NEW.webhook_url IS NULL AND NEW.webhook_secret IS NULL
       AND NEW.webhook_url_encrypted IS NOT DISTINCT FROM OLD.webhook_url_encrypted
       AND NEW.webhook_secret_encrypted IS NOT DISTINCT FROM OLD.webhook_secret_encrypted THEN
        NEW.webhook_url_encrypted := NULL;
        NEW.webhook_secret_encrypted := NULL;
    END IF;
    RETURN NEW;
END
$fn$ LANGUAGE plpgsql;
CREATE TRIGGER trg_projects_clear_encrypted_webhook BEFORE UPDATE OF webhook_url, webhook_secret ON projects
    FOR EACH ROW EXECUTE FUNCTION mcm_clear_encrypted_webhook();
CREATE INDEX idx_projects_owner ON projects(owner_user_id);
CREATE INDEX idx_projects_key_hash ON projects(api_key_hash);   -- every key-carrying request looks the project up by this (0033)
CREATE UNIQUE INDEX uq_projects_owner_slug ON projects(owner_user_id, slug) WHERE owner_user_id IS NOT NULL AND organisation_id IS NULL;
CREATE UNIQUE INDEX uq_projects_ownerless_slug ON projects(slug) WHERE owner_user_id IS NULL AND organisation_id IS NULL;
CREATE UNIQUE INDEX uq_projects_org_slug ON projects(organisation_id, slug) WHERE organisation_id IS NOT NULL;
CREATE INDEX idx_projects_org ON projects(organisation_id) WHERE organisation_id IS NOT NULL;
CREATE INDEX idx_projects_team ON projects(team_id) WHERE team_id IS NOT NULL;
CREATE INDEX idx_projects_contributes ON projects(contributes_to_team_id) WHERE contributes_to_team_id IS NOT NULL;

CREATE TABLE provider_keys (                        -- the customer's key for re-tests, asked for when first needed
    project_id   TEXT PRIMARY KEY REFERENCES projects(project_id),
    provider     TEXT NOT NULL,                     -- matches model_catalog.provider, e.g. 'openai', 'gemini'
    base_url     TEXT NOT NULL,                     -- an OpenAI-compatible endpoint
    key_encrypted TEXT NOT NULL,                    -- encrypted with the server's SECRET_KEY
    key_hint     TEXT NOT NULL,                     -- last four characters, for display
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE jobs (
    job_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id    TEXT NOT NULL REFERENCES projects(project_id),
    name          TEXT NOT NULL,                    -- 'invoice-extract'
    description   TEXT,                             -- shown in the job list
    check_kind    TEXT NOT NULL CHECK (check_kind IN
                    ('ANSWER_KEY','TEST_COMMAND','SCHEMA','LATE_LABEL','RULES')),
    check_config  JSONB NOT NULL,
    check_version INT NOT NULL DEFAULT 1,           -- raised on every edit of a RULES task's rules (0043)
    retest_consent BOOLEAN NOT NULL DEFAULT false, -- may prompts go to another provider?
    UNIQUE (project_id, name)
);

CREATE TABLE retests (                              -- replaying sampled past runs on a candidate model
    retest_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id          UUID NOT NULL REFERENCES jobs(job_id),
    project_id      TEXT NOT NULL REFERENCES projects(project_id),
    candidate_model TEXT NOT NULL,
    trigger         TEXT NOT NULL CHECK (trigger IN ('MANUAL','NEW_MODEL','UNSURE','FIRST_KEY')),
    status          TEXT NOT NULL DEFAULT 'QUEUED' CHECK (status IN
                      ('QUEUED','RUNNING','DONE','STOPPED_BUDGET','STOPPED_CAP','STOPPED_USER','FAILED')),
    stop_requested_at TIMESTAMPTZ,                  -- a person pressed Stop (0036)
    budget_usd      NUMERIC(10,4) NOT NULL CHECK (budget_usd > 0),
    spent_usd       NUMERIC(12,6) NOT NULL DEFAULT 0,
    runs_planned    INT NOT NULL DEFAULT 0,
    runs_done       INT NOT NULL DEFAULT 0,
    passed          INT NOT NULL DEFAULT 0,
    failed          INT NOT NULL DEFAULT 0,
    message         TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ,
    confirmation_hash TEXT UNIQUE,                  -- single-use confirmation of the preview (0032)
    confirmed_by    UUID REFERENCES users(user_id) ON DELETE SET NULL,
    confirmed_at    TIMESTAMPTZ,
    preview         JSONB,                          -- what the person was shown: categories, destination, cost range
    price_basis     JSONB,
    evaluator       TEXT,
    provider_host   TEXT,
    sample_run_ids  JSONB
);
CREATE INDEX idx_retests_queued ON retests(created_at) WHERE status = 'QUEUED';
CREATE INDEX idx_retests_job ON retests(job_id, created_at DESC);

CREATE TABLE call_groups (                           -- calls held until a person names them (0040)
    group_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id  TEXT NOT NULL REFERENCES projects(project_id),
    group_key   TEXT,                                -- HMAC of the client's fingerprint under a per-project key; NULL once purged
    key_id      TEXT NOT NULL DEFAULT 'v1',
    call_site   TEXT,
    model       TEXT,
    first_seen  TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen   TIMESTAMPTZ NOT NULL DEFAULT now(),
    run_count   INTEGER NOT NULL DEFAULT 0,
    sample      TEXT,                                -- at most 500 characters, only when the app chose to send text
    status      TEXT NOT NULL DEFAULT 'candidate' CONSTRAINT call_groups_status_check
                CHECK (status IN ('candidate','named','ignored','merged')),
    job_id      UUID REFERENCES jobs(job_id),
    merged_into UUID REFERENCES call_groups(group_id),
    UNIQUE (project_id, group_key)
);
CREATE INDEX idx_call_groups_project_status ON call_groups(project_id, status);

CREATE TABLE runs (
    run_id            UUID PRIMARY KEY,                  -- supplied by the SDK, so a retried send
                                                         -- hits the same row (INSERT ... ON CONFLICT DO NOTHING)
    job_id            UUID REFERENCES jobs(job_id),      -- NULL only while the call is held in an unnamed group (0040)
    group_id          UUID REFERENCES call_groups(group_id),   -- (0040)
    CONSTRAINT runs_job_or_group_check CHECK (job_id IS NOT NULL OR group_id IS NOT NULL),
    project_id        TEXT NOT NULL REFERENCES projects(project_id),
    prompt            TEXT,                         -- NULL once retention cleared it (0015)
    prompt_hash       TEXT NOT NULL,                -- dedupe + cache key: HMAC of the prompt's SHA-256 under a per-project key (0037)
    hash_version      SMALLINT NOT NULL DEFAULT 2,  -- 1 = plain SHA-256 (before 0037), 2 = keyed
    model             TEXT NOT NULL,
    model_version     TEXT NOT NULL,                -- provider-resolved; what decay is keyed to
    prompt_version    TEXT,                         -- optional template version (Should)
    effort            TEXT,                         -- reasoning effort the call asked for, e.g. low (0013)
    tokens_in         INT NOT NULL DEFAULT 0,
    tokens_out        INT NOT NULL DEFAULT 0,      -- includes thinking tokens (billed as output)
    cache_read_tokens  INT NOT NULL DEFAULT 0,     -- priced lower than normal input
    cache_write_tokens INT NOT NULL DEFAULT 0,     -- priced higher than normal input
    cost_usd          NUMERIC(12,6),                -- usage × catalog price (3.13); NULL = price unknown
    latency_ms        INT,
    output            TEXT,
    tool_calls        JSONB,                        -- optional; names + ids only by default (Could)
    outcome           TEXT NOT NULL DEFAULT 'UNKNOWN'
                        CHECK (outcome IN ('PASS','FAIL','UNKNOWN')),
    outcome_reason    TEXT,                         -- why it passed, failed or is unknown
    check_source      TEXT,                         -- CLIENT_RULES or SERVER_RULES for a rule-checked run, else NULL (0043)
    run_kind          TEXT NOT NULL DEFAULT 'PRODUCTION'
                        CHECK (run_kind IN ('PRODUCTION','RETEST')),   -- no SHADOW kind (0035)
    memory_type       TEXT NOT NULL DEFAULT 'EPISODIC'   -- one run
                        CHECK (memory_type IN ('EPISODIC','SEMANTIC')),
    importance_score  REAL NOT NULL DEFAULT 1.0,
    stability         REAL NOT NULL DEFAULT 1.0,    -- days; 3.4
    embedding         vector(384),                  -- prompt embedding, written by the sync worker
    embedding_model   TEXT,                         -- which embedder produced it (vectors are only comparable within one)
    state             TEXT NOT NULL DEFAULT 'CAPTURED'
                        CHECK (state IN ('CAPTURED','CHECKED','INDEXED',
                                         'CONSOLIDATED','ARCHIVED','INGESTION_FAILED')),
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    invalid_at        TIMESTAMPTZ,
    retest_id         UUID REFERENCES retests(retest_id),  -- which re-test produced a RETEST run
    expected          JSONB,                        -- answer key, kept only for jobs with re-test consent
    provider          TEXT,                         -- who served the call, e.g. 'groq'; picks the price (0010)
    content_removed_at TIMESTAMPTZ,                 -- when retention cleared prompt, output, tool calls, answer key, embedding (0015)
    agent             TEXT,                         -- which agent or role made the call (0017)
    feature           TEXT,                         -- the customer's own feature label: optional, not verified (0038)
    health_flags      TEXT[] NOT NULL DEFAULT '{}',   -- 'something looks off' labels from a tool's own telemetry; never pass/fail (0046)
    data_flags        TEXT[],                       -- quality flags found when the call was recorded; NULL = none found (0039)
    trace_id          TEXT,                         -- shared by every call serving one user task (0017)
    span_id           TEXT,                         -- this call's own id, chosen by the app (0029)
    parent_span_id    TEXT,                         -- the span_id of the call that started this one (0029)
    tools_tokens      INTEGER,                      -- estimated tokens of the tool definitions sent, chars / 4 (0017)
    tool_call_count   INTEGER,                      -- number of tool calls in the response (0017)
    usage_shape       TEXT,                         -- provider usage layout read by the SDK; 'none' = no usage block (0023)
    usage_raw         JSONB,                        -- the usage block as numbers only, for audit (0023)
    reasoning_tokens  INTEGER,                      -- reasoning/thinking tokens when reported separately; NULL = not reported (0023)
    tool_use_input_tokens INTEGER,                  -- Gemini tool-result input tokens, not priced; NULL = not reported (0023)
    CONSTRAINT runs_usage_shape_check CHECK (usage_shape IS NULL OR usage_shape IN
        ('anthropic_messages','openai_responses','openai_chat','deepseek_chat','gemini','none')),
    price_version_id  UUID,                         -- the price version that priced this run; FK added below (0024)
    price_status      TEXT,                         -- why the run is or is not priced; NULL = before versions (0024)
    cache_write_1h_tokens INTEGER,                  -- part of cache_write_tokens written to the 1-hour cache; NULL = not reported (0024)
    price_factor      NUMERIC(6,4),                 -- a verified modifier applied to the list price, e.g. 0.5 batch (0024)
    CONSTRAINT runs_price_status_check CHECK (price_status IS NULL OR price_status IN
        ('PRICED','PARTLY_PRICED','CALLER_COST','NO_USAGE','UNPRICED_UNKNOWN_MODEL','UNPRICED_NOT_YET_EFFECTIVE',
         'UNPRICED_EXPIRED'))
);
CREATE INDEX idx_runs_group ON runs(group_id) WHERE group_id IS NOT NULL;   -- (0040)
CREATE INDEX idx_runs_content_kept ON runs(created_at) WHERE content_removed_at IS NULL;
CREATE INDEX idx_runs_retest ON runs(retest_id) WHERE retest_id IS NOT NULL;
CREATE INDEX idx_runs_job_model ON runs(job_id, model, model_version);
CREATE INDEX idx_runs_job_created ON runs(job_id, created_at DESC);   -- "recent runs for this job"
CREATE INDEX idx_runs_prompt_hash ON runs(prompt_hash);
CREATE INDEX idx_runs_project_trace ON runs(project_id, trace_id) WHERE trace_id IS NOT NULL;   -- (0017)
CREATE INDEX idx_runs_project_feature ON runs(project_id, feature) WHERE feature IS NOT NULL;   -- (0038)
CREATE INDEX idx_runs_span ON runs(project_id, trace_id, span_id) WHERE span_id IS NOT NULL;      -- (0029)
CREATE INDEX idx_runs_embedding ON runs USING hnsw (embedding vector_cosine_ops);
CREATE INDEX idx_runs_embedding_cache ON runs(project_id, prompt_hash, embedding_model) WHERE embedding IS NOT NULL;

CREATE TABLE recommendations (
    recommendation_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id             UUID NOT NULL REFERENCES jobs(job_id),
    model              TEXT NOT NULL,
    model_version      TEXT NOT NULL,
    verdict            TEXT NOT NULL CHECK (verdict IN
                         ('SWITCH','HOLD','DOWNGRADE','INSUFFICIENT_EVIDENCE')),
    weighted_pass_rate REAL,
    mean_cost_usd      NUMERIC(12,6),
    n_runs             INT NOT NULL,
    evidence_weight    REAL NOT NULL,               -- sum of R(t)
    consolidated_from  UUID[] NOT NULL DEFAULT '{}',-- the proof
    superseded_by_id   UUID REFERENCES recommendations(recommendation_id),
    supersession_reason TEXT,                       -- NEW_EVIDENCE | MODEL_UPGRADE | EVIDENCE_DECAYED | REGRESSION | MODEL_RETIRED
    current_model      TEXT,                            -- what production used when this was decided
    memory_type        TEXT NOT NULL DEFAULT 'SEMANTIC',  -- derived from many
    valid_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    invalid_at         TIMESTAMPTZ
);
CREATE INDEX idx_rec_current ON recommendations(job_id) WHERE invalid_at IS NULL;

CREATE TABLE outbox (
    outbox_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id       UUID REFERENCES runs(run_id),
    op           TEXT NOT NULL CHECK (op IN ('UPSERT','INVALIDATE','RETEST')),
    payload      JSONB NOT NULL,
    status       TEXT NOT NULL DEFAULT 'PENDING'
                   CHECK (status IN ('PENDING','PROCESSING','DONE','FAILED')),
    retry_count  INT NOT NULL DEFAULT 0,
    last_error   TEXT,
    claimed_at   TIMESTAMPTZ,                       -- set when a worker takes the row
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now() -- every status change
);
CREATE INDEX idx_outbox_pending ON outbox(status, created_at) WHERE status = 'PENDING';
-- A worker that crashes leaves its rows PROCESSING; the scheduler returns rows claimed more than
-- N minutes ago to PENDING.
CREATE INDEX idx_outbox_stuck ON outbox(claimed_at) WHERE status = 'PROCESSING';
-- The outbox is a queue, not evidence: the scheduler deletes DONE rows after a retention window.
CREATE INDEX idx_outbox_done ON outbox(updated_at) WHERE status = 'DONE';

CREATE TABLE model_catalog (
    model          TEXT NOT NULL,
    model_version  TEXT NOT NULL,
    provider       TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'ACTIVE'
                     CHECK (status IN ('ACTIVE','DEPRECATED','RETIRED')),
    shutdown_date  DATE,                            -- set when DEPRECATED
    price_in_per_mtok  NUMERIC(10,4),               -- for the savings forecast and price changes
    price_out_per_mtok NUMERIC(10,4),
    source         TEXT NOT NULL DEFAULT 'SYNC' CHECK (source IN ('SYNC','MANUAL')),
    first_seen_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (model, model_version)
);

-- Each provider's own price for a model: the same open-weight model costs different amounts on
-- different providers. A run that names its provider is priced from here (a MANUAL catalog row wins).
CREATE TABLE model_prices (
    model              TEXT NOT NULL,
    provider           TEXT NOT NULL,
    price_in_per_mtok  NUMERIC(10,4),
    price_out_per_mtok NUMERIC(10,4),
    shutdown_date      DATE,                        -- this provider's own date; providers differ (0011)
    first_seen_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (model, provider)
);

CREATE TABLE alerts (
    alert_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id         UUID NOT NULL REFERENCES jobs(job_id),
    kind           TEXT NOT NULL CHECK (kind IN
                     ('VERSION_REGRESSION','SILENT_DROP','MODEL_DEPRECATED','TOKEN_BURST','BUDGET','TRIAL_BUDGET','MODEL_RETIRING','MODEL_NOTICE','LIMIT_RISK','CALL_OUTLIER')),
    detail         JSONB NOT NULL,                  -- rates before/after, p-value, run ids
    delivered_at   TIMESTAMPTZ,                     -- null until the webhook accepts it
    resolved_at    TIMESTAMPTZ,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    dedupe_key     TEXT NOT NULL DEFAULT '',        -- one open alert per finding
    delivery_attempts INT NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ,                    -- webhook retry with backoff
    last_error     TEXT,
    delivery_failed_at TIMESTAMPTZ                  -- gave up after the last retry (0014)
);
CREATE UNIQUE INDEX idx_alerts_open ON alerts(job_id, dedupe_key) WHERE resolved_at IS NULL;
CREATE INDEX idx_alerts_undelivered ON alerts(next_attempt_at) WHERE delivered_at IS NULL;

CREATE TABLE recommendation_summaries (             -- the optional summary, once per verdict (0014)
    summary_key    TEXT PRIMARY KEY,                -- job + summary model + prompt + what the verdict says
    job_id         UUID NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
    summary        TEXT,                            -- null while being written, or after a failed call
    prompt_version TEXT NOT NULL,
    attempts       INTEGER NOT NULL DEFAULT 1,
    attempted_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_summaries_attempted ON recommendation_summaries(attempted_at);

CREATE TABLE task_summaries (                       -- the optional AI summary of what a task does (0019)
    job_id         UUID PRIMARY KEY REFERENCES jobs(job_id) ON DELETE CASCADE,
    fingerprint    TEXT NOT NULL,                   -- of the sample calls it was written from
    summary        TEXT,                            -- null after a failed call
    prompt_version TEXT NOT NULL,
    attempts       INTEGER NOT NULL DEFAULT 1,
    attempted_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_task_summaries_attempted ON task_summaries(attempted_at);

CREATE TABLE usage_limits (                         -- limits the project works under (0013)
    limit_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id    TEXT NOT NULL REFERENCES projects(project_id),
    name          TEXT NOT NULL,                    -- e.g. Weekly, Session (5h), one model's limit
    window_hours  INTEGER NOT NULL CHECK (window_hours > 0),
    resets_at     TIMESTAMPTZ NOT NULL,             -- end of a window; the next ones follow every window_hours
    measure       TEXT NOT NULL CHECK (measure IN ('USD','TOKENS','REQUESTS','PERCENT')),
    size          NUMERIC(16,4),                    -- in the measure's unit; none for PERCENT
    model         TEXT,                             -- only this model family counts
    reported_used NUMERIC(5,4) CHECK (reported_used IS NULL OR (reported_used >= 0 AND reported_used <= 1)),
    reported_at   TIMESTAMPTZ,                      -- PERCENT: when the user last read the share used
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (measure = 'PERCENT' OR size > 0)
);
CREATE INDEX idx_usage_limits_project ON usage_limits(project_id);

CREATE TABLE flow_events (                          -- the live data-flow view; deleted after a day
    event_id   BIGSERIAL PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    run_id     UUID,
    stage      TEXT NOT NULL CHECK (stage IN ('sdk','api','check','index','consolidate')),
    message    TEXT NOT NULL,
    data       JSONB,
    ts         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_flow_events_project ON flow_events(project_id, event_id);
CREATE INDEX idx_flow_events_ts ON flow_events(ts);

CREATE TABLE scheduler_heartbeats (                 -- when each scheduled job last succeeded or failed (0015)
    job           TEXT PRIMARY KEY,                 -- a job id, or 'scheduler' for when the leader started
    last_ok_at    TIMESTAMPTZ,
    last_error    TEXT,
    last_error_at TIMESTAMPTZ
);

CREATE TABLE news_items (                           -- AI headlines from public feeds, shared by all projects (0016)
    item_id      TEXT PRIMARY KEY,                  -- hash of the link
    source       TEXT NOT NULL,
    kind         TEXT NOT NULL,                     -- lab, press or community
    title        TEXT NOT NULL,
    link         TEXT NOT NULL,                     -- http(s) only
    summary      TEXT NOT NULL DEFAULT '',          -- plain text, never HTML
    published_at TIMESTAMPTZ NOT NULL,
    fetched_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_news_published ON news_items (published_at DESC);

-- Price history (0024): every price a model has had, written by a trigger on model_catalog / model_prices
CREATE TABLE price_versions (
    version_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scope             TEXT NOT NULL CHECK (scope IN ('catalog','provider')),
    model             TEXT NOT NULL,
    model_version     TEXT NOT NULL DEFAULT '',
    provider          TEXT NOT NULL,
    input_per_mtok    NUMERIC(12,6) NOT NULL,
    output_per_mtok   NUMERIC(12,6) NOT NULL,
    cache_read_per_mtok      NUMERIC(12,6),
    cache_write_5m_per_mtok  NUMERIC(12,6),
    cache_write_1h_per_mtok  NUMERIC(12,6),
    cache_basis       TEXT NOT NULL DEFAULT 'FAMILY_FACTOR' CHECK (cache_basis IN ('FAMILY_FACTOR','EXPLICIT')),
    modifiers         JSONB,
    effective_from    TIMESTAMPTZ NOT NULL DEFAULT now(),
    effective_to      TIMESTAMPTZ,
    source_kind       TEXT NOT NULL CHECK (source_kind IN ('SYNC','MANUAL','BACKFILL')),
    source_url        TEXT,
    checked_at        TIMESTAMPTZ,
    applicability     TEXT,
    CHECK (effective_to IS NULL OR effective_to >= effective_from)
);
CREATE UNIQUE INDEX uq_price_versions_open ON price_versions (scope, model, model_version, provider) WHERE effective_to IS NULL;
CREATE INDEX idx_price_versions_lookup ON price_versions (model, effective_from DESC);
ALTER TABLE runs ADD CONSTRAINT runs_price_version_fk FOREIGN KEY (price_version_id) REFERENCES price_versions(version_id);
CREATE INDEX idx_runs_price_version ON runs (price_version_id) WHERE price_version_id IS NOT NULL;
CREATE OR REPLACE FUNCTION mcm_record_price_version() RETURNS trigger AS $fn$
DECLARE
    v_scope   TEXT := TG_ARGV[0];
    v_model   TEXT;
    v_version TEXT := '';
    v_kind    TEXT := 'SYNC';
    v_same    BOOLEAN := TRUE;
BEGIN
    -- clock_timestamp(), not now(): now() is when the TRANSACTION began, which can be long before this change and
    -- would date it before calls that were already priced. Each table's own columns are read only inside its own branch: model_prices has no model_version or source.
    IF TG_OP = 'DELETE' THEN
        v_model := OLD.model;
        IF v_scope = 'catalog' THEN v_version := OLD.model_version; END IF;
        -- A deleted row ends the version in force: a removed price must stop pricing runs.
        UPDATE price_versions SET effective_to = clock_timestamp()
         WHERE scope = v_scope AND model = v_model AND model_version = v_version AND effective_to IS NULL;
        RETURN OLD;
    END IF;
    v_model := NEW.model;
    IF v_scope = 'catalog' THEN
        v_version := NEW.model_version;
        v_kind := NEW.source;
        IF TG_OP = 'UPDATE' THEN v_same := OLD.source IS NOT DISTINCT FROM NEW.source; END IF;
    END IF;
    IF NEW.price_in_per_mtok IS NULL OR NEW.price_out_per_mtok IS NULL THEN
        -- A price taken away ends the version in force too.
        UPDATE price_versions SET effective_to = clock_timestamp()
         WHERE scope = v_scope AND model = v_model AND model_version = v_version AND effective_to IS NULL;
        RETURN NEW;
    END IF;
    IF TG_OP = 'UPDATE'
       AND OLD.price_in_per_mtok IS NOT DISTINCT FROM NEW.price_in_per_mtok
       AND OLD.price_out_per_mtok IS NOT DISTINCT FROM NEW.price_out_per_mtok
       AND OLD.provider IS NOT DISTINCT FROM NEW.provider
       AND v_same THEN
        RETURN NEW;
    END IF;
    UPDATE price_versions SET effective_to = clock_timestamp()
     WHERE scope = v_scope AND model = v_model AND model_version = v_version AND effective_to IS NULL;
    INSERT INTO price_versions (scope, model, model_version, provider, input_per_mtok, output_per_mtok,
                                source_kind, source_url, checked_at, effective_from, applicability)
    VALUES (v_scope, v_model, v_version, NEW.provider, NEW.price_in_per_mtok, NEW.price_out_per_mtok, v_kind,
            CASE WHEN v_kind = 'MANUAL' THEN NULL ELSE 'https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json' END, clock_timestamp(), clock_timestamp(),
            CASE WHEN v_kind = 'MANUAL' THEN 'Entered by hand; not checked against a provider page'
                 ELSE 'Public list price from the source above; not a negotiated, discounted or invoice price' END);
    RETURN NEW;
END
$fn$ LANGUAGE plpgsql;
CREATE TRIGGER trg_catalog_price_version AFTER INSERT OR UPDATE ON model_catalog FOR EACH ROW EXECUTE FUNCTION mcm_record_price_version('catalog');
CREATE TRIGGER trg_provider_price_version AFTER INSERT OR UPDATE ON model_prices FOR EACH ROW EXECUTE FUNCTION mcm_record_price_version('provider');
CREATE TRIGGER trg_catalog_price_closed AFTER DELETE ON model_catalog FOR EACH ROW EXECUTE FUNCTION mcm_record_price_version('catalog');
CREATE TRIGGER trg_provider_price_closed AFTER DELETE ON model_prices FOR EACH ROW EXECUTE FUNCTION mcm_record_price_version('provider');

-- Official model notices (0026): what each provider's own deprecation page says, and when it was checked
CREATE TABLE notice_sources (
    source_id       TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    provider        TEXT NOT NULL,
    url             TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'NEVER' CHECK (status IN ('NEVER','OK','UNREADABLE','FETCH_FAILED')),
    last_checked_at TIMESTAMPTZ,
    last_ok_at      TIMESTAMPTZ,
    detail          TEXT,
    notice_count    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE model_notices (
    notice_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id     TEXT NOT NULL REFERENCES notice_sources(source_id) ON DELETE CASCADE,
    provider      TEXT NOT NULL,
    model         TEXT NOT NULL,
    status        TEXT NOT NULL,
    notice_date   DATE,
    wording       TEXT NOT NULL CHECK (wording IN ('not_sooner_than','tentative','earliest_possible','scheduled')),
    deprecated_on DATE,
    replacement   TEXT,
    section       TEXT,
    notice_url    TEXT NOT NULL,
    listed        BOOLEAN NOT NULL DEFAULT TRUE,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    checked_at    TIMESTAMPTZ NOT NULL
);
CREATE UNIQUE INDEX uq_model_notices ON model_notices (source_id, model, status, COALESCE(notice_date, DATE '0001-01-01'));
CREATE INDEX idx_model_notices_model ON model_notices (model) WHERE listed;

-- What each maker's own pricing page states (0028): the standard price per model, and when the page was read
CREATE TABLE price_sources (
    source_id       TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    provider        TEXT NOT NULL,
    url             TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'NEVER' CHECK (status IN ('NEVER','OK','UNREADABLE','FETCH_FAILED')),
    last_checked_at TIMESTAMPTZ,
    last_ok_at      TIMESTAMPTZ,
    detail          TEXT,
    model_count     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE official_prices (
    provider        TEXT NOT NULL,
    model           TEXT NOT NULL,
    input_per_mtok  NUMERIC(12,6),
    output_per_mtok NUMERIC(12,6),
    note            TEXT,
    read_at         TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (provider, model)
);

CREATE TABLE ingest_duplicates (                     -- how often an already-recorded call was sent again, per project and UTC day (0039)
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    day        DATE NOT NULL,
    duplicates INTEGER NOT NULL DEFAULT 0 CHECK (duplicates >= 0),
    PRIMARY KEY (project_id, day)
);

CREATE TABLE health_pending (                        -- a tool_result / api_error that arrived before its run; applied then deleted, purged after 10 minutes (0046)
    project_id  TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    request_id  TEXT NOT NULL,
    flag        TEXT NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, request_id, flag)
);

CREATE TABLE health_daily (                          -- API errors / refusals that never got a run, per project, UTC day, source and flag (0046)
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    day        DATE NOT NULL,
    source     TEXT NOT NULL,
    flag       TEXT NOT NULL,
    count      INTEGER NOT NULL DEFAULT 0 CHECK (count >= 0),
    PRIMARY KEY (project_id, day, source, flag)
);

CREATE TABLE plan_requests (                         -- a project owner asking for Pro; paid outside the app, switched by the server owner (0047)
    request_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id   TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    user_id      UUID REFERENCES users(user_id) ON DELETE SET NULL,
    status       TEXT NOT NULL DEFAULT 'pending'
        CONSTRAINT plan_requests_status_check CHECK (status IN ('pending','done','withdrawn')),
    requested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at  TIMESTAMPTZ
);
CREATE UNIQUE INDEX uq_plan_requests_pending ON plan_requests (project_id) WHERE status = 'pending';

CREATE TABLE email_outbox (                          -- emails waiting to be sent or already handled; sent rows purged after 30 days (0050)
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    kind            TEXT NOT NULL,
    recipient_email TEXT NOT NULL,
    subject         TEXT NOT NULL,
    body_text       TEXT NOT NULL,
    body_html       TEXT,
    category        TEXT NOT NULL
        CONSTRAINT email_outbox_category_check CHECK (category IN ('transactional','alert','digest')),
    status          TEXT NOT NULL DEFAULT 'pending'
        CONSTRAINT email_outbox_status_check CHECK (status IN ('pending','sent','failed','given_up','suppressed')),
    attempts        INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_error      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at         TIMESTAMPTZ,
    dedupe_key      TEXT UNIQUE,
    project_id      TEXT REFERENCES projects(project_id) ON DELETE SET NULL,
    org_id          UUID REFERENCES organisations(org_id) ON DELETE SET NULL
);
CREATE INDEX idx_email_outbox_due ON email_outbox (next_attempt_at) WHERE status IN ('pending','failed');
CREATE INDEX idx_email_outbox_sent ON email_outbox (sent_at);

CREATE TABLE email_suppressions (                    -- an address that gets no non-transactional mail of this category (unsubscribed or bounced); 'all' covers every category (0050)
    email           TEXT NOT NULL,
    category        TEXT NOT NULL,
    unsubscribed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    reason          TEXT NOT NULL DEFAULT 'unsubscribed',
    PRIMARY KEY (email, category)
);

CREATE TABLE plan_catalog (                          -- a plan a provider sells, with its dated price; org_id NULL = global default row (0055)
    catalog_id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                UUID REFERENCES organisations(org_id),
    plan_key              TEXT NOT NULL CHECK (length(plan_key) BETWEEN 1 AND 60),
    provider              TEXT NOT NULL CHECK (length(provider) BETWEEN 1 AND 60),
    name                  TEXT NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
    seat_kind             TEXT NOT NULL CONSTRAINT plan_catalog_seat_kind_check
                          CHECK (seat_kind IN ('individual','team_standard','team_premium','enterprise','api')),
    fee_usd_month         NUMERIC(10,2) CHECK (fee_usd_month IS NULL OR fee_usd_month >= 0),
    fee_note              TEXT,
    multiple_of_reference NUMERIC(8,2),
    allowance_usd_week    NUMERIC(12,4),
    allowance_usd_month   NUMERIC(12,4),
    allowance_source      TEXT NOT NULL DEFAULT 'unknown' CONSTRAINT plan_catalog_allowance_source_check
                          CHECK (allowance_source IN ('published','typed','calibrated','unknown')),
    min_seats             INTEGER,
    max_seats             INTEGER,
    source_label          TEXT,
    source_url            TEXT,
    as_of                 DATE,
    label                 TEXT,
    archived_at           TIMESTAMPTZ,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_plan_catalog_key ON plan_catalog (COALESCE(org_id, '00000000-0000-0000-0000-000000000000'::uuid), plan_key);

CREATE TABLE org_accounts (                          -- one thing a company pays a provider for: an API key or a group of seats; never a person's login (0055)
    account_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                  UUID NOT NULL REFERENCES organisations(org_id),
    name                    TEXT NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
    provider                TEXT NOT NULL CHECK (length(provider) BETWEEN 1 AND 60),
    kind                    TEXT NOT NULL CONSTRAINT org_accounts_kind_check CHECK (kind IN ('api_key','seat_group','other')),
    plan_id                 UUID REFERENCES plan_catalog(catalog_id),
    seats                   INTEGER CHECK (seats IS NULL OR seats >= 0),
    fee_usd_month_override  NUMERIC(10,2) CHECK (fee_usd_month_override IS NULL OR fee_usd_month_override >= 0),
    billing_cadence         TEXT NOT NULL DEFAULT 'monthly' CONSTRAINT org_accounts_cadence_check CHECK (billing_cadence IN ('monthly','annual')),
    renewal_date            DATE,
    home_node_id            UUID REFERENCES teams(team_id),
    archived_at             TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_org_accounts_org ON org_accounts (org_id) WHERE archived_at IS NULL;

CREATE TABLE org_account_nodes (                     -- how many of an account's seats sit in which group; typed numbers, effective-dated (0055)
    seat_group_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id     UUID NOT NULL REFERENCES org_accounts(account_id),
    node_id        UUID NOT NULL REFERENCES teams(team_id),
    seats          INTEGER NOT NULL CHECK (seats >= 0),
    effective_from DATE NOT NULL DEFAULT CURRENT_DATE,
    effective_to   DATE,
    CHECK (effective_to IS NULL OR effective_to >= effective_from)
);
CREATE INDEX idx_org_account_nodes_node ON org_account_nodes (node_id);
CREATE INDEX idx_org_account_nodes_account ON org_account_nodes (account_id);

ALTER TABLE projects ADD COLUMN account_id UUID REFERENCES org_accounts(account_id);   -- the account a project bills under (0055)
CREATE INDEX idx_projects_account ON projects (account_id) WHERE account_id IS NOT NULL;
ALTER TABLE team_limits ADD COLUMN seat_group_id UUID REFERENCES org_account_nodes(seat_group_id);   -- (0055)

CREATE TABLE team_extra_usage (                      -- extra usage a group paid beyond its plan in a month, as typed (0055)
    team_id             UUID NOT NULL REFERENCES teams(team_id),
    month               DATE NOT NULL,
    extra_usage_usd     NUMERIC(12,2) NOT NULL CHECK (extra_usage_usd >= 0),
    extra_price_vs_list NUMERIC(6,3),
    PRIMARY KEY (team_id, month)
);

CREATE TABLE advisor_settings (                      -- the plan advisor's per-group knobs (0055)
    org_id                    UUID NOT NULL REFERENCES organisations(org_id),
    team_id                   UUID NOT NULL REFERENCES teams(team_id),
    skew_k                    NUMERIC(5,2) NOT NULL DEFAULT 1.6 CHECK (skew_k >= 1),
    growth_pct                NUMERIC(5,1) NOT NULL DEFAULT 25 CHECK (growth_pct >= 0),
    all_use_tracked_confirmed BOOLEAN NOT NULL DEFAULT false,
    PRIMARY KEY (org_id, team_id)
);

CREATE TABLE advisor_scenarios (                     -- an admin's saved plan choices per group (0055)
    scenario_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id      UUID NOT NULL REFERENCES organisations(org_id),
    name        TEXT NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
    choices     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by  UUID REFERENCES users(user_id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_advisor_scenarios_org ON advisor_scenarios (org_id);

CREATE TABLE plan_advice_snapshots (                 -- what the advisor said about a group at a moment (0055)
    snapshot_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              UUID NOT NULL REFERENCES organisations(org_id),
    team_id             UUID NOT NULL REFERENCES teams(team_id),
    computed_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    seat_group_ids      JSONB NOT NULL DEFAULT '[]'::jsonb,
    recommended_plan_id UUID REFERENCES plan_catalog(catalog_id),
    cost_now            NUMERIC(12,2),
    cost_recommended    NUMERIC(12,2),
    saving_low          NUMERIC(12,2),
    saving_base         NUMERIC(12,2),
    saving_high         NUMERIC(12,2),
    confidence          TEXT,
    reasons             JSONB NOT NULL DEFAULT '[]'::jsonb,
    inputs_hash         TEXT,
    rule_version        TEXT,
    applied_at          TIMESTAMPTZ
);
CREATE INDEX idx_plan_advice_snapshots_team ON plan_advice_snapshots (team_id, computed_at);

-- Join codes and the seat project's company link (0056)
CREATE TABLE join_codes (                            -- a single-use code swapped in a terminal for a private seat project and key; only the hash is stored
    code_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code_hash      TEXT NOT NULL UNIQUE,
    org_id         UUID NOT NULL REFERENCES organisations(org_id),
    team_id        UUID REFERENCES teams(team_id),
    user_id        UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    role           TEXT NOT NULL CONSTRAINT join_codes_role_check CHECK (role IN ('owner','admin','member','viewer')),
    made_by        UUID REFERENCES users(user_id) ON DELETE SET NULL,
    intended_email TEXT,
    intended_name  TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at     TIMESTAMPTZ NOT NULL,
    used_at        TIMESTAMPTZ,
    withdrawn_at   TIMESTAMPTZ
);
CREATE INDEX idx_join_codes_person ON join_codes (org_id, user_id) WHERE used_at IS NULL AND withdrawn_at IS NULL;
ALTER TABLE projects ADD COLUMN seat_org_id UUID REFERENCES organisations(org_id);   -- the company a seat project was made for; never returned to a company screen (0056)
CREATE UNIQUE INDEX uq_projects_seat ON projects (owner_user_id, seat_org_id) WHERE kind = 'seat' AND seat_org_id IS NOT NULL;
ALTER TABLE org_invites ADD COLUMN token_enc TEXT;          -- the invite token, encrypted, so the link can be shown again (0056)
ALTER TABLE org_invites ADD COLUMN refreshed_at TIMESTAMPTZ;

CREATE TABLE org_notification_settings (            -- which in-app heads-up kinds a company turned off, and its digest wish (0059)
    org_id     UUID PRIMARY KEY REFERENCES organisations(org_id) ON DELETE CASCADE,
    kinds_off  JSONB NOT NULL DEFAULT '[]'::jsonb,
    digest     TEXT NOT NULL DEFAULT 'off' CONSTRAINT org_notification_settings_digest_check CHECK (digest IN ('off','daily','weekly')),
    updated_by UUID REFERENCES users(user_id) ON DELETE SET NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE org_alert_mutes (                      -- a heads-up snoozed until a time, or a whole kind muted (0059)
    mute_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id     UUID NOT NULL REFERENCES organisations(org_id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    group_id   UUID REFERENCES teams(team_id) ON DELETE CASCADE,
    mode       TEXT NOT NULL CONSTRAINT org_alert_mutes_mode_check CHECK (mode IN ('snooze','mute')),
    until      TIMESTAMPTZ,
    created_by UUID REFERENCES users(user_id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT org_alert_mutes_until_check CHECK ((mode = 'snooze') = (until IS NOT NULL))
);
CREATE UNIQUE INDEX uq_org_alert_mutes ON org_alert_mutes (org_id, kind, mode, COALESCE(group_id, '00000000-0000-0000-0000-000000000000'::uuid));

CREATE TABLE org_chat_channels (                    -- a company's Slack or Teams incoming webhook, encrypted (0061)
    org_id       UUID PRIMARY KEY REFERENCES organisations(org_id) ON DELETE CASCADE,
    service      TEXT NOT NULL CONSTRAINT org_chat_channels_service_check CHECK (service IN ('slack','teams')),
    url_encrypted TEXT NOT NULL,
    url_last4    TEXT NOT NULL,
    fail_count   INTEGER NOT NULL DEFAULT 0,
    last_error   TEXT,
    last_ok_at   TIMESTAMPTZ,
    baseline_at  TIMESTAMPTZ,
    connected_by UUID REFERENCES users(user_id) ON DELETE SET NULL,
    connected_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE org_chat_posts (                       -- one row per heads-up posted to the channel, so each is posted once (0061)
    org_id       UUID NOT NULL REFERENCES organisations(org_id) ON DELETE CASCADE,
    alert_key    TEXT NOT NULL,
    status       TEXT NOT NULL CONSTRAINT org_chat_posts_status_check CHECK (status IN ('pending','sent','failed','skipped')),
    attempts     INTEGER NOT NULL DEFAULT 0,
    last_attempt_at TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (org_id, alert_key)
);


CREATE TABLE org_domains (                          -- a company's email domain, proved by a DNS TXT record, for auto-join (0060)
    domain_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id            UUID NOT NULL REFERENCES organisations(org_id) ON DELETE CASCADE,
    domain            TEXT NOT NULL CONSTRAINT org_domains_domain_check CHECK (domain = lower(domain) AND domain LIKE '%.%'),
    token             TEXT NOT NULL,
    verified_at       TIMESTAMPTZ,
    auto_join_enabled BOOLEAN NOT NULL DEFAULT false,
    landing_group_id  UUID REFERENCES teams(team_id) ON DELETE SET NULL,
    created_by        UUID REFERENCES users(user_id) ON DELETE SET NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_org_domains UNIQUE (org_id, domain),
    CONSTRAINT org_domains_switch_check CHECK (NOT auto_join_enabled OR verified_at IS NOT NULL)
);
CREATE UNIQUE INDEX uq_org_domains_verified ON org_domains (domain) WHERE verified_at IS NOT NULL;

CREATE TABLE group_daily_trends (                    -- daily list-price spend and calls per company group (0058)
    org_id       UUID NOT NULL REFERENCES organisations(org_id) ON DELETE CASCADE,
    group_id     UUID NOT NULL REFERENCES teams(team_id) ON DELETE CASCADE,
    day          DATE NOT NULL,
    spend        NUMERIC(14,4) NOT NULL DEFAULT 0 CONSTRAINT group_daily_trends_spend_check CHECK (spend >= 0),
    calls        INT NOT NULL DEFAULT 0 CONSTRAINT group_daily_trends_calls_check CHECK (calls >= 0),
    refreshed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_group_daily_trends PRIMARY KEY (group_id, day)
);
CREATE INDEX idx_group_daily_trends_org_day ON group_daily_trends (org_id, day DESC);
