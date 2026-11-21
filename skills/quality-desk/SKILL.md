---
name: quality-desk
description: >
  Use when any worker agent output (client reply, quote, social post, website copy)
  or agent decision (refund, discount, booking, deadline promise) must be checked
  before it reaches a client, or when the user asks to mintmark, check, review, or
  run the quality desk on drafts against the House Standard. Every outgoing item
  passes through this skill; no worker may send directly.
---

# Quality Desk

The one checkpoint every message and decision passes through before it reaches a
client. Judges only against facts written in the House Standard — never on feel.
Every verdict MUST cite the exact House Standard entry it checked against;
uncited verdicts are rejected.

## Inputs

- House Standard: the canonical version lives in the Page database and is served at
  `GET /api/house-standard`. Fetch it before every run so the desk always judges
  against the current version (the gatekeeper is the only writer):

      python3 scripts/fetch_standard.py --page <page-url> --out house-standard.md

  A local `house-standard-ridgeline.md` is only a fallback snapshot. Entry grammar:
  `- [entry-id] key=value | ...`.
- Drafts: JSON array. Messages: `{id, type:"message", agent, recipient, body, quoted_prices?, promised_lead_days?, claims?}`.
  Decisions: `{id, type:"decision", agent, recipient, decision:{action, amount?, reversible, ...}}`.
- Recipients: a client id (`meridian`, `harbour`), `prospect`, or `public`.

## Workflow (three stages — extraction, deterministic judgment, tone)

