# TokenHeron

A long-term memory of an AI system's **own performance**. It records every production model run
with its cost and a machine-checked pass/fail, then answers two questions teams can't answer today:

1. **Which model is the cheapest that still does each job properly?**
2. **Did the last model upgrade quietly break something?**

Every answer comes with the runs behind it, failures included, and a dated history of what was
recommended and why it changed.

![Architecture](docs/assets/diagrams/architecture_overview_v3.png)

## How it works

- A small SDK (`RunRecorder`) wraps the app's existing model call and sends a copy of each run in
  the background. The production call never passes through this system.
- Each run is checked automatically (an answer key or a JSON schema, or a label supplied later) and stored
  with the reason it passed or failed.
- Evidence fades with age, faster for model versions that have been superseded, so conclusions stay
  current without anyone curating a test set.
- A cheaper model is judged good enough only when the system is **high confidence (about 97.5%, one-sided) that it is at most 3 points worse** than the
  best, ranked by **cost per successful run**, with a savings forecast and the failing runs behind it.
  Advising a move to a cheaper model not advised before asks for **very high confidence (about 99.5%, one-sided)**, so the advice does not flip on daily noise;
  keeping advice already given stays at the high level.
- Scheduled jobs store each changed verdict with its lineage, detect regressions across version changes (and
  silent drops under an unchanged name), alert a signed webhook, track model retirements, and **trial**
  cheaper candidates on the customer's own key, always within a budget and a monthly cap.
- **Usage limits**: a plan's 5-hour or weekly limit, a one-model limit, an API budget or daily quota. From the
  recorded runs it forecasts whether a limit runs out before it resets and, if so, names per job the cheaper
  option proven to still do it, at a model and reasoning effort (`sonnet-5@low` instead of `opus-5-5@medium`).
- A web app built around three questions: which model should each job use, did anything break, and what does
  it cost. A visitor lands on a page that explains the product, signs in with Google, sees all their projects
  (or creates the first: name it, take its key once, wrap the model call), and opens a project's dashboard at
  `/p/<project>`. Inside a project, a short sidebar: an **Overview** that leads with the monthly saving, spend over
  time and what needs attention; **AI tasks** (jobs), where each task's verdict is stated in words and proven on a
  cost-versus-quality map, with quality and spend over time, evidence, runs, history and trials; **Models**,
  with prices and retirements; and **Activity**, with alerts, the live pipeline and AI news. Under *Smart tools*,
  **Smart budget** (where the month is heading, a monthly limit, what changes if others use your key) and **Smart
  compare** (would another model do this work for less, from your own calls). Under *Analysis*, **MCP & Agents**
  (which agents, agent tasks and tool servers use the most), **Cost analysis** (how the spend was worked out,
  where the tokens went, cost per your own feature label), **Cost planner** (what a task might cost at traffic
  you type in, with a range only when there is enough data, a shareable link and a CSV file) and **Data coverage**
  (how complete the records we received are, and what cannot be measured). Every chart has a table view, and
  Ctrl/⌘ K jumps anywhere.
- **Companies**: a person can sign in for themselves or create a company; company projects are separate from
  personal ones, roles (viewer < member < admin < owner) are checked on every request, and the company overview shows
  aggregate totals only, never prompts or people. Admins and owners cannot read prompt text in any screen of the app
  (a project's recording key can read stored text, because applications need it; replacing a key is audited); members
  can read text on shared company projects. Team totals are hidden for teams under 5 contributing members, and there is
  no per-person view. Invites are links the inviter copies; no email is sent yet.
- **Honest accounting**: a call's cost is a list-price estimate from the usage the provider reported and a dated
  price that is kept with the call. A call with no usage block or no known price has an unknown cost, never zero, and
  is counted and shown. Nothing here is an invoice, and nothing changes the customer's code, models or traffic.
- **News about your models**: headlines from the model makers, the press and the community, refreshed hourly.
  Each alert shows what was said about its model around when it happened (a silent drop often has an
  announcement behind it), each job page and the overview show the stories naming the models in use, and a
  full AI news page lists everything, with "Affects my models" as a filter.
- **Customers' data has an end**: a run's prompt and answer are deleted after the project's retention (up to 90 days,
  30 by default; the figures stay), and an owner can delete a project and everything recorded under it.

