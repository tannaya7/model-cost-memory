"""What the package may know about a project's rule-checked tasks: the rules, nothing else.

GET /v1/check-rules answers for RULES tasks only. It holds no answer keys, no prompts, no text and no secrets.

How a group of calls is tied to its task: the server stores a group only as a keyed re-key of the client's fingerprint
(`ingest.group_key_for`), so it cannot turn a stored group back into the hash the package computes. Instead the package asks
about the hashes it has seen (`?groups=h1,h2`, at most 50), the server re-keys each one the same way it does for a recorded call,
follows a merge to its target, and answers under the very hash the package sent. A hash the project never recorded is simply
absent. Nothing new is stored, and the server learns nothing it was not already sent with every run.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..ingest import group_key_for
from ..models import CallGroup, Job, Project

MAX_GROUPS_ASKED = 50
_HASH = re.compile(r"^[0-9a-f]{64}$")
_MERGE_HOPS = 10


def parse_groups(raw: str | None) -> list[str]:
    """The valid client hashes from a comma list (lower-cased, de-duplicated, at most 50). Anything else is ignored."""
    seen: list[str] = []
    for part in (raw or "").split(","):
        part = part.strip().lower()
        if _HASH.match(part) and part not in seen:
            seen.append(part)
    return seen[:MAX_GROUPS_ASKED]


def _entry(job: Job) -> dict[str, Any]:
    return {"job": job.name, "kind": "RULES", "check_version": job.check_version, "rules": list((job.check_config or {}).get("rules", []))}


async def rules_for_project(session: AsyncSession, project: Project, groups: list[str]) -> dict[str, Any]:
    jobs = (await session.execute(select(Job).where(Job.project_id == project.project_id, Job.check_kind == "RULES")
                                  .order_by(Job.name))).scalars().all()
    by_id = {job.job_id: job for job in jobs}
    by_group: dict[str, Any] = {}
    if groups and by_id:
        wanted = {group_key_for(project.project_id, h): h for h in groups}
        rows = (await session.execute(select(CallGroup).where(
            CallGroup.project_id == project.project_id, CallGroup.group_key.in_(list(wanted))))).scalars().all()
        for start in rows:
            group = start
            for _ in range(_MERGE_HOPS):
                if group.status == "merged" and group.merged_into is not None:
                    group = await session.get(CallGroup, group.merged_into) or group
                else:
                    break
            if group.status == "named" and group.job_id in by_id:
                by_group[wanted[start.group_key]] = _entry(by_id[group.job_id])  # under the hash the package sent
    return {"by_group": by_group, "by_job": {job.name: _entry(job) for job in jobs}}


def etag_of(body: dict[str, Any]) -> str:
    return '"' + hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:24] + '"'
