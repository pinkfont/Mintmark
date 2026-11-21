# Mintmark v2 — 2026-11-21 (substance check, auto-fix, bundling, timers)

Full snapshot of the Mintmark project after BUILD 2. Same layout as the
`backup-2026-11-21-pre-substance` rollback point. Nothing here is required to run the
live Page; it is a restore/export package.

- Page: `mintmark-dashboard` — https://d58j27jx.qwenwork.page/
- Page ID: `app-cd7f7dd9-4ed153f9` · domain `d58j27jx.qwenwork.page`
- Category: dynamic Node.js 22 Page with an attached Supabase-compatible database.

## What BUILD 2 added

- House Standard: `voice-substance`, `voice-answer`, `voice-patterns`, `auth-autofix`,
  `reply-promise`, `holding-reply`, plus `svc-brand-audit` and `lead-brand-audit`
  (each logged through the gatekeeper with a change-history line).
- Quality desk: substance check (answer/delete/swap tests, new `returned` lane),
  deterministic slop-pattern fixes, and "look it up, never guess" auto-fix with a full
  re-check. The AI labels/extracts at temperature 0; check.py decides every verdict.
- Dashboard: review queue split into "Needs you" and "Handled by Mintmark" (Fixed for
  you with before/after + Undo fix, Sent back to the agent, Held by recovery); bundle
  cards (photoshoot, refund with three choices, leak alert); reply timers and holding
  replies; the "What Mintmark knows" card now shows substance, patterns and replies.
- Recovery: held quotes (H01, T01) released to S$450 when the price-logo change is
  approved; the H04 discount moved into step 4 as an optional goodwill gesture.

## Folder layout

```
mintmark-v2-2026-11-21/
  page/                     Page server source (as published)
    server.mjs              HTTP server + all API routes (verdicts, queue, house-standard,
                            change-requests, recovery, seed-demo, reset)
    gatekeeper.mjs          Gatekeeper decision + write + undo logic
    recovery.mjs            Recovery staging / approve / takeover / release-held
    public/mintmark-dashboard.html   The full dashboard UI (single file)
    package.json, package-lock.json, scripts/, tests/, AGENTS.md
  skills/                   Agent skills (SKILL.md + scripts)
    quality-desk/           extract.py, check.py, tone.py, fetch_standard.py, references/checks.md
    gatekeeper/             gatekeeper.py
    recovery/               recovery.py
  database/                 Full data export
    schema.json, schema.sql
    verdicts.json           50 rows (26 pass / 14 fix / 6 block / 4 returned)
    house_standard.json     canonical standard + full change history
    change_requests.json    17 rows
    recovery_incidents.json the staged incident
    demo_seed.json          the exact ?reset=1 baseline (house_standard, change_requests, verdicts)
  README.md                 this file
```

## Restore

Same procedure as the backup package. Set `PAGE_URL` to the Page API base and `TOKEN`
to the agent token; DB calls go to `{PAGE_URL}/api/page/d58j27jx.qwenwork.page/database/...`
with `Authorization: Bearer {TOKEN}`.

1. Page server + UI: copy `page/*` over the managed Page repo (or `git checkout` the
   desired commit), `npm run build`, then republish with the qw-pages publisher
   (dynamic, `--entrypoint server.mjs --port 8081 --with-database`).
2. Schema: apply `database/schema.sql` via the migrate endpoint. If the verdicts table
   predates BUILD 2, ensure the verdict CHECK constraint allows `returned` and the
   columns `deleted_sentences`, `returned_reason`, `holding_sent_at` exist.
3. Data: load each table's rows from its JSON file (verdicts via `POST /api/verdicts`,
   house_standard via `POST /api/house-standard`, the rest via REST insert). Load
   `demo_seed.json` last so `?reset=1` reproduces this exact state.
4. Skills: re-upload each `skills/*` folder (zip with SKILL.md at the root) via
   Extensions → Skills, or copy into the workspace skills directory.

## Verify after restore

- `GET /api/queue` → counts needs 3, handled 21, passed 26, padding_cut 13; needs_you
  cards = photoshoot bundle, refund, leak alert; held = T01, H01, H04.
- `?reset=1` restores that state (incident correction waiting, goodwill pending).
- Approving the price-logo change releases H01/T01 to S$450 ("2 held quotes corrected
  and sent"); approving the correction with the goodwill checkbox appends the 10% line.