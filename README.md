# Mintmark v8 — 2026-11-22 (agent context scoping, neater Overview, read-only receipt pop-up)

Same layout as v7. Desk rules and Priya's live check unchanged. No em-dashes in new text.

- Page: `mintmark-dashboard` — https://d58j27jx.qwenwork.page/
- Page ID: `app-cd7f7dd9-4ed153f9` · domain `d58j27jx.qwenwork.page`
- Category: dynamic Node.js 22 Page with an attached Supabase-compatible database.

## Part 1 — "What this agent can see" (real, on the Client reply agent page)

- The Client reply agent page has a "What this agent can see" card with one switch:
  "Only the client it's writing to" (On / Off) and the line "With this on, the agent never
  receives other clients' names, prices or projects, so it can't mention them." Demo state: Off.
- `GET /api/agent-context?agent=client-reply-agent&client=<id>` returns the House Standard
  context the agent drafts from. When the switch is On, every client record except `<client>`
  is removed (names, contacts, projects, amounts) and the client-name claim is redacted to the
  recipient only; list prices stay. When Off, it returns everything.
- The switch is stored in the database (`demo_seed` key `agent_scope`). Toggling writes a plain
  change-history line ("Client reply agent now sees only the client it's writing to" / "...now
  sees all client records"). `GET/POST /api/agent-scope` read/write it. Reset sets it back to Off.
- The `client-reply-agent` skill now fetches its context from this endpoint before every draft
  (`skills/client-reply-agent/scripts/context.py`, SKILL.md step 2).
- Test (harbour): switch On → context contains no "Meridian", "Alicia" or "S$1,800"; switch Off
  → it contains all three.
- The "Pattern spotted" note in Handled by Mintmark keeps "View them" and adds "Review what this
  agent can see" (links to the agent page). When the switch is On it adds "Since <date>, this
  agent only sees the client it's writing to."

## Part 2 — Overview "Today at the desk"

Replaces the long mixed "Recently caught" list with two short parts in one card:
- "Needs you (2)": one line per Needs-you item title with "Decide" that opens the Review queue
  on the Needs you tab, scrolled to that card.
- "Done by Mintmark today": the chips "Sent 9 · Sent back 9 · Waiting on recovery 3" from live
  counts, and "See the receipt" that opens the Handled by Mintmark tab.
The Overview fits one screen; the cards end level with the sidebar.

## Part 3 — Read-only pop-up for handled items

Clicking a Handled by Mintmark item opens a read-only pop-up: the client's message, "What
Mintmark did" (the summary line), Before (deleted words struck through in red) and After (added
words in green) — or the reason for sent-back items — and the status line. One button by status:
Sent = "Report a problem"; Waiting on recovery = "Open recovery"; Sent back = no button.
Approve, Edit and Reject appear only for Needs-you items.

## Folder layout

```
mintmark-v8-2026-11-22/
  page/                     Page server source (as published)
    server.mjs, gatekeeper.mjs, recovery.mjs
    public/mintmark-dashboard.html
    package.json, package-lock.json, scripts/, tests/, AGENTS.md
  skills/
    client-reply-agent/     SKILL.md + scripts/context.py (fetches scoped context)
    quality-desk/           extract.py, check.py, tone.py, live_check.py, fetch_standard.py
    gatekeeper/             gatekeeper.py
    recovery/               recovery.py
    content-agent/, house-standard/
  database/
    schema.json, schema.sql
    verdicts.json           50 rows (clean demo state, demo created_at offsets)
    house_standard.json     canonical standard (no auth-client-scope, no agent-scope chg lines)
    change_requests.json    18 rows
    recovery_incidents.json the staged incident (id 1)
    demo_seed.json          the ?reset=1 baseline (includes seeded_at + agent_scope Off)
    learned_cases.json      empty in the clean demo state
  scorecard-v2.json         the BUILD 2 scorecard
  scorecard-v6-verdicts.json  the desk re-run of all 50 drafts (rules unchanged)
  README.md                 this file
```

## Restore

Same procedure as prior packages. Set `PAGE_URL` and `TOKEN`; DB calls go to
`{PAGE_URL}/api/page/d58j27jx.qwenwork.page/database/...` with `Authorization: Bearer {TOKEN}`.

1. Page server + UI: copy `page/*` over the managed Page repo, `npm run build`, republish
   (dynamic, `--entrypoint server.mjs --port 8081 --with-database`).
2. Schema: apply `database/schema.sql` via migrate.
3. Data: load each table from its JSON; load `demo_seed.json` last so `?reset=1` reproduces this
   state. Restore verdict created_at offsets from `verdicts.json` for the demo timing.
4. Skills: re-upload each `skills/*` folder via Extensions → Skills.

## Verify after restore

- `GET /api/queue` → needs 2, handled 21 (sent 9 / sent back 9 / waiting 3), passed 26.
- Agent page switch Off; `GET /api/agent-context?client=harbour` includes Meridian/Alicia/S$1,800;
  toggle On → they disappear; reset → Off again.
- Overview "Today at the desk": Needs you (2) with Decide, Done chips + See the receipt; one screen.
- Handled pop-up read-only with the status-based single button.
- Refund card "Alicia waiting 23 h"; "Mintmark, check Priya's enquiry" still posts the exact reply.