"""The expected-status table for tests/test_route_permission_walk.py: one row per (method, route) of the app's OpenAPI document.

One letter per caller, in this order: owner, admin, manager (in scope), manager (out of scope), viewer, employee, stranger, project key.
  P  the caller is let through (2xx, or a plain 4xx about the request itself: 400, 404 for a made-up id, 409, 422)
  F  refused with 403          H  404, "no such ..." (nothing about the thing is revealed)
  U  401, not signed in        N  501, not built yet          S  503
A new route with no row here FAILS the walk: add it, with the permission it needs. Rows that are not what docs/company_portal/06_master_plan.md
section 4 says are marked DIFF and listed in PLAN_DIFFS, so changing the behaviour later is a one-line change here.
"""

IDENTITIES = ("owner", "admin", "manager", "manager_out", "viewer", "employee", "stranger", "key")

# a company operator's tool: every signed-in person is refused
OPERATOR_ONLY = "FFFFFFFU"
# still answers 501 (lane 2A has not filled it yet): the walk pins that, so filling it forces this row to be updated
NOT_BUILT = "NNNNNNNN"
# admin and owner only; a manager is refused
PROJECT_OR_ADMIN_SETTINGS = "PPFFFFFU"
# company admin and owner only (managers.assign, tree.edit, accounts.manage, invites, audit ...); a stranger sees no such company
ADMIN_ONLY = "PPFFFFHU"
# DECIDED 2026-12-02: a manager may READ the plan advice and the accounts of their own branch (rows outside it are left out, no company-wide
# figure); a manager asking for a group outside their part gets 404 like a made-up id. Writes stay admin and owner.
# DECIDED 2026-12-04: an employee (a member who manages no group) is refused everything outside their own pages; a viewer reads as before.
ADVISOR_READ = "PPPPPFHU"
# the what-if and saved scenarios answer with company-wide totals, so a manager is refused (and an employee)
ADVISOR_COMPANY_READ = "PPFFPFHU"
# the people list: admin and owner (with emails); a manager (their own part, names and roles); a viewer and an employee are refused
PEOPLE_LIST = "PPPPFFHU"
# the overview and savings pages: everyone but an employee (a manager's figures are already only their own part's projects and people)
COMPANY_WIDE = "PPPPPFHU"
# project admin export: a key is refused
PROJECT_EXPORT_KEY_REFUSED = "PPFHFFHF"
# project admin tool: a project key is accepted (key permissions), a manager outside the branch gets 404
PROJECT_ADMIN_KEY_OK = "PPFHFFHP"
# project admin tool: admin/owner; manager 403 inside the branch, 404 outside; a key is not a person (401)
PROJECT_ADMIN = "PPFHFFHU"
# project data write: member and above and keys; a manager is read-only (403), outside the branch 404
PROJECT_WRITE = "PPFHFPHP"
# admin/owner/manager (own part; outside 404); viewer and employee refused
GROUP_FIGURES_ADMIN_OR_MANAGER = "PPPHFFHU"
# a group's figures: viewer and above except an employee; manager only inside their part (outside is 404)
GROUP_FIGURES = "PPPHPFHU"
# project read: any member, a key; a manager only inside their branch (outside is 404)
PROJECT_READ = "PPPHPPHP"
# project read through a company path: a manager only inside their part
PROJECT_READ_NO_KEY = "PPPHPPHU"
# admin, owner and manager (within their part)
ADMIN_OR_MANAGER = "PPPPFFHU"
# company figures: viewer and above, manager scoped; an employee refused
FIGURES = "PPPPPFHU"
# plan catalog: any company member (a stranger has no company)
CATALOG_READ = "PPPPPPFU"
# any member of the company; a stranger sees no such company
ANY_MEMBER = "PPPPPPHU"
# no sign-in needed
PUBLIC = "PPPPPPPP"
# any signed-in person (no company needed)
SIGNED_IN = "PPPPPPPU"
# reports the scheduler's health: 503 on a fresh test database
SCHEDULER = "SSSSSSSS"

