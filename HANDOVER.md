# Mintmark Handover Note

Written 23 Nov 2026. This note lets a new QwenWork task pick up Mintmark cold, starting
from the code on GitHub (the v9 export). It assumes no access to the original chat. Read
it top to bottom before touching anything. Nothing in this note requires you to change
code, run the live check, or reset the demo just to understand the project.

## 1. What Mintmark is, and the demo story

Mintmark is a quality desk and founder dashboard for a one-person business. It sits
between worker AI agents (which draft replies, quotes and posts) and the outside world.
Every outgoing item is checked against a single source of truth called the House Standard
before it can reach a client. The desk fixes what it safely can from written facts, sends
back what it cannot, and routes anything that needs a human decision to the founder. It
was built for the QwenWork x Hashmeta OPC hackathon.

The demo business is Ridgeline Studio, run by June Tan. It is a solo brand and web design
practice in Singapore, founded in 2020. The House Standard records its prices (logo design
S$450, brand identity package S$1,800, 5-page website S$2,400, monthly design retainer
S$600, brand audit S$300, rush surcharge 25 percent), services, lead times (logo 2 weeks,
brand identity 4 weeks, website 6 weeks, brand audit 1 week), provable claims (delivered
40+ projects, in practice since 2020, no awards), voice rules, client boundaries and
authority limits.

There are two existing clients in the records:
- Meridian Coffee Roasters, contact Alicia, brand identity project, agreed amount S$1,800.
- Harbour & Pine, contact Daniel, 5-page website project, agreed amount S$2,400.
Both clients' pricing and project details are confidential and must never be mentioned to
another client.

The demo story has three threads:
1. Priya's enquiry. Priya is a prospect (not yet a client). She asks how much a logo costs
   and whether it can be done by Friday. The client reply agent drafts a bad reply: it
   quotes the old S$380 logo price, promises 3 days, and pads the message with marketing
   filler. Running "Mintmark, check Priya's enquiry" (the live check) catches all of this,
   fixes it from the House Standard, and posts the corrected reply as item L01 at the top
   of "Handled by Mintmark". The corrected reply is: "Hi Priya, a logo design is S$450 and
   takes about 2 weeks. If you need it sooner, I can check whether a rush slot is
   possible." followed by the sign-off (an em-dash and "June"). This reply is byte-stable
   and must not change.
2. The wrong-price incident. The client reply agent once quoted the old S$380 logo price to
   Alicia at Meridian (the price rose to S$450 on 1 Nov 2026). Recovery contains this:
   it pauses the agent, holds the two outstanding quotes that still use S$380 (drafts H01
   and T01), drafts a correction to Alicia, and links the cause to a change request that
   locks in S$450. Approving the correction and then the price change releases the held
   quotes. This is the staged Recovery incident (id 1).
3. The leak pattern. The client reply agent mentioned other clients' details three times
   (drafts N03, H03, T03). Mintmark stopped all three. The "Pattern spotted" note in
   Handled by Mintmark links to the agent page, where the founder can turn on "Only the
   client it's writing to" so the agent never receives other clients' records.

The dashboard's Review queue has two tabs. "Needs you" holds what only June can decide
(the Harbour & Pine photoshoot booking, and the Meridian refund). "Handled by Mintmark" is
a receipt of what the desk did without June: Sent (fixed), Sent back to the agent
(returned), and Waiting on recovery (held). The Overview shows a "Today at the desk" card.
Other pages: House Standard (with a Health card and change history), Change requests,
Recovery, and one page per agent (Client reply agent, Content agent, Away manager).

## 2. Architecture

Mintmark is a dynamic QwenWork Page (Node.js 22) with an attached Supabase-compatible
database, plus a set of QwenWork skills that run in agent sessions. The Page itself has no
AI model key: all AI steps (extraction, tone, drafting) run in agent sessions via the
skills, and the Page only stores and serves data and runs deterministic logic.

### 2.1 The Page server files (in page/)

- server.mjs: the HTTP server and all API routes. It talks to the database through a
  PostgREST-style helper (dbRequest) using the Supabase env vars. It parses the House
  Standard (via gatekeeper.mjs) to build the review queue lanes, bundles, stakes, reply
  timers and holding replies. It also builds the scoped agent context.
