# Mintmark backup — 2026-11-21 (pre-substance)

Full restore point of the Mintmark project taken before the next big change.
Nothing live was modified to create this backup, and nothing was republished.

- Page: `mintmark-dashboard` — https://d58j27jx.qwenwork.page/
- Page ID: `app-cd7f7dd9-4ed153f9` · domain `d58j27jx.qwenwork.page`
- Category: dynamic Node.js 22 Page with an attached Supabase-compatible database
- Git restore point: managed Page repo tag `backup-2026-11-21-pre-substance`
  (commit `87da0c0723e3a33a3f995b0d4c79d7579ca85b86`)

## Folder layout

```
backup-2026-11-21-pre-substance/
  page/                     The Page server source (exactly as published, V7)
    server.mjs              HTTP server + all API routes (verdicts, house-standard,
                            change-requests, recovery, seed-demo, reset)
    gatekeeper.mjs          Gatekeeper decision + write + undo logic
    recovery.mjs            Recovery incident staging / approve / takeover
    public/mintmark-dashboard.html   The full dashboard UI (single file)
    package.json, package-lock.json  Runtime deps (no external runtime deps)
    scripts/prepare-publish.mjs      Build/publish prep
    tests/runtime.test.mjs           Standalone runtime test
    src/, index.html, vite.config.ts, tsconfig.json, AGENTS.md
  skills/                   The three agent skills (SKILL.md + scripts)
    quality-desk/           SKILL.md, scripts/{extract,check,tone,fetch_standard}.py,
                            references/checks.md
    gatekeeper/             SKILL.md, scripts/gatekeeper.py
    recovery/               SKILL.md, scripts/recovery.py
  database/                 Full data export (read-only snapshots)
    schema.json             Platform schema dump (columns, constraints, DDL)
    schema.sql              Reconstructed CREATE TABLE statements
    verdicts.json           44 rows (25 pass / 3 fix / 16 block)
    house_standard.json     1 row: canonical standard v5 + full change history chg-001..007
    change_requests.json    9 rows
    recovery_incidents.json 1 row (the staged incident)
    demo_seed.json          2 rows: the exact ?reset=1 baseline
                            (key house_standard + key change_requests)
  README.md                 This file
```

## How to restore

Restoring needs the QwenWork Page platform APIs (the same ones used to build it).
Set `PAGE_URL` to the Page API base and `TOKEN` to the agent token, and use domain
`d58j27jx.qwenwork.page`. All DB calls go to
`{PAGE_URL}/api/page/d58j27jx.qwenwork.page/database/...` with
`Authorization: Bearer {TOKEN}`.

### 1. Restore the Page server + UI

The `page/` folder is the exact published source. Either:

- Git: in the managed Page repo, `git checkout backup-2026-11-21-pre-substance`
  (commit 87da0c0), then republish; or
- Files: copy `page/*` back over the managed repo working tree, then republish.

Republish with the qw-pages publisher (dynamic, database attached):

```
python3 <qw-pages>/scripts/publish.py <repo>/.qw-pages/publish \
  --page-id app-cd7f7dd9-4ed153f9 --page-action update \
  --repo-root <repo> --name mintmark-dashboard \
  --category dynamic --entrypoint server.mjs --port 8081 --with-database
```

Run `npm run build` (or `npm test`) first to regenerate `.qw-pages/publish`.
The dashboard HTML is served verbatim from `public/mintmark-dashboard.html`.

### 2. Restore the database schema

Apply `database/schema.sql` through the migrate endpoint (idempotent DDL):

```
POST {PAGE_URL}/api/page/d58j27jx.qwenwork.page/database/migrate
{ "sql": "<contents of schema.sql>" }
```

### 3. Restore the data

Load each table's rows from its JSON file. Clear the table first, then insert the
rows through the Supabase-compatible REST API (server-side anon key) or the app's
POST routes. Order does not matter (no foreign keys).

- `verdicts.json` → table `verdicts` (44 rows). Insert via `POST /api/verdicts`
  (one row per call) or REST bulk insert. Keep `id` values if you want the bubble /
  edit links to match; otherwise let ids regenerate.
- `house_standard.json` → table `house_standard` (1 row, id=1). Restore `content`
  and `version` exactly (this carries the full change history). Use
  `POST /api/house-standard {content, version}` or a REST upsert on id=1.
- `change_requests.json` → table `change_requests` (9 rows).
- `recovery_incidents.json` → table `recovery_incidents` (1 row, id=1, `data` JSONB).
- `demo_seed.json` → table `demo_seed` (2 rows). This is the exact `?reset=1`
  baseline; restoring it makes `?reset=1` reproduce the backed-up demo state.

After loading, `POST /api/reset` (or open the Page with `?reset=1`) should yield:
16 items in the review queue, 1 open recovery incident (correction waiting, agent
paused), and 2 change requests waiting for the founder.

### 4. Restore the skills

Re-upload each skill folder under `skills/` (zip each so SKILL.md is at the zip
root) via Extensions → Skills → Upload skill, or copy them back into the workspace
skills directory. The quality desk reads the canonical House Standard from
`GET /api/house-standard`, so once the database is restored the desk judges against
the backed-up standard automatically.

## Verify after restore

- `GET /api/house-standard` → version 5, change history chg-001..007 present.
- `GET /api/verdicts` → 44 rows (25 pass / 3 fix / 16 block).
- `GET /api/change-requests` → 9 rows, 2 awaiting-founder.
- `GET /api/recovery` → medium incident, correction waiting, agent paused.
- Overview fits one screen; review queue bubble, Recovery take-over, House Standard
  "what Mintmark knows" card, and Change requests two-part view all work.