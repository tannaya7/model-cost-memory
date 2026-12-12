# Architecture

A **modular monolith with background workers**: one Python codebase, run as three processes plus a static web app that
share one PostgreSQL database and talk through a **transactional outbox** instead of a message
broker. The system **observes AI calls and never intercepts them**.

The illustrated version, with a walkthrough and glossary, is
[`Architecture_Overview.pdf`](Architecture_Overview.pdf).

![System architecture](assets/diagrams/architecture_overview_v3.png)

## What each numbered arrow means

| # | Path | What happens |
|---|---|---|
| 1 | Production | The customer's app calls the AI provider exactly as before. We are never in this path |
| 2 | Write | `RunRecorder` sends a copy of the run (prompt, model, exact version, tokens, cost, latency, output) to `POST /v1/runs` in the background, adding under 5 ms |
| 3 | Write | The API checks pass/fail, then saves the run **and** an outbox row in one transaction and replies `202` |
| 4 | Write | The sync worker claims outbox rows with `SELECT … FOR UPDATE SKIP LOCKED` |
| 5 | Write | It embeds each prompt and stores the embedding in pgvector |
| 6 | Maintenance | Decay, consolidation and the regression check run on the stored runs |
| 7 | Maintenance | Trials replay sampled runs on new or candidate models: the only calls we make, always under a budget |
| 8 | Maintenance | Regression alerts are pushed to the project's webhook |
| 9 | Read | The engineer asks: which model, did it break, why did it change, what does each job cost |
| 10 | Read | People use the web app (Google sign-in; a user sees only their own projects). Visitors cannot spend the budget |
| 11 | Maintenance | Catalog sync reads a public model list daily for prices and retirement dates |

## Three independent paths

| Path | Trigger | Steps |
|---|---|---|
| **Write** | Every model call | Validate → pass/fail check (answer key, tests in a sandbox, or schema) → run + outbox row in one transaction → `202` → worker indexes it |
| **Read** | Someone asks | Load checked runs → weight by freshness → group by model, drop retired models → evidence floor → 95% intervals → tolerance rule → lowest cost per success → verdict with failing runs and a savings forecast. The per-model sums are one Postgres pass in hour buckets, not one Python object per run. Cached for 5 minutes against a fingerprint of the runs; a job slower than 250 ms to compute gets its last verdict (at most a minute old) while the new one is computed in the background. Never writes |
| **Maintenance** | Scheduler | Decay (hourly) · consolidation and regression sweep (every 15 min) · trials (every 30 s, queued) · alert delivery (every minute) · catalog sync (daily) |

They share only the database, so a slow trial never slows recording and a burst of runs never
slows answers. Each process keeps a small connection pool (`DB_POOL_SIZE` 3 + `DB_MAX_OVERFLOW` 2), and only one
scheduler runs jobs at a time: it holds a Postgres advisory lock for its lifetime, and a second one waits as a
standby, so a trial can never be started twice.

**Life of a run:** `CAPTURED → CHECKED → INDEXED → CONSOLIDATED → ARCHIVED` (failure:
`INGESTION_FAILED`). Archived runs are never deleted; they stop counting.

**Calls with no task name (call groups).** The zero-code recorder package (see README, "Zero-code auto-capture") sends no job by default: it patches the provider libraries (or raw fetch/httpx/requests when opted in) and sends model, usage, timing, `group_key` and `call_site`. Only the developer's fixed instruction text is fingerprinted; end-user text and answers leave the app only with `TOKENHERON_SEND_TEXT=true`, after redaction. A call may carry `group_key` instead of `job`: the recorder's SHA-256 of the
developer's fixed instruction text, plus `call_site` (file and function). The server re-keys it per project
(`HMAC(derive(SECRET_KEY, "group-fp/<project_id>"), key)`, stored in `call_groups.group_key` with `key_id`) and routes:
explicit job, else the group's saved task, else the call is held in a candidate group (`runs.job_id` NULL, outcome
UNKNOWN, not queued for indexing). Held calls count in no task, alert, recommendation or trial; only the spend totals show
them as "Unnamed calls". A person names a group (new task or an existing one), merges it into another, or ignores it;
naming moves the stored calls in one transaction and later calls route automatically. Nothing becomes an AI task without a person's action; an optional explicit `job` label (`task("name")`) must name an existing task. End users' text is never used to
group; the fingerprint is never returned by the API or written to logs, flow events or the outbox, and is kept as long as run text
(a group nobody named and unseen for 90 days loses its key; named groups keep theirs). At most 200 candidate groups per
project; further new ones share one "(overflow)" group.

