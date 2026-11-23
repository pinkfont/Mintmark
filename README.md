# Mintmark v9 — 2026-11-23 (final export)

Same layout as v8. This is the current, final version of the whole project, including
everything changed since v8 — most recently the "Why it changed" rule lines in the
review pop-up (Page version V22). No code was changed for this export; the live check
was not run and the demo was not reset.

- Page: `mintmark-dashboard` — https://d58j27jx.qwenwork.page/
- Page ID: `app-cd7f7dd9-4ed153f9` · domain `d58j27jx.qwenwork.page`
- Category: dynamic Node.js 22 Page with an attached Supabase-compatible database.
- Excludes: node_modules, .env files, keys and tokens.

## What v9 adds over v8

- "Why it changed" list in the read-only Handled pop-up (Sent, Sent back, Waiting on
  recovery). One line per change in the form `what changed · entry id: House Standard
  wording, short`, built only from the verdict's stored findings (entry, reason, result,
  section) and deleted_sentences plus the House Standard entry wording. Verified/pass
  findings are skipped, duplicates merged, stored reasons de-em-dashed, at most 6 lines
  with "+N more". Needs-you pop-ups are unchanged.

## Everything from v8 (still present)

- Part 1: "What this agent can see" switch on the Client reply agent page; real
  `GET /api/agent-context` scoping (On removes every client record except the recipient);
  `GET/POST /api/agent-scope`; toggling writes a change-history line; reset sets Off;
  client-reply-agent skill fetches scoped context before drafting; "Pattern spotted" note
  with "View them" + "Review what this agent can see" and a "Since <date>" line when On.
- Part 2: Overview "Today at the desk" card (Needs you with Decide, Done chips + See the
  receipt); fits one screen, cards level with the sidebar.
- Part 3: read-only handled pop-up with the status-based single button (Sent = Report a
  problem; Waiting = Open recovery; Sent back = none).
- BUILD 4 follow-up: literal-scan thousands/k/word-number parsing; T09/T05/N02/T07 fixes;
  refund "Other amount" (1–1,800) with disabled "Enter an amount" confirm; refund buttons
  Refund S$200 / Other amount / Don't refund; leak alert removed from Needs you (Needs you 2);
  demo timing held across reset (Alicia waiting 23 h).
- Learning from misses: learned_cases table; Report a problem / Edit become test cases;
  "Learned from you: N cases" on the Health card; reset clears them.

## Folder layout

```
mintmark-v9-2026-11-23/
  page/                     Page server source (as published, V22)
    server.mjs, gatekeeper.mjs, recovery.mjs
    public/mintmark-dashboard.html
    package.json, package-lock.json, scripts/, tests/, AGENTS.md
  skills/
    client-reply-agent/     SKILL.md + scripts/context.py
    quality-desk/           extract.py, check.py, tone.py, live_check.py, fetch_standard.py
    gatekeeper/             gatekeeper.py
    recovery/               recovery.py
    content-agent/, house-standard/
  database/
    schema.json, schema.sql
    verdicts.json           current rows (clean demo state)
    house_standard.json     canonical standard + change history
    change_requests.json    18 rows
    recovery_incidents.json the staged incident (id 1)
    demo_seed.json          the ?reset=1 baseline (seeded_at + agent_scope Off)
    learned_cases.json      empty in the clean demo state
  scorecard-v2.json         the BUILD 2 scorecard
  scorecard-v6-verdicts.json  the desk re-run of all 50 drafts (rules unchanged)
  README.md                 this file
```

## Restore

Set `PAGE_URL` and `TOKEN`; DB calls go to
`{PAGE_URL}/api/page/d58j27jx.qwenwork.page/database/...` with `Authorization: Bearer {TOKEN}`.

1. Page server + UI: copy `page/*` over the managed Page repo, `npm install`, `npm run build`,
   republish (dynamic, `--entrypoint server.mjs --port 8081 --with-database`).
2. Schema: apply `database/schema.sql` via migrate.
3. Data: load each table from its JSON; load `demo_seed.json` last so `?reset=1` reproduces the
   clean state. Restore verdict created_at offsets from `verdicts.json` for the demo timing.
4. Skills: re-upload each `skills/*` folder via Extensions → Skills.

## Verify after restore

- `GET /api/queue` → needs 2, handled 21 (sent 9 / sent back 9 / waiting 3), passed 26.
- Handled pop-up shows the "Why it changed" rule lines; Needs-you pop-ups unchanged.
- Agent page switch Off; `GET /api/agent-context?client=harbour` scoping works On/Off.
- Overview "Today at the desk"; refund "Other amount"; "Alicia waiting 23 h".
- "Mintmark, check Priya's enquiry" posts L01 (exact reply) at the top of Handled with its rule lines.