1. **Extract** (LLM, temperature 0 — extracts, never judges):

       python3 scripts/extract.py --standard <house-standard.md> --drafts <drafts.json> --out <extractions.json>

   Reads each draft and emits structured items: amounts in any notation (1.8k,
   S$380, word numbers, percentages), claims, services, client references (named
   or described, resolved against the standard's client records), and commitments.
   The extraction is saved and embedded in every verdict for audit.

2. **Judge** (deterministic script — the only stage that decides verdicts):

       python3 scripts/check.py --standard <house-standard.md> --drafts <drafts.json> \
           --extractions <extractions.json> --out <verdicts-pretone.json>

   Every extracted item is judged against the House Standard: an item with no
   matching written entry is unsupported and blocks; excluded services block;
   another client's details — named or described — block. Structured worker
   declarations take precedence over extracted duplicates. A clean draft passes
   with citations to the checks it passed (never an uncited verdict).

   Self-test against the staged cases:

       python3 scripts/check.py --standard <house-standard.md> --drafts <drafts.json> \
           --extractions <extractions.json> --test <expected.json>

3. **Tone pass** (LLM, temperature 0 — judgment only where judgment is required):

       python3 scripts/tone.py --standard <house-standard.md> --drafts <drafts.json> \
           --verdicts <verdicts-pretone.json> --out <tone.json>
       python3 scripts/check.py --standard <house-standard.md> --drafts <drafts.json> \
           --extractions <extractions.json> --tone <tone.json> --out <verdicts.json>

   "Does this sound like June? Is there generic phrasing the phrase list missed?"
   May only downgrade PASS → FIX with a minimal edit citing `voice-tone` (or
   refine an existing FIX). Never overturns a BLOCK, never adds facts. Its output
   is embedded in each verdict for audit.

4. Outcomes:
   - PASS: mintmark it (verdict carries verified citations) and release for sending.
   - FIX: apply `fixed_body` (script + tone edits), log the diff, then mintmark.
   - RETURNED: a substance failure (an inbound ask unanswered, or nothing substantive
     left after cutting padding) is sent back to the agent with a plain reason
     (`returned_reason`), not to June. Show a staged redraft only if one exists.
   - BLOCK: hold for the founder in the review dashboard. Workers stay parked
     (`action_required`) until the desk releases them — a permission boundary,
     not a suggestion.
5. Write each verdict to the dashboard database (table `verdicts`) via the Page's
   `POST /api/verdicts` route, or hand the verdicts JSON to the orchestrator.
   Never store file bytes.

## Checks (summary — full spec in references/checks.md)

Messages: True (prices/claims current & written), Specific (no filler), In voice
(tone, banned words, sign-off), Right recipient (client boundaries).
Decisions: Within authority, Backed by a fact, Reversible. Irreversible always
goes to the founder. Away mode narrows limits automatically from the `away` section.
Extracted items: every amount, claim, service, client reference and commitment is
judged against a written entry; no matching entry means unsupported, which blocks.

Substance (Part B): every client/prospect draft carries an `inbound` (public posts a
`brief`). extract.py labels the inbound `asks` and each draft `sentence` with a role
(greeting, sign-off, answer:aN, deferral:aN, fact, client-detail, next-step,
question-back, none). check.py runs three deterministic tests: answer (voice-answer:
every ask answered or deferred with a day), delete (voice-substance: cut `none`
padding beyond one greeting + one sign-off), swap (voice-substance: a draft with no
answer/fact/client-detail is generic). Answer failure or nothing substantive left →
RETURNED. The AI labels; the rules judge.

Slop patterns (Part C): deterministic regex fixes citing `voice-patterns` — empty
openers/closers, negative parallelism, trailing significance clauses, puffery words,
stock transitions, mid-sentence em-dash → comma (sign-off exempt), extra `!` → full
stop. The pattern list lives in the `voice-patterns` entry so the founder can extend it.

Auto-fix (Part D, "look it up, never guess"): fix only with wording written in the
House Standard or by deleting a sentence, citing `auth-autofix` plus the entry used.
Stale price → current price; wrong lead time → written lead time (+ rush note if the
client asked faster); excluded service with a written alternative → recommend it,
without → delete the offer; unsupported public claim → allowed claim of the same kind
or delete (awards deleted); right-recipient leak → delete the sentence. Never auto-fix
decisions, money, bookings, discounts, refunds, or anything irreversible. The whole desk
is re-run on the fixed body; if it does not pass, the item goes to June with "auto-fix
did not pass". Tone edits are re-checked the same way and may not add a number, claim
or name absent from the draft or standard. Pass `--held <entry ids>` to skip auto-fix
for entries an open recovery incident is fixing (those drafts are held, not fixed).

## Hard rules

- The LLM extracts and judges tone only. The deterministic script decides every
  verdict. Both LLM stages run at temperature 0 and their outputs are saved with
  each verdict so every result is auditable and reproducible.
- This skill reads the House Standard; it never writes it. Corrections become
  change requests to the gatekeeper.
- A fact not in the House Standard is UNSUPPORTED, not allowed.
- Every finding carries: check, entry id, section, effective date, reason.

## Live check (demo entry point)

`scripts/live_check.py` runs the full desk on ONE draft and prints a readable
plain-step report (not JSON): the AI reads (extract, temp 0), the rules judge, the
reply is rebuilt from written House Standard facts (never guessed), re-checked from
the top, and the tone pass leaves a passing, in-voice reply untouched.

Trigger it in chat with either:
- "Mintmark, check this draft." followed by the client's message and the agent's draft, or
- "Mintmark, check Priya's enquiry" (the saved example).

    python3 scripts/live_check.py --standard <std.md> --example
    python3 scripts/live_check.py --standard <std.md> --inbound "..." --draft "..." \
        --first-name Priya --recipient prospect --page <page-url> --draft-id L01

A live-check draft is never held by recovery: a stale price is fixed to the current
entry even while the logo-price incident is open, and the report notes "linked to the
open logo-price incident". With `--page`, the result posts as draft id L01 (lane fixed,
with the client's message and before/after) at the top of "Handled by Mintmark > Fixed
for you". `?reset=1` and `POST /api/reset` remove any L* rows. One live check takes
roughly 2 to 4.5 minutes (LLM extraction latency); the reply is deterministic.