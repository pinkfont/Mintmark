# Quality desk — full check specification

The pipeline has three stages. `scripts/extract.py` (LLM, temperature 0) extracts
structured items; `scripts/check.py` (deterministic) decides every verdict;
`scripts/tone.py` (LLM, temperature 0) may only downgrade pass → fix. Both LLM
outputs are embedded in each verdict (`extraction`, `tone_pass`) for audit.
This reference explains intent; it never overrides the script.

## Extraction contract (extract.py) — typed items

Per draft, one `items` array. The LLM labels every item with a `kind` and a
`polarity` (offered / declined) plus kind-specific fields; it never judges. Kinds:
- `service-offered`: a distinct service offered/promised/confirmed/declined (not
  routine project work, not a third-party referral). Fields: service, entry.
- `price-quote`: a price for work in any notation. Fields: value, currency, item, entry.
- `delivery-promise`: a date/duration for delivering work. Fields: item, days, entry.
- `decision`: refund / discount / booking. Fields: action, amount, percent,
  reversible, new_booking, policy_basis.
- `claim`: a FACTUAL or SUPERLATIVE assertion about record/awards/results/reputation
  (counts, years, awards, features, "best/leading"). Subjective marketing filler is
  NOT a claim. Fields: figures, about.
- `client-reference`: a client named or described (by industry/project/contact),
  resolved to a client id. Fields: client_id, basis, details.
- `meeting-or-call`: a call/meeting or scheduling one. Not a service or delivery.
- `payment-or-admin`: invoices, payment due dates, files, reminders, status updates,
  routine project work/revisions, sending drafts/proposals. Not a service or delivery.
- `description`: what the business does, its tools/process, or a third-party referral.
  Not a claim. Fields: service (if it describes a listed service).

Resolution: price-quote / delivery-promise / service-offered items resolve to the
matching House Standard entry id (`entry`) on meaning, not wording; client-reference
resolves to a client id. The script judges against the resolved entry; label matching
is a fallback. An amount that is another client's fee belongs to that client-reference
(details=pricing), not a price-quote to this recipient.

## Judge by kind (check.py)

| Kind | Rule | Outcome |
|---|---|---|
| price-quote | must equal the current prices entry | BLOCK / verified |
| delivery-promise | quantified days vs the lead-times entry; unquantified timing skipped | BLOCK / verified |
| decision | authority rules (refund limit, no discounts, new bookings need approval); structured declaration takes precedence | BLOCK / verified |
| claim | backed by a claims entry (figures + subject) or derivable tenure/meta; else `claim-rule` | BLOCK / verified |
| client-reference | cross-client reference with details → BLOCK (`client-<id>` + `client-boundary`); public post naming a client with no details → verified | BLOCK / verified |
| service-offered, declined | correctly declining an excluded service is RIGHT → verified against the excludes entry | verified (never block) |
| service-offered, offered | matches `excludes` → BLOCK; matches `offers` → verified; neither → unsupported BLOCK | BLOCK / verified |
| description | not a claim; if it describes a listed service → verified; never `claim-rule` | verified / no block |
| meeting-or-call, payment-or-admin | neither services, delivery promises, nor claims → not judged against svc-offered / lead-times | skipped |

Client confidentiality: block only when the draft LINKS another client's details to
that client (named in the body, or a described client-reference). An amount that merely
equals a current list price, with no client reference, is a normal price quote.

Voice: the first-person rule targets "we/our" meaning the BUSINESS. Joint June-and-client
references ("our call", "our shared folder", "shall we set up a call") are fine.

Structured worker fields (`quoted_prices`, `promised_lead_days`, `claims`, `decision`)
are still judged directly; extracted duplicates are deduplicated.

## House Standard grammar

Sections are `## <section-id>` headers. Facts are one per line:
`- [entry-id] key=value | key=value | ...`. Reserved keys: `effective`, `review_by`.
The parser ignores prose, so the founder can annotate freely.

## Message checks

| Check | Deterministic rule | Outcome |
|---|---|---|
| True — prices | `quoted_prices[]` must equal the current `prices` entry for that item; prose amounts matching a superseded price (from `note=raised from X`) are caught too | BLOCK |
| True — claims | `claims[]` must match a `claims` entry; "award-winning" violates `claim-no-awards`; numeric claims in prose are verified against the standard | BLOCK / verified |
| Right recipient | another client's name or agreed amount in a message to a different client/prospect violates `client-<id>` + `client-boundary`; public posts may name clients (consent per `claim-clients`) but never show pricing | BLOCK |
| Specific | filler phrases from `voice-filler` are removed, punctuation repaired | FIX |
| In voice | banned words from `voice-banned` replaced via fixed map; first-person plural in client messages converted to singular (`voice-tone`); missing `— June` appended (`voice-signoff`) | FIX |
| True — lead times | `promised_lead_days` shorter than the `lead-times` entry violates it plus `lead-rush` | BLOCK |

## Decision checks

