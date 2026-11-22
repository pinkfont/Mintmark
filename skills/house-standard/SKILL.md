---
name: house-standard
description: >
  Use when any agent needs to read the business's House Standard — current prices,
  services, lead times, provable claims, voice rules, client boundaries, authority
  limits, away-mode limits, or change history — before drafting, deciding, or
  checking work. Read-only access; this skill never writes the standard.
---

# House Standard (read-only accessor)

The single written record of the business. Every check is judged against facts
written here, never on feel. A fact not in the standard is UNSUPPORTED, not allowed.

Canonical file: `house-standard-ridgeline.md` in the shared workspace (or the
snapshot at `references/house-standard-ridgeline.md` when the workspace copy is
unavailable — say which one you used).

## Read it with the accessor, not by guessing

    python3 scripts/std.py --file <house-standard.md> section prices
    python3 scripts/std.py --file <house-standard.md> entry price-logo
    python3 scripts/std.py --file <house-standard.md> price "logo design"
    python3 scripts/std.py --file <house-standard.md> away

## Rules

1. READ-ONLY. Only the gatekeeper writes the standard. If a fact is wrong, stale,
   or missing, emit a change request artifact (JSON: entry, old, new, evidence,
   requested_by, reason) for the gatekeeper — never edit the file.
2. Quote entry ids when you rely on a fact, so the quality desk can verify.
3. Every fact carries `effective` and `review_by`; prefer the newest effective entry.