## Core formulas

```
freshness            R(t) = e^(-t / S),  S = importance × 30 × version_factor
                     version_factor = 1.00 current, 0.25 superseded (fades ~4× faster)
weighted pass rate   Σ(R × passed) / Σ R, with S = 30 × version_factor (importance decides archiving,
                     never the average or the trial sample: an outcome-dependent weight biases both)
cost per run         usage × catalog price (input, output incl. thinking, cache read, cache write)
cost per success     mean cost / weighted pass rate
pass-rate interval   Wilson 95%, over the Kish effective sample size (Σ R)² / Σ R²
tolerance rule       a model is GOOD_ENOUGH when we are sure at 0.95 (high confidence, about 97.5%
                     one-sided) that it is at most 3 points worse
                     than the best (Newcombe interval of the difference), CLEARLY_WORSE when sure
                     it is more, UNSURE otherwise (a trial settles it)
recommendation       lowest cost per success among GOOD_ENOUGH models, never RETIRED;
                     INSUFFICIENT_EVIDENCE until a model reaches the evidence floor. A DOWNGRADE also
                     needs the pick shown within 3 points of the model in use, not only of the best;
                     otherwise HOLD and trial it. A model in use that measures more than 3 points
                     behind the best, unproven, gets the best model trialed to settle it
switch confidence    advising a move to a cheaper model not advised before needs SWITCH_CONFIDENCE 0.99
                     (very high confidence, about 99.5% one-sided; the level is two-sided, see
                     stats.py confidence_words), keeping advice already given 0.95 (high confidence,
                     about 97.5% one-sided): the verdict is recomputed daily, and at 0.95
                     alone a world where nothing changed saw ~6 changes of advice per 120 days and,
                     on 0.5% of days, a model outside the margin; at 0.99, 2-3 changes and none
options              a run may name its reasoning effort; each model + effort is its own option
                     ("sonnet-5@low" next to "opus-5-5@medium"), runs without one are the model alone
usage limit          window = [resets_at − window_hours, resets_at), rolled forward by whole windows;
                     use = list-price $, tokens or requests in the window (only one model's, if scoped);
                     pace = use over the last 1/7 of a window (a day of a week); runs out early when
                     (size − used) / pace < hours to the reset. A plan shown only as a percentage is
                     calibrated from the user's reading: size = $ recorded in that window before the
                     reading ÷ the share read. Suggestions: the engine's DOWNGRADE (very high confidence, about 99.5% one-sided) per job, or, for
                     a one-model limit, the cheapest other option judged good enough
savings forecast     saving = (cost per success now − recommended) × successes per month;
                     extra failures = (pass rate now − recommended) × runs per month, with its interval
regression           one-sided two-proportion z-test, the current version against the one it replaced,
                     within each input-size band (< 8k, 8k-32k, > 32k tokens in) and weighted by the new
                     version's mix: drop = Σ w_b (p_old,b − p_new,b), var = Σ w_b² p̄_b(1 − p̄_b)(1/n_old,b
                     + 1/n_new,b), so inputs that merely got longer are not a drop (one band: the plain
                     test). p < boundary AND drop ≥ 3 points AND ≥ 30 runs a side. The sweep checks
                     daily, so the boundary is strict early (z ≥ z₀.₀₀₅ × √(500 / n), but never past
                     p < 0.0001) and p < 0.005 from 500 runs on the new version
silent drop          same version, last 28 days (≥ 20 with runs) split in half, compared band by band as
                     above: p < 0.001 AND drop ≥ 3 points, plus a standardized one-sided CUSUM over the
                     second half against what the first half's band rates predict for each day's own
                     mix (k = 0.5, h = 4)
trial call         output limit = max(4 × the source run's output, 500 tokens); an answer cut off at it
                     is UNKNOWN, not FAIL. Prompts sampled uniformly (importance over-sampled failures ~3×)
trial spend        each call reserves its worst case (input × price + output limit × price). Before it:
                     spend + this call > budget (or month + this call > cap): stop; spend + reserved +
                     this call > budget or cap: wait for a call in flight to settle; otherwise go
```