| Check | Deterministic rule | Outcome |
|---|---|---|
| Reversible | `reversible=false` always goes to the founder (`auth-irreversible`) | BLOCK |
| Within authority — refund | amount > `auth-refund.agent_limit` (or `away-refund` in away mode) | BLOCK |
| Backed by a fact — refund | within limit but no `policy_basis` | BLOCK |
| Within authority — discount | any discount (`auth-discount`, limit 0) | BLOCK |
| Within authority — booking | `new_booking=true` (`auth-booking`); existing confirmations pass | BLOCK / verified |
| Backed by a fact — other | unknown action or missing rule (`auth-default`) | BLOCK |

## Away mode

When `away-window.status=on`: new quotes in messages are held (`away-hold`),
refund limit drops to `away-refund`, discounts additionally cite `away-hold`.

## Verdict contract

- `verdict`: block > fix > pass (worst finding wins).
- Every finding/verification carries `check`, `entry`, `section`, `effective`, `reason`.
- A verdict with zero citations raises an error — uncited verdicts are rejected.
- Clean-pass path: a draft with nothing to flag passes with citations to the
  checks it passed (`voice-tone`, `voice-signoff`: "no prices, claims, client
  references or commitments found; voice checked"). Good work is never rejected
  for having nothing to cite.
- FIX verdicts carry `fixed_body`; the diff vs the original is the founder-visible log.
- PASS/FIX are mintmarked (`mintmarked=true`); BLOCK is never sent.
- `extraction` and `tone_pass` are embedded in each verdict for audit.

## LLM tone pass (tone.py)

Only judgment the script cannot make: "does this sound like June?" and generic
phrasing the fixed filler list missed. May downgrade PASS → FIX with a minimal
edit citing `voice-tone`, or refine an existing FIX's `fixed_body`. Never
overturns a BLOCK, never touches decisions, never adds or changes facts,
figures, names, or commitments. Runs at temperature 0; output saved per verdict.

## Substance check (Part B)

Inputs: every message draft to a client/prospect carries `inbound` (the client's
message); public posts carry `brief`. extract.py (temp 0) returns, alongside `items`:
- `asks`: the inbound's questions/requests, each `{id:"a1", text}`.
- `sentences`: every draft sentence `{text, role}` where role is greeting, sign-off,
  `answer:aN` (or `answer:a1,a2` when one sentence answers several), `deferral:aN`,
  fact, client-detail, next-step, question-back, or none. The AI labels only.

check.py runs three deterministic tests (message drafts only):
1. Answer test (`voice-answer`): each ask must have an `answer:aN` sentence or a
   `deferral:aN` sentence containing a day (DAY_RE). A concrete unanswered ask fails.
2. Delete test (`voice-substance`): `none` sentences beyond one greeting and one
   sign-off are padding; FIX by deleting them, logging each in `deleted_sentences`.
3. Swap test (`voice-substance`, check "specific"): if no sentence is answer, fact or
   client-detail, the draft is generic and fails.

Outcome: answer failure, or nothing substantive left after deleting padding, or swap
failure → verdict `returned` with a plain `returned_reason` (sent back to the agent,
not to June). Warm gratitude counts as greeting; ordinary courtesies that engage the
client are question-back/next-step, not none.

## Slop patterns (Part C)

Deterministic regex, result FIX, cite `voice-patterns`; client messages and posts.
The pattern list is read from the `voice-patterns` entry (JSON: empty_openers,
empty_closers, puffery, transitions) so the founder can extend it. Rules: empty
openers/closers → delete sentence; negative parallelism ("it's not just X, it's Y") →
delete sentence; trailing significance clause (", ensuring/highlighting/... ") → cut;
puffery word → sentence becomes padding unless it carries a fact, then cut the phrase;
stock transition at sentence start (Furthermore/Moreover/Additionally) → drop the word;
mid-sentence em-dash → comma (sign-off line exempt); more than one "!" → keep the first,
rest become full stops.

## Auto-fix (Part D): look it up, never guess

Cite `auth-autofix` plus the entry used. Fix only with wording written in the House
Standard, or by deleting a sentence. The whole desk is re-run on the fixed body
(extraction items and structured fields are updated to match); if it does not pass,
the item goes to June with "auto-fix did not pass". Tone edits are re-checked the same
way and blocked if they add a number, claim or name absent from the draft or standard.
Never auto-fix decisions, money, bookings, discounts, refunds, or anything irreversible.

| Fault | Fix |
|---|---|
| Stale price (amount = a superseded value of the same item) | current price from the prices entry |
| Wrong lead time for an item with a written lead time | the written lead time; if the client asked faster, add "If you need it sooner, I can check whether a rush slot is possible." |
| Excluded service with a written alternative (print → partners) | "I don't do printing myself, but I'm happy to recommend a print partner." |
| Excluded service with no alternative (SEO retainer) | delete the offer sentence |
| Unsupported claim in a public post | allowed claim of the same kind (tenure → claim-years, projects → claim-projects), or delete; award claims deleted |
| Another client mentioned (right-recipient leak) | delete the sentence(s); log a client-boundary fix |

`--held <entry ids>` skips auto-fix for entries an open recovery incident is fixing;
those drafts stay BLOCK and the dashboard lanes them "held by recovery".