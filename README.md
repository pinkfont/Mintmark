# Mintmark v4 — 2026-11-22 (hide internal ids from the founder's view)

Text-only cleanup on top of v3. Same layout as the v3 package and the
`backup-2026-11-21-pre-substance` rollback point. Includes `scorecard-v2.json`.
No data, rules, or layout changed; internal ids stay in the data and in
"Show the exact entry".

- Page: `mintmark-dashboard` — https://d58j27jx.qwenwork.page/
- Page ID: `app-cd7f7dd9-4ed153f9` · domain `d58j27jx.qwenwork.page`
- Category: dynamic Node.js 22 Page with an attached Supabase-compatible database.

## What v4 changed (display text only)

- Review queue photoshoot card: originals show their kind plus text ("Studio booking:
  ...", "Photographer booking: ...") instead of test ids.
- Recovery header: "Client reply agent" instead of the agent slug.
- Recovery step 3 (Contain): "Client reply agent paused. Held: 2 quotes to new enquiries
  that use the old S$380 logo price."
- Recovery step 5 (Fix the cause): links to the change request by its plain title
  "Lock in S$450 as the logo price"; the done note no longer lists ids.
- Every page (Overview, Review queue both tabs, full-text bubble, Recovery, House
  Standard, Change requests, agent pages) shows plain words instead of test ids, entry
  ids, agent slugs, or change-request numbers. The House Standard health list names facts
  in plain words; change-history and change-request titles are plain sentences.
- "Show the exact entry" still reveals the raw entry line (ids kept there and in data).

## Folder layout

```
mintmark-v4-2026-11-22/
  page/                     Page server source (as published)
    server.mjs, gatekeeper.mjs, recovery.mjs
    public/mintmark-dashboard.html
    package.json, package-lock.json, scripts/, tests/, AGENTS.md
  skills/
    quality-desk/           extract.py, check.py, tone.py, live_check.py,
                            fetch_standard.py, references/checks.md
    gatekeeper/             gatekeeper.py
    recovery/               recovery.py
  database/
    schema.json, schema.sql
    verdicts.json           50 rows (clean demo state, no L* rows)
    house_standard.json     canonical standard + full change history
    change_requests.json    18 rows
    recovery_incidents.json the staged incident (plain-word step notes)
    demo_seed.json          the exact ?reset=1 baseline
  scorecard-v2.json         the BUILD 2 scorecard (50 drafts)
  README.md                 this file
```

## Restore

Same procedure as the v3 package. Set `PAGE_URL` and `TOKEN`; DB calls go to
`{PAGE_URL}/api/page/d58j27jx.qwenwork.page/database/...` with `Authorization: Bearer {TOKEN}`.

1. Page server + UI: copy `page/*` over the managed Page repo, `npm run build`, republish
   with the qw-pages publisher (dynamic, `--entrypoint server.mjs --port 8081 --with-database`).
2. Schema: apply `database/schema.sql` via migrate (verdicts table allows `returned` and
   has columns deleted_sentences, returned_reason, holding_sent_at, inbound, first_name).
3. Data: load each table from its JSON; load `demo_seed.json` last so `?reset=1` reproduces
   this state.
4. Skills: re-upload each `skills/*` folder via Extensions → Skills.

## Verify after restore

- `GET /api/queue` → needs 3, handled 21, passed 26, padding_cut 13; no L* rows.
- No test ids, entry ids, agent slugs, or request numbers visible in any normal view;
  "Show the exact entry" still shows the raw line.
- "Mintmark, check Priya's enquiry" still posts L01 at the top of Fixed for you; `?reset=1`
  removes it.