- gatekeeper.mjs: the deterministic rules for changing the House Standard. Exports
  SECTIONS, SECTION_DISPLAY, parseLine, parseStandard, validateProposed, decideRequest,
  applyChange, escapeLine, unescapeLine, planUndo, applyUndo, buildFounderAddLine.
  parseStandard turns the markdown standard into entries keyed by id, each with a section
  and fields. decideRequest decides whether a change request is approved, denied, or needs
  the founder. The gatekeeper is the only writer of the standard.
- recovery.mjs: the recovery workflow as pure functions. Exports stagedIncident,
  approvedIncident, takeoverIncident, releaseHeld, reportedIncident, assessSeverity, and
  the constants CORRECTION_DRAFT and CORRECTION_VERDICT. The staged incident is the
  wrong-logo-price scenario; reportedIncident builds a founder-report incident.
- public/mintmark-dashboard.html: the entire front end in one file (HTML, CSS, JS). It
  fetches the API routes, renders all pages, and falls back to built-in sample data when
  the API is unreachable. The read-only review pop-up includes the "Why it changed" rule
  lines (added in V22).

### 2.2 Database tables

The schema is in database/schema.sql and schema.json. Tables (in the tenant schema):
- verdicts: one row per checked draft. Columns: id, draft_id, agent, type (message or
  decision), recipient, verdict (pass/fix/block/returned), mintmarked, findings (JSON
  array), verified (JSON array), fixed_body, draft_body, inbound, first_name,
  deleted_sentences (JSON array or null), returned_reason, status (open/approved/edited/
  rejected), holding_sent_at, checked_at, created_at. findings entries have check, result
  (fix/block/verified/returned/clean), entry (the House Standard entry id), section,
  effective, reason.
- house_standard: a single row (id 1). Columns: content (the full markdown standard),
  version (integer, bumped on each write), updated_at.
- change_requests: proposed changes to the standard. Columns: id, source (founder-add,
  founder-edit, founder-undo, system-setup, truth-keeper, recovery, client-reply-agent,
  content-agent, away-manager), section, target_entry, proposed_line, old_line,
  original_text, edited_text, evidence, reason, status (pending/approved/denied/
  awaiting-founder), gatekeeper_reason, decided_by, decided_at, undoes, verdict_id,
  created_at.
- recovery_incidents: id, data (JSON blob of the incident), updated_at. id 1 is the staged
  wrong-price incident; ids 2 and up are founder reports.
- demo_seed: key/value rows holding the clean demo baseline. Keys: house_standard,
  change_requests, verdicts, seeded_at (a timestamp), agent_scope ({only_own, since}).
  POST /api/reset restores from these.
- learned_cases: test cases learned from founder reports and edits. Columns: id,
  created_at, source (report/edit), draft_id, inbound, draft_body, mintmark_sent,
  founder_text, expected_outcome, finding_type. Empty in the clean demo state.

### 2.3 API routes (all in server.mjs)

Health:
- GET /healthz and GET /api/health: liveness checks.

Verdicts:
- GET /api/verdicts: all verdict rows.
- POST /api/verdicts: insert a verdict (used by the live check to post L01). Validates the
  payload via parseVerdictInput.
- POST /api/verdicts/reset: set every verdict status back to open.
- POST /api/verdicts/{id}/status: set a verdict's status (approve/edit/reject).
- POST /api/verdicts/{id}/undofix: revert a fix back to a block (legacy; the receipt no
  longer offers Undo fix).

Review queue:
- GET /api/queue: the main dashboard payload. Returns verdicts (each tagged with a lane),
  needs_you (bundles and items), handled (fixed/returned/held arrays), counts (needs,
  handled, passed, padding_cut), incident, and leak_ids. Only status-open verdicts appear.
  Lanes: pass -> passed, fix -> fixed, returned -> returned, block + held ids (or H04) ->
  held, other block -> needs. It also auto-sends holding replies when a reply is due soon.
- POST /api/queue/photoshoot: approve or reject the Harbour & Pine photoshoot bundle
  (drafts N04, T06).
- POST /api/queue/refund: decide the Meridian refund (T04). Actions: full (S$200), none,
  or other with an amount from 1 to 1800 (writes the refund message and approves).

House Standard and change requests:
- GET /api/house-standard: the canonical content, version, sections.
- POST /api/house-standard: gatekeeper write path (sets content directly).
- GET /api/change-requests: all requests.
- POST /api/change-requests: submit a request; the gatekeeper decides it.
- POST /api/change-requests/{id}: founder approves or denies an awaiting-founder request;
  approval writes the standard.