Full design: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) ·
illustrated walkthrough: [`docs/Architecture_Overview.pdf`](docs/Architecture_Overview.pdf) ·
database schema: [`db/schema.sql`](db/schema.sql) · API contract: [`contract/`](contract/) ·
measured results: [`reports/`](reports/)

## Zero-code auto-capture

Install a small recorder package, run its setup commands, and every call to OpenAI, Anthropic or Gemini is
recorded without a line of code per call. (The package name `tokenheron` is a placeholder and nothing is published yet: install from
the files provided, `npm install ./tokenheron-0.0.1-beta.1.tgz` or `pip install tokenheron-0.0.1b1-py3-none-any.whl`.)

**Setup is terminal commands, no hand-written code:** `npx tokenheron init` (shows the change and asks first), `npx tokenheron login`
(saves your address and key; the key is typed hidden), `npx tokenheron doctor` (checks them), or `python -m tokenheron init|login|doctor`
for Python. Coding tools are connected with `tokenheron connect claude-code` or `tokenheron connect gemini-cli`. `connect codex` is a
**preview**: Codex events are received but skipped, so nothing from Codex is recorded yet. ChatGPT and other chat websites are not captured.

The startup lines below are what those commands add; write them by hand only if you prefer.

**One startup line per runtime**

```python
# Python 3.9+
import tokenheron
tokenheron.instrument()                 # or, with no code change:  python -m tokenheron run app.py
```

```js
// Node 18+
import "tokenheron/register";  // or, with no code change:  node --import tokenheron/register app.js

// Cloudflare Workers, at the top of your fetch handler
import { instrument } from "tokenheron/edge";
instrument(env, ctx, { fetch: true });          // calls made with a plain fetch()
// or { sdks: [OpenAI] } / heron.wrap(client) for calls made through an AI library
```

**Settings, once.** `TOKENHERON_API_URL` (your dashboard address) and `TOKENHERON_API_KEY` (the project key from Settings), as environment
variables, or as `KEY=value` lines in `./.tokenheron/config` or `~/.tokenheron/config`. The first source that sets a value wins. Workers read the
same names from `env`. Without a key nothing is recorded and nothing breaks.

**Privacy defaults.** Only a keyed fingerprint of the developer's own fixed instruction text (the system prompt) is sent, with the
model, token counts, timing and the file and function of the call. Your end users' text and the model's answers are not sent unless
you set `TOKENHERON_SEND_TEXT=true`, and then only after emails, secret-looking tokens and long numbers are masked. The server re-keys the
fingerprint per project and never returns it.

**Unnamed groups.** Calls that share the same fixed instructions (or the same place in the code) are held together in an unnamed group
on the AI tasks page. They count in no task, alert or recommendation until a person names the group, merges it into a task, or
ignores it. Nothing becomes an AI task automatically. A task named from a group starts with the basic check (the answer is not empty),
and the manual New AI task form defaults to "Basic check (recommended)".

**Optional label.** If a task already exists in the dashboard, calls can be tied to it in code: `with tokenheron.task("name"):` (Python) or
`await task("name", () => work())` (JavaScript, `import { task } from "tokenheron/auto"`). The name must already exist, otherwise the
server rejects those runs. On Workers use `heron.wrap(client, { job: "name" })`.

**Limits, in plain words**
- An AI client created before `instrument()` ran is not covered: create it after, or pass it to `wrap(client)`. Bundlers that inline the
  library need `{ sdks: [...] }` or `wrap(client)` too.