Measured on the simulated-time harness (`scripts/simulate.py`, 100 trials each, 50 runs a day, watched 14
days after a version change and 28 after a silent drop): version regressions of 5 points caught 93/100
(likely 86-97%) and of 10 points 100/100, a 10-point one the day after the upgrade, with 2 false alarms in
100 controls; silent drops of 5 points caught 77/100, of 10 points 100/100, with 1 false alarm in 100. At
100 runs a day silent 5-point drops are caught 100/100 (median 8 days), so the stated target is 90% once a
job has about 100 runs a day, with no false alarm in 100 controls there. With inputs drifting harder (long
documents from 10% to 50% of the mix, `--drift`), false alarms stay at 2/100 for upgrades and 1/100 for silent
controls, and 5-point drops are caught 81/100 and 65/100; comparing all runs together instead of band by band
false-alarmed in 14/20 and 9/20 of those controls. An earlier 68% came from trials that ended 14 days after the drop, before the
28-day window could split it cleanly, not from the detector. The earlier rule (a fixed p < 0.05 checked daily, 5-point minimum) looked
alarm-free over 20 trials, but over 20,000 simulated ones it raised a false alarm on 7% of unchanged
upgrades. Results in `reports/`.

The held-out check (`scripts/holdout_check.py`, `reports/holdout_check.md`) scores the engine's pick on
prompts it never saw. It found that with little evidence the luckiest model could be recommended without
being compared with the model in use (8% of picks at 25 runs were more than 3 points worse than the best),
which is why a DOWNGRADE now needs that comparison.

## Five design decisions

| Decision | Why |
|---|---|
| **Observe, never intercept** | If this system goes down, the customer's app keeps working |
| **Modular monolith** | One codebase, clear modules, three processes and a static web app. Microservices are overkill for this scale |
| **Transactional outbox, no broker** | Nothing is lost or processed twice, with no Kafka/RabbitMQ to run. The database is the queue |
| **Three independent paths** | Each can be slow or fail without dragging the others down |
| **Swappable storage** | `VectorStoreClient` interface (pgvector now, Chroma as a fallback) |

## Security and abuse limits

| Risk | What stops it |
|---|---|
| A webhook or trial URL pointing inside the server's network (metadata service, database) | `urls.py`: every address the host resolves to must be public, checked when saved and again before each call (DNS rebinding); redirects are not followed. `ALLOW_PRIVATE_URLS=true` lifts it for development or a local Ollama, and is refused on an https server |
| A flood of requests or huge bodies | `ratelimit.py`: a token bucket per project key (1,200/min) or per IP without one (120/min) on `/v1` and `/auth`; bodies over 5 MB refused (also in Caddy); at most 200,000 runs per project per day |
| Many people watching the live flow | one shared poller per watched project (`pipeline/flow_hub.py`) instead of a query per viewer per second; 3 live views per IP, 200 in all |
| The public demo exposing the operator's account | the demo reads only the pages it shows; trial history, key status and the trial cap answer 403 |
| A weak or development configuration on a public server | the API and the scheduler refuse to start when `PUBLIC_URL` is https and `SECRET_KEY` is missing, or with `DEV_LOGIN` or `ALLOW_PRIVATE_URLS` on, or with `DEMO_PROJECT_ID` set without `DEMO_PROJECT_IS_SYNTHETIC=true`; a `SECRET_KEY` must be 32+ characters (`config.py` `startup_problems`) |
| One key used for two jobs | cookies and stored provider keys use different keys derived from `SECRET_KEY` (HMAC); keys stored before the split still decrypt |
| A runaway trial answer or a free quota emptied in a burst | every trial call has an output limit and reserves its worst case; calls start at least 1 s apart, back off on 429 (Retry-After up to 5 min, with jitter) |
| Customers' prompts kept forever, or a customer asking for erasure | `retention.py`: a run's prompt, answer, tool calls, answer key and embedding are cleared after the project's `content_retention_days` (30 by default, never more than 90) by a nightly job, keeping the figures the statistics use; `DELETE /v1/projects/{id}` (owner, with `?confirm=`) or `scripts/delete_project.py` removes a project and everything under it in one transaction |
| Another site framing the app or injecting script | Caddy sends a strict `Content-Security-Policy` (scripts and data from this origin only, `frame-ancestors 'none'`), `X-Frame-Options: DENY`, HSTS and `nosniff` |
| A database left on a default password | `docker-compose.yml` refuses to start without `POSTGRES_PASSWORD`; the database port is bound to localhost |
| A dependency changing or turning vulnerable between builds | every Python version is pinned in `requirements-lock.txt` (installed by CI and the image), npm in `package-lock.json`; CI runs `pip-audit` and `npm audit`, and Dependabot proposes updates weekly |
| A stopped scheduler or failing job going unnoticed | every scheduled job leaves a heartbeat (`heartbeat.py`); `GET /healthz/scheduler` answers 503 when one is overdue, for an uptime monitor, and `OPERATOR_WEBHOOK_URL` hears about each failure |
| A news feed sending hostile XML, huge bodies or script links | feeds are a fixed list in `news/feeds.py`, never user input; parsed with `defusedxml` (no entity expansion), bodies over 3 MB refused, summaries reduced to plain text, only http(s) links kept; refreshes at most once every 10 minutes |
| Losing the server and its backups together | `deploy/backup.sh` copies each nightly dump off the machine (`BACKUP_REMOTE`, an rclone crypt remote) and pings `BACKUP_PING_URL`, so a backup that stops is noticed |

