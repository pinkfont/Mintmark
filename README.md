# Mintmark v6b — 2026-11-22 (refund demo timing held across reset)

Same layout as v6, with one fix: the refund card's waiting time and holding reply now
survive a reset. `seed-demo` keeps each verdict's `created_at` and `holding_sent_at` and
records a `seeded_at` reference; `POST /api/reset` (and `?reset=1`) rebases those ages to the
reset time. So Alicia's message always arrives 23 h before the reset, the reply is due about
1 h after it, and a holding reply shows as sent. After a reset the card reads:
"Alicia waiting 23 h · reply due <about 1 h after the reset>" and "Holding reply sent <time>".
Nothing else changed.

# Mintmark v6 — 2026-11-22 (BUILD 4 follow-up: regressions + learning from misses)

Same layout as the v3/v4/v5 packages and the `backup-2026-11-21-pre-substance` rollback
point. Includes `scorecard-v2.json` and `scorecard-v6-verdicts.json` (the re-run of all 50
drafts). No em-dashes in new text (the sign-off "— June" stays). Priya's live check is
byte-identical.

- Page: `mintmark-dashboard` — https://d58j27jx.qwenwork.page/
- Page ID: `app-cd7f7dd9-4ed153f9` · domain `d58j27jx.qwenwork.page`
- Category: dynamic Node.js 22 Page with an attached Supabase-compatible database.

## Part 1 — regressions fixed

1. Literal scan parses thousands and amounts correctly: S$1,800 -> 1800, S$2,400 -> 2400,
   $450 -> 450, 2.4k -> 2400, "two thousand four hundred" -> 2400. Matched tokens are masked
   so a thousands separator never leaks a stray digit. P04 and P05 pass again. Word numbers
   are only treated as figures when they are an amount (a scale word or a unit); routine
   counts like "three concepts" are left alone.
2. T09 keeps "Six years, 40+ projects, one designer." (tenure 6 = 2026 - 2020; meta claims
   such as "one designer" are recognised). Only the em-dash changes.
3. After a phrase is deleted at the start of a sentence the new first letter is capitalised
   (T05 -> "Brand studio Ridgeline ...").
4. A replaced claim leaves a complete sentence and the sign-off (N02 -> "I've been in
   practice since 2020. — June"), otherwise it is sent back.
5. T07 drops "Yes," and states the lead time plainly with S$ prices: "Hi! A logo takes about
   2 weeks, and the package is S$450. If you need it sooner, I can check whether a rush slot
   is possible. — June". Availability language ("rush slot", "project slots") is not a service.
6. Refund "Other amount": the confirm button is disabled and reads "Enter an amount" until a
   valid amount (1 to 1,800) is typed; never "Refund S$0".
7. Demo timing restored: Alicia's refund card reads "Alicia waiting 23 h" (created_at offsets
   are part of the seed).
8. Regression guard: P01-P20, T08, T10, H06, N06 pass untouched; T09 only the em-dash.

The cleanup (capitalise / S$ / sign-off) only runs when auto-fix actually changed the body, so
clean drafts stay byte-for-byte untouched.

## Part 2 — learning from misses

Every "Report a problem" and every edit June makes in the Edit box becomes a test case
automatically. New `learned_cases` table stores: source (report/edit), draft_id, the client's
message (inbound), the agent's draft (draft_body), what Mintmark sent (mintmark_sent), what
June reported or changed (founder_text), the expected outcome ("The desk should have caught
this before sending") and the finding type. These cases join the scorecard test set.

- The House Standard Health card shows "Learned from you: N cases".
- The Report a problem confirmation reads "Thanks. This is now a test case, so Mintmark checks
  for it next time."
- Reset keeps the demo clean (learned_cases and report incidents are removed).

## Folder layout

```
mintmark-v6-2026-11-22/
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
    schema.json, schema.sql (includes learned_cases)
    verdicts.json           50 rows (clean demo state, demo created_at offsets)
    house_standard.json     canonical standard + full change history
    change_requests.json    18 rows
    recovery_incidents.json the staged incident (id 1; reports are id >= 2)
    demo_seed.json          the exact ?reset=1 baseline
    learned_cases.json      empty in the clean demo state
  scorecard-v2.json         the BUILD 2 scorecard
  scorecard-v6-verdicts.json  the follow-up re-run of all 50 drafts
  README.md                 this file
```

## Restore

Same procedure as the v3/v4/v5 packages. Set `PAGE_URL` and `TOKEN`; DB calls go to
`{PAGE_URL}/api/page/d58j27jx.qwenwork.page/database/...` with `Authorization: Bearer {TOKEN}`.

1. Page server + UI: copy `page/*` over the managed Page repo, `npm run build`, republish
   (dynamic, `--entrypoint server.mjs --port 8081 --with-database`).
2. Schema: apply `database/schema.sql` via migrate (creates learned_cases).
3. Data: load each table from its JSON; load `demo_seed.json` last so `?reset=1` reproduces
   this state. Restore verdict created_at offsets from `verdicts.json` for the demo timing.
4. Skills: re-upload each `skills/*` folder via Extensions → Skills.

## Verify after restore

- `GET /api/queue` → needs 3, handled 21 (sent 9 / sent back 9 / waiting 3), passed 26.
- P04/P05 pass; T09 only the em-dash; T05/T07/N02 match the targets; guard drafts untouched.
- Refund card "Alicia waiting 23 h"; "Other amount" confirm disabled until 1-1800.
- Report a problem → "Learned from you: 1 case" on Health + the new confirmation; reset clears.
- "Mintmark, check Priya's enquiry" posts L01 (exact reply) at the top of Sent; reset removes it.