- Streams are recorded. Python streams are wrapped in a stand-in object that behaves the same. OpenAI streams that report no usage are
  estimated (about 4 characters per token) and marked as such.
- Raw `fetch` / `httpx` / `requests` capture is opt-in (`{ fetch: true }`, `instrument(http=True)`, or `TOKENHERON_CAPTURE_FETCH` /
  `TOKENHERON_CAPTURE_HTTP=true`).
- Tested with fakes only; not yet run against the real provider libraries. Details: `sdk/README.md`.

## Status

| Weeks | Milestone | State |
|---|---|---|
| 1–6 | Repository, data model, SDK and ingest, outcome checks, sync worker and vector search, decay, model catalog | done |
| 7 | Recommendation engine (95% intervals, 3-point tolerance), spend by job | done |
| 8 | Consolidation, supersession, history and lineage, result cache, savings forecast | done |
| 9 | Simulated-time harness, regression and silent-drop detection, signed webhook alerts | done |
| 10 | Trial runner: budget and cap before every call, just-in-time provider key, automatic triggers | done |
| 11 | Google sign-in, project ownership and setup, public read-only demo, breakdown insights | done |
| 12 | Staleness experiment, live data-flow view (SSE), optional recommendation summary | done |
| — | Public deployment on the server | waiting for the server and domain |

## Results

Simulated data, run through the production engine, decay, consolidation and regression code:

- **Staleness experiment** ([report](reports/staleness_experiment.md)), 20 timelines of 120 days: as the
  workload drifts and a new model version arrives, the self-maintaining memory picks the right model 76% of
  the time over the whole timeline (92% in the second half), a test set frozen at day 14 25% (0%), and one
  re-checked every month 65% (81%). 76 of its 77 wrong answers were the safe kind, a good model that costs
  more; once in 320 checkpoints it had just moved to the cheap model as that model stopped being good
  enough, and it moved back within a week. Keeping the evidence fresh costs 9% of production spend (with a
  third of the trial runs, 3% of spend but 51% accuracy). In a world where nothing changes it does not
  wander: 1.9 changes of answer per timeline, never to a model that is not good enough.
- **Regression detection** ([version](reports/regression_detection.json),
  [silent](reports/silent_drop_detection.json), [silent at 100 a day](reports/silent_drop_detection_100.json),
  with drifting inputs: [version](reports/regression_detection_drift.json),
  [silent](reports/silent_drop_detection_drift.json)), 100 trials per size: a version upgrade that costs 5
  points is caught 93% of the time (likely 86-97%) and 10 points always, the day after it lands, with 2 false
  alarms in 100 unchanged upgrades. A silent drop under an unchanged name, watched for 28 days, is caught at 5
  points 77% of the time at 50 runs a day and 100/100 at 100 runs a day, and always at 10 points, with 1 false
  alarm in 100 at 50 runs a day and none in 100 at 100 a day: **100 of 100 5-point silent drops (96 to 100%) at
  100 runs a day**. When the inputs themselves get harder (long documents growing from 10% to 50%), the
  detector still raises 2 false alarms in 100 upgrades and 1 in 100 silent controls, because it compares
  versions within each input-size band; it catches 81% of 5-point upgrade drops and 65% of silent ones there.
  Before that change, the same drift raised false alarms in 14 of 20 upgrades and 9 of 20 silent controls.
- **Speed** ([report](reports/speed.md)): a recommendation for a job with 100,000 runs in under 300 ms, and
  for 500,000 runs about 1 s cold and under 100 ms under live traffic; recording adds about 0.01 ms (p99
  0.2 ms) to the application's own call, whether the API is up or not.
- **Held-out check** ([report](reports/holdout_check.md)): on simulated answers at real Gemini prices, every
  model the engine moves a job to is truly within 3 points of the best, at every amount of evidence. The cost
  is caution: a cheaper model only 1.4 points worse takes several hundred runs per model to prove.

