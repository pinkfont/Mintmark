# Mintmark — Review Dashboard

## Project background

Mintmark is the quality desk for one-person companies: it checks every message and
decision a founder's AI agents produce against a written House Standard before
anything reaches a client. This Page is the founder-facing review dashboard for the
demo business Ridgeline Studio (owner June Tan), built for the QwenWork × Hashmeta
AI One-Person Company Hackathon (build window 17–23 Nov 2026).

## Product shape

- Category: dynamic Node.js 22 Page with an attached Supabase-compatible database.
- The UI is the owner's own HTML file (`public/mintmark-dashboard.html`). Its design,
  layout, styles and navigation are the owner's and must not be redesigned or
  restyled; only the data script is wired to the live database.
- Live data: on load the script fetches `GET /api/verdicts`. Every `block` verdict
  with `status=open` becomes a review-queue item and also feeds the Recently blocked
  card, the Needs-you count, and each agent's "Blocked from this agent" list. KPIs
  (Items checked / Mintmarked first time / Blocked before sending) come from all
  verdicts. Founder/business (June / Ridgeline Studio) and the away refund limit
  (S$25) are set from the House Standard. The chart, Change requests, Recovery and
  House Standard pages keep sample data. If the API fails, the sample queue is shown
  with a small "Sample data" badge.
- `server.mjs` serves the file and exposes a JSON API backed by the page database
  (server-side only, anon key, dual-mode legacy/Broker client):
  - `GET /healthz`, `GET /api/health` — health, no database dependency.
  - `GET /api/verdicts` — read quality-desk verdicts.
  - `POST /api/verdicts` — write one verdict (the path agent skills use).
  - `POST /api/verdicts/:id/status` — persist a founder action (open/approved/edited/rejected).
  - `POST /api/verdicts/reset` — hidden demo reset; returns every verdict to open.
- Database tables: `verdicts` (quality-desk results with forced citations, `draft_body`,
  `status`), `house_standard` (single canonical document, id=1, versioned), `change_requests`
  (source, target entry, proposed/old line, evidence, reason, linked verdict, status,
  gatekeeper_reason, decided_by, timestamps, original/edited text), and `demo_seed`
  (frozen demo state for reset). Schema is managed via the platform migrate API, never
  from the app. No RLS.
- Gatekeeper (`gatekeeper.mjs`, imported by the server) is the ONLY writer of the House
  Standard. It decides every change request with a written reason: denies worker-agent
  requests, malformed lines (missing effective/review_by), missing targets, no evidence,
  or contradictions; applies founder "Add a fact" directly; may approve voice changes
  itself; routes prices/lead-times/services/claims/clients/authority/away to
  awaiting-founder. On approval it updates the line (effective=today) and appends a
  change-history entry (chg-NNN). Each history entry stores the full old/new entry lines
  (pipes escaped) so changes can be undone exactly. The founder-edit LLM rule-proposal runs
  in the gatekeeper SKILL (agent session) because the Page runtime has no model key; the skill
  posts the proposed rule to `/api/change-requests/:id/propose`.
- Restore (undo/redo): `source=founder-undo` with `undoes=<chg-id>` reverts a change — writes
  the old line back (or removes an added entry), sets effective=today, appends "undid chg-X"
  history, and marks the original "undone_by" (nothing erased). Undoing an undo is redo. If the
  entry changed again later, it refuses "undo chg-Y first". Seeded changes without a full old
  line can't be undone. The House Standard page shows an Undo button per undoable history row
  and an Away-style confirmation modal (current line vs restore line).
- Gatekeeper / standard API: `GET/POST /api/house-standard`, `GET/POST /api/change-requests`,
  `POST /api/change-requests/:id/decide` (founder approve/deny), `POST /api/change-requests/:id/propose`,
  `POST /api/seed-demo` (freeze demo state), `POST /api/reset` (verdicts open + standard and
  requests restored from demo_seed).
- Dashboard live data: review queue + KPIs from verdicts; Change requests page from
  change_requests (Approve/Deny on awaiting-founder call the API and the gatekeeper writes
  the standard); House Standard page (Sections, Change history, Health/stale) from
  /api/house-standard; "+ Add a fact" posts founder-add; Edit+Teach posts founder-edit;
  Needs-you change count and House Standard updates number are live. Chart, Recovery and
  away toggle keep sample/local behavior. API failure falls back to sample data + badge.
- Hidden demo reset for re-recording: open the page with `?reset=1` (or call
  `window.__mintmarkReset()`); it resets verdicts to open and restores the seeded House
  Standard and change requests, then reloads.
- Scope boundary: recovery incident and away toggle remain sample/local; no auth yet.
  The page is a single-founder demo dashboard.
## Recovery

`recovery.mjs` runs one staged scenario (wrong S$380 logo price sent to Meridian, medium
severity) through six recorded steps: Detect, Assess, Contain (pause client-reply agent +
hold price-logo drafts), Correct (correction must pass the quality desk; medium waits for
founder), Fix the cause (links to the existing price-logo recovery change request, no
duplicate), Log. The correction (quoting current S$450) is desk-checked and embedded.
Routes: `GET /api/recovery` (auto-stages), `POST /api/recovery` (upsert), `POST
/api/recovery/approve` (marks correction sent, resumes agent, completes steps 4-6).
`POST /api/reset` re-stages the incident (correction waiting, agent paused). The dashboard
Recovery page, Needs-you incident tile, and client-reply agent Paused/Active status read
the live incident. The `recovery` skill orchestrates the workflow and runs the desk check
on the correction from an agent session. `system-setup` is an allowed change-request source
used to retroactively log the figure-rule entry through the gatekeeper.