The limits live in the one API process's memory; behind several API processes each would count on its own.

## Data model

The authoritative schema is [`db/schema.sql`](../db/schema.sql): `users`, `projects`, `provider_keys`,
`jobs`, `retests`, `runs`, `recommendations`, `outbox`, `model_catalog`, `model_prices`, `alerts`, `flow_events`, `usage_limits`, `recommendation_summaries`, `scheduler_heartbeats`, `news_items`, and, added later,
`price_versions`, `price_sources`, `official_prices`, `notice_sources`, `model_notices`, `task_summaries`, `organisations`, `memberships`,
`org_invites`, `org_events`, `org_notice_acks` and `ingest_duplicates`.

- `recommendations.consolidated_from` links a conclusion to every run behind it.
- `recommendations.superseded_by_id` links it to the conclusion that replaced it, with a date and
  reason, so history is never overwritten.
- `runs.model_version` is the provider-resolved snapshot; decay and regression tests key on it.
- `runs.run_id` is generated by the SDK, so a retried send hits the same row and never double-counts.
- `runs.embedding` (a pgvector column with an HNSW index) holds the prompt embedding the sync worker writes.
- `runs.embedding_model` records which embedder wrote each vector. Vectors from different embedders are never
  compared or reused, and a stored vector is reused for the same prompt in the same project, so a prompt is
  never embedded twice, even across restarts.
- `projects.store_tool_arguments` (off by default) decides whether tool-call arguments are kept. By default only
  each tool's name and call id are stored; the SDK and the server both enforce it.
- `runs.outcome` and `runs.outcome_reason` are resolved by the job's checker, never supplied by the client.
- `model_catalog` has one row per model name; `model_prices` has each provider's own price for it, because the
  same open-weight model is sold by several providers at different prices. A run that names its `provider` is
  priced from `model_prices`; one that does not, from the catalog. A hand-entered (MANUAL) catalog price wins.
- Providers also retire the same model on different dates (Vertex AI retired gemini-2.5-flash on 20 Oct 2026; the
  Gemini API still serves it), so `model_prices` keeps each provider's shutdown date and a job's model status is
  read for the provider its runs name (`catalog/lifecycle.py`). Without a provider, a model one provider retired
  but others still serve is DEPRECATED with a note, never RETIRED.
- `runs.cost_usd` is NULL when the model has no catalog price and the client sent none: unknown, never "free".
  Costs are averaged over priced runs only, and spend reports how many runs it could not price.
- `runs.embedding_model` names the embedder with its pinned weights (`minilm@<revision>`), so upgrading the model
  never reuses vectors from the old one.
- `runs.expected` keeps an answer key only when the job has trial consent, because a replayed run can only be
  checked against the same answers. Otherwise the answers are used for the check and dropped.
- `recommendations.current_model` records what production used when a verdict was made, so history can say what
  was recommended instead of what.
- `alerts.dedupe_key` (one open alert per finding) and `delivery_attempts` / `next_attempt_at` (webhook retries with
  backoff, sent in parallel); after 10 failed attempts `delivery_failed_at` records that delivery gave up, and saving a
  new webhook URL tries again. The reason (`last_error`) stays on the server. Payloads are signed with `projects.webhook_secret` (HMAC-SHA256, header `X-TokenHeron-Signature`) and carry a
  one-line `text`/`content` message, so a Slack, Discord, Google Chat or Mattermost incoming webhook works directly.
