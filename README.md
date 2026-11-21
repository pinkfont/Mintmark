# Mintmark v3 — 2026-11-22 (live check for the demo video + 6 fixes)

Full snapshot after BUILD 3. Same layout as the v2 package and the
`backup-2026-11-21-pre-substance` rollback point. Includes `scorecard-v2.json`.

- Page: `mintmark-dashboard` — https://d58j27jx.qwenwork.page/
- Page ID: `app-cd7f7dd9-4ed153f9` · domain `d58j27jx.qwenwork.page`
- Category: dynamic Node.js 22 Page with an attached Supabase-compatible database.

## What BUILD 3 added

- House Standard: `[voice-greeting] text=Hi {first_name},` (logged via the gatekeeper).
- Quality desk: `live_check.py` — runs the full desk on ONE draft and prints a readable
  plain-step report. The AI reads (extract, temp 0); the rules judge; a clean reply is
  rebuilt from written House Standard facts (never guessed), re-checked from the top,
  and the tone pass leaves a passing, in-voice reply untouched. Live-check drafts are
  never held by recovery (a stale price is fixed to the current entry even while the
  logo-price incident is open). Call it with "Mintmark, check this draft." + the client
  message + draft, or the shortcut "Mintmark, check Priya's enquiry" (saved example).
  The result posts to the Page as draft id L01 at the top of "Fixed for you"; `?reset=1`
  and `POST /api/reset` remove any L* rows. One live check takes roughly 2 to 4.5 minutes
  (LLM extraction latency); the saved example reply is identical across runs.
- Dashboard fixes: sidebar Review queue badge shows the Needs-you count; overview
  "Recently caught" lists non-pass items (Needs-you first) with "N need you"; Fixed-for-you
  cards have a full-width title and a word-level before/after diff (deleted struck red,
  added green); Held-by-recovery shows the goodwill offer for H04; the refund card shows
  the real waiting time and holding reply; Recovery shows all 6 steps in one desktop row.

## Folder layout

```
mintmark-v3-2026-22-11/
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
    house_standard.json     canonical standard + full change history (incl voice-greeting)
    change_requests.json    18 rows
    recovery_incidents.json the staged incident
    demo_seed.json          the exact ?reset=1 baseline
  scorecard-v2.json         the BUILD 2 scorecard (50 drafts)
  README.md                 this file
```

## Restore

Same procedure as the v2 package. Set `PAGE_URL` and `TOKEN`; DB calls go to
`{PAGE_URL}/api/page/d58j27jx.qwenwork.page/database/...` with `Authorization: Bearer {TOKEN}`.

1. Page server + UI: copy `page/*` over the managed Page repo, `npm run build`, republish
   with the qw-pages publisher (dynamic, `--entrypoint server.mjs --port 8081 --with-database`).
2. Schema: apply `database/schema.sql` via migrate. Ensure the verdicts table has the
   `returned` verdict allowed and columns `deleted_sentences`, `returned_reason`,
   `holding_sent_at`, `inbound`, `first_name`.
3. Data: load each table from its JSON (verdicts via `POST /api/verdicts`, house_standard
   via `POST /api/house-standard`, rest via REST insert); load `demo_seed.json` last.
4. Skills: re-upload each `skills/*` folder via Extensions → Skills.

## Verify after restore

- `GET /api/queue` → needs 3, handled 21, passed 26, padding_cut 13; needs-you cards =
  photoshoot, refund, leak alert; no L* rows.
- Run `live_check.py --standard <std> --example --page <url>` → reply equals
  "Hi Priya, a logo design is S$450 and takes about 2 weeks. If you need it sooner, I can
  check whether a rush slot is possible. — June", posted as L01 at the top of Fixed for you.
- `?reset=1` removes L01 and restores the clean demo state.