Reproduce with `python scripts/staleness_experiment.py`, `python scripts/simulate.py` (an embedded Postgres
is started for them), `python scripts/holdout_check.py --simulated` and `python scripts/benchmark.py`.

## Getting started

Development needs Python 3.11+ and a PostgreSQL database with the pgvector extension. A free hosted
[Neon](https://neon.tech) database works well and needs no Docker. Tests need neither: they start their own
embedded Postgres.

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -c requirements-lock.txt -e ".[dev]"   # the exact versions CI tests
cp .env.example .env                                  # set DATABASE_URL and SECRET_KEY

alembic upgrade head                                  # create the tables
python scripts/create_project.py my-company           # prints the project key once; copy it
python scripts/sync_catalog.py                        # model prices and shutdown dates (optional)

uvicorn agent_memory.api:app --reload                 # the API on http://127.0.0.1:8000
python -m agent_memory.pipeline.sync_worker           # embeds recorded runs (second terminal)
python -m agent_memory.scheduler                      # maintenance, regressions, trials (third terminal)

cd frontend && npm ci && npm run dev                  # the web app on http://localhost:5174
```

Open the web app and either paste the project key in **Settings**, or sign in: with `GOOGLE_CLIENT_ID` and
`GOOGLE_CLIENT_SECRET` set, through Google; on a development machine, with `DEV_LOGIN=true`, by email.

Record a call from your own code:

```python
from agent_memory.recorder import RunRecorder, provider_for

with RunRecorder(job="invoice-extract", provider=provider_for(client.base_url)) as rec:
    response = client.chat.completions.create(model="my-model", messages=[...])   # your call, unchanged
    rec.capture(response, prompt=prompt, model="my-model", expected={"total": 1250.0})
```

Set `TOKENHERON_API_KEY` to the project key (and `TOKENHERON_API_URL` if the API is not local). The recorder sends in the
background, adds well under 5 ms, and never raises into your application. `provider` says who served the call
(`openai`, `gemini`, `groq`, `together_ai`, ... as the price list names them): the same open-weight model can cost
several times more on one provider than another, so naming it gets each run that provider's price.

To see your first results, record real calls for one AI task (a verdict needs about 25 recent checked calls). Nothing
is pre-loaded: a new project is empty until your own application sends calls.

Trials run on the customer's own provider key, asked for in the web app the first time a trial needs it
and stored encrypted with `SECRET_KEY`. Every trial has a budget, and every project a monthly cap (default
$10, counted at list price so it limits free keys too), checked before each call.

Logs are JSON lines carrying `run_id`, `job_id` and `project_id`, so one run can be followed end to end
(`LOG_FORMAT=text` gives a readable form for a terminal). To check that the sync worker is healthy:

```bash
python scripts/outbox_status.py        # prints the queue counts; exits 1 if anything is failed, stuck or slow
```

Tool-call arguments can hold sensitive data, so only each tool's name and call id are kept. A project can opt in
to keeping arguments with `create_project.py --store-tool-arguments`.

Run the tests and lint:

```bash
pytest
ruff check .
cd frontend && npm test && npm run build
```

Docker is for the server only. See [`deploy/README.md`](deploy/README.md).

## Security notes

- Sign-in uses a signed cookie that is valid for 14 days. Logging out clears your browser's copy but does not revoke it on the server, so a stolen cookie keeps working until it expires. Server-side sessions are planned for later.
- Changing requests that carry the sign-in cookie are refused with 403 when they come from another site (Origin / Sec-Fetch-Site check). Requests with a project key are not affected.
- Task summaries mask emails, links, keys, passwords, tokens and long numbers before anything is sent out. Names and street addresses cannot be recognised and are not removed.

## Contributing

Branch names, commit messages and sign-off rules are in [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Team

Tannaya Supriya · Rajeshwaree Parida — GenAI track, AI/ML Infrastructure (Agent Memory Systems).