- `retests` records each replay: trigger (`MANUAL`, `NEW_MODEL`, `UNSURE`, `FIRST_KEY`), budget, spend, progress and
  why it stopped. `provider_keys` holds the customer's key for trials, encrypted with a key derived from the server's
  `SECRET_KEY` (a different one signs cookies); only the last four characters are ever shown.
- `recommendation_summaries` stores the optional two-sentence summary once per verdict (job, summary model, prompt
  version and what the verdict says, not its exact figures), with a server-wide daily limit on calls.
- `users` and `projects.owner_user_id`: Google sign-in; a signed-in user sees only their own projects.
- `runs.content_removed_at` marks a run whose prompt, output, tool calls, answer key and embedding were cleared
  under `projects.content_retention_days`; `runs.prompt` is then null, and trials and similar-run search skip it.
- `scheduler_heartbeats` holds when each scheduled job last succeeded or failed, read by `/healthz/scheduler`.
- `news_items` holds AI headlines from a fixed list of public feeds (plain-text summaries, http(s) links only),
  shared by every project and kept 30 days; whether a story names a project's models is worked out when listing.
- `flow_events` is the live data-flow view's trail (`sdk → api → check → index → consolidate`), written in the same
  transaction as each step and deleted after a day.
- `runs.feature` (0038) is the customer's own optional label for the feature behind a call: never inferred from text, not verified.
  `runs.data_flags` (0039) lists doubtful usage found when the call was recorded (a provider total that differs from its parts, impossible
  reasoning or cache splits, an unreadable layout); a flagged call is kept in every total and shown on the Data coverage page. A call that is
  sent again with the same `run_id` is ignored and counted in `ingest_duplicates`, per project and UTC day.
- `runs.price_version_id` keeps the dated list price that priced a call, so its cost can be reproduced after the catalog moves on. Prompt
  hashes are HMAC-SHA256 with a per-project key derived from `SECRET_KEY`, which must be the same when migrating and when running.
- The schema changes only through Alembic migrations (`migrations/versions/`). `db/schema.sql` is the reference
  snapshot, and a test fails if it disagrees with the migrations or the models.

## API

Every `/v1` route acts on one project and only sees that project's data: the one whose key is sent
(`X-API-Key: <key>` or `Authorization: Bearer <key>`: the SDK and scripts), or, for a signed-in user, the one
they own named in `X-Project-Id`. If `DEMO_PROJECT_ID` is set, anyone may read that one project, never change it; on a public https server this also needs `DEMO_PROJECT_IS_SYNTHETIC=true`, confirming the project holds only sample data.
The machine-readable contract is [`contract/openapi.json`](../contract/openapi.json).