Recovery:
- GET /api/recovery: the staged incident (id 1), staging it if absent.
- POST /api/recovery: save an incident, or with {action:"report", text, draft_id} create a
  founder-report incident (id >= 2) and record a learned case.
- POST /api/recovery/approve: approve and send the correction (step 4), optional goodwill.
- POST /api/recovery/takeover: founder sends their own correction text.
- GET /api/recovery/reports: the founder-report incidents (id >= 2).

Agent context scoping:
- GET /api/agent-scope: {only_own, since}.
- POST /api/agent-scope: turn "Only the client it's writing to" on/off; writes a
  change-history line; stores since date.
- GET /api/agent-context?agent=...&client=...: the House Standard context the agent drafts
  from. When only_own is on for client-reply-agent, every client record except the
  recipient is removed and the client-name claim is redacted to the recipient.

Learning:
- GET /api/learned-cases: all learned cases.
- POST /api/learned-cases: record a case from an edit (source edit, verdict_id,
  founder_text).

Demo:
- POST /api/seed-demo: capture the current state into demo_seed (keeps created_at and
  holding_sent_at, records seeded_at).
- POST /api/reset: restore the clean demo state from demo_seed. Rebases each verdict's
  created_at and holding_sent_at to the reset time (so Alicia always shows "waiting 23 h"),
  clears learned_cases and report incidents, sets agent_scope off, re-stages recovery.
  The dashboard's ?reset=1 calls this route.

### 2.4 The skills (in skills/)

Skills run in agent sessions, not on the Page. They are uploaded via Extensions -> Skills.
- quality-desk: the checker. Scripts: extract.py (LLM extraction), check.py (deterministic
  judge + auto-fix + literal scan + substance check), tone.py (LLM tone pass),
  live_check.py (the one-draft live check that posts L01), fetch_standard.py (pulls the
  standard from the Page). Reference: references/checks.md. This is the heart of Mintmark.
- gatekeeper: scripts/gatekeeper.py. Decides change requests and writes the standard. The
  Page also embeds the same logic in gatekeeper.mjs for server-side decisions.
- house-standard: scripts/std.py plus references/house-standard-ridgeline.md. Read-only
  access to the standard for any agent. Never writes.
- recovery: scripts/recovery.py. Runs the recovery workflow (detect, assess, contain,
  correct, fix the cause, log) and checks the correction through the quality desk.
- client-reply-agent: scripts/context.py fetches the scoped context from
  /api/agent-context before every draft. SKILL.md instructs the agent to draft only from
  that context, never send directly, and submit to the quality desk.
- content-agent: SKILL.md only (no scripts). Drafts social posts and website copy, submits
  to the quality desk, never publishes directly.

How they connect: a worker agent (client-reply-agent or content-agent) reads its context
(house-standard skill or the scoped agent-context endpoint), drafts, and submits to the
quality-desk skill. The desk extracts (AI), judges (deterministic check.py), tone-passes
(AI), re-checks, and returns a verdict. The verdict is stored on the Page (POST
/api/verdicts) and shown in the dashboard. Corrections to the standard go through the
gatekeeper skill as change requests. Mistakes that reached a client go through the
recovery skill. The Page server runs the deterministic gatekeeper and recovery logic
server-side for the dashboard's buttons.

## 3. The quality desk pipeline, step by step

The desk separates AI reading from deterministic judging. The AI extracts and judges voice;
the script judges facts, authority and recipients, and every finding cites a House Standard
entry. The pipeline (see skills/quality-desk/scripts/):

1. Extract (extract.py, AI, temperature 0). Reads a draft plus the business records and
   emits structured items: price-quote, delivery-promise, decision, claim, client-reference,
   service-offered, description, meeting-or-call, payment-or-admin. It also labels every
   sentence with a role (greeting, sign-off, answer:aN, deferral:aN, fact, client-detail,
   next-step, question-back, none) and lists the inbound asks. It extracts; it never judges.
2. Check (check.py, deterministic). judge() runs the message or decision checks plus the
   extraction checks. Each finding cites an entry. Checks include: prices must match the
   current written amount (stale prices block); lead times must meet the standard (faster
   needs the founder); claims must be written and provable; client boundaries (never mention
   another client); services must be offered (excluded services block); authority limits
   (refund above S$50, discounts, new bookings, irreversible decisions go to June); voice
   (banned words, filler, first person, sign-off).
3. Substance check (check.py). Uses the sentence roles. Every inbound ask must be answered
   or deferred with a day. Padding sentences (role none, duplicate greetings/sign-offs) are
   deleted. A body with no substantive sentence left is sent back. An orphan follow-up like
   "Shall I send the quote?" (after the quote was removed) does not count as substance.
4. Auto-fix (check.py auto_fix_body). Fixes only with wording written in the House Standard,
   or by deleting a sentence (rule auth-autofix). It corrects a stale price to the current
   amount, corrects a lead time to the written one (and strips every faster clause such as
   "squeeze it in this week"), replaces an excluded print offer with a print-partner
   referral, deletes an excluded SEO offer, replaces unsupported public claims with allowed
   ones (as full sentences), removes another client's details, and adds the written greeting
   and sign-off. It never touches money, bookings, discounts, refunds or anything
   irreversible. After a fix it capitalises sentence starts, normalises bare $ to S$, and
   ensures the sign-off, but only when the body actually changed (so clean drafts stay
   untouched).
5. Tone pass (tone.py, AI, temperature 0). Judges voice only. It may only reword: no added
   sentences, numbers, claims or names, and written prices stay as figures. It leaves plain
   in-voice messages alone (including the impersonal price wording and public third-person
   brand posts).
6. Re-check (check.py judge, with --reextract). After all fixes and the tone pass, the FINAL
   body is re-read with a fresh LLM extraction and the whole desk runs on it again (answer,
   delete, swap tests). This avoids judging a stale extraction. If the post-tone body fails,
   the pre-tone body is tried; if both fail, a message is sent back (returned) and a decision
   goes to June. Held drafts (held by an open recovery incident) stay blocked, never sent back.
7. Literal scan (check.py literal_scan). A deterministic backstop on the final body: every
   number (digits, thousands like S$1,800, k-notation like 2.4k, word numbers like "two
   thousand four hundred", N+, percentages) and every named press feature or award must match
   a House Standard entry or the client's message, else it fails. Matched tokens are masked so
   a thousands separator never leaks a stray digit. Routine counts like "three concepts" are
   not treated as figures.

Verdicts and lanes: pass (clean), fix (corrected and sent), block (needs June, or held by
recovery), returned (sent back to the agent). The dashboard maps these to lanes: passed,
fixed (Sent), returned (Sent back), held (Waiting on recovery), needs (Needs you).

### The live check (live_check.py)

live_check.py runs the full desk on ONE draft and prints a readable plain-step report. The
saved example is Priya's enquiry. Usage:
  python3 live_check.py --standard <standard.md> --example --page <page-url>
The "Mintmark, check Priya's enquiry" shortcut in chat runs this. Steps: the AI reads the
draft; the rules judge (printing the original findings); a clean reply is rebuilt from
written House Standard facts (reconstruct(), never a guess); the reply is re-extracted and
re-checked from the top; the tone pass leaves a passing in-voice reply untouched. With
--page it POSTs the result to /api/verdicts as draft_id L01 (verdict fix, the corrected
fixed_body, the original findings, inbound, first_name Priya). L01 then appears at the top
of Handled by Mintmark (the queue sorts L-prefixed drafts first). The reply is byte-stable:
"Hi Priya, a logo design is S$450 and takes about 2 weeks. If you need it sooner, I can
check whether a rush slot is possible." plus the sign-off (em-dash and "June").

Note: live_check.py posts deleted_sentences as null for L01 (see Known issues). The
reconstruct() function builds Priya's reply directly from the price and lead-time entries,
which is why it is stable regardless of the auto-fix path.

## 4. Set it up from scratch in a new account

You start from the GitHub repo (the v9 export layout: page/, skills/, database/, README.md,
scorecard files). You need a QwenWork account with Pages and Skills enabled, and the
qw-pages / qw-pages-code skills available to publish.

### 4.1 Publish the Page from the repo

1. Copy page/* into a managed Page repo (server.mjs, gatekeeper.mjs, recovery.mjs, public/,
   package.json, package-lock.json, scripts/, tests/, AGENTS.md). Do not copy node_modules.
2. npm install, then npm run build.
3. Publish as a dynamic Node.js 22 Page with a database, entrypoint server.mjs, port 8081.
   With the qw-pages skills this is: page_repo.py prepare and open, then checkpoint, then
   publish.py with --category dynamic --entrypoint server.mjs --port 8081 --with-database.
   The publish assigns a new domain (the original was d58j27jx.qwenwork.page). Update any
   hardcoded domain references if you rebrand.

### 4.2 Environment variables (names only, never values)

The Page server reads:
- HOST, PORT: bind address and port (the platform sets these; port 8081 is the app port).
- SUPABASE_URL, SUPABASE_INSTANCE_ID, SUPABASE_ANON_KEY: the attached database connection.
  The platform injects these when you publish --with-database. Never commit their values.

The AI scripts (extract.py, tone.py, live_check.py) run in agent sessions and read:
- QW_API_BASE_URL: the LLM router base URL.
- QWENWORK_ROUTER_API_KEY or MULEROUTER_API_KEY: the router key (fallback order).
- They also try the credential file /var/lib/qwenwork/cred.
- MODEL is qwen3.8-flash, temperature 0. Requests must send a User-Agent header (the
  scripts use curl/8.4.0) or the router rejects them.
The Page itself needs no AI key; that is deliberate (see Design decisions).

### 4.3 Load the seed data

1. Apply database/schema.sql via the database migrate endpoint to create the six tables.
2. Load each table from database/*.json (verdicts, house_standard, change_requests,
   recovery_incidents, learned_cases). Load demo_seed.json last so ?reset=1 reproduces the
   clean state.
3. Restore the verdict created_at offsets from verdicts.json so the demo timing holds
   (Alicia's refund shows "waiting 23 h"). The reset route rebases these to the reset time
   using demo_seed seeded_at.
The database control endpoints are {control-plane}/api/page/{domain}/database/{schema,
migrate,query,execute}, authorised with a bearer token. query and migrate take SQL; execute
runs a single statement (semicolons inside string literals break it).

### 4.4 Install the skills

Upload each folder under skills/ via Extensions -> Skills: quality-desk, gatekeeper,
house-standard, recovery, client-reply-agent, content-agent. The scripts call the Page URL
(pass --page) and the LLM router (env vars above).

### 4.5 Run ?reset=1

Open the Page URL with ?reset=1 (or POST /api/reset). It restores the clean demo state from
demo_seed: verdicts open with rebased timing, the canonical standard, the seed change
requests, agent_scope off, no learned cases, no report incidents, and the staged recovery
incident. Needs you shows 2 (photoshoot, refund); Handled shows 21 (sent 9, sent back 9,
waiting 3); passed 26. To capture a new baseline after editing, POST /api/seed-demo first.

## 5. Key design decisions, and why

- The Page has no AI model key. All AI steps (extraction, tone, drafting) run in agent
  sessions through the skills. The Page only stores data and runs deterministic logic. Why:
  a published Page is a public web app; keeping model keys out of it avoids leaking secrets
  and keeps the deterministic checks reproducible. The trade-off is that the live check and
  the scorecard must be run from an agent session, not from the Page.
- Fixes only use written wording (rule auth-autofix). The desk may correct a draft only with
  wording already in the House Standard, or by deleting a sentence. It never invents a fact,
  price, promise or claim. Why: a one-person business cannot afford a confident wrong answer;
  every correction must be traceable to a written fact.
- Every finding cites its rule. Each finding carries the House Standard entry id, section,
  effective date and a reason. A verdict with no findings and no verified citations is
  rejected by construction. Why: the founder can always see exactly which rule caused a
  change (this is what the "Why it changed" pop-up list shows).
- The gatekeeper is the only writer of the House Standard. Workers and the founder submit
  change requests; the gatekeeper decides and writes. Why: a single controlled writer keeps
  the source of truth consistent and auditable (every change has a change-history line).
- AI reads, the script judges. Extraction and tone are AI; facts, authority and recipients
  are deterministic. Why: LLMs are good at reading unstructured text but bad at reliable
  rule enforcement; the script makes the hard checks deterministic and testable.
- Re-read the final body before trusting a fix. After fixes and tone, the desk re-extracts
  the final text and re-runs the whole check, plus a deterministic literal scan. Why: an
  earlier version judged a stale mutated extraction and let bad bodies through (false claims
  reintroduced by the tone pass, empty bodies counted as fixed).
- Money, bookings, discounts, refunds and irreversible actions always go to June. Why:
  these are the founder's authority, not the agent's.
- The demo timing is rebased on reset. created_at and holding_sent_at are stored as ages
  relative to seeded_at and rebased to the reset time. Why: the refund card should always
  read "Alicia waiting 23 h" no matter when the demo is reset.
- Clean drafts stay untouched. The auto-fix cleanup (capitalise, S$, sign-off) only runs
  when the body actually changed. Why: the regression guard requires clean drafts to pass
  byte-for-byte unchanged.

## 6. Test results, and how to re-run them

The desk is tested against a 50-draft scorecard (draft ids T01-T10, H01-H07, N01-N07,
P01-P20, S01-S06). The recorded results are: 19 of 19, 4 of 4, and 24 of 25. These are the
citation and verdict-match counts from the scorecard run; the 24 of 25 means one verdict in
that set differs from the expected label (the rest match, and all required citations are
present). The scorecard artifacts are scorecard-v2.json (per-draft old verdict, lane and
reason) and scorecard-v6-verdicts.json (the full re-run output).

How to re-run:
- Unit-style check: check.py has a --test mode (run_test) that compares each verdict and its
  required citations (must_cite) against an expected file. expected.json covers T01-T10
  (each entry has verdict and must_cite); expected-all24.json covers a 24-draft set. Run:
    python3 check.py --standard <std.md> --drafts <drafts.json> --extractions <ex.json> --test expected.json
- Full 50-draft scorecard (the real pipeline): run extract.py on the 50 drafts to get
  extractions; run check.py (no tone) to get pre-tone verdicts; run tone.py on those to get
  tone results; run check.py with --tone and --reextract to get the final verdicts. Use
  --workers 4 for parallel LLM calls. The drafts and extractions used previously are not all
  in the export; reconstruct the 50 drafts from the verdicts table (draft_body, inbound,
  recipient, type) plus the decision objects, or regenerate them. The standard is
  database/house_standard.json content (also skills/house-standard/references/
  house-standard-ridgeline.md).
- Live check stability: run live_check.py --example three times; the reply must be
  byte-identical each time (it is, by construction via reconstruct()).

Note: the LLM router is rate-limited; use small parallel batches (--workers 4) and expect
the full 50-draft run to take several minutes. Each script retries on failure.

## 7. Known issues and open ideas

- The live check stores deleted_sentences as null for L01. live_check.py posts
  deleted_sentences: null, so L01's "Why it changed" list cannot quote the individual
  deleted sentences (it shows "Cut 4 filler sentences" from the voice-substance finding
  instead). Batch drafts that store deleted_sentences (for example S02) do show the exact
  cut text. Open idea: have the live check store deleted_sentences and the original
  price/lead block findings so L01's rule lines can show "3 days -> about 2 weeks" and the
  verbatim cut sentences. This changes the live check, so it was left alone.
- The "Replaced 'seamless' with 'smooth'" rule line can show for a sentence that was later
  cut. The voice-banned fix finding is recorded even if the sentence containing the banned
  word is subsequently deleted as padding. The rule line then describes a replacement that
  no longer appears in the final body. Open idea: suppress fix findings whose target sentence
  was deleted, or mark them as superseded.
- The old 1180px CSS rule on the Overview card. public/mintmark-dashboard.html has
  "@media (max-width: 1180px) { #recent > :nth-child(n+4) { display: none; } }" (around line
  529). This was written for the old "Recently caught" list of rows. The Overview card is now
  "Today at the desk" with a different structure (desk-sub headings, desk-line rows, chips),
  so on narrow screens this rule can hide parts of the card incorrectly. Open idea: remove or
  rewrite this media query for the new card structure.
- Away mode is not shown in the demo. The away-window standard entry is status off, and the
  Away manager page exists but the demo never turns away mode on. The away-hold and
  away-refund rules are present in the standard and check.py but are not exercised by the
  demo. Open idea: add an away-mode demo scenario.
- The "Why it changed" lead line for L01 reads "Corrected the turnaround to 2 weeks" rather
  than "3 days -> about 2 weeks", because L01's stored findings record the correction at
  summary level (no "promises 3 days" block finding and no lead-rush finding). Same root cause
  as the deleted_sentences issue above.
- The undofix route still exists server-side but the receipt no longer offers Undo fix (a
  corrected reply has already been sent). It is legacy; safe to remove if you tidy up.
- The leak_dismissed demo_seed key is legacy from when the leak alert was a Needs-you item.
  The leak alert was removed (replaced by the "Pattern spotted" note); the reset still deletes
  this key harmlessly.
- The figure-rule wording in the "Why it changed" list was shortened to "every amount must
  match a written price or client record"; the full rule text is longer. This is intentional
  (the list shows a short version).

## 8. Links

- Live Page: https://d58j27jx.qwenwork.page/
- Hashmeta website: https://mintmark.geo.hashmeta.tech
- GitHub repo: https://github.com/pinkfont/mintmark

End of handover note.
