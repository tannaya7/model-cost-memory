"""Fill the LOCAL dashboard with a demo account, so every kind of user's screens can be looked at.

  python scripts/seed_demo.py                 # seed (skips projects that already exist)
  python scripts/seed_demo.py --reset         # delete the demo account's projects first, then seed again
  python scripts/seed_demo.py --days 45       # how many days of history

Everything goes through the running server's own API (so the data is made by the real code), then the
calls' dates are moved back over the past weeks. Sign in afterwards as demo@example.com (local sign-in).

Safety: it refuses to run unless BOTH the server address and the database are on this computer
(127.0.0.1 / localhost). It only creates or deletes things owned by demo@example.com. The sample prices are
made-up numbers for made-up "-demo" models, written to the local catalog only. Never point it at a real server.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

DEMO_EMAIL = "demo@example.com"
COMPANY = "Demo Co"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
DEFAULT_DB = "postgresql://postgres@127.0.0.1:5433/mcm_local"

# Made-up models with made-up list prices (USD per million tokens), local catalog only.
MODELS = {
    "claude-opus-demo": ("anthropic", 15.0, 75.0),
    "claude-sonnet-demo": ("anthropic", 3.0, 15.0),
    "claude-haiku-demo": ("anthropic", 1.0, 5.0),
    "gemini-flash-demo": ("google", 0.30, 2.50),
    "gpt-large-demo": ("openai", 2.5, 10.0),
    "gpt-mini-demo": ("openai", 0.40, 1.60),
}

PROJECTS = {
    "pay": "Pay-per-token app",
    "flat": "Claude Code (flat plan)",
    "both": "Both ways of paying",
    "free": "Free plan project",
}


def refuse_unless_local(base_url: str, database_url: str) -> None:
    for what, url in (("server address", base_url), ("database", database_url)):
        host = urlsplit(url).hostname
        if host not in LOCAL_HOSTS:
            sys.exit(f"Refusing to run: the {what} must be on this computer (127.0.0.1 or localhost), not {host!r}.")


class Seeder:
    def __init__(self, base_url: str, database_url: str, days: int, seed: int) -> None:
        self.base, self.db_url, self.days = base_url.rstrip("/"), database_url, days
        self.rng = random.Random(seed)
        self.http = httpx.Client(base_url=self.base, timeout=120)
        self.projects: dict[str, dict] = {}
        self.when: dict[str, datetime] = {}  # run_id -> when it should have happened
        self.sent = 0
        self.org_id: str | None = None
        self.now = datetime.now(UTC)

    # --- plumbing -------------------------------------------------------------------------------------------
    def uid(self) -> uuid.UUID:
        return uuid.UUID(int=self.rng.getrandbits(128), version=4)

    def call(self, method: str, path: str, *, key: str | None = None, project: str | None = None, ok=(200, 201, 202, 204), **kw):
        headers = kw.pop("headers", {})
        if key:
            headers["Authorization"] = f"Bearer {key}"
        if project:
            headers["X-Project-Id"] = project
        for _ in range(8):
            try:
                r = self.http.request(method, path, headers=headers, **kw)
            except httpx.TimeoutException:
                time.sleep(2)  # a repeated call with the same run id is safe: the server ignores the duplicate
                continue
            if r.status_code == 429:
                time.sleep(float(r.headers.get("retry-after", "1")) + 0.2)
                continue
            if r.status_code not in ok:
                raise SystemExit(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
            return r
        raise SystemExit(f"{method} {path}: still rate limited after several tries")

    def at(self, day_offset: float, hour: float | None = None) -> datetime:
        """A moment `day_offset` days ago, during working hours (hour = hour of day, random when None)."""
        h = self.rng.uniform(7, 21) if hour is None else hour
        base = (self.now - timedelta(days=day_offset)).replace(hour=0, minute=0, second=0, microsecond=0)
        t = base + timedelta(hours=h)
        return min(t, self.now - timedelta(minutes=1))

    # --- steps ----------------------------------------------------------------------------------------------
    def sign_in(self) -> None:
        self.call("POST", "/auth/dev/login", json={"email": DEMO_EMAIL, "name": "Demo"})
        me = self.call("GET", "/v1/me").json()
        print(f"signed in as {me['email']}")

    def existing_projects(self) -> list[dict]:
        return self.call("GET", "/v1/projects").json()

    def reset(self) -> None:
        """Delete the demo account's projects, and the demo company (its projects first: a company with projects cannot be deleted)."""
        org_ids = [w.get("organisation_id") or w.get("org_id") for w in self.call("GET", "/v1/workspaces").json() if w.get("name") == COMPANY]
        org_ids = [o for o in org_ids if o]
        for p in self.existing_projects():
            if p.get("organisation_id") and p["organisation_id"] not in org_ids:
                continue  # somebody else's company: never touched
            pid = p["project_id"]
            self.call("DELETE", f"/v1/projects/{pid}", params={"confirm": pid}, project=pid)
            print(f"deleted project {p['name']}")
        for oid in org_ids:
            for cp in self.call("GET", "/v1/projects", params={"workspace": oid}).json():
                self.call("DELETE", f"/v1/projects/{cp['project_id']}", params={"confirm": cp["project_id"]}, project=cp["project_id"])
                print(f"deleted company project {cp['name']}")
            self.call("DELETE", f"/v1/organisations/{oid}", params={"confirm": COMPANY})
            print("deleted the demo company")

    def make_projects(self) -> None:
        have = {p["name"]: p for p in self.existing_projects()}
        for key, name in PROJECTS.items():
            if name in have:
                print(f"project exists, skipped: {name}")
                continue
            body: dict = {"name": name, "billing_mode": {"pay": "per_use", "flat": "subscription", "both": "both", "free": "per_use"}[key]}
            if key == "flat":
                body["plan_fee_usd_month"] = 200
            made = self.call("POST", "/v1/projects", json=body).json()
            self.projects[key] = {"id": made["project"]["project_id"], "key": made["api_key"], "name": name}
            print(f"created project: {name}")

    async def database_steps(self) -> None:
        """Local-only steps the API does not offer: sample prices, plan switch, and moving the calls back in time."""
        os.environ["DATABASE_URL"] = self.db_url
        import asyncpg
        from agent_memory.catalog.sync import set_override
        from agent_memory.db import dispose_engine, session_factory

        async with session_factory()() as session:
            for model, (provider, pin, pout) in MODELS.items():
                await set_override(session, model, provider=provider, price_in_per_mtok=pin, price_out_per_mtok=pout)
            await session.commit()
        await dispose_engine()
        print(f"sample prices set for {len(MODELS)} demo models")

        conn = await asyncpg.connect(self.db_url)
        try:
            for key, p in self.projects.items():
                await conn.execute("UPDATE projects SET plan = $2 WHERE project_id = $1", p["id"], "free" if key == "free" else "pro")
        finally:
            await conn.close()

    async def backdate(self) -> None:
        import asyncpg

        conn = await asyncpg.connect(self.db_url)
        try:
            await conn.executemany("UPDATE runs SET created_at = $2 WHERE run_id = $1", list(self.when.items()))
            if self.org_id:  # team totals are held back for 7 days after a change of who is on a team; the demo company is not new
                await conn.execute("UPDATE org_events SET at = at - interval '20 days' WHERE org_id = $1 AND action = 'team_membership_changed'", uuid.UUID(self.org_id))
            await conn.execute("UPDATE projects SET plan = 'pro' WHERE project_id = ANY($1)", [p["id"] for k, p in self.projects.items() if k != "free"])
            # The private sign-in this script uses makes a second user row when the same email already signed in with Google.
            # Hand the demo projects to the oldest row for that email (the real account), so they show up in its project list.
            await conn.execute(
                "UPDATE projects SET owner_user_id = (SELECT user_id FROM users WHERE email = $1 ORDER BY created_at LIMIT 1) "
                "WHERE project_id = ANY($2) AND organisation_id IS NULL AND owner_user_id IN (SELECT user_id FROM users WHERE email = $1)",
                DEMO_EMAIL, [p["id"] for p in self.projects.values()])
            await conn.execute("UPDATE call_groups SET first_seen = LEAST(first_seen, $1), last_seen = $2 WHERE project_id = ANY($3)",
                               self.now - timedelta(days=self.days), self.now,
                               [p["id"] for p in self.projects.values()])
            flat = self.projects.get("flat")
            if flat and getattr(self, "flat_times", None):
                stamps = [datetime.fromtimestamp(t / 1e9, tz=UTC) for t in self.flat_times]
                await conn.execute(
                    "WITH ordered AS (SELECT run_id, row_number() OVER (ORDER BY created_at, run_id) AS rn FROM runs WHERE project_id = $1) "
                    "UPDATE runs r SET created_at = t.ts FROM ordered o JOIN unnest($2::timestamptz[]) WITH ORDINALITY AS t(ts, rn) ON t.rn = o.rn "
                    "WHERE r.run_id = o.run_id", flat["id"], stamps)
                print(f"spread the {len(stamps)} Claude Code requests over their real dates")
        finally:
            await conn.close()
        print(f"moved {len(self.when)} calls back in time")

    def set_budget(self) -> None:
        p = self.projects.get("pay")
        if p:
            self.call("PATCH", f"/v1/projects/{p['id']}", project=p["id"], json={"monthly_budget_usd": 400})
            print("monthly budget set on the pay-per-token project")

    async def background_checks(self) -> None:
        """Run once the checks that the scheduler normally runs by itself, so alerts and advice exist now."""
        os.environ["DATABASE_URL"] = self.db_url
        from agent_memory import scheduler
        from agent_memory.db import dispose_engine, session_factory

        sessions = session_factory()
        for name in ("run_consolidation", "run_regression_sweep", "run_token_bursts", "run_call_outliers", "run_limit_alerts", "run_budget_alerts"):
            try:
                await getattr(scheduler, name)(sessions)
                print(f"ran {name}")
            except Exception as exc:  # a failed check must not undo the seed
                print(f"{name} failed: {type(exc).__name__}: {str(exc)[:160]}")
        await dispose_engine()


    # --- the company ---------------------------------------------------------------------------------------
    def soft(self, fn, what: str):
        try:
            return fn()
        except SystemExit as exc:  # an optional extra must not undo the seed
            print(f"skipped {what}: {str(exc)[:200]}")
            return None

    def seed_company(self) -> None:
        if any(w.get("name") == COMPANY for w in self.call("GET", "/v1/workspaces").json()):
            print("company exists, skipped")
            return
        org = self.call("POST", "/v1/organisations", json={"name": COMPANY}).json()
        oid = org["org_id"]
        self.org_id = oid
        print(f"created company: {COMPANY}")
        teams = {}
        for name, plan in (("Support", "Team plan"), ("Product", "Team plan")):
            teams[name] = self.call("POST", f"/v1/organisations/{oid}/teams", json={"name": name, "plan_name": plan}).json()["team_id"]
        people = [("Asha", "Support"), ("Ben", "Support"), ("Chitra", "Support"), ("Dev", "Support"), ("Esha", "Support"),
                  ("Farid", "Product"), ("Gita", "Product"), ("Hari", "Product"), ("Isha", "Product"), ("Jai", None)]
        ids: dict[str, str] = {}
        clients: dict[str, httpx.Client] = {}
        for first, team in people:
            email = f"{first.lower()}@demo-co.example"
            body = {"email": email, "role": "admin" if first == "Asha" else "member"}
            if team:
                body["team_id"] = teams[team]
            inv = self.call("POST", f"/v1/organisations/{oid}/invites", json=body).json()
            member = httpx.Client(base_url=self.base, timeout=60)
            clients[first] = member
            member.post("/auth/dev/login", json={"email": email, "name": first})
            r = member.post("/v1/invites/accept", json={"token": inv["token"]})
            if r.status_code not in (200, 201):
                print(f"  {first} could not accept: {r.status_code} {r.text[:120]}")
        for m in self.call("GET", f"/v1/organisations/{oid}/members").json():
            ids[m["email"]] = m["user_id"]
        print(f"invited and accepted {len(people)} people")
        # Each person in a team has a personal project and chooses to count its totals toward the team (never text).
        for first, team in people:
            if not team or first not in clients:
                continue
            made = clients[first].post("/v1/projects", json={"name": f"{first}'s own assistant", "billing_mode": "per_use"}).json()
            key = f"m_{first}"
            self.projects[key] = {"id": made["project"]["project_id"], "key": made["api_key"], "name": f"{first}'s own assistant"}
            mp = self.projects[key]
            self.job(mp, "assistant-chat", "LATE_LABEL", "Everyday questions to an assistant")
            for d in range(21, 0, -1):
                for _ in range(self.rng.randint(4, 8)):
                    self.run(mp, self.at(d), job="assistant-chat", model="claude-sonnet-demo", provider="anthropic", prompt="Everyday question",
                             output="Sample answer", **self.usage(1200, 300, 0.3))
            r = clients[first].put(f"/v1/organisations/{oid}/me/projects/{mp['id']}/team-count", json={"count": True})
            if r.status_code != 200:
                print(f"  {first}: could not count toward the team: {r.status_code} {r.text[:100]}")
        print("team members' own usage counted toward their teams")
        spec = [("co_support", "Support assistant", "Support", "answer-tickets", "claude-sonnet-demo", "anthropic", 1800, 300),
                ("co_product", "Product helper", "Product", "write-specs", "gpt-large-demo", "openai", 2500, 600),
                ("co_internal", "Internal tools", None, "tag-documents", "gemini-flash-demo", "google", 700, 80)]
        for key, name, team, job, model, prov, tin, tout in spec:
            made = self.call("POST", "/v1/projects", json={"name": name, "billing_mode": "per_use", "organisation_id": oid}).json()
            self.projects[key] = {"id": made["project"]["project_id"], "key": made["api_key"], "name": name}
            if team:
                self.soft(lambda: self.call("PUT", f"/v1/organisations/{oid}/projects/{made['project']['project_id']}/team",
                                            json={"team_id": teams[team]}), f"assigning {name} to {team}")
            p = self.projects[key]
            self.job(p, job, "LATE_LABEL", f"{name}: sample company task")
            for d in range(28, 0, -1):
                for _ in range(self.rng.randint(15, 30)):
                    self.run(p, self.at(d), job=job, model=model, provider=prov, prompt="Company sample prompt", output="Sample answer", **self.usage(tin, tout, 0.3))
        for name, tid in teams.items():
            self.soft(lambda: self.call("PUT", f"/v1/organisations/{oid}/teams/{tid}/limits", json={
                "plan_name": "Team plan", "week": {"measure": "REQUESTS", "size": 4000}}), f"limits for {name}")
        leaver = ids.get("jai@demo-co.example")
        if leaver:
            self.soft(lambda: self.call("POST", f"/v1/organisations/{oid}/members/{leaver}/departure", json={"space": "anonymous_totals"}),
                      "the departure example")
            print("one person left (kept as anonymous totals)")

    # --- the calls ------------------------------------------------------------------------------------------
    def job(self, p: dict, name: str, kind: str, description: str, config: dict | None = None) -> dict:
        r = self.call("POST", "/v1/jobs", key=p["key"], json={
            "name": name, "description": description, "check_kind": kind, "check_config": config or {}, "retest_consent": True})
        return r.json()

    def run(self, p: dict, when: datetime, **fields) -> str:
        run_id = self.uid()
        body = {"run_id": str(run_id), "prompt": fields.pop("prompt", "Demo prompt"), "model_version": fields.get("model", ""), **fields}
        body["model_version"] = body["model_version"] or body["model"]
        self.call("POST", "/v1/runs", key=p["key"], json=body)
        self.when[str(run_id)] = when
        self.sent += 1
        if self.sent % 200 == 0:
            print(f"  ...{self.sent} calls sent")
        return str(run_id)

    def usage(self, tin: int, tout: int, cache: float = 0.0) -> dict:
        jitter = lambda v: max(1, int(v * self.rng.uniform(0.7, 1.35)))  # noqa: E731
        t_in = jitter(tin)
        return {"tokens_in": int(t_in * (1 - cache)), "cache_read_tokens": int(t_in * cache), "tokens_out": jitter(tout),
                "latency_ms": int(self.rng.uniform(0.6, 1.6) * (600 + tout * 4))}

    def seed_pay(self) -> None:
        p = self.projects["pay"]
        invoices = self.job(p, "read-invoices", "ANSWER_KEY", "Pull the vendor and total out of an invoice", {"fields": ["vendor", "total"]})
        support = self.job(p, "support-reply", "LATE_LABEL", "Write a reply to a customer's support email")
        tickets = self.job(p, "ticket-classify", "RULES", "Put a support ticket in one category", {"rules": [{"type": "non_empty"}]})
        rules_version = str(tickets.get("check_version", 1))
        notes = self.job(p, "summarize-notes", "LATE_LABEL", "Summarise meeting notes in three bullets")
        late: list[tuple[str, bool]] = []
        vendors = ["Acme Supplies", "Northwind", "Globex", "Initech", "Umbrella Ltd"]
        for d in range(self.days, 0, -1):
            week = d // 7
            # read-invoices: the big model for easy work early on; the cheaper one is tried in the last two weeks
            for _ in range(self.rng.randint(12, 20)):
                model, prov = ("claude-opus-demo", "anthropic") if (d > 28 or self.rng.random() < 0.5) else ("claude-sonnet-demo", "anthropic")
                vendor, total = self.rng.choice(vendors), round(self.rng.uniform(40, 4000), 2)
                wrong = self.rng.random() < (0.02 if model == "claude-opus-demo" else 0.004)
                out = {"vendor": vendor, "total": total + (1 if wrong else 0)}
                self.run(p, self.at(d), job="read-invoices", model=model, provider=prov, prompt=f"Extract the vendor and total from invoice INV-{self.rng.randint(1000, 9999)}",
                         output=json.dumps(out), expected={"vendor": vendor, "total": total}, prompt_version=f"v{1 + (week < 3)}",
                         **self.usage(3400 if model == "claude-opus-demo" else 3300, 520, 0.35))
            for _ in range(self.rng.randint(6, 10)):
                model, prov = ("gpt-large-demo", "openai") if self.rng.random() < 0.7 else ("gpt-mini-demo", "openai")
                rid = self.run(p, self.at(d), job="support-reply", model=model, provider=prov, prompt="Reply to this customer email about a late delivery",
                               output="Thanks for your patience. Your order ships tomorrow.", **self.usage(900, 260, 0.1))
                late.append((rid, self.rng.random() < 0.86))
            for _ in range(self.rng.randint(8, 14)):
                ok = self.rng.random() < 0.93
                self.run(p, self.at(d), job="ticket-classify", model="claude-haiku-demo", provider="anthropic", prompt="Which category is this ticket: billing, bug, how-to?",
                         output="billing" if ok else "", check_result={"passed": ok, "reasons": [] if ok else ["empty"], "rules_version": rules_version},
                         **self.usage(420, 12, 0.4))
            for _ in range(self.rng.randint(3, 6)):
                rid = self.run(p, self.at(d), job="summarize-notes", model="claude-sonnet-demo", provider="anthropic", prompt="Summarise these meeting notes in three bullets",
                               output="- Launch moved\n- Budget approved\n- Hire two", **self.usage(2600, 180, 0.2))
                late.append((rid, self.rng.random() < 0.9))
        # about a third of the late-label calls get a person's verdict
        for rid, good in self.rng.sample(late, k=len(late) // 3):
            self.call("POST", f"/v1/runs/{rid}/label", key=p["key"], json={"outcome": "PASS" if good else "FAIL"})
        _ = (invoices, support, notes)
        self.seed_agent(p)
        self.seed_groups(p)
        self.seed_burst(p)

    def seed_agent(self, p: dict) -> None:
        self.job(p, "research-agent", "LATE_LABEL", "An agent that searches, reads and writes up a topic")
        servers = ["mcp__github__search_code", "mcp__github__read_file", "mcp__web__fetch", "mcp__notion__create_page"]
        for d in range(min(self.days, 30), 0, -1):
            for _ in range(self.rng.randint(1, 3)):
                trace, t = f"trace-{self.uid().hex[:12]}", self.at(d)
                looping = self.rng.random() < 0.08
                root = f"span-{self.uid().hex[:8]}"
                self.run(p, t, job="research-agent", model="claude-opus-demo", provider="anthropic", agent="planner", trace_id=trace, span_id=root,
                         prompt="Plan the research", tool_calls=[{"name": self.rng.choice(servers), "id": "c1"}], tools_tokens=800, **self.usage(6000, 700, 0.5))
                for i in range(self.rng.randint(3, 6) + (6 if looping else 0)):
                    self.run(p, t + timedelta(seconds=10 * (i + 1)), job="research-agent", model="claude-sonnet-demo", provider="anthropic", agent="researcher",
                             trace_id=trace, span_id=f"span-{self.uid().hex[:8]}", parent_span_id=root,
                             prompt="Search again for the same thing" if looping else f"Read source {i}",
                             tool_calls=[{"name": servers[0] if looping else self.rng.choice(servers), "id": f"c{i}"}],
                             tools_tokens=1200, **self.usage(4000, 400, 0.6))

    def seed_groups(self, p: dict) -> None:
        sites = [("app/support/reply.py:42", "gpt-mini-demo", "openai", 40, "Summarise this customer email in two sentences: Hi, my order arrived damaged and"),
                 ("workers/tagger.ts:17", "claude-haiku-demo", "anthropic", 22, "Pick one label for this product title: Stainless steel water bottle, 750 ml"),
                 ("jobs/nightly_digest.py:88", "gpt-large-demo", "openai", 9, "[not sent]"),
                 ("scripts/old_importer.py:10", "gpt-mini-demo", "openai", 6, "[not sent]")]
        for site, model, prov, n, sample in sites:
            key = self.uid().hex + self.uid().hex  # 64 hex
            for i in range(n):
                self.run(p, self.at(self.rng.uniform(0.2, 14)), group_key=key, call_site=site, model=model, provider=prov, prompt=sample,
                         **self.usage(800, 150))
        groups = self.call("GET", "/v1/groups", project=p["id"], params={"status": "candidate"}).json()["items"]
        old = next((g for g in groups if g.get("call_site", "").startswith("scripts/old_importer")), None)
        if old:
            self.call("POST", f"/v1/groups/{old['group_id']}/ignore", project=p["id"])

    def seed_burst(self, p: dict) -> None:
        """A sudden heavy hour just now, so the token-burst warning has something to say."""
        for _ in range(60):
            self.run(p, self.now - timedelta(minutes=self.rng.uniform(2, 50)), job="summarize-notes", model="claude-sonnet-demo", provider="anthropic",
                     prompt="Summarise this very long document", **self.usage(48000, 900, 0.05))

    def seed_flat(self) -> None:
        p = self.projects["flat"]
        records = []
        for d in range(self.days, 0, -1):
            for _ in range(self.rng.randint(15, 40)):
                t = self.at(d)
                tin, tout = self.rng.randint(400, 3000), self.rng.randint(100, 900)
                records.append({
                    "timeUnixNano": str(int(t.timestamp() * 1e9)), "body": {"stringValue": "claude_code.api_request"},
                    "attributes": [self.attr(k, v) for k, v in {
                        "event.name": "api_request", "event.timestamp": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "session.id": f"sess-{d}-{self.rng.randint(1, 4)}",
                        "prompt.id": f"prompt-{self.uid().hex[:6]}", "model": "claude-sonnet-demo", "duration_ms": str(self.rng.randint(900, 9000)),
                        "input_tokens": str(tin), "output_tokens": str(tout), "cache_read_tokens": str(self.rng.randint(5000, 60000)),
                        "cache_creation_tokens": str(self.rng.randint(0, 6000)), "request_id": f"req_{self.uid().hex[:10]}", "speed": "normal"}.items()]})
        self.flat_times = sorted(int(r["timeUnixNano"]) for r in records)
        for i in range(0, len(records), 100):
            body = {"resourceLogs": [{"resource": {"attributes": [self.attr("service.name", "claude-code")]},
                                      "scopeLogs": [{"scope": {"name": "com.anthropic.claude_code.events"}, "logRecords": records[i:i + 100]}]}]}
            self.call("POST", "/v1/otlp/v1/logs", key=p["key"], json=body)
        print(f"sent {len(records)} Claude Code requests")
        groups = self.call("GET", "/v1/groups", project=p["id"], params={"status": "candidate"}).json()["items"]
        if groups:
            self.call("POST", f"/v1/groups/{groups[0]['group_id']}/name", project=p["id"],
                      json={"name": "claude-code-work", "description": "Coding help in Claude Code"})
            print("named the Claude Code group: claude-code-work")

    @staticmethod
    def attr(key: str, value) -> dict:
        return {"key": key, "value": {"stringValue": str(value)}}

    def seed_both(self) -> None:
        p = self.projects["both"]
        self.job(p, "draft-emails", "LATE_LABEL", "Draft a short email from bullet points")
        for d in range(self.days, 0, -1):
            for _ in range(self.rng.randint(2, 5)):
                self.run(p, self.at(d), job="draft-emails", model="gemini-flash-demo", provider="google", prompt="Draft an email from these bullets",
                         output="Hello, here is the update.", **self.usage(700, 220, 0.2))

    def seed_free(self) -> None:
        p = self.projects["free"]
        self.job(p, "tag-photos", "LATE_LABEL", "Pick tags for a product photo")
        for d in range(min(self.days, 20), 0, -1):
            for _ in range(self.rng.randint(2, 5)):
                self.run(p, self.at(d), job="tag-photos", model="gpt-mini-demo", provider="openai", prompt="Tags for this photo",
                         output="bottle, steel, outdoor", **self.usage(500, 40))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--database-url", default=os.environ.get("SEED_DATABASE_URL", DEFAULT_DB))
    ap.add_argument("--days", type=int, default=45)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()
    refuse_unless_local(args.base_url, args.database_url)

    s = Seeder(args.base_url, args.database_url, args.days, args.seed)
    s.sign_in()
    if args.reset:
        s.reset()
    s.make_projects()
    if not s.projects:
        print("Nothing to do: the demo projects already exist (use --reset to start again).")
        return 0
    asyncio.run(s.database_steps())
    for key, step in (("pay", s.seed_pay), ("flat", s.seed_flat), ("both", s.seed_both), ("free", s.seed_free)):
        if key in s.projects:
            print(f"seeding {PROJECTS[key]} ...")
            step()
    s.seed_company()
    asyncio.run(s.backdate())
    s.set_budget()
    asyncio.run(s.background_checks())
    print("Done. Sign in as demo@example.com (local sign-in).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