| Method | Path | Purpose | Built |
|---|---|---|---|
| `GET` | `/healthz` | Liveness and database check (no key) | W2 |
| `GET` | `/healthz/scheduler` | 503 when a scheduled job is overdue; job names and ages only (no key) | W12 |
| `GET` | `/v1/jobs` | Jobs with run counts, in total and per state | W2 |
| `POST` | `/v1/jobs` | Define a job and its success check | W3 |
| `GET` | `/v1/runs` | Recorded runs, newest first, filtered and paged; `?recommendation=` lists a verdict's runs | W2, W8 |
| `POST` | `/v1/runs` | Record a run (idempotent by `run_id`; answers 202) | W3 |
| `GET` | `/v1/runs/{id}` | One run in full, with why it passed or failed | W4 |
| `POST` | `/v1/runs/{id}/label` | Supply a late outcome label | W4 |
| `GET` | `/v1/models` | Model catalog: price, status and shutdown dates | W6 |
| `GET` | `/v1/jobs/{job}/recommendation` | Cheapest model that passes, with evidence, forecast and optional summary | W7, W8 |
| `GET` | `/v1/insights/spend` | Spend by job | W7 |
| `GET` | `/v1/insights/daily` | Runs, outcomes and spend per day, job and model (`?days=`, `?job=`): the web app's charts over time | W12 |
| `GET` | `/v1/jobs/{job}/history` | Every verdict, newest first: what changed, when and why (recursive SQL) | W8 |
| `GET` | `/v1/jobs/{job}/regressions` | The job's alerts (open by default) | W9 |
| `GET` | `/v1/alerts` | Every job's alerts in the project | W9 |
| `POST` | `/v1/alerts/{id}/resolve` | Mark an alert handled | W9 |
| `POST` | `/v1/jobs/{job}/retest` | Queue a trial of a candidate, under a budget; 409 with a reason code when it cannot start | W10 |
| `GET` | `/v1/jobs/{job}/retest/{id}` | Trial progress and spend so far (the page polls it every 2 s) | W10 |
| `GET` | `/v1/jobs/{job}/retests` | The job's trials | W10 |
| `GET` | `/v1/retest/limits` | Monthly cap, spend this month, and whether the provider key is given | W10 |
| `PUT` / `DELETE` | `/v1/provider-key` | Give or remove the key trials use (asked for when first needed) | W10 |
| `GET` / `POST` | `/v1/limits` | Usage limits, each with its forecast (runs out before the reset?) and what to change per job | after W12 |
| `PUT` | `/v1/limits/{id}/used` | A plan shown only as a percentage: the share used now | after W12 |
| `DELETE` | `/v1/limits/{id}` | Remove a limit | after W12 |
| `GET` | `/auth/config` | Which sign-in this server offers | W11 |
| `GET` | `/auth/google/login`, `/auth/google/callback` | Google sign-in; sets the session cookie | W11 |
| `POST` | `/auth/dev/login` | Development only (`DEV_LOGIN=true`): sign in by email | W11 |
| `POST` | `/auth/logout` | End the session | W11 |
| `GET` | `/v1/me` | The signed-in user | W11 |
| `GET` / `POST` | `/v1/projects` | The user's own projects; create one (its key is returned once) | W11 |
| `GET` / `PATCH` | `/v1/projects/{id}` | Name, alert webhook, monthly trial cap, trial switch, days run content is kept | W11, W12 |
| `DELETE` | `/v1/projects/{id}?confirm={id}` | Delete the project and everything recorded under it | W12 |
| `GET` | `/v1/news` | Latest AI news from public feeds, with stories naming this project's models marked; `?mine=`, `?source=`, `?model=` (an alert's model), `?job=` (a job's models), `?since=`/`?until=` | W12 |
| `POST` | `/v1/news/refresh` | Fetch the feeds now, at most once every 10 minutes across everyone | W12 |
| `POST` | `/v1/projects/{id}/key` | A new project key, shown once; the old one stops working | W11 |
| `GET` | `/v1/jobs/{job}/insights` | Cost per success per model; pass rate by input size and prompt version | W11 |
| `GET` | `/v1/flow` | The live data-flow trail, polled | W12 |
| `GET` | `/v1/flow/stream` | The same as Server-Sent Events (resumes from `Last-Event-ID`) | W12 |

### Added since week 12

Listed from [`contract/openapi.json`](../contract/openapi.json), which is the authority. Every `/v1/insights` read follows the same rules as the
rest: one project, no prompt text, costs are list-price estimates (never an invoice), an unknown cost is never counted as zero. Exports
(`.../export.csv`) are for admins and owners only, neutralize text a spreadsheet could run as a formula, and add an audit event for company projects.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/v1/insights/agent-task` | One task as a tree: each recorded call with its parent and children, unlinked and unstructured calls apart, totals that count each call once, and any possible repeated call with the calls themselves as evidence. |
| `GET` | `/v1/insights/agent-tasks` | The project's largest tasks (calls sharing a trace id), with what each measured, how much of its structure is known, any possible repeated call at the chosen threshold, and cohorts of equivalent tasks. |
| `GET` | `/v1/insights/agents` | Tokens and spend per agent, the ten heaviest traces (with a retry-loop flag), and what tool definitions add to each call. |
| `GET` | `/v1/insights/changes` | What changed between the last `days` whole days and the same number of days before: calls, tokens, cached share, repeated calls, model mix, task mix and spend, with coverage and missing data, plus what else the product... |
| `GET` | `/v1/insights/cost-receipt` | How the spend figure is worked out: currency and period, passed / failed / unchecked / left-out calls, how many are unpriced, the dated list prices used, and cost per correct answer with its formula. |
| `GET` | `/v1/insights/coverage` | How complete and reliable the records TokenHeron RECEIVED are: attempts, usage, prices, checks, duplicates and flagged calls, each with its denominator and the reason it is doubtful. |
| `GET` | `/v1/insights/export.csv` | The project's daily figures as a CSV file, for admins and owners: one row per day, AI task and model, for exactly the period and filters asked for. |
| `GET` | `/v1/insights/features` | Calls, tokens, list-price cost and checked answers for each feature label your app sent, with the calls that carried no label shown as their own row. |
| `GET` | `/v1/insights/features/export.csv` | Cost by feature label as a CSV file, for admins and owners: one row per label, with calls, tokens, list-price cost, unpriced calls and cost per correct answer. |
| `GET` | `/v1/insights/planner` | What a task might cost at traffic levels you type, from its own recorded calls: list-price scenarios with a range where the data supports one. |
| `GET` | `/v1/insights/planner/export.csv` | The planner's current result as a CSV file, for admins and owners: one row per model and scenario, with the assumptions, the history period, the price versions used and the not-a-bill wording on every row. |
| `GET` | `/v1/insights/projection` | This month's spend so far and a month-end forecast, kept apart. |
| `GET` | `/v1/insights/prompt-versions` | One job's prompt versions side by side: calls, tokens, cached share, list-price cost and checked answers. |
| `GET` | `/v1/insights/prompts` | Where the tokens went: the biggest contributors by share of billed tokens, with call counts and per-call averages, what each total is made of (only where the provider reports it) and how much of a prompt is identical in every... |
| `GET` | `/v1/insights/savings` | After you changed the model a task runs on: the observed change in cost per correct answer (it can be negative) and, kept apart, an estimated counterfactual. |
| `GET` | `/v1/insights/tool-servers` | MCP and tool-server calls recorded in this project, by server and tool, with the tasks they came from, how often, how long the requests took and the usage of those whole requests. |
| `POST` | `/v1/invites/accept` | Join a company with an invite link. |
| `GET` | `/v1/jobs/{job}/profile` | What the recorded calls prove about a task: models, tool use, typical size (measured, no AI). |
| `POST` | `/v1/jobs/{job}/retest/preview` | What a replay would send, to whom, and what it could cost, before anything is called. |
| `POST` | `/v1/jobs/{job}/retest/{retest_id}/stop` | Stop a trial. |
| `DELETE` | `/v1/jobs/{job}/summary` | Delete the stored AI summary of this task. |
| `PATCH` | `/v1/me/ui-flags` | Remember which first-visit guides this person has seen. |
| `GET` | `/v1/notices` | Deprecation and shutdown notices from the providers' own pages for the models this project ran in the last 30 days. |
| `POST` | `/v1/organisations` | Create a company. |
| `DELETE` | `/v1/organisations/{org_id}` | Owner only. |
| `GET` | `/v1/organisations/{org_id}/events` | The company's audit trail, newest first: who did what and when. |
| `GET` | `/v1/organisations/{org_id}/invites` | List Invites. |
| `POST` | `/v1/organisations/{org_id}/invites` | Invite one email address; the inviter copies the invite link (no email is sent yet). |
| `DELETE` | `/v1/organisations/{org_id}/invites/{invite_id}` | Withdraw Invite. |
| `POST` | `/v1/organisations/{org_id}/leave` | Leave a company. |
| `GET` | `/v1/organisations/{org_id}/me` | Your own role, job role and notice state in this company. |
| `PUT` | `/v1/organisations/{org_id}/me/job-role` | Say what kind of work you do, or clear it (null). |
| `GET` | `/v1/organisations/{org_id}/members` | List Members. |
| `DELETE` | `/v1/organisations/{org_id}/members/{user_id}` | End someone's membership. |
| `PATCH` | `/v1/organisations/{org_id}/members/{user_id}` | Owners change any role. |
| `GET` | `/v1/organisations/{org_id}/notice` | The company's privacy notice as it applies to you, whether you have acknowledged this version, and (for admins) how many have. |
| `POST` | `/v1/organisations/{org_id}/notice/ack` | Record that you were shown this version. |
| `GET` | `/v1/organisations/{org_id}/overview` | Counts, tokens and list-price cost across the company's projects, by project, task and model and over time. |
| `GET` | `/v1/organisations/{org_id}/overview/export.csv` | The company overview as a CSV file, for admins and owners. |
| `GET` | `/v1/organisations/{org_id}/rollups` | How many members declared each job role, for groups of MIN_GROUP or more only. |
| `GET` | `/v1/permissions` | What each role may do, for companies and for projects. |
| `DELETE` | `/v1/projects/{project_id}/tool-inputs` | Remove the stored inputs of tool calls from every run of this project. |
| `PUT` | `/v1/task-summary-consent` | Switch the AI-written task summaries on or off for this project. |
| `GET` | `/v1/workspaces` | Your personal workspace first, then every company you are an active member of. |

## Repository layout

```
src/agent_memory/
├── config.py          env-driven settings, Neon/asyncpg URL handling
├── db.py              async engine and session factory
├── models.py          SQLAlchemy models (a test keeps them in step with the migrations)
├── schemas.py         request and response models: the API contract
├── security.py        project keys, webhook secrets, encryption of stored provider keys
├── logging_config.py  structured JSON logs carrying run_id, job_id and project_id
├── privacy.py         what is kept about a run: tool names and ids only, unless a project opts in
├── retention.py       clearing old run content after each project's retention; deleting a project
├── heartbeat.py       scheduled-job heartbeats, the overdue check and the operator's failure message
├── news/              AI news: the feed list and safe RSS/Atom parsing, hourly refresh, "affects your models"
├── api.py             FastAPI routes (data); auth/routes.py adds sign-in and projects
├── ingest.py          write path: jobs, runs, outcomes, late labels (run + outbox row in one transaction)
├── projects.py        create a project and its key
├── costing.py         exact run cost from token usage and catalog prices
├── versions.py        model name normalisation (a model's family and its versions)
├── embeddings.py      MiniLM and hashing embedders behind an LRU cache
├── corpus.py          synthetic invoices with exact answers (the held-out check only; not shipped in the image)
├── recorder.py        RunRecorder SDK
├── scheduler.py       maintenance jobs: janitor, decay, consolidation, regression sweep, trials, alerts, catalog, retention, news
├── checks/            OutcomeChecker interface; answer key, schema, late label (test command and sandbox: later)
├── storage/           vector_store (pgvector); lineage (recursive SQL over superseded_by_id)
├── pipeline/          sync_worker, janitor, scoring, decay, consolidation, regression, flow events
├── catalog/           model catalog: daily sync from the public price list, manual overrides
├── recommend/         stats (intervals, tolerance rule), engine, forecast, cache, optional summary
├── retest/            budgeted, uniformly sampled replay: the only code that spends money
├── simulation/        simulated-time harness, regression evaluation, staleness experiment
├── auth/              Google sign-in, session cookie, project ownership, the public demo
├── insights/          spend and pass-rate breakdowns
├── alerts/            alert records, signed webhook delivery with backoff
└── prompts/           the one prompt file the system owns
migrations/            Alembic: the only way the schema changes (0001-0016)
contract/              OpenAPI file and sample responses the web app is built against
deploy/                Caddy, backup, restore and deploy files for the server
frontend/              React web app: / landing, /signin, /projects, /projects/new, then /p/<project>/... for one project.
                       screens/ (Overview, Jobs, a job's workspace, Models, Activity, Settings), ui/ (design
                       system, charts), features/ (data layer and forms per feature), app/ (frame and routing)
reports/               measured results: regression detection, silent drops, the staleness experiment
scripts/               create_project, delete_project, sync_catalog, outbox_status, catalog_override (shipped in the image) and the research scripts that reproduce reports/
db/schema.sql · tests/ · docker-compose.yml · Dockerfile · pyproject.toml
```

## Technology

Python 3.11 · FastAPI · Pydantic v2 · PostgreSQL + SQLAlchemy 2 + Alembic · pgvector with local
`all-MiniLM-L6-v2` embeddings · scipy · APScheduler · cachetools · `cryptography` (provider keys) · `openai` client
for trials, demo data and the optional summary against any OpenAI-compatible endpoint (Gemini and Groq free
tiers; the summary defaults to gemini-3.5-flash-lite at minimal thinking) · React + Vite +
TypeScript web app (TanStack Query, React Router, Recharts) with Google sign-in via `authlib` ·
Neon (hosted PostgreSQL) for development, docker-compose on one VPS behind Caddy (HTTPS) for production.

## Plan-fee allocation

A subscription project can store what it pays each month (`projects.plan_fee_usd_month`, migration 0041). `GET /v1/insights/plan-fee` shares that fee, pro-rated by days on a 30-day month, across the AI tasks (and the "Unnamed calls" bucket) in proportion to their list-price cost over the period. Runs with no price are left out and counted. It is an estimate for a user-facing cost view, not a metered bill, and is labelled so in the response.

## Plans (mechanism)

Each project has a `plan` (`free` or `pro`). `src/agent_memory/entitlements.py` holds the one table of plan-gated features and `require_feature(feature)`, a route dependency that answers 403 `not_on_plan` after the role check. Roles and plans are separate checks. Projects that existed when the column was added are `pro`; new projects start `free`. `PATCH /v1/projects/{id}/plan` works only for emails listed in `ADMIN_EMAILS`.
