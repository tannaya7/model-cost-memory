# The join contract (what `npx tokenheron join <code>` expects from the server)

Status: written by lane 2D (terminal side). The server routes are built by another lane. Source of the design:
`docs/company_portal/06_master_plan.md` sections 2.6 and 4. If the server differs, change this file and `src/join.js` together.

Two details are an ADDITION to plan section 4 and need the server lane to agree:

1. `POST /v1/join/check` (new): looks at a code WITHOUT using it, so the terminal can say which company the code is for before the
   person agrees. Rate-limited, same generic errors as `invites/{token}/check`.
2. The terminal does not run a browser sign-in. The plan makes the code itself the proof of who the person is (made after they signed in
   on the website and accepted), so there is no device-code step. The glossary's "Step 1 of 3: signing in" is the exchange call.

All calls: `POST {address}{path}`, `content-type: application/json`, header `user-agent: tokenheron-cli`. Time limit: 6 seconds.
The address is `--address`, else `TOKENHERON_API_URL`, else the saved one in `~/.tokenheron/config`, else the hosted address.

## POST /v1/join/check

Request: `{ "code": "ACME-4F7K-92QX" }` (the code as typed, upper-cased by the terminal)

Response 200:

```json
{
  "company_name": "Acme Studio",
  "made_by_name": "Priya",
  "for_name": "Ana",
  "min_group": 5
}
```

`min_group` is the smallest group size the company shows (5 by default, 3 in small mode); it appears in the consent text.
The response never carries an email, a user id or a project id.

## POST /v1/join/exchange

Called only after the person has said yes. Uses the code up. Creates the person's private seat project, records the consent
(event `usage_counted_via_join`, notice version, time) and mints a project key, shown once, to this terminal only.

Request: `{ "code": "ACME-4F7K-92QX", "device": { "platform": "win32", "tools": ["claude-code"] } }`

Response 200:

```json
{
  "company_name": "Acme Studio",
  "person_name": "Ana",
  "email": "ana@acme.com",
  "project_key": "th_live_...",
  "notice_version": "company-notice-4",
  "privacy_url": "https://dashboard.example.com/privacy"
}
```

`email` is returned only to this terminal, for the line "signed in as ...". `project_key` is written into each tool's own settings
file and into `~/.tokenheron/join.json` (owner-only), and is never printed.

## Errors (both routes)

HTTP 400, 404, 409 or 410 with `{ "error": "invalid" | "used" | "expired" }`. Any other 4xx counts as `invalid`.
Any 5xx, or no answer in 6 seconds, is "we could not reach TokenHeron" in the terminal; nothing was changed on this computer.

| error     | terminal says                                                  |
|-----------|----------------------------------------------------------------|
| `invalid` | This code did not work: it is not valid.                       |
| `used`    | This code did not work: it was already used.                   |
| `expired` | This code did not work: it expired (codes last 7 days).        |

## What the terminal writes on this computer (never inside a code folder)

- each connected tool's own settings file in the home folder (`~/.claude/settings.json`, `~/.gemini/settings.json`, `~/.codex/config.toml`)
  after the person agrees, with a copy of the old file next to it;
- `~/.tokenheron/<tool>-connect.json` (what was added), as before;
- `~/.tokenheron/join.json` (owner-only): company, address, the key, and for each tool the original bytes of the settings file, so
  `npx tokenheron undo` restores it byte for byte.