# Privacy mode (lane 2A): anyone in the company may read it; only the owner may switch it (an admin is refused).
PRIVACY_READ = "PPPPPPHU"
PRIVACY_SWITCH = "PFFFFFHU"
TABLE: dict[tuple[str, str], str] = {
    ('GET', '/v1/organisations/{org_id}/privacy'): PRIVACY_READ,
    ('PUT', '/v1/organisations/{org_id}/privacy'): PRIVACY_SWITCH,
    ('GET', '/v1/organisations/{org_id}/privacy/acknowledgement-status'): "PPPPPPHU",
    ('GET', '/v1/admin/plan-requests'): OPERATOR_ONLY,
    ('PATCH', '/v1/projects/{project_id}/plan'): OPERATOR_ONLY,
    ('GET', '/v1/organisations/{org_id}/breakdown/export.csv'): ADMIN_ONLY,
    ('GET', '/v1/organisations/{org_id}/notifications'): FIGURES,
    ('PUT', '/v1/organisations/{org_id}/notifications'): ADMIN_ONLY,
    ('GET', '/v1/organisations/{org_id}/domains'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/domains'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/domains/{domain_id}/verify'): ADMIN_ONLY,
    ('PUT', '/v1/organisations/{org_id}/domains/{domain_id}/auto-join'): ADMIN_ONLY,
    ('DELETE', '/v1/organisations/{org_id}/domains/{domain_id}'): ADMIN_ONLY,
    ('GET', '/v1/organisations/{org_id}/notifications/chat'): ADMIN_ONLY,
    ('PUT', '/v1/organisations/{org_id}/notifications/chat'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/notifications/chat/test'): ADMIN_ONLY,
    ('DELETE', '/v1/organisations/{org_id}/notifications/chat'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/alerts/snooze'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/alerts/mute'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/alerts/unmute'): ADMIN_ONLY,
    ('POST', '/v1/plans/catalog'): PROJECT_OR_ADMIN_SETTINGS,
    ('PUT', '/v1/plans/catalog'): PROJECT_OR_ADMIN_SETTINGS,
    ('DELETE', '/v1/organisations/{org_id}/accounts/{account_id}'): ADMIN_ONLY,
    ('DELETE', '/v1/organisations/{org_id}/advisor/scenarios/{scenario_id}'): ADMIN_ONLY,
    ('DELETE', '/v1/organisations/{org_id}/invites/{invite_id}'): ADMIN_ONLY,
    ('DELETE', '/v1/organisations/{org_id}/managers/{user_id}'): ADMIN_ONLY,
    ('DELETE', '/v1/organisations/{org_id}/members/{user_id}'): ADMIN_ONLY,
    ('DELETE', '/v1/organisations/{org_id}/teams/{team_id}'): ADMIN_ONLY,
    ('GET', '/v1/organisations/{org_id}/events'): ADMIN_ONLY,
    ('GET', '/v1/organisations/{org_id}/invites'): PEOPLE_LIST,
    ('GET', '/v1/organisations/{org_id}/keys-to-review'): ADMIN_ONLY,
    ('GET', '/v1/organisations/{org_id}/managers'): ADMIN_ONLY,
    ('GET', '/v1/organisations/{org_id}/overview/export.csv'): ADMIN_ONLY,
    ('GET', '/v1/organisations/{org_id}/rollups'): ADMIN_ONLY,
    ('GET', '/v1/organisations/{org_id}/teams'): ADMIN_ONLY,
    ('GET', '/v1/organisations/{org_id}/teams/usage'): ADMIN_ONLY,
    ('GET', '/v1/organisations/{org_id}/teams/{team_id}/sizing'): ADMIN_ONLY,
    ('PATCH', '/v1/organisations/{org_id}/accounts/{account_id}'): ADMIN_ONLY,
    ('PATCH', '/v1/organisations/{org_id}/members/{user_id}'): ADMIN_ONLY,
    ('PATCH', '/v1/organisations/{org_id}/teams/{team_id}'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/accounts'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/advisor/readings'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/advisor/scenarios'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/advisor/scenarios/{scenario_id}/apply'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/advisor/snapshots'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/invites'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/managers'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/members/{user_id}/departure'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/teams'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/tree'): ADMIN_ONLY,
    ('POST', '/v1/organisations/{org_id}/tree/nodes'): ADMIN_ONLY,
    ('PUT', '/v1/organisations/{org_id}/accounts/{account_id}/nodes'): ADMIN_ONLY,
    ('PUT', '/v1/organisations/{org_id}/managers/{user_id}'): ADMIN_ONLY,
    ('PUT', '/v1/organisations/{org_id}/members/{user_id}/team'): ADMIN_ONLY,
    ('PUT', '/v1/organisations/{org_id}/projects/{project_id}/team'): ADMIN_ONLY,
    ('PUT', '/v1/organisations/{org_id}/teams/{team_id}/limits'): ADMIN_ONLY,
    ('GET', '/v1/organisations/{org_id}/accounts'): ADVISOR_READ,
    ('GET', '/v1/organisations/{org_id}/advisor'): ADVISOR_READ,
    ('GET', '/v1/organisations/{org_id}/advisor/readings'): GROUP_FIGURES,
    ('GET', '/v1/organisations/{org_id}/advisor/scenarios'): ADVISOR_COMPANY_READ,
    ('GET', '/v1/organisations/{org_id}/advisor/snapshots'): ADVISOR_READ,
    ('POST', '/v1/organisations/{org_id}/advisor/whatif'): ADVISOR_READ,
    ('GET', '/v1/insights/export.csv'): PROJECT_EXPORT_KEY_REFUSED,
    ('GET', '/v1/insights/features/export.csv'): PROJECT_EXPORT_KEY_REFUSED,
    ('GET', '/v1/insights/planner/export.csv'): PROJECT_EXPORT_KEY_REFUSED,
    ('GET', '/v1/runs/export.csv'): PROJECT_EXPORT_KEY_REFUSED,
    ('DELETE', '/v1/limits/{limit_id}'): PROJECT_ADMIN_KEY_OK,
    ('DELETE', '/v1/provider-key'): PROJECT_ADMIN_KEY_OK,
    ('POST', '/v1/jobs/{job}/retest'): PROJECT_ADMIN_KEY_OK,
    ('POST', '/v1/jobs/{job}/retest/preview'): PROJECT_ADMIN_KEY_OK,
    ('POST', '/v1/jobs/{job}/retest/{retest_id}/stop'): PROJECT_ADMIN_KEY_OK,
    ('POST', '/v1/limits'): PROJECT_ADMIN_KEY_OK,
    ('PUT', '/v1/limits/{limit_id}/used'): PROJECT_ADMIN_KEY_OK,
    ('PUT', '/v1/provider-key'): PROJECT_ADMIN_KEY_OK,
    ('DELETE', '/v1/projects/{project_id}'): PROJECT_ADMIN,
    ('DELETE', '/v1/projects/{project_id}/jobs/{job_name}'): PROJECT_ADMIN,
    ('DELETE', '/v1/projects/{project_id}/plan-notice'): PROJECT_ADMIN,
    ('DELETE', '/v1/projects/{project_id}/plan-request'): PROJECT_ADMIN,
    ('DELETE', '/v1/projects/{project_id}/tool-inputs'): PROJECT_ADMIN,
    ('GET', '/v1/projects/{project_id}'): PROJECT_ADMIN,
    ('GET', '/v1/projects/{project_id}/plan-request'): PROJECT_ADMIN,
    ('PATCH', '/v1/projects/{project_id}'): PROJECT_ADMIN,
    ('POST', '/v1/projects/{project_id}/key'): PROJECT_ADMIN,
    ('POST', '/v1/projects/{project_id}/plan-request'): PROJECT_ADMIN,
    ('POST', '/v1/projects/{project_id}/runs/{run_id}/clear-text'): PROJECT_ADMIN,
    ('PUT', '/v1/task-summary-consent'): PROJECT_ADMIN,
    ('DELETE', '/v1/jobs/{job}/summary'): PROJECT_WRITE,
    ('PATCH', '/v1/jobs/{job}'): PROJECT_WRITE,
    ('POST', '/v1/alerts/{alert_id}/resolve'): PROJECT_WRITE,
    ('POST', '/v1/groups/{group_id}/ignore'): PROJECT_WRITE,
    ('POST', '/v1/groups/{group_id}/merge'): PROJECT_WRITE,
    ('POST', '/v1/groups/{group_id}/name'): PROJECT_WRITE,
    ('POST', '/v1/jobs'): PROJECT_WRITE,
    ('POST', '/v1/jobs/{job}/check-preview'): PROJECT_WRITE,
    ('POST', '/v1/news/refresh'): PROJECT_WRITE,
    ('POST', '/v1/otlp/v1/logs'): PROJECT_WRITE,
    ('POST', '/v1/otlp/v1/metrics'): PROJECT_WRITE,
    ('POST', '/v1/runs'): PROJECT_WRITE,
    ('POST', '/v1/runs/{run_id}/label'): PROJECT_WRITE,
    ('DELETE', '/v1/organisations/{org_id}/tree/nodes/{group_id}'): GROUP_FIGURES_ADMIN_OR_MANAGER,
    ('PATCH', '/v1/organisations/{org_id}/tree/nodes/{group_id}'): GROUP_FIGURES_ADMIN_OR_MANAGER,
    ('PUT', '/v1/organisations/{org_id}/tree/nodes/{group_id}/plan'): GROUP_FIGURES_ADMIN_OR_MANAGER,
    ('GET', '/v1/organisations/{org_id}/tree/nodes/{group_id}/analytics'): GROUP_FIGURES,
    ('GET', '/v1/alerts'): PROJECT_READ,
    ('GET', '/v1/check-rules'): PROJECT_READ,
    ('GET', '/v1/flow'): PROJECT_READ,
    ('GET', '/v1/groups'): PROJECT_READ,
    ('GET', '/v1/insights/agent-task'): PROJECT_READ,
    ('GET', '/v1/insights/agent-tasks'): PROJECT_READ,
    ('GET', '/v1/insights/agents'): PROJECT_READ,
    ('GET', '/v1/insights/changes'): PROJECT_READ,
    ('GET', '/v1/insights/cost-receipt'): PROJECT_READ,
    ('GET', '/v1/insights/coverage'): PROJECT_READ,
    ('GET', '/v1/insights/daily'): PROJECT_READ,
    ('GET', '/v1/insights/features'): PROJECT_READ,
    ('GET', '/v1/insights/latency'): PROJECT_READ,
    ('GET', '/v1/insights/plan-fee'): PROJECT_READ,
    ('GET', '/v1/insights/planner'): PROJECT_READ,
    ('GET', '/v1/insights/projection'): PROJECT_READ,
    ('GET', '/v1/insights/prompt-versions'): PROJECT_READ,
    ('GET', '/v1/insights/prompts'): PROJECT_READ,
    ('GET', '/v1/insights/savings'): PROJECT_READ,
    ('GET', '/v1/insights/spend'): PROJECT_READ,
    ('GET', '/v1/insights/tool-servers'): PROJECT_READ,
    ('GET', '/v1/jobs'): PROJECT_READ,
    ('GET', '/v1/jobs/{job}/health'): PROJECT_READ,
    ('GET', '/v1/jobs/{job}/history'): PROJECT_READ,
    ('GET', '/v1/jobs/{job}/insights'): PROJECT_READ,
    ('GET', '/v1/jobs/{job}/profile'): PROJECT_READ,
    ('GET', '/v1/jobs/{job}/recommendation'): PROJECT_READ,
    ('GET', '/v1/jobs/{job}/regressions'): PROJECT_READ,
    ('GET', '/v1/jobs/{job}/retest/{retest_id}'): PROJECT_READ,
    ('GET', '/v1/jobs/{job}/retests'): PROJECT_READ,
    ('GET', '/v1/limits'): PROJECT_READ,
    ('GET', '/v1/limits/fit'): PROJECT_READ,
    ('GET', '/v1/models'): PROJECT_READ,
    ('GET', '/v1/news'): PROJECT_READ,
    ('GET', '/v1/notices'): PROJECT_READ,
    ('GET', '/v1/otlp/status'): PROJECT_READ,
    ('GET', '/v1/retest/limits'): PROJECT_READ,
    ('GET', '/v1/runs'): PROJECT_READ,
    ('GET', '/v1/runs/{run_id}'): PROJECT_READ,
    ('POST', '/v1/join/check'): PROJECT_READ,
    ('POST', '/v1/join/exchange'): PROJECT_READ,
    ('GET', '/v1/organisations/{org_id}/invites/{invite_id}/link'): PROJECT_READ_NO_KEY,
    ('POST', '/v1/invites/accept'): PROJECT_READ_NO_KEY,
    ('POST', '/v1/organisations/{org_id}/invites/{invite_id}/refresh'): PROJECT_READ_NO_KEY,
    ('PUT', '/v1/organisations/{org_id}/me/projects/{project_id}/team-count'): PROJECT_READ_NO_KEY,
    ('GET', '/v1/organisations/{org_id}/onboarding/status'): ADMIN_OR_MANAGER,
    ('POST', '/v1/organisations/{org_id}/invites/bulk'): ADMIN_OR_MANAGER,
    ('GET', '/v1/organisations/{org_id}/alerts'): FIGURES,
    ('GET', '/v1/organisations/{org_id}/breakdown'): FIGURES,
    ('GET', '/v1/organisations/{org_id}/home'): FIGURES,
    ('GET', '/v1/organisations/{org_id}/models/mix'): FIGURES,
    ('GET', '/v1/plans/catalog'): CATALOG_READ,
    ('GET', '/v1/organisations/{org_id}/connect-line'): ANY_MEMBER,
    ('GET', '/v1/organisations/{org_id}/me'): ANY_MEMBER,
    ('GET', '/v1/organisations/{org_id}/me/team'): ANY_MEMBER,
    ('GET', '/v1/organisations/{org_id}/me/usage'): ANY_MEMBER,
    ('GET', '/v1/organisations/{org_id}/members'): PEOPLE_LIST,
    ('GET', '/v1/organisations/{org_id}/notice'): ANY_MEMBER,
    ('GET', '/v1/organisations/{org_id}/overview'): COMPANY_WIDE,
    ('GET', '/v1/organisations/{org_id}/savings'): COMPANY_WIDE,
    ('GET', '/v1/organisations/{org_id}/tree'): FIGURES,
    ('POST', '/v1/organisations/{org_id}/join/code'): ANY_MEMBER,
    ('POST', '/v1/organisations/{org_id}/notice/ack'): ANY_MEMBER,
    ('PUT', '/v1/organisations/{org_id}/me/job-role'): ANY_MEMBER,
    ('GET', '/auth/config'): PUBLIC,
    ('GET', '/healthz'): PUBLIC,
    ('GET', '/v1/email/unsubscribe/{token}'): PUBLIC,
    ('GET', '/v1/invites/{token}/check'): PUBLIC,
    ('POST', '/v1/email/unsubscribe/{token}'): PUBLIC,
    ('GET', '/v1/me'): SIGNED_IN,
    ('GET', '/v1/permissions'): SIGNED_IN,
    ('GET', '/v1/projects'): SIGNED_IN,
    ('GET', '/v1/workspaces'): SIGNED_IN,
    ('PATCH', '/v1/me/ui-flags'): SIGNED_IN,
    ('POST', '/v1/projects'): SIGNED_IN,
    ('GET', '/healthz/scheduler'): SCHEDULER,
}

# Routes the walk does not call (see _walk_engine.NEVER_WALKED) and the sample-company routes (walked as a sample visitor, not as these callers).
DEMO_ROUTES = {("GET", "/v1/demo/company"), ("GET", "/v1/demo/personas"), ("POST", "/v1/demo/session"), ("POST", "/v1/demo/start")}

# Where today's behaviour is not what docs/company_portal/06_master_plan.md says. Encoded as it is; changing a permission means changing the row above.
PLAN_DIFFS: dict[str, str] = {}
