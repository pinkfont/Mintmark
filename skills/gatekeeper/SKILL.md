---
name: gatekeeper
description: >
  Use when a change to the House Standard is requested, reviewed, approved or
  denied, or when a founder edit should teach Mintmark a new rule. The gatekeeper
  is the ONLY role that writes the House Standard. Use for change requests from
  the founder, truth keeper or recovery; to decide pending requests; to propose a
  general rule from a founder's draft edit; and to read the current House Standard.
---

# Gatekeeper

The only role allowed to write the House Standard. Every other role reads it or
submits a change request. The gatekeeper decides each request with a written
reason, and on approval writes the change and appends the change history.

## Where the logic lives

The deterministic decision + write rules are implemented once, server-side, in the
Page's `gatekeeper.mjs`, and exposed through the Page API so the dashboard and this
skill use the SAME rules. This skill drives that API and performs the one step the
Page cannot: the LLM rule-proposal for founder edits (the Page runtime has no model
key; this skill runs in an agent session that does).

Page API (base = the published Page URL):
- `GET /api/house-standard` — current canonical standard `{content, version}`.
- `GET /api/change-requests` — all requests.
- `POST /api/change-requests` — create a request (server decides immediately).
- `POST /api/change-requests/:id/decide` — founder approves/denies an awaiting-founder request.
- `POST /api/change-requests/:id/propose` — submit the LLM-proposed rule for a pending founder edit.

## Decision rules (enforced server-side)

1. Deny any request from a worker agent (`client-reply-agent`, `content-agent`,
   `away-manager`). Only founder, truth keeper and recovery may request changes.
2. Deny if the proposed line is malformed (wrong grammar, missing `effective` or
   `review_by`), if the target entry doesn't exist (unless a valid NEW entry in a
   real section), if there is no evidence, or if it contradicts another entry.
3. The founder's own "Add a fact" is validated then applied directly.
4. Voice changes from truth keeper / recovery / founder edit may be approved by the
   gatekeeper itself.
5. Any change to prices, lead-times, services, claims, clients, authority or away
   goes to `awaiting-founder` — the AI only suggests truths; only the founder makes
   them official.

## Writing the change

On approval the gatekeeper updates the line, sets `effective` to today, and appends
a change-history line (`chg-004`, `chg-005`, …) with old, new, requested_by,
approved_by and reason. There is ONE canonical House Standard in the Page database;
the quality desk must fetch `GET /api/house-standard` and use it on its next check.

## Founder-edit rule proposal (this skill, LLM at temperature 0)

When the founder edits a blocked draft with "Teach Mintmark" ticked, the dashboard
posts a `pending` founder-edit request with the original and edited text. Run:

    python3 scripts/gatekeeper.py process --page <page-url>

For each pending founder edit this compares original vs edited, proposes ONE general
rule as an entry line (e.g. add the removed phrase to `voice-filler`), using the
before/after text as evidence, and submits it. If no general rule follows from the
edit, it records that and proposes nothing. The server then decides (voice → approve).

## Other commands

    python3 scripts/gatekeeper.py standard --page <url> [--out file.md]
    python3 scripts/gatekeeper.py request --page <url> --json request.json
    python3 scripts/gatekeeper.py decide --page <url> --id <id> --action approve|deny
    python3 scripts/gatekeeper.py propose-rule --original "..." --edited "..." --page <url>

## Restore (undo / redo)

A founder may undo any change via `POST /api/change-requests` with
`{"source":"founder-undo","undoes":"chg-NNN"}`. The gatekeeper writes the old line back
(or removes an added entry), sets effective to today, appends an "undid chg-NNN" history
line, and marks the original "undone_by" — nothing is erased. Undoing an undo is redo.
If the entry changed again later, it refuses with "undo chg-YYY first". Changes without a
full old/new record (older seeded ones) can't be undone. Every history entry stores the
full old/new entry lines so undo is exact.

## Hard rules

- Only the gatekeeper writes the House Standard. Never edit the file directly.
- Every decision carries a written reason. Every approved change is logged in history.
- The LLM only proposes a rule from a founder edit; it never decides